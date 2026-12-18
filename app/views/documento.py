import time
from datetime import UTC, datetime
from html import escape

import streamlit as st

from components import estado
from components.chat import conversar
from components.ui import encabezado, estado_vacio, nota_fuente, pie_pagina, seccion
from ica.config import GROQ_MODEL, groq_api_key

encabezado(
    "Consultar un documento",
    "Cargue un acuerdo, decreto o cualquier norma en PDF y pregúntele lo que necesite. Las "
    "respuestas salen solo del documento y citan la página. Si es un documento público que "
    "debería estar en la plataforma, puede guardarlo para que otros lo consulten.",
    etiqueta="Documentos",
)

if not groq_api_key():
    estado_vacio(
        "Consulta en configuración",
        "Las respuestas se generan con un modelo de lenguaje de Groq. Se habilita al definir "
        "GROQ_API_KEY en .env o en los secretos de Streamlit.",
    )
    st.stop()

from ica.asistente.documentos_usuario import (  # noqa: E402
    MAX_MEGAS,
    MAX_PAGINAS,
    TIPOS_DOCUMENTO,
    DocumentoNoValido,
    crear_aporte,
    documento_de_aporte,
    indice_documento,
    leer_documento,
    responder_documento,
    resumen_aportes,
)

# Guardados por hora en toda la plataforma y por visita, para evitar abusos del almacenamiento.
MAX_GUARDADOS_SESION = 3
MAX_GUARDADOS_HORA = 10
EJEMPLOS_DOCUMENTO = [
    "¿De qué trata este documento y quién lo expidió?",
    "¿Qué tarifas del impuesto de industria y comercio establece?",
    "¿Qué plazos o fechas de pago fija?",
]


@st.cache_resource
def guardados_recientes() -> list[float]:
    return []


@st.cache_resource(show_spinner=False, max_entries=8)
def indice_de(sha: str, _doc):
    """Índice del documento, reutilizado mientras se conversa sobre él (clave: su huella)."""
    return indice_documento(_doc)


def conversacion(doc, clave: str, codigo: int = 0) -> None:
    conversaciones = st.session_state.setdefault("chat_por_documento", {})
    chat = conversaciones.setdefault(clave, [])
    idx = indice_de(clave, doc)
    if st.button("Nueva conversación", key=f"nueva_{clave}", icon=":material/refresh:"):
        conversaciones[clave] = []
        st.rerun()
    if not chat:
        st.markdown("**Preguntas de ejemplo**")
        for i, pregunta in enumerate(EJEMPLOS_DOCUMENTO):
            if st.button(pregunta, icon=":material/north_east:", key=f"ej_{clave}_{i}"):
                st.session_state[f"doc_{clave}_pendiente"] = pregunta
                st.rerun()

    def responder(pregunta: str, historial: list[dict]):
        return responder_documento(pregunta, idx, codigo, historial)

    conversar(f"doc_{clave}", chat, f"Pregunte sobre «{doc.nombre}»", responder)


def ficha(doc) -> None:
    texto = f"{doc.paginas_con_texto} de {doc.paginas_total} páginas con texto"
    st.caption(f"{escape(doc.nombre)} · {texto}")
    if doc.parcialmente_escaneado:
        st.warning(
            "Parte del documento está escaneado (imágenes sin texto): las respuestas solo "
            "consideran las páginas con texto.",
            icon=":material/document_scanner:",
        )


def formulario_guardar(doc) -> None:
    almacen = estado.almacen_aportes()
    if not almacen.puede_guardar:
        st.info(
            "El guardado de documentos no está habilitado en esta instalación (falta el token "
            "de GitHub en los secretos). Puede consultar el documento igualmente.",
            icon=":material/lock:",
        )
        return
    ya_aportados = {a["sha256"] for a in estado.aportes()}
    if doc.sha256 in ya_aportados:
        st.success("Este documento ya está guardado en la plataforma.", icon=":material/done:")
        return

    municipios = estado.divipola()
    with st.form("guardar_aporte", border=False):
        fila = st.selectbox(
            "Municipio al que corresponde",
            municipios.index,
            index=None,
            placeholder="Escriba para buscar",
            format_func=lambda i: (
                f"{municipios.at[i, 'nom_mpio'].title()} ({municipios.at[i, 'dpto'].title()})"
            ),
        )
        c1, c2, c3 = st.columns([1.2, 1, 1])
        tipo = c1.selectbox("Tipo de documento", TIPOS_DOCUMENTO)
        numero = c2.text_input("Número", max_chars=30, placeholder="012")
        anio = c3.number_input(
            "Año", min_value=1900, max_value=datetime.now(UTC).year, value=None, step=1
        )
        fuente = st.text_input(
            "Enlace a la fuente oficial (recomendado)",
            placeholder="https://www.municipio.gov.co/…",
            help="Página de la alcaldía o del concejo donde está publicado. Con él, el equipo "
            "puede verificar el documento e incorporarlo al conjunto curado.",
        )
        descripcion = st.text_area("Comentario (opcional)", max_chars=500, height=80)
        confirma = st.checkbox(
            "Confirmo que es un documento público y que no contiene datos personales de "
            "terceros. Entiendo que su texto quedará publicado en la plataforma."
        )
        enviado = st.form_submit_button("Guardar en la plataforma", icon=":material/upload:")
    if not enviado:
        return
    if fila is None or not confirma:
        st.error("Elija el municipio y marque la confirmación para guardar el documento.")
        return
    ahora = time.time()
    recientes = guardados_recientes()
    recientes[:] = [t for t in recientes if ahora - t < 3600]
    if (
        st.session_state.get("guardados_sesion", 0) >= MAX_GUARDADOS_SESION
        or len(recientes) >= MAX_GUARDADOS_HORA
    ):
        st.info("Se alcanzó el límite de documentos guardados por ahora. Intente más tarde.")
        return

    from ica.asistente.almacen_aportes import AporteDuplicado, ErrorAlmacen

    m = municipios.loc[fila]
    try:
        aporte = crear_aporte(
            doc,
            int(m["codigo_dane"]),
            m["nom_mpio"].title(),
            m["dpto"].title(),
            tipo,
            numero,
            int(anio) if anio else None,
            fuente,
            descripcion,
        )
        with st.spinner("Guardando…"):
            almacen.guardar(aporte)
    except ValueError as error:
        st.error(str(error))
        return
    except AporteDuplicado:
        st.success("Este documento ya está guardado en la plataforma.", icon=":material/done:")
        return
    except ErrorAlmacen:
        st.error("No fue posible guardar el documento en este momento. Intente más tarde.")
        return
    recientes.append(ahora)
    st.session_state["guardados_sesion"] = st.session_state.get("guardados_sesion", 0) + 1
    estado.aportes.clear()
    st.success(
        f"Documento guardado como «{aporte['etiqueta']}» para {aporte['municipio']}. Ya se "
        "puede consultar en la pestaña de documentos aportados y en el asistente normativo, "
        "marcado como sin verificar.",
        icon=":material/done_all:",
    )


subir, aportados = st.tabs(["Cargar un documento", "Documentos aportados"])

with subir:
    archivo = st.file_uploader(
        f"Documento en PDF · máximo {MAX_MEGAS} MB y {MAX_PAGINAS} páginas",
        type=["pdf"],
        help="El archivo se lee en memoria y no se guarda, salvo que usted decida guardarlo.",
    )
    if archivo is None:
        st.markdown(
            "Funciona con PDF que tengan texto. Los documentos escaneados (fotos o imágenes "
            "de las páginas) necesitan primero una versión con texto."
        )
    else:
        cache = st.session_state.setdefault("documentos_leidos", {})
        clave_archivo = (archivo.name, archivo.size)
        if clave_archivo not in cache:
            with st.spinner("Leyendo el documento…"):
                try:
                    cache.clear()  # solo el documento actual permanece en memoria
                    cache[clave_archivo] = leer_documento(archivo.getvalue(), archivo.name)
                except DocumentoNoValido as error:
                    cache[clave_archivo] = error
        leido = cache[clave_archivo]
        if isinstance(leido, DocumentoNoValido):
            st.error(str(leido), icon=":material/error:")
        else:
            ficha(leido)
            conversacion(leido, leido.sha256[:16])
            seccion(
                "Guardar en la plataforma",
                "Si es una norma pública que aún no está, guárdela para que otras personas la "
                "consulten. Quedará marcada como sin verificar hasta que el equipo la "
                "contraste con la fuente oficial.",
            )
            formulario_guardar(leido)

with aportados:
    lista = estado.aportes()
    if not lista:
        st.markdown("Todavía no hay documentos aportados por usuarios.")
    else:
        tabla = resumen_aportes(lista)
        st.dataframe(
            tabla.drop(columns=["id"]).rename(
                columns={
                    "fecha_aporte": "Fecha",
                    "municipio": "Municipio",
                    "departamento": "Departamento",
                    "etiqueta": "Documento",
                    "estado": "Estado",
                    "fuente_url": "Fuente",
                }
            ),
            hide_index=True,
            width="stretch",
            column_config={"Fuente": st.column_config.LinkColumn("Fuente")},
        )
        por_id = {a["id"]: a for a in lista}
        elegido = st.selectbox(
            "Documento a consultar",
            tabla["id"],
            format_func=lambda i: f"{por_id[i]['etiqueta']} · {por_id[i]['municipio']}",
        )
        aporte = por_id[elegido]
        doc = documento_de_aporte(aporte)
        ficha(doc)
        conversacion(doc, f"aporte_{aporte['id']}")

nota_fuente(
    f"Respuestas generadas por el modelo {escape(GROQ_MODEL)} en Groq. Al modelo se envían su "
    "pregunta y fragmentos del documento, sin correos, teléfonos ni números de cédula. Los "
    "documentos cargados por usuarios no han sido verificados: contraste siempre con la fuente "
    "oficial."
)
pie_pagina()
