"""Piezas del chat compartidas por el asistente normativo y la consulta de documentos.

La plataforma es pública y el plan gratuito de Groq tiene una cuota diaria compartida: se limitan
las consultas por visitante y por hora (sumando las dos páginas) para que nadie la agote solo.
"""

from __future__ import annotations

import time
from collections import deque
from html import escape

import streamlit as st

MAX_CARACTERES = 400
MAX_POR_SESION = 15
MAX_POR_HORA = 20

EJEMPLOS_NORMA = [
    "¿Cuál es la tarifa del ICA para restaurantes, cafés y bares?",
    "¿Cuál es la base gravable y la tarifa del impuesto de avisos y tableros?",
    "¿Cuál es el tope de ingresos para pertenecer al régimen preferencial?",
]


@st.cache_resource
def consultas_recientes() -> deque:
    """Momentos de las consultas de todos los visitantes en la última hora."""
    return deque()


def limite_alcanzado() -> str | None:
    if st.session_state.get("consultas_sesion", 0) >= MAX_POR_SESION:
        return (
            f"Alcanzó el máximo de {MAX_POR_SESION} preguntas por visita. Recargue la página más "
            "tarde para seguir consultando."
        )
    recientes = consultas_recientes()
    ahora = time.time()
    while recientes and ahora - recientes[0] > 3600:
        recientes.popleft()
    if len(recientes) >= MAX_POR_HORA:
        minutos = max(1, int((3600 - (ahora - recientes[0])) // 60) + 1)
        return (
            "El asistente recibió muchas consultas en la última hora. Intente de nuevo en unos "
            f"{minutos} minutos."
        )
    return None


def registrar_consulta() -> None:
    st.session_state["consultas_sesion"] = st.session_state.get("consultas_sesion", 0) + 1
    consultas_recientes().append(time.time())


def mensaje_de_error(error: Exception) -> str:
    """Mensaje para el usuario sin detalles internos de la cuenta de Groq."""
    nombre = type(error).__name__
    if nombre == "RateLimitError":
        return (
            "Se alcanzó el límite de consultas del modelo en el plan gratuito de Groq. "
            "Intente de nuevo en unos minutos."
        )
    if nombre in {"APIConnectionError", "APITimeoutError"}:
        return "No fue posible conectarse con el modelo. Revise la conexión e intente de nuevo."
    return "No fue posible obtener respuesta del modelo en este momento."


def relevancia(similitud: float) -> str:
    return f"similitud {similitud:.2f}" if similitud > 0 else "fragmento contiguo"


def mostrar_aviso(citas: list[str]) -> None:
    if citas:
        st.warning(
            "Estas citas no corresponden a los fragmentos consultados; verifíquelas en el "
            "documento: " + ", ".join(citas),
            icon=":material/fact_check:",
        )


def mostrar_fuentes(fuentes: list[dict]) -> None:
    if not fuentes:
        return
    with st.expander(f"Fragmentos consultados ({len(fuentes)})"):
        for f in fuentes:
            st.markdown(
                f'<div class="fuente"><strong>{escape(f["etiqueta"])}, p. {f["pagina"]}</strong>'
                f" · {relevancia(f['similitud'])}<br>{escape(f['texto'][:500])}…</div>",
                unsafe_allow_html=True,
            )


def ejemplos(preguntas: list[str], clave: str) -> None:
    """Botones con preguntas de ejemplo; la elegida se responde en la siguiente ejecución."""
    st.markdown("**Preguntas de ejemplo**")
    for i, pregunta in enumerate(preguntas):
        if st.button(pregunta, icon=":material/north_east:", key=f"{clave}_ejemplo_{i}"):
            st.session_state[f"{clave}_pendiente"] = pregunta
            st.rerun()


def conversar(clave: str, chat: list[dict], marcador: str, responder) -> None:
    """Historial, caja de pregunta y respuesta.

    ``responder(pregunta, historial)`` devuelve ``(texto, recuperados)``; ``chat`` es la lista de
    mensajes de esta conversación, que se actualiza en el lugar.
    """
    from ica.asistente.rag import citas_no_respaldadas

    for mensaje in chat:
        with st.chat_message(mensaje["role"]):
            st.markdown(mensaje["content"])
            mostrar_aviso(mensaje.get("citas_dudosas", []))
            mostrar_fuentes(mensaje.get("fuentes", []))

    pregunta = st.chat_input(marcador, max_chars=MAX_CARACTERES, key=f"{clave}_entrada") or (
        st.session_state.pop(f"{clave}_pendiente", None)
    )
    if pregunta and (motivo := limite_alcanzado()):
        st.info(motivo, icon=":material/hourglass_top:")
        pregunta = None
    if not pregunta:
        return
    registrar_consulta()
    with st.chat_message("user"):
        st.markdown(pregunta)
    with st.chat_message("assistant"):
        with st.spinner("Consultando el documento…"):
            try:
                texto, recuperados = responder(
                    pregunta, [{"role": m["role"], "content": m["content"]} for m in chat]
                )
            except Exception as error:  # se informa sin exponer el detalle técnico
                texto, recuperados = mensaje_de_error(error), []
        fuentes = [
            {"etiqueta": r.etiqueta, "pagina": r.pagina, "similitud": r.similitud, "texto": r.texto}
            for r in recuperados
        ]
        citas_dudosas = citas_no_respaldadas(texto, recuperados)
        st.markdown(texto)
        mostrar_aviso(citas_dudosas)
        mostrar_fuentes(fuentes)
    if recuperados:  # un error no se guarda en el historial que se envía al modelo
        chat += [
            {"role": "user", "content": pregunta},
            {
                "role": "assistant",
                "content": texto,
                "fuentes": fuentes,
                "citas_dudosas": citas_dudosas,
            },
        ]
