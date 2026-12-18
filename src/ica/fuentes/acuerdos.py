"""Inventario de los acuerdos municipales en PDF (OE1).

Para cada archivo registra tamaño, número de páginas, si tiene capa de texto o es un
escaneo (requiere OCR) y la carpeta de origen, que en la colección de la codirectora
identifica el departamento y el municipio. El inventario es el insumo para planear la
extracción asistida por LLM de la fase 2.
"""

from __future__ import annotations

import hashlib
import logging
import re
import unicodedata
from pathlib import Path

import pandas as pd
from pypdf import PdfReader

logging.getLogger("pypdf").setLevel(logging.ERROR)

# Una página con menos caracteres extraíbles que este umbral se considera imagen.
MIN_CARACTERES_PAGINA = 200
PAGINAS_MUESTRA = 5


def _norm(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", texto.lower()).strip()


def _sha1(ruta: Path, bloque: int = 1 << 20) -> str:
    h = hashlib.sha1()
    with ruta.open("rb") as fh:
        while chunk := fh.read(bloque):
            h.update(chunk)
    return h.hexdigest()


def analizar_pdf(ruta: Path, paginas_muestra: int = PAGINAS_MUESTRA) -> dict:
    """Abre el PDF y estima si tiene texto extraíble a partir de una muestra de páginas."""
    info = {
        "paginas": None,
        "cifrado": False,
        "caracteres_por_pagina": None,
        "tipo_contenido": None,
        "error": None,
    }
    try:
        lector = PdfReader(str(ruta))
        info["cifrado"] = lector.is_encrypted
        if lector.is_encrypted:
            lector.decrypt("")
        n = len(lector.pages)
        info["paginas"] = n
        indices = sorted({0, n // 2, n - 1, *range(min(paginas_muestra, n))}) if n else []
        largos = [len((lector.pages[i].extract_text() or "").strip()) for i in indices]
        promedio = sum(largos) / len(largos) if largos else 0
        info["caracteres_por_pagina"] = round(promedio)
        con_texto = sum(lg >= MIN_CARACTERES_PAGINA for lg in largos)
        if con_texto == len(largos):
            info["tipo_contenido"] = "texto"
        elif con_texto == 0:
            info["tipo_contenido"] = "escaneado"
        else:
            info["tipo_contenido"] = "mixto"
    except Exception as error:  # PDF dañado o con formato no estándar
        info["error"] = f"{type(error).__name__}: {error}"[:200]
    return info


def inventariar(directorio: Path, raiz_relativa: Path | None = None) -> pd.DataFrame:
    """Recorre el directorio y devuelve una fila por archivo (PDF y otros formatos)."""
    raiz_relativa = raiz_relativa or directorio
    filas = []
    for ruta in sorted(p for p in directorio.rglob("*") if p.is_file()):
        relativa = ruta.relative_to(raiz_relativa)
        partes = relativa.parts[:-1]
        fila = {
            "archivo": relativa.as_posix(),
            "nombre": ruta.name,
            "carpeta_1": partes[0] if len(partes) > 0 else "",
            "carpeta_2": partes[1] if len(partes) > 1 else "",
            "extension": ruta.suffix.lower(),
            "tamano_mb": round(ruta.stat().st_size / 1e6, 3),
            "sha1": _sha1(ruta),
        }
        if fila["extension"] == ".pdf":
            fila.update(analizar_pdf(ruta))
        filas.append(fila)
    df = pd.DataFrame(filas)
    if not df.empty:
        df["duplicado_exacto"] = df["sha1"].duplicated(keep=False)
    return df


def anio_en_nombre(nombre: str) -> int | None:
    m = re.search(r"(19[89]\d|20[0-3]\d)", nombre)
    return int(m.group(1)) if m else None


def asociar_municipio(inventario: pd.DataFrame, divipola: pd.DataFrame) -> pd.DataFrame:
    """Intenta identificar el municipio de cada archivo por el nombre de carpeta o de archivo.

    Busca el nombre oficial (DIVIPOLA) dentro de la ruta normalizada; si hay varios
    candidatos prefiere el que también coincide con el departamento de la ruta.
    """
    ref = divipola.assign(
        _mpio=divipola["nom_mpio"].map(_norm).str.replace(r"\s*d c$", "", regex=True),
        _dpto=divipola["dpto"].map(_norm),
    )
    por_codigo = ref.assign(_cod=pd.to_numeric(ref["cod_mpio"], errors="coerce")).set_index("_cod")
    codigos, nombres, metodos = [], [], []
    for ruta in inventario["archivo"]:
        # Convención de la colección: el archivo empieza por el código DANE ("68001_ACUERDO-…").
        prefijo = re.match(r"^(\d{4,5})_", Path(ruta).name)
        if prefijo and int(prefijo.group(1)) in por_codigo.index:
            fila = por_codigo.loc[int(prefijo.group(1))]
            codigos.append(fila["cod_mpio"])
            nombres.append(fila["nom_mpio"])
            metodos.append("prefijo DANE")
            continue
        texto = " " + _norm(ruta) + " "
        candidatos = ref[[f" {m} " in texto for m in ref["_mpio"]]]
        if len(candidatos) > 1:
            en_depto = candidatos[[f" {d} " in texto for d in candidatos["_dpto"]]]
            candidatos = en_depto if len(en_depto) else candidatos
            # Entre homónimos parciales, el nombre más largo es el más específico.
            candidatos = candidatos.loc[[candidatos["_mpio"].str.len().idxmax()]]
        if len(candidatos) == 1:
            codigos.append(candidatos["cod_mpio"].iat[0])
            nombres.append(candidatos["nom_mpio"].iat[0])
            metodos.append("nombre en la ruta")
        else:
            codigos.append(None)
            nombres.append(None)
            metodos.append("sin asociar")
    return inventario.assign(
        codigo_dane_inferido=codigos,
        municipio_inferido=nombres,
        metodo_asociacion=metodos,
        anio_en_nombre=inventario["nombre"].map(anio_en_nombre),
        sin_numero=inventario["nombre"].str.upper().str.contains("SIN-NUMERO", regex=False),
    )
