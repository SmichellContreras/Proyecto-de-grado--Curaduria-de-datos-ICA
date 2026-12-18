"""Protocolo de evaluación: validación temporal con origen móvil (expanding window).

Para cada mes de prueba se entrena con toda la historia anterior y se pronostica ese mes; así
ningún modelo usa información futura (Hyndman y Athanasopoulos, 2021). El mismo protocolo se
ejecuta sobre la serie cruda y sobre la curada, y ambas se califican contra la curada.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats

from ica.modelado import metricas
from ica.modelado.modelos import Pronosticador, catalogo


def backtest(
    serie: pd.Series,
    modelo: Pronosticador,
    periodos_prueba: int,
    verdad: pd.Series | None = None,
) -> pd.DataFrame:
    """Pronóstico un paso adelante para cada uno de los últimos ``periodos_prueba`` periodos.

    El modelo se entrena con ``serie`` hasta antes de cada periodo de prueba, y el pronóstico se
    contrasta con ``verdad`` (por defecto, la misma serie). Al comparar datos crudos y curados,
    ``verdad`` debe ser la serie verificada: así ambas versiones se califican contra los mismos
    valores reales y la diferencia de error se atribuye solo a los datos de entrenamiento.
    """
    verdad = serie if verdad is None else verdad
    filas = []
    for fecha in verdad.index[-periodos_prueba:]:
        entrenamiento = serie[serie.index < fecha]
        pronostico = modelo.ajustar(entrenamiento).pronosticar(1)[0]
        filas.append({"fecha": fecha, "real": verdad[fecha], "pronostico": pronostico})
    return pd.DataFrame(filas)


def comparar(
    series: dict[str, pd.Series],
    periodos_prueba: int = 8,
    estacionalidad: int = 4,
    verdad: pd.Series | None = None,
    modelos: list[Pronosticador] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Ejecuta todos los modelos sobre cada versión de la serie (p. ej. 'cruda' y 'curada').

    Devuelve (metricas, pronosticos): una fila por modelo y versión con MAE/RMSE/MAPE, y el
    detalle de cada pronóstico para graficar.
    """
    resultados, detalle = [], []
    for version, serie in series.items():
        for modelo in modelos or catalogo(estacionalidad, con_regimen=False):
            try:
                bt = backtest(serie, modelo, periodos_prueba, verdad)
            except Exception as error:  # un modelo que falla no detiene el experimento
                resultados.append(
                    {"version": version, "modelo": modelo.nombre, "error": str(error)}
                )
                continue
            resultados.append(
                {
                    "version": version,
                    "modelo": modelo.nombre,
                    "familia": modelo.familia,
                    **metricas.resumen(bt["real"].to_numpy(), bt["pronostico"].to_numpy()),
                }
            )
            detalle.append(bt.assign(version=version, modelo=modelo.nombre))
    pronosticos = pd.concat(detalle, ignore_index=True) if detalle else pd.DataFrame()
    return pd.DataFrame(resultados), pronosticos


def diebold_mariano(
    errores_a: np.ndarray, errores_b: np.ndarray, h: int = 1
) -> tuple[float, float]:
    """Prueba de Diebold y Mariano (1995) con la corrección de Harvey, Leybourne y Newbold (1997).

    Compara la pérdida absoluta de dos pronósticos de la misma serie. Estadístico negativo: el
    pronóstico A tiene menos error. Devuelve (estadístico, valor p bilateral).
    """
    d = np.abs(np.asarray(errores_a, float)) - np.abs(np.asarray(errores_b, float))
    n = len(d)
    if n < 3 or np.allclose(d, 0):
        return 0.0, 1.0
    media = d.mean()
    autocov = [np.sum((d[k:] - media) * (d[: n - k] - media)) / n for k in range(h)]
    varianza = (autocov[0] + 2 * sum(autocov[1:])) / n
    if varianza <= 0:
        return 0.0, 1.0
    correccion = np.sqrt((n + 1 - 2 * h + h * (h - 1) / n) / n)
    estadistico = correccion * media / np.sqrt(varianza)
    return float(estadistico), float(2 * stats.t.sf(abs(estadistico), df=n - 1))


def efecto_curaduria(pronosticos: pd.DataFrame, metrica: str = "MAPE") -> pd.DataFrame:
    """Por modelo: error con datos crudos y curados, mejora y prueba de Diebold-Mariano.

    ``mejora`` positiva significa que el modelo entrenado con la serie curada se equivoca menos.
    """
    filas = []
    for modelo, grupo in pronosticos.groupby("modelo", sort=False):
        pivote = grupo.pivot_table(index="fecha", columns="version", values=["real", "pronostico"])
        if not {"cruda", "curada"} <= set(pivote["pronostico"].columns):
            continue
        real = pivote["real"]["curada"].to_numpy()
        error = {v: real - pivote["pronostico"][v].to_numpy() for v in ("cruda", "curada")}
        valor = {v: metricas.resumen(real, real - error[v])[metrica] for v in ("cruda", "curada")}
        estadistico, p = diebold_mariano(error["curada"], error["cruda"])
        filas.append(
            {
                "modelo": modelo,
                f"{metrica}_cruda": valor["cruda"],
                f"{metrica}_curada": valor["curada"],
                "mejora": valor["cruda"] - valor["curada"],
                "mejora_relativa_%": (valor["cruda"] - valor["curada"]) / valor["cruda"] * 100
                if valor["cruda"]
                else np.nan,
                "dm_estadistico": estadistico,
                "dm_valor_p": p,
            }
        )
    return pd.DataFrame(filas)
