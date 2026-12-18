import numpy as np
import pandas as pd
import pytest

from ica.modelado import metricas
from ica.modelado.evaluacion import backtest, comparar
from ica.modelado.modelos import IngenuoEstacional


def _serie(n=40):
    t = np.arange(n)
    valores = 100 * 1.02**t * np.tile([1.4, 0.9, 0.8, 0.9], n // 4)
    return pd.Series(valores, index=pd.date_range("2010-01-01", periods=n, freq="QS"))


def test_metricas_basicas():
    y, y_hat = np.array([100, 200]), np.array([110, 180])
    assert metricas.mae(y, y_hat) == 15
    assert metricas.rmse(y, y_hat) == pytest.approx(np.sqrt((100 + 400) / 2))
    assert metricas.mape(y, y_hat) == pytest.approx(10)


def test_backtest_no_usa_futuro():
    serie = _serie()
    bt = backtest(serie, IngenuoEstacional(4), periodos_prueba=8)
    assert len(bt) == 8
    assert bt["fecha"].min() == serie.index[-8]


def test_comparar_devuelve_todas_las_versiones():
    serie = _serie()
    tabla, detalle = comparar({"cruda": serie * 1.05, "curada": serie}, periodos_prueba=4)
    assert set(tabla["version"]) == {"cruda", "curada"}
    assert not detalle.empty
