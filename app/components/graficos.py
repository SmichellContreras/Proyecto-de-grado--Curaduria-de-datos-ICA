"""Plantilla visual única para todos los gráficos Plotly de la plataforma.

Paleta categórica validada para daltonismo sobre el fondo #FBF9F4 (separación ΔE ≥ 11 entre
colores vecinos en deuteranopía y protanopía, contraste ≥ 3:1): azul tinta, terracota, verde.
El azul es la serie principal; la terracota marca lo que se destaca (Bucaramanga, la serie
cruda) y el gris cálido es contexto.
"""

from __future__ import annotations

import plotly.graph_objects as go
import plotly.io as pio

AZUL, TERRACOTA, VERDE = "#2E66A8", "#D0612F", "#2B9A80"
PALETA = [AZUL, TERRACOTA, VERDE]
COLOR_PRINCIPAL = AZUL
COLOR_DESTACADO = TERRACOTA
COLOR_SUAVE = "#A9C1DE"  # azul claro para la parte secundaria de una barra apilada
COLOR_NEUTRO = "#A39C90"  # gris cálido: contexto, nunca una serie más
COLOR_FONDO_SERIE = "#E9E3D6"  # barras de referencia (p. ej. elementos registrados)
COLOR_REJILLA = "#ECE7DC"
TINTA, TINTA_2 = "#1F1D1A", "#6B655B"
COLOR_REGIMEN = {
    "2010-2020: declaración anual": COLOR_NEUTRO,
    "2021 en adelante: retención": AZUL,
}
CONFIG = {"displayModeBar": False}

_SANS = "IBM Plex Sans, Segoe UI, sans-serif"

pio.templates["ica"] = go.layout.Template(
    layout=go.Layout(
        font=dict(family=_SANS, size=13, color=TINTA),
        colorway=PALETA,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        margin=dict(l=8, r=8, t=36, b=8),
        title=dict(font=dict(family="Newsreader, Georgia, serif", size=17, color=TINTA), x=0),
        xaxis=dict(
            showgrid=False,
            linecolor="#BDB5A6",
            ticks="outside",
            tickcolor="#BDB5A6",
            tickfont=dict(color=TINTA_2, size=12),
            title_font=dict(color=TINTA_2, size=12),
        ),
        yaxis=dict(
            gridcolor=COLOR_REJILLA,
            zeroline=False,
            linecolor="rgba(0,0,0,0)",
            tickfont=dict(color=TINTA_2, size=12),
            title_font=dict(color=TINTA_2, size=12),
        ),
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="left",
            x=0,
            title_text="",
            font=dict(size=12, color=TINTA_2),
        ),
        hoverlabel=dict(
            bgcolor="#FFFFFF", bordercolor="#BDB5A6", font=dict(family=_SANS, size=12, color=TINTA)
        ),
        separators=",.",
    )
)
pio.templates.default = "ica"


def ajustar(fig: go.Figure, alto: int = 380) -> go.Figure:
    fig.update_layout(height=alto)
    return fig


# Las cifras en pesos se grafican en miles de millones: es la unidad habitual de los
# informes de Hacienda y evita sufijos del SI (G, T) poco legibles en español.
MIL_MILLONES = 1e9
EJE_MM = "Miles de millones de pesos"
HOVER_MM = "$ %{y:,.1f} mil M"
