"""Diagnóstico de calidad de la matriz normativa (OE1).

Cada regla detecta un tipo de problema y lo clasifica en una dimensión de calidad de
Wang y Strong (1996). El resultado es una tabla de hallazgos con una fila por regla y
columna afectada, que alimenta la matriz de problemas de calidad del informe OE1.

Las reglas no corrigen nada: solo cuentan y muestran ejemplos. Las correcciones se
implementan en la fase 2 y se registran en la bitácora de transformaciones.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

import pandas as pd

from ica.fuentes.matriz_normativa import HojaMatriz

# Dimensiones (Wang y Strong, 1996) usadas en el diagnóstico.
EXACTITUD = "Exactitud"
COMPLETITUD = "Completitud"
CONSISTENCIA = "Consistencia"
REPRESENTACION = "Representación"
ACTUALIDAD = "Actualidad"

COLUMNAS_HALLAZGO = ["hoja", "dimension", "regla", "columna", "registros", "total", "ejemplos"]

# Rango de tarifas del ICA según la Ley 14 de 1983 (por mil). Se admite hasta 15 por mil
# para cubrir el sector financiero; por encima se trata como posible error de unidad.
TARIFA_MIN_LEGAL, TARIFA_MAX_LEGAL = 2.0, 15.0

_BINARIOS = {"si", "no"}


def _norm(texto: object) -> str:
    texto = unicodedata.normalize("NFKD", str(texto)).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", texto).strip().lower()


def _vacio(valor: object) -> bool:
    return (
        valor is None or (isinstance(valor, float) and pd.isna(valor)) or str(valor).strip() == ""
    )


def _ejemplos(valores: Iterable, n: int = 3) -> str:
    vistos = []
    for v in valores:
        r = repr(v) if isinstance(v, str) else str(v)
        if r not in vistos:
            vistos.append(r)
        if len(vistos) == n:
            break
    return "; ".join(vistos)


def _hallazgo(
    hoja, dimension, regla, columna, mascara: pd.Series, valores: pd.Series
) -> dict | None:
    n = int(mascara.sum())
    if not n:
        return None
    return {
        "hoja": hoja,
        "dimension": dimension,
        "regla": regla,
        "columna": columna,
        "registros": n,
        "total": int(len(mascara)),
        "ejemplos": _ejemplos(valores[mascara]),
    }


def columnas_binarias(df: pd.DataFrame, columnas: Iterable[str], umbral: float = 0.7) -> list[str]:
    """Columnas cuyo contenido es mayoritariamente Sí/No (indicadores de presencia)."""
    binarias = []
    for c in columnas:
        valores = df[c].dropna().map(_norm)
        valores = valores[valores != ""]
        if len(valores) >= 3 and valores.isin(_BINARIOS).mean() >= umbral:
            binarias.append(c)
    return binarias


def columnas_tarifa(columnas: Iterable[str]) -> list[str]:
    return [c for c in columnas if c.endswith("__minimo") or c.endswith("__maximo")]


# ---------------------------------------------------------------------------
# Reglas
# ---------------------------------------------------------------------------


def reglas_identificacion(hoja: HojaMatriz, divipola: pd.DataFrame | None = None) -> list[dict]:
    df, h, out = hoja.datos, hoja.nombre, []
    dane_txt = df["codigo_dane"]
    dane_num = pd.to_numeric(dane_txt, errors="coerce")

    out.append(
        _hallazgo(
            h,
            COMPLETITUD,
            "Código DANE vacío",
            "codigo_dane",
            dane_txt.map(_vacio),
            df["municipio"],
        )
    )
    out.append(
        _hallazgo(
            h,
            EXACTITUD,
            "Código DANE no numérico",
            "codigo_dane",
            dane_num.isna() & ~dane_txt.map(_vacio),
            dane_txt,
        )
    )
    dup = dane_num.notna() & dane_num.duplicated(keep=False)
    out.append(
        _hallazgo(
            h,
            CONSISTENCIA,
            "Municipio repetido (código DANE duplicado)",
            "codigo_dane",
            dup,
            df["municipio"].astype(str) + " (" + dane_txt.astype(str) + ")",
        )
    )

    if divipola is not None:
        ref = divipola.assign(cod=pd.to_numeric(divipola["cod_mpio"], errors="coerce")).set_index(
            "cod"
        )
        existe = dane_num.isin(ref.index)
        out.append(
            _hallazgo(
                h,
                EXACTITUD,
                "Código DANE inexistente en DIVIPOLA",
                "codigo_dane",
                dane_num.notna() & ~existe,
                dane_txt.astype(str) + " " + df["municipio"].astype(str),
            )
        )
        nombre_ref = dane_num.map(ref["nom_mpio"]).map(_norm)
        nombre = df["municipio"].map(_norm)
        # Coincidencia flexible: el nombre oficial debe aparecer al inicio del registrado o viceversa.
        coincide = [
            (not r) or n.startswith(r.split(" ")[0]) or r.startswith(n.split(",")[0])
            for n, r in zip(nombre, nombre_ref.fillna(""), strict=True)
        ]
        out.append(
            _hallazgo(
                h,
                CONSISTENCIA,
                "Nombre de municipio no coincide con DIVIPOLA",
                "municipio",
                existe & ~pd.Series(coincide, index=df.index),
                df["municipio"].astype(str) + " ≠ " + dane_num.map(ref["nom_mpio"]).astype(str),
            )
        )
        depto_ref = dane_num.map(ref["dpto"]).map(_norm)
        depto = (
            df["departamento"].map(_norm).str.replace(r"^departamento (de|del) ", "", regex=True)
        )
        distinto = existe & depto_ref.notna() & (depto.str[:5] != depto_ref.str[:5])
        out.append(
            _hallazgo(
                h,
                CONSISTENCIA,
                "Departamento no coincide con el código DANE",
                "departamento",
                distinto,
                df["departamento"].astype(str) + " ≠ " + dane_num.map(ref["dpto"]).astype(str),
            )
        )

    # Variantes de escritura de un mismo departamento.
    depto = df["departamento"].dropna().astype(str)
    clave = depto.map(_norm).str.replace(r"^departamento (de|del) ", "", regex=True)
    variantes = depto.groupby(clave).agg(lambda s: s.str.strip().nunique())
    con_variantes = clave.isin(variantes[variantes > 1].index)
    out.append(
        _hallazgo(
            h,
            REPRESENTACION,
            "Departamento escrito de varias formas",
            "departamento",
            con_variantes.reindex(df.index, fill_value=False),
            df["departamento"],
        )
    )
    out.append(
        _hallazgo(
            h,
            COMPLETITUD,
            "Departamento vacío",
            "departamento",
            df["departamento"].map(_vacio),
            df["municipio"],
        )
    )

    # Acuerdo y año de actualización.
    acuerdo = df["acuerdo"]
    out.append(
        _hallazgo(
            h, COMPLETITUD, "Norma (acuerdo) vacía", "acuerdo", acuerdo.map(_vacio), df["municipio"]
        )
    )
    anio_norma = acuerdo.astype(str).str.extract(r"((?:19|20)\d{2})", expand=False)
    out.append(
        _hallazgo(
            h,
            COMPLETITUD,
            "Norma sin año identificable en el texto",
            "acuerdo",
            ~acuerdo.map(_vacio) & anio_norma.isna(),
            acuerdo,
        )
    )
    out.append(
        _hallazgo(
            h,
            REPRESENTACION,
            "Norma registrada en formato libre (no 'Tipo N de AAAA')",
            "acuerdo",
            ~acuerdo.map(_vacio)
            & ~acuerdo.astype(str)
            .str.strip()
            .str.match(r"^(acuerdo|decreto)\s+(n[oº°.]*\s*)?\d+\s+de\s+\d{4}$", flags=re.I),
            acuerdo,
        )
    )

    anio = pd.to_numeric(df["anio_actualizacion"], errors="coerce")
    out.append(
        _hallazgo(
            h,
            COMPLETITUD,
            "Año de actualización vacío",
            "anio_actualizacion",
            df["anio_actualizacion"].map(_vacio),
            df["municipio"],
        )
    )
    out.append(
        _hallazgo(
            h,
            EXACTITUD,
            "Año de actualización fuera de rango (1983–2026)",
            "anio_actualizacion",
            anio.notna() & ~anio.between(1983, 2026),
            df["anio_actualizacion"],
        )
    )
    distinto = (
        anio.notna() & anio_norma.notna() & (anio != pd.to_numeric(anio_norma, errors="coerce"))
    )
    out.append(
        _hallazgo(
            h,
            CONSISTENCIA,
            "Año de la norma distinto al año de actualización",
            "anio_actualizacion",
            distinto,
            acuerdo.astype(str) + " | " + df["anio_actualizacion"].astype(str),
        )
    )
    out.append(
        _hallazgo(
            h,
            ACTUALIDAD,
            "Norma con más de 5 años sin actualizar (antes de 2021)",
            "anio_actualizacion",
            anio < 2021,
            df["municipio"].astype(str) + " " + df["anio_actualizacion"].astype(str),
        )
    )
    return [x for x in out if x]


def reglas_binarias(hoja: HojaMatriz) -> list[dict]:
    df, h, out = hoja.datos, hoja.nombre, []
    for c in columnas_binarias(df, hoja.campos):
        s = df[c]
        lleno = ~s.map(_vacio)
        norm = s.map(_norm)
        canonico = s.astype(str).str.strip().isin(["Si", "No"])
        out.append(
            _hallazgo(
                h,
                REPRESENTACION,
                "Sí/No con mayúsculas, tildes o espacios no estándar",
                c,
                lleno & norm.isin(_BINARIOS) & ~canonico,
                s,
            )
        )
        out.append(
            _hallazgo(
                h, EXACTITUD, "Valor fuera del dominio Sí/No", c, lleno & ~norm.isin(_BINARIOS), s
            )
        )
        out.append(_hallazgo(h, COMPLETITUD, "Indicador Sí/No vacío", c, ~lleno, df["municipio"]))
    return [x for x in out if x]


def reglas_ubicacion(hoja: HojaMatriz) -> list[dict]:
    """Columnas Art./Pág.: deberían ser números de artículo y de página."""
    df, h, out = hoja.datos, hoja.nombre, []
    for c in [c for c in hoja.campos if c.endswith("__art") or c.endswith("__pag")]:
        s = df[c]
        lleno = ~s.map(_vacio)
        no_num = lleno & pd.to_numeric(s, errors="coerce").isna()
        out.append(_hallazgo(h, REPRESENTACION, "Artículo/página como texto libre", c, no_num, s))
    return [x for x in out if x]


def reglas_tarifas(hoja: HojaMatriz) -> list[dict]:
    df, h, out = hoja.datos, hoja.nombre, []
    for c in columnas_tarifa(hoja.campos):
        s = df[c]
        lleno = ~s.map(_vacio)
        num = pd.to_numeric(s.astype(str).str.replace(",", ".").str.strip(), errors="coerce")
        out.append(
            _hallazgo(
                h,
                REPRESENTACION,
                "Tarifa almacenada como texto",
                c,
                lleno & s.map(lambda v: isinstance(v, str)) & num.notna(),
                s,
            )
        )
        out.append(_hallazgo(h, EXACTITUD, "Tarifa no numérica", c, lleno & num.isna(), s))
        out.append(
            _hallazgo(
                h,
                EXACTITUD,
                f"Tarifa fuera del rango legal ({TARIFA_MIN_LEGAL:g}–{TARIFA_MAX_LEGAL:g} por mil)",
                c,
                num.notna() & ~num.between(TARIFA_MIN_LEGAL, TARIFA_MAX_LEGAL) & (num != 0),
                s,
            )
        )
        out.append(
            _hallazgo(
                h,
                EXACTITUD,
                "Tarifa en 0 (posible no aplica codificado como cero)",
                c,
                num == 0,
                df["municipio"],
            )
        )
    # Mínimo mayor que máximo en la misma sección.
    for c_min in [c for c in columnas_tarifa(hoja.campos) if c.endswith("__minimo")]:
        c_max = c_min.replace("__minimo", "__maximo")
        if c_max in df:
            mn = pd.to_numeric(df[c_min], errors="coerce")
            mx = pd.to_numeric(df[c_max], errors="coerce")
            out.append(
                _hallazgo(
                    h,
                    CONSISTENCIA,
                    "Tarifa mínima mayor que la máxima",
                    c_min.replace("__minimo", ""),
                    mn > mx,
                    mn.astype(str) + " > " + mx.astype(str),
                )
            )
    out.append(ausencia_tarifa(hoja))
    return [x for x in out if x]


def formas_ausencia_tarifa(hoja: HojaMatriz) -> pd.Series:
    """Cuenta las celdas de tarifa que expresan "sin tarifa" y cómo se escribió cada una.

    En la matriz conviven 0, vacío, N/A, NG, BG y N para lo que podría ser la misma idea.
    """
    cols = columnas_tarifa(hoja.campos)
    if not cols:
        return pd.Series(dtype=int)
    valores = hoja.datos[cols].stack(future_stack=True)

    def forma(v: object) -> str | None:
        if _vacio(v):
            return "(vacío)"
        texto = str(v).strip()
        try:
            return "0" if float(texto.replace(",", ".")) == 0 else None
        except ValueError:
            return texto.upper()

    return valores.map(forma).dropna().value_counts()


def ausencia_tarifa(hoja: HojaMatriz) -> dict | None:
    formas = formas_ausencia_tarifa(hoja)
    if len(formas) < 2:
        return None
    total = len(hoja.datos) * len(columnas_tarifa(hoja.campos))
    return {
        "hoja": hoja.nombre,
        "dimension": REPRESENTACION,
        "regla": "Ausencia de tarifa codificada de varias formas (0, vacío, N/A, NG, BG…)",
        "columna": "(columnas de tarifa)",
        "registros": int(formas.sum()),
        "total": total,
        "ejemplos": "; ".join(f"{k}: {v}" for k, v in formas.items()),
    }


def diagnosticar(
    hojas: dict[str, HojaMatriz], divipola: pd.DataFrame | None = None
) -> pd.DataFrame:
    """Aplica todas las reglas a todas las hojas y devuelve la tabla de hallazgos."""
    filas: list[dict] = []
    for hoja in hojas.values():
        filas += reglas_identificacion(hoja, divipola)
        filas += reglas_binarias(hoja)
        filas += reglas_ubicacion(hoja)
        filas += reglas_tarifas(hoja)
        total = len(hoja.descartadas) + len(hoja.datos)
        for motivo, grupo in hoja.descartadas.groupby("motivo"):
            dimension = COMPLETITUD if "relleno" in motivo or "sin código" in motivo else EXACTITUD
            filas.append(
                {
                    "hoja": hoja.nombre,
                    "dimension": dimension,
                    "regla": f"{motivo} dentro del área de datos",
                    "columna": "(fila completa)",
                    "registros": len(grupo),
                    "total": total,
                    "ejemplos": "filas Excel " + _ejemplos(grupo["fila_excel"]),
                }
            )
    tabla = pd.DataFrame(filas, columns=COLUMNAS_HALLAZGO)
    tabla["porcentaje"] = (tabla["registros"] / tabla["total"] * 100).round(2)
    return tabla


def resumen_por_dimension(hallazgos: pd.DataFrame) -> pd.DataFrame:
    """Matriz de problemas: reglas y registros afectados por hoja y dimensión."""
    return (
        hallazgos.groupby(["hoja", "dimension"])
        .agg(reglas=("regla", "nunique"), celdas_afectadas=("registros", "sum"))
        .reset_index()
    )


def completitud_por_hoja(hojas: dict[str, HojaMatriz]) -> pd.DataFrame:
    filas = []
    for hoja in hojas.values():
        campos = hoja.datos[hoja.campos]
        llenas = (~campos.map(_vacio)).to_numpy()
        filas.append(
            {
                "hoja": hoja.nombre,
                "tema": hoja.tema,
                "municipios": int(
                    pd.to_numeric(hoja.datos["codigo_dane"], errors="coerce").nunique()
                ),
                "registros": len(hoja.datos),
                "campos": len(hoja.campos),
                "celdas_llenas_%": round(float(llenas.mean()) * 100, 2) if llenas.size else 0.0,
            }
        )
    return pd.DataFrame(filas)


# ---------------------------------------------------------------------------
# Comparación con la versión verificada
# ---------------------------------------------------------------------------


def tipo_diferencia(original: object, verificado: object) -> str | None:
    """Clasifica la diferencia entre una celda original y su valor verificado."""
    o_vacio, v_vacio = _vacio(original), _vacio(verificado)
    if o_vacio and v_vacio:
        return None
    if o_vacio:
        return "Faltante en la original"
    if v_vacio:
        return "Sobrante en la original"
    o, v = str(original).strip(), str(verificado).strip()
    numero = (int, float)
    if o == v:
        # Mismo texto pero uno es número y el otro texto (p. ej. '7.2' frente a 7.2).
        if isinstance(original, str) != isinstance(verificado, str) and (
            isinstance(original, numero) or isinstance(verificado, numero)
        ):
            return "Mismo número, distinto formato"
        return None
    try:
        if float(o.replace(",", ".")) == float(v.replace(",", ".")):
            return "Mismo número, distinto formato"
    except ValueError:
        pass
    if _norm(o) == _norm(v):
        return "Solo mayúsculas, tildes o espacios"
    return "Valor distinto"


def comparar_con_verificada(
    original: HojaMatriz, verificada: HojaMatriz
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Compara celda a celda los municipios presentes en ambas versiones (llave: código DANE).

    Devuelve (detalle, resumen): una fila por celda distinta y la tasa de error por columna.
    Si un código está repetido en la original, se toma la primera aparición, que es la que
    un usuario de la matriz encontraría primero.
    """

    def indexar(h: HojaMatriz) -> pd.DataFrame:
        d = h.datos.assign(_llave=pd.to_numeric(h.datos["codigo_dane"], errors="coerce"))
        return d.dropna(subset=["_llave"]).drop_duplicates("_llave").set_index("_llave")

    o, v = indexar(original), indexar(verificada)
    comunes = o.index.intersection(v.index)
    columnas = [c for c in v.columns if c in o.columns and c not in ("fila_excel", "consecutivo")]

    detalle = []
    for llave in comunes:
        for c in columnas:
            tipo = tipo_diferencia(o.at[llave, c], v.at[llave, c])
            if tipo:
                detalle.append(
                    {
                        "codigo_dane": int(llave),
                        "municipio": v.at[llave, "municipio"],
                        "columna": c,
                        "fila_excel_original": o.at[llave, "fila_excel"],
                        "valor_original": o.at[llave, c],
                        "valor_verificado": v.at[llave, c],
                        "tipo": tipo,
                    }
                )
    detalle = pd.DataFrame(
        detalle,
        columns=[
            "codigo_dane",
            "municipio",
            "columna",
            "fila_excel_original",
            "valor_original",
            "valor_verificado",
            "tipo",
        ],
    )
    resumen = (
        detalle.groupby("columna")
        .size()
        .rename("celdas_con_error")
        .reindex(columnas, fill_value=0)
        .reset_index()
    )
    resumen["municipios_comparados"] = len(comunes)
    resumen["tasa_error_%"] = (resumen["celdas_con_error"] / max(len(comunes), 1) * 100).round(2)
    return detalle, resumen
