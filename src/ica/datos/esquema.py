"""Estructura estandarizada del conjunto de datos (formato tidy, Wickham 2014).

Cada tabla describe un tipo de unidad de observación:

- ``acuerdos``: una fila por norma municipal (acuerdo o decreto).
- ``tarifas``: una fila por actividad económica y periodo de vigencia.
- ``recaudo``: una fila por periodo, concepto y fuente.

Esta definición es la fuente única para validar los datos y generar el diccionario.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd


@dataclass(frozen=True)
class Campo:
    nombre: str
    tipo: str  # texto | entero | decimal | fecha | booleano
    descripcion: str
    requerido: bool = True
    dominio: tuple[str, ...] | None = None
    minimo: float | None = None
    maximo: float | None = None


@dataclass(frozen=True)
class Tabla:
    nombre: str
    descripcion: str
    llave: tuple[str, ...]
    campos: tuple[Campo, ...] = field(default_factory=tuple)

    @property
    def columnas(self) -> list[str]:
        return [c.nombre for c in self.campos]


SECTORES = ("industrial", "comercial", "servicios", "financiero")
FUENTES_RECAUDO = ("hacienda", "chip")

ACUERDOS = Tabla(
    nombre="acuerdos",
    descripcion="Normas municipales que fijan o modifican tarifas y reglas del ICA en Bucaramanga.",
    llave=("id_norma",),
    campos=(
        Campo("id_norma", "texto", "Identificador único de la norma, p. ej. ACU-2018-044."),
        Campo(
            "tipo_norma", "texto", "Tipo de acto administrativo.", dominio=("acuerdo", "decreto")
        ),
        Campo("numero", "texto", "Número oficial de la norma."),
        Campo("anio", "entero", "Año de expedición.", minimo=1983, maximo=2100),
        Campo("fecha_expedicion", "fecha", "Fecha de expedición (AAAA-MM-DD).", requerido=False),
        Campo("titulo", "texto", "Título o epígrafe de la norma."),
        Campo("url_fuente", "texto", "Enlace al documento oficial.", requerido=False),
    ),
)

TARIFAS = Tabla(
    nombre="tarifas",
    descripcion="Tarifas del ICA por actividad económica y periodo de vigencia.",
    llave=("id_norma", "codigo_actividad", "vigencia_inicio"),
    campos=(
        Campo("id_norma", "texto", "Norma que establece la tarifa (ver tabla acuerdos)."),
        Campo(
            "codigo_actividad",
            "texto",
            "Código de la actividad económica (CIIU o código municipal).",
        ),
        Campo(
            "descripcion_actividad",
            "texto",
            "Descripción de la actividad tal como aparece en la norma.",
        ),
        Campo("sector", "texto", "Agrupación de la actividad.", dominio=SECTORES),
        Campo(
            "tarifa_por_mil",
            "decimal",
            "Tarifa expresada por mil sobre la base gravable.",
            minimo=0,
            maximo=30,
        ),
        Campo(
            "vigencia_inicio",
            "entero",
            "Primer año gravable en que aplica la tarifa.",
            minimo=1983,
            maximo=2100,
        ),
        Campo(
            "vigencia_fin",
            "entero",
            "Último año gravable en que aplica; vacío si sigue vigente.",
            requerido=False,
        ),
        Campo(
            "articulo",
            "texto",
            "Artículo de la norma del que se extrae la tarifa.",
            requerido=False,
        ),
        Campo(
            "metodo_extraccion", "texto", "Cómo se obtuvo el registro.", dominio=("llm", "manual")
        ),
        Campo("validado", "booleano", "Verificado manualmente contra el documento fuente."),
    ),
)

RECAUDO = Tabla(
    nombre="recaudo",
    descripcion="Recaudo del ICA de Bucaramanga por periodo, concepto y fuente.",
    llave=("fecha", "concepto", "fuente"),
    campos=(
        Campo("fecha", "fecha", "Inicio del periodo reportado (AAAA-MM-01)."),
        Campo("anio", "entero", "Año del periodo.", minimo=1990, maximo=2100),
        Campo(
            "periodicidad",
            "texto",
            "Granularidad del registro.",
            dominio=("mensual", "trimestral", "anual"),
        ),
        Campo(
            "concepto", "texto", "Rubro de ingreso, p. ej. ICA vigencia actual, avisos y tableros."
        ),
        Campo("fuente", "texto", "Origen de la cifra.", dominio=FUENTES_RECAUDO),
        Campo("valor_corriente_cop", "decimal", "Recaudo en pesos corrientes.", minimo=0),
        Campo(
            "valor_constante_cop",
            "decimal",
            "Recaudo deflactado con IPC (base indicada en metadatos).",
            requerido=False,
            minimo=0,
        ),
    ),
)

TABLAS: dict[str, Tabla] = {t.nombre: t for t in (ACUERDOS, TARIFAS, RECAUDO)}


def validar(df: pd.DataFrame, tabla: Tabla) -> pd.DataFrame:
    """Contrasta un DataFrame con su esquema y devuelve los hallazgos (una fila por problema)."""
    hallazgos: list[dict] = []

    def reportar(campo: str, regla: str, n: int) -> None:
        if n:
            hallazgos.append(
                {"tabla": tabla.nombre, "campo": campo, "regla": regla, "registros": int(n)}
            )

    faltantes = set(tabla.columnas) - set(df.columns)
    for col in sorted(faltantes):
        reportar(col, "columna ausente", len(df) or 1)

    for c in tabla.campos:
        if c.nombre not in df.columns:
            continue
        serie = df[c.nombre]
        if c.requerido:
            reportar(c.nombre, "valor requerido vacío", serie.isna().sum())
        if c.dominio is not None:
            reportar(c.nombre, "fuera del dominio", (~serie.dropna().isin(c.dominio)).sum())
        if c.tipo in ("entero", "decimal"):
            num = pd.to_numeric(serie, errors="coerce")
            reportar(c.nombre, "no numérico", (num.isna() & serie.notna()).sum())
            if c.minimo is not None:
                reportar(c.nombre, f"menor que {c.minimo}", (num < c.minimo).sum())
            if c.maximo is not None:
                reportar(c.nombre, f"mayor que {c.maximo}", (num > c.maximo).sum())

    llave = [k for k in tabla.llave if k in df.columns]
    if len(llave) == len(tabla.llave):
        reportar(", ".join(llave), "llave duplicada", df.duplicated(subset=llave).sum())

    return pd.DataFrame(hallazgos, columns=["tabla", "campo", "regla", "registros"])


def diccionario(tabla: Tabla) -> pd.DataFrame:
    """Diccionario de datos de una tabla, listo para publicar como CSV o Markdown."""
    filas = []
    for c in tabla.campos:
        restricciones = []
        if c.dominio:
            restricciones.append("valores: " + ", ".join(c.dominio))
        if c.minimo is not None:
            restricciones.append(f"mín. {c.minimo:g}")
        if c.maximo is not None:
            restricciones.append(f"máx. {c.maximo:g}")
        filas.append(
            {
                "campo": c.nombre,
                "tipo": c.tipo,
                "requerido": "sí" if c.requerido else "no",
                "descripcion": c.descripcion,
                "restricciones": "; ".join(restricciones),
            }
        )
    return pd.DataFrame(filas)
