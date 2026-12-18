"""Pruebas de la lectura de la ejecución presupuestal de ingresos y de la serie de recaudo."""

from __future__ import annotations

import math

import pandas as pd
import pytest
from openpyxl import Workbook

from ica.fuentes.ejecucion_ingresos import (
    aplicar_transcripciones,
    construir_serie,
    leer_excel,
    numero,
    periodo_de_nombre,
    periodo_de_pagina,
    periodo_de_texto,
    rubro_desde_linea,
    tipo_rubro,
)


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("1.234.567,89", 1234567.89),
        ("43,800,000,000", 43_800_000_000.0),
        ("(3.143.544.052)", -3_143_544_052.0),
        ("104.350.841.000,00", 104_350_841_000.0),
        (2.5e9, 2.5e9),
        ("N/A", None),
    ],
)
def test_numero(texto, esperado):
    assert numero(texto) == esperado


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("EJECUCION PRESUPUESTAL DE INGRESOS  A DICIEMBRE 31  DE 2017", (2017, 12)),
        ("EJECUCION PRESUPUESTAL DE INGRESOS ENERO 31 DE 2012", (2012, 1)),
        ("Ejecución presupuestal a 31 de julio de 2019", (2019, 7)),
        ("EJECUCIÓN PRESUPUESTAL DE INGRESOS SEPTIEMBRE 2026", (2026, 9)),
        ("ALCALDIA DE BUCARAMANGA", None),
    ],
)
def test_periodo_de_texto(texto, esperado):
    assert periodo_de_texto(texto) == esperado


def test_periodo_de_pagina_busca_el_titulo_al_final():
    pagina = "1112003 INDUSTRIA Y COMERCIO ...\n" * 80 + "EJECUCION PRESUPUESTAL A MARZO 31 DE 2014"
    assert periodo_de_pagina(pagina) == (2014, 3)


def test_periodo_de_nombre():
    assert periodo_de_nombre("2021_05_INGRESOS_DICIEMBRE_2010.pdf") == (2010, 12)
    assert periodo_de_nombre("2021_05_Ejecucion_de_Ingresos_enero_-_abril_2012.pdf") == (2012, None)


@pytest.mark.parametrize(
    ("codigo", "concepto", "esperado"),
    [
        ("1.1.01.02.200", "Impuesto de Industria y Comercio", "total"),
        (
            "1.1.01.02.200.01.02",
            "Impuesto de industria y comercio sobre actividades",
            "detalle_ccpet",
        ),
        ("1.1.01.02.200.01", "Impuesto de industria y comercio - sobre actividades", None),
        ("TI.A.1.5.1", "Impuesto de Industria y Comercio de la vigencia actual", "componente"),
        ("11120031", "Industria y comercio vigencia anterior", "componente"),
        ("TI.A.2.2.5.3", "Industria y comercio", None),  # sanciones (no tributario)
        ("1.1.02.03.002.02", "Industria y comercio", None),
        ("1112007", "Propaganda avisos y tableros vigencia actual", None),
        ("1.2.10.02.03", "Fondo Educativo Vigencias Anteriores - 1% ICA", None),
    ],
)
def test_tipo_rubro(codigo, concepto, esperado):
    assert tipo_rubro(codigo, concepto) == esperado


def test_linea_pdf_con_columna_mes():
    r = rubro_desde_linea(
        "1112003",
        "INDUSTRIA Y COMERCIO VIGENCIA ACTUAL",
        "83.000.000.000 83.000.000.000 8.494.218.540 86.143.544.052 (3.143.544.052) 104%",
    )
    assert r.recaudo_acumulado == 86_143_544_052 and r.recaudo_mes == 8_494_218_540


def test_linea_pdf_sin_columna_mes_y_con_cifra_final():
    r = rubro_desde_linea(
        "",
        "INDUSTRIA Y COMERCIO VIGENCIA ACTUAL",
        "69,800,000,000 69,800,000,000 47,819,227,725 69% 47,341,035,447",
    )
    assert r.recaudo_acumulado == 47_819_227_725 and r.recaudo_mes is None


def test_linea_pdf_con_reduccion_presupuestal():
    r = rubro_desde_linea(
        "11120031",
        "INDUSTRIA Y COMERCIO VIGENCIA ANTERIOR",
        "23.000.000.000 10.000.000.000 13.000.000.000 484.008.908 5.506.687.934 7.493.312.066 42% 5.451.621.055",
    )
    assert r.presupuesto_definitivo == 13_000_000_000
    assert r.recaudo_acumulado == 5_506_687_934 and r.recaudo_mes == 484_008_908


def _reporte_ccpet(ruta, total_con_cifras: bool):
    wb = Workbook()
    ws = wb.active
    ws.title = "MAYO"
    ws.append(["ALCALDIA DE BUCARAMANGA"])
    ws.append(["EJECUCION PRESUPUESTAL DE INGRESOS A MAYO 31 DE 2021"])
    ws.append(
        [
            "CODIGO CCPET",
            "CONCEPTO",
            "PRESUPUESTO INICIAL 2021",
            "PRESUPUESTO FINAL 2021",
            "RECAUDOS",
            None,
        ]
    )
    ws.append([None, None, None, None, "MES", "ACUMULADO"])
    total = [300, 300, 30, 120] if total_con_cifras else [None] * 4
    ws.append(["1.1.01.02.200", "Impuesto de Industria y Comercio", *total])
    ws.append(
        ["1.1.01.02.200.01", "Impuesto de industria y comercio - sobre actividades comerciales"]
    )
    ws.append(
        [
            "1.1.01.02.200.01.01",
            "Impuesto de Industria y Comercio sobre actividades comerciales",
            200,
            200,
            20,
            80,
        ]
    )
    ws.append(
        [
            "1.1.01.02.200.01.02",
            "Impuesto de Industria y Comercio sobre actividades comerciales",
            100,
            100,
            10,
            40,
        ]
    )
    ws.append(["1.1.02.03.002.02", "Industria y comercio", 5, 5, 1, 2])
    wb.save(ruta)


@pytest.mark.parametrize("total_con_cifras", [True, False])
def test_excel_ccpet_usa_total_o_suma_del_detalle(tmp_path, total_con_cifras):
    ruta = tmp_path / "ingresos.xlsx"
    _reporte_ccpet(ruta, total_con_cifras)
    c = leer_excel(ruta).consolidado()
    assert (c["anio"], c["mes"]) == (2021, 5)
    assert c["recaudo_acumulado"] == 120 and c["recaudo_mes_reportado"] == 30
    assert c["presupuesto_definitivo"] == 300
    assert c["acumulado_vigencias_anteriores"] == 40  # detalle CCPET terminado en .02


def _reportes(filas):
    return pd.DataFrame(
        filas, columns=["archivo", "anio", "mes", "recaudo_acumulado", "recaudo_mes_reportado"]
    )


def test_serie_por_diferencia_de_acumulados_y_huecos():
    r = _reportes(
        [
            ("a", 2020, 1, 10.0, 10.0),
            ("b", 2020, 2, 25.0, 15.0),
            # marzo no tiene reporte; abril trae la columna mes, así que marzo se recupera
            ("d", 2020, 4, 60.0, 20.0),
            # mayo y junio faltan; julio no trae columna mes
            ("g", 2020, 7, 90.0, None),
        ]
    )
    s = construir_serie(r, desde="2020-01", hasta="2020-07").set_index("periodo")
    assert s.loc["2020-02", "recaudo_mes"] == 15
    assert s.loc["2020-03", "estado"] == "derivado del reporte siguiente"
    assert s.loc["2020-03", "recaudo_mes"] == 15 and s.loc["2020-04", "recaudo_mes"] == 20
    assert s.loc["2020-05", "estado"] == "sin dato" and s.loc["2020-07", "estado"] == "sin dato"
    assert math.isclose(s["recaudo_mes"].sum(), 60)


def test_serie_usa_columna_mes_si_falta_el_acumulado_anterior():
    r = _reportes([("a", 2020, 1, 10.0, 10.0), ("c", 2020, 3, 40.0, 12.0)])
    s = construir_serie(r, desde="2020-01", hasta="2020-03").set_index("periodo")
    assert s.loc["2020-02", "estado"] == "derivado del reporte siguiente"
    assert s.loc["2020-03", "recaudo_mes"] == 12


def test_hueco_de_diciembre_no_se_deriva_de_enero():
    r = _reportes([("a", 2020, 11, 100.0, 10.0), ("b", 2021, 1, 8.0, 8.0)])
    s = construir_serie(r, desde="2020-11", hasta="2021-01").set_index("periodo")
    assert s.loc["2020-12", "estado"] == "sin dato" and s.loc["2021-01", "recaudo_mes"] == 8


def test_aplicar_transcripciones():
    reportes = pd.DataFrame(
        [
            {
                "archivo": "esc.pdf",
                "anio": 2017,
                "mes": 1,
                "recaudo_acumulado": None,
                "nota": "PDF escaneado",
            }
        ]
    )
    t = pd.DataFrame(
        [
            ("esc.pdf", 2017, 1, "1112003", 100.0, 100.0, 4.0, 4.0),
            ("esc.pdf", 2017, 1, "11120031", 10.0, 10.0, 1.0, 1.0),
        ],
        columns=[
            "archivo",
            "anio",
            "mes",
            "codigo",
            "presupuesto_inicial",
            "presupuesto_definitivo",
            "recaudo_mes",
            "recaudo_acumulado",
        ],
    )
    out = aplicar_transcripciones(reportes, t)
    assert (
        len(out) == 1
        and out["recaudo_acumulado"].iat[0] == 5
        and "transcripción" in out["nota"].iat[0]
    )
    assert out["acumulado_vigencias_anteriores"].iat[0] == 1  # fila 11120031
