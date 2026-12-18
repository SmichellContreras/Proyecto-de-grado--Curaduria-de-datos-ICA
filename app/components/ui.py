"""Componentes visuales compartidos por todas las vistas de la plataforma."""

from __future__ import annotations

from html import escape
from pathlib import Path

import streamlit as st

_CSS = (Path(__file__).resolve().parents[1] / "assets" / "estilo.css").read_text(encoding="utf-8")


def aplicar_estilo() -> None:
    st.markdown(f"<style>{_CSS}</style>", unsafe_allow_html=True)


def encabezado(titulo: str, descripcion: str, etiqueta: str | None = None) -> None:
    chip = f'<span class="enc-etiqueta">{escape(etiqueta)}</span>' if etiqueta else ""
    st.markdown(
        f"""<div class="enc">
              {chip}
              <h1>{escape(titulo)}</h1>
              <p>{escape(descripcion)}</p>
            </div>""",
        unsafe_allow_html=True,
    )


def tarjeta_kpi(
    etiqueta: str, valor: str, detalle: str = "", tendencia: float | None = None
) -> None:
    clase, signo = "", ""
    if tendencia is not None:
        clase = "sube" if tendencia >= 0 else "baja"
        signo = f'<span class="kpi-tend {clase}">{"+" if tendencia >= 0 else ""}{tendencia:.1f} %</span>'
    st.markdown(
        f"""<div class="kpi">
              <div class="kpi-etq">{escape(etiqueta)}</div>
              <div class="kpi-val">{escape(valor)}</div>
              <div class="kpi-det">{signo}{escape(detalle)}</div>
            </div>""",
        unsafe_allow_html=True,
    )


def seccion(titulo: str, subtitulo: str = "") -> None:
    sub = f"<p>{escape(subtitulo)}</p>" if subtitulo else ""
    st.markdown(f'<div class="sec"><h3>{escape(titulo)}</h3>{sub}</div>', unsafe_allow_html=True)


def hallazgo(html: str) -> None:
    """Una idea principal de la página, en serif y entre filetes. Admite <strong>."""
    st.markdown(f'<div class="hallazgo">{html}</div>', unsafe_allow_html=True)


def cabecera_lateral() -> None:
    st.markdown(
        """<div class="cabecera">
             <div class="sello">UTS · Datos abiertos</div>
             <div class="nombre">El ICA en cifras</div>
             <div class="lema">Normas del Impuesto de Industria y Comercio en Colombia y recaudo
             de Bucaramanga, curados a partir de fuentes oficiales.</div>
           </div>""",
        unsafe_allow_html=True,
    )


def nota_fuente(texto: str) -> None:
    """Fuente de una cifra o gráfico, en letra pequeña bajo el elemento."""
    st.markdown(f'<div class="nota-fuente">{texto}</div>', unsafe_allow_html=True)


def aviso(texto: str) -> None:
    st.markdown(f'<div class="aviso">{texto}</div>', unsafe_allow_html=True)


def estado_vacio(titulo: str, mensaje: str) -> None:
    st.markdown(
        f"""<div class="vacio"><h4>{escape(titulo)}</h4><p>{escape(mensaje)}</p></div>""",
        unsafe_allow_html=True,
    )


def pie_pagina() -> None:
    st.markdown(
        """<div class="pie">
             Unidades Tecnológicas de Santander · Grupo de Investigación en Ingeniería del Software (GRIIS)<br>
             Datos abiertos conforme a la Ley 1712 de 2014 y la Resolución MinTIC 1519 de 2020 ·
             Licencia CC BY 4.0
           </div>""",
        unsafe_allow_html=True,
    )


def pesos(valor: float, decimales: int = 1) -> str:
    """Formato compacto en pesos colombianos: $ 312,4 mil M / $ 845 M."""
    if valor is None:
        return "—"
    if abs(valor) >= 1e9:
        texto = f"{valor / 1e9:,.{decimales}f} mil M"
    elif abs(valor) >= 1e6:
        texto = f"{valor / 1e6:,.0f} M"
    else:
        texto = f"{valor:,.0f}"
    return "$ " + texto.replace(",", "X").replace(".", ",").replace("X", ".")


def numero(valor: float, decimales: int = 0) -> str:
    """Número con separadores colombianos: 1.234,5."""
    texto = f"{valor:,.{decimales}f}"
    return texto.replace(",", "X").replace(".", ",").replace("X", ".")
