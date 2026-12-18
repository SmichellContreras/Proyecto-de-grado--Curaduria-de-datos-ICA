"""Experimento OE4: los mismos modelos con datos crudos y curados del recaudo del ICA.

Entrada:  data/processed/recaudo/recaudo_ica_mensual.csv          serie curada
          data/processed/recaudo/reportes_ejecucion_ingresos.csv  lectura de cada reporte,
                                                                  de la que sale la serie cruda
Salida en reports/fase4:
  series_cruda_curada.csv   las dos series mes a mes y el motivo de cada diferencia
  pronosticos.csv           real vs. pronóstico de cada modelo en cada mes de prueba
  metricas.csv              MAE, RMSE y MAPE por modelo, versión y periodo
  efecto_curaduria.csv      crudo vs. curado por modelo, con la prueba de Diebold-Mariano
  efecto_regimen.csv        serie curada con y sin el indicador del cambio de 2021

Validación: origen móvil con pronóstico a un mes, desde --desde hasta el último mes con dato;
todas las versiones se califican contra la serie curada.

Uso:  python scripts/ejecutar_experimento.py [--desde 2016-01]
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

from ica.modelado import metricas  # noqa: E402
from ica.modelado.evaluacion import comparar, efecto_curaduria  # noqa: E402
from ica.modelado.modelos import catalogo  # noqa: E402
from ica.modelado.series import (  # noqa: E402
    ANIO_CAMBIO_REGIMEN,
    como_serie,
    diferencias,
    serie_cruda,
    serie_curada,
)

DIR_RECAUDO = RAIZ / "data" / "processed" / "recaudo"
SALIDA = RAIZ / "reports" / "fase4"


def metricas_por_periodo(pronosticos: pd.DataFrame) -> pd.DataFrame:
    """Métricas en toda la prueba y separadas antes y después del cambio de régimen."""
    df = pronosticos.assign(
        periodo_prueba=lambda d: (d["fecha"].dt.year >= ANIO_CAMBIO_REGIMEN).map(
            {False: f"antes de {ANIO_CAMBIO_REGIMEN}", True: f"desde {ANIO_CAMBIO_REGIMEN}"}
        )
    )
    filas = []
    for (version, modelo), g in df.groupby(["version", "modelo"], sort=False):
        for nombre, parte in [("completo", g), *g.groupby("periodo_prueba")]:
            filas.append(
                {
                    "version": version,
                    "modelo": modelo,
                    "periodo_prueba": nombre,
                    "meses": len(parte),
                    **metricas.resumen(parte["real"].to_numpy(), parte["pronostico"].to_numpy()),
                }
            )
    return pd.DataFrame(filas)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--desde", default="2016-01", help="primer mes de prueba (AAAA-MM)")
    args = parser.parse_args()

    reportes = pd.read_csv(DIR_RECAUDO / "reportes_ejecucion_ingresos.csv")
    mensual = pd.read_csv(DIR_RECAUDO / "recaudo_ica_mensual.csv")
    cruda, curada = serie_cruda(reportes), serie_curada(mensual)
    tabla = diferencias(cruda, curada)
    series = {"cruda": como_serie(cruda), "curada": como_serie(curada)}
    verdad = series["curada"]
    prueba = int((verdad.index >= pd.Timestamp(args.desde)).sum())
    print(
        f"Serie {verdad.index[0]:%Y-%m} a {verdad.index[-1]:%Y-%m} ({len(verdad)} meses); "
        f"prueba desde {args.desde}: {prueba} meses. Meses en que difieren las versiones: "
        f"{(tabla['motivo'] != 'igual').sum()}"
    )

    inicio = time.time()
    _, pron = comparar(series, prueba, 12, verdad, catalogo(12, con_regimen=True))
    _, sin_regimen = comparar(
        {"curada sin régimen": series["curada"]}, prueba, 12, verdad, catalogo(12, False)
    )
    print(f"Modelos ajustados en {time.time() - inicio:.0f} s")

    todos = pd.concat([pron, sin_regimen], ignore_index=True)
    regimen = efecto_curaduria(
        pd.concat([pron[pron["version"] == "curada"], sin_regimen]).replace(
            {"version": {"curada sin régimen": "cruda"}}
        )
    ).rename(
        columns=lambda c: c.replace("_cruda", "_sin_regimen").replace("_curada", "_con_regimen")
    )

    SALIDA.mkdir(parents=True, exist_ok=True)
    tabla.to_csv(SALIDA / "series_cruda_curada.csv", index=False)
    todos.to_csv(SALIDA / "pronosticos.csv", index=False)
    tabla_metricas = metricas_por_periodo(todos)
    tabla_metricas.to_csv(SALIDA / "metricas.csv", index=False)
    efecto = efecto_curaduria(pron)
    efecto.to_csv(SALIDA / "efecto_curaduria.csv", index=False)
    regimen.to_csv(SALIDA / "efecto_regimen.csv", index=False)

    completo = tabla_metricas[tabla_metricas["periodo_prueba"] == "completo"]
    print(completo.pivot_table(index="modelo", columns="version", values="MAPE").round(2))
    print(efecto.round(3).to_string(index=False))
    print(regimen.round(3).to_string(index=False))


if __name__ == "__main__":
    main()
