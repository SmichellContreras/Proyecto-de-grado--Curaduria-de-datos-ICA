"""Curaduría de la matriz normativa del ICA (OE2).

Convierte las hojas de la matriz en un conjunto de datos abierto en formato tidy:

- ``municipios``       una fila por municipio, con código DANE validado contra DIVIPOLA.
- ``normas``           la norma que regula el ICA en cada municipio (tipo, número, año).
- ``disposiciones``    municipio × elemento del tributo: presencia, artículo, página, texto.
- ``caracteristicas``  municipio × elemento × característica (Sí/No o texto).
- ``tarifas``          municipio × sección CIIU: tarifa mínima y máxima por mil.

Cada decisión queda en la bitácora (pasos agregados) y en la tabla de cambios (registro a
registro), para que cualquier valor publicado pueda rastrearse hasta la celda de Excel.

Reglas de curaduría adoptadas por el equipo:

- La identificación se valida contra DIVIPOLA. Si el código no existe o no corresponde al
  nombre, se busca el municipio por nombre (y departamento) y se corrige el código.
- Sí/No se normaliza a "Sí" y "No"; otros valores en columnas Sí/No se anulan y se registran.
- Tarifas: ``NG`` se interpreta como actividad no sujeta (los acuerdos verificados lo
  confirman para la producción primaria agropecuaria, Ley 14 de 1983, art. 39). El 0, las
  celdas vacías y los códigos NA, N/A, N y BG se tratan como "sin dato" y se conserva el valor
  original para revisarlo contra el PDF.
- Si un municipio aparece varias veces en una hoja, se conserva el registro más completo.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from difflib import SequenceMatcher

import pandas as pd

from ica.curaduria.diagnostico import _norm, _vacio, columnas_binarias, columnas_tarifa
from ica.datos.anonimizacion import anonimizar
from ica.fuentes.matriz_normativa import ID, HojaMatriz

# Prefijo del nombre de columna -> (sección CIIU Rev. 4 A.C., nombre oficial)
SECCIONES_CIIU = {
    "agricultura": ("A", "Agricultura, ganadería, caza, silvicultura y pesca"),
    "explotacion_de_minas": ("B", "Explotación de minas y canteras"),
    "industrias_manufactureras": ("C", "Industrias manufactureras"),
    "suministro_de_electricidad": (
        "D",
        "Suministro de electricidad, gas, vapor y aire acondicionado",
    ),
    "distribucion_de_agua": (
        "E",
        "Distribución de agua; evacuación y tratamiento de aguas residuales, gestión de "
        "desechos y actividades de saneamiento ambiental",
    ),
    "construccion": ("F", "Construcción"),
    "comercio_al_por_mayor": (
        "G",
        "Comercio al por mayor y al por menor; reparación de vehículos automotores y motocicletas",
    ),
    "transporte": ("H", "Transporte y almacenamiento"),
    "alojamiento": ("I", "Alojamiento y servicios de comida"),
    "informacion_y_comunicaciones": ("J", "Información y comunicaciones"),
    "actividades_financieras": ("K", "Actividades financieras y de seguros"),
    "actividades_inmobiliarias": ("L", "Actividades inmobiliarias"),
    "actividades_profesionales": ("M", "Actividades profesionales, científicas y técnicas"),
    "actividades_de_servicios_administrativos": (
        "N",
        "Actividades de servicios administrativos y de apoyo",
    ),
    "administracion_publica": (
        "O",
        "Administración pública y defensa; planes de seguridad social de afiliación obligatoria",
    ),
    "educacion": ("P", "Educación"),
    "actividades_de_atencion_de_la_salud": (
        "Q",
        "Actividades de atención de la salud humana y de asistencia social",
    ),
    "actividades_artisticas": ("R", "Actividades artísticas, de entretenimiento y recreación"),
    "otras_actividades_de_servicios": ("S", "Otras actividades de servicios"),
}

# Prefijo de los identificadores de variable por tema (PRI-001, TAR-005, ...).
PREFIJOS_TEMA = {
    "principios": "PRI",
    "elementos_tributo": "ELE",
    "actividades_no_sujetas": "ANS",
    "deducciones_exclusiones": "DED",
    "exenciones_incentivos": "EXE",
    "tarifas": "TAR",
    "economia_digital": "ECD",
    "territorialidad": "TER",
    "sector_financiero": "SFI",
    "regimen_simple": "RST",
    "regimen_preferencial": "RPR",
    "avisos_tableros": "AYT",
    "sobretasa_bomberil": "SBO",
}

TARIFA_MIN_LEGAL, TARIFA_MAX_LEGAL = 2.0, 15.0
SUFIJOS_DISPOSICION = ("art", "pag", "definicion", "presencia_ausencia")


# ---------------------------------------------------------------------------
# Trazabilidad
# ---------------------------------------------------------------------------


@dataclass
class Registro:
    """Bitácora de pasos y tabla de cambios registro a registro."""

    pasos: list[dict] = field(default_factory=list)
    cambios: list[dict] = field(default_factory=list)

    def paso(self, tabla: str, paso: str, registros: int, detalle: str = "") -> None:
        self.pasos.append(
            {
                "orden": len(self.pasos) + 1,
                "marca_tiempo": datetime.now().isoformat(timespec="seconds"),
                "tabla": tabla,
                "paso": paso,
                "registros_afectados": int(registros),
                "detalle": detalle,
            }
        )

    def cambio(self, **campos) -> None:
        self.cambios.append(campos)

    def bitacora(self) -> pd.DataFrame:
        return pd.DataFrame(self.pasos)

    def tabla_cambios(self) -> pd.DataFrame:
        columnas = [
            "hoja", "fila_excel", "codigo_dane", "campo", "valor_original", "valor_curado", "regla",
        ]  # fmt: skip
        return pd.DataFrame(self.cambios, columns=columnas)


# ---------------------------------------------------------------------------
# Normalización de valores
# ---------------------------------------------------------------------------


def si_no(valor: object) -> str | None:
    """'si', 'SI', ' Sí ' -> 'Sí'; 'no', 'NO' -> 'No'; cualquier otra cosa -> None."""
    if _vacio(valor):
        return None
    n = _norm(valor)
    return "Sí" if n == "si" else "No" if n == "no" else None


def texto(valor: object) -> str | None:
    """Texto sin espacios sobrantes; los números enteros se escriben sin decimales."""
    if _vacio(valor):
        return None
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    # _x000D_ es la marca con la que Excel guarda los retornos de carro.
    limpio = str(valor).replace("_x000D_", " ")
    return re.sub(r"\s+", " ", limpio).strip() or None


def clave_municipio(nombre: object) -> str:
    """Clave de comparación: sin tildes, sin lo que sigue a la coma y sin 'D.C.'."""
    if _vacio(nombre):
        return ""
    n = _norm(str(nombre).split(",")[0])
    n = re.sub(r"[^a-z0-9 ]", " ", n)
    n = re.sub(r"\s+d\s*c$", "", re.sub(r"\s+", " ", n).strip())
    return n


def clave_departamento(nombre: object) -> str:
    if _vacio(nombre):
        return ""
    n = re.sub(r"[^a-z ]", " ", _norm(nombre))
    n = re.sub(r"^departamento (de |del )?", "", re.sub(r"\s+", " ", n).strip())
    return n


def coinciden(a: str, b: str) -> bool:
    if not a or not b:
        return False
    if a == b:
        return True
    corto, largo = sorted((a, b), key=len)
    if len(corto) >= 4 and re.search(rf"\b{re.escape(corto)}\b", largo):
        return True
    return SequenceMatcher(None, a, b).ratio() >= 0.85


# ---------------------------------------------------------------------------
# Identificación de municipios
# ---------------------------------------------------------------------------


def preparar_divipola(divipola: pd.DataFrame) -> pd.DataFrame:
    ref = divipola.copy()
    ref["cod"] = pd.to_numeric(ref["cod_mpio"], errors="coerce").astype("Int64")
    ref["clave"] = ref["nom_mpio"].map(clave_municipio)
    ref["dclave"] = ref["dpto"].map(clave_departamento)
    return ref.dropna(subset=["cod"]).drop_duplicates("cod")


def resolver_identificacion(datos: pd.DataFrame, ref: pd.DataFrame) -> pd.DataFrame:
    """Asigna a cada registro su código DANE oficial y el estado de la resolución.

    Estados: ``valido`` (código y nombre coinciden), ``corregido_por_nombre`` (el código no
    existía o era de otro municipio y se encontró por nombre), ``conservado`` (código existente
    cuyo nombre difiere y no se encontró otro candidato) y ``sin_resolver``.
    """
    por_cod = ref.set_index("cod")
    cache = ref.attrs.setdefault("cache_resolucion", {})
    filas = []
    for _, r in datos.iterrows():
        llave = (str(r["codigo_dane"]), str(r["municipio"]), str(r["departamento"]))
        if llave in cache:
            filas.append(dict(cache[llave]))
            continue
        cod = pd.to_numeric(r["codigo_dane"], errors="coerce")
        cod = int(cod) if pd.notna(cod) else None
        nombre = clave_municipio(r["municipio"])
        depto = clave_departamento(r["departamento"])
        existe = cod is not None and cod in por_cod.index
        elegido, estado = None, "sin_resolver"
        if existe and coinciden(nombre, por_cod.at[cod, "clave"]):
            elegido, estado = cod, "valido"
        elif nombre:
            cand = ref[ref["clave"].map(lambda c, n=nombre: coinciden(n, c))]
            if len(cand) > 1 and depto:
                en_depto = cand[cand["dclave"].map(lambda d, p=depto: coinciden(p, d))]
                cand = en_depto if len(en_depto) else cand
            if len(cand) > 1:
                exacto = cand[cand["clave"] == nombre]
                cand = exacto if len(exacto) == 1 else cand
            if len(cand) == 1:
                elegido, estado = int(cand["cod"].iat[0]), "corregido_por_nombre"
            elif existe:
                elegido, estado = cod, "conservado"
        elif existe:
            elegido, estado = cod, "conservado"
        fila = {"codigo_dane": None, "municipio_oficial": None, "departamento_oficial": None,
                "codigo_departamento": None, "estado_identificacion": estado}  # fmt: skip
        if elegido is not None:
            ofi = por_cod.loc[elegido]
            fila.update(
                codigo_dane=f"{elegido:05d}",
                municipio_oficial=ofi["nom_mpio"],
                departamento_oficial=ofi["dpto"],
                codigo_departamento=f"{int(elegido) // 1000:02d}",
            )
        cache[llave] = fila
        filas.append(dict(fila))
    return pd.DataFrame(filas, index=datos.index)


# ---------------------------------------------------------------------------
# Normas
# ---------------------------------------------------------------------------

_TIPO = re.compile(r"\b(acuerdo|decreto|resoluci[oó]n|ordenanza)\b", re.I)
# Número seguido de su año dentro de los 40 caracteres siguientes: "007 de 15 de junio de 2023".
_PAR = re.compile(r"(?<![\d-])(\d{1,5})\b(?!\s*-).{0,40}?(?<!\d)((?:19[89]|20[0-2])\d)(?!\d)", re.S)
_ANIO = re.compile(r"(?<!\d)(19[89]\d|20[0-2]\d)(?!\d)")
_NUMERO = (
    re.compile(r"\b(?:n[uú]mero|nro|no|n[°º])\s*\.?\s*(\d{1,5})\b", re.I),
    re.compile(r"\b(?:acuerdo|decreto)\s+(?:municipal\s+)?(\d{1,5})\b", re.I),
    re.compile(r"^\s*(\d{1,5})\b"),
)


def parsear_norma(valor: object) -> dict:
    """Separa tipo, número y año de un texto libre como 'Acuerdo No. 007 de 15 de junio de 2023'."""
    vacio = {"tipo_norma": None, "numero_norma": None, "anio_norma": None, "varias_normas": False}
    if _vacio(valor):
        return vacio
    t = texto(valor) or ""
    anios = [int(a) for a in _ANIO.findall(t)]
    # Si el texto menciona varias normas, se toma la más reciente con su propio número.
    pares = [m for m in _PAR.finditer(t) if int(m.group(1)) not in anios]
    if pares:
        elegido = max(pares, key=lambda m: int(m.group(2)))
        numero, anio = str(int(elegido.group(1))), int(elegido.group(2))
        tipos_previos = list(_TIPO.finditer(t[: elegido.start() + 1]))
        tipo = tipos_previos[-1] if tipos_previos else _TIPO.search(t)
    else:
        numero, anio, tipo = None, max(anios) if anios else None, _TIPO.search(t)
        for patron in _NUMERO:
            m = patron.search(t)
            if m and int(m.group(1)) not in anios:
                numero = str(int(m.group(1)))
                break
    t_min = _norm(t)
    return {
        "tipo_norma": tipo.group(1).capitalize().replace("Resolucion", "Resolución")
        if tipo
        else None,
        "numero_norma": numero,
        "anio_norma": anio,
        "varias_normas": len(set(anios)) > 1 or len(_TIPO.findall(t_min)) > 1,
    }


# ---------------------------------------------------------------------------
# Curaduría de una hoja
# ---------------------------------------------------------------------------


@dataclass
class HojaCurada:
    nombre: str
    tema: str
    datos: pd.DataFrame  # ancho, normalizado, un registro por municipio
    tipos: dict[str, str]  # columna -> si_no | ubicacion | texto | tarifa
    grupos: dict[str, tuple[str, str]]  # columna -> (elemento, característica)

    def como_hoja(self) -> HojaMatriz:
        """Vista compatible con el diagnóstico y la comparación con la muestra verificada."""
        vacio = pd.DataFrame(columns=[*self.datos.columns, "motivo"])
        return HojaMatriz(self.nombre, self.tema, self.datos, vacio, pd.DataFrame())


def _clasificar(hoja: HojaMatriz, datos: pd.DataFrame) -> dict[str, str]:
    campos = [c for c in hoja.campos if datos[c].notna().any()]
    tarifas = set(columnas_tarifa(campos))
    binarias = set(columnas_binarias(datos, campos))
    tipos = {}
    for c in campos:
        sufijo = c.split("__")[-1]
        if c in tarifas:
            tipos[c] = "tarifa"
        elif sufijo in ("art", "pag"):
            tipos[c] = "ubicacion"
        elif sufijo == "presencia_ausencia" or c in binarias:
            tipos[c] = "si_no"
        else:
            tipos[c] = "texto"
    return tipos


def curar_hoja(hoja: HojaMatriz, ref: pd.DataFrame, reg: Registro) -> HojaCurada:
    datos = hoja.datos.copy()
    n_inicial = len(datos)
    reg.paso(hoja.nombre, "Retiro de filas de relleno y de pie de hoja", len(hoja.descartadas))

    # 1. Identificación contra DIVIPOLA.
    ident = resolver_identificacion(datos, ref)
    for i in ident.index[ident["estado_identificacion"] == "corregido_por_nombre"]:
        reg.cambio(
            hoja=hoja.nombre, fila_excel=datos.at[i, "fila_excel"],
            codigo_dane=ident.at[i, "codigo_dane"], campo="codigo_dane",
            valor_original=datos.at[i, "codigo_dane"], valor_curado=ident.at[i, "codigo_dane"],
            regla="Código corregido buscando el municipio por nombre en DIVIPOLA",
        )  # fmt: skip
    for estado in ("corregido_por_nombre", "conservado", "sin_resolver"):
        n = int((ident["estado_identificacion"] == estado).sum())
        if n:
            reg.paso(hoja.nombre, f"Identificación DIVIPOLA: {estado.replace('_', ' ')}", n)
    datos = datos.assign(
        codigo_dane_original=datos["codigo_dane"],
        municipio_original=datos["municipio"],
        departamento_original=datos["departamento"],
        codigo_dane=ident["codigo_dane"],
        municipio=ident["municipio_oficial"],
        departamento=ident["departamento_oficial"],
        codigo_departamento=ident["codigo_departamento"],
        estado_identificacion=ident["estado_identificacion"],
    )
    sin_codigo = datos["codigo_dane"].isna()
    for i in datos.index[sin_codigo]:
        reg.cambio(
            hoja=hoja.nombre, fila_excel=datos.at[i, "fila_excel"], codigo_dane=None,
            campo="(registro)", valor_original=datos.at[i, "municipio_original"],
            valor_curado=None, regla="Registro excluido: municipio no identificable en DIVIPOLA",
        )  # fmt: skip
    datos = datos[~sin_codigo]

    # 2. Normalización de valores por tipo de columna.
    tipos = _clasificar(hoja, datos)
    n_si_no = n_fuera = 0
    for c, tipo in tipos.items():
        original = datos[c]
        if tipo == "si_no":
            curado = original.map(si_no)
            fuera = ~original.map(_vacio) & curado.isna()
            cambiados = ~original.map(_vacio) & curado.notna() & (original.astype(str) != curado)
            n_si_no += int(cambiados.sum())
            n_fuera += int(fuera.sum())
            for i in datos.index[fuera]:
                reg.cambio(
                    hoja=hoja.nombre, fila_excel=datos.at[i, "fila_excel"],
                    codigo_dane=datos.at[i, "codigo_dane"], campo=c,
                    valor_original=original[i], valor_curado=None,
                    regla="Valor fuera del dominio Sí/No: se deja vacío",
                )  # fmt: skip
            datos[c] = curado
        elif tipo in ("ubicacion", "texto"):
            datos[c] = original.map(texto)
    reg.paso(hoja.nombre, "Sí/No estandarizado a 'Sí' / 'No'", n_si_no)
    if n_fuera:
        reg.paso(hoja.nombre, "Valores fuera del dominio Sí/No anulados", n_fuera)

    # 3. Un registro por municipio: se conserva el más completo.
    llenas = datos[list(tipos)].notna().sum(axis=1)
    datos = datos.assign(_llenas=llenas).sort_values(["codigo_dane", "_llenas", "fila_excel"],
                                                     ascending=[True, False, True])  # fmt: skip
    duplicado = datos.duplicated("codigo_dane", keep="first")
    for i in datos.index[duplicado]:
        conservado = datos.loc[datos["codigo_dane"] == datos.at[i, "codigo_dane"], "fila_excel"]
        reg.cambio(
            hoja=hoja.nombre, fila_excel=datos.at[i, "fila_excel"],
            codigo_dane=datos.at[i, "codigo_dane"], campo="(registro)",
            valor_original=datos.at[i, "municipio_original"], valor_curado=None,
            regla=f"Registro duplicado excluido; se conserva la fila {conservado.iat[0]}",
        )  # fmt: skip
    reg.paso(hoja.nombre, "Registros duplicados excluidos (se conserva el más completo)",
             int(duplicado.sum()))  # fmt: skip
    datos = datos[~duplicado].drop(columns="_llenas").sort_values("codigo_dane")
    reg.paso(hoja.nombre, "Registros resultantes", len(datos), f"de {n_inicial} iniciales")

    meta = hoja.columnas.set_index("columna")
    grupos = {
        c: (
            str(meta.at[c, "grupo"]).strip(),
            str(meta.at[c, "campo"]).strip() or meta.at[c, "grupo"],
        )
        for c in tipos
    }
    return HojaCurada(hoja.nombre, hoja.tema, datos.reset_index(drop=True), tipos, grupos)


# ---------------------------------------------------------------------------
# Tablas tidy
# ---------------------------------------------------------------------------


def tabla_municipios(hojas: list[HojaCurada]) -> pd.DataFrame:
    cols = ["codigo_dane", "municipio", "codigo_departamento", "departamento"]
    todos = pd.concat([h.datos[cols] for h in hojas]).drop_duplicates("codigo_dane")
    cobertura = pd.concat([h.datos[["codigo_dane"]].assign(t=h.tema) for h in hojas])
    temas = cobertura.groupby("codigo_dane")["t"].nunique().rename("temas_registrados")
    return todos.merge(temas, on="codigo_dane").sort_values("codigo_dane").reset_index(drop=True)


def tabla_normas(hojas: list[HojaCurada], reg: Registro) -> pd.DataFrame:
    """Una norma por municipio. Se toma la primera hoja que la registre (prioridad: Principios)."""
    base = pd.concat(
        [h.datos[["codigo_dane", "acuerdo", "anio_actualizacion", "fila_excel"]].assign(hoja=h.nombre)
         for h in hojas]
    ).dropna(subset=["acuerdo"]).drop_duplicates("codigo_dane")  # fmt: skip
    partes = pd.DataFrame([parsear_norma(v) for v in base["acuerdo"]], index=base.index)
    anio_act = pd.to_numeric(base["anio_actualizacion"], errors="coerce")
    fuera = anio_act.notna() & ~anio_act.between(1983, datetime.now().year)
    for i in base.index[fuera]:
        reg.cambio(
            hoja=base.at[i, "hoja"], fila_excel=base.at[i, "fila_excel"],
            codigo_dane=base.at[i, "codigo_dane"], campo="anio_actualizacion",
            valor_original=base.at[i, "anio_actualizacion"], valor_curado=None,
            regla="Año de actualización fuera de rango: se deja vacío",
        )  # fmt: skip
    normas = pd.DataFrame({
        "codigo_dane": base["codigo_dane"],
        "tipo_norma": partes["tipo_norma"],
        "numero_norma": partes["numero_norma"],
        "anio_norma": partes["anio_norma"].astype("Int64"),
        "anio_actualizacion": anio_act.where(~fuera).astype("Int64"),
        "varias_normas": partes["varias_normas"],
        "norma_texto_original": base["acuerdo"].map(texto),
    })  # fmt: skip
    reg.paso("normas", "Norma separada en tipo, número y año", len(normas))
    reg.paso("normas", "Normas sin tipo identificable", int(normas["tipo_norma"].isna().sum()))
    reg.paso("normas", "Normas sin año identificable", int(normas["anio_norma"].isna().sum()))
    reg.paso("normas", "Años de actualización fuera de rango anulados", int(fuera.sum()))
    return normas.sort_values("codigo_dane").reset_index(drop=True)


def tablas_contenido(hojas: list[HojaCurada]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Disposiciones (elemento del tributo) y características, en formato largo."""
    disp, carac = [], []
    for h in hojas:
        por_elemento: dict[str, dict[str, str]] = {}
        for orden, (c, tipo) in enumerate(h.tipos.items()):
            if tipo == "tarifa":
                continue
            elemento, caracteristica = h.grupos[c]
            sufijo = c.split("__")[-1]
            if sufijo in SUFIJOS_DISPOSICION and "__" in c:
                por_elemento.setdefault(elemento, {})[sufijo] = c
            else:
                serie = h.datos.set_index("codigo_dane")[c].dropna()
                carac.append(pd.DataFrame({
                    "codigo_dane": serie.index, "tema": h.tema, "elemento": elemento,
                    "caracteristica": caracteristica, "variable": c,
                    "tipo_valor": "si_no" if tipo == "si_no" else "texto", "valor": serie.values,
                    "orden": orden,
                }))  # fmt: skip
        for elemento, cols in por_elemento.items():
            d = h.datos.set_index("codigo_dane")
            bloque = pd.DataFrame({
                "codigo_dane": d.index, "tema": h.tema, "elemento": elemento,
                "presente": d[cols["presencia_ausencia"]].values if "presencia_ausencia" in cols else None,
                "articulo": d[cols["art"]].values if "art" in cols else None,
                "pagina": d[cols["pag"]].values if "pag" in cols else None,
                "definicion": d[cols["definicion"]].values if "definicion" in cols else None,
            })  # fmt: skip
            vacio = bloque[["presente", "articulo", "pagina", "definicion"]].isna().all(axis=1)
            disp.append(bloque[~vacio])
    columnas_disp = [
        "codigo_dane",
        "tema",
        "elemento",
        "presente",
        "articulo",
        "pagina",
        "definicion",
    ]
    columnas_carac = ["codigo_dane", "tema", "elemento", "caracteristica", "variable", "tipo_valor",
                      "valor", "orden"]  # fmt: skip
    disp = disp or [pd.DataFrame(columns=columnas_disp)]
    largo = pd.concat(carac or [pd.DataFrame(columns=columnas_carac)], ignore_index=True)
    # Identificador corto y estable: prefijo del tema + posición de la columna en la hoja.
    catalogo = largo[["tema", "variable", "orden"]].drop_duplicates().sort_values(["tema", "orden"])
    catalogo["id_variable"] = [
        f"{PREFIJOS_TEMA.get(t, t[:3].upper())}-{i:03d}"
        for t, i in zip(catalogo["tema"], catalogo.groupby("tema").cumcount() + 1, strict=True)
    ]
    largo = largo.merge(catalogo[["tema", "variable", "id_variable"]], on=["tema", "variable"])
    return (
        pd.concat(disp, ignore_index=True).sort_values(["codigo_dane", "tema", "elemento"]),
        largo.sort_values(["codigo_dane", "id_variable"]),
    )


def separar_catalogo(largo: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Catálogo de variables (una fila por variable) y valores (municipio × variable).

    Evita repetir el tema, el elemento y el nombre de la característica en cada valor.
    """
    catalogo = (
        largo[["id_variable", "tema", "elemento", "caracteristica", "variable", "tipo_valor"]]
        .drop_duplicates("id_variable")
        .sort_values("id_variable")
        .reset_index(drop=True)
    )
    valores = largo[["codigo_dane", "id_variable", "valor"]].reset_index(drop=True)
    return catalogo, valores


def _valor_tarifa(valor: object) -> tuple[float | None, str | None]:
    """(tarifa por mil, código original si no es una tarifa positiva)."""
    if _vacio(valor):
        return None, "(vacío)"
    if isinstance(valor, int | float):
        return (float(valor), None) if valor > 0 else (None, "0")
    t = str(valor).strip()
    try:
        numero = float(t.replace("%", "").replace(",", ".").strip())
    except ValueError:
        return None, t.upper()
    if numero <= 0:
        return None, "0"
    return numero, (t if "%" in t else None)


def tabla_tarifas(hoja: HojaCurada, reg: Registro) -> pd.DataFrame:
    filas = []
    minimos = [c for c, t in hoja.tipos.items() if t == "tarifa" and c.endswith("__minimo")]
    for c_min in minimos:
        base = c_min.removesuffix("__minimo")
        prefijo = next((p for p in SECCIONES_CIIU if base.startswith(p)), None)
        if prefijo is None:
            continue
        letra, nombre = SECCIONES_CIIU[prefijo]
        c_max = f"{base}__maximo"
        for _, r in hoja.datos.iterrows():
            mn, cod_mn = _valor_tarifa(r[c_min])
            mx, cod_mx = _valor_tarifa(r.get(c_max))
            codigos = {cod_mn, cod_mx} - {None}
            if mn is not None or mx is not None:
                estado = "con_tarifa"
            elif "NG" in codigos:
                estado = "no_sujeta"
            else:
                estado = "sin_dato"
            valores = [v for v in (mn, mx) if v is not None]
            filas.append({
                "codigo_dane": r["codigo_dane"], "seccion_ciiu": letra, "actividad_economica": nombre,
                "tarifa_minima_por_mil": mn, "tarifa_maxima_por_mil": mx, "estado_tarifa": estado,
                "valor_original_minimo": cod_mn, "valor_original_maximo": cod_mx,
                "fuera_rango_legal": any(not TARIFA_MIN_LEGAL <= v <= TARIFA_MAX_LEGAL for v in valores),
                "minimo_mayor_que_maximo": mn is not None and mx is not None and mn > mx,
            })  # fmt: skip
    tarifas = (
        pd.DataFrame(filas).sort_values(["codigo_dane", "seccion_ciiu"]).reset_index(drop=True)
    )
    for estado, n in tarifas["estado_tarifa"].value_counts().items():
        reg.paso("tarifas", f"Tarifas con estado '{estado}'", n)
    reg.paso("tarifas", "Tarifas fuera del rango legal (marcadas, no corregidas)",
             int(tarifas["fuera_rango_legal"].sum()))  # fmt: skip
    reg.paso("tarifas", "Tarifa mínima mayor que la máxima (marcadas, no corregidas)",
             int(tarifas["minimo_mayor_que_maximo"].sum()))  # fmt: skip
    return tarifas


@dataclass
class ConjuntoNormativo:
    municipios: pd.DataFrame
    normas: pd.DataFrame
    disposiciones: pd.DataFrame
    variables: pd.DataFrame
    caracteristicas: pd.DataFrame
    tarifas: pd.DataFrame
    bitacora: pd.DataFrame
    cambios: pd.DataFrame
    hojas: dict[str, HojaCurada]

    def tablas(self) -> dict[str, pd.DataFrame]:
        return {
            "municipios": self.municipios,
            "normas": self.normas,
            "disposiciones": self.disposiciones,
            "variables": self.variables,
            "caracteristicas": self.caracteristicas,
            "tarifas": self.tarifas,
        }


def curar_matriz(hojas: dict[str, HojaMatriz], divipola: pd.DataFrame) -> ConjuntoNormativo:
    ref = preparar_divipola(divipola)
    reg = Registro()
    # Principios primero: es la hoja más completa y la verificada por la directora.
    orden = sorted(hojas, key=lambda n: (n != "Principios", n))
    curadas = {n: curar_hoja(hojas[n], ref, reg) for n in orden}
    lista = list(curadas.values())
    disposiciones, largo = tablas_contenido(lista)
    texto = disposiciones["definicion"].astype("string")
    anonimo = texto.map(anonimizar, na_action="ignore")
    reg.paso(
        "disposiciones",
        "Correos, teléfonos y cédulas retirados del texto de las disposiciones",
        int((anonimo != texto).fillna(False).sum()),
    )
    disposiciones["definicion"] = anonimo.astype(object).where(anonimo.notna(), None)
    variables, caracteristicas = separar_catalogo(largo)
    tarifas = tabla_tarifas(curadas["Tarifas"], reg) if "Tarifas" in curadas else pd.DataFrame()
    return ConjuntoNormativo(
        municipios=tabla_municipios(lista),
        normas=tabla_normas(lista, reg),
        disposiciones=disposiciones.reset_index(drop=True),
        variables=variables,
        caracteristicas=caracteristicas,
        tarifas=tarifas,
        bitacora=reg.bitacora(),
        cambios=reg.tabla_cambios(),
        hojas=curadas,
    )


__all__ = ["ID", "ConjuntoNormativo", "curar_matriz", "curar_hoja", "parsear_norma", "si_no"]
