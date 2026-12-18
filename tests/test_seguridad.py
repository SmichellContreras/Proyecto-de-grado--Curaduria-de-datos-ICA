"""Protecciones de la versión pública: datos personales y uso del asistente."""

import re
import subprocess
from pathlib import Path

import pandas as pd
import pytest

from ica.datos.anonimizacion import anonimizar

RAIZ = Path(__file__).resolve().parents[1]
CELULAR = re.compile(r"(?<!\d)3\d{2}[\s-]?\d{3}[\s-]?\d{4}(?!\d)")
CORREO = re.compile(r"[\w.%+-]+@[\w.-]+\.[a-z]{2,}")


def test_celular_pegado_a_letras_por_el_ocr():
    texto = "Tel.8551031,Cel.3103025240 Carrera 8 ColleTNo. j-76 CeL3712867225 e-mail"
    resultado = anonimizar(texto)
    assert "3103025240" not in resultado and "3712867225" not in resultado
    assert "8551031" not in resultado


def test_no_toca_cifras_que_no_son_telefonos():
    texto = "Tarifa de 3,5 por mil; recaudo de $ 31.010.513.460 en 2019; Acuerdo 031 de 2018."
    assert anonimizar(texto) == texto


@pytest.mark.parametrize(
    "ruta,columna",
    [
        ("data/processed/normativo/disposiciones.csv", "definicion"),
        ("data/processed/normativo/texto_normas.parquet", "texto"),
    ],
)
def test_textos_publicados_sin_contactos(ruta, columna):
    archivo = RAIZ / ruta
    if not archivo.exists():
        pytest.skip("conjunto no publicado")
    datos = pd.read_parquet(archivo) if archivo.suffix == ".parquet" else pd.read_csv(archivo)
    texto = datos[columna].dropna().astype(str)
    assert not texto.str.contains(CELULAR).any()
    assert not texto.str.contains(CORREO).any()


def test_ningun_secreto_versionado():
    versionados = subprocess.run(
        ["git", "ls-files"], cwd=RAIZ, capture_output=True, text=True, check=True
    ).stdout.split()
    assert not [f for f in versionados if f == ".env" or f.endswith("secrets.toml")]
    hallado = subprocess.run(
        ["git", "grep", "-lI", "-E", "gsk_[A-Za-z0-9]{20,}"],
        cwd=RAIZ,
        capture_output=True,
        text=True,
    )
    assert hallado.stdout == ""
