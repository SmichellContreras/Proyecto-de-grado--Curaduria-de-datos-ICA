import plotly.graph_objects as go
import streamlit as st

from components import estado
from components.graficos import COLOR_PRINCIPAL, CONFIG, ajustar
from components.ui import (
    encabezado,
    estado_vacio,
    nota_fuente,
    numero,
    pie_pagina,
    seccion,
    tarjeta_kpi,
)

norm = estado.normativo()
rep = estado.reportes_calidad()

encabezado(
    "Calidad y curaduría",
    "Problemas encontrados en la matriz normativa de origen, según las dimensiones de Wang y "
    "Strong (1996), y registro de cada transformación aplicada para obtener el conjunto curado.",
    etiqueta="Curaduría",
)

if not norm.disponible:
    estado_vacio("Conjunto no disponible", "Ejecute scripts/curar_matriz.py.")
    st.stop()

hallazgos = rep["hallazgos"]
verif = rep["verificacion"].set_index("indicador") if not rep["verificacion"].empty else None
violaciones = int(rep["esquema"]["registros"].sum()) if not rep["esquema"].empty else 0

k1, k2, k3, k4 = st.columns(4)
with k1:
    tarjeta_kpi(
        "Hallazgos de calidad",
        numero(len(hallazgos)),
        "reglas incumplidas por hoja en la matriz de origen",
    )
with k2:
    tarjeta_kpi(
        "Celdas corregidas", numero(len(norm.cambios)), "registradas una a una con su regla"
    )
with k3:
    tarjeta_kpi(
        "Violaciones de esquema",
        numero(violaciones),
        "en el conjunto curado publicado",
    )
with k4:
    municipios = (
        int(verif.loc["Municipios comparados", "matriz_curada"]) if verif is not None else 0
    )
    tarjeta_kpi("Verificación manual", f"{municipios} municipios", "contra la matriz corregida")

if not hallazgos.empty:
    seccion(
        "Problemas de la matriz de origen por dimensión",
        "Registros afectados, sumando las trece hojas temáticas de la matriz.",
    )
    por_dim = (
        hallazgos.groupby("dimension")
        .agg(registros=("registros", "sum"), reglas=("regla", "nunique"))
        .sort_values("registros")
    )
    fig = go.Figure(
        go.Bar(
            x=por_dim["registros"],
            y=por_dim.index,
            orientation="h",
            marker_color=COLOR_PRINCIPAL,
            text=[
                f"{numero(r)} · {n} reglas"
                for r, n in zip(por_dim["registros"], por_dim["reglas"], strict=True)
            ],
            textposition="outside",
            cliponaxis=False,
            hovertemplate="%{y}: %{x:,} registros<extra></extra>",
        )
    )
    fig.update_xaxes(visible=False, range=[0, por_dim["registros"].max() * 1.3])
    fig.update_yaxes(title=None)
    st.plotly_chart(ajustar(fig, 260), width="stretch", config=CONFIG)

    with st.expander("Ver el detalle de los hallazgos"):
        hojas = ["Todas"] + sorted(hallazgos["hoja"].unique())
        hoja = st.selectbox("Hoja de la matriz", hojas)
        detalle = hallazgos if hoja == "Todas" else hallazgos[hallazgos["hoja"].eq(hoja)]
        st.dataframe(
            detalle.sort_values("registros", ascending=False),
            hide_index=True,
            width="stretch",
            column_config={
                "hoja": "Hoja",
                "dimension": "Dimensión",
                "regla": "Regla",
                "columna": "Columna",
                "registros": "Registros",
                "total": "Total",
                "ejemplos": "Ejemplos",
                "porcentaje": st.column_config.NumberColumn("% afectado", format="%.2f %%"),
            },
        )

seccion("Pasos de la curaduría", "Transformaciones aplicadas y registros afectados.")
bit = norm.bitacora
pasos = (
    bit.groupby("paso", sort=False)
    .agg(tablas=("tabla", "nunique"), registros=("registros_afectados", "sum"))
    .reset_index()
)
st.dataframe(
    pasos,
    hide_index=True,
    width="stretch",
    column_config={
        "paso": "Paso",
        "tablas": st.column_config.NumberColumn("Hojas o tablas"),
        "registros": st.column_config.NumberColumn("Registros afectados", format="%d"),
    },
)
nota_fuente(
    "Las tarifas fuera de rango y los mínimos mayores que el máximo se marcan pero no se "
    "corrigen: cambiarlos requiere consultar el texto de la norma."
)

seccion("Cambios celda a celda", "Cada valor modificado frente a la matriz original.")
reglas = norm.cambios["regla"].str.replace(r"fila \d+", "fila N", regex=True).value_counts()
st.dataframe(
    reglas.rename_axis("regla").reset_index(name="celdas"),
    hide_index=True,
    width="stretch",
    column_config={"regla": "Regla aplicada", "celdas": "Celdas"},
)
st.download_button(
    "Descargar registro de cambios (CSV)",
    estado.csv_bytes(norm.cambios),
    "cambios_curaduria.csv",
    "text/csv",
)

if verif is not None:
    seccion(
        "Verificación contra la matriz corregida",
        "Municipios revisados por la dirección del proyecto, comparados celda a celda.",
    )
    st.dataframe(
        rep["verificacion"],
        hide_index=True,
        width="stretch",
        column_config={
            "indicador": "Indicador",
            "matriz_original": st.column_config.NumberColumn("Matriz original", format="%d"),
            "matriz_curada": st.column_config.NumberColumn("Conjunto curado", format="%d"),
        },
    )
    nota_fuente(
        "Las diferencias restantes están en el contenido normativo (artículos, páginas y "
        "características), que solo se corrige leyendo cada norma; la curaduría automática "
        "corrige identificación, formato y consistencia."
    )
pie_pagina()
