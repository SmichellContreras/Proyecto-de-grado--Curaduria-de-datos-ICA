import streamlit as st

from components import estado
from components.ui import encabezado, estado_vacio, nota_fuente, numero, pie_pagina, seccion
from ica.datos.publicado import DIR_RECAUDO

norm = estado.normativo()
catalogo = estado.catalogo()

encabezado(
    "Descargas y diccionario de datos",
    "Archivos del conjunto publicado en formato CSV (UTF-8), con la descripción de cada campo.",
    etiqueta="Datos abiertos",
)

if catalogo.empty:
    estado_vacio("Sin archivos publicados", "Ejecute el pipeline de curaduría.")
    st.stop()

for grupo, titulo, subtitulo in (
    ("normativo/", "Conjunto normativo", "Regulación del ICA en los municipios de la matriz."),
    ("recaudo/", "Recaudo de Bucaramanga", "Serie del recaudo del ICA, 2010 en adelante."),
):
    seccion(titulo, subtitulo)
    for _, archivo in catalogo[catalogo["archivo"].str.startswith(grupo)].iterrows():
        c1, c2, c3 = st.columns([3.2, 1.3, 1.2], vertical_alignment="center")
        nombre = archivo["archivo"].split("/")[-1]
        c1.markdown(f"**`{nombre}`**  \n{archivo['descripcion']}")
        c2.caption(f"{numero(archivo['registros'])} registros · {numero(archivo['tamano_kb'])} KB")
        c3.download_button(
            "Descargar",
            archivo["ruta"].read_bytes(),
            nombre,
            "text/csv",
            key=archivo["archivo"],
            width="stretch",
        )

nota_fuente(
    "Licencia CC BY 4.0: puede reutilizar los datos citando la fuente. Los campos de código "
    "DIVIPOLA se publican como número; complete con ceros a la izquierda hasta 5 dígitos."
)

seccion("Diccionario de datos")
pestana_norm, pestana_rec = st.tabs(["Conjunto normativo", "Recaudo de Bucaramanga"])
with pestana_norm:
    dic = norm.diccionario
    for tabla in dic["tabla"].unique():
        with st.expander(f"{tabla}.csv"):
            st.dataframe(
                dic[dic["tabla"].eq(tabla)].drop(columns="tabla"),
                hide_index=True,
                width="stretch",
                column_config={
                    "campo": "Campo",
                    "tipo": "Tipo",
                    "requerido": "Requerido",
                    "descripcion": st.column_config.TextColumn("Descripción", width="large"),
                    "restricciones": "Restricciones",
                },
            )
with pestana_rec:
    ruta = DIR_RECAUDO / "diccionario_datos.md"
    if ruta.exists():
        st.markdown(ruta.read_text(encoding="utf-8").split("\n", 1)[1])
pie_pagina()
