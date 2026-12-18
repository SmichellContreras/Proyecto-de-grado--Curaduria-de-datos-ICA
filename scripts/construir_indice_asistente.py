"""Actualiza el texto de las normas del asistente, construye su índice y lo evalúa.

Con --actualizar-corpus:
  Entrada: normas en PDF de data/raw/acuerdos (repositorio de la dirección del proyecto) y el
           Decreto 0040 de 2022 de Bucaramanga (data/raw/bucaramanga/normas).
  Salida:  data/processed/normativo/texto_normas.parquet, el texto anonimizado que se publica.
Siempre:
  data/interim/asistente/indice_normas.pkl  índice de búsqueda (local, no se versiona)
  reports/fase3/evaluacion_asistente.csv    resultado de cada pregunta de control

Las preguntas de control tienen respuesta conocida en el Decreto 0040 de 2022. Se mide si la
página correcta está entre los fragmentos recuperados y si la respuesta contiene la cifra y la
cita esperadas. La última pregunta no tiene respuesta en la norma: el asistente debe decirlo.

Uso: python scripts/construir_indice_asistente.py [--actualizar-corpus] [--sin-evaluar]
                                                    [--solo N ...]
"""

from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path

import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

from ica.asistente.rag import (  # noqa: E402
    RUTA_CORPUS,
    actualizar_corpus,
    cargar_indice,
    citas_no_respaldadas,
    huella_asistente,
    responder,
)

SALIDA = RAIZ / "reports" / "fase3" / "evaluacion_asistente.csv"
BUCARAMANGA = (68001, "Bucaramanga (Santander)")

# (pregunta, página esperada, patrones que deben aparecer, patrones que no deben aparecer).
# Los patrones son expresiones regulares sobre la respuesta en minúsculas, sin separador de
# miles. Los prohibidos detectan confusiones conocidas: la tarifa de avisos y tableros (15 %) y
# la de la sobretasa bomberil (10 %) están en la misma página.
POR_MIL = r"\s*(por mil|‰|x mil|por 1000)"
PREGUNTAS = [
    ("¿Cuál es la tarifa del ICA para restaurantes, cafés y bares?", 25, [r"\b10" + POR_MIL, r"p\. 25\b"], []),
    ("¿Qué tarifa paga la actividad financiera vigilada por la Superintendencia Financiera?", 25, [r"\b14" + POR_MIL, r"p\. 25\b"], []),
    ("¿Cuál es la tarifa del ICA para la industria del cuero?", 24, [r"\b5" + POR_MIL, r"p\. 24\b"], []),
    ("¿Cuál es la base gravable y la tarifa del impuesto de avisos y tableros?", 34, [r"\b15\s*%", r"impuesto a cargo", r"p\. 34\b"], [r"no encontr"]),
    ("¿Cuál es la tarifa de la sobretasa bomberil?", 34, [r"\b10\s*%|diez por ciento", r"p\. 34\b"], [r"\b15\s*%", r"no encontr"]),
    ("¿Cuál es el tope de ingresos para pertenecer al régimen preferencial?", 30, [r"\b1500\s*uvt", r"p\. 30\b"], [r"no encontr"]),
    ("¿Cuál es la tarifa de retención para pagos con tarjetas de crédito o débito?", 113, [r"\b5" + POR_MIL, r"p\. 113\b"], [r"no encontr"]),
    ("¿Cuántos funcionarios tiene la Secretaría de Hacienda de Bucaramanga?", None, [r"no encontré"], []),
]  # fmt: skip


def respuesta_correcta(texto: str, esperados: list[str], prohibidos: list[str]) -> bool:
    t = normalizar(texto)
    return all(re.search(e, t) for e in esperados) and not any(re.search(x, t) for x in prohibidos)


def normalizar(texto: str) -> str:
    """Minúsculas y sin separador de miles («1 500» y «1.500» -> «1500»)."""
    texto = re.sub(r"[\u00a0\u2009\u202f]", " ", texto.lower())  # espacios no separables
    return re.sub(r"(?<=\d)[ .](?=\d{3}\b)", "", texto)


def leer_informe() -> pd.DataFrame:
    if not SALIDA.exists():
        return pd.DataFrame(columns=["numero", "version_asistente"])
    previo = pd.read_csv(SALIDA, dtype={"version_asistente": str})
    if "version_asistente" not in previo:
        previo["version_asistente"] = ""
    return previo


def guardar_informe(tabla: pd.DataFrame) -> None:
    tabla = tabla.sort_values("numero", ignore_index=True)
    tabla["citas_no_respaldadas"] = (
        tabla["citas_no_respaldadas"].astype(object).fillna("").astype(str)
    )
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    tabla.to_csv(SALIDA, index=False)


def evaluar(indice, solo: list[int] | None = None) -> pd.DataFrame:
    """Evalúa las preguntas de control pendientes y guarda cada respuesta al obtenerla.

    Pendientes: las que no están en el informe o se respondieron con otra versión del
    asistente (o las indicadas en ``solo``). Cada llamada consume cuota diaria de Groq; si se
    agota, lo ya respondido queda guardado y la próxima ejecución sigue donde quedó.
    """
    version = huella_asistente()
    informe = leer_informe()
    vigentes = set(informe.loc[informe["version_asistente"] == version, "numero"])
    for numero, (pregunta, pagina, esperados, prohibidos) in enumerate(PREGUNTAS, start=1):
        if (solo and numero not in solo) or (not solo and numero in vigentes):
            continue
        inicio = time.time()
        try:
            texto, recuperados = responder(pregunta, indice, *BUCARAMANGA)
        except Exception as error:
            if type(error).__name__ == "RateLimitError":
                espera = re.search(r"try again in ((?:\d+h)?(?:\d+m)?[\d.]+s)", str(error))
                print(f"Cuota de Groq agotada; reintente en {espera.group(1) if espera else '?'}.")
                break
            raise
        paginas = [r.pagina for r in recuperados]
        fila = {
            "numero": numero,
            "pregunta": pregunta,
            "pagina_esperada": pagina,
            "paginas_recuperadas": " ".join(map(str, paginas)),
            "recuperacion_correcta": pagina is None or pagina in paginas,
            "respuesta_correcta": respuesta_correcta(texto, esperados, prohibidos),
            "citas_no_respaldadas": " ".join(citas_no_respaldadas(texto, recuperados)),
            "segundos": round(time.time() - inicio, 1),
            "version_asistente": version,
            "respuesta": texto,
        }
        informe = pd.concat(
            [informe[informe["numero"] != numero], pd.DataFrame([fila])], ignore_index=True
        )
        guardar_informe(informe)
    informe["citas_no_respaldadas"] = informe["citas_no_respaldadas"].astype(object).fillna("")
    return informe.sort_values("numero", ignore_index=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--sin-evaluar", action="store_true")
    parser.add_argument(
        "--actualizar-corpus",
        action="store_true",
        help="relee los PDF de data/raw y regenera el texto publicado de las normas",
    )
    parser.add_argument(
        "--solo",
        type=int,
        nargs="+",
        help="reevalúa estas preguntas (desde 1) aunque ya tengan respuesta de esta versión",
    )
    args = parser.parse_args()

    inicio = time.time()
    if args.actualizar_corpus:
        actualizar_corpus()
        print(f"Corpus actualizado: {RUTA_CORPUS.relative_to(RAIZ)}")
    indice = cargar_indice()
    if indice is None:
        sys.exit("No existe el corpus publicado; ejecute con --actualizar-corpus.")
    frag = indice.fragmentos
    print(
        f"{frag['documento'].nunique()} normas con texto; "
        f"{frag['codigo_dane'].nunique()} municipios; {len(frag):,} fragmentos "
        f"({time.time() - inicio:.0f} s)"
    )
    if args.sin_evaluar:
        return
    resultado = evaluar(indice, args.solo)
    version = huella_asistente()
    actuales = resultado["version_asistente"].eq(version).sum()
    print(
        f"Respuestas con la versión actual del asistente ({version}): {actuales} de {len(PREGUNTAS)}"
    )
    print(
        resultado[
            ["pregunta", "recuperacion_correcta", "respuesta_correcta", "segundos"]
        ].to_string()
    )
    print(
        f"Recuperación: {resultado['recuperacion_correcta'].mean():.0%} · "
        f"respuestas: {resultado['respuesta_correcta'].mean():.0%} · "
        f"citas no respaldadas: {resultado['citas_no_respaldadas'].str.len().gt(0).sum()}"
    )


if __name__ == "__main__":
    main()
