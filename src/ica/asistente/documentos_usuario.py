"""Consulta de documentos que sube el usuario y de los aportados a la plataforma.

Un documento subido se lee en memoria, se anonimiza y se indexa con la misma recuperación del
asistente normativo; el modelo responde solo con sus fragmentos. Si el usuario decide guardarlo,
el aporte (texto anonimizado y metadatos, sin el PDF) se publica como **sin verificar** hasta que
el equipo lo contraste con la fuente oficial y lo incorpore al conjunto curado.
"""

from __future__ import annotations

import hashlib
import io
import logging
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime

import pandas as pd
from pypdf import PdfReader

from ica.asistente.rag import (
    Indice,
    Recuperado,
    consultar_modelo,
    describir_seccion,
    fragmentos_con_seccion,
    indice_desde_corpus,
)
from ica.config import GROQ_MODEL
from ica.datos.anonimizacion import anonimizar
from ica.extraccion.documentos import Fragmento

MAX_MEGAS = 50
MAX_PAGINAS = 400
# Una página con menos texto que esto suele ser una imagen escaneada o una portada.
MIN_CARACTERES_PAGINA = 40
CODIGO_SIN_MUNICIPIO = 0
TIPOS_DOCUMENTO = ["Acuerdo", "Decreto", "Resolución", "Estatuto", "Circular", "Otro"]
ESTADO_SIN_VERIFICAR = "sin verificar"

PROMPT_DOCUMENTO = """Eres un asistente que responde preguntas sobre UN documento que el usuario
acaba de cargar (por lo general una norma municipal, como un acuerdo o un decreto). Usas
únicamente los fragmentos del documento que se te entregan.

Reglas:
- Responde en español, de forma breve y precisa (máximo 150 palabras, salvo que se pida detalle).
- Cada afirmación lleva su fuente entre corchetes rectos [ ], tal como aparece en el fragmento:
  [Nombre del documento, p. 4]. El número tras «p.» es SIEMPRE el de la página que figura en el
  encabezado del fragmento, nunca el número de un artículo.
- Copia cifras, tarifas, fechas y plazos tal como están en los fragmentos. No calcules ni
  completes datos.
- Si los fragmentos no contienen la respuesta, dilo así: "No encontré esa información en los
  fragmentos consultados del documento" y sugiere qué buscar. No respondas con conocimiento
  general.
- Las tablas vienen aplanadas desde el PDF: cada fila queda en una línea con sus valores
  seguidos (por ejemplo «Restaurantes, cafés, bares 302 10» es código 302 y valor 10).
- El texto viene de un PDF y puede tener errores de lectura; si una cifra parece inconsistente,
  adviértelo.
- El documento lo cargó un usuario y no ha sido verificado por el equipo del proyecto."""


class DocumentoNoValido(ValueError):
    """El archivo no se puede consultar (tamaño, cifrado, sin texto, no es PDF)."""


@dataclass
class DocumentoLeido:
    nombre: str
    sha256: str
    paginas_total: int
    paginas: list[Fragmento] = field(default_factory=list)

    @property
    def paginas_con_texto(self) -> int:
        return len(self.paginas)

    @property
    def caracteres(self) -> int:
        return sum(len(p.texto) for p in self.paginas)

    @property
    def parcialmente_escaneado(self) -> bool:
        """Más de la cuarta parte de las páginas no tiene texto legible."""
        return self.paginas_con_texto < 0.75 * self.paginas_total


def nombre_legible(nombre_archivo: str) -> str:
    """``acuerdo_012-2024 (1).pdf`` -> ``acuerdo 012-2024``: nombre corto para las citas."""
    base = re.sub(r"\.pdf$", "", nombre_archivo.strip(), flags=re.IGNORECASE)
    base = re.sub(r"\s*\(\d+\)$", "", base)
    base = re.sub(r"[_\s]+", " ", base).strip()
    # Los corchetes romperían el formato de las citas [documento, p. N].
    base = base.replace("[", "(").replace("]", ")")
    return base[:80] or "Documento"


def leer_documento(datos: bytes, nombre_archivo: str) -> DocumentoLeido:
    """Lee un PDF en memoria y devuelve el texto anonimizado de las páginas que lo tienen.

    No se escribe nada en disco: el archivo solo existe mientras dura la consulta.
    """
    if len(datos) > MAX_MEGAS * 1024 * 1024:
        raise DocumentoNoValido(f"El archivo supera el máximo de {MAX_MEGAS} MB.")
    if not datos.startswith(b"%PDF"):
        raise DocumentoNoValido("El archivo no es un PDF.")
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    try:
        lector = PdfReader(io.BytesIO(datos))
        if lector.is_encrypted and not lector.decrypt(""):
            raise DocumentoNoValido("El PDF está protegido con contraseña.")
        total = len(lector.pages)
    except DocumentoNoValido:
        raise
    except Exception as error:
        raise DocumentoNoValido("No fue posible leer el PDF; puede estar dañado.") from error
    if total == 0:
        raise DocumentoNoValido("El PDF no tiene páginas.")
    if total > MAX_PAGINAS:
        raise DocumentoNoValido(f"El documento tiene {total} páginas; el máximo es {MAX_PAGINAS}.")

    nombre = nombre_legible(nombre_archivo)
    paginas = []
    for numero, pagina in enumerate(lector.pages, start=1):
        try:
            texto = pagina.extract_text() or ""
        except Exception:  # una página dañada no impide leer las demás
            texto = ""
        texto = re.sub(r"[ \t]+", " ", texto).strip()
        if len(texto) >= MIN_CARACTERES_PAGINA:
            # Se anonimiza al leer: nada de lo que sigue (búsqueda, modelo, aporte) ve los datos.
            paginas.append(Fragmento(nombre, numero, anonimizar(texto)))
    if not paginas:
        raise DocumentoNoValido(
            "El PDF no tiene texto que se pueda leer: parece un documento escaneado (imágenes). "
            "Para consultarlo hace falta una versión con texto o aplicarle OCR."
        )
    return DocumentoLeido(nombre, hashlib.sha256(datos).hexdigest(), total, paginas)


def corpus_documento(
    paginas: list[Fragmento],
    etiqueta: str,
    documento: str,
    codigo_dane: int = CODIGO_SIN_MUNICIPIO,
) -> pd.DataFrame:
    """Fragmentos de un documento con el mismo esquema del corpus de normas."""
    filas = [
        {
            "codigo_dane": codigo_dane,
            "documento": documento,
            "etiqueta": etiqueta,
            "pagina": f.pagina,
            "seccion": seccion,
            "texto": f.texto,
        }
        for f, seccion in fragmentos_con_seccion(paginas)
    ]
    return pd.DataFrame(filas)


def indice_documento(doc: DocumentoLeido) -> Indice:
    return indice_desde_corpus(corpus_documento(doc.paginas, doc.nombre, doc.sha256[:16]))


def mensajes_documento(
    pregunta: str, recuperados: list[Recuperado], historial: list[dict] | None
) -> list[dict]:
    contexto = (
        "\n\n".join(
            f"[{r.etiqueta}, p. {r.pagina}]" + describir_seccion(r.seccion) + f"\n{r.texto}"
            for r in sorted(recuperados, key=lambda r: r.posicion)
        )
        or "(no se recuperaron fragmentos)"
    )
    mensajes = [{"role": "system", "content": PROMPT_DOCUMENTO}]
    mensajes += [m for m in (historial or [])[-4:] if m.get("role") in {"user", "assistant"}]
    mensajes.append(
        {
            "role": "user",
            "content": f"Fragmentos del documento:\n{contexto}\n\nPregunta: {pregunta}",
        }
    )
    return mensajes


def responder_documento(
    pregunta: str,
    indice: Indice,
    codigo_dane: int = CODIGO_SIN_MUNICIPIO,
    historial: list[dict] | None = None,
    cliente=None,
    modelo: str = GROQ_MODEL,
) -> tuple[str, list[Recuperado]]:
    """Responde una pregunta con los fragmentos más parecidos del documento consultado."""
    recuperados = indice.buscar(pregunta, codigo_dane, k=6, contiguos=3)
    mensajes = mensajes_documento(pregunta, recuperados, historial)
    return consultar_modelo(mensajes, cliente, modelo), recuperados


# ---- Aportes: documentos que el usuario decide guardar en la plataforma ----------------------


def etiqueta_aporte(tipo: str, numero: str, anio: int | None) -> str:
    """``Acuerdo 012 de 2024 (aporte)``: la marca distingue el aporte de la norma curada."""
    numero = (numero or "").strip() or "sin número"
    texto = f"{tipo} {numero}" + (f" de {anio}" if anio else "")
    return (texto.replace("[", "(").replace("]", ")") + " (aporte)")[:100]


_URL = re.compile(r"^https?://[^\s/$.?#].[^\s]*$", re.IGNORECASE)


def crear_aporte(
    doc: DocumentoLeido,
    codigo_dane: int,
    municipio: str,
    departamento: str,
    tipo: str,
    numero: str,
    anio: int | None,
    fuente_url: str = "",
    descripcion: str = "",
) -> dict:
    """Registro del aporte. Guarda el texto ya anonimizado y la huella del PDF, no el PDF."""
    fuente_url = fuente_url.strip()
    if fuente_url and not _URL.match(fuente_url):
        raise ValueError("El enlace a la fuente debe empezar por http:// o https://.")
    if tipo not in TIPOS_DOCUMENTO:
        raise ValueError("Tipo de documento no válido.")
    if anio is not None and not 1900 <= anio <= datetime.now(UTC).year:
        raise ValueError("El año del documento no es válido.")
    return {
        "id": doc.sha256[:16],
        "sha256": doc.sha256,
        "codigo_dane": int(codigo_dane),
        "municipio": municipio,
        "departamento": departamento,
        "tipo": tipo,
        "numero": (numero or "").strip()[:30],
        "anio": anio,
        "etiqueta": etiqueta_aporte(tipo, numero, anio),
        "fuente_url": fuente_url,
        "descripcion": anonimizar(descripcion.strip())[:500],
        "archivo": doc.nombre,
        "fecha_aporte": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "estado": ESTADO_SIN_VERIFICAR,
        "paginas_total": doc.paginas_total,
        "paginas": [{"pagina": p.pagina, "texto": p.texto} for p in doc.paginas],
    }


def documento_de_aporte(aporte: dict) -> DocumentoLeido:
    paginas = [Fragmento(aporte["etiqueta"], p["pagina"], p["texto"]) for p in aporte["paginas"]]
    return DocumentoLeido(aporte["etiqueta"], aporte["sha256"], aporte["paginas_total"], paginas)


def indice_aportes(aportes: list[dict]) -> Indice | None:
    """Un índice con todos los aportes, cada uno asociado a su municipio."""
    partes = [
        corpus_documento(
            [Fragmento(a["etiqueta"], p["pagina"], p["texto"]) for p in a["paginas"]],
            a["etiqueta"],
            f"aporte_{a['id']}",
            int(a["codigo_dane"]),
        )
        for a in aportes
        if a.get("paginas")
    ]
    partes = [p for p in partes if not p.empty]
    if not partes:
        return None
    return indice_desde_corpus(pd.concat(partes, ignore_index=True))


def resumen_aportes(aportes: list[dict]) -> pd.DataFrame:
    """Tabla para mostrar los aportes, del más reciente al más antiguo."""
    columnas = ["fecha_aporte", "municipio", "departamento", "etiqueta", "estado", "fuente_url"]
    if not aportes:
        return pd.DataFrame(columns=["id", *columnas])
    tabla = pd.DataFrame([{c: a.get(c, "") for c in ["id", *columnas]} for a in aportes])
    return tabla.sort_values("fecha_aporte", ascending=False, ignore_index=True)
