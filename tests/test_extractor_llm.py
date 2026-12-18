import json
from types import SimpleNamespace

import pandas as pd

from ica.extraccion.documentos import Fragmento
from ica.extraccion.extractor_llm import (
    ExtractorTarifas,
    evaluar_contra_referencia,
    filas_de_tabla,
    numero_codigo,
    resumen_evaluacion,
    seleccionar_paginas,
    validar_tarifas,
)


class ClienteFalso:
    """Imita groq.Groq: devuelve respuestas fijas por página y cuenta las llamadas."""

    def __init__(self, respuestas: dict[int, dict]):
        self.respuestas = respuestas
        self.llamadas = 0
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._crear))

    def _crear(self, **kwargs):
        self.llamadas += 1
        texto = kwargs["messages"][-1]["content"]
        pagina = int(texto.split("PÁGINA ACTUAL (")[1].split(")")[0])
        contenido = json.dumps(self.respuestas.get(pagina, {"tarifas": []}))
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=contenido))]
        )


def tarifa(codigo, valor, **extra):
    return {
        "codigo_actividad": codigo,
        "descripcion_actividad": f"Actividad {codigo}",
        "sector": "comercial",
        "tarifa_por_mil": valor,
        "tipo_tarifa": "general",
        **extra,
    }


def test_validacion_normaliza_sector_y_rechaza_valores_imposibles():
    validas, rechazadas = validar_tarifas(
        {"tarifas": [tarifa("201", 4.8, sector="Commercial"), tarifa("313", 96)]}
    )
    assert [t.sector for t in validas] == ["comercial"]
    assert len(rechazadas) == 1 and "tarifa_por_mil" in rechazadas[0]["motivo_rechazo"]


def test_validacion_tolera_respuestas_mal_formadas():
    assert validar_tarifas({"otra_cosa": 1}) == ([], [])
    assert validar_tarifas([]) == ([], [])


def test_seleccion_incluye_la_continuacion_de_una_tabla():
    tabla = "\n".join(f"Actividad {c} {c} 7.2" for c in range(301, 308))
    paginas = [
        Fragmento("n", 1, "Disposiciones generales sin cifras."),
        Fragmento("n", 2, "Tarifas del impuesto de industria y comercio:\nTienda 204 5.4"),
        Fragmento("n", 3, tabla),
        Fragmento("n", 4, tabla),
        Fragmento("n", 5, "Otro tema."),
        Fragmento("n", 6, tabla),
    ]
    assert filas_de_tabla(tabla) == 7
    # La 6 tiene forma de tabla pero no continúa una página elegida.
    assert seleccionar_paginas(paginas) == [1, 2, 3]


def test_extractor_usa_cache_y_no_repite_llamadas(tmp_path):
    paginas = [Fragmento("decreto", 1, "Tarifa del impuesto de industria y comercio 204 5.4")]
    cliente = ClienteFalso({1: {"tarifas": [tarifa("204", 5.4), tarifa("999", 96)]}})
    extractor = ExtractorTarifas(modelo="modelo/prueba", cliente=cliente, dir_cache=tmp_path)
    tarifas, rechazadas = extractor.extraer(paginas)
    assert len(tarifas) == 1 and tarifas["metodo_extraccion"].iat[0] == "llm"
    assert len(rechazadas) == 1
    extractor.extraer(paginas)
    assert cliente.llamadas == 1
    assert len(list(tmp_path.glob("*.json"))) == 1


def test_evaluacion_clasifica_cada_codigo():
    referencia = pd.DataFrame(
        {
            "codigo_actividad": ["101", "102", "103"],
            "sector": ["industrial"] * 3,
            "descripcion_actividad": ["a", "b", "c"],
            "tarifa_por_mil": [4.0, 7.0, 5.0],
        }
    )
    extraidas = pd.DataFrame(
        {
            "codigo_actividad": ["101", "101", "102", "900", "103"],
            "tarifa_por_mil": [4.0, 4.0, 7.5, 3.0, 5.0],
            "tipo_tarifa": ["general", "general", "general", "general", "especial"],
            "pagina": [1, 2, 1, 1, 1],
        }
    )
    cruce = evaluar_contra_referencia(extraidas, referencia).set_index("codigo")
    assert cruce.loc["101", "resultado"] == "correcta"
    assert cruce.loc["102", "resultado"] == "valor_distinto"
    assert cruce.loc["103", "resultado"] == "no_extraida"  # solo se evalúan las generales
    assert cruce.loc["900", "resultado"] == "no_esta_en_referencia"
    resumen = resumen_evaluacion(cruce.reset_index())
    assert resumen["exhaustividad"] == 2 / 3
    assert resumen["precision_codigos"] == 2 / 3
    assert resumen["exactitud_valor"] == 1 / 2


def test_numero_codigo():
    assert numero_codigo("Cód. 101") == "101"
    assert numero_codigo(313.0) == "313"  # los CSV leen los códigos como flotantes
    assert numero_codigo(None) is None and numero_codigo(float("nan")) is None
