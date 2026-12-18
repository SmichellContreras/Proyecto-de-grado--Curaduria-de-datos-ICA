import numpy as np
import pandas as pd
import pytest
from sklearn.linear_model import Ridge

from ica.modelado.evaluacion import diebold_mariano, efecto_curaduria
from ica.modelado.modelos import SARIMA, RegresorRezagos, indicador_regimen
from ica.modelado.series import diferencias, periodo_segun_nombre, serie_cruda, serie_curada


@pytest.mark.parametrize(
    ("archivo", "esperado"),
    [
        ("2021_05_INGRESOS_MARZO_2011.pdf", "2011-03"),
        ("2021_05_ejec-ingresos-nov-2017.xlsx", "2017-11"),
        ("2021_05_EJECUCION-DE-INGRESOS-A-SEPT-30-DE-2018.xlsx", "2018-09"),
        ("2021_05_INGRESOS-ABRIL-11.pdf", "2011-04"),
        ("2023_02_Ejecucion-de-Ingresos-Diciembre-2022-publicada-13-02-2023.xls", "2022-12"),
        ("2024_11_Ejecucion-Ingresos-Octubre.xlsx", "2024-10"),  # año de la carpeta
        ("2021_05_EJE-INGRESOS_JULIO.pdf", "2020-07"),  # julio posterior a mayo: año anterior
        ("2021_05_Ejecucion-de-Ingresos-julio-31-de-209-1.xlsx", "2020-07"),
        ("2021_05_reporte_sin_mes.pdf", None),
    ],
)
def test_periodo_segun_nombre(archivo, esperado):
    periodo = periodo_segun_nombre(archivo)
    assert (None if periodo is None else str(periodo)) == esperado


def _reportes():
    filas = [
        # archivo, anio, mes, mes_reportado, acumulado, nota
        ("2021_05_ingresos_enero_2013.pdf", 2013, 1, None, 100.0, None),
        ("2021_05_ingresos_febrero_2013.pdf", 2013, 2, 50.0, 150.0, None),
        ("2021_05_ingresos_marzo_2013.pdf", 2013, 3, 400.0, 550.0, "PDF escaneado: transcripción"),
        ("2021_05_ingresos_abril_2013.pdf", 2013, 4, 70.0, 620.0, None),
    ]
    return pd.DataFrame(
        filas,
        columns=["archivo", "anio", "mes", "recaudo_mes_reportado", "recaudo_acumulado", "nota"],
    )


def test_serie_cruda_lee_reportes_sin_curaduria():
    cruda = serie_cruda(_reportes(), inicio="2013-01")
    assert cruda["valor_leido"].tolist()[:2] == [100.0, 50.0]  # enero: el acumulado
    assert np.isnan(cruda["valor_leido"].iat[2])  # el escaneado no se transcribe
    assert cruda["valor"].iat[2] == pytest.approx(60.0)  # interpolado entre 50 y 70


def test_diferencias_explican_cada_mes():
    curada = pd.DataFrame(
        {
            "periodo": ["2013-01", "2013-02", "2013-03", "2013-04"],
            "recaudo_mes": [100.0, 50.0, 400.0, 70.0],
            "archivo": ["a", "b", "c", "d"],
        }
    )
    tabla = diferencias(serie_cruda(_reportes(), "2013-01"), serie_curada(curada, "2013-01"))
    assert tabla["motivo"].tolist() == ["igual", "igual", "mes vacío, interpolado", "igual"]


def _mensual(n=72):
    indice = pd.date_range("2016-01-01", periods=n, freq="MS")
    estacion = np.tile([1.0, 0.9, 1.1, 2.5, 1.0, 0.9, 1.0, 0.9, 1.0, 1.1, 0.9, 1.2], n // 12)
    nivel = np.where(indice.year >= 2021, 1.7, 1.0)
    return pd.Series(100 * 1.01 ** np.arange(n) * estacion * nivel, index=indice)


def test_indicador_regimen_y_modelos_mensuales():
    serie = _mensual()
    assert indicador_regimen(serie.index).sum() == 12  # solo 2021
    modelos = (
        SARIMA(12, con_regimen=True),
        RegresorRezagos(Ridge(), "Ridge", 12, con_regimen=True),
    )
    for modelo in modelos:
        pronostico = modelo.ajustar(serie).pronosticar(3)
        assert pronostico.shape == (3,) and (pronostico > 0).all()


def test_diebold_mariano_detecta_pronostico_mejor():
    rng = np.random.default_rng(0)
    bueno, malo = rng.normal(0, 1, 120), rng.normal(0, 3, 120)
    estadistico, p = diebold_mariano(bueno, malo)
    assert estadistico < 0 and p < 0.01
    assert diebold_mariano(bueno, bueno) == (0.0, 1.0)


def test_efecto_curaduria_compara_contra_la_misma_verdad():
    fechas = pd.date_range("2024-01-01", periods=4, freq="MS")
    filas = []
    for version, desvio in (("cruda", 20.0), ("curada", 10.0)):
        for f in fechas:
            filas.append(
                {"fecha": f, "real": 100.0, "pronostico": 100.0 + desvio, "version": version}
            )
    efecto = efecto_curaduria(pd.DataFrame(filas).assign(modelo="M"))
    fila = efecto.iloc[0]
    assert fila["MAPE_cruda"] == pytest.approx(20) and fila["MAPE_curada"] == pytest.approx(10)
    assert fila["mejora"] == pytest.approx(10)
