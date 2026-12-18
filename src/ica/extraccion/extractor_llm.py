"""Extracción asistida por LLM (Groq) de las tarifas del ICA desde el texto de las normas.

Flujo:
1. Se seleccionan las páginas que hablan de tarifas del impuesto (filtro sin LLM).
2. Cada página se envía al modelo con el final de la página anterior como contexto, porque
   las tablas de tarifas suelen continuar de una página a otra.
3. El modelo devuelve JSON. Cada tarifa se valida por separado con Pydantic: una tarifa
   inválida se descarta y queda registrada con su motivo, sin perder las demás.
4. Las respuestas se guardan en caché (``data/interim/extraccion_llm``) junto con el modelo y
   la huella del prompt, para que la extracción sea reproducible y no se repitan llamadas.

Solo se envía texto de normas públicas; nunca datos de contribuyentes.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import pandas as pd
from pydantic import BaseModel, Field, ValidationError, field_validator

from ica.config import DIR_INTERIM, GROQ_MODEL, groq_api_key
from ica.extraccion.documentos import Fragmento

DIR_CACHE = DIR_INTERIM / "extraccion_llm"

PROMPT_SISTEMA = """Eres un asistente que extrae información tributaria de normas municipales colombianas.
Recibirás el texto de UNA página de una norma, obtenido de un PDF, y el final de la página
anterior como contexto. El texto puede tener errores de lectura y tablas desalineadas.

Extrae SOLO las tarifas del Impuesto de Industria y Comercio (ICA) expresadas por mil (o en
porcentaje) sobre los ingresos, que aparezcan en la PÁGINA ACTUAL. No extraigas:
- valores fijos en UVT o en pesos (régimen preferencial, anticipos, cuotas);
- tarifas de avisos y tableros, sobretasa bomberil, predial u otros tributos;
- porcentajes de descuento o disminución de la tarifa.

Reglas:
- Copia los valores tal como están en el texto. No corrijas, no infieras y no completes datos.
- Convierte porcentajes a por mil (0,7 % = 7). Usa punto decimal (2,2 -> 2.2).
- "sector" es el encabezado de la tabla (industrial, comercial, servicios o financiero); si
  no se puede saber, usa null. Puedes tomarlo del contexto de la página anterior.
- "tipo_tarifa" es "general" solo para la tabla de tarifas del impuesto ordinario. Es
  "especial" cualquier otra: régimen SIMPLE (tarifa consolidada), tarifas transitorias,
  progresivas o de beneficio, aunque la tabla repita una "tarifa actual".
- Escribe el sector en español y en minúsculas.
- "articulo" es el número del artículo que contiene la tarifa, si se ve en el texto.

Responde exclusivamente con JSON de esta forma:
{"tarifas": [{"codigo_actividad": str|null, "descripcion_actividad": str,
  "sector": "industrial"|"comercial"|"servicios"|"financiero"|null,
  "tarifa_por_mil": number, "tipo_tarifa": "general"|"especial", "articulo": str|null}]}
Si la página no contiene tarifas del ICA, responde {"tarifas": []}."""

HUELLA_PROMPT = hashlib.sha256(PROMPT_SISTEMA.encode("utf-8")).hexdigest()[:12]

# Rango admisible: la Ley 14 de 1983 fija de 2 a 10 por mil y el sector financiero llega a 15.
# Se deja margen para detectar valores atípicos sin aceptar errores de lectura evidentes (96).
TARIFA_MAXIMA_ADMISIBLE = 30.0


SINONIMOS_SECTOR = {
    "commercial": "comercial",
    "comerciales": "comercial",
    "industriales": "industrial",
    "industry": "industrial",
    "service": "servicios",
    "services": "servicios",
    "servicio": "servicios",
    "financial": "financiero",
    "financieras": "financiero",
    "financiera": "financiero",
    "null": "",
}


class TarifaExtraida(BaseModel):
    codigo_actividad: str | None = None
    descripcion_actividad: str = Field(min_length=2)
    sector: Literal["industrial", "comercial", "servicios", "financiero"] | None = None
    tarifa_por_mil: float = Field(gt=0, le=TARIFA_MAXIMA_ADMISIBLE)
    tipo_tarifa: Literal["general", "especial"] = "general"
    articulo: str | None = None

    @field_validator("sector", mode="before")
    @classmethod
    def _sector(cls, valor):
        if valor is None:
            return None
        texto = str(valor).strip().lower()
        return SINONIMOS_SECTOR.get(texto, texto) or None

    @field_validator("codigo_actividad", "articulo", mode="before")
    @classmethod
    def _texto(cls, valor):
        if valor is None or str(valor).strip() in {"", "null", "None"}:
            return None
        return str(valor).strip()


@dataclass
class ResultadoPagina:
    pagina: int
    tarifas: list[TarifaExtraida] = field(default_factory=list)
    rechazadas: list[dict] = field(default_factory=list)
    desde_cache: bool = False


ENCABEZADO_ICA = re.compile(r"industria\s+y\s+comercio", re.IGNORECASE)
SENAL_TARIFA = re.compile(r"tarifa|por\s+mil|x\s*1\.?000|‰", re.IGNORECASE)


def es_pagina_de_tarifas(texto: str) -> bool:
    """Filtro previo sin LLM: la página habla de tarifas y del ICA."""
    return bool(SENAL_TARIFA.search(texto)) and bool(ENCABEZADO_ICA.search(texto))


FILA_TABLA = re.compile(r"\b\d{3,4}\s+\d{1,2}(?:[.,]\d{1,2})?\s*$", re.MULTILINE)


def filas_de_tabla(texto: str) -> int:
    """Líneas que terminan en «código tarifa» (p. ej. «... 313 9.6»)."""
    return len(FILA_TABLA.findall(texto))


def seleccionar_paginas(paginas: list[Fragmento], minimo_filas: int = 5) -> list[int]:
    """Índices de las páginas a enviar al modelo.

    Entra la página que habla de tarifas del ICA y también la siguiente si continúa una tabla
    (tiene al menos ``minimo_filas`` filas «código tarifa»), aunque no repita el encabezado.
    """
    elegidas: list[int] = []
    for i, pagina in enumerate(paginas):
        continua = bool(elegidas) and elegidas[-1] == i - 1
        if es_pagina_de_tarifas(pagina.texto) or (
            continua and filas_de_tabla(pagina.texto) >= minimo_filas
        ):
            elegidas.append(i)
    return elegidas


def validar_tarifas(datos: dict) -> tuple[list[TarifaExtraida], list[dict]]:
    """Valida cada tarifa por separado; devuelve las válidas y las rechazadas con su motivo."""
    validas, rechazadas = [], []
    for item in datos.get("tarifas", []) if isinstance(datos, dict) else []:
        try:
            validas.append(TarifaExtraida.model_validate(item))
        except ValidationError as error:
            motivo = "; ".join(
                f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()
            )
            rechazadas.append({**item, "motivo_rechazo": motivo} if isinstance(item, dict) else {})
    return validas, rechazadas


class ExtractorTarifas:
    """Extrae tarifas página por página. ``cliente`` permite inyectar un doble en las pruebas."""

    def __init__(
        self,
        modelo: str = GROQ_MODEL,
        cliente=None,
        dir_cache: Path | None = DIR_CACHE,
        contexto_previo: int = 700,
    ):
        if cliente is None:
            clave = groq_api_key()
            if not clave:
                raise RuntimeError("Falta GROQ_API_KEY en .env o en los secretos de Streamlit.")
            from groq import Groq

            cliente = Groq(api_key=clave, max_retries=6)
        self.cliente = cliente
        self.modelo = modelo
        self.dir_cache = dir_cache
        self.contexto_previo = contexto_previo

    def _ruta_cache(self, documento: str, pagina: int) -> Path | None:
        if self.dir_cache is None:
            return None
        nombre = f"{documento}_p{pagina:03d}_{self.modelo.replace('/', '-')}_{HUELLA_PROMPT}.json"
        return self.dir_cache / nombre

    def _consultar(self, mensaje: str) -> dict:
        respuesta = self.cliente.chat.completions.create(
            model=self.modelo,
            temperature=0,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": PROMPT_SISTEMA},
                {"role": "user", "content": mensaje},
            ],
        )
        try:
            return json.loads(respuesta.choices[0].message.content or "{}")
        except json.JSONDecodeError:
            return {"tarifas": [], "error": "respuesta no es JSON"}

    def extraer_pagina(self, pagina: Fragmento, anterior: Fragmento | None) -> ResultadoPagina:
        ruta = self._ruta_cache(pagina.documento, pagina.pagina)
        if ruta is not None and ruta.exists():
            datos, desde_cache = json.loads(ruta.read_text(encoding="utf-8")), True
        else:
            contexto = anterior.texto[-self.contexto_previo :] if anterior else "(sin contexto)"
            mensaje = (
                f"CONTEXTO: final de la página anterior (no extraer de aquí)\n{contexto}\n\n"
                f"PÁGINA ACTUAL ({pagina.pagina})\n{pagina.texto}"
            )
            datos, desde_cache = self._consultar(mensaje), False
            if ruta is not None:
                ruta.parent.mkdir(parents=True, exist_ok=True)
                ruta.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
        validas, rechazadas = validar_tarifas(datos)
        return ResultadoPagina(pagina.pagina, validas, rechazadas, desde_cache)

    def extraer(self, paginas: Iterable[Fragmento]) -> tuple[pd.DataFrame, pd.DataFrame]:
        """Devuelve (tarifas extraídas, tarifas rechazadas por la validación)."""
        paginas = list(paginas)
        filas, rechazos = [], []
        for i in seleccionar_paginas(paginas):
            pagina = paginas[i]
            anterior = paginas[i - 1] if i > 0 else None
            resultado = self.extraer_pagina(pagina, anterior)
            base = {"documento": pagina.documento, "pagina": pagina.pagina}
            filas += [{**base, **t.model_dump()} for t in resultado.tarifas]
            rechazos += [{**base, **r} for r in resultado.rechazadas]
        tarifas = pd.DataFrame(filas)
        if not tarifas.empty:
            tarifas["modelo"] = self.modelo
            tarifas["huella_prompt"] = HUELLA_PROMPT
            tarifas["metodo_extraccion"] = "llm"
        return tarifas, pd.DataFrame(rechazos)


def numero_codigo(codigo) -> str | None:
    """Normaliza un código de actividad a sus dígitos (\"Cód. 101\" -> \"101\")."""
    if codigo is None or (isinstance(codigo, float) and pd.isna(codigo)):
        return None
    if isinstance(codigo, float) and codigo.is_integer():
        codigo = int(codigo)  # los CSV leen «313» como 313.0
    digitos = re.sub(r"\D", "", str(codigo))
    return digitos or None


def evaluar_contra_referencia(extraidas: pd.DataFrame, referencia: pd.DataFrame) -> pd.DataFrame:
    """Cruza las tarifas generales extraídas con una tabla de referencia por código.

    Resultado por código: ``correcta``, ``valor_distinto``, ``no_extraida`` o
    ``no_esta_en_referencia``. Si el modelo devuelve un código más de una vez con el mismo
    valor, cuenta una vez; si lo devuelve con valores distintos, se conservan todos.
    """
    ref = referencia.assign(codigo=referencia["codigo_actividad"].map(numero_codigo))
    gen = extraidas[extraidas["tipo_tarifa"].eq("general")] if len(extraidas) else extraidas
    if gen.empty:
        gen = pd.DataFrame(columns=["codigo", "tarifa_por_mil", "pagina", "descripcion_actividad"])
    else:
        gen = gen.assign(codigo=gen["codigo_actividad"].map(numero_codigo)).dropna(
            subset=["codigo"]
        )
        gen = gen.drop_duplicates(subset=["codigo", "tarifa_por_mil"])
    cruce = ref[["codigo", "sector", "descripcion_actividad", "tarifa_por_mil"]].merge(
        gen[["codigo", "tarifa_por_mil", "pagina"]].rename(
            columns={"tarifa_por_mil": "tarifa_extraida", "pagina": "pagina_extraida"}
        ),
        on="codigo",
        how="outer",
    )
    cruce["resultado"] = "correcta"
    cruce.loc[cruce["tarifa_extraida"].isna(), "resultado"] = "no_extraida"
    cruce.loc[cruce["tarifa_por_mil"].isna(), "resultado"] = "no_esta_en_referencia"
    distinto = (
        cruce["tarifa_extraida"].notna()
        & cruce["tarifa_por_mil"].notna()
        & (cruce["tarifa_extraida"] - cruce["tarifa_por_mil"]).abs().gt(1e-9)
    )
    cruce.loc[distinto, "resultado"] = "valor_distinto"
    return cruce.sort_values("codigo").reset_index(drop=True)


def resumen_evaluacion(cruce: pd.DataFrame) -> dict[str, float]:
    """Exhaustividad, precisión y exactitud del valor frente a la referencia."""
    en_ref = cruce["tarifa_por_mil"].notna()
    extraida = cruce["tarifa_extraida"].notna()
    codigos_ref = cruce.loc[en_ref, "codigo"].nunique()
    encontrados = cruce.loc[en_ref & extraida, "codigo"].nunique()
    correctos = cruce.loc[cruce["resultado"].eq("correcta"), "codigo"].nunique()
    extraidos = cruce.loc[extraida, "codigo"].nunique()
    return {
        "codigos_referencia": codigos_ref,
        "codigos_extraidos": extraidos,
        "codigos_encontrados": encontrados,
        "valores_correctos": correctos,
        "exhaustividad": encontrados / codigos_ref if codigos_ref else 0.0,
        "precision_codigos": encontrados / extraidos if extraidos else 0.0,
        "exactitud_valor": correctos / encontrados if encontrados else 0.0,
    }
