"""Descarga las fuentes oficiales de Bucaramanga usadas en el proyecto.

- Ejecución presupuestal de ingresos (mensual, 2010 en adelante), desde la página de
  transparencia de la Alcaldía: todos los archivos cuyo nombre indica ingresos.
- Decreto 0040 de 2022 (compilación del régimen tributario), desde la relatoría oficial de
  actos administrativos de la Alcaldía.

Los archivos quedan en data/raw/bucaramanga (no versionado). Los ya descargados no se repiten.
Uso: python scripts/descargar_fuentes_bucaramanga.py
"""

from __future__ import annotations

import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
DESTINO = RAIZ / "data" / "raw" / "bucaramanga"
PAGINA_EJECUCION = "https://www.bucaramanga.gov.co/transparencia/ejecucion-presupuestal/"
DECRETO_0040 = (
    "https://sistemadebusqueda.bucaramanga.gov.co/storage/documents/"
    "1758220351_DECRETO_0040_COMPILA_REGIMEN_TRIBUTARIO_DEL_MUNICIPIO_DE_BUCARAMANGA_compressed_(1).pdf"
)
AGENTE = {"User-Agent": "Mozilla/5.0 (proyecto academico UTS - datos abiertos ICA)"}


def obtener(url: str) -> bytes:
    req = urllib.request.Request(urllib.parse.quote(url, safe=":/%()"), headers=AGENTE)
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


def nombre_local(url: str) -> str:
    """«…/uploads/2024/04/upload/03- Ejecucion de Ingresos.xlsx» → «2024_04_03-_Ejecucion_de_Ingresos.xlsx»."""
    rel = urllib.parse.unquote(url.split("/uploads/", 1)[1]).replace("/upload/", "/")
    return re.sub(r"[^\w.\-]+", "_", rel.replace("/", "_"))


def enlaces_ingresos(html: str) -> list[str]:
    enlaces = re.findall(r'href="([^"]+\.(?:pdf|xlsx?|PDF|XLSX?))"', html)
    return sorted({u for u in enlaces if re.search(r"(?i)ingres|igres", u)})


def descargar(url: str, destino: Path) -> bool:
    if destino.exists() and destino.stat().st_size:
        return False
    destino.write_bytes(obtener(url))
    time.sleep(0.3)
    return True


def main() -> int:
    carpeta = DESTINO / "ejecucion_ingresos"
    carpeta.mkdir(parents=True, exist_ok=True)
    urls = enlaces_ingresos(obtener(PAGINA_EJECUCION).decode("utf-8", "ignore"))
    (carpeta / "_urls.txt").write_text("\n".join(urls) + "\n", encoding="utf-8")
    nuevos = fallos = 0
    for url in urls:
        try:
            nuevos += descargar(url, carpeta / nombre_local(url))
        except Exception as e:  # se informa y se continúa con el resto
            fallos += 1
            print(f"No se pudo descargar {url}: {e}", file=sys.stderr)
    print(
        f"Ejecución de ingresos: {len(urls)} archivos publicados, {nuevos} nuevos, {fallos} fallos"
    )

    normas = DESTINO / "normas"
    normas.mkdir(parents=True, exist_ok=True)
    if descargar(DECRETO_0040, normas / "decreto_0040_2022_regimen_tributario.pdf"):
        print("Decreto 0040 de 2022 descargado")
    return 1 if fallos else 0


if __name__ == "__main__":
    raise SystemExit(main())
