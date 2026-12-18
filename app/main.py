"""Punto de entrada de la plataforma.  Ejecutar:  streamlit run app/main.py"""

from __future__ import annotations

import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

import streamlit as st  # noqa: E402

st.set_page_config(
    page_title="El ICA en cifras · Datos abiertos",
    page_icon=":material/account_balance:",
    layout="wide",
    initial_sidebar_state="expanded",
)

from components.ui import aplicar_estilo, cabecera_lateral  # noqa: E402

aplicar_estilo()

VISTAS = Path(__file__).parent / "views"


def pagina(archivo: str, titulo: str, icono: str, **kwargs) -> st.Page:
    return st.Page(VISTAS / archivo, title=titulo, icon=f":material/{icono}:", **kwargs)


navegacion = st.navigation(
    {
        "Explorar": [
            pagina("inicio.py", "Panorama", "space_dashboard", default=True),
            pagina("municipio.py", "Consulta por municipio", "location_city"),
            pagina("tarifas.py", "Tarifas comparadas", "stacked_bar_chart"),
            pagina("recaudo.py", "Recaudo de Bucaramanga", "show_chart"),
        ],
        "Analizar": [
            pagina("prediccion.py", "Predicción del recaudo", "query_stats"),
            pagina("calidad.py", "Calidad y curaduría", "fact_check"),
        ],
        "Consultar": [
            pagina("asistente.py", "Asistente normativo", "forum"),
            pagina("documento.py", "Consultar un documento", "upload_file"),
            pagina("datos.py", "Descargas y diccionario", "download"),
        ],
        "Proyecto": [
            pagina("acerca.py", "Metodología y metadatos", "menu_book"),
        ],
    }
)

with st.sidebar:
    cabecera_lateral()

navegacion.run()
