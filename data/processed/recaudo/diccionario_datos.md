# Recaudo del impuesto de industria y comercio (ICA) · Bucaramanga

Fuente: Alcaldía de Bucaramanga, Secretaría de Hacienda, ejecución presupuestal de ingresos
(<https://www.bucaramanga.gov.co/transparencia/ejecucion-presupuestal/>). Cifras en pesos
corrientes. ICA = vigencia actual + vigencias anteriores (rubros 1112003 y 11120031 hasta 2018;
TI.A.1.5 en 2019-2020; 1.1.01.02.200 desde 2021). No incluye avisos y tableros, sobretasa
bomberil ni sanciones e intereses.

## recaudo_ica_mensual.csv

| Campo | Descripción |
|---|---|
| periodo | Año-mes (AAAA-MM) |
| anio, mes | Año y mes |
| recaudo_mes | Recaudo del mes, en pesos |
| recaudo_acumulado | Recaudo acumulado del año al cierre del mes |
| presupuesto_inicial, presupuesto_definitivo | Presupuesto del ICA para el año, según el reporte |
| acumulado_vigencias_anteriores | Parte del acumulado que corresponde a impuesto de años anteriores (cartera) |
| estado | Cómo se obtuvo `recaudo_mes`: `acumulado de enero`, `diferencia de acumulados`, `derivado del reporte siguiente` (acumulado(m+1) − mes(m+1)), `columna mes del reporte` o `sin dato` |
| origen_acumulado | `reporte del mes` o `derivado del reporte siguiente` |
| recaudo_mes_reportado | Columna «mes» del reporte, cuando existe (control) |
| diferencia_vs_columna_mes | `recaudo_mes` − `recaudo_mes_reportado` |
| archivo | Reporte oficial del que sale la cifra |
| formato | xlsx, xls o pdf |
| rubros_usados | Códigos presupuestales sumados |
| nota | Observaciones de lectura |

## recaudo_ica_anual.csv

| Campo | Descripción |
|---|---|
| anio | Año |
| recaudo_anual | Acumulado a diciembre |
| presupuesto_definitivo | Presupuesto definitivo a diciembre |
| vigencias_anteriores | Recaudo del año por impuesto de años anteriores (cartera) |
| vigencia_actual | recaudo_anual − vigencias_anteriores |
| ejecucion | recaudo_anual / presupuesto_definitivo |
| meses_con_dato | Meses con `recaudo_mes` disponible (de 12) |
| variacion_anual | Cambio porcentual frente al año anterior |
