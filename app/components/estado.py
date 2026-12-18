"""Acceso a datos con caché, compartido entre vistas."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from ica.datos.publicado import (
    Normativo,
    Recaudo,
    cargar_normativo,
    cargar_recaudo,
    catalogo_archivos,
)


@st.cache_data(ttl=3600, show_spinner="Cargando el conjunto normativo…")
def normativo() -> Normativo:
    return cargar_normativo()


@st.cache_data(ttl=3600, show_spinner=False)
def recaudo() -> Recaudo:
    return cargar_recaudo()


@st.cache_data(ttl=3600, show_spinner=False)
def catalogo() -> pd.DataFrame:
    return catalogo_archivos()


@st.cache_data(show_spinner=False)
def csv_bytes(df: pd.DataFrame) -> bytes:
    """CSV en UTF-8 con BOM para que Excel muestre bien las tildes."""
    return df.to_csv(index=False).encode("utf-8-sig")


@st.cache_data(ttl=3600, show_spinner=False)
def reportes_calidad() -> dict[str, pd.DataFrame]:
    from ica.datos.publicado import cargar_reportes_calidad

    return cargar_reportes_calidad()


@st.cache_data(show_spinner=False)
def divipola() -> pd.DataFrame:
    """Todos los municipios del país (DANE), para asociar un documento aportado."""
    from ica.config import DIR_EXTERNAL

    tabla = pd.read_csv(DIR_EXTERNAL / "divipola_municipios.csv", dtype=str)
    tabla["codigo_dane"] = tabla["cod_mpio"].astype(int)
    return tabla.sort_values(["dpto", "nom_mpio"], ignore_index=True)


def almacen_aportes():
    from ica.asistente.almacen_aportes import AlmacenAportes
    from ica.config import github_token_aportes

    return AlmacenAportes(github_token_aportes())


@st.cache_data(ttl=600, show_spinner="Cargando los documentos aportados…")
def aportes() -> list[dict]:
    """Documentos aportados por usuarios. Si GitHub no responde, la plataforma sigue sin ellos."""
    from ica.asistente.almacen_aportes import ErrorAlmacen

    try:
        return almacen_aportes().listar()
    except ErrorAlmacen:
        return []


@st.cache_resource(show_spinner=False, max_entries=4)
def indice_aportes(ids: tuple[str, ...]):
    """Índice de búsqueda de los aportes; se rehace solo cuando cambia la lista."""
    from ica.asistente.documentos_usuario import indice_aportes as construir

    return construir([a for a in aportes() if a["id"] in ids])


@st.cache_data(ttl=3600, show_spinner=False)
def experimento() -> dict[str, pd.DataFrame]:
    from ica.datos.publicado import cargar_experimento

    return cargar_experimento()
