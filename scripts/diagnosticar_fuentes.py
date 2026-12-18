"""Fase 1 (OE1): caracterización y diagnóstico de calidad de las fuentes.

Genera en ``reports/fase1``:

- ``estructura_matriz.csv``        hojas, temas, municipios, campos y completitud
- ``columnas_matriz.csv``          diccionario de columnas de cada hoja (grupo, campo, columna Excel)
- ``hallazgos_calidad.csv``        una fila por regla y columna con problemas
- ``matriz_problemas.csv``         resumen por hoja y dimensión de calidad
- ``filas_descartadas.csv``        filas que no corresponden a municipios, con el motivo
- ``comparacion_detalle.csv``      celdas que difieren de la versión verificada
- ``comparacion_resumen.csv``      tasa de error por columna en la muestra verificada
- ``inventario_acuerdos.csv``      PDF de acuerdos: páginas, texto o escaneado, municipio
- ``cobertura_acuerdos.csv``       municipios de la matriz con y sin acuerdo en PDF

Uso:  python scripts/diagnosticar_fuentes.py [--sin-acuerdos]
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from ica.config import DIR_ACUERDOS, DIR_EXTERNAL, DIR_MATRICES, DIR_REPORTES  # noqa: E402
from ica.curaduria.diagnostico import (  # noqa: E402
    comparar_con_verificada,
    completitud_por_hoja,
    diagnosticar,
    resumen_por_dimension,
)
from ica.fuentes.acuerdos import asociar_municipio, inventariar  # noqa: E402
from ica.fuentes.matriz_normativa import leer_hoja, leer_matriz  # noqa: E402

MATRIZ_ORIGINAL = DIR_MATRICES / "matriz_ica_con_errores.xlsx"
MATRIZ_VERIFICADA = DIR_MATRICES / "matriz_ica_curada_verificada.xlsx"
SALIDA = DIR_REPORTES / "fase1"


def paso(mensaje: str) -> float:
    print(f"· {mensaje}", flush=True)
    return time.time()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sin-acuerdos", action="store_true", help="Omite el inventario de PDF")
    args = parser.parse_args()
    SALIDA.mkdir(parents=True, exist_ok=True)
    divipola = pd.read_csv(DIR_EXTERNAL / "divipola_municipios.csv", dtype=str)

    t = paso("Leyendo la matriz normativa original")
    hojas = leer_matriz(MATRIZ_ORIGINAL)
    completitud_por_hoja(hojas).to_csv(SALIDA / "estructura_matriz.csv", index=False)
    pd.concat([h.columnas.assign(hoja=n) for n, h in hojas.items()], ignore_index=True).to_csv(
        SALIDA / "columnas_matriz.csv", index=False
    )
    pd.concat(
        [
            h.descartadas[["fila_excel", "codigo_dane", "municipio", "motivo"]].assign(hoja=n)
            for n, h in hojas.items()
        ],
        ignore_index=True,
    ).to_csv(SALIDA / "filas_descartadas.csv", index=False)
    print(f"  {len(hojas)} hojas en {time.time() - t:.0f} s")

    t = paso("Aplicando reglas de calidad")
    hallazgos = diagnosticar(hojas, divipola)
    hallazgos.to_csv(SALIDA / "hallazgos_calidad.csv", index=False)
    resumen_por_dimension(hallazgos).to_csv(SALIDA / "matriz_problemas.csv", index=False)
    print(f"  {len(hallazgos)} hallazgos en {time.time() - t:.0f} s")

    t = paso("Comparando con la versión verificada (hoja Principios)")
    verificada = leer_hoja(MATRIZ_VERIFICADA, "Principios_Limpieza")
    detalle, resumen = comparar_con_verificada(hojas["Principios"], verificada)
    detalle.to_csv(SALIDA / "comparacion_detalle.csv", index=False)
    resumen.to_csv(SALIDA / "comparacion_resumen.csv", index=False)
    print(
        f"  {len(detalle)} celdas distintas en {resumen['municipios_comparados'].max()} municipios"
    )

    if args.sin_acuerdos or not any(DIR_ACUERDOS.rglob("*.pdf")):
        print("· Inventario de acuerdos omitido (no hay PDF en data/raw/acuerdos)")
        return
    t = paso("Inventariando acuerdos en PDF (puede tardar varios minutos)")
    inventario = asociar_municipio(inventariar(DIR_ACUERDOS), divipola)
    inventario.to_csv(SALIDA / "inventario_acuerdos.csv", index=False)

    principal = hojas["Principios"].datos
    matriz = principal.assign(cod=pd.to_numeric(principal["codigo_dane"], errors="coerce")).dropna(
        subset=["cod"]
    )
    con_pdf = set(pd.to_numeric(inventario["codigo_dane_inferido"], errors="coerce").dropna())
    cobertura = matriz[
        ["cod", "departamento", "municipio", "acuerdo", "anio_actualizacion"]
    ].drop_duplicates("cod")
    cobertura["tiene_pdf"] = cobertura["cod"].isin(con_pdf)
    cobertura.rename(columns={"cod": "codigo_dane"}).to_csv(
        SALIDA / "cobertura_acuerdos.csv", index=False
    )
    print(
        f"  {len(inventario)} archivos en {time.time() - t:.0f} s; "
        f"{int(cobertura['tiene_pdf'].sum())}/{len(cobertura)} municipios de la matriz con PDF"
    )


if __name__ == "__main__":
    main()
