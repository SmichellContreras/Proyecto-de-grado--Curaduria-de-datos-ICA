"""Extrae con Groq las tarifas del ICA de una norma y las evalúa contra una referencia oficial.

Entrada:  PDF de la norma con capa de texto (por defecto, el Decreto 0040 de 2022 de
          Bucaramanga) y la tabla de referencia transcrita de los acuerdos escaneados
          (data/external/referencias/tarifas_ica_bucaramanga_vigentes.csv).
Salida:   reports/fase2/
            extraccion_llm_tarifas.csv     tarifas devueltas por el modelo, con página
            extraccion_llm_rechazadas.csv  respuestas descartadas por la validación
            extraccion_llm_evaluacion.csv  cruce código a código con la referencia
            extraccion_llm_resumen.csv     exhaustividad, precisión y exactitud
            extraccion_llm_matriz.csv      valores de la matriz curada frente a lo extraído

Las respuestas del modelo quedan en data/interim/extraccion_llm: una segunda ejecución no
vuelve a llamar a Groq salvo que cambien el modelo o el prompt.

Uso: python scripts/extraer_tarifas_llm.py [--pdf RUTA] [--modelo MODELO]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

from ica.config import GROQ_MODEL  # noqa: E402
from ica.datos.publicado import CODIGO_BUCARAMANGA, cargar_normativo  # noqa: E402
from ica.extraccion.documentos import leer_pdf  # noqa: E402
from ica.extraccion.extractor_llm import (  # noqa: E402
    ExtractorTarifas,
    evaluar_contra_referencia,
    resumen_evaluacion,
)

PDF = RAIZ / "data/raw/bucaramanga/normas/decreto_0040_2022_regimen_tributario.pdf"
REFERENCIA = RAIZ / "data/external/referencias/tarifas_ica_bucaramanga_vigentes.csv"
SALIDA = RAIZ / "reports/fase2"


def contraste_matriz(extraidas: pd.DataFrame) -> pd.DataFrame:
    """¿Los valores mínimo y máximo de la matriz curada aparecen entre lo extraído?"""
    norm = cargar_normativo()
    propias = norm.tarifas[
        norm.tarifas["codigo_dane"].eq(CODIGO_BUCARAMANGA)
        & norm.tarifas["estado_tarifa"].eq("con_tarifa")
    ]
    valores = set(extraidas.loc[extraidas["tipo_tarifa"].eq("general"), "tarifa_por_mil"].round(2))
    filas = []
    for _, t in propias.iterrows():
        for extremo in ("tarifa_minima_por_mil", "tarifa_maxima_por_mil"):
            valor = t[extremo]
            if pd.notna(valor):
                filas.append(
                    {
                        "seccion_ciiu": t["seccion_ciiu"],
                        "actividad_economica": t["actividad_economica"],
                        "extremo": extremo.split("_")[1],
                        "valor_matriz": valor,
                        "aparece_en_la_norma": round(valor, 2) in valores,
                    }
                )
    return pd.DataFrame(filas)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pdf", type=Path, default=PDF)
    parser.add_argument("--modelo", default=GROQ_MODEL)
    args = parser.parse_args()

    paginas = leer_pdf(args.pdf)
    extractor = ExtractorTarifas(modelo=args.modelo)
    extraidas, rechazadas = extractor.extraer(paginas)
    SALIDA.mkdir(parents=True, exist_ok=True)
    extraidas.to_csv(SALIDA / "extraccion_llm_tarifas.csv", index=False)
    rechazadas.to_csv(SALIDA / "extraccion_llm_rechazadas.csv", index=False)
    print(f"{len(paginas)} páginas leídas; {extraidas['pagina'].nunique()} con tarifas")
    print(
        f"{len(extraidas)} tarifas extraídas ({extraidas['tipo_tarifa'].value_counts().to_dict()})"
    )
    print(f"{len(rechazadas)} respuestas rechazadas por la validación")

    referencia = pd.read_csv(REFERENCIA, dtype={"codigo_actividad": str})
    cruce = evaluar_contra_referencia(extraidas, referencia)
    cruce.to_csv(SALIDA / "extraccion_llm_evaluacion.csv", index=False)
    resumen = resumen_evaluacion(cruce) | {"modelo": args.modelo, "documento": args.pdf.name}
    pd.DataFrame([resumen]).to_csv(SALIDA / "extraccion_llm_resumen.csv", index=False)
    print(cruce["resultado"].value_counts().to_string())
    for clave in ("exhaustividad", "precision_codigos", "exactitud_valor"):
        print(f"{clave}: {resumen[clave]:.1%}")

    matriz = contraste_matriz(extraidas)
    matriz.to_csv(SALIDA / "extraccion_llm_matriz.csv", index=False)
    print(
        f"Valores de la matriz curada presentes en la norma: "
        f"{matriz['aparece_en_la_norma'].sum()} de {len(matriz)}"
    )


if __name__ == "__main__":
    main()
