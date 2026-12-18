"""Esquema del conjunto de datos normativo del ICA (formato tidy).

Fuente única para validar las tablas publicadas en ``data/processed/normativo`` y para
generar su diccionario de datos. Reutiliza :class:`Campo`, :class:`Tabla`, :func:`validar`
y :func:`diccionario` del esquema general.
"""

from __future__ import annotations

from ica.datos.esquema import Campo, Tabla

SI_NO = ("Sí", "No")
ESTADOS_IDENTIFICACION = ("valido", "corregido_por_nombre", "conservado")
ESTADOS_TARIFA = ("con_tarifa", "no_sujeta", "sin_dato")
SECCIONES = tuple("ABCDEFGHIJKLMNOPQRS")

_COD = Campo("codigo_dane", "texto", "Código DANE del municipio (5 dígitos, DIVIPOLA).")
_TEMA = Campo(
    "tema",
    "texto",
    "Tema del tributo (una hoja de la matriz): principios, tarifas, exenciones_incentivos, etc.",
)
_ELEMENTO = Campo(
    "elemento", "texto", "Elemento del tributo dentro del tema, p. ej. Sujeto activo."
)

MUNICIPIOS = Tabla(
    nombre="municipios",
    descripcion="Municipios incluidos en la matriz normativa, identificados con DIVIPOLA.",
    llave=("codigo_dane",),
    campos=(
        _COD,
        Campo("municipio", "texto", "Nombre oficial del municipio según DIVIPOLA."),
        Campo("codigo_departamento", "texto", "Código DANE del departamento (2 dígitos)."),
        Campo("departamento", "texto", "Nombre oficial del departamento según DIVIPOLA."),
        Campo(
            "temas_registrados",
            "entero",
            "Número de temas de la matriz en los que aparece el municipio.",
            minimo=1,
            maximo=13,
        ),
    ),
)

NORMAS = Tabla(
    nombre="normas",
    descripcion="Norma municipal que regula el ICA en cada municipio, separada en sus partes.",
    llave=("codigo_dane",),
    campos=(
        _COD,
        Campo(
            "tipo_norma",
            "texto",
            "Tipo de acto administrativo; vacío si el texto original no lo indica.",
            requerido=False,
            dominio=("Acuerdo", "Decreto", "Resolución", "Ordenanza"),
        ),
        Campo(
            "numero_norma", "texto", "Número de la norma sin ceros a la izquierda.", requerido=False
        ),
        Campo(
            "anio_norma",
            "entero",
            "Año de expedición de la norma; si se mencionan varias, el de la más reciente.",
            requerido=False,
            minimo=1980,
            maximo=2029,
        ),
        Campo(
            "anio_actualizacion",
            "entero",
            "Año de la última actualización del estatuto según la matriz.",
            requerido=False,
            minimo=1983,
            maximo=2026,
        ),
        Campo(
            "varias_normas",
            "booleano",
            "Verdadero si el texto original menciona más de una norma.",
        ),
        Campo("norma_texto_original", "texto", "Texto de la norma tal como aparece en la matriz."),
    ),
)

DISPOSICIONES = Tabla(
    nombre="disposiciones",
    descripcion="Regulación de cada elemento del tributo en la norma municipal.",
    llave=("codigo_dane", "tema", "elemento"),
    campos=(
        _COD,
        _TEMA,
        _ELEMENTO,
        Campo(
            "presente",
            "texto",
            "Si la norma regula el elemento.",
            requerido=False,
            dominio=SI_NO,
        ),
        Campo("articulo", "texto", "Artículo de la norma donde se regula.", requerido=False),
        Campo("pagina", "texto", "Página del documento donde se regula.", requerido=False),
        Campo("definicion", "texto", "Texto transcrito de la norma.", requerido=False),
    ),
)

_ID_VAR = Campo(
    "id_variable",
    "texto",
    "Identificador de la característica: prefijo del tema y número, p. ej. PRI-004.",
)

VARIABLES = Tabla(
    nombre="variables",
    descripcion="Catálogo de características registradas por cada elemento del tributo.",
    llave=("id_variable",),
    campos=(
        _ID_VAR,
        _TEMA,
        _ELEMENTO,
        Campo("caracteristica", "texto", "Nombre de la característica como aparece en la matriz."),
        Campo("variable", "texto", "Nombre técnico de la característica dentro del tema."),
        Campo("tipo_valor", "texto", "Tipo del valor.", dominio=("si_no", "texto")),
    ),
)

CARACTERISTICAS = Tabla(
    nombre="caracteristicas",
    descripcion="Valor de cada característica por municipio (ver catálogo en variables.csv).",
    llave=("codigo_dane", "id_variable"),
    campos=(
        _COD,
        _ID_VAR,
        Campo("valor", "texto", "Valor: 'Sí'/'No' o texto libre, según tipo_valor."),
    ),
)

TARIFAS = Tabla(
    nombre="tarifas",
    descripcion="Tarifas del ICA por municipio y sección de la CIIU Rev. 4 A.C., por mil.",
    llave=("codigo_dane", "seccion_ciiu"),
    campos=(
        _COD,
        Campo("seccion_ciiu", "texto", "Letra de la sección CIIU Rev. 4 A.C.", dominio=SECCIONES),
        Campo("actividad_economica", "texto", "Nombre oficial de la sección CIIU."),
        Campo(
            "tarifa_minima_por_mil",
            "decimal",
            "Tarifa mínima de la sección, por mil.",
            requerido=False,
            minimo=0,
        ),
        Campo(
            "tarifa_maxima_por_mil",
            "decimal",
            "Tarifa máxima de la sección, por mil.",
            requerido=False,
            minimo=0,
        ),
        Campo(
            "estado_tarifa",
            "texto",
            "con_tarifa: hay al menos un valor; no_sujeta: la matriz indica NG (no gravado); "
            "sin_dato: 0, vacío, NA, N/A, N o BG.",
            dominio=ESTADOS_TARIFA,
        ),
        Campo(
            "valor_original_minimo",
            "texto",
            "Valor original cuando no es una tarifa positiva (o lleva %).",
            requerido=False,
        ),
        Campo(
            "valor_original_maximo",
            "texto",
            "Valor original cuando no es una tarifa positiva (o lleva %).",
            requerido=False,
        ),
        Campo(
            "fuera_rango_legal",
            "booleano",
            "Algún valor está fuera de 2–15 por mil (Ley 14 de 1983 y sector financiero).",
        ),
        Campo("minimo_mayor_que_maximo", "booleano", "La tarifa mínima supera a la máxima."),
    ),
)

TABLAS_NORMATIVAS: dict[str, Tabla] = {
    t.nombre: t for t in (MUNICIPIOS, NORMAS, DISPOSICIONES, VARIABLES, CARACTERISTICAS, TARIFAS)
}
