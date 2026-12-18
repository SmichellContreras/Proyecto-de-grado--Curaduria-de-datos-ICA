import pandas as pd
import pytest

from ica.datos.publicado import (
    cargar_normativo,
    cargar_recaudo,
    catalogo_archivos,
    participacion_mensual,
    presencia_por_tema,
    regimen,
    tarifas_comparadas,
)


def test_regimen_separa_2021():
    assert regimen(2020).startswith("2010-2020")
    assert regimen(2021).startswith("2021")
    serie = regimen(pd.Series([2019, 2022]))
    assert serie.iat[0] != serie.iat[1]


def test_participacion_mensual_suma_uno_por_regimen():
    filas = [
        {"anio": a, "mes": m, "recaudo_mes": 30.0 if m == 3 else 10.0}
        for a in (2019, 2022)
        for m in range(1, 13)
    ]
    filas.append({"anio": 2023, "mes": 1, "recaudo_mes": 99.0})  # año incompleto: se excluye
    part = participacion_mensual(pd.DataFrame(filas))
    assert part.groupby("regimen")["participacion"].sum().round(9).eq(1).all()
    assert part["anios"].max() == 1
    assert part.loc[part["mes"].eq(3), "participacion"].iat[0] == pytest.approx(30 / 140)


def test_tarifas_comparadas_usa_medianas_de_departamento_y_conjunto():
    municipios = pd.DataFrame({"codigo_dane": [1, 2, 3], "codigo_departamento": [68, 68, 5]})
    tarifas = pd.DataFrame(
        {
            "codigo_dane": [1, 2, 3],
            "seccion_ciiu": ["G"] * 3,
            "actividad_economica": ["Comercio"] * 3,
            "tarifa_minima_por_mil": [4.0, 5.0, 2.0],
            "tarifa_maxima_por_mil": [6.0, 10.0, 2.0],
            "estado_tarifa": ["con_tarifa"] * 3,
        }
    )
    out = tarifas_comparadas(tarifas, municipios, 1).iloc[0]
    assert out["mediana_departamento"] == 8.0
    assert out["mediana_conjunto"] == 6.0
    assert tarifas_comparadas(tarifas, municipios, 999).empty


def test_presencia_por_tema_cuenta_contemplados():
    disp = pd.DataFrame(
        {
            "codigo_dane": [1, 1, 1, 2],
            "tema": ["tarifas", "tarifas", "principios", "tarifas"],
            "elemento": ["a", "b", "c", "a"],
            "presente": ["Sí", "No", "Sí", "Sí"],
        }
    )
    out = presencia_por_tema(disp, 1).set_index("tema")
    assert out.loc["tarifas", "elementos"] == 2 and out.loc["tarifas", "contemplados"] == 1
    assert out.loc["principios", "tema_nombre"] == "Principios"


def test_conjunto_publicado_es_coherente():
    norm = cargar_normativo()
    rec = cargar_recaudo()
    if not (norm.disponible and rec.disponible):
        pytest.skip("conjunto publicado no generado")
    assert norm.municipios["codigo_dane"].is_unique
    assert set(norm.tarifas["codigo_dane"]) <= set(norm.municipios["codigo_dane"])
    assert rec.mensual["periodo"].is_unique
    cat = catalogo_archivos()
    assert cat["registros"].gt(0).all()
    tarifas = cat.set_index("archivo").loc["normativo/tarifas.csv", "registros"]
    assert tarifas == len(norm.tarifas)
