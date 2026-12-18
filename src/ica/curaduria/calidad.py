"""Indicadores de calidad de datos según las dimensiones de Wang y Strong (1996).

Se calculan cuatro dimensiones medibles de forma automática:

- Completitud: proporción de celdas requeridas con valor.
- Exactitud (validez): proporción de registros que cumplen dominio y rangos del esquema.
- Consistencia: proporción de registros sin llave duplicada y, en recaudo, coherencia
  entre fuentes para un mismo periodo.
- Actualidad: rezago, en años, entre el último periodo disponible y el año de referencia.

Los puntajes van de 0 a 1 y permiten comparar el estado de los datos antes y después
de la curaduría (insumo de OE1 y OE4).
"""

from __future__ import annotations

from datetime import date

import pandas as pd

from ica.datos.esquema import Tabla, validar


def completitud(df: pd.DataFrame, tabla: Tabla) -> float:
    requeridos = [c.nombre for c in tabla.campos if c.requerido and c.nombre in df.columns]
    if df.empty or not requeridos:
        return 0.0
    return float(df[requeridos].notna().to_numpy().mean())


def exactitud(df: pd.DataFrame, tabla: Tabla) -> float:
    if df.empty:
        return 0.0
    hallazgos = validar(df, tabla)
    reglas = hallazgos[~hallazgos["regla"].isin(["valor requerido vacío", "llave duplicada"])]
    errores = reglas["registros"].sum()
    celdas = len(df) * max(len(tabla.campos), 1)
    return float(max(0.0, 1 - errores / celdas))


def consistencia(df: pd.DataFrame, tabla: Tabla) -> float:
    llave = [k for k in tabla.llave if k in df.columns]
    if df.empty or len(llave) < len(tabla.llave):
        return 0.0
    return float(1 - df.duplicated(subset=llave).mean())


def actualidad(
    df: pd.DataFrame, columna_anio: str = "anio", referencia: int | None = None
) -> float:
    """1.0 si hay datos del año anterior al de referencia; decrece 0.2 por cada año de rezago."""
    if df.empty or columna_anio not in df.columns:
        return 0.0
    referencia = referencia or date.today().year
    ultimo = pd.to_numeric(df[columna_anio], errors="coerce").max()
    rezago = max(0, referencia - 1 - int(ultimo))
    return float(max(0.0, 1 - 0.2 * rezago))


def perfil_calidad(df: pd.DataFrame, tabla: Tabla, columna_anio: str = "anio") -> dict[str, float]:
    return {
        "Completitud": completitud(df, tabla),
        "Exactitud": exactitud(df, tabla),
        "Consistencia": consistencia(df, tabla),
        "Actualidad": actualidad(df, columna_anio),
    }


def diferencias_entre_fuentes(recaudo: pd.DataFrame, tolerancia: float = 0.01) -> pd.DataFrame:
    """Periodos en que Hacienda y CHIP reportan cifras que difieren más que la tolerancia relativa."""
    if recaudo.empty or recaudo["fuente"].nunique() < 2:
        return pd.DataFrame()
    pivote = recaudo.pivot_table(
        index=["fecha", "concepto"], columns="fuente", values="valor_corriente_cop", aggfunc="sum"
    ).dropna()
    if not {"hacienda", "chip"} <= set(pivote.columns):
        return pd.DataFrame()
    pivote["diferencia_relativa"] = (pivote["hacienda"] - pivote["chip"]).abs() / pivote["chip"]
    return pivote[pivote["diferencia_relativa"] > tolerancia].reset_index()
