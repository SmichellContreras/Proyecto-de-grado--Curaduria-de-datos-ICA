# Diccionario de datos

> Archivo generado con `scripts/generar_diccionario.py` desde `src/ica/datos/esquema.py`. No editar a mano.


## `acuerdos.csv`

Normas municipales que fijan o modifican tarifas y reglas del ICA en Bucaramanga.

Llave: `id_norma`

| campo            | tipo   | requerido   | descripcion                                           | restricciones             |
|:-----------------|:-------|:------------|:------------------------------------------------------|:--------------------------|
| id_norma         | texto  | sí          | Identificador único de la norma, p. ej. ACU-2018-044. |                           |
| tipo_norma       | texto  | sí          | Tipo de acto administrativo.                          | valores: acuerdo, decreto |
| numero           | texto  | sí          | Número oficial de la norma.                           |                           |
| anio             | entero | sí          | Año de expedición.                                    | mín. 1983; máx. 2100      |
| fecha_expedicion | fecha  | no          | Fecha de expedición (AAAA-MM-DD).                     |                           |
| titulo           | texto  | sí          | Título o epígrafe de la norma.                        |                           |
| url_fuente       | texto  | no          | Enlace al documento oficial.                          |                           |



## `tarifas.csv`

Tarifas del ICA por actividad económica y periodo de vigencia.

Llave: `id_norma, codigo_actividad, vigencia_inicio`

| campo                 | tipo     | requerido   | descripcion                                                 | restricciones                                         |
|:----------------------|:---------|:------------|:------------------------------------------------------------|:------------------------------------------------------|
| id_norma              | texto    | sí          | Norma que establece la tarifa (ver tabla acuerdos).         |                                                       |
| codigo_actividad      | texto    | sí          | Código de la actividad económica (CIIU o código municipal). |                                                       |
| descripcion_actividad | texto    | sí          | Descripción de la actividad tal como aparece en la norma.   |                                                       |
| sector                | texto    | sí          | Agrupación de la actividad.                                 | valores: industrial, comercial, servicios, financiero |
| tarifa_por_mil        | decimal  | sí          | Tarifa expresada por mil sobre la base gravable.            | mín. 0; máx. 30                                       |
| vigencia_inicio       | entero   | sí          | Primer año gravable en que aplica la tarifa.                | mín. 1983; máx. 2100                                  |
| vigencia_fin          | entero   | no          | Último año gravable en que aplica; vacío si sigue vigente.  |                                                       |
| articulo              | texto    | no          | Artículo de la norma del que se extrae la tarifa.           |                                                       |
| metodo_extraccion     | texto    | sí          | Cómo se obtuvo el registro.                                 | valores: llm, manual                                  |
| validado              | booleano | sí          | Verificado manualmente contra el documento fuente.          |                                                       |



## `recaudo.csv`

Recaudo del ICA de Bucaramanga por periodo, concepto y fuente.

Llave: `fecha, concepto, fuente`

| campo               | tipo    | requerido   | descripcion                                                      | restricciones                       |
|:--------------------|:--------|:------------|:-----------------------------------------------------------------|:------------------------------------|
| fecha               | fecha   | sí          | Inicio del periodo reportado (AAAA-MM-01).                       |                                     |
| anio                | entero  | sí          | Año del periodo.                                                 | mín. 1990; máx. 2100                |
| periodicidad        | texto   | sí          | Granularidad del registro.                                       | valores: mensual, trimestral, anual |
| concepto            | texto   | sí          | Rubro de ingreso, p. ej. ICA vigencia actual, avisos y tableros. |                                     |
| fuente              | texto   | sí          | Origen de la cifra.                                              | valores: hacienda, chip             |
| valor_corriente_cop | decimal | sí          | Recaudo en pesos corrientes.                                     | mín. 0                              |
| valor_constante_cop | decimal | no          | Recaudo deflactado con IPC (base indicada en metadatos).         | mín. 0                              |

