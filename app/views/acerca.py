import streamlit as st

from components.ui import encabezado, pie_pagina, seccion

encabezado(
    "Metodología y metadatos",
    "Cómo se construyó el conjunto de datos, de qué fuentes proviene y en qué condiciones "
    "puede reutilizarse.",
    etiqueta="Proyecto",
)

c1, c2 = st.columns([1.4, 1], gap="large")
with c1:
    seccion("Proceso")
    st.markdown(
        """
El conjunto se construyó siguiendo el modelo de ciclo de vida de curaduría del Digital Curation
Centre (Higgins, 2008) y la metodología CRISP-DM (Chapman et al., 2000) para el componente
predictivo.

1. **Valoración.** Inventario de las fuentes y diagnóstico de calidad de la matriz normativa
   según las dimensiones de Wang y Strong (1996).
2. **Limpieza y estandarización.** Identificación de cada municipio con DIVIPOLA, dominios
   Sí/No uniformes, normas separadas en tipo, número y año, y organización en formato
   *tidy data* (Wickham, 2014).
3. **Serie de recaudo.** Lectura de los 184 reportes de ejecución presupuestal de ingresos de la
   Alcaldía de Bucaramanga (Excel y PDF), con los rubros del ICA de cada esquema presupuestal.
4. **Control de calidad.** Validación de esquema, registro de cada cambio y contraste de la
   serie con los informes de gestión de Hacienda.
5. **Publicación.** Archivos CSV con diccionario de datos y procedencia de cada fuente.
"""
    )
with c2:
    seccion("Ficha del conjunto de datos")
    st.markdown(
        """
| | |
|---|---|
| **Cobertura normativa** | 507 municipios de Colombia |
| **Serie de recaudo** | Bucaramanga, enero de 2010 en adelante |
| **Unidades** | Tarifas en ‰; recaudo en pesos corrientes |
| **Formato** | CSV (UTF-8) |
| **Licencia** | CC BY 4.0 |
| **Actualización** | Anual (normas) y mensual (recaudo) |
| **Marco normativo** | Ley 1712 de 2014 · Res. MinTIC 1519 de 2020 |
"""
    )

seccion("Fuentes")
st.markdown(
    """
| Fuente | Entidad | Uso |
|---|---|---|
| Matriz de normas municipales del ICA | Entregada por la dirección del proyecto | Conjunto normativo |
| DIVIPOLA | DANE | Códigos y nombres oficiales de municipios |
| [Ejecución presupuestal de ingresos](https://www.bucaramanga.gov.co/transparencia/ejecucion-presupuestal/) | Alcaldía de Bucaramanga | Serie mensual del recaudo |
| Informes de gestión de la Secretaría de Hacienda | Alcaldía de Bucaramanga | Verificación de la serie |
| Decreto 0040 de 2022 y Acuerdos 033 de 2020 y 031 de 2021 | Alcaldía y Concejo de Bucaramanga | Régimen tributario y cambio de 2021 |

Solo se usan documentos descargados del sitio de la entidad que los expide. La procedencia de
cada archivo (enlace, fecha de consulta y huella) está en `data/raw/procedencia.csv`.
"""
)

seccion("Datos personales")
st.markdown(
    "El conjunto no contiene información de contribuyentes. Las cifras de recaudo son agregados "
    "presupuestales publicados por la Alcaldía."
)

seccion("Autores")
st.markdown(
    "Juan Esteban Hernández Esparza · Smichell Steve Contreras Ortiz  \n"
    "Dirección: Yuli Andrea Álvarez Pizarro · Codirección: Sandra Milena López Ortiz  \n"
    "Tecnología en Desarrollo de Sistemas Informáticos — Unidades Tecnológicas de Santander"
)
pie_pagina()
