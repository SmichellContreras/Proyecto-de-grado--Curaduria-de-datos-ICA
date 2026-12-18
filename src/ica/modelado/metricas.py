"""Métricas de error de pronóstico (Hyndman y Koehler, 2006)."""

from __future__ import annotations

import numpy as np


def mae(y: np.ndarray, y_hat: np.ndarray) -> float:
    return float(np.mean(np.abs(np.asarray(y) - np.asarray(y_hat))))


def rmse(y: np.ndarray, y_hat: np.ndarray) -> float:
    return float(np.sqrt(np.mean((np.asarray(y) - np.asarray(y_hat)) ** 2)))


def mape(y: np.ndarray, y_hat: np.ndarray) -> float:
    """MAPE en porcentaje. Excluye observaciones con valor real igual a cero."""
    y, y_hat = np.asarray(y, dtype=float), np.asarray(y_hat, dtype=float)
    mascara = y != 0
    return float(np.mean(np.abs((y[mascara] - y_hat[mascara]) / y[mascara])) * 100)


def resumen(y: np.ndarray, y_hat: np.ndarray) -> dict[str, float]:
    return {"MAE": mae(y, y_hat), "RMSE": rmse(y, y_hat), "MAPE": mape(y, y_hat)}
