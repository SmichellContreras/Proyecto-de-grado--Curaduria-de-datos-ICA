from types import SimpleNamespace

import pandas as pd

from ica.asistente.rag import (
    PROMPT_ASISTENTE,
    etiqueta_documento,
    indice_desde_corpus,
    mensajes_consulta,
    responder,
)


def corpus():
    filas = [
        (68001, "decreto_0040_2022_regimen_tributario", 25, "Restaurantes, cafés, bares y otros 302 10"),
        (68001, "decreto_0040_2022_regimen_tributario", 34, "Avisos y tableros: tarifa fija del 15%"),
        (5001, "05001_ACUERDO-093_2023", 40, "Restaurantes y cafeterías tarifa 10 por mil"),
    ]  # fmt: skip
    df = pd.DataFrame(filas, columns=["codigo_dane", "documento", "pagina", "texto"])
    df["etiqueta"] = df["documento"].map(etiqueta_documento)
    return df


class ClienteFalso:
    def __init__(self):
        self.mensajes = None
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._crear))

    def _crear(self, **kwargs):
        self.mensajes = kwargs["messages"]
        contenido = "10 por mil [Decreto 0040 de 2022, p. 25]"
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=contenido))]
        )


def test_etiquetas_legibles():
    assert etiqueta_documento("23500_ACUERDO-006_2019") == "Acuerdo 006 de 2019"
    assert etiqueta_documento("23570_ACUERDO-SIN-NUMERO_SIN-ANIO") == (
        "Acuerdo sin número (año sin identificar)"
    )
    assert etiqueta_documento("68020_ACUERDO-1333_2019_v2") == "Acuerdo 1333 de 2019 (v2)"
    assert etiqueta_documento("decreto_0040_2022_regimen_tributario") == "Decreto 0040 de 2022"


def test_busqueda_no_mezcla_municipios():
    indice = indice_desde_corpus(corpus())
    resultados = indice.buscar("tarifa restaurantes", 68001, k=5)
    assert resultados and {r.documento for r in resultados} == {
        "decreto_0040_2022_regimen_tributario"
    }
    assert resultados[0].pagina == 25
    assert indice.buscar("restaurantes", 99999) == []
    assert indice.municipios() == [5001, 68001]


def test_responder_envia_solo_fragmentos_del_municipio():
    indice = indice_desde_corpus(corpus())
    cliente = ClienteFalso()
    historial = [{"role": "user", "content": "hola"}, {"role": "assistant", "content": "¿sí?"}]
    texto, recuperados = responder(
        "tarifa restaurantes", indice, 68001, "Bucaramanga", historial, cliente=cliente
    )
    assert texto.endswith("p. 25]")
    ultimo = cliente.mensajes[-1]["content"]
    assert "Municipio consultado: Bucaramanga" in ultimo
    assert "[Decreto 0040 de 2022, p. 25]" in ultimo and "Acuerdo 093" not in ultimo
    assert cliente.mensajes[0]["content"] == PROMPT_ASISTENTE
    assert len(cliente.mensajes) == 4  # sistema + historial + pregunta


def test_mensajes_sin_fragmentos_lo_dicen():
    mensajes = mensajes_consulta("algo", "Bucaramanga", [], None)
    assert "(no se recuperaron fragmentos)" in mensajes[-1]["content"]


def test_fragmentos_heredan_el_capitulo_de_la_pagina_anterior():
    from ica.asistente.rag import fragmentos_con_seccion
    from ica.extraccion.documentos import Fragmento

    paginas = [
        Fragmento(
            "d", 33, "Texto previo.\nCAPITULO VI\nIMPUESTO DE AVISOS Y TABLEROS\nArtículo 91."
        ),
        Fragmento("d", 34, "Artículo 95. Base gravable y tarifa. Tarifa fija del 15%."),
        Fragmento("d", 35, "CAPÍTULO VII. SOBRETASA BOMBERIL\nArtículo 96."),
        Fragmento("d", 36, "Tarifa del 10%.\nCAPÍTULO VIII\nIMPUESTO PREDIAL\nArtículo 103."),
    ]
    secciones = [s for _, s in fragmentos_con_seccion(paginas)]
    assert secciones == [
        "IMPUESTO DE AVISOS Y TABLEROS",
        "IMPUESTO DE AVISOS Y TABLEROS",
        "SOBRETASA BOMBERIL",
        "SOBRETASA BOMBERIL / IMPUESTO PREDIAL",
    ]


def test_busqueda_suma_el_fragmento_siguiente_del_mismo_documento():
    indice = indice_desde_corpus(corpus())
    base = indice.buscar("restaurantes", 68001, k=1)
    con_siguiente = indice.buscar("restaurantes", 68001, k=1, contiguos=1)
    assert [r.pagina for r in base] == [25]
    assert [r.pagina for r in con_siguiente] == [25, 34]
    assert con_siguiente[1].similitud == 0.0


def test_citas_no_respaldadas_detecta_articulo_como_pagina():
    from ica.asistente.rag import citas_no_respaldadas

    indice = indice_desde_corpus(corpus())
    recuperados = indice.buscar("restaurantes", 68001, k=1)
    texto = "10 por mil [Decreto 0040 de 2022, p. 25]. Se declara [Decreto 0040 de 2022, p. 282]."
    assert citas_no_respaldadas(texto, recuperados) == ["[Decreto 0040 de 2022, p. 282]"]


def test_encabezado_indica_el_orden_de_los_capitulos():
    from ica.asistente.rag import describir_seccion

    assert describir_seccion("") == ""
    assert describir_seccion("AVISOS") == " (capítulo: AVISOS)"
    assert describir_seccion("AVISOS / BOMBERIL") == (
        " (el fragmento comienza dentro del capítulo «AVISOS»; luego empieza el capítulo «BOMBERIL»)"
    )


def test_anonimizar_retira_contactos_sin_tocar_numeros_de_normas():
    from ica.asistente.rag import anonimizar

    texto = (
        "Email: concejo@hotm.il.com cel 3016743027. Conmutador (098) 2548507. "
        "Firmado C.C. No. 91.234.567. ACUERDO NO. 012 03 21 - 26 de 2021, artículo 302 10."
    )
    resultado = anonimizar(texto)
    assert "@" not in resultado and "3016743027" not in resultado
    assert "2548507" not in resultado and "91.234.567" not in resultado
    assert "Conmutador [teléfono]" in resultado and "cel [teléfono]" in resultado
    assert "ACUERDO NO. 012 03 21 - 26 de 2021, artículo 302 10." in resultado


def test_contexto_en_orden_de_lectura():
    indice = indice_desde_corpus(corpus())
    recuperados = indice.buscar("avisos tableros restaurantes", 68001, k=2)
    contexto = mensajes_consulta("x", "Bucaramanga", recuperados, None)[-1]["content"]
    assert contexto.index("p. 25]") < contexto.index("p. 34]")
