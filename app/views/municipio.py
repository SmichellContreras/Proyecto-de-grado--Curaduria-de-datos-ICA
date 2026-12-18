from html import escape

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from components import estado
from components.graficos import COLOR_NEUTRO, COLOR_PRINCIPAL, CONFIG, ajustar
from components.ui import encabezado, estado_vacio, nota_fuente, pie_pagina, seccion
from ica.datos.publicado import (
    CODIGO_BUCARAMANGA,
    TEMAS,
    presencia_por_tema,
    tarifas_comparadas,
)

norm = estado.normativo()

encabezado(
    "Consulta por municipio",
    "Norma que regula el ICA, tarifas por actividad económica y disposiciones del estatuto "
    "tributario de cada municipio, con el artículo y la página donde se encuentran.",
    etiqueta="Conjunto normativo",
)

if not norm.disponible:
    estado_vacio("Conjunto no disponible", "Ejecute scripts/curar_matriz.py.")
    st.stop()

municipios = norm.municipios.sort_values(["departamento", "municipio"])
departamentos = sorted(municipios["departamento"].unique())
inicial = municipios.loc[municipios["codigo_dane"].eq(CODIGO_BUCARAMANGA)].iloc[0]

c1, c2 = st.columns(2)
departamento = c1.selectbox(
    "Departamento", departamentos, index=departamentos.index(inicial["departamento"])
)
opciones = municipios[municipios["departamento"].eq(departamento)]
nombres = opciones["municipio"].tolist()
indice = nombres.index(inicial["municipio"]) if departamento == inicial["departamento"] else 0
nombre = c2.selectbox("Municipio", nombres, index=indice)
fila = opciones[opciones["municipio"].eq(nombre)].iloc[0]
codigo = int(fila["codigo_dane"])

norma = norm.normas[norm.normas["codigo_dane"].eq(codigo)]
norma = norma.iloc[0] if len(norma) else None
tarifas = tarifas_comparadas(norm.tarifas, norm.municipios, codigo)
temas = presencia_por_tema(norm.disposiciones, codigo)

col_ficha, col_temas = st.columns([1, 2], gap="large")
with col_ficha:
    seccion("Ficha")
    if norma is not None and pd.notna(norma["tipo_norma"]):
        numero = f" {int(norma['numero_norma'])}" if pd.notna(norma["numero_norma"]) else ""
        anio = f" de {int(norma['anio_norma'])}" if pd.notna(norma["anio_norma"]) else ""
        texto_norma = f"{norma['tipo_norma']}{numero}{anio}"
    else:
        texto_norma = "No registrada"
    actualizacion = (
        str(int(norma["anio_actualizacion"]))
        if norma is not None and pd.notna(norma["anio_actualizacion"])
        else "Sin dato"
    )
    original = (
        escape(str(norma["norma_texto_original"]))
        if norma is not None and pd.notna(norma["norma_texto_original"])
        else "—"
    )
    st.markdown(
        f"""<dl class="ficha">
              <dt>Municipio</dt><dd>{escape(nombre.title())}, {escape(departamento.title())}</dd>
              <dt>Código DIVIPOLA</dt><dd><code>{codigo:05d}</code></dd>
              <dt>Norma vigente</dt><dd>{escape(texto_norma)}</dd>
              <dt>Última actualización</dt><dd>{actualizacion}</dd>
              <dt>Texto en la matriz de origen</dt><dd style="font-weight:400">{original}</dd>
            </dl>""",
        unsafe_allow_html=True,
    )

with col_temas:
    seccion(
        "Contenido de la norma por tema", "Elementos que la norma contempla de los registrados."
    )
    if temas.empty:
        estado_vacio("Sin disposiciones", "El municipio no tiene disposiciones registradas.")
    else:
        temas = temas.sort_values("tema_nombre", ascending=False)
        fig = go.Figure()
        fig.add_bar(
            y=temas["tema_nombre"],
            x=temas["elementos"],
            orientation="h",
            marker_color="#E9E3D6",
            name="Elementos registrados",
            hovertemplate="%{y}: %{x} elementos<extra></extra>",
        )
        fig.add_bar(
            y=temas["tema_nombre"],
            x=temas["contemplados"],
            orientation="h",
            marker_color=COLOR_PRINCIPAL,
            name="Contemplados en la norma",
            hovertemplate="%{y}: %{x} contemplados<extra></extra>",
        )
        fig.update_layout(barmode="overlay", bargap=0.35)
        fig.update_xaxes(title=None, showgrid=True, gridcolor="#ECE7DC")
        fig.update_yaxes(title=None, tickfont=dict(size=11))
        st.plotly_chart(ajustar(fig, 380), width="stretch", config=CONFIG)

seccion(
    "Tarifas por sección CIIU",
    "Tarifa por mil sobre los ingresos brutos: rango del municipio frente a las medianas del "
    "departamento y del conjunto.",
)
if tarifas.empty:
    estado_vacio("Sin tarifas", "El municipio no tiene tarifas registradas.")
else:
    graf = tarifas[tarifas["estado_tarifa"].eq("con_tarifa")].sort_values(
        "seccion_ciiu", ascending=False
    )
    etiquetas = graf["seccion_ciiu"] + " · " + graf["actividad_economica"].str.slice(0, 48)
    minimo = graf["tarifa_minima_por_mil"].fillna(graf["tarifa_maxima_por_mil"])
    maximo = graf["tarifa_maxima_por_mil"]
    fig = go.Figure()
    segmentos_x, segmentos_y = [], []
    for y, a, b in zip(etiquetas, minimo, maximo, strict=True):
        segmentos_x += [a, b, None]
        segmentos_y += [y, y, None]
    fig.add_scatter(
        x=segmentos_x,
        y=segmentos_y,
        mode="lines",
        line=dict(color=COLOR_PRINCIPAL, width=3),
        hoverinfo="skip",
        showlegend=False,
    )
    fig.add_scatter(
        x=pd.concat([minimo, maximo]),
        y=pd.concat([etiquetas, etiquetas]),
        mode="markers",
        marker=dict(color=COLOR_PRINCIPAL, size=9),
        name=f"Tarifas de {nombre.title()} (mínima y máxima)",
        hovertemplate="%{y}: %{x:.2f} ‰<extra></extra>",
    )
    fig.add_scatter(
        x=graf["mediana_departamento"],
        y=etiquetas,
        mode="markers",
        marker=dict(symbol="diamond-open", size=10, line=dict(width=2, color="#D0612F")),
        name=f"Mediana de {departamento.title()} (tarifa máxima)",
        hovertemplate="Mediana departamental: %{x:.2f} ‰<extra></extra>",
    )
    fig.add_scatter(
        x=graf["mediana_conjunto"],
        y=etiquetas,
        mode="markers",
        marker=dict(symbol="line-ns", size=12, line=dict(width=2, color=COLOR_NEUTRO)),
        name="Mediana de los 507 municipios (tarifa máxima)",
        hovertemplate="Mediana del conjunto: %{x:.2f} ‰<extra></extra>",
    )
    fig.update_xaxes(title="Tarifa por mil", ticksuffix=" ‰", rangemode="tozero")
    fig.update_yaxes(title=None, tickfont=dict(size=11))
    st.plotly_chart(ajustar(fig, max(320, 26 * len(graf) + 80)), width="stretch", config=CONFIG)
    sin_tarifa = tarifas[~tarifas["estado_tarifa"].eq("con_tarifa")]
    if len(sin_tarifa):
        nota_fuente(
            f"{len(sin_tarifa)} secciones sin tarifa registrada o no sujetas: "
            + ", ".join(sin_tarifa["seccion_ciiu"])
            + "."
        )
    with st.expander("Ver tabla de tarifas"):
        st.dataframe(
            tarifas,
            hide_index=True,
            width="stretch",
            column_config={
                "seccion_ciiu": "Sección",
                "actividad_economica": "Actividad económica",
                "tarifa_minima_por_mil": st.column_config.NumberColumn("Mínima ‰", format="%.2f"),
                "tarifa_maxima_por_mil": st.column_config.NumberColumn("Máxima ‰", format="%.2f"),
                "estado_tarifa": "Estado",
                "mediana_departamento": st.column_config.NumberColumn(
                    "Mediana depto. ‰", format="%.2f"
                ),
                "mediana_conjunto": st.column_config.NumberColumn(
                    "Mediana conjunto ‰", format="%.2f"
                ),
            },
        )

seccion("Disposiciones de la norma", "Texto de cada elemento, con su ubicación en la norma.")
disp = norm.disposiciones[norm.disposiciones["codigo_dane"].eq(codigo)]
if disp.empty:
    estado_vacio("Sin disposiciones", "El municipio no tiene disposiciones registradas.")
else:
    temas_mun = sorted(disp["tema"].unique(), key=lambda t: TEMAS.get(t, t))
    tema = st.selectbox("Tema", temas_mun, format_func=lambda t: TEMAS.get(t, t))
    solo_presentes = st.toggle("Mostrar solo los elementos contemplados", value=True)
    sel = disp[disp["tema"].eq(tema)]
    if solo_presentes:
        sel = sel[sel["presente"].eq("Sí")]
    if sel.empty:
        st.caption("La norma no contempla elementos de este tema.")
    for _, d in sel.iterrows():
        ubicacion = " · ".join(
            x
            for x in (
                f"art. {d['articulo']}" if pd.notna(d["articulo"]) else "",
                f"p. {d['pagina']}" if pd.notna(d["pagina"]) else "",
            )
            if x
        )
        marca = "" if d["presente"] == "Sí" else " (no contemplado)"
        with st.expander(f"{d['elemento']}{marca}" + (f" — {ubicacion}" if ubicacion else "")):
            if pd.notna(d["definicion"]):
                st.markdown(
                    f'<div class="fuente">{escape(str(d["definicion"]))}</div>',
                    unsafe_allow_html=True,
                )
            else:
                st.caption("Sin texto registrado.")

seccion("Descargar datos del municipio")
c1, c2, c3 = st.columns(3)
sufijo = f"{codigo:05d}"
c1.download_button(
    "Tarifas (CSV)",
    estado.csv_bytes(norm.tarifas[norm.tarifas["codigo_dane"].eq(codigo)]),
    f"tarifas_{sufijo}.csv",
    "text/csv",
    width="stretch",
)
c2.download_button(
    "Disposiciones (CSV)",
    estado.csv_bytes(disp),
    f"disposiciones_{sufijo}.csv",
    "text/csv",
    width="stretch",
)
caract = norm.caracteristicas[norm.caracteristicas["codigo_dane"].eq(codigo)].merge(
    norm.variables, on="id_variable", how="left"
)
c3.download_button(
    "Características (CSV)",
    estado.csv_bytes(caract),
    f"caracteristicas_{sufijo}.csv",
    "text/csv",
    width="stretch",
)
pie_pagina()
