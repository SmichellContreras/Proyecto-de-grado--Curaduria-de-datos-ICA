# ICA Bucaramanga · Datos abiertos y predicción del recaudo

Curaduría y publicación de datos abiertos sobre el Impuesto de Industria y Comercio (ICA) en el
municipio de Bucaramanga, con una plataforma web de consulta y un experimento que mide el efecto
de la calidad de los datos en el desempeño de modelos de *machine learning* para predecir el recaudo.

Trabajo de grado — Tecnología en Desarrollo de Sistemas Informáticos, Unidades Tecnológicas de
Santander (UTS). Grupo de Investigación en Ingeniería del Software (GRIIS). Propuesta 65-2026-188.

**Plataforma en línea:** [ica-en-cifras.streamlit.app](https://ica-en-cifras.streamlit.app)
(Streamlit Community Cloud, rama `main`).

**Pregunta de investigación.** ¿En qué medida la curaduría y estandarización de los datos del ICA
influyen en el desempeño de modelos de *machine learning* para predecir su recaudo en Bucaramanga?

## Componentes

| Objetivo | Componente | Ubicación |
|---|---|---|
| OE1 · Caracterizar las fuentes | Inventario de fuentes y diagnóstico de calidad (Wang y Strong, 1996) | `notebooks/01–02`, `src/ica/curaduria/calidad.py` |
| OE2 · Conjunto de datos abierto | Extracción asistida por LLM, limpieza, estandarización *tidy*, diccionario | `src/ica/extraccion`, `src/ica/curaduria`, `data/processed` |
| OE3 · Plataforma web | Aplicación Streamlit: consulta, visualización, descarga y asistente RAG | `app/`, `src/ica/asistente` |
| OE4 · Experimento predictivo | Mismos modelos sobre datos crudos y curados, validación temporal, MAE/RMSE/MAPE y prueba de Diebold-Mariano | `src/ica/modelado`, `scripts/ejecutar_experimento.py` |

## Estructura del repositorio

```
├── app/                     Plataforma Streamlit
│   ├── main.py              Punto de entrada y navegación
│   ├── views/               Una vista por módulo (panorama, consulta, análisis, calidad, modelos, asistente)
│   ├── components/          Componentes de interfaz, plantilla de gráficos y acceso a datos con caché
│   └── assets/estilo.css    Sistema visual
├── src/ica/                 Lógica del proyecto (importable, probada)
│   ├── datos/               Esquema estandarizado y carga del conjunto
│   ├── extraccion/          Lectura de acuerdos y extracción de tarifas con LLM (Groq)
│   ├── curaduria/           Limpieza con trazabilidad e indicadores de calidad
│   ├── modelado/            Modelos, métricas y protocolo de validación temporal
│   └── asistente/           Recuperación (TF-IDF) y generación con LLM
├── data/
│   ├── raw/                 Insumos originales tal como se reciben (no se versionan)
│   ├── interim/             Resultados intermedios (extracciones, índice RAG)
│   ├── processed/           Conjunto de datos abierto publicado
├── notebooks/               Análisis exploratorio y evidencias por fase
├── scripts/                 Tareas ejecutables del pipeline
├── reports/                 Métricas y figuras para el documento final
└── tests/                   Pruebas unitarias
```

## Puesta en marcha

Requiere Python 3.11 o superior.

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows  (source .venv/bin/activate en Linux/macOS)
pip install -r requirements-dev.txt
copy .env.example .env            # y completar GROQ_API_KEY
```

```bash
streamlit run app/main.py                 # plataforma en http://localhost:8501
pytest                                    # pruebas
```

### Fase 1 · Caracterización y diagnóstico de fuentes

Las fuentes originales no se versionan. Se ubican así antes de ejecutar:

| Ruta | Contenido |
|---|---|
| `data/raw/matrices/matriz_ica_con_errores.xlsx` | Matriz normativa del macroproyecto DIE-PI-001-126 |
| `data/raw/matrices/matriz_ica_curada_verificada.xlsx` | Muestra verificada (hoja Principios, 22 municipios) |
| `data/raw/acuerdos/*.pdf` | Acuerdos y decretos municipales (`<DANE>_<TIPO>-<n>_<año>.pdf`) |

```bash
python scripts/descargar_referencias.py   # DIVIPOLA (DANE) desde datos.gov.co
python scripts/diagnosticar_fuentes.py    # inventario, reglas de calidad y comparación → reports/fase1
```

Los resultados se analizan en `notebooks/01_inventario_fuentes.ipynb` y
`notebooks/02_diagnostico_calidad.ipynb`; las figuras quedan en `reports/figuras/`.

### Fase 2 · Curaduría del conjunto normativo

```bash
python scripts/curar_matriz.py            # conjunto tidy → data/processed/normativo
```

Publica seis tablas (`municipios`, `normas`, `disposiciones`, `variables`, `caracteristicas`,
`tarifas`), su diccionario de datos, la bitácora de curaduría y la tabla de cambios registro a
registro. Las reglas aplicadas y sus resultados se explican en
`notebooks/03_curaduria_matriz.ipynb`.

### Fase 2 · Serie del recaudo del ICA de Bucaramanga

```bash
python scripts/descargar_fuentes_bucaramanga.py   # reportes oficiales → data/raw/bucaramanga
python scripts/construir_serie_recaudo.py         # serie mensual → data/processed/recaudo
```

La serie sale de la ejecución presupuestal de ingresos que publica la Alcaldía de Bucaramanga
(184 reportes mensuales, 2010-2026) y se contrasta con los informes de gestión de la Secretaría de
Hacienda. Cada dato indica el reporte del que proviene y cómo se obtuvo. El análisis está en
`notebooks/04_serie_recaudo_bucaramanga.ipynb`.

> Política de fuentes: solo se usan datos oficiales, descargados del sitio de la entidad que los
> emite. Cada fuente queda registrada en `data/raw/procedencia.csv`.

### Fase 2 · Extracción de tarifas con Groq

```bash
python scripts/extraer_tarifas_llm.py   # requiere GROQ_API_KEY en .env
```

Extrae con un modelo de lenguaje (`openai/gpt-oss-120b` en Groq) las tarifas del ICA del Decreto
0040 de 2022 de Bucaramanga, valida cada tarifa y compara el resultado con la tabla oficial
transcrita de los Acuerdos 033 de 2020 y 031 de 2021
(`data/external/referencias/tarifas_ica_bucaramanga_vigentes.csv`). Resultado: 50 de 51 tarifas
correctas; la restante tiene un error de lectura en el PDF («96» por 9,6) que la validación
detiene. El análisis está en `notebooks/05_extraccion_llm_tarifas.ipynb`. Las respuestas del
modelo se guardan en `data/interim/extraccion_llm` para no repetir llamadas.

### Fase 3 · Plataforma de consulta

`streamlit run app/main.py` abre la plataforma, que lee solo el conjunto publicado en
`data/processed` (sin datos de demostración):

| Sección | Página | Contenido |
|---|---|---|
| Explorar | Panorama | Indicadores principales, recaudo anual y cobertura del conjunto normativo |
| Explorar | Consulta por municipio | Norma vigente, tarifas frente a las medianas del departamento y del conjunto, disposiciones con artículo y página, descargas |
| Explorar | Tarifas comparadas | Distribución de la tarifa de una sección CIIU entre municipios y departamentos |
| Explorar | Recaudo de Bucaramanga | Serie mensual, estacionalidad antes y después de 2021, resumen anual y contraste con Hacienda |
| Analizar | Predicción del recaudo | Resultados del experimento de la fase 4: error de cada modelo con datos crudos y curados, meses distintos y pronósticos |
| Analizar | Calidad y curaduría | Hallazgos de la matriz de origen, pasos de curaduría y registro de cambios |
| Consultar | Asistente normativo | Consultas en lenguaje natural sobre las normas (requiere `GROQ_API_KEY`) |
| Consultar | Descargas y diccionario | Archivos CSV del conjunto y descripción de cada campo |

Identidad visual: Newsreader (títulos y cifras), IBM Plex Sans (texto) e IBM Plex Mono (etiquetas y
fuentes), definidas en `.streamlit/config.toml` y `app/assets/estilo.css`. La paleta de los gráficos
(azul, terracota y verde) está validada para daltonismo sobre el fondo de la plataforma.

### Fase 3 · Asistente normativo (LLM + RAG)

```bash
python scripts/construir_indice_asistente.py --actualizar-corpus   # texto de las normas, índice y evaluación
```

El asistente responde preguntas sobre la norma del ICA de un municipio a partir de fragmentos
de su texto:

1. **Corpus.** Las normas con texto de la carpeta compartida (155 documentos de 137 municipios)
   y el Decreto 0040 de 2022 de Bucaramanga, en fragmentos de 1.500 caracteres. Cada fragmento
   conserva el título del capítulo al que pertenece, aunque esté en otra página. Los PDF
   escaneados, que no tienen texto, quedan fuera. Se publica como
   `normativo/texto_normas.parquet`, sin correos, teléfonos ni números de cédula.
2. **Recuperación.** TF-IDF sobre raíces de palabras y pares de raíces, filtrado por municipio:
   nunca se mezclan normas de dos municipios. A los mejores resultados se suma el fragmento
   siguiente del mismo documento, porque un artículo suele continuar en la página siguiente.
3. **Generación.** `openai/gpt-oss-120b` en Groq responde solo con esos fragmentos y cita norma
   y página; si no encuentra la respuesta, lo dice. Solo se envía al modelo texto de normas
   públicas.
4. **Verificación.** Cada cita de la respuesta se contrasta con los fragmentos consultados; las
   que no corresponden se señalan al usuario.

La evaluación con 8 preguntas de control sobre Bucaramanga, con respuesta conocida, queda en
`reports/fase3/evaluacion_asistente.csv`: con la versión actual del asistente las 8 respuestas
son correctas, todas con la página correcta entre los fragmentos y ninguna cita sin respaldo.
Una de las preguntas no tiene respuesta en la norma y el asistente lo indica. Cada fila registra
la versión del asistente que la produjo. El índice de búsqueda no se versiona: la plataforma
lo construye desde `texto_normas.parquet` la primera vez que se abre el asistente (unos 40 s) y
en local lo guarda en `data/interim/asistente`. El plan gratuito de Groq admite 200.000 tokens
diarios, unas 40 consultas.

### Fase 4 · Experimento: datos crudos frente a curados

```bash
python scripts/ejecutar_experimento.py   # unos 20 minutos → reports/fase4
```

Compara el error de pronóstico a un mes del recaudo mensual del ICA de Bucaramanga cuando los
mismos modelos se entrenan con dos versiones de la serie:

- **Curada**: la serie verificada de la fase 2.
- **Cruda**: la lectura directa de los reportes publicados. El periodo sale del nombre del
  archivo y el valor de la columna «recaudo del mes», sin transcribir los PDF escaneados ni
  deducir meses faltantes; los huecos se interpolan. Difiere de la curada en 9 de 165 meses.

Modelos: ingenuo estacional, ETS, SARIMA, regresión Ridge, Random Forest y XGBoost. SARIMA y
los de machine learning usan el logaritmo y un indicador del cambio de régimen de 2021.
Validación con origen móvil de enero de 2016 a septiembre de 2026 (129 meses); ambas versiones
se califican contra la serie curada y se comparan con la prueba de Diebold-Mariano.

| Modelo | MAPE crudo | MAPE curado | Reducción |
|---|---:|---:|---:|
| Ingenuo estacional | 23,6 % | 21,1 % | 11 % |
| ETS (Holt-Winters) | 31,1 % | 24,3 % | 22 % * |
| SARIMA | 25,4 % | 20,4 % | 19 % |
| Regresión Ridge | 27,8 % | 24,6 % | 12 % |
| Random Forest | 19,5 % | 17,5 % | 10 % |
| XGBoost | 24,3 % | 15,7 % | 35 % * |

\* Significativa al 5 % (Diebold-Mariano con ajuste de Holm). La mejora se concentra en los
años siguientes a cada error de la serie cruda, porque los modelos trasladan un pico estacional
mal registrado a los pronósticos posteriores. El análisis está en
`notebooks/06_experimento_crudo_vs_curado.ipynb`.

## Actualización de los datos

Cada parte del conjunto se regenera con su script; los PDF y reportes originales quedan en
`data/raw` (local) y en el repositorio solo se publica lo que está en `data/processed`. El trabajo se
hace en la rama `dev`; la plataforma publicada en Streamlit Community Cloud
([ica-en-cifras.streamlit.app](https://ica-en-cifras.streamlit.app)) sigue la rama `main`,
de modo que al llevar los cambios a `main` se vuelve a desplegar sola y reconstruye el índice del
asistente si cambió el texto de las normas. La clave de Groq se guarda en los *Secrets* de la
aplicación en Streamlit Cloud (`GROQ_API_KEY = "..."`), nunca en el repositorio.

| Qué cambió | Pasos |
|---|---|
| **Nuevo mes de recaudo** de Bucaramanga | `descargar_fuentes_bucaramanga.py` (descarga solo los reportes nuevos) → `construir_serie_recaudo.py` → revisar `reports/fase2` → `ejecutar_experimento.py` si se quiere reentrenar los modelos |
| **Nueva norma** o reforma de un municipio | Guardar el PDF en `data/raw/acuerdos` como `<DANE>_<TIPO>-<n>_<año>.pdf` → `diagnosticar_fuentes.py` (inventario; detecta si es escaneado) → `construir_indice_asistente.py --actualizar-corpus` |
| **Nueva versión de la matriz** normativa | Reemplazar el archivo en `data/raw/matrices` → `curar_matriz.py` (valida el esquema y regenera el diccionario) → revisar la bitácora y la tabla de cambios |
| **Tarifas de Bucaramanga** por un nuevo acuerdo | Actualizar `data/external/referencias/tarifas_ica_bucaramanga_vigentes.csv` con el acuerdo oficial → `extraer_tarifas_llm.py` |

Después de cualquier actualización:

```bash
pytest                                     # incluye la coherencia del conjunto publicado
git add data/processed reports && git commit -m "datos: actualización <periodo>"
git push origin dev                        # respaldo en la rama de trabajo
git push origin dev:main                   # Streamlit Cloud publica la nueva versión
```

Una norma escaneada (sin capa de texto) queda en el inventario pero no en el asistente hasta
que se le aplique OCR.

## Seguridad y privacidad

- **Secretos.** La clave de Groq vive en `.env` (local) o en los *Secrets* de Streamlit Cloud;
  ambos están fuera del repositorio. `tests/test_seguridad.py` falla si se versiona un `.env`, un
  `secrets.toml` o una clave con forma de clave de Groq.
- **Datos personales.** El conjunto no contiene datos de contribuyentes. Los correos, teléfonos y
  números de cédula que aparecen en encabezados y pies de las normas se reemplazan por
  `[correo]`, `[teléfono]` y `[documento]` antes de publicar (`src/ica/datos/anonimizacion.py`),
  tanto en el texto de las normas como en las disposiciones de la matriz; las pruebas lo verifican.
- **Asistente.** Al modelo solo se envían la pregunta (máximo 400 caracteres), las últimas cuatro
  intervenciones y fragmentos de normas públicas. Para que la cuota gratuita de Groq no la agote
  un solo visitante hay un máximo de 15 preguntas por visita y 20 por hora en toda la plataforma,
  un tiempo límite de 60 s por llamada y un tope de 4.096 tokens por respuesta. Los errores se
  muestran sin detalles de la cuenta.
- **Plataforma.** El HTML que se arma con datos se escapa; la versión publicada no muestra trazas
  de error (`client.showErrorDetails = "none"`) y mantiene la protección XSRF de Streamlit.
- **Dependencias.** `pip-audit` sin vulnerabilidades conocidas en las librerías de ejecución
  (diciembre de 2026).

## Conjunto de datos

| Archivo | Unidad de observación |
|---|---|
| `normativo/municipios.csv` | Municipio (código DIVIPOLA) |
| `normativo/normas.csv` | Norma que regula el ICA en el municipio |
| `normativo/tarifas.csv` | Municipio × sección CIIU |
| `normativo/disposiciones.csv` | Municipio × tema × elemento de la norma |
| `normativo/caracteristicas.csv` | Municipio × característica normativa |
| `recaudo/recaudo_ica_mensual.csv` | Mes (Bucaramanga) |
| `recaudo/recaudo_ica_anual.csv` | Año (Bucaramanga) |
| `normativo/texto_normas.parquet` | Fragmento del texto de una norma (página y capítulo), para el asistente |

Cada carpeta incluye su diccionario de datos (`diccionario_datos.md`).

## Autores

Juan Esteban Hernández Esparza · Smichell Steve Contreras Ortiz
Directora: Yuli Andrea Álvarez Pizarro · Codirectora: Sandra Milena López Ortiz

## Licencia

Código bajo licencia MIT. Conjunto de datos bajo CC BY 4.0.
