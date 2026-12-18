"""Asistente de consultas sobre las normas del ICA (generación aumentada por recuperación).

Recuperación: TF-IDF sobre raíces de palabras y pares de raíces de los fragmentos de las normas
(cada fragmento con el título de su capítulo), filtrando por municipio para que una respuesta
nunca mezcle normas de municipios distintos. Se eligió sobre
embeddings neuronales porque no requiere descargar modelos, corre en el plan gratuito de
Streamlit Community Cloud y funciona bien con el vocabulario normativo, que es muy literal.

Generación: el modelo de Groq responde solo con los fragmentos recuperados y cita documento y
página. Solo se envía texto de normas públicas. Las citas que no corresponden a un fragmento
consultado se señalan (``citas_no_respaldadas``).

Corpus: las normas con capa de texto del repositorio de la dirección del proyecto
(``data/raw/acuerdos``, asociadas a su municipio por el código DANE del nombre) y el Decreto
0040 de 2022 de Bucaramanga, descargado del sitio de la Alcaldía.
"""

from __future__ import annotations

import hashlib
import json
import logging
import pickle
import re
import unicodedata
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer

from ica.config import (
    DIR_ACUERDOS,
    DIR_INTERIM,
    DIR_PROCESSED,
    DIR_RAW,
    DIR_REPORTES,
    GROQ_MODEL,
    groq_api_key,
)
from ica.datos.anonimizacion import anonimizar
from ica.extraccion.documentos import Fragmento, leer_pdf

RUTA_INDICE = DIR_INTERIM / "asistente" / "indice_normas.pkl"
RUTA_CORPUS = DIR_PROCESSED / "normativo" / "texto_normas.parquet"
DIR_TEXTOS = DIR_INTERIM / "asistente" / "textos"
# Se incrementa al cambiar la fragmentación, las etiquetas o el análisis del texto.
VERSION_INDICE = 3
RUTA_INVENTARIO = DIR_REPORTES / "fase1" / "inventario_acuerdos.csv"
NORMAS_PROPIAS = {
    68001: DIR_RAW / "bucaramanga" / "normas" / "decreto_0040_2022_regimen_tributario.pdf"
}
ETIQUETAS_PROPIAS = {"decreto_0040_2022_regimen_tributario": "Decreto 0040 de 2022"}
MIN_CARACTERES_PAGINA = 200

PROMPT_ASISTENTE = """Eres el asistente de consulta del conjunto de datos abiertos sobre el Impuesto de
Industria y Comercio (ICA) en Colombia. Respondes preguntas sobre la norma tributaria de UN
municipio, usando únicamente los fragmentos de esa norma que se te entregan.

Reglas:
- Responde en español, de forma breve y precisa (máximo 150 palabras, salvo que se pida detalle).
- Cada afirmación lleva su fuente entre corchetes rectos [ ], tal como aparece en el fragmento:
  [Decreto 0040 de 2022, p. 25]. El número tras «p.» es SIEMPRE el de la página que figura en
  el encabezado del fragmento, nunca el número de un artículo.
- Copia cifras, tarifas y plazos tal como están en los fragmentos. No calcules ni completes datos.
- Si los fragmentos no contienen la respuesta, dilo así: "No encontré esa información en los
  fragmentos consultados de la norma" y sugiere qué buscar. No respondas con conocimiento general.
- Si la pregunta es sobre otro municipio, indica que solo consultas la norma del municipio elegido.
- Las tablas de tarifas del ICA vienen aplanadas: cada fila es «actividad código tarifa», por
  ejemplo «Restaurantes, cafés, bares y otros 302 10» significa código 302 y tarifa de 10 por
  mil. Los códigos tienen 3 o 4 dígitos; la tarifa es el último número de la fila.
- El texto viene de PDF y puede tener errores de lectura; si una cifra parece inconsistente
  (por ejemplo, una tarifa de 96 por mil), adviértelo."""


def etiqueta_documento(documento: str) -> str:
    """Nombre legible de la norma a partir del nombre del archivo.

    ``23500_ACUERDO-006_2019`` -> ``Acuerdo 006 de 2019``; ``68020_ACUERDO-1333_2019_v2`` ->
    ``Acuerdo 1333 de 2019 (v2)``, cuando el municipio tiene dos archivos de la misma norma.
    """
    if documento in ETIQUETAS_PROPIAS:
        return ETIQUETAS_PROPIAS[documento]
    m = re.match(r"^\d+_([A-ZÁÉÍÓÚÑ]+)-(.+?)_(\d{4}|SIN-ANIO)(?:_v(\d+))?$", documento)
    if not m:
        return documento.replace("_", " ")
    tipo, numero, anio, version = m.groups()
    numero = "sin número" if numero == "SIN-NUMERO" else numero
    etiqueta = f"{tipo.capitalize()} {numero}"
    etiqueta += " (año sin identificar)" if anio == "SIN-ANIO" else f" de {anio}"
    return etiqueta + (f" (v{version})" if version else "")


def documentos_del_corpus(directorio: Path = DIR_ACUERDOS) -> list[tuple[int, Path]]:
    """(código DANE, PDF) de cada norma. Una norma propia reemplaza la del repositorio."""
    pares = []
    for pdf in sorted(directorio.glob("*.pdf")):
        m = re.match(r"^(\d{4,5})_", pdf.name)
        if m and int(m.group(1)) not in NORMAS_PROPIAS:
            pares.append((int(m.group(1)), pdf))
    pares += [(codigo, ruta) for codigo, ruta in NORMAS_PROPIAS.items() if ruta.exists()]
    return pares


def _paginas_con_texto(pdf: Path) -> list[dict]:
    """Páginas con texto de un PDF, guardadas en caché para no releer el documento."""
    cache = DIR_TEXTOS / f"{pdf.stem}_{pdf.stat().st_size}.json"
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    try:
        paginas = [
            {"documento": p.documento, "pagina": p.pagina, "texto": p.texto}
            for p in leer_pdf(pdf)
            if len(p.texto) >= MIN_CARACTERES_PAGINA
        ]
    except Exception:  # PDF cifrado o dañado: queda fuera del corpus
        paginas = []
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(paginas, ensure_ascii=False), encoding="utf-8")
    return paginas


def escaneados_segun_inventario(ruta: Path = RUTA_INVENTARIO) -> set[str]:
    """Archivos que el inventario de la fase 1 clasificó como escaneados (sin texto)."""
    if not ruta.exists():
        return set()
    inventario = pd.read_csv(ruta)
    return set(inventario.loc[inventario["tipo_contenido"].eq("escaneado"), "nombre"])


_CAPITULO = re.compile(
    r"\bCAP[IÍ]TULO\s+[IVXLC\d]+\b[ \t.:\-–]*([^\n]*)(?:\n\s*([^\n]*))?", re.IGNORECASE
)


def _titulo(match: re.Match) -> str:
    """Título del capítulo: el resto de la línea o, si está vacía, la línea siguiente."""
    for grupo in (match.group(1), match.group(2)):
        texto = (grupo or "").strip(" .-–:")
        if sum(c.isalpha() for c in texto) >= 4 and not texto.lower().startswith("artículo"):
            return re.sub(r"\s+", " ", texto)[:90]
    return ""


def fragmentos_con_seccion(
    paginas: list[Fragmento], max_caracteres: int = 1500, solape: int = 200
) -> list[tuple[Fragmento, str]]:
    """Fragmentos de un documento junto a los capítulos que abarcan.

    El título suele estar en otra página que el artículo (p. ej. «Impuesto de avisos y
    tableros» en la p. 33 y su tarifa en la p. 34); sin él, el fragmento no menciona su tema.
    """
    salida, seccion = [], ""
    for pagina in paginas:
        titulos = [(m.start(), _titulo(m)) for m in _CAPITULO.finditer(pagina.texto)]
        inicio = 0
        while inicio < len(pagina.texto):
            fin = min(len(pagina.texto), inicio + max_caracteres)
            # Capítulo en curso al inicio del fragmento y los que empiezan dentro de él.
            previos = [t for pos, t in titulos if pos <= inicio and t]
            nuevos = [t for pos, t in titulos if inicio < pos < fin and t]
            actuales = [previos[-1] if previos else seccion, *nuevos]
            nombre = " / ".join(dict.fromkeys(t for t in actuales if t))
            texto = pagina.texto[inicio:fin]
            salida.append((Fragmento(pagina.documento, pagina.pagina, texto), nombre))
            if fin == len(pagina.texto):
                break
            inicio = fin - solape
        seccion = next((t for _, t in reversed(titulos) if t), seccion)
    return salida


def construir_corpus(pares: list[tuple[int, Path]], procesos: int = 4) -> pd.DataFrame:
    """Fragmentos de las páginas con texto; los PDF escaneados sin texto se omiten."""
    omitir = escaneados_segun_inventario()
    pares = [(c, p) for c, p in pares if p.name not in omitir]
    with ProcessPoolExecutor(max_workers=procesos) as ejecutor:
        textos = list(ejecutor.map(_paginas_con_texto, [p for _, p in pares]))
    filas = []
    for (codigo, _), paginas in zip(pares, textos, strict=True):
        for f, seccion in fragmentos_con_seccion([Fragmento(**p) for p in paginas]):
            filas.append(
                {
                    "codigo_dane": codigo,
                    "documento": f.documento,
                    "etiqueta": etiqueta_documento(f.documento),
                    "pagina": f.pagina,
                    "seccion": seccion,
                    "texto": f.texto,
                }
            )
    return pd.DataFrame(filas)


@dataclass
class Recuperado:
    etiqueta: str
    documento: str
    pagina: int
    texto: str
    similitud: float
    seccion: str = ""
    posicion: int = 0  # orden del fragmento en el corpus (documento, página, tramo)


@dataclass
class Indice:
    fragmentos: pd.DataFrame
    vectorizador: TfidfVectorizer
    matriz: object
    huella: str = ""

    def municipios(self) -> list[int]:
        return sorted(self.fragmentos["codigo_dane"].unique().tolist())

    def documentos(self, codigo_dane: int) -> list[str]:
        propios = self.fragmentos[self.fragmentos["codigo_dane"].eq(codigo_dane)]
        return sorted(propios["etiqueta"].unique().tolist())

    def _recuperado(self, fila: int, similitud: float) -> Recuperado:
        f = self.fragmentos.iloc[fila]
        return Recuperado(
            f["etiqueta"],
            f["documento"],
            int(f["pagina"]),
            f["texto"],
            float(similitud),
            f.get("seccion", "") or "",
            fila,
        )

    def buscar(
        self, consulta: str, codigo_dane: int, k: int = 6, contiguos: int = 0
    ) -> list[Recuperado]:
        """Los ``k`` fragmentos más parecidos a la consulta dentro de las normas del municipio.

        Con ``contiguos`` > 0, a los mejores resultados se suma el fragmento que les sigue en
        el mismo documento: un artículo suele continuar en la página siguiente (el capítulo de
        avisos y tableros empieza en la p. 33 y su tarifa está al inicio de la p. 34).
        """
        filas = np.flatnonzero(self.fragmentos["codigo_dane"].to_numpy() == codigo_dane)
        if len(filas) == 0:
            return []
        # Las filas de TF-IDF están normalizadas: el producto punto es la similitud coseno.
        consulta_vec = self.vectorizador.transform([consulta])
        similitud = (self.matriz[filas] @ consulta_vec.T).toarray().ravel()
        orden = [i for i in np.argsort(similitud)[::-1][:k] if similitud[i] > 0]
        elegidas = [int(filas[i]) for i in orden]
        puntajes = {int(filas[i]): float(similitud[i]) for i in orden}
        documentos = self.fragmentos["documento"].to_numpy()
        for rango, fila in enumerate(elegidas[:contiguos]):
            # Al mejor resultado se le suman los dos fragmentos que le siguen en el documento y a
            # los demás uno: la tarifa de un capítulo suele quedar un par de fragmentos después
            # del título (avisos y tableros empieza en la p. 33 y su tarifa está en la p. 34).
            for siguiente in range(fila + 1, fila + (3 if rango == 0 else 2)):
                if siguiente >= len(documentos) or documentos[siguiente] != documentos[fila]:
                    break
                if siguiente not in puntajes:
                    puntajes[siguiente] = 0.0
                    elegidas.append(siguiente)
        return [self._recuperado(f, puntajes[f]) for f in elegidas]


LARGO_RAIZ = 6
_PALABRA = re.compile(r"[a-z0-9]+")


def analizar(texto: str) -> list[str]:
    """Términos para TF-IDF: raíces de las palabras y pares de raíces consecutivas.

    La raíz son las primeras seis letras («liquida» y «liquidará» -> «liquid»), una forma
    simple de agrupar las variantes de una palabra en español sin depender de diccionarios.
    Los números se conservan completos.
    """
    sin_tildes = unicodedata.normalize("NFKD", texto.lower()).encode("ascii", "ignore").decode()
    raices = [
        t if t.isdigit() else t[:LARGO_RAIZ] for t in _PALABRA.findall(sin_tildes) if len(t) > 1
    ]
    return raices + [f"{a} {b}" for a, b in zip(raices, raices[1:], strict=False)]


def normalizar_citas(texto: str) -> str:
    """Unifica las citas del modelo al formato [Norma, p. N]."""
    return texto.replace("【", "[").replace("】", "]")


_CITA = re.compile(r"\[([^\[\]]+?),\s*p\.\s*(\d+)[^\[\]]*\]")


def citas_no_respaldadas(texto: str, recuperados: list[Recuperado]) -> list[str]:
    """Citas de la respuesta cuya norma y página no están entre los fragmentos consultados.

    Es la verificación de fidelidad: una cita que no corresponde a un fragmento entregado al
    modelo (p. ej. un número de artículo puesto como página) se señala al usuario.
    """
    validas = {(_comparable(r.etiqueta), r.pagina) for r in recuperados}
    return [
        m.group(0)
        for m in _CITA.finditer(texto)
        if (_comparable(m.group(1)), int(m.group(2))) not in validas
    ]


def _comparable(etiqueta: str) -> str:
    """Etiqueta sin variantes tipográficas: el modelo a veces cambia guiones y espacios."""
    etiqueta = re.sub(r"[\u2010-\u2015\u2212]", "-", etiqueta)
    etiqueta = re.sub(r"[\s\u00a0\u2009\u202f]+", " ", etiqueta)
    return etiqueta.strip().lower()


def indice_desde_corpus(corpus: pd.DataFrame, huella: str = "") -> Indice:
    if corpus.empty:
        raise FileNotFoundError("No hay normas con texto para indexar.")
    vectorizador = TfidfVectorizer(
        analyzer=analizar,
        sublinear_tf=True,
        min_df=1 if len(corpus) < 50 else 2,
        max_df=0.6 if len(corpus) >= 50 else 1.0,
        dtype=np.float32,
    )
    seccion = corpus["seccion"].fillna("") if "seccion" in corpus else ""
    matriz = vectorizador.fit_transform(seccion + " " + corpus["texto"]).tocsr()
    # Términos descartados por frecuencia: no se usan al buscar y ocupan cientos de MB.
    vectorizador.stop_words_ = None
    return Indice(corpus.reset_index(drop=True), vectorizador, matriz, huella)


def exportar_corpus(corpus: pd.DataFrame, ruta: Path = RUTA_CORPUS) -> Path:
    """Escribe el texto de las normas, anonimizado, como parte del conjunto publicado."""
    publicado = corpus.assign(texto=corpus["texto"].map(anonimizar))
    publicado = publicado[["codigo_dane", "documento", "etiqueta", "pagina", "seccion", "texto"]]
    ruta.parent.mkdir(parents=True, exist_ok=True)
    publicado.to_parquet(ruta, index=False, compression="zstd")
    return ruta


def huella_archivo(ruta: Path) -> str:
    """Identifica el corpus publicado y la versión del índice; si cambia, el índice se rehace."""
    digest = hashlib.sha256(f"v{VERSION_INDICE}|".encode())
    digest.update(ruta.read_bytes())
    return digest.hexdigest()[:12]


def actualizar_corpus(pares: list[tuple[int, Path]] | None = None) -> pd.DataFrame:
    """Relee las normas en PDF (``data/raw``) y regenera el corpus publicado."""
    pares = documentos_del_corpus() if pares is None else pares
    corpus = construir_corpus(pares)
    if corpus.empty:
        raise FileNotFoundError("No hay normas con texto en data/raw para construir el corpus.")
    exportar_corpus(corpus)
    return corpus


def cargar_indice(
    ruta_corpus: Path = RUTA_CORPUS, ruta_indice: Path | None = RUTA_INDICE
) -> Indice | None:
    """Índice de búsqueda del corpus publicado.

    Solo necesita ``texto_normas.parquet``, que está en el repositorio: en Streamlit Cloud el
    índice se construye la primera vez y en local se guarda en ``data/interim`` para reutilizarlo
    mientras el corpus no cambie.
    """
    if not ruta_corpus.exists():
        return None
    huella = huella_archivo(ruta_corpus)
    if ruta_indice is not None and ruta_indice.exists():
        try:
            with ruta_indice.open("rb") as fh:
                indice = pickle.load(fh)
            if getattr(indice, "huella", "") == huella:
                return indice
        except Exception:  # índice de otra versión de las librerías: se reconstruye
            pass
    indice = indice_desde_corpus(pd.read_parquet(ruta_corpus), huella)
    if ruta_indice is not None:
        try:
            ruta_indice.parent.mkdir(parents=True, exist_ok=True)
            with ruta_indice.open("wb") as fh:
                pickle.dump(indice, fh)
        except OSError:  # sistema de archivos de solo lectura: se usa en memoria
            pass
    return indice


def describir_seccion(seccion: str) -> str:
    """Encabezado del capítulo para el modelo, en el orden en que aparecen en el fragmento."""
    if not seccion:
        return ""
    capitulos = seccion.split(" / ")
    if len(capitulos) == 1:
        return f" (capítulo: {capitulos[0]})"
    siguientes = "; luego empieza el capítulo ".join(f"«{c}»" for c in capitulos[1:])
    return (
        f" (el fragmento comienza dentro del capítulo «{capitulos[0]}»; "
        f"luego empieza el capítulo {siguientes})"
    )


def mensajes_consulta(
    pregunta: str, municipio: str, recuperados: list[Recuperado], historial: list[dict] | None
) -> list[dict]:
    contexto = (
        "\n\n".join(
            f"[{r.etiqueta}, p. {r.pagina}]" + describir_seccion(r.seccion) + f"\n{r.texto}"
            # En el orden de lectura del documento: un artículo que sigue en la página
            # siguiente queda a continuación de su comienzo.
            for r in sorted(recuperados, key=lambda r: r.posicion)
        )
        or "(no se recuperaron fragmentos)"
    )
    mensajes = [{"role": "system", "content": PROMPT_ASISTENTE}]
    mensajes += [m for m in (historial or [])[-4:] if m.get("role") in {"user", "assistant"}]
    mensajes.append(
        {
            "role": "user",
            "content": f"Municipio consultado: {municipio}\n\nFragmentos de la norma:\n{contexto}"
            f"\n\nPregunta: {pregunta}",
        }
    )
    return mensajes


def huella_asistente(modelo: str = GROQ_MODEL) -> str:
    """Identifica la versión del asistente: modelo, prompt y forma de armar el contexto.

    Permite saber con qué versión se obtuvo cada respuesta de la evaluación.
    """
    import inspect

    partes = [
        modelo,
        PROMPT_ASISTENTE,
        str(VERSION_INDICE),
        inspect.getsource(mensajes_consulta),
        inspect.getsource(describir_seccion),
        inspect.getsource(Indice.buscar),
    ]
    return hashlib.sha256("|".join(partes).encode()).hexdigest()[:10]


def consultar_modelo(mensajes: list[dict], cliente=None, modelo: str = GROQ_MODEL) -> str:
    """Envía los mensajes al modelo de Groq y devuelve la respuesta con las citas normalizadas."""
    if cliente is None:
        clave = groq_api_key()
        if not clave:
            raise RuntimeError("Falta GROQ_API_KEY.")
        from groq import Groq

        # Tiempo máximo por llamada para que la página no quede esperando indefinidamente.
        cliente = Groq(api_key=clave, max_retries=2, timeout=60.0)
    respuesta = cliente.chat.completions.create(
        model=modelo,
        temperature=0.1,
        # Tope de la respuesta (incluye el razonamiento del modelo): acota el consumo de la cuota.
        max_completion_tokens=4096,
        messages=mensajes,
    )
    return normalizar_citas((respuesta.choices[0].message.content or "").strip())


def responder(
    pregunta: str,
    indice: Indice,
    codigo_dane: int,
    municipio: str,
    historial: list[dict] | None = None,
    k: int = 6,
    cliente=None,
    modelo: str = GROQ_MODEL,
    adicional: Indice | None = None,
) -> tuple[str, list[Recuperado]]:
    """Responde con la norma curada del municipio.

    ``adicional`` es el índice de los documentos aportados por usuarios: si se entrega, sus
    fragmentos más parecidos se suman a los de la norma curada, con su propia etiqueta.
    """
    recuperados = indice.buscar(pregunta, codigo_dane, k, contiguos=3)
    if adicional is not None:
        extra = adicional.buscar(pregunta, codigo_dane, k=3, contiguos=1)
        # Posiciones aparte para que, al ordenar, no se intercalen con la norma curada.
        for r in extra:
            r.posicion += len(indice.fragmentos)
        recuperados += extra
    mensajes = mensajes_consulta(pregunta, municipio, recuperados, historial)
    return consultar_modelo(mensajes, cliente, modelo), recuperados
