# Diccionario de datos · conjunto normativo del ICA

## municipios.csv

Municipios incluidos en la matriz normativa, identificados con DIVIPOLA.

Unidad de observación: codigo_dane · 507 registros

| campo               | tipo   | requerido   | descripcion                                                   | restricciones   |
|:--------------------|:-------|:------------|:--------------------------------------------------------------|:----------------|
| codigo_dane         | texto  | sí          | Código DANE del municipio (5 dígitos, DIVIPOLA).              |                 |
| municipio           | texto  | sí          | Nombre oficial del municipio según DIVIPOLA.                  |                 |
| codigo_departamento | texto  | sí          | Código DANE del departamento (2 dígitos).                     |                 |
| departamento        | texto  | sí          | Nombre oficial del departamento según DIVIPOLA.               |                 |
| temas_registrados   | entero | sí          | Número de temas de la matriz en los que aparece el municipio. | mín. 1; máx. 13 |

## normas.csv

Norma municipal que regula el ICA en cada municipio, separada en sus partes.

Unidad de observación: codigo_dane · 507 registros

| campo                | tipo     | requerido   | descripcion                                                                   | restricciones                                    |
|:---------------------|:---------|:------------|:------------------------------------------------------------------------------|:-------------------------------------------------|
| codigo_dane          | texto    | sí          | Código DANE del municipio (5 dígitos, DIVIPOLA).                              |                                                  |
| tipo_norma           | texto    | no          | Tipo de acto administrativo; vacío si el texto original no lo indica.         | valores: Acuerdo, Decreto, Resolución, Ordenanza |
| numero_norma         | texto    | no          | Número de la norma sin ceros a la izquierda.                                  |                                                  |
| anio_norma           | entero   | no          | Año de expedición de la norma; si se mencionan varias, el de la más reciente. | mín. 1980; máx. 2029                             |
| anio_actualizacion   | entero   | no          | Año de la última actualización del estatuto según la matriz.                  | mín. 1983; máx. 2026                             |
| varias_normas        | booleano | sí          | Verdadero si el texto original menciona más de una norma.                     |                                                  |
| norma_texto_original | texto    | sí          | Texto de la norma tal como aparece en la matriz.                              |                                                  |

## disposiciones.csv

Regulación de cada elemento del tributo en la norma municipal.

Unidad de observación: codigo_dane. tema. elemento · 29.268 registros

| campo       | tipo   | requerido   | descripcion                                                                                | restricciones   |
|:------------|:-------|:------------|:-------------------------------------------------------------------------------------------|:----------------|
| codigo_dane | texto  | sí          | Código DANE del municipio (5 dígitos, DIVIPOLA).                                           |                 |
| tema        | texto  | sí          | Tema del tributo (una hoja de la matriz): principios, tarifas, exenciones_incentivos, etc. |                 |
| elemento    | texto  | sí          | Elemento del tributo dentro del tema, p. ej. Sujeto activo.                                |                 |
| presente    | texto  | no          | Si la norma regula el elemento.                                                            | valores: Sí, No |
| articulo    | texto  | no          | Artículo de la norma donde se regula.                                                      |                 |
| pagina      | texto  | no          | Página del documento donde se regula.                                                      |                 |
| definicion  | texto  | no          | Texto transcrito de la norma.                                                              |                 |

## variables.csv

Catálogo de características registradas por cada elemento del tributo.

Unidad de observación: id_variable · 623 registros

| campo          | tipo   | requerido   | descripcion                                                                                | restricciones         |
|:---------------|:-------|:------------|:-------------------------------------------------------------------------------------------|:----------------------|
| id_variable    | texto  | sí          | Identificador de la característica: prefijo del tema y número, p. ej. PRI-004.             |                       |
| tema           | texto  | sí          | Tema del tributo (una hoja de la matriz): principios, tarifas, exenciones_incentivos, etc. |                       |
| elemento       | texto  | sí          | Elemento del tributo dentro del tema, p. ej. Sujeto activo.                                |                       |
| caracteristica | texto  | sí          | Nombre de la característica como aparece en la matriz.                                     |                       |
| variable       | texto  | sí          | Nombre técnico de la característica dentro del tema.                                       |                       |
| tipo_valor     | texto  | sí          | Tipo del valor.                                                                            | valores: si_no, texto |

## caracteristicas.csv

Valor de cada característica por municipio (ver catálogo en variables.csv).

Unidad de observación: codigo_dane. id_variable · 253.101 registros

| campo       | tipo   | requerido   | descripcion                                                                    | restricciones   |
|:------------|:-------|:------------|:-------------------------------------------------------------------------------|:----------------|
| codigo_dane | texto  | sí          | Código DANE del municipio (5 dígitos, DIVIPOLA).                               |                 |
| id_variable | texto  | sí          | Identificador de la característica: prefijo del tema y número, p. ej. PRI-004. |                 |
| valor       | texto  | sí          | Valor: 'Sí'/'No' o texto libre, según tipo_valor.                              |                 |

## tarifas.csv

Tarifas del ICA por municipio y sección de la CIIU Rev. 4 A.C., por mil.

Unidad de observación: codigo_dane. seccion_ciiu · 9.633 registros

| campo                   | tipo     | requerido   | descripcion                                                                                                          | restricciones                                                    |
|:------------------------|:---------|:------------|:---------------------------------------------------------------------------------------------------------------------|:-----------------------------------------------------------------|
| codigo_dane             | texto    | sí          | Código DANE del municipio (5 dígitos, DIVIPOLA).                                                                     |                                                                  |
| seccion_ciiu            | texto    | sí          | Letra de la sección CIIU Rev. 4 A.C.                                                                                 | valores: A, B, C, D, E, F, G, H, I, J, K, L, M, N, O, P, Q, R, S |
| actividad_economica     | texto    | sí          | Nombre oficial de la sección CIIU.                                                                                   |                                                                  |
| tarifa_minima_por_mil   | decimal  | no          | Tarifa mínima de la sección, por mil.                                                                                | mín. 0                                                           |
| tarifa_maxima_por_mil   | decimal  | no          | Tarifa máxima de la sección, por mil.                                                                                | mín. 0                                                           |
| estado_tarifa           | texto    | sí          | con_tarifa: hay al menos un valor; no_sujeta: la matriz indica NG (no gravado); sin_dato: 0, vacío, NA, N/A, N o BG. | valores: con_tarifa, no_sujeta, sin_dato                         |
| valor_original_minimo   | texto    | no          | Valor original cuando no es una tarifa positiva (o lleva %).                                                         |                                                                  |
| valor_original_maximo   | texto    | no          | Valor original cuando no es una tarifa positiva (o lleva %).                                                         |                                                                  |
| fuera_rango_legal       | booleano | sí          | Algún valor está fuera de 2–15 por mil (Ley 14 de 1983 y sector financiero).                                         |                                                                  |
| minimo_mayor_que_maximo | booleano | sí          | La tarifa mínima supera a la máxima.                                                                                 |                                                                  |
