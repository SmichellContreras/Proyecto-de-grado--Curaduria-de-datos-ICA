"""Construye la serie mensual del recaudo del ICA de Bucaramanga.

Entrada:  data/raw/bucaramanga/ejecucion_ingresos (reportes oficiales; ver
          scripts/descargar_fuentes_bucaramanga.py) y la transcripción verificada de los tres
          PDF escaneados de 2017 (data/external/transcripciones).
Salida:   data/processed/recaudo/
            recaudo_ica_mensual.csv          serie mensual con el origen de cada dato
            recaudo_ica_anual.csv            cierres anuales y ejecución frente al presupuesto
            reportes_ejecucion_ingresos.csv  lo leído de cada reporte (trazabilidad)
            diccionario_datos.md
          reports/fase2/contraste_informes_hacienda.csv

Uso: python scripts/construir_serie_recaudo.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))
sys.path.insert(0, str(RAIZ / "scripts"))

from descargar_fuentes_bucaramanga import nombre_local  # noqa: E402

from ica.fuentes.ejecucion_ingresos import (  # noqa: E402
    aplicar_transcripciones,
    construir_serie,
    leer_carpeta,
)

ORIGEN = RAIZ / "data" / "raw" / "bucaramanga" / "ejecucion_ingresos"
TRANSCRIPCION = (
    RAIZ / "data" / "external" / "transcripciones" / "ejecucion_ingresos_2017_escaneados.csv"
)
SALIDA = RAIZ / "data" / "processed" / "recaudo"
REPORTES = RAIZ / "reports" / "fase2"

# Cifras de ICA (vigencia actual + anterior) publicadas en los informes de gestión de la
# Secretaría de Hacienda, para contrastar la serie con una segunda fuente oficial.
INFORMES = [
    ("situacion_financiera_2017.pdf", "2017-12", 111_023_074_042 + 6_235_890_884, "p. 1"),
    (
        "gestion_2018_diciembre.pdf",
        "2018-10",
        103_272_520_175 + 5_642_923_230,
        "p. 7 (corte 31-oct-2018)",
    ),
    ("gestion_2021_diciembre.pdf", "2021-12", 203_495_367_900, "p. 2"),
    ("gestion_2023_t4.pdf", "2023-12", 261_179_379_481, "p. 23"),
    ("gestion_2024_t4.pdf", "2024-12", 254_190_000_000, "p. 29 (en millones)"),
    ("gestion_2025_t4.pdf", "2025-12", 262_514_000_000, "p. 26 (en millones)"),
]

DICCIONARIO = """# Recaudo del impuesto de industria y comercio (ICA) · Bucaramanga

Fuente: Alcaldía de Bucaramanga, Secretaría de Hacienda, ejecución presupuestal de ingresos
(<https://www.bucaramanga.gov.co/transparencia/ejecucion-presupuestal/>). Cifras en pesos
corrientes. ICA = vigencia actual + vigencias anteriores (rubros 1112003 y 11120031 hasta 2018;
TI.A.1.5 en 2019-2020; 1.1.01.02.200 desde 2021). No incluye avisos y tableros, sobretasa
bomberil ni sanciones e intereses.

## recaudo_ica_mensual.csv

| Campo | Descripción |
|---|---|
| periodo | Año-mes (AAAA-MM) |
| anio, mes | Año y mes |
| recaudo_mes | Recaudo del mes, en pesos |
| recaudo_acumulado | Recaudo acumulado del año al cierre del mes |
| presupuesto_inicial, presupuesto_definitivo | Presupuesto del ICA para el año, según el reporte |
| acumulado_vigencias_anteriores | Parte del acumulado que corresponde a impuesto de años anteriores (cartera) |
| estado | Cómo se obtuvo `recaudo_mes`: `acumulado de enero`, `diferencia de acumulados`, `derivado del reporte siguiente` (acumulado(m+1) − mes(m+1)), `columna mes del reporte` o `sin dato` |
| origen_acumulado | `reporte del mes` o `derivado del reporte siguiente` |
| recaudo_mes_reportado | Columna «mes» del reporte, cuando existe (control) |
| diferencia_vs_columna_mes | `recaudo_mes` − `recaudo_mes_reportado` |
| archivo | Reporte oficial del que sale la cifra |
| formato | xlsx, xls o pdf |
| rubros_usados | Códigos presupuestales sumados |
| nota | Observaciones de lectura |

## recaudo_ica_anual.csv

| Campo | Descripción |
|---|---|
| anio | Año |
| recaudo_anual | Acumulado a diciembre |
| presupuesto_definitivo | Presupuesto definitivo a diciembre |
| vigencias_anteriores | Recaudo del año por impuesto de años anteriores (cartera) |
| vigencia_actual | recaudo_anual − vigencias_anteriores |
| ejecucion | recaudo_anual / presupuesto_definitivo |
| meses_con_dato | Meses con `recaudo_mes` disponible (de 12) |
| variacion_anual | Cambio porcentual frente al año anterior |
"""


def main() -> int:
    reportes = leer_carpeta(ORIGEN)
    reportes = aplicar_transcripciones(reportes, pd.read_csv(TRANSCRIPCION))
    urls = {
        nombre_local(u): u.strip()
        for u in (ORIGEN / "_urls.txt").read_text(encoding="utf-8").splitlines()
        if u.strip()
    }
    reportes["url"] = reportes["archivo"].map(urls)
    reportes = reportes.sort_values(["anio", "mes", "archivo"], na_position="last")

    serie = construir_serie(reportes)
    columnas = [
        "periodo", "anio", "mes", "recaudo_mes", "recaudo_acumulado", "presupuesto_inicial",
        "presupuesto_definitivo", "acumulado_vigencias_anteriores", "estado", "origen_acumulado", "recaudo_mes_reportado",
        "diferencia_vs_columna_mes", "archivo", "formato", "rubros_usados", "nota",
    ]  # fmt: skip
    serie = serie[columnas]

    dic = serie[serie["mes"] == 12].set_index("anio")
    anual = pd.DataFrame({
        "recaudo_anual": dic["recaudo_acumulado"],
        "presupuesto_definitivo": dic["presupuesto_definitivo"],
        "vigencias_anteriores": dic["acumulado_vigencias_anteriores"],
    })  # fmt: skip
    anual["vigencia_actual"] = anual["recaudo_anual"] - anual["vigencias_anteriores"]
    anual["ejecucion"] = (anual["recaudo_anual"] / anual["presupuesto_definitivo"]).round(4)
    anual["meses_con_dato"] = serie.groupby("anio")["recaudo_mes"].count()
    anual["variacion_anual"] = anual["recaudo_anual"].pct_change().round(4)
    anual = anual.reset_index()

    contraste = pd.DataFrame(INFORMES, columns=["informe", "periodo", "ica_informe", "ubicacion"])
    contraste = contraste.merge(serie[["periodo", "recaudo_acumulado"]], on="periodo", how="left")
    contraste["diferencia"] = contraste["recaudo_acumulado"] - contraste["ica_informe"]
    contraste["diferencia_pct"] = (contraste["diferencia"] / contraste["ica_informe"] * 100).round(
        3
    )

    SALIDA.mkdir(parents=True, exist_ok=True)
    REPORTES.mkdir(parents=True, exist_ok=True)
    serie.to_csv(SALIDA / "recaudo_ica_mensual.csv", index=False)
    anual.to_csv(SALIDA / "recaudo_ica_anual.csv", index=False)
    reportes.to_csv(SALIDA / "reportes_ejecucion_ingresos.csv", index=False)
    (SALIDA / "diccionario_datos.md").write_text(DICCIONARIO, encoding="utf-8")
    contraste.to_csv(REPORTES / "contraste_informes_hacienda.csv", index=False)

    print(
        f"Reportes leídos: {len(reportes)} · con cifras de ICA: {reportes['recaudo_acumulado'].notna().sum()}"
    )
    print(
        f"Serie {serie['periodo'].iat[0]} a {serie['periodo'].iat[-1]}: {serie['recaudo_mes'].notna().sum()} de {len(serie)} meses"
    )
    print(serie["estado"].value_counts().to_string())
    print("Sin dato:", ", ".join(serie.loc[serie["estado"] == "sin dato", "periodo"]))
    print(
        "Máxima diferencia frente a los informes de gestión:",
        f"{contraste['diferencia_pct'].abs().max():.3f} %",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
