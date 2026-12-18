"""Genera data/processed/diccionario_datos.md y los CSV de diccionario a partir del esquema.

Uso:  python scripts/generar_diccionario.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from ica.config import DIR_PROCESSED  # noqa: E402
from ica.datos.esquema import TABLAS, diccionario  # noqa: E402


def main() -> None:
    partes = [
        "# Diccionario de datos\n",
        "> Archivo generado con `scripts/generar_diccionario.py` desde `src/ica/datos/esquema.py`. No editar a mano.\n",
    ]
    DIR_PROCESSED.mkdir(parents=True, exist_ok=True)
    for tabla in TABLAS.values():
        dic = diccionario(tabla)
        dic.to_csv(DIR_PROCESSED / f"diccionario_{tabla.nombre}.csv", index=False)
        partes.append(f"\n## `{tabla.nombre}.csv`\n\n{tabla.descripcion}\n")
        partes.append(f"Llave: `{', '.join(tabla.llave)}`\n")
        partes.append(dic.to_markdown(index=False))
        partes.append("\n")
    (DIR_PROCESSED / "diccionario_datos.md").write_text("\n".join(partes), encoding="utf-8")
    print("Diccionario generado.")


if __name__ == "__main__":
    main()
