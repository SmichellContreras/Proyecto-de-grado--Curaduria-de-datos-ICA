import plotly.graph_objects as go
import streamlit as st

from components import estado
from components.graficos import (
    COLOR_NEUTRO,
    COLOR_PRINCIPAL,
    COLOR_SUAVE,
    CONFIG,
    EJE_MM,
    MIL_MILLONES,
    ajustar,
)
from components.ui import (
    encabezado,
    estado_vacio,
    nota_fuente,
    numero,
    pie_pagina,
    seccion,
    tarjeta_kpi,
)
from ica.datos.publicado import ANIO_CAMBIO_REGIMEN

norm = estado.normativo()
rec = estado.recaudo()

encabezado(
    "Impuesto de Industria y Comercio · Datos abiertos",
    "Conjunto curado y documentado sobre la regulación del ICA en los municipios de Colombia y "
    "sobre el recaudo del impuesto en Bucaramanga, construido a partir de fuentes oficiales.",
    etiqueta="Panorama",
)

if not (norm.disponible and rec.disponible):
    estado_vacio(
        "Aún no hay datos publicados",
        "Ejecute scripts/curar_matriz.py y scripts/construir_serie_recaudo.py.",
    )
    st.stop()

anual = rec.anual.dropna(subset=["recaudo_anual"])
completos = anual[anual["meses_con_dato"].eq(12)]
ultimo = completos.iloc[-1]
con_tarifa = norm.tarifas["estado_tarifa"].eq("con_tarifa")

c1, c2, c3, c4 = st.columns(4)
with c1:
    tarjeta_kpi(
        f"Recaudo ICA {int(ultimo.anio)}",
        f"$ {numero(ultimo.recaudo_anual / MIL_MILLONES, 1)} mil M",
        "Bucaramanga, frente al año anterior",
        ultimo.variacion_anual * 100,
    )
with c2:
    meses = rec.mensual["recaudo_mes"].notna().sum()
    tarjeta_kpi(
        "Serie mensual",
        f"{int(rec.mensual.anio.min())}–{int(rec.mensual.anio.max())}",
        f"{meses} meses con dato de {len(rec.mensual)}",
    )
with c3:
    tarjeta_kpi(
        "Municipios",
        numero(len(norm.municipios)),
        f"en {norm.municipios['departamento'].nunique()} departamentos",
    )
with c4:
    tarjeta_kpi(
        "Tarifas por actividad",
        numero(con_tarifa.sum()),
        f"de {numero(len(norm.tarifas))} combinaciones municipio–sección CIIU",
    )

seccion(
    "Recaudo anual del ICA en Bucaramanga",
    "Impuesto del año (vigencia actual) y cartera de años anteriores, en pesos corrientes.",
)
fig = go.Figure()
fig.add_bar(
    x=anual["anio"],
    y=anual["vigencia_actual"] / MIL_MILLONES,
    name="Vigencia actual",
    marker_color=COLOR_PRINCIPAL,
    hovertemplate="%{x}: $ %{y:,.1f} mil M<extra>Vigencia actual</extra>",
)
fig.add_bar(
    x=anual["anio"],
    y=anual["vigencias_anteriores"] / MIL_MILLONES,
    name="Vigencias anteriores",
    marker_color=COLOR_SUAVE,
    hovertemplate="%{x}: $ %{y:,.1f} mil M<extra>Vigencias anteriores</extra>",
)
fig.add_vline(x=ANIO_CAMBIO_REGIMEN - 0.5, line=dict(color=COLOR_NEUTRO, dash="dot", width=1))
fig.add_annotation(
    x=ANIO_CAMBIO_REGIMEN - 0.5,
    y=1,
    yref="paper",
    text="Retención y autorretención<br>(Acuerdo 033 de 2020)",
    showarrow=False,
    xanchor="right",
    yanchor="top",
    align="right",
    font=dict(size=11, color="#6B655B"),
    xshift=-6,
)
fig.update_layout(barmode="stack", bargap=0.25)
fig.update_yaxes(tickformat=",.0f", title=EJE_MM, title_font=dict(size=12, color="#6B655B"))
fig.update_xaxes(dtick=1, title=None)
st.plotly_chart(ajustar(fig, 400), width="stretch", config=CONFIG)
nota_fuente(
    "Fuente: Alcaldía de Bucaramanga, ejecución presupuestal de ingresos (2010-2026). "
    "2011 tiene meses sin reporte, pero su cifra anual sale del acumulado de diciembre. El año "
    "en curso no se incluye porque está incompleto."
)

col_a, col_b = st.columns([1, 1.15], gap="large")
with col_a:
    seccion(
        "Norma vigente por año de expedición", "Municipios según el año de su estatuto del ICA."
    )
    anios = norm.normas["anio_norma"].dropna().astype(int).value_counts().sort_index()
    fig = go.Figure(
        go.Bar(
            x=anios.index,
            y=anios.values,
            marker_color=COLOR_PRINCIPAL,
            hovertemplate="%{x}: %{y} municipios<extra></extra>",
        )
    )
    fig.update_yaxes(title="Municipios", title_font=dict(size=12, color="#6B655B"))
    fig.update_xaxes(title=None)
    st.plotly_chart(ajustar(fig, 300), width="stretch", config=CONFIG)
    sin_anio = norm.normas["anio_norma"].isna().sum()
    nota_fuente(f"{sin_anio} municipios no registran el año de su norma en la matriz de origen.")

with col_b:
    seccion("Municipios por departamento", "Cobertura del conjunto normativo.")
    deptos = norm.municipios["departamento"].value_counts().sort_values()
    fig = go.Figure(
        go.Bar(
            x=deptos.values,
            y=deptos.index.str.title(),
            orientation="h",
            marker_color=COLOR_PRINCIPAL,
            text=deptos.values,
            textposition="outside",
            cliponaxis=False,
            hovertemplate="%{y}: %{x} municipios<extra></extra>",
        )
    )
    fig.update_xaxes(visible=False, range=[0, deptos.max() * 1.15])
    fig.update_yaxes(title=None, tickfont=dict(size=11))
    st.plotly_chart(ajustar(fig, max(300, 18 * len(deptos))), width="stretch", config=CONFIG)

nota_fuente(
    "Fuente del conjunto normativo: matriz de normas municipales del ICA entregada por la "
    "dirección del proyecto, curada y validada contra DIVIPOLA (DANE)."
)
pie_pagina()
