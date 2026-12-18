"""Lectura de la matriz normativa del ICA elaborada en el macroproyecto DIE-PI-001-126 (UTS).

La matriz es un libro de Excel con una hoja por tema (principios, elementos del tributo,
tarifas, exenciones, etc.) y una fila por municipio. Cada hoja comparte el mismo formato:

- Filas 1 a 8: encabezado institucional.
- Fila de grupos (normalmente la 10): agrupa columnas, p. ej. "Tarifas Actividades Económicas".
- Fila de campos (normalmente la 11): nombre de cada columna, p. ej. "Construcción".
- Debajo: un registro por municipio y, al final, filas de totales y firmas.

Este módulo convierte cada hoja en un DataFrame con nombres de columna estables y sin
modificar ningún valor. La limpieza ocurre después (fase 2); aquí solo se lee y se
conserva la fila de Excel de origen para la trazabilidad.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

# Nombre de hoja -> tema. Las hojas "_Limpieza" son copias de trabajo de la hoja base.
TEMAS = {
    "Principios": "principios",
    "Elementos del tributo": "elementos_tributo",
    "Actividades No Sujetas": "actividades_no_sujetas",
    "Deducciones y Exclusiones": "deducciones_exclusiones",
    "Exenciones e Incentivos": "exenciones_incentivos",
    "Tarifas": "tarifas",
    "Econonmía Digital": "economia_digital",
    "Territorialidad": "territorialidad",
    "S_Financiero": "sector_financiero",
    "RST": "regimen_simple",
    "Regimen Preferencial": "regimen_preferencial",
    "Avisos y Tableros": "avisos_tableros",
    "Sobretasa Bomberil": "sobretasa_bomberil",
}

# Encabezados de identificación del acuerdo -> nombre estandarizado.
COLUMNAS_ID = {
    "codigo": "consecutivo",
    "codigo dane": "codigo_dane",
    "departamento": "departamento",
    "municipio": "municipio",
    "acuerdo": "acuerdo",
    "ano de actualizacion": "anio_actualizacion",
}
ID = list(COLUMNAS_ID.values())

# Textos que indican que la fila ya no es un municipio sino el pie de la hoja.
_PIE = re.compile(r"^(total|firmas|nombre:|fecha y hora|revis[oó]|aprob[oó]|elabor[oó])", re.I)


def slug(texto: object) -> str:
    """Convierte un encabezado en un identificador: minúsculas, sin tildes, con guiones bajos."""
    texto = unicodedata.normalize("NFKD", str(texto)).encode("ascii", "ignore").decode()
    texto = re.sub(r"[^a-zA-Z0-9]+", "_", texto.lower()).strip("_")
    return texto or "sin_nombre"


def _sin_tildes(texto: object) -> str:
    return (
        unicodedata.normalize("NFKD", str(texto)).encode("ascii", "ignore").decode().lower().strip()
    )


@dataclass
class HojaMatriz:
    """Una hoja leída: registros de municipios, filas descartadas y diccionario de columnas.

    ``descartadas`` conserva las filas que no corresponden a un municipio, con el motivo,
    para que el diagnóstico pueda contarlas y la curaduría documentar su exclusión.
    """

    nombre: str
    tema: str
    datos: pd.DataFrame
    descartadas: pd.DataFrame  # mismas columnas + "motivo"
    columnas: pd.DataFrame  # columna, grupo, campo, columna_excel

    @property
    def campos(self) -> list[str]:
        """Columnas temáticas (todo lo que no es identificación ni trazabilidad)."""
        return [c for c in self.datos.columns if c not in ID and c != "fila_excel"]


def _fila_campos(crudo: pd.DataFrame) -> int:
    for i in range(6, min(20, len(crudo))):
        valores = crudo.iloc[i].map(_sin_tildes)
        if (valores == "codigo dane").any():
            return i
    raise ValueError("No se encontró la fila de encabezados ('Código Dane').")


def _nombres(grupos: pd.Series, campos: pd.Series) -> pd.DataFrame:
    """Combina la fila de grupos (propagada a la derecha) con la fila de campos."""
    grupo_actual, ultimo_campo, filas, usados = "", "", [], {}
    for j, (g, c) in enumerate(zip(grupos, campos, strict=True)):
        grupo_celda = str(g).strip() if pd.notna(g) else ""
        campo = str(c).strip() if pd.notna(c) else ""
        # Patrón de rangos (hoja Tarifas): "Mínimo/Máximo" en la fila de grupos y el sector
        # solo sobre la columna del mínimo. Se nombra <sector>__minimo / <sector>__maximo.
        if _sin_tildes(grupo_celda) in ("minimo", "maximo"):
            campo = campo or ultimo_campo
            ultimo_campo = campo
            nombre = f"{slug(campo)}__{slug(grupo_celda)}"
            filas.append(
                {"columna": nombre, "grupo": grupo_celda, "campo": campo, "columna_excel": j + 1}
            )
            usados[nombre] = 1
            continue
        if grupo_celda:
            grupo_actual = grupo_celda
        ultimo_campo = campo or ultimo_campo
        clave = _sin_tildes(campo)
        if clave in COLUMNAS_ID:
            nombre = COLUMNAS_ID[clave]
        elif j == 0 and not campo:
            nombre = "consecutivo"
        elif not campo and not grupo_actual:
            nombre = f"col_{j + 1}"
        else:
            base = slug(grupo_actual) if grupo_actual else ""
            nombre = f"{base}__{slug(campo)}" if base and campo else slug(campo or grupo_actual)
        if nombre in usados:
            usados[nombre] += 1
            nombre = f"{nombre}_{usados[nombre]}"
        else:
            usados[nombre] = 1
        filas.append(
            {"columna": nombre, "grupo": grupo_actual, "campo": campo, "columna_excel": j + 1}
        )
    return pd.DataFrame(filas)


def leer_hoja(ruta: Path | str, hoja: str) -> HojaMatriz:
    # keep_default_na=False: textos como "N/A" o "NA" son datos de la fuente y no deben
    # convertirse en nulos al leer; solo las celdas realmente vacías quedan como NaN.
    crudo = pd.read_excel(
        ruta,
        sheet_name=hoja,
        header=None,
        dtype=object,
        keep_default_na=False,
        na_values=[""],
        engine="openpyxl",
    )
    i_campos = _fila_campos(crudo)
    grupos = crudo.iloc[i_campos - 1] if i_campos > 0 else pd.Series([None] * crudo.shape[1])
    columnas = _nombres(grupos, crudo.iloc[i_campos])

    cuerpo = crudo.iloc[i_campos + 1 :].copy()
    cuerpo.columns = columnas["columna"].tolist()
    cuerpo.insert(0, "fila_excel", cuerpo.index + 1)
    cuerpo = cuerpo.dropna(how="all", subset=[c for c in cuerpo.columns if c != "fila_excel"])

    # Filas que no son municipios: pie de hoja, filas sin identificación y filas de relleno
    # (código DANE y municipio en 0, plantillas sin diligenciar).
    primeras = [c for c in ID if c in cuerpo.columns]
    es_pie = cuerpo[primeras].astype(str).apply(lambda s: s.str.strip().str.match(_PIE)).any(axis=1)
    sin_id = cuerpo[["codigo_dane", "municipio"]].isna().all(axis=1)
    relleno = pd.to_numeric(cuerpo["codigo_dane"], errors="coerce").eq(0) & cuerpo[
        "municipio"
    ].astype(str).str.strip().isin(["0", "0.0", "nan"])
    motivo = pd.Series(pd.NA, index=cuerpo.index, dtype="object")
    motivo[relleno] = "Fila de relleno (código y municipio en 0)"
    motivo[sin_id] = "Fila sin código DANE ni municipio"
    motivo[es_pie] = "Pie de hoja (totales, firmas, revisión)"

    descartadas = cuerpo[motivo.notna()].assign(motivo=motivo[motivo.notna()])
    datos = cuerpo[motivo.isna()].reset_index(drop=True)

    tema = TEMAS.get(hoja, slug(hoja))
    return HojaMatriz(hoja, tema, datos, descartadas, columnas)


def hojas_del_libro(ruta: Path | str) -> list[str]:
    return pd.ExcelFile(ruta).sheet_names


def leer_matriz(ruta: Path | str, incluir_copias: bool = False) -> dict[str, HojaMatriz]:
    """Lee todas las hojas temáticas. Por defecto omite las copias "_Limpieza"."""
    resultado = {}
    for hoja in hojas_del_libro(ruta):
        if not incluir_copias and "limpi" in hoja.lower():
            continue
        resultado[hoja] = leer_hoja(ruta, hoja)
    return resultado
