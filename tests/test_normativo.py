"""Pruebas de la curaduría de la matriz normativa (fase 2)."""

import pandas as pd
import pytest
from test_fuentes import _libro

from ica.curaduria.normativo import (
    _valor_tarifa,
    clave_municipio,
    coinciden,
    curar_matriz,
    parsear_norma,
    preparar_divipola,
    resolver_identificacion,
    si_no,
    texto,
)
from ica.datos.esquema import validar
from ica.datos.esquema_normativo import TABLAS_NORMATIVAS
from ica.fuentes.matriz_normativa import leer_hoja

DIVIPOLA = pd.DataFrame(
    {
        "cod_mpio": ["68001", "05001", "15425", "68013", "97001", "97161"],
        "nom_mpio": ["BUCARAMANGA", "MEDELLÍN", "MACANAL", "AGUADA", "MITÚ", "CARURÚ"],
        "dpto": ["SANTANDER", "ANTIOQUIA", "BOYACÁ", "SANTANDER", "VAUPÉS", "VAUPÉS"],
    }
)


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [
        ("si", "Sí"),
        (" SI ", "Sí"),
        ("Sí", "Sí"),
        ("no", "No"),
        ("NO", "No"),
        ("105", None),
        (None, None),
    ],
)
def test_si_no(valor, esperado):
    assert si_no(valor) == esperado


def test_texto_limpia_artefactos_de_excel():
    assert texto("Acuerdo 009_x000D_\n de 2024 ") == "Acuerdo 009 de 2024"
    assert texto(76.0) == "76"


def test_claves_y_coincidencias():
    assert (
        clave_municipio("Cartagena de Indias, Distrito Turístico y Capital")
        == "cartagena de indias"
    )
    assert clave_municipio("Bogotá D.C") == clave_municipio("BOGOTÁ, D.C.") == "bogota"
    assert coinciden("cali", "santiago de cali")
    assert coinciden("quinbaya", "quimbaya")
    assert not coinciden("mitu", "caruru")


@pytest.mark.parametrize(
    ("texto_norma", "tipo", "numero", "anio", "varias"),
    [
        ("Decreto 0040 de 2022", "Decreto", "40", 2022, False),
        ("Acuerdo No. 007 de 15 de junio de 2023", "Acuerdo", "7", 2023, False),
        ("Acuerdo No 19 de 2021 Decreto No 10 de 2022", "Decreto", "10", 2022, True),
        ("Acuerdo N°008 de 2020 (10 de diciembre de 2020)", "Acuerdo", "8", 2020, False),
        ("029 de 28 Noviembre de 2020", None, "29", 2020, False),
        ("Acuerdo No 006", "Acuerdo", "6", None, False),
    ],
)
def test_parsear_norma(texto_norma, tipo, numero, anio, varias):
    assert parsear_norma(texto_norma) == {
        "tipo_norma": tipo, "numero_norma": numero, "anio_norma": anio, "varias_normas": varias,
    }  # fmt: skip


def test_resolver_identificacion():
    datos = pd.DataFrame(
        {
            "codigo_dane": [68001, 15426, 13, 97001, 99999],
            "municipio": ["Bucaramanga", "Macanal", "Aguada", "Carurú", "Inventado"],
            "departamento": ["Santander", "Boyacá", "Santander", "Vaupés", "X"],
        }
    )
    r = resolver_identificacion(datos, preparar_divipola(DIVIPOLA))
    assert r["codigo_dane"].tolist()[:4] == ["68001", "15425", "68013", "97161"]
    assert pd.isna(r["codigo_dane"].iat[4])
    assert r["estado_identificacion"].tolist() == [
        "valido", "corregido_por_nombre", "corregido_por_nombre", "corregido_por_nombre", "sin_resolver",
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [(7.2, (7.2, None)), ("7.2", (7.2, None)), (0, (None, "0")), ("NG", (None, "NG")),
     (None, (None, "(vacío)")), ("3%", (3.0, "3%"))],
)  # fmt: skip
def test_valor_tarifa(valor, esperado):
    assert _valor_tarifa(valor) == esperado


def test_curaduria_completa(tmp_path):
    ruta = _libro(tmp_path / "matriz.xlsx", [
        [1, 68001, "Santander", "Bucaramanga", "Decreto 0040 de 2022", 2022, "si", "No", 4.8, 9],
        [2, 5001, "Antioquia", "Medellín", "Acuerdo 93 de 2023", 2023, "SI", "x", "NG", "NG"],
        [3, 15426, "Boyaca", "Macanal", "Acuerdo 5 de 2020", 2020, "No", "no", 0, 0],
        [4, 68001, "Santander", "Bucaramanga", "Decreto 0040 de 2022", 2022, "Si", "Si", None, None],
    ])  # fmt: skip
    c = curar_matriz({"Tarifas": leer_hoja(ruta, "Tarifas")}, DIVIPOLA)
    assert c.municipios["codigo_dane"].tolist() == ["05001", "15425", "68001"]
    tarifas = c.tarifas.set_index("codigo_dane")["estado_tarifa"].to_dict()
    assert tarifas == {"05001": "no_sujeta", "15425": "sin_dato", "68001": "con_tarifa"}
    assert set(c.caracteristicas["valor"]) <= {"Sí", "No"}
    assert "Valor fuera del dominio Sí/No: se deja vacío" in set(c.cambios["regla"])
    assert c.cambios["regla"].str.startswith("Registro duplicado excluido").any()
    for nombre, df in c.tablas().items():
        assert validar(df, TABLAS_NORMATIVAS[nombre]).empty, nombre
