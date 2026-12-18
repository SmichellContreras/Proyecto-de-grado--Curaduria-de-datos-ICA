"""Lectura de la ejecución presupuestal de ingresos de Bucaramanga.

Fuente: Alcaldía de Bucaramanga, Secretaría de Hacienda
(https://www.bucaramanga.gov.co/transparencia/ejecucion-presupuestal/). Cada reporte es mensual
y acumulado del año: por rubro trae presupuesto inicial, presupuesto definitivo y recaudo del mes
y acumulado.

El formato cambió con los años y este módulo extrae de cualquiera de ellos el recaudo del
**impuesto de industria y comercio** (vigencia actual + vigencias anteriores):

- 2010-2018: códigos propios (``1112003`` vigencia actual, ``11120031`` vigencia anterior).
- 2019-2020: códigos FUT (``TI.A.1.5.1`` y ``TI.A.1.5.2``).
- 2021 en adelante: CCPET (``1.1.01.02.200``, rubro total).

No se incluyen avisos y tableros, sobretasa bomberil, ni sanciones e intereses de ICA, que se
registran en rubros distintos.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import asdict, dataclass, field
from pathlib import Path

import pandas as pd

MESES = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7,
    "agosto": 8, "septiembre": 9, "setiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12,
}  # fmt: skip
_MES_CORTO = {m[:3]: n for m, n in MESES.items()}

_PERIODO = re.compile(
    r"\b(?:a|al|con corte a|corte|ingresos|ingresos de)\s+(?:\d{1,2}\s+(?:de\s+)?)?("
    + "|".join(MESES)
    + r")\s*(?:\d{1,2}\s*)?(?:de\s+|del\s+)?(?:\d{1,2}\s+de\s+)?((?:19|20)\d{2})\b"
)
_MES_ANIO = re.compile(r"\b(" + "|".join(MESES) + r")\b\D{0,12}((?:19|20)\d{2})\b")
_EXCLUIR = re.compile(r"sancion|multa|interes|avisos|bomberil|retencion|anticipo|descuento")


def normalizar(texto: object) -> str:
    """Minúsculas, sin tildes y con espacios simples."""
    t = unicodedata.normalize("NFKD", str(texto)).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", t.lower()).strip()


def periodo_de_texto(texto: str) -> tuple[int, int] | None:
    """(año, mes) del encabezado: «EJECUCIÓN ... A DICIEMBRE 31 DE 2017», «a 31 de julio de 2019»."""
    t = normalizar(texto)
    m = _PERIODO.search(t) or _MES_ANIO.search(t)
    return (int(m.group(2)), MESES[m.group(1)]) if m else None


def periodo_de_pagina(texto: str) -> tuple[int, int] | None:
    """Periodo de una página de PDF: el título («EJECUCION PRESUPUESTAL ... A ENERO 31 DE 2013»)
    puede quedar al final del texto extraído, así que se busca primero en esas líneas."""
    for linea in texto.splitlines():
        if "ejecuci" in normalizar(linea):
            periodo = periodo_de_texto(linea)
            if periodo:
                return periodo
    return periodo_de_texto(texto[:1500])


def periodo_de_nombre(nombre: str) -> tuple[int | None, int | None]:
    """Mes y año a partir del nombre del archivo, solo como respaldo del encabezado."""
    cuerpo = normalizar(nombre)[8:]  # se descarta el prefijo AAAA_MM_ de la carpeta de subida
    meses = re.findall(r"(?<![a-z])(" + "|".join(_MES_CORTO) + r")", cuerpo)
    anios = re.findall(r"(?<!\d)(20[0-2]\d)(?!\d)", cuerpo)
    return (int(anios[-1]) if anios else None, _MES_CORTO[meses[-1]] if len(meses) == 1 else None)


def numero(valor: object) -> float | None:
    """Convierte cifras de Excel o de texto («1.234.567,89», «(3.143)», «1,2E+11») a float."""
    if valor is None or (isinstance(valor, float) and pd.isna(valor)):
        return None
    if isinstance(valor, (int, float)):
        return float(valor)
    s = str(valor).strip().replace("$", "").replace(" ", "")
    negativo = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    if not re.fullmatch(r"-?[\d.,]+", s):
        return None
    if "," in s and "." in s:
        s = (
            s.replace(".", "").replace(",", ".")
            if s.rfind(",") > s.rfind(".")
            else s.replace(",", "")
        )
    elif s.count(".") > 1 or re.fullmatch(r"-?\d{1,3}(\.\d{3})+", s):
        s = s.replace(".", "")
    elif s.count(",") > 1 or re.fullmatch(r"-?\d{1,3}(,\d{3})+", s):
        s = s.replace(",", "")
    else:
        s = s.replace(",", ".")
    try:
        v = float(s)
    except ValueError:
        return None
    return -v if negativo else v


# --------------------------------------------------------------------------- selección de rubros


def tipo_rubro(codigo: str, concepto: str) -> str | None:
    """Clasifica un rubro: ``total`` (ICA consolidado), ``componente`` (vigencia actual o
    anterior) o ``None`` si no corresponde al impuesto principal."""
    c, n = normalizar(codigo).replace(" ", ""), normalizar(concepto)
    if "industria y comercio" not in n or _EXCLUIR.search(n):
        return None
    if c.startswith(("ti.a.2", "1.1.02", "1.2")):  # ingresos no tributarios
        return None
    if (
        c == "1.1.01.02.200"
        or c == "ti.a.1.5"
        or re.fullmatch(r"impuesto de industria y comercio", n)
    ):
        return "total"
    if re.fullmatch(r"1\.1\.01\.02\.200\.\d{2}\.\d{2}", c):
        return "detalle_ccpet"
    if re.search(r"vigencia(s)? (actual|anterior)", n) and not c.startswith("1.1.01.02.200."):
        return "componente"
    return None


@dataclass
class Rubro:
    codigo: str
    concepto: str
    presupuesto_inicial: float | None = None
    presupuesto_definitivo: float | None = None
    recaudo_mes: float | None = None
    recaudo_acumulado: float | None = None


@dataclass
class Lectura:
    archivo: str
    formato: str
    anio: int | None = None
    mes: int | None = None
    origen_periodo: str = ""
    rubros: list[Rubro] = field(default_factory=list)
    nota: str = ""

    def consolidado(self) -> dict:
        """Cifras del ICA del reporte. Se usa, en orden: el rubro total si trae recaudo; la suma
        de vigencia actual y anterior; o la suma del detalle CCPET (sector x vigencia)."""
        por_tipo: dict[str, list[Rubro]] = {}
        vistos = set()
        for r in self.rubros:  # una misma línea puede repetirse entre páginas
            clave = (
                r.codigo,
                normalizar(r.concepto),
                r.recaudo_acumulado,
                r.presupuesto_definitivo,
            )
            if clave not in vistos:
                vistos.add(clave)
                por_tipo.setdefault(tipo_rubro(r.codigo, r.concepto) or "", []).append(r)
        totales = [r for r in por_tipo.get("total", []) if r.recaudo_acumulado is not None]
        usados = totales[:1] or por_tipo.get("componente") or por_tipo.get("detalle_ccpet", [])

        def suma(campo: str, rubros: list[Rubro] | None = None) -> float | None:
            vals = [getattr(r, campo) for r in (usados if rubros is None else rubros)]
            return None if not vals or any(v is None for v in vals) else float(sum(vals))

        # recaudo de vigencias anteriores (cartera): componente «vigencia anterior» o detalle
        # CCPET terminado en .02; disponible aunque la cifra total venga del rubro consolidado
        anteriores = [
            r for r in por_tipo.get("componente", []) if "anterior" in normalizar(r.concepto)
        ] or [r for r in por_tipo.get("detalle_ccpet", []) if r.codigo.strip().endswith(".02")]

        return {
            "archivo": self.archivo,
            "formato": self.formato,
            "anio": self.anio,
            "mes": self.mes,
            "origen_periodo": self.origen_periodo,
            "rubros_usados": " + ".join(r.codigo for r in usados),
            "presupuesto_inicial": suma("presupuesto_inicial"),
            "presupuesto_definitivo": suma("presupuesto_definitivo"),
            "recaudo_mes_reportado": suma("recaudo_mes"),
            "recaudo_acumulado": suma("recaudo_acumulado"),
            "acumulado_vigencias_anteriores": suma("recaudo_acumulado", anteriores),
            "nota": self.nota,
        }


# --------------------------------------------------------------------------- Excel


def _columnas_excel(df: pd.DataFrame) -> dict[str, int] | None:
    """Ubica la fila de encabezado y las columnas de interés."""
    for i in range(min(len(df), 25)):
        fila = [normalizar(v) for v in df.iloc[i]]
        if not any(v == "concepto" or v.startswith("concepto") for v in fila):
            continue
        sig = [normalizar(v) for v in df.iloc[i + 1]] if i + 1 < len(df) else []
        col: dict[str, int] = {
            "fila": i,
            "concepto": next(j for j, v in enumerate(fila) if v.startswith("concepto")),
        }
        for j, v in enumerate(fila):
            if "inicial" in v and "inicial" not in col:
                col["inicial"] = j
            elif (
                ("final" in v or "definitivo" in v)
                and "presupuesto" in v
                and "definitivo" not in col
            ):
                col["definitivo"] = j
        for j, v in enumerate(sig):
            if v == "mes" and "mes" not in col:
                col["mes"] = j
            elif v.startswith("acumulado") and "acumulado" not in col:
                col["acumulado"] = j
        if "acumulado" not in col:  # reportes sin desagregar el recaudo
            for j, v in enumerate(fila):
                if "recaud" in v:
                    col["acumulado"] = j
                    break
        return col
    return None


def leer_excel(ruta: Path) -> Lectura:
    hojas = pd.read_excel(ruta, sheet_name=None, header=None, dtype=object, engine="calamine")
    lectura = Lectura(archivo=ruta.name, formato=ruta.suffix.lower().lstrip("."))
    for nombre, df in hojas.items():
        col = _columnas_excel(df)
        if col is None:
            continue
        encabezado = " ".join(
            str(v) for v in df.iloc[: col["fila"] + 1].to_numpy().ravel() if pd.notna(v)
        )
        periodo = periodo_de_texto(encabezado) or periodo_de_texto(str(nombre))
        if periodo and lectura.anio is None:
            lectura.anio, lectura.mes = periodo
            lectura.origen_periodo = "encabezado"
        for _, fila in df.iloc[col["fila"] + 1 :].iterrows():
            concepto = fila.iloc[col["concepto"]]
            if pd.isna(concepto):
                continue
            codigos = [
                str(v).strip()
                for v in fila.iloc[: col["concepto"]]
                if pd.notna(v) and str(v).strip()
            ]
            codigo = codigos[-1] if codigos else ""
            if tipo_rubro(codigo, str(concepto)) is None:
                continue
            cifras = [
                numero(fila.iloc[col[k]]) if k in col else None
                for k in ("inicial", "definitivo", "mes", "acumulado")
            ]
            lectura.rubros.append(Rubro(codigo, str(concepto).strip(), *cifras))
        if lectura.rubros:
            break
    return lectura


# --------------------------------------------------------------------------- PDF

_LINEA = re.compile(
    r"^\s*(?:(?P<codigo>[\d][\w.,+]*|TI\.[\w.]+)\s+)?(?P<concepto>[^\d(]*?industria\s*y\s*comercio[^\d(]*?)\s+(?P<cifras>[\d(].*)$",
    re.I,
)
_CIFRA = re.compile(r"\(?-?\d[\d.,]*\)?%?")


def _cifras_linea(texto: str) -> tuple[list[float], float | None]:
    """Separa las cifras monetarias del porcentaje de ejecución."""
    valores, pct = [], None
    for tok in _CIFRA.findall(texto):
        if tok.endswith("%"):
            pct = numero(tok[:-1])
            break
        v = numero(tok)
        if v is not None:
            valores.append(v)
    return valores, pct


def rubro_desde_linea(codigo: str, concepto: str, cifras: str) -> Rubro:
    """Interpreta una línea de PDF. El orden de columnas varía, así que el acumulado se elige
    como la cifra que, dividida por el presupuesto definitivo, reproduce el % de ejecución."""
    valores, pct = _cifras_linea(cifras)
    r = Rubro(codigo, concepto.strip())
    if len(valores) < 3:
        return r
    r.presupuesto_inicial = valores[0]
    if pct is not None:
        # par (definitivo, acumulado) cuyo cociente reproduce el porcentaje publicado
        pares = [
            (abs(valores[j] / valores[i] * 100 - pct), i, j)
            for i in range(1, len(valores) - 1)
            for j in range(i + 1, len(valores))
            if valores[i] > 0
        ]
        error, i, j = min(pares)
        if error > 1.5:
            return r
    else:  # sin porcentaje: inicial, definitivo, mes, acumulado
        i, j = 1, 3 if len(valores) > 3 else 2
    r.presupuesto_definitivo, r.recaudo_acumulado = valores[i], valores[j]
    if j - 1 > i:
        r.recaudo_mes = valores[j - 1]
    return r


def leer_pdf(ruta: Path) -> list[Lectura]:
    """Un PDF puede traer varios meses (p. ej. enero a abril de 2012): cada página toma el
    periodo de su encabezado o, si no lo tiene, el de la página anterior."""
    from pypdf import PdfReader

    paginas = [(p.extract_text() or "") for p in PdfReader(ruta).pages]
    if len("".join(paginas).strip()) < 50:
        return [Lectura(archivo=ruta.name, formato="pdf", nota="PDF escaneado sin capa de texto")]
    lecturas: dict[tuple | None, Lectura] = {}
    periodo = None
    for texto in paginas:
        periodo = periodo_de_pagina(texto) or periodo
        lectura = lecturas.setdefault(periodo, Lectura(archivo=ruta.name, formato="pdf"))
        if periodo:
            lectura.anio, lectura.mes, lectura.origen_periodo = *periodo, "encabezado"
        for linea in texto.splitlines():
            m = _LINEA.match(linea)
            if m and tipo_rubro(m["codigo"] or "", m["concepto"]) is not None:
                lectura.rubros.append(
                    rubro_desde_linea(m["codigo"] or "", m["concepto"], m["cifras"])
                )
    con_datos = [lec for lec in lecturas.values() if lec.rubros]
    return con_datos or [next(iter(lecturas.values()))]


# --------------------------------------------------------------------------- serie


def leer_reporte(ruta: Path) -> list[Lectura]:
    lecturas = leer_pdf(ruta) if ruta.suffix.lower() == ".pdf" else [leer_excel(ruta)]
    anio_n, mes_n = periodo_de_nombre(ruta.name)
    for lectura in lecturas:
        if lectura.anio is None and anio_n and mes_n:
            lectura.anio, lectura.mes, lectura.origen_periodo = anio_n, mes_n, "nombre de archivo"
        elif len(lecturas) == 1 and lectura.anio and mes_n and lectura.mes != mes_n:
            lectura.nota = (lectura.nota + f"; el nombre indica el mes {mes_n}").strip("; ")
        if not lectura.rubros and not lectura.nota:
            lectura.nota = "sin rubros de ICA (el archivo no es una ejecución de ingresos)"
    return lecturas


def leer_carpeta(carpeta: Path) -> pd.DataFrame:
    """Una fila por reporte con las cifras consolidadas del ICA."""
    filas = []
    for ruta in sorted(carpeta.iterdir()):
        if ruta.name.startswith("_") or ruta.suffix.lower() not in {".pdf", ".xls", ".xlsx"}:
            continue
        try:
            filas.extend(lec.consolidado() for lec in leer_reporte(ruta))
        except Exception as e:  # el reporte queda registrado con el error
            filas.append({"archivo": ruta.name, "nota": f"error de lectura: {e}"})
    return pd.DataFrame(filas)


def aplicar_transcripciones(reportes: pd.DataFrame, transcripcion: pd.DataFrame) -> pd.DataFrame:
    """Reemplaza la lectura de PDF escaneados por su transcripción verificada.

    La transcripción trae una fila por rubro (vigencia actual y anterior) con los controles
    aritméticos del propio reporte; aquí se consolida igual que una lectura automática."""
    cols = ["presupuesto_inicial", "presupuesto_definitivo", "recaudo_mes", "recaudo_acumulado"]
    g = transcripcion.groupby(["archivo", "anio", "mes"], as_index=False)
    filas = g[cols].sum().rename(columns={"recaudo_mes": "recaudo_mes_reportado"})
    filas["rubros_usados"] = g["codigo"].agg(lambda c: " + ".join(map(str, c)))["codigo"]
    es_anterior = transcripcion["codigo"].astype(str).eq("11120031")
    if "concepto" in transcripcion:
        es_anterior |= transcripcion["concepto"].str.contains("anterior", case=False, na=False)
    anterior = transcripcion[es_anterior]
    filas = filas.merge(
        anterior.groupby(["archivo", "anio", "mes"], as_index=False)["recaudo_acumulado"]
        .sum()
        .rename(columns={"recaudo_acumulado": "acumulado_vigencias_anteriores"}),
        on=["archivo", "anio", "mes"],
        how="left",
    )
    filas["formato"] = "pdf"
    filas["origen_periodo"] = "encabezado"
    filas["nota"] = (
        "PDF escaneado: transcripción manual verificada con saldo por recaudar y acumulados"
    )
    resto = reportes[~reportes["archivo"].isin(filas["archivo"])]
    return pd.concat([resto, filas], ignore_index=True)


def construir_serie(
    reportes: pd.DataFrame, desde: str = "2010-01", hasta: str | None = None
) -> pd.DataFrame:
    """Serie mensual del recaudo de ICA.

    El recaudo del mes se calcula como diferencia de acumulados (en enero, el acumulado), que
    existe en todos los formatos. La columna «mes» del reporte se usa para contrastar y para
    completar huecos sin estimar nada:

    - ``derivado del reporte siguiente``: si falta el reporte del mes *m* y el de *m+1* trae la
      columna «mes», el acumulado de *m* es acumulado(*m+1*) − mes(*m+1*).
    - ``columna mes del reporte``: si falta el acumulado del mes anterior, se toma la columna
      «mes» del propio reporte.
    - ``sin dato``: no hay forma de obtenerlo de las fuentes.
    """
    validos = reportes.dropna(subset=["anio", "mes", "recaudo_acumulado"]).copy()
    validos["periodo"] = pd.PeriodIndex.from_fields(
        year=validos["anio"].astype(int), month=validos["mes"].astype(int), freq="M"
    )
    validos = validos.sort_values("archivo").drop_duplicates(
        "periodo", keep="last"
    )  # la publicación más reciente
    fin = hasta or str(validos["periodo"].max())
    idx = pd.period_range(desde, fin, freq="M")
    s = validos.drop(columns=["anio", "mes"]).set_index("periodo").reindex(idx)
    s.index.name = "periodo"
    s["origen_acumulado"] = (
        s["recaudo_acumulado"].notna().map({True: "reporte del mes", False: None})
    )

    # huecos con acumulado recuperable desde el reporte siguiente (del mismo año)
    for i in range(len(s) - 2, -1, -1):
        sig = s.iloc[i + 1]
        if (
            pd.isna(s["recaudo_acumulado"].iat[i])
            and s.index[i].year == s.index[i + 1].year
            and pd.notna(sig["recaudo_acumulado"])
            and pd.notna(sig["recaudo_mes_reportado"])
        ):
            s.iat[i, s.columns.get_loc("recaudo_acumulado")] = (
                sig["recaudo_acumulado"] - sig["recaudo_mes_reportado"]
            )
            s.iat[i, s.columns.get_loc("origen_acumulado")] = "derivado del reporte siguiente"

    acum = s["recaudo_acumulado"]
    previo = acum.shift(1)
    enero = s.index.month == 1
    s["recaudo_mes"] = (acum - previo).where(~enero, acum)
    s["estado"] = "diferencia de acumulados"
    s.loc[enero & acum.notna(), "estado"] = "acumulado de enero"
    s.loc[s["origen_acumulado"] == "derivado del reporte siguiente", "estado"] = (
        "derivado del reporte siguiente"
    )
    sin_previo = acum.notna() & ~enero & previo.isna()
    usa_columna = sin_previo & s["recaudo_mes_reportado"].notna()
    s.loc[usa_columna, "recaudo_mes"] = s.loc[usa_columna, "recaudo_mes_reportado"]
    s.loc[usa_columna, "estado"] = "columna mes del reporte"
    sin_dato = acum.isna() | (sin_previo & ~usa_columna)
    s.loc[sin_dato, ["recaudo_mes", "estado"]] = [None, "sin dato"]
    s["diferencia_vs_columna_mes"] = s["recaudo_mes"] - s["recaudo_mes_reportado"]
    s = s.reset_index()
    s.insert(1, "anio", s["periodo"].dt.year)
    s.insert(2, "mes", s["periodo"].dt.month)
    s["periodo"] = s["periodo"].astype(str)
    return s


__all__ = [
    "Lectura",
    "Rubro",
    "asdict",
    "construir_serie",
    "leer_carpeta",
    "leer_excel",
    "leer_pdf",
    "leer_reporte",
    "numero",
    "periodo_de_nombre",
    "periodo_de_texto",
    "rubro_desde_linea",
    "tipo_rubro",
]
