"""Las dos versiones de la serie mensual del recaudo del ICA que compara el experimento (OE4).

- **Curada**: ``recaudo_ica_mensual.csv``, la serie verificada al peso con los informes de la
  Secretaría de Hacienda (periodo leído del contenido de cada reporte, recaudo del mes como
  diferencia de acumulados, PDF escaneados transcritos, meses deducidos del reporte siguiente).
- **Cruda**: lo que obtiene quien lee cada reporte tal como se publica, sin esos pasos:

  1. El periodo es el que indica el nombre del archivo publicado: el mes que nombra (completo o
     abreviado) y el primer año (también «ABRIL-11»). Si no trae año, se toma el de la carpeta del sitio en que se
     publicó (el año anterior si el mes nombrado es posterior al de la publicación). Si no
     nombra un mes, el reporte no se puede ubicar y se descarta.
  2. El valor es la columna «recaudo del mes» del reporte; en enero, el acumulado (que es el
     recaudo del mes). Si el reporte no trae esa columna, el mes queda vacío.
  3. Los PDF escaneados no se transcriben y los meses sin reporte no se deducen del siguiente.
  4. Si dos archivos dicen ser del mismo mes, se usa el primero en orden alfabético.
  5. Los meses vacíos se rellenan por interpolación lineal, el tratamiento habitual de huecos.

Ambas versiones se califican contra la serie curada: la diferencia de error entre ellas se
atribuye solo a los datos con que se entrenó cada modelo.
"""

from __future__ import annotations

import re

import pandas as pd

from ica.fuentes.ejecucion_ingresos import normalizar

INICIO_MUESTRA = "2013-01"  # la serie curada no tiene meses vacíos desde aquí
ANIO_CAMBIO_REGIMEN = 2021  # retención y autorretención del ICA (Acuerdo 033 de 2020)

MESES = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7,
    "agosto": 8, "septiembre": 9, "setiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12,
    "ene": 1, "feb": 2, "mar": 3, "abr": 4, "may": 5, "jun": 6, "jul": 7, "ago": 8, "sep": 9,
    "sept": 9, "set": 9, "oct": 10, "nov": 11, "dic": 12,
}  # fmt: skip
_CARGA = re.compile(r"^(\d{4})_(\d{2})_")  # carpeta del sitio en que se publicó el archivo


def periodo_segun_nombre(archivo: str) -> pd.Period | None:
    """Periodo que indica el nombre del archivo publicado, como lo leería una persona.

    ``2021_05_INGRESOS_MARZO_2011.pdf`` -> 2011-03 (aunque el reporte es de febrero).
    """
    carga = _CARGA.match(archivo)
    nombre = normalizar(_CARGA.sub("", archivo))
    mes = next(
        (MESES[m.group(0)] for m in re.finditer(r"[a-z]+", nombre) if m.group(0) in MESES), None
    )
    if mes is None:
        return None
    anio = re.search(r"(?<!\d)(20[0-3]\d)(?!\d)", nombre)
    if anio is not None:
        return pd.Period(year=int(anio.group(1)), month=mes, freq="M")
    # Año de dos cifras justo después del mes y al final del nombre: «INGRESOS-ABRIL-11.pdf».
    corto = re.search(r"[a-z]+[\s_-]+(\d{2})\.[a-z]+$", nombre)
    if corto is not None:
        return pd.Period(year=2000 + int(corto.group(1)), month=mes, freq="M")
    if carga is None:
        return None
    anio_carga, mes_carga = int(carga.group(1)), int(carga.group(2))
    return pd.Period(year=anio_carga - (mes > mes_carga), month=mes, freq="M")


def serie_cruda(reportes: pd.DataFrame, inicio: str = INICIO_MUESTRA) -> pd.DataFrame:
    """Serie mensual por lectura directa de los reportes publicados.

    Devuelve una fila por mes con ``valor`` (tras interpolar), ``valor_leido`` (sin interpolar)
    y ``archivo``, para documentar de dónde sale cada cifra.
    """
    df = reportes.copy()
    escaneado = df["nota"].fillna("").str.startswith("PDF escaneado")
    df = df[~escaneado].assign(periodo=df["archivo"].map(periodo_segun_nombre))
    df = df.dropna(subset=["periodo"])
    enero = df["periodo"].map(lambda p: p.month == 1)
    df["recaudo_mes_reportado"] = df["recaudo_mes_reportado"].where(
        ~enero | df["recaudo_mes_reportado"].notna(), df["recaudo_acumulado"]
    )
    df = df.dropna(subset=["recaudo_mes_reportado"]).sort_values("archivo")
    df = df.drop_duplicates("periodo", keep="first").set_index("periodo")
    fin = pd.Period(df.index.max(), freq="M")
    meses = pd.period_range(inicio, fin, freq="M")
    serie = df.reindex(meses)[["recaudo_mes_reportado", "archivo"]]
    serie = serie.rename(columns={"recaudo_mes_reportado": "valor_leido"})
    serie["valor"] = serie["valor_leido"].interpolate(limit_direction="both")
    serie.index.name = "periodo"
    return serie.reset_index()


def serie_curada(mensual: pd.DataFrame, inicio: str = INICIO_MUESTRA) -> pd.DataFrame:
    df = mensual.assign(periodo=pd.PeriodIndex(mensual["periodo"], freq="M"))
    df = df[df["periodo"] >= pd.Period(inicio, freq="M")].dropna(subset=["recaudo_mes"])
    return df[["periodo", "recaudo_mes", "archivo"]].rename(columns={"recaudo_mes": "valor"})


def como_serie(df: pd.DataFrame) -> pd.Series:
    """Serie de pandas indexada por el primer día de cada mes."""
    indice = pd.PeriodIndex(df["periodo"], freq="M").to_timestamp()
    return pd.Series(df["valor"].to_numpy(dtype=float), index=indice, name="recaudo_mes")


def regimen(indice: pd.DatetimeIndex) -> pd.Series:
    """1 desde 2021 (retención del ICA, Acuerdo 033 de 2020), 0 antes."""
    return pd.Series((indice.year >= ANIO_CAMBIO_REGIMEN).astype(float), index=indice)


def diferencias(cruda: pd.DataFrame, curada: pd.DataFrame) -> pd.DataFrame:
    """Mes a mes, en qué se aparta la lectura directa de la serie curada y por qué."""
    a = cruda.set_index("periodo")
    b = curada.set_index("periodo")
    tabla = pd.DataFrame(
        {
            "curada": b["valor"],
            "cruda": a["valor"],
            "leido": a["valor_leido"],
            "archivo_curada": b["archivo"],
            "archivo_cruda": a["archivo"],
        }
    ).dropna(subset=["curada"])
    tabla["diferencia"] = tabla["cruda"] - tabla["curada"]
    tabla["motivo"] = "igual"
    distinto = tabla["diferencia"].abs() > 1
    tabla.loc[distinto & tabla["leido"].isna(), "motivo"] = "mes vacío, interpolado"
    otro = distinto & tabla["leido"].notna() & (tabla["archivo_cruda"] != tabla["archivo_curada"])
    tabla.loc[otro, "motivo"] = "periodo según el nombre del archivo"
    tabla.loc[distinto & ~tabla["motivo"].ne("igual"), "motivo"] = "columna «mes» del reporte"
    tabla.index.name = "periodo"
    return tabla.reset_index()
