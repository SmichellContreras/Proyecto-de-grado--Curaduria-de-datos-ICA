import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from components import estado
from components.graficos import (
    COLOR_PRINCIPAL,
    COLOR_REGIMEN,
    CONFIG,
    EJE_MM,
    MIL_MILLONES,
    ajustar,
)
from components.ui import encabezado, estado_vacio, nota_fuente, numero, pie_pagina, seccion
from ica.datos.publicado import ANIO_CAMBIO_REGIMEN, participacion_mensual

MESES = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]

rec = estado.recaudo()

encabezado(
    "Recaudo del ICA en Bucaramanga",
    "Serie mensual construida a partir de los reportes oficiales de ejecución presupuestal de "
    "ingresos de la Alcaldía, verificada contra los informes de gestión de Hacienda.",
    etiqueta="Serie de recaudo",
)

if not rec.disponible:
    estado_vacio("Serie no disponible", "Ejecute scripts/construir_serie_recaudo.py.")
    st.stop()

mensual = rec.mensual
anio_min, anio_max = int(mensual.anio.min()), int(mensual.anio.max())
desde, hasta = st.slider(
    "Periodo", anio_min, anio_max, (anio_min, anio_max), help="Años incluidos en los gráficos."
)
vista = mensual[mensual["anio"].between(desde, hasta)]

pestana_serie, pestana_estacional, pestana_anual, pestana_verificacion = st.tabs(
    ["Serie mensual", "Estacionalidad", "Resumen anual", "Verificación y fuentes"]
)

with pestana_serie:
    fig = go.Figure()
    fig.add_scatter(
        x=vista["fecha"],
        y=vista["recaudo_mes"] / MIL_MILLONES,
        mode="lines",
        line=dict(color=COLOR_PRINCIPAL, width=1.8),
        connectgaps=False,
        name="Recaudo del mes",
        hovertemplate="%{x|%b %Y}: $ %{y:,.1f} mil M<extra></extra>",
    )
    if desde < ANIO_CAMBIO_REGIMEN <= hasta:
        fig.add_vrect(
            x0=pd.Timestamp(ANIO_CAMBIO_REGIMEN, 1, 1),
            x1=vista["fecha"].max(),
            fillcolor="#EAF0F7",
            opacity=0.5,
            line_width=0,
            layer="below",
            annotation_text="Retención y autorretención",
            annotation_position="top left",
            annotation_font=dict(size=11, color="#6B655B"),
        )
    fig.update_yaxes(tickformat=",.0f", title=EJE_MM, title_font=dict(size=12, color="#6B655B"))
    fig.update_xaxes(title=None)
    st.plotly_chart(ajustar(fig, 420), width="stretch", config=CONFIG)
    faltantes = vista[vista["recaudo_mes"].isna()]["periodo"].tolist()
    nota_fuente(
        "Los cortes en la línea son meses sin reporte publicado"
        + (f" ({', '.join(faltantes)})" if faltantes else "")
        + ". No se imputan valores."
    )

    seccion("Cómo se obtuvo cada mes", "Método de cálculo del recaudo mensual.")
    metodos = vista["estado"].value_counts().rename_axis("método").reset_index(name="meses")
    st.dataframe(
        metodos,
        hide_index=True,
        width="content",
        column_config={"método": "Método", "meses": "Meses"},
    )

with pestana_estacional:
    part = participacion_mensual(mensual)
    fig = go.Figure()
    for nombre, grupo in part.groupby("regimen"):
        fig.add_bar(
            x=[MESES[m - 1] for m in grupo["mes"]],
            y=grupo["participacion"] * 100,
            name=f"{nombre} ({grupo['anios'].max()} años)",
            marker_color=COLOR_REGIMEN[nombre],
            hovertemplate="%{x}: %{y:.1f} % del año<extra></extra>",
        )
    fig.update_layout(barmode="group", bargap=0.2)
    fig.update_yaxes(title="% del recaudo del año", ticksuffix=" %")
    st.plotly_chart(ajustar(fig, 400), width="stretch", config=CONFIG)
    nota_fuente(
        "Promedio de la participación de cada mes en el recaudo anual, solo con años completos. "
        "Hasta 2020 el impuesto se pagaba con la declaración anual (vencimiento en marzo). Desde "
        "2021 los grandes contribuyentes y el régimen común retienen y autorretienen durante el "
        "año (Acuerdo 033 de 2020, art. 44), y el recaudo se reparte entre los meses."
    )

with pestana_anual:
    anual = rec.anual[rec.anual["anio"].between(desde, hasta)].copy()
    tabla = anual.assign(
        recaudo=anual["recaudo_anual"] / MIL_MILLONES,
        actual=anual["vigencia_actual"] / MIL_MILLONES,
        anteriores=anual["vigencias_anteriores"] / MIL_MILLONES,
        presupuesto=anual["presupuesto_definitivo"] / MIL_MILLONES,
        ejecucion_pct=anual["ejecucion"] * 100,
        variacion_pct=anual["variacion_anual"] * 100,
    )[
        [
            "anio",
            "recaudo",
            "actual",
            "anteriores",
            "presupuesto",
            "ejecucion_pct",
            "variacion_pct",
            "meses_con_dato",
        ]
    ]
    st.dataframe(
        tabla,
        hide_index=True,
        width="stretch",
        column_config={
            "anio": st.column_config.NumberColumn("Año", format="%d"),
            "recaudo": st.column_config.NumberColumn("Recaudo (mil M)", format="%.1f"),
            "actual": st.column_config.NumberColumn("Vigencia actual", format="%.1f"),
            "anteriores": st.column_config.NumberColumn("Vigencias anteriores", format="%.1f"),
            "presupuesto": st.column_config.NumberColumn("Presupuesto definitivo", format="%.1f"),
            "ejecucion_pct": st.column_config.ProgressColumn(
                "Ejecución", format="%.1f %%", min_value=0, max_value=130
            ),
            "variacion_pct": st.column_config.NumberColumn("Variación anual", format="%+.1f %%"),
            "meses_con_dato": st.column_config.NumberColumn("Meses con dato"),
        },
    )
    nota_fuente(
        "Cifras en miles de millones de pesos corrientes. El año en curso está incompleto: su "
        "ejecución y variación no son comparables con los años cerrados."
    )
    c1, c2 = st.columns(2)
    c1.download_button(
        "Descargar serie mensual (CSV)",
        estado.csv_bytes(mensual.drop(columns="fecha")),
        "recaudo_ica_mensual.csv",
        "text/csv",
        width="stretch",
    )
    c2.download_button(
        "Descargar resumen anual (CSV)",
        estado.csv_bytes(rec.anual),
        "recaudo_ica_anual.csv",
        "text/csv",
        width="stretch",
    )

with pestana_verificacion:
    seccion(
        "Contraste con los informes de Hacienda",
        "Recaudo acumulado de la serie frente a la cifra publicada en cada informe.",
    )
    if rec.contraste.empty:
        estado_vacio(
            "Sin contraste", "No se encontró reports/fase2/contraste_informes_hacienda.csv."
        )
    else:
        st.dataframe(
            rec.contraste.assign(
                ica_informe=rec.contraste["ica_informe"] / MIL_MILLONES,
                recaudo_acumulado=rec.contraste["recaudo_acumulado"] / MIL_MILLONES,
                diferencia_pct=rec.contraste["diferencia_pct"] * 100,
            )[
                [
                    "informe",
                    "periodo",
                    "ubicacion",
                    "ica_informe",
                    "recaudo_acumulado",
                    "diferencia_pct",
                ]
            ],
            hide_index=True,
            width="stretch",
            column_config={
                "informe": "Informe",
                "periodo": "Corte",
                "ubicacion": "Ubicación",
                "ica_informe": st.column_config.NumberColumn("Informe (mil M)", format="%.3f"),
                "recaudo_acumulado": st.column_config.NumberColumn("Serie (mil M)", format="%.3f"),
                "diferencia_pct": st.column_config.NumberColumn("Diferencia", format="%.3f %%"),
            },
        )
        nota_fuente(
            "2024 y 2025 difieren solo por el redondeo a millones de los informes de gestión."
        )

    seccion("Reportes oficiales leídos", f"{len(rec.reportes)} archivos de la Alcaldía.")
    formatos = rec.reportes["formato"].value_counts()
    st.caption(" · ".join(f"{numero(n)} {f.upper()}" for f, n in formatos.items()))
    reportes = rec.reportes.sort_values(["anio", "mes"])
    st.dataframe(
        reportes[["anio", "mes", "archivo", "formato", "nota", "url"]],
        hide_index=True,
        width="stretch",
        column_config={
            "anio": st.column_config.NumberColumn("Año", format="%d"),
            "mes": "Mes",
            "archivo": "Archivo",
            "formato": "Formato",
            "nota": "Nota de lectura",
            "url": st.column_config.LinkColumn("Enlace oficial", display_text="Abrir"),
        },
    )

nota_fuente(
    'Fuente: <a href="https://www.bucaramanga.gov.co/transparencia/ejecucion-presupuestal/" '
    'target="_blank">Alcaldía de Bucaramanga, ejecución presupuestal de ingresos</a>. ICA = '
    "vigencia actual + vigencias anteriores; no incluye avisos y tableros, sobretasa bomberil "
    "ni sanciones e intereses."
)
pie_pagina()
