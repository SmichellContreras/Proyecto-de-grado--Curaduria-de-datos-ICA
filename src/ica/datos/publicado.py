"""Lectura del conjunto de datos publicado y cálculos que comparte la plataforma.

La plataforma solo lee ``data/processed``: el conjunto normativo (``normativo/``) y la
serie de recaudo de Bucaramanga (``recaudo/``). Este módulo no depende de Streamlit para
poder probarse; la caché vive en ``app/components/estado.py``.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from ica.config import DIR_PROCESSED, DIR_REPORTES

DIR_NORMATIVO = DIR_PROCESSED / "normativo"
DIR_RECAUDO = DIR_PROCESSED / "recaudo"
RUTA_CONTRASTE = DIR_REPORTES / "fase2" / "contraste_informes_hacienda.csv"

CODIGO_BUCARAMANGA = 68001
ANIO_CAMBIO_REGIMEN = 2021  # Acuerdo 033 de 2020: retención y autorretención del ICA

TEMAS = {
    "elementos_tributo": "Elementos del tributo",
    "tarifas": "Tarifas",
    "actividades_no_sujetas": "Actividades no sujetas",
    "deducciones_exclusiones": "Deducciones y exclusiones",
    "exenciones_incentivos": "Exenciones e incentivos",
    "territorialidad": "Territorialidad",
    "sector_financiero": "Sector financiero",
    "avisos_tableros": "Avisos y tableros",
    "sobretasa_bomberil": "Sobretasa bomberil",
    "regimen_simple": "Régimen SIMPLE",
    "regimen_preferencial": "Régimen preferencial",
    "economia_digital": "Economía digital",
    "principios": "Principios",
}

# Descripción de cada archivo publicado, en el orden en que se ofrece para descarga.
ARCHIVOS = {
    "normativo/municipios.csv": "Municipios incluidos, con código DIVIPOLA",
    "normativo/normas.csv": "Norma que regula el ICA en cada municipio",
    "normativo/tarifas.csv": "Tarifas mínima y máxima por sección CIIU y municipio",
    "normativo/disposiciones.csv": "Elementos de la norma por tema, con artículo y página",
    "normativo/variables.csv": "Catálogo de características normativas",
    "normativo/caracteristicas.csv": "Valor de cada característica por municipio",
    "normativo/cambios_curaduria.csv": "Cambios celda a celda frente a la matriz original",
    "normativo/bitacora_curaduria.csv": "Pasos de la curaduría y registros afectados",
    "recaudo/recaudo_ica_mensual.csv": "Recaudo mensual del ICA de Bucaramanga, 2010-2026",
    "recaudo/recaudo_ica_anual.csv": "Recaudo anual, presupuesto y ejecución",
    "recaudo/reportes_ejecucion_ingresos.csv": "Reportes oficiales leídos y sus cifras",
}


@dataclass
class Normativo:
    municipios: pd.DataFrame
    normas: pd.DataFrame
    tarifas: pd.DataFrame
    disposiciones: pd.DataFrame
    variables: pd.DataFrame
    caracteristicas: pd.DataFrame
    diccionario: pd.DataFrame
    bitacora: pd.DataFrame
    cambios: pd.DataFrame

    @property
    def disponible(self) -> bool:
        return not self.municipios.empty


@dataclass
class Recaudo:
    mensual: pd.DataFrame
    anual: pd.DataFrame
    reportes: pd.DataFrame
    contraste: pd.DataFrame

    @property
    def disponible(self) -> bool:
        return not self.mensual.empty


def _leer(ruta: Path, **kwargs) -> pd.DataFrame:
    return pd.read_csv(ruta, **kwargs) if ruta.exists() else pd.DataFrame()


def cargar_normativo(directorio: Path = DIR_NORMATIVO) -> Normativo:
    texto = {"articulo": "string", "pagina": "string", "valor": "string"}
    return Normativo(
        municipios=_leer(directorio / "municipios.csv"),
        normas=_leer(directorio / "normas.csv"),
        tarifas=_leer(directorio / "tarifas.csv"),
        disposiciones=_leer(directorio / "disposiciones.csv", dtype=texto),
        variables=_leer(directorio / "variables.csv"),
        caracteristicas=_leer(directorio / "caracteristicas.csv", dtype=texto),
        diccionario=_leer(directorio / "diccionario_datos.csv"),
        bitacora=_leer(directorio / "bitacora_curaduria.csv"),
        cambios=_leer(directorio / "cambios_curaduria.csv"),
    )


def cargar_recaudo(directorio: Path = DIR_RECAUDO, contraste: Path = RUTA_CONTRASTE) -> Recaudo:
    mensual = _leer(directorio / "recaudo_ica_mensual.csv")
    if not mensual.empty:
        mensual["fecha"] = pd.to_datetime(mensual["periodo"] + "-01")
    return Recaudo(
        mensual=mensual,
        anual=_leer(directorio / "recaudo_ica_anual.csv"),
        reportes=_leer(directorio / "reportes_ejecucion_ingresos.csv"),
        contraste=_leer(contraste),
    )


def regimen(anio: int | pd.Series) -> str | pd.Series:
    """Etiqueta del régimen de pago: antes o después de la retención del ICA (2021)."""
    antes, despues = "2010-2020: declaración anual", "2021 en adelante: retención"
    if isinstance(anio, pd.Series):
        return anio.lt(ANIO_CAMBIO_REGIMEN).map({True: antes, False: despues})
    return antes if anio < ANIO_CAMBIO_REGIMEN else despues


def participacion_mensual(mensual: pd.DataFrame) -> pd.DataFrame:
    """Participación de cada mes en el recaudo de su año, promediada por régimen.

    Solo usa años con los doce meses disponibles, para que la participación sume 100 %.
    """
    datos = mensual.dropna(subset=["recaudo_mes"])
    completos = datos.groupby("anio")["mes"].nunique().loc[lambda s: s.eq(12)].index
    datos = datos[datos["anio"].isin(completos)].copy()
    datos["participacion"] = datos["recaudo_mes"] / datos.groupby("anio")["recaudo_mes"].transform(
        "sum"
    )
    datos["regimen"] = regimen(datos["anio"])
    salida = datos.groupby(["regimen", "mes"], as_index=False).agg(
        participacion=("participacion", "mean"), anios=("anio", "nunique")
    )
    return salida


def tarifas_comparadas(
    tarifas: pd.DataFrame, municipios: pd.DataFrame, codigo_dane: int
) -> pd.DataFrame:
    """Tarifas de un municipio frente a la mediana de su departamento y del conjunto.

    La comparación usa la tarifa máxima por sección CIIU, solo de registros con tarifa.
    """
    con_tarifa = tarifas[tarifas["estado_tarifa"].eq("con_tarifa")].merge(
        municipios[["codigo_dane", "codigo_departamento"]], on="codigo_dane"
    )
    depto = municipios.loc[municipios["codigo_dane"].eq(codigo_dane), "codigo_departamento"]
    if depto.empty:
        return pd.DataFrame()
    nacional = con_tarifa.groupby("seccion_ciiu")["tarifa_maxima_por_mil"].median()
    departamental = (
        con_tarifa[con_tarifa["codigo_departamento"].eq(depto.iat[0])]
        .groupby("seccion_ciiu")["tarifa_maxima_por_mil"]
        .median()
    )
    propio = tarifas[tarifas["codigo_dane"].eq(codigo_dane)].set_index("seccion_ciiu")
    salida = propio[
        ["actividad_economica", "tarifa_minima_por_mil", "tarifa_maxima_por_mil", "estado_tarifa"]
    ].copy()
    salida["mediana_departamento"] = departamental.reindex(salida.index)
    salida["mediana_conjunto"] = nacional.reindex(salida.index)
    return salida.reset_index()


def presencia_por_tema(disposiciones: pd.DataFrame, codigo_dane: int) -> pd.DataFrame:
    """Cuántos elementos de cada tema contempla la norma del municipio."""
    propio = disposiciones[disposiciones["codigo_dane"].eq(codigo_dane)]
    salida = propio.groupby("tema").agg(
        elementos=("elemento", "size"),
        contemplados=("presente", lambda s: s.eq("Sí").sum()),
    )
    salida["tema_nombre"] = salida.index.map(lambda t: TEMAS.get(t, t))
    return salida.reset_index().sort_values("tema_nombre")


def catalogo_archivos(directorio: Path = DIR_PROCESSED) -> pd.DataFrame:
    """Archivos publicados, con número de registros y tamaño."""
    filas = []
    for relativo, descripcion in ARCHIVOS.items():
        ruta = directorio / relativo
        if not ruta.exists():
            continue
        # Se cuenta con pandas: algunos textos normativos ocupan varias líneas.
        registros = len(pd.read_csv(ruta, usecols=[0]))
        filas.append(
            {
                "archivo": relativo,
                "descripcion": descripcion,
                "registros": registros,
                "tamano_kb": round(ruta.stat().st_size / 1024),
                "ruta": ruta,
            }
        )
    return pd.DataFrame(filas)


def cargar_reportes_calidad(directorio: Path = DIR_REPORTES) -> dict[str, pd.DataFrame]:
    """Diagnóstico de la matriz original (fase 1) y validaciones del conjunto curado (fase 2)."""
    return {
        "hallazgos": _leer(directorio / "fase1" / "hallazgos_calidad.csv"),
        "verificacion": _leer(directorio / "fase2" / "comparacion_verificada.csv"),
        "esquema": _leer(directorio / "fase2" / "validacion_esquema.csv"),
    }


def cargar_experimento(directorio: Path = DIR_REPORTES / "fase4") -> dict[str, pd.DataFrame]:
    """Resultados del experimento de pronóstico con datos crudos y curados (OE4)."""
    datos = {
        nombre: _leer(directorio / f"{nombre}.csv")
        for nombre in ("series_cruda_curada", "pronosticos", "metricas", "efecto_curaduria")
    }
    if not datos["pronosticos"].empty:
        datos["pronosticos"]["fecha"] = pd.to_datetime(datos["pronosticos"]["fecha"])
    if not datos["series_cruda_curada"].empty:
        periodo = pd.PeriodIndex(datos["series_cruda_curada"]["periodo"], freq="M")
        datos["series_cruda_curada"]["fecha"] = periodo.to_timestamp()
    return datos
