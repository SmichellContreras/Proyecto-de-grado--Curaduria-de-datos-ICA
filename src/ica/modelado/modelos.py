"""Modelos de pronóstico comparados en el experimento (OE4).

Todos exponen la misma interfaz: ``ajustar(serie)`` y ``pronosticar(h)``, de modo que el
protocolo de evaluación es idéntico para datos crudos y curados. La serie llega con índice de
fechas mensual.

- Líneas base estadísticas: ingenuo estacional, suavizamiento exponencial (ETS) y SARIMA.
- Machine learning: regresión Ridge, Random Forest y XGBoost sobre rezagos de la serie.

El recaudo crece en el tiempo y su estacionalidad es multiplicativa (el pico de abril es una
proporción del año), por eso SARIMA y los modelos de machine learning trabajan sobre el
logaritmo y devuelven el pronóstico en pesos. Con ``con_regimen`` reciben además un indicador
del cambio de 2021 (retención y autorretención del ICA, Acuerdo 033 de 2020).
"""

from __future__ import annotations

import warnings
from abc import ABC, abstractmethod

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from statsmodels.tsa.holtwinters import ExponentialSmoothing
from statsmodels.tsa.statespace.sarimax import SARIMAX

from ica.config import SEMILLA

ANIO_CAMBIO_REGIMEN = 2021


def indicador_regimen(indice: pd.Index) -> np.ndarray:
    """1 desde 2021, 0 antes; si el índice no es de fechas, todo 0."""
    if not isinstance(indice, pd.DatetimeIndex):
        return np.zeros(len(indice))
    return (indice.year >= ANIO_CAMBIO_REGIMEN).astype(float)


class Pronosticador(ABC):
    nombre: str = "modelo"
    familia: str = "estadístico"

    def __init__(self, estacionalidad: int = 12, con_regimen: bool = False):
        self.m = estacionalidad
        self.con_regimen = con_regimen

    def _recordar_fechas(self, serie: pd.Series) -> None:
        self._indice = serie.index
        frecuencia = (
            pd.infer_freq(serie.index) if isinstance(serie.index, pd.DatetimeIndex) else None
        )
        self._frecuencia = frecuencia if len(serie) >= 3 else None

    def _fechas_futuras(self, h: int) -> pd.Index:
        if self._frecuencia is None:
            return pd.RangeIndex(len(self._indice), len(self._indice) + h)
        inicio = self._indice[-1] + pd.tseries.frequencies.to_offset(self._frecuencia)
        return pd.date_range(inicio, periods=h, freq=self._frecuencia)

    @abstractmethod
    def ajustar(self, serie: pd.Series) -> Pronosticador: ...

    @abstractmethod
    def pronosticar(self, h: int) -> np.ndarray: ...


class IngenuoEstacional(Pronosticador):
    """El mismo mes del año anterior (referencia mínima que todo modelo debe superar)."""

    nombre = "Ingenuo estacional"

    def ajustar(self, serie):
        self._ultimos = serie.to_numpy()[-self.m :]
        return self

    def pronosticar(self, h):
        return np.resize(self._ultimos, h)


class ETS(Pronosticador):
    nombre = "ETS (Holt-Winters)"

    def ajustar(self, serie):
        estacional = "mul" if len(serie) >= 2 * self.m and (serie > 0).all() else None
        # Los avisos de convergencia son frecuentes en series cortas; no afectan el pronóstico
        # y se omiten para no saturar la salida del experimento.
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            self._modelo = ExponentialSmoothing(
                serie.to_numpy(dtype=float),
                trend="add",
                damped_trend=True,
                seasonal=estacional,
                seasonal_periods=self.m if estacional else None,
                initialization_method="estimated",
            ).fit()
        return self

    def pronosticar(self, h):
        return self._modelo.forecast(h)


class SARIMA(Pronosticador):
    """SARIMA(1,0,1)(0,1,1)₁₂ sobre el logaritmo, con el cambio de régimen como regresor."""

    nombre = "SARIMA"

    def ajustar(self, serie):
        self._recordar_fechas(serie)
        exog = indicador_regimen(serie.index)[:, None] if self.con_regimen else None
        if exog is not None and np.ptp(exog) == 0:
            exog = None  # sin variación en el entrenamiento, el regresor no es estimable
        self._usa_exog = exog is not None
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            self._modelo = SARIMAX(
                np.log(serie.to_numpy(dtype=float)),
                exog=exog,
                order=(1, 0, 1),
                seasonal_order=(0, 1, 1, self.m),
                trend="c",
            ).fit(disp=False)
        return self

    def pronosticar(self, h):
        exog = indicador_regimen(self._fechas_futuras(h))[:, None] if self._usa_exog else None
        return np.exp(self._modelo.forecast(h, exog=exog))


class RegresorRezagos(Pronosticador):
    """Envuelve un regresor de scikit-learn con rezagos y pronóstico recursivo.

    Variables: los ``rezagos`` meses anteriores (en logaritmo), el mes del año en variables
    indicadoras, una tendencia y, si se pide, el indicador del régimen.
    """

    familia = "machine learning"

    def __init__(
        self,
        estimador,
        nombre: str,
        estacionalidad: int = 12,
        rezagos: int | None = None,
        con_regimen: bool = False,
    ):
        super().__init__(estacionalidad, con_regimen)
        self.estimador = estimador
        self.nombre = nombre
        self.rezagos = rezagos or estacionalidad

    def _fila(self, historia: list[float], t: int, regimen: float) -> list[float]:
        estacion = [0.0] * self.m
        estacion[t % self.m] = 1.0
        fila = [*historia[t - self.rezagos : t], *estacion, float(t)]
        return [*fila, regimen] if self.con_regimen else fila

    def ajustar(self, serie):
        self._recordar_fechas(serie)
        self._historia = list(np.log(serie.to_numpy(dtype=float)))
        regimen = indicador_regimen(serie.index)
        x = [self._fila(self._historia, t, regimen[t]) for t in range(self.rezagos, len(serie))]
        self.estimador.fit(np.array(x), np.array(self._historia[self.rezagos :]))
        return self

    def pronosticar(self, h):
        historia = list(self._historia)
        regimen = indicador_regimen(self._fechas_futuras(h))
        salida = []
        for paso in range(h):
            t = len(historia)
            y_hat = float(
                self.estimador.predict(np.array([self._fila(historia, t, regimen[paso])]))[0]
            )
            salida.append(y_hat)
            historia.append(y_hat)
        return np.exp(np.array(salida))


def catalogo(estacionalidad: int = 12, con_regimen: bool = True) -> list[Pronosticador]:
    """Modelos incluidos en el experimento, en el orden en que se reportan."""
    modelos: list[Pronosticador] = [
        IngenuoEstacional(estacionalidad),
        ETS(estacionalidad),
        SARIMA(estacionalidad, con_regimen),
        RegresorRezagos(
            make_pipeline(StandardScaler(), Ridge(alpha=1.0)),
            "Regresión Ridge",
            estacionalidad,
            con_regimen=con_regimen,
        ),
        RegresorRezagos(
            RandomForestRegressor(n_estimators=300, min_samples_leaf=2, random_state=SEMILLA),
            "Random Forest",
            estacionalidad,
            con_regimen=con_regimen,
        ),
    ]
    try:
        from xgboost import XGBRegressor

        modelos.append(
            RegresorRezagos(
                XGBRegressor(
                    n_estimators=300, max_depth=3, learning_rate=0.05, random_state=SEMILLA
                ),
                "XGBoost",
                estacionalidad,
                con_regimen=con_regimen,
            )
        )
    except ImportError:
        pass
    return modelos
