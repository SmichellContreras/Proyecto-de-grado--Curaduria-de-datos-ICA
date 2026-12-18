import pandas as pd
import pytest

from ica.curaduria.calidad import completitud, consistencia
from ica.curaduria.limpieza import Bitacora, a_numero, normalizar_texto, tarifa_a_por_mil
from ica.datos.esquema import RECAUDO, validar


@pytest.mark.parametrize(
    ("entrada", "esperado"),
    [
        ("$ 1.234.567", 1234567.0),
        ("1.234,5", 1234.5),
        ("12,5", 12.5),
        (800, 800.0),
        ("", None),
        (None, None),
    ],
)
def test_a_numero(entrada, esperado):
    assert a_numero(entrada) == esperado


@pytest.mark.parametrize(
    ("entrada", "esperado"),
    [("7 x 1000", 7.0), ("0,7 %", 7.0), ("4,14", 4.14), ("10‰", 10.0)],
)
def test_tarifa_a_por_mil(entrada, esperado):
    assert tarifa_a_por_mil(entrada) == pytest.approx(esperado)


def test_normalizar_texto():
    assert normalizar_texto("  AVISOS   y TABLEROS ") == "Avisos y tableros"


def _recaudo():
    return pd.DataFrame(
        {
            "fecha": pd.to_datetime(["2024-01-01", "2024-04-01", "2024-04-01"]),
            "anio": [2024, 2024, 2024],
            "periodicidad": ["trimestral"] * 3,
            "concepto": ["ICA"] * 3,
            "fuente": ["hacienda", "hacienda", "otra"],
            "valor_corriente_cop": [100.0, None, -5.0],
            "valor_constante_cop": [100.0, None, None],
        }
    )


def test_validar_detecta_problemas():
    reglas = set(validar(_recaudo(), RECAUDO)["regla"])
    assert {"valor requerido vacío", "fuera del dominio", "menor que 0"} <= reglas


def test_indicadores_en_rango():
    df = _recaudo()
    assert 0 < completitud(df, RECAUDO) < 1
    assert consistencia(df, RECAUDO) == 1.0


def test_bitacora_registra_pasos():
    bitacora = Bitacora()
    df = pd.DataFrame({"a": [1, 1, 2]})
    df = bitacora.aplicar(df, "eliminar duplicados", lambda d: d.drop_duplicates(), "prueba")
    registro = bitacora.como_dataframe().iloc[0]
    assert (registro.filas_antes, registro.filas_despues) == (3, 2)
