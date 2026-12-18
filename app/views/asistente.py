from html import escape

import streamlit as st

from components import estado
from components.chat import EJEMPLOS_NORMA, conversar, ejemplos
from components.ui import encabezado, estado_vacio, nota_fuente, pie_pagina
from ica.config import GROQ_MODEL, groq_api_key
from ica.datos.publicado import CODIGO_BUCARAMANGA

encabezado(
    "Asistente normativo",
    "Pregunte en lenguaje natural sobre la norma del ICA de un municipio. Las respuestas se "
    "construyen solo con los fragmentos recuperados de esa norma y citan documento y página.",
    etiqueta="LLM + RAG",
)


@st.cache_resource(show_spinner="Cargando el índice de normas…")
def indice():
    from ica.asistente.rag import cargar_indice

    return cargar_indice()


if not groq_api_key():
    estado_vacio(
        "Asistente en configuración",
        "El asistente responde con base en el texto de las normas mediante un modelo de lenguaje "
        "de Groq. Se habilita al definir GROQ_API_KEY en .env o en los secretos de Streamlit.",
    )
    st.stop()

idx = indice()
if idx is None:
    estado_vacio(
        "No hay normas indexadas",
        "Falta data/processed/normativo/texto_normas.parquet; ejecute "
        "scripts/construir_indice_asistente.py --actualizar-corpus.",
    )
    st.stop()

norm = estado.normativo()
nombres = norm.municipios.set_index("codigo_dane")
disponibles = [c for c in idx.municipios() if c in nombres.index]


def nombre_municipio(codigo: int) -> str:
    fila = nombres.loc[codigo]
    return f"{fila['municipio'].title()} ({fila['departamento'].title()})"


codigo = st.selectbox(
    f"Municipio · {len(disponibles)} con norma en texto",
    disponibles,
    index=disponibles.index(CODIGO_BUCARAMANGA) if CODIGO_BUCARAMANGA in disponibles else 0,
    format_func=nombre_municipio,
)
municipio = nombre_municipio(codigo)
st.caption("Norma consultada: " + " · ".join(idx.documentos(codigo)))

# Documentos aportados por usuarios para este municipio: se consultan solo si se pide.
aportes = [a for a in estado.aportes() if int(a["codigo_dane"]) == codigo]
adicional = None
if aportes:
    incluir = st.toggle(
        f"Incluir {len(aportes)} documento(s) aportado(s) por usuarios, sin verificar",
        help="Documentos que otros usuarios cargaron para este municipio. Aún no se han "
        "contrastado con la fuente oficial; sus citas llevan la marca «(aporte)».",
    )
    if incluir:
        st.caption("Aportes incluidos: " + " · ".join(a["etiqueta"] for a in aportes))
        adicional = estado.indice_aportes(tuple(sorted(a["id"] for a in aportes)))

# Cada municipio, con o sin aportes, tiene su propia conversación.
conversaciones = st.session_state.setdefault("chat_por_municipio", {})
clave = f"{codigo}{'_aportes' if adicional else ''}"
chat = conversaciones.setdefault(clave, [])

with st.sidebar:
    if st.button("Nueva conversación", width="stretch"):
        conversaciones[clave] = []
        st.rerun()

if not chat:
    # Las mismas preguntas de la evaluación (reports/fase3/evaluacion_asistente.csv).
    ejemplos(EJEMPLOS_NORMA, "norma")


def responder(pregunta: str, historial: list[dict]):
    from ica.asistente.rag import responder as responder_norma

    return responder_norma(pregunta, idx, codigo, municipio, historial, adicional=adicional)


conversar("norma", chat, f"Pregunte sobre la norma de {municipio}", responder)

nota_fuente(
    f"Respuestas generadas por el modelo {escape(GROQ_MODEL)} en Groq a partir del texto de la "
    "norma. Pueden contener errores: verifique siempre contra el documento oficial. Al modelo "
    "se envían su pregunta y fragmentos de normas públicas; no escriba datos personales."
)
pie_pagina()
