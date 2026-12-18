"""Lectura de los acuerdos municipales (PDF) y segmentación en fragmentos."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader


@dataclass
class Fragmento:
    documento: str
    pagina: int
    texto: str


def leer_pdf(ruta: Path) -> list[Fragmento]:
    """Devuelve el texto de cada página. Los PDF escaneados requieren OCR previo."""
    lector = PdfReader(str(ruta))
    paginas = []
    for i, pagina in enumerate(lector.pages, start=1):
        texto = re.sub(r"[ \t]+", " ", pagina.extract_text() or "").strip()
        if texto:
            paginas.append(Fragmento(ruta.stem, i, texto))
    return paginas


def fragmentar(
    paginas: list[Fragmento], max_caracteres: int = 1800, solape: int = 200
) -> list[Fragmento]:
    """Divide las páginas en fragmentos de tamaño acotado con solape, para extracción y RAG."""
    fragmentos: list[Fragmento] = []
    for p in paginas:
        inicio = 0
        while inicio < len(p.texto):
            fin = min(len(p.texto), inicio + max_caracteres)
            fragmentos.append(Fragmento(p.documento, p.pagina, p.texto[inicio:fin]))
            if fin == len(p.texto):
                break
            inicio = fin - solape
    return fragmentos


def contiene_tarifas(texto: str) -> bool:
    """Filtro previo: evita enviar al LLM páginas sin tarifas (ahorra tokens y errores)."""
    return bool(re.search(r"(tarifa|por mil|x\s*1\.?000|‰|c[oó]digo)", texto, re.IGNORECASE))
