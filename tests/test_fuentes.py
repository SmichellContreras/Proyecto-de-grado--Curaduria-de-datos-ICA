"""Pruebas del lector de la matriz normativa y del diagnóstico de calidad.

Se construye un libro pequeño con el mismo formato de la matriz del macroproyecto:
encabezado institucional, fila de grupos, fila de campos, municipios y pie de firmas.
"""

import pandas as pd
import pytest
from openpyxl import Workbook

from ica.curaduria.diagnostico import (
    comparar_con_verificada,
    diagnosticar,
    formas_ausencia_tarifa,
    tipo_diferencia,
)
from ica.fuentes.matriz_normativa import leer_hoja, slug

DIVIPOLA = pd.DataFrame(
    {
        "cod_mpio": ["68001", "05001", "15425"],
        "nom_mpio": ["BUCARAMANGA", "MEDELLÍN", "MACANAL"],
        "dpto": ["SANTANDER", "ANTIOQUIA", "BOYACÁ"],
    }
)


def _libro(ruta, filas, hoja="Tarifas"):
    wb = Workbook()
    ws = wb.active
    ws.title = hoja
    ws["A1"] = "UNIDADES TECNOLÓGICAS DE SANTANDER"
    grupos = [
        None,
        "IDENTIFICACIÓN DEL ACUERDO",
        None,
        None,
        None,
        None,
        "Principios",
        None,
        "Mínimo",
        "Máximo",
    ]
    campos = [
        "Código",
        "Código Dane",
        "Departamento",
        "Municipio",
        "Acuerdo",
        "Año de actualización",
        "Autonomía",
        "Equidad",
        "Construcción",
        None,
    ]
    for j, v in enumerate(grupos, start=1):
        ws.cell(row=10, column=j, value=v)
    for j, v in enumerate(campos, start=1):
        ws.cell(row=11, column=j, value=v)
    for i, fila in enumerate(filas, start=12):
        for j, v in enumerate(fila, start=1):
            ws.cell(row=i, column=j, value=v)
    wb.save(ruta)
    return ruta


@pytest.fixture
def original(tmp_path):
    return _libro(
        tmp_path / "original.xlsx",
        [
            [
                1,
                68001,
                "Santander",
                "Bucaramanga",
                "Decreto 0040 de 2022",
                2022,
                "Si",
                "no",
                4.8,
                9,
            ],
            [2, 5001, "Antioquia", "Medellín", "Acuerdo 93", 2019, "No", "Si", "7.2", 5],
            [
                3,
                15426,
                "DEPARTAMENTO DE BOYACA",
                "Macanal",
                "Acuerdo 5 de 2020",
                2020,
                "SI",
                "x",
                0,
                0,
            ],
            [
                4,
                68001,
                "Santander",
                "Bucaramanga",
                "Decreto 0040 de 2022",
                2022,
                "Si",
                "No",
                4.8,
                9,
            ],
            [0, 0, None, 0, None, None, None, None, None, None],
            [None, None, None, "Firmas", None, None, None, None, None, None],
        ],
    )


def test_slug():
    assert slug("Año de actualización") == "ano_de_actualizacion"
    assert slug("  Tarifas  ICA e-Commerce ") == "tarifas_ica_e_commerce"


def test_lector_separa_relleno_y_pie(original):
    hoja = leer_hoja(original, "Tarifas")
    assert len(hoja.datos) == 4
    assert set(hoja.descartadas["motivo"]) == {
        "Fila de relleno (código y municipio en 0)",
        "Pie de hoja (totales, firmas, revisión)",
    }
    assert {"construccion__minimo", "construccion__maximo"} <= set(hoja.datos.columns)
    assert hoja.datos.loc[0, "fila_excel"] == 12


def test_diagnostico_detecta_reglas_clave(original):
    hoja = leer_hoja(original, "Tarifas")
    reglas = set(diagnosticar({"Tarifas": hoja}, DIVIPOLA)["regla"])
    esperadas = {
        "Municipio repetido (código DANE duplicado)",
        "Código DANE inexistente en DIVIPOLA",
        "Norma sin año identificable en el texto",
        "Sí/No con mayúsculas, tildes o espacios no estándar",
        "Valor fuera del dominio Sí/No",
        "Tarifa almacenada como texto",
        "Tarifa mínima mayor que la máxima",
    }
    assert esperadas <= reglas


@pytest.mark.parametrize(
    ("original", "verificado", "tipo"),
    [
        ("Si", "Si", None),
        ("si ", "Si", "Solo mayúsculas, tildes o espacios"),
        ("No", "Si", "Valor distinto"),
        (None, "Si", "Faltante en la original"),
        ("7.2", 7.2, "Mismo número, distinto formato"),
    ],
)
def test_tipo_diferencia(original, verificado, tipo):
    assert tipo_diferencia(original, verificado) == tipo


def test_comparacion_por_codigo_dane(original, tmp_path):
    verificada = _libro(
        tmp_path / "verificada.xlsx",
        [
            [1, 5001, "Antioquia", "Medellín", "Acuerdo 93 de 2023", 2023, "Si", "Si", 7.2, 5],
            [
                2,
                68001,
                "Santander",
                "Bucaramanga",
                "Decreto 0040 de 2022",
                2022,
                "Si",
                "No",
                4.8,
                9,
            ],
        ],
    )
    detalle, resumen = comparar_con_verificada(
        leer_hoja(original, "Tarifas"), leer_hoja(verificada, "Tarifas")
    )
    assert resumen["municipios_comparados"].iat[0] == 2
    medellin = detalle[detalle["codigo_dane"] == 5001].set_index("columna")["tipo"]
    assert medellin["principios__autonomia"] == "Valor distinto"
    assert medellin["construccion__minimo"] == "Mismo número, distinto formato"


def test_ausencia_de_tarifa_en_varias_formas(tmp_path):
    ruta = _libro(
        tmp_path / "ausencia.xlsx",
        [
            [1, 68001, "Santander", "Bucaramanga", "Decreto 0040 de 2022", 2022, "Si", "Si", 0, 0],
            [2, 5001, "Antioquia", "Medellín", "Acuerdo 93 de 2023", 2023, "Si", "Si", "N/A", "NG"],
            [3, 15425, "Boyacá", "Macanal", "Acuerdo 5 de 2020", 2020, "Si", "Si", 4, None],
        ],
    )
    formas = formas_ausencia_tarifa(leer_hoja(ruta, "Tarifas"))
    assert formas.to_dict() == {"0": 2, "N/A": 1, "NG": 1, "(vacío)": 1}
