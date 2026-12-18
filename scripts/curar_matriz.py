"""Fase 2 (OE2): curaduría de la matriz normativa y publicación del conjunto de datos.

Escribe en ``data/processed/normativo``:

- ``municipios.csv``, ``normas.csv``, ``disposiciones.csv``, ``caracteristicas.csv``, ``tarifas.csv``
- ``bitacora_curaduria.csv``   pasos de la curaduría con registros afectados
- ``cambios_curaduria.csv``    cambios registro a registro (fila de Excel, valor original y curado)
- ``diccionario_datos.csv`` y ``diccionario_datos.md``

Y en ``reports/fase2``:

- ``validacion_esquema.csv``   reglas del esquema que no se cumplen (debe quedar vacío)
- ``comparacion_verificada.csv``  la hoja Principios antes y después, frente a la muestra verificada

Uso:  python scripts/curar_matriz.py
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from ica.config import DIR_EXTERNAL, DIR_MATRICES, DIR_PROCESSED, DIR_REPORTES  # noqa: E402
from ica.curaduria.diagnostico import comparar_con_verificada  # noqa: E402
from ica.curaduria.normativo import (  # noqa: E402
    Registro,
    curar_hoja,
    curar_matriz,
    parsear_norma,
    preparar_divipola,
)
from ica.datos.esquema import diccionario, validar  # noqa: E402
from ica.datos.esquema_normativo import TABLAS_NORMATIVAS  # noqa: E402
from ica.fuentes.matriz_normativa import HojaMatriz, leer_hoja, leer_matriz  # noqa: E402

MATRIZ = DIR_MATRICES / "matriz_ica_con_errores.xlsx"
VERIFICADA = DIR_MATRICES / "matriz_ica_curada_verificada.xlsx"
SALIDA = DIR_PROCESSED / "normativo"
REPORTES = DIR_REPORTES / "fase2"


def comparacion_verificada(divipola: pd.DataFrame) -> pd.DataFrame:
    """Diferencias con la muestra verificada antes y después de la curaduría por reglas."""
    ref = preparar_divipola(divipola)
    original = leer_hoja(MATRIZ, "Principios")
    verificada = leer_hoja(VERIFICADA, "Principios_Limpieza")
    o_cur, v_cur = curar_hoja(original, ref, Registro()), curar_hoja(verificada, ref, Registro())
    columnas = [
        "fila_excel",
        "codigo_dane",
        "municipio",
        "acuerdo",
        "anio_actualizacion",
        *original.campos,
    ]

    def vista(h) -> HojaMatriz:
        d = h.datos[[c for c in columnas if c in h.datos]]
        return HojaMatriz(h.nombre, h.tema, d, pd.DataFrame(columns=["motivo"]), pd.DataFrame())

    antes, resumen = comparar_con_verificada(original, verificada)
    despues, _ = comparar_con_verificada(vista(o_cur), vista(v_cur))
    oo, vv = o_cur.datos.set_index("codigo_dane"), v_cur.datos.set_index("codigo_dane")
    comunes = oo.index.intersection(vv.index)
    po = [parsear_norma(oo.at[k, "acuerdo"]) for k in comunes]
    pv = [parsear_norma(vv.at[k, "acuerdo"]) for k in comunes]
    n = len(comunes)
    celdas = n * len(resumen)
    filas = [
        ("Municipios comparados", n, n),
        ("Celdas comparadas", celdas, celdas),
        ("Celdas con valor distinto al verificado", len(antes), len(despues)),
        ("Norma: texto idéntico", int(sum(oo.at[k, "acuerdo"] == vv.at[k, "acuerdo"] for k in comunes)), None),
        ("Norma: mismo número", None, sum(a["numero_norma"] == b["numero_norma"] for a, b in zip(po, pv, strict=True))),
        ("Norma: mismo año", None, sum(a["anio_norma"] == b["anio_norma"] for a, b in zip(po, pv, strict=True))),
    ]  # fmt: skip
    return pd.DataFrame(filas, columns=["indicador", "matriz_original", "matriz_curada"])


def main() -> None:
    SALIDA.mkdir(parents=True, exist_ok=True)
    REPORTES.mkdir(parents=True, exist_ok=True)
    divipola = pd.read_csv(DIR_EXTERNAL / "divipola_municipios.csv", dtype=str)

    t = time.time()
    print("· Leyendo y curando la matriz normativa", flush=True)
    conjunto = curar_matriz(leer_matriz(MATRIZ), divipola)
    print(f"  {time.time() - t:.0f} s")

    validaciones, dicc, md = [], [], ["# Diccionario de datos · conjunto normativo del ICA", ""]
    for nombre, df in conjunto.tablas().items():
        df.to_csv(SALIDA / f"{nombre}.csv", index=False, encoding="utf-8")
        tabla = TABLAS_NORMATIVAS[nombre]
        validaciones.append(validar(df, tabla))
        d = diccionario(tabla)
        dicc.append(d.assign(tabla=nombre))
        md += [
            f"## {nombre}.csv", "", tabla.descripcion, "",
            f"Unidad de observación: {', '.join(tabla.llave)} · {len(df):,} registros".replace(",", "."),
            "", d.to_markdown(index=False), "",
        ]  # fmt: skip
        print(f"  {nombre}.csv: {len(df):,} filas")
    conjunto.bitacora.to_csv(SALIDA / "bitacora_curaduria.csv", index=False)
    conjunto.cambios.to_csv(SALIDA / "cambios_curaduria.csv", index=False)
    pd.concat(dicc)[["tabla", "campo", "tipo", "requerido", "descripcion", "restricciones"]].to_csv(
        SALIDA / "diccionario_datos.csv", index=False
    )
    (SALIDA / "diccionario_datos.md").write_text("\n".join(md), encoding="utf-8")

    errores = pd.concat(validaciones, ignore_index=True)
    errores.to_csv(REPORTES / "validacion_esquema.csv", index=False)
    print(f"· Validación del esquema: {len(errores)} reglas incumplidas")
    if len(errores):
        print(errores.to_string(index=False))

    print("· Comparando con la muestra verificada", flush=True)
    comp = comparacion_verificada(divipola)
    comp.to_csv(REPORTES / "comparacion_verificada.csv", index=False)
    print(comp.to_string(index=False))


if __name__ == "__main__":
    main()
