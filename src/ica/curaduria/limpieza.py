"""Transformaciones de limpieza y estandarización con registro de trazabilidad.

Cada transformación se aplica a través de :class:`Bitacora`, que guarda qué se hizo,
sobre qué tabla y cuántos registros cambiaron. La bitácora se publica junto al conjunto
de datos como evidencia del proceso de curaduría (ciclo DCC: transformación y trazabilidad).
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

import pandas as pd


@dataclass
class Bitacora:
    registros: list[dict] = field(default_factory=list)

    def aplicar(
        self,
        df: pd.DataFrame,
        paso: str,
        funcion: Callable[[pd.DataFrame], pd.DataFrame],
        tabla: str,
    ) -> pd.DataFrame:
        antes = len(df)
        resultado = funcion(df.copy())
        modificados = _filas_modificadas(df, resultado)
        self.registros.append(
            {
                "marca_tiempo": datetime.now().isoformat(timespec="seconds"),
                "tabla": tabla,
                "paso": paso,
                "filas_antes": antes,
                "filas_despues": len(resultado),
                "filas_modificadas": modificados,
            }
        )
        return resultado

    def como_dataframe(self) -> pd.DataFrame:
        return pd.DataFrame(self.registros)


def _filas_modificadas(antes: pd.DataFrame, despues: pd.DataFrame) -> int:
    if len(antes) != len(despues) or list(antes.columns) != list(despues.columns):
        return abs(len(antes) - len(despues))
    a = antes.reset_index(drop=True).astype(str)
    d = despues.reset_index(drop=True).astype(str)
    return int((a != d).any(axis=1).sum())


# ---------------------------------------------------------------------------
# Funciones atómicas reutilizables
# ---------------------------------------------------------------------------


def normalizar_texto(valor: object) -> object:
    """Recorta espacios, unifica mayúsculas y elimina dobles espacios. Conserva tildes."""
    if not isinstance(valor, str):
        return valor
    valor = unicodedata.normalize("NFC", valor)
    valor = re.sub(r"\s+", " ", valor).strip()
    return valor.capitalize()


def a_numero(valor: object) -> float | None:
    """Convierte cifras con formato colombiano ('$ 1.234.567,89') a float."""
    if valor is None or (isinstance(valor, float) and pd.isna(valor)):
        return None
    if isinstance(valor, (int, float)):
        return float(valor)
    texto = re.sub(r"[^\d,.\-]", "", str(valor))
    if not texto:
        return None
    if "," in texto and "." in texto:
        texto = texto.replace(".", "").replace(",", ".")
    elif "," in texto:
        texto = texto.replace(",", ".")
    elif texto.count(".") > 1:
        texto = texto.replace(".", "")
    try:
        return float(texto)
    except ValueError:
        return None


def tarifa_a_por_mil(valor: object) -> float | None:
    """Unifica tarifas expresadas como '7 x 1000', '0,7 %' o '7‰' a valor por mil."""
    if valor is None or (isinstance(valor, float) and pd.isna(valor)):
        return None
    texto = str(valor).lower()
    numero = a_numero(texto.split("x")[0] if "x" in texto else texto)
    if numero is None:
        return None
    return numero * 10 if "%" in texto else numero


def eliminar_duplicados(df: pd.DataFrame, llave: list[str]) -> pd.DataFrame:
    return df.drop_duplicates(subset=llave, keep="last")


def deflactar(df: pd.DataFrame, ipc: pd.DataFrame, anio_base: int) -> pd.DataFrame:
    """Agrega ``valor_constante_cop`` usando un IPC anual (columnas ``anio``, ``indice``)."""
    base = ipc.loc[ipc["anio"] == anio_base, "indice"].iloc[0]
    df = df.merge(ipc[["anio", "indice"]], on="anio", how="left")
    df["valor_constante_cop"] = df["valor_corriente_cop"] * base / df["indice"]
    return df.drop(columns="indice")
