"""Descarga los datos de referencia oficiales usados para validar las fuentes.

- DIVIPOLA, códigos de municipios (DANE), conjunto ``gdxc-w37w`` de datos.gov.co.
  Se usa para verificar códigos DANE y nombres de municipio y departamento.

Los archivos quedan en ``data/external`` y su procedencia en ``data/raw/procedencia.csv``.

Uso:  python scripts/descargar_referencias.py
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from ica.config import DIR_EXTERNAL, DIR_RAW  # noqa: E402

FUENTES = {
    "divipola_municipios.csv": (
        "DANE - DIVIPOLA códigos municipios (datos.gov.co gdxc-w37w)",
        "https://www.datos.gov.co/resource/gdxc-w37w.csv?$limit=5000",
    ),
}


def registrar_procedencia(archivo: str, fuente: str, url: str, observaciones: str) -> None:
    ruta = DIR_RAW / "procedencia.csv"
    registro = pd.read_csv(ruta, dtype=str) if ruta.exists() else pd.DataFrame()
    fila = {
        "archivo": archivo,
        "fuente": fuente,
        "url": url,
        "fecha_obtencion": date.today().isoformat(),
        "responsable": "script descargar_referencias.py",
        "observaciones": observaciones,
    }
    registro = registro[registro.get("archivo", pd.Series(dtype=str)) != archivo]
    pd.concat([registro, pd.DataFrame([fila])], ignore_index=True).to_csv(ruta, index=False)


def main() -> None:
    DIR_EXTERNAL.mkdir(parents=True, exist_ok=True)
    for nombre, (fuente, url) in FUENTES.items():
        df = pd.read_csv(url, dtype=str)
        df.to_csv(DIR_EXTERNAL / nombre, index=False)
        registrar_procedencia(f"data/external/{nombre}", fuente, url, f"{len(df)} registros")
        print(f"{nombre}: {len(df)} registros")


if __name__ == "__main__":
    main()
