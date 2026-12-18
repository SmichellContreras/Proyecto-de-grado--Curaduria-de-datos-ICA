import plotly.graph_objects as go
import streamlit as st

from components import estado
from components.graficos import COLOR_NEUTRO, COLOR_PRINCIPAL, CONFIG, ajustar
from components.ui import (
    encabezado,
    estado_vacio,
    nota_fuente,
    numero,
    pie_pagina,
    seccion,
    tarjeta_kpi,
)
from ica.datos.publicado import CODIGO_BUCARAMANGA

norm = estado.normativo()

encabezado(
    "Tarifas comparadas",
    "Distribución de la tarifa del ICA entre municipios para una misma actividad económica, "
    "agrupada por departamento.",
    etiqueta="Conjunto normativo",
)

if not norm.disponible:
    estado_vacio("Conjunto no disponible", "Ejecute scripts/curar_matriz.py.")
    st.stop()

secciones = (
    norm.tarifas[["seccion_ciiu", "actividad_economica"]]
    .drop_duplicates()
    .sort_values("seccion_ciiu")
    .set_index("seccion_ciiu")["actividad_economica"]
)
c1, c2 = st.columns([2, 1])
seccion_ciiu = c1.selectbox(
    "Sección CIIU",
    secciones.index,
    index=list(secciones.index).index("G"),
    format_func=lambda s: f"{s} · {secciones[s]}",
)
medida = c2.radio(
    "Tarifa",
    ["tarifa_maxima_por_mil", "tarifa_minima_por_mil"],
    horizontal=True,
    format_func=lambda m: "Máxima" if "maxima" in m else "Mínima",
)

datos = (
    norm.tarifas[
        norm.tarifas["seccion_ciiu"].eq(seccion_ciiu)
        & norm.tarifas["estado_tarifa"].eq("con_tarifa")
    ]
    .merge(norm.municipios[["codigo_dane", "municipio", "departamento"]], on="codigo_dane")
    .dropna(subset=[medida])
)
if datos.empty:
    estado_vacio("Sin tarifas", "No hay tarifas registradas para esta sección.")
    st.stop()

valores = datos[medida]
bucaramanga = datos.loc[datos["codigo_dane"].eq(CODIGO_BUCARAMANGA), medida]
k1, k2, k3, k4 = st.columns(4)
with k1:
    tarjeta_kpi("Municipios con tarifa", numero(len(datos)), f"de {len(norm.municipios)}")
with k2:
    tarjeta_kpi("Mediana", f"{numero(valores.median(), 1)} ‰", "por mil")
with k3:
    tarjeta_kpi(
        "Rango", f"{numero(valores.min(), 1)}–{numero(valores.max(), 1)} ‰", "mínimo y máximo"
    )
with k4:
    tarjeta_kpi(
        "Bucaramanga",
        f"{numero(bucaramanga.iat[0], 1)} ‰" if len(bucaramanga) else "—",
        "en esta sección",
    )

seccion(
    "Distribución por departamento", "Cada punto es un municipio; la caja resume el departamento."
)
orden = datos.groupby("departamento")[medida].median().sort_values().index
fig = go.Figure()
fig.add_box(
    y=datos["departamento"].str.title(),
    x=datos[medida],
    orientation="h",
    boxpoints="all",
    jitter=0.4,
    pointpos=0,
    marker=dict(color=COLOR_PRINCIPAL, size=5, opacity=0.55),
    line=dict(color=COLOR_NEUTRO, width=1),
    fillcolor="rgba(0,0,0,0)",
    customdata=datos["municipio"].str.title(),
    hovertemplate="%{customdata}: %{x:.2f} ‰<extra></extra>",
    showlegend=False,
)
if len(bucaramanga):
    fig.add_scatter(
        x=[bucaramanga.iat[0]],
        y=["Santander"],
        mode="markers+text",
        marker=dict(color="#D0612F", size=11, line=dict(color="#FBF9F4", width=1.5)),
        text=["Bucaramanga"],
        textposition="top center",
        textfont=dict(size=11, color="#1F1D1A"),
        hovertemplate="Bucaramanga: %{x:.2f} ‰<extra></extra>",
        showlegend=False,
    )
fig.update_yaxes(
    title=None,
    categoryorder="array",
    categoryarray=[d.title() for d in orden],
    tickfont=dict(size=11),
)
fig.update_xaxes(title="Tarifa por mil", ticksuffix=" ‰", showgrid=True, gridcolor="#ECE7DC")
st.plotly_chart(ajustar(fig, max(360, 30 * len(orden) + 80)), width="stretch", config=CONFIG)
nota_fuente(
    "Solo registros con tarifa. Las secciones CIIU agrupan actividades con tarifas distintas; "
    "por eso cada municipio registra una tarifa mínima y una máxima por sección."
)

seccion("Municipios con la tarifa más alta y más baja")
c1, c2 = st.columns(2)
cols = {"municipio": "Municipio", "departamento": "Departamento", medida: "Tarifa ‰"}
for col, titulo, asc in ((c1, "Más altas", False), (c2, "Más bajas", True)):
    with col:
        st.caption(titulo)
        st.dataframe(
            datos.sort_values(medida, ascending=asc)
            .head(10)[list(cols)]
            .rename(columns=cols)
            .assign(
                Municipio=lambda d: d["Municipio"].str.title(),
                Departamento=lambda d: d["Departamento"].str.title(),
            ),
            hide_index=True,
            width="stretch",
        )

fuera = datos[datos["fuera_rango_legal"]]
if len(fuera):
    nota_fuente(
        f"{len(fuera)} municipios registran en esta sección una tarifa fuera del intervalo de 2 a "
        "15 por mil (Ley 14 de 1983 y tarifa del sector financiero). Se publican sin corregir y "
        "marcadas en la columna fuera_rango_legal para su verificación."
    )

st.download_button(
    "Descargar tarifas de esta sección (CSV)",
    estado.csv_bytes(datos),
    f"tarifas_seccion_{seccion_ciiu}.csv",
    "text/csv",
)
pie_pagina()
