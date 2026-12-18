"""Rutas y parámetros globales del proyecto."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parents[2]
load_dotenv(RAIZ / ".env")

DIR_DATOS = RAIZ / "data"
DIR_RAW = DIR_DATOS / "raw"
DIR_INTERIM = DIR_DATOS / "interim"
DIR_PROCESSED = DIR_DATOS / "processed"
DIR_EXTERNAL = DIR_DATOS / "external"
DIR_MATRICES = DIR_RAW / "matrices"

DIR_ACUERDOS = DIR_RAW / "acuerdos"
DIR_REPORTES = RAIZ / "reports"

GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
SEMILLA = 42


def secreto(nombre: str) -> str | None:
    """Valor de un secreto desde el entorno (``.env``) o desde los secretos de Streamlit."""
    valor = os.getenv(nombre)
    if valor:
        return valor
    try:
        import streamlit as st

        return st.secrets.get(nombre) or None
    except Exception:
        return None


def groq_api_key() -> str | None:
    """Devuelve la clave de Groq desde el entorno o desde los secretos de Streamlit."""
    return secreto("GROQ_API_KEY")


def github_token_aportes() -> str | None:
    """Token de GitHub para guardar los documentos aportados (solo escritura en este repo)."""
    return secreto("GITHUB_TOKEN_APORTES")
