import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from components import estado
from components.graficos import (
    AZUL,
    COLOR_NEUTRO,
    CONFIG,
    EJE_MM,
    MIL_MILLONES,
    TERRACOTA,
    TINTA,
    TINTA_2,
    ajustar,
)
from components.ui import (
    encabezado,
    estado_vacio,
    hallazgo,
    nota_fuente,
    numero,
    pie_pagina,
    seccion,
    tarjeta_kpi,
)

ORDEN = [
    "Ingenuo estacional",
    "ETS (Holt-Winters)",
    "SARIMA",
    "Regresión Ridge",
    "Random Forest",
    "XGBoost",
]

encabezado(
    "Predicción del recaudo",
    "¿Se predice mejor el recaudo mensual del ICA de Bucaramanga con datos curados? Los mismos "
    "seis modelos se entrenan con la serie leída directamente de los reportes publicados y con la "
    "serie curada, y ambos se califican contra los valores verificados.",
    etiqueta="Experimento · OE4",
)

exp = estado.experimento()
if exp["efecto_curaduria"].empty:
    estado_vacio("Sin resultados", "Ejecute scripts/ejecutar_experimento.py.")
    st.stop()


def holm(valores_p: pd.Series) -> pd.Series:
    """Ajuste de Holm por comparar varios modelos a la vez."""
    orden = valores_p.sort_values()
    ajustado, maximo = {}, 0.0
    for rango, (indice, p) in enumerate(orden.items()):
        maximo = max(maximo, min(1.0, p * (len(orden) - rango)))
        ajustado[indice] = maximo
    return pd.Series(ajustado).reindex(valores_p.index)


efecto = exp["efecto_curaduria"].set_index("modelo").reindex(ORDEN)
efecto["p_holm"] = holm(efecto["dm_valor_p"])
series = exp["series_cruda_curada"]
pron = exp["pronosticos"]
pron = pron[pron["version"].isin(["cruda", "curada"])]
distintos = series[series["motivo"] != "igual"]
mejor = efecto["MAPE_curada"].idxmin()
meses_prueba = pron["fecha"].nunique()

hallazgo(
    "Con los datos curados <strong>los seis modelos se equivocan menos</strong>: el error medio "
    f"baja entre {numero(efecto['mejora_relativa_%'].min())} % y "
    f"{numero(efecto['mejora_relativa_%'].max())} %. La diferencia la producen solo "
    f"{len(distintos)} de {len(series)} meses, pero entre ellos está el pico de declaración de "
    "marzo de 2017."
)

c1, c2, c3, c4 = st.columns(4)
with c1:
    tarjeta_kpi(
        "Mejor modelo",
        f"{numero(efecto.loc[mejor, 'MAPE_curada'], 1)} %",
        f"error medio de {mejor} con datos curados",
    )
with c2:
    tarjeta_kpi(
        "Mayor mejora",
        f"−{numero(efecto['mejora_relativa_%'].max())} %",
        f"del error de {efecto['mejora_relativa_%'].idxmax()} al curar los datos",
    )
with c3:
    tarjeta_kpi(
        "Mejoras significativas",
        f"{int((efecto['p_holm'] < 0.05).sum())} de {len(efecto)}",
        "Diebold-Mariano al 5 %, con ajuste de Holm",
    )
with c4:
    tarjeta_kpi(
        "Meses de prueba",
        numero(meses_prueba),
        f"pronóstico a un mes, {pron['fecha'].min():%m/%Y} a {pron['fecha'].max():%m/%Y}",
    )

# ---------------------------------------------------------------------------------------------
seccion(
    "Error de cada modelo según los datos de entrenamiento",
    "MAPE: error porcentual medio del pronóstico a un mes. Menor es mejor.",
)
y = list(range(len(ORDEN)))
fig = go.Figure()
for i, (_, fila) in enumerate(efecto.iterrows()):
    fig.add_shape(
        type="line",
        x0=fila["MAPE_curada"],
        x1=fila["MAPE_cruda"],
        y0=i,
        y1=i,
        line=dict(color=COLOR_NEUTRO, width=2),
    )
fig.add_scatter(
    x=efecto["MAPE_cruda"],
    y=y,
    mode="markers",
    name="Entrenado con datos crudos",
    marker=dict(color=TERRACOTA, size=12, line=dict(color="#FBF9F4", width=2)),
    customdata=efecto.index,
    hovertemplate="%{customdata}<br>Datos crudos: %{x:.1f} %<extra></extra>",
)
fig.add_scatter(
    x=efecto["MAPE_curada"],
    y=y,
    mode="markers",
    name="Entrenado con datos curados",
    marker=dict(color=AZUL, size=12, line=dict(color="#FBF9F4", width=2)),
    customdata=efecto.index,
    hovertemplate="%{customdata}<br>Datos curados: %{x:.1f} %<extra></extra>",
)
for i, (_, fila) in enumerate(efecto.iterrows()):
    marca = " ·  significativa" if fila["p_holm"] < 0.05 else ""
    fig.add_annotation(
        x=fila["MAPE_cruda"],
        y=i,
        text=f"−{fila['mejora_relativa_%']:.0f} %{marca}",
        showarrow=False,
        xanchor="left",
        xshift=12,
        font=dict(size=12, color=TINTA),
    )
fig.update_yaxes(tickvals=y, ticktext=ORDEN, autorange="reversed", showgrid=False)
fig.update_xaxes(
    title="MAPE (%)",
    ticksuffix=" %",
    showgrid=True,
    gridcolor="#ECE7DC",
    range=[10, efecto["MAPE_cruda"].max() + 7],
)
st.plotly_chart(ajustar(fig, 360), width="stretch", config=CONFIG)
nota_fuente(
    "Validación con origen móvil: cada mes se pronostica con un modelo entrenado solo con los "
    "meses anteriores. «Significativa»: prueba de Diebold-Mariano al 5 % con ajuste de Holm por "
    "comparar seis modelos."
)
with st.expander("Ver la tabla de resultados"):
    tabla = efecto[
        ["MAPE_cruda", "MAPE_curada", "mejora_relativa_%", "dm_estadistico", "dm_valor_p", "p_holm"]
    ].rename(
        columns={
            "MAPE_cruda": "MAPE crudo (%)",
            "MAPE_curada": "MAPE curado (%)",
            "mejora_relativa_%": "Reducción (%)",
            "dm_estadistico": "Estadístico DM",
            "dm_valor_p": "Valor p",
            "p_holm": "Valor p (Holm)",
        }
    )
    st.dataframe(tabla.round(3), width="stretch")

# ---------------------------------------------------------------------------------------------
seccion(
    "En qué se diferencian las dos series",
    "La serie cruda es lo que se obtiene leyendo cada reporte publicado tal como está. Coinciden "
    "en todos los meses salvo los marcados.",
)
fig = go.Figure()
fig.add_scatter(
    x=series["fecha"],
    y=series["curada"] / MIL_MILLONES,
    name="Serie curada",
    line=dict(color=AZUL, width=1.5),
    hovertemplate="%{x|%m/%Y}: $ %{y:,.1f} mil M<extra>Curada</extra>",
)
# Cada mes distinto se dibuja como un tramo desde el valor curado hasta el leído directamente.
tramos_x, tramos_y = [], []
for _, fila in distintos.iterrows():
    tramos_x += [fila["fecha"], fila["fecha"], None]
    tramos_y += [fila["curada"] / MIL_MILLONES, fila["cruda"] / MIL_MILLONES, None]
fig.add_scatter(
    x=tramos_x,
    y=tramos_y,
    mode="lines",
    line=dict(color=TERRACOTA, width=2),
    hoverinfo="skip",
    showlegend=False,
)
fig.add_scatter(
    x=distintos["fecha"],
    y=distintos["cruda"] / MIL_MILLONES,
    mode="markers",
    name="Lectura directa, donde difiere",
    marker=dict(color=TERRACOTA, size=9, line=dict(color="#FBF9F4", width=2)),
    customdata=distintos[["motivo"]].assign(c=distintos["curada"] / MIL_MILLONES),
    hovertemplate=(
        "%{x|%m/%Y}<br>Lectura directa: $ %{y:,.1f} mil M<br>"
        "Curada: $ %{customdata[1]:,.1f} mil M<br>%{customdata[0]}<extra></extra>"
    ),
)
marzo = series[series["periodo"] == "2017-03"]
if not marzo.empty:
    fig.add_annotation(
        x=marzo["fecha"].iat[0],
        y=marzo["curada"].iat[0] / MIL_MILLONES,
        text="Marzo de 2017: PDF escaneado,<br>la lectura directa lo pierde",
        showarrow=True,
        arrowhead=0,
        arrowcolor=TINTA_2,
        ax=70,
        ay=-10,
        xanchor="left",
        align="left",
        font=dict(size=11, color=TINTA_2),
    )
fig.update_yaxes(title=EJE_MM, tickformat=",.0f")
st.plotly_chart(ajustar(fig, 380), width="stretch", config=CONFIG)
with st.expander(f"Ver los {len(distintos)} meses distintos y su causa"):
    vista = distintos.assign(
        curada=lambda d: (d["curada"] / MIL_MILLONES).round(2),
        cruda=lambda d: (d["cruda"] / MIL_MILLONES).round(2),
        diferencia=lambda d: (d["diferencia"] / d["curada"].where(d["curada"] != 0) * 100).round(1),
    )[["periodo", "curada", "cruda", "diferencia", "motivo"]]
    st.dataframe(
        vista.rename(
            columns={
                "periodo": "Mes",
                "curada": "Curada (mil M)",
                "cruda": "Cruda (mil M)",
                "diferencia": "Diferencia (%)",
                "motivo": "Causa",
            }
        ),
        hide_index=True,
        width="stretch",
    )

# ---------------------------------------------------------------------------------------------
seccion(
    "Pronóstico frente a lo observado",
    "Cada punto es un pronóstico hecho un mes antes, sin conocer el valor real.",
)
modelo = st.selectbox("Modelo", ORDEN, index=ORDEN.index(mejor))
p = pron[pron["modelo"] == modelo].pivot_table(
    index="fecha", columns="version", values="pronostico"
)
real = pron[pron["modelo"] == modelo].groupby("fecha")["real"].first()
fig = go.Figure()
fig.add_scatter(
    x=real.index,
    y=real / MIL_MILLONES,
    name="Observado",
    line=dict(color=TINTA, width=1.5),
    hovertemplate="%{x|%m/%Y}: $ %{y:,.1f} mil M<extra>Observado</extra>",
)
fig.add_scatter(
    x=p.index,
    y=p["curada"] / MIL_MILLONES,
    name="Pronóstico con datos curados",
    line=dict(color=AZUL, width=2),
    hovertemplate="%{x|%m/%Y}: $ %{y:,.1f} mil M<extra>Curados</extra>",
)
fig.add_scatter(
    x=p.index,
    y=p["cruda"] / MIL_MILLONES,
    name="Pronóstico con datos crudos",
    line=dict(color=TERRACOTA, width=2, dash="dot"),
    hovertemplate="%{x|%m/%Y}: $ %{y:,.1f} mil M<extra>Crudos</extra>",
)
fig.add_vline(x=pd.Timestamp("2021-01-01"), line=dict(color=COLOR_NEUTRO, dash="dot", width=1))
fig.add_annotation(
    x=pd.Timestamp("2021-01-01"),
    y=1,
    yref="paper",
    text="Retención del ICA (2021)",
    showarrow=False,
    xanchor="left",
    xshift=6,
    font=dict(size=11, color=TINTA_2),
)
fig.update_yaxes(title=EJE_MM, tickformat=",.0f")
st.plotly_chart(ajustar(fig, 400), width="stretch", config=CONFIG)

# ---------------------------------------------------------------------------------------------
seccion(
    "Dónde se produce la mejora",
    "Puntos de error porcentual que se ahorran con datos curados, por año de prueba.",
)
pa = pron.assign(
    ape=lambda d: (d["real"] - d["pronostico"]).abs() / d["real"] * 100,
    anio=lambda d: d["fecha"].dt.year,
)
por_anio = pa.pivot_table(index=["modelo", "anio"], columns="version", values="ape")
mejora = (por_anio["cruda"] - por_anio["curada"]).unstack("anio").reindex(ORDEN)
limite = float(np.nanmax(np.abs(mejora.to_numpy())))
fig = go.Figure(
    go.Heatmap(
        z=mejora.to_numpy(),
        x=[str(a) for a in mejora.columns],
        y=ORDEN,
        zmin=-limite,
        zmax=limite,
        colorscale=[[0, "#E39A78"], [0.5, "#F3EFE6"], [1, "#7FA3CF"]],
        text=np.round(mejora.to_numpy()).astype(int),
        texttemplate="%{text}",
        textfont=dict(size=11, color=TINTA),
        xgap=2,
        ygap=2,
        colorbar=dict(title=dict(text="puntos", side="right"), thickness=10, outlinewidth=0),
        hovertemplate="%{y} · %{x}: %{z:.1f} puntos a favor de la curada<extra></extra>",
    )
)
fig.update_yaxes(autorange="reversed", showgrid=False)
fig.update_xaxes(showgrid=False, ticks="", type="category")
st.plotly_chart(ajustar(fig, 330), width="stretch", config=CONFIG)
nota_fuente(
    "Azul: la serie curada se equivoca menos ese año; terracota: se equivoca más. La mejora se "
    "concentra en los años siguientes a cada error de la serie cruda (2018-2019 y 2023), porque "
    "los modelos trasladan el patrón estacional mal registrado a los pronósticos posteriores."
)

with st.expander("Cómo se construyó el experimento"):
    st.markdown(
        """
**Serie curada.** La serie mensual de la fase 2, verificada al peso con los informes de gestión
de la Secretaría de Hacienda.

**Serie cruda.** El periodo de cada reporte se toma del nombre del archivo publicado y el valor
de su columna «recaudo del mes» (en enero, el acumulado). Los PDF escaneados no se transcriben,
los meses sin reporte no se deducen del siguiente y los huecos se interpolan.

**Modelos.** Ingenuo estacional, ETS (Holt-Winters), SARIMA, regresión Ridge, Random Forest y
XGBoost, con la misma configuración para ambas series. SARIMA y los de machine learning trabajan
sobre el logaritmo del recaudo y reciben un indicador del cambio de régimen de 2021.

**Evaluación.** Origen móvil de enero de 2016 a septiembre de 2026: cada mes se pronostica
con lo anterior. Ambas versiones se califican contra la serie curada y la diferencia se prueba
con Diebold-Mariano.

Código: `src/ica/modelado/` y `scripts/ejecutar_experimento.py`. Análisis completo:
`notebooks/06_experimento_crudo_vs_curado.ipynb`.
"""
    )

pie_pagina()
