# Medición de latencia del chat y los reportes DBISAM

| Campo | Detalle |
|---|---|
| **Proyecto** | Sistema Web de Gestión de Inventario con Inteligencia Artificial |
| **Empresa** | FERRE-INVERSIONES PEREZ C.A. |
| **Fase** | Fase 2: conexión con el Sistema de Ventas |
| **Alcance** | Latencia del chat DBISAM, del reporte de estadísticas de ventas y de las exportaciones XLSX |
| **Fecha** | 2026-12-02 |
| **Estado** | Medición ejecutada; permisos y trazabilidad verificados; queda pendiente el Acta de la Fase 2 |

> Este documento registra la medición de latencia que faltaba para cerrar la
> tarea «Probar permisos, latencia y trazabilidad de los reportes». No sustituye
> el Acta de la Fase 2. Las cifras describen la copia DBISAM validada, que tiene
> la misma estructura que la base real; no son cifras contables oficiales.

## 1. Qué se midió

1. La primera respuesta del chat después de arrancar, con la caché de catálogo
   vacía.
2. Cinco consultas de inventario del chat: stock total, stock por producto,
   resumen, agotados y ranking de mayores existencias.
3. Cuatro consultas de ventas del chat: hoy, ayer, producto más vendido de la
   última semana y ranking del mes pasado.
4. El reporte completo de estadísticas de ventas para el año 2026, con
   `incluir_productos=True`, que es el mismo cálculo que usa
   `/estadisticas-ventas`.
5. Dos exportaciones XLSX: catálogo completo y ranking de más vendidos.

La medición se hace en el proceso Python del proyecto, sin escribir en la copia
DBISAM y sin conectarse a PostgreSQL. El chat real agrega el guardado de los dos
mensajes y la bitácora; el reporte real agrega la autorización por capacidad.
Esos costos no forman parte de las tablas siguientes.

## 2. Entorno y muestra

| Dato | Valor |
|---|---|
| Fecha y hora | 2026-12-02 11:33:20, hora local |
| Sistema | Windows 10 Pro 10.0.19045 |
| Procesador | Intel64 Family 6 Model 94, 4 núcleos |
| Python | 3.15.2 |
| Copia DBISAM | `C:\Users\Usuario\Documents\a2 actual\a2_FIPCA_SE\Empre001\Data` |
| Productos en el catálogo | 7.795 |
| Rango del reporte | 2026-01-01 a 2026-12-31 |
| Ventas válidas en el rango | 30.503 |

| Archivo DBISAM | Tamaño |
|---|---:|
| `Sinventario.dat` | 9,3 MB |
| `SinvDep.dat` | 2,1 MB |
| `Scategoria.dat` | 0,1 MB |
| `SOperacionInv.dat` | 142,6 MB |
| `SDetalleVenta.dat` | 97,3 MB |
| `Anulaciones/SOperacionInv.dat` | 6,9 MB |

Las consultas de ventas leen aproximadamente 240 MB entre operaciones y
detalles. El catálogo y las existencias suman alrededor de 11,5 MB.

## 3. Método

- La copia se lee en modo solo lectura; no se crea ni se modifica ningún archivo.
- Cada consulta tiene una ejecución de calentamiento antes de las repeticiones
  medidas. La primera respuesta se mide aparte, con la caché vacía, para
  representar el arranque de la API.
- Se usan 10 repeticiones para inventario y 3 para ventas, reporte y
  exportaciones, porque estas últimas releen los archivos grandes.
- Los percentiles se calculan por interpolación lineal sobre los tiempos en
  milisegundos.
- El medidor está en `tests/medir_chat_dbisam.py` y no necesita Docker ni
  PostgreSQL.

## 4. Resultados

### 4.1 Primera respuesta del chat

| Escenario | N | Min | p50 | p95 | Máx |
|---|---:|---:|---:|---:|---:|
| Primera consulta tras arrancar | 1 | 117,61 | 117,61 | 117,61 | 117,61 |

Incluye la lectura de `Sinventario`, `SinvDep` y `Scategoria`, la detección del
intent y la redacción de la respuesta.

### 4.2 Consultas de inventario del chat

| Consulta | N | Min | p50 | p95 | p99 | Máx |
|---|---:|---:|---:|---:|---:|---:|
| ¿Cuánto stock total está registrado? | 10 | 0,68 | 0,70 | 1,11 | 1,26 | 1,29 |
| ¿Cuánto stock queda del GCTB-06? | 10 | 445,13 | 519,43 | 614,49 | 671,07 | 685,22 |
| Dame un resumen del inventario | 10 | 0,60 | 0,63 | 0,80 | 0,89 | 0,91 |
| Lista los productos agotados | 10 | 1,16 | 1,20 | 1,45 | 1,52 | 1,53 |
| Lista los 5 productos con más existencias | 10 | 4,21 | 5,18 | 6,06 | 6,16 | 6,18 |

Tiempos en milisegundos.

### 4.3 Consultas de ventas del chat

| Consulta | N | Min | p50 | p95 | p99 | Máx |
|---|---:|---:|---:|---:|---:|---:|
| ¿Cuánto se vendió hoy? | 3 | 2.835,76 | 3.079,80 | 3.607,14 | 3.654,01 | 3.665,73 |
| ¿Cuánto se vendió ayer? | 3 | 2.112,00 | 2.173,33 | 2.252,77 | 2.259,83 | 2.261,59 |
| ¿Cuál fue el producto más vendido la última semana? | 3 | 2.004,05 | 2.075,68 | 2.141,52 | 2.147,38 | 2.148,84 |
| Dame los 5 productos más vendidos del mes pasado | 3 | 1.509,72 | 1.551,00 | 1.689,35 | 1.701,65 | 1.704,72 |

Tiempos en milisegundos.

### 4.4 Reporte de estadísticas de ventas

| Consulta | N | Min | p50 | p95 | p99 | Máx |
|---|---:|---:|---:|---:|---:|---:|
| `obtener_estadisticas(2026-01-01, 2026-12-31, incluir_productos=True)` | 3 | 1.475,35 | 1.662,28 | 1.966,61 | 1.993,66 | 2.000,42 |

Tiempos en milisegundos.

### 4.5 Exportaciones XLSX del chat

| Consulta | N | Min | p50 | p95 | p99 | Máx |
|---|---:|---:|---:|---:|---:|---:|
| Dame una lista de todos los productos del inventario | 3 | 689,58 | 745,36 | 839,26 | 847,60 | 849,69 |
| Dame los 5 productos más vendidos del mes pasado | 3 | 1.624,36 | 1.677,34 | 1.809,95 | 1.821,74 | 1.824,68 |

Tiempos en milisegundos.

## 5. Análisis

### 5.1 Inventario

La primera respuesta tarda unos **118 ms** porque carga el catálogo y las
existencias. Una vez caliente, las consultas de inventario responden en menos
de **7 ms**, salvo la consulta de stock por producto, que ronda los **520 ms**
de mediana. Ese costo viene de la búsqueda difusa del nombre o código sobre
7.795 productos, no de una segunda lectura de archivos.

### 5.2 Ventas y reportes

Las consultas de ventas y el reporte tardan entre **1,5 y 3,7 segundos**. Cada
consulta vuelve a leer `SOperacionInv` y `SDetalleVenta`; no hay caché de ventas
porque la aplicación debe reflejar los cambios de la copia sin reiniciar
(commit `229870c`). La caché de página del sistema operativo reduce las
repeticiones, pero la primera consulta después de un período de inactividad
puede acercarse al máximo observado.

El reporte anual completo tiene una mediana de **1,66 s** y un p95 de **1,97 s**.
El rango no cambia el orden de magnitud: el lector recorre los archivos y filtra
después, por lo que un período corto no evita la lectura completa.

### 5.3 Exportaciones

La exportación del catálogo tarda unos **745 ms** y la de ventas unos
**1,68 s**. La segunda está dominada por la lectura DBISAM; la escritura XLSX
aporta una fracción menor.

### 5.4 Referencia de uso interactivo

Para interpretar los valores se usa esta referencia práctica, no un requisito
formal del acta:

| Grupo | Referencia | Resultado |
|---|---|---|
| Inventario | p95 menor a 1 s | Cumple; el peor caso es 614 ms |
| Ventas, reporte y exportaciones | p95 menor a 5 s | Cumple; el peor caso es 3,61 s |

No se observó un caso que supere los 5 segundos en esta máquina.

### 5.5 Impacto en el buscador

El buscador Full-Text usa PostgreSQL (`tsvector` e índice GIN). El chat y los
reportes DBISAM no abren conexiones a esa base, no toman bloqueos sobre sus
tablas y no comparten su caché. Por diseño, una consulta DBISAM no puede
bloquear ni invalidar el índice del buscador.

El único riesgo compartido es el uso de CPU y disco de la PC anfitriona cuando
se ejecutan varias consultas de ventas o exportaciones a la vez. Esta medición
fue secuencial: no incluye una prueba de carga mixta con el buscador. Si el uso
concurrente crece, conviene repetir la medición con ambas cargas simultáneas o
incorporar una caché de ventas con invalidación explícita.

## 6. Permisos y trazabilidad

La misma tarea incluye permisos y trazabilidad. Se ejecutaron las pruebas
focalizadas:

| Prueba | Resultado |
|---|---|
| `tests/unit/test_api_estadisticas_ventas.py` | Pasa |
| `tests/unit/test_web_estadisticas_ventas.py` | Pasa |
| `tests/unit/test_api_chat.py` | Pasa |
| `tests/unit/test_web_chat.py` | Pasa |
| `tests/integration/test_bitacora_api.py` | 21 pruebas pasan |

En total, **39 pruebas unitarias** de permisos, propiedad de conversaciones y
auditoría de descargas pasan, y **21 pruebas de integración** de bitácora pasan.
Las pruebas de integración se ejecutaron con la API detenida porque
`tests/conftest.py` clona las bases y PostgreSQL no permite clonar una base en
uso; la API se volvió a levantar al terminar.

Durante esa ejecución se encontró que `scripts/migracion_5_0.sql` creaba un
índice sobre `usuarios.correo`, columna que la migración 23.0 elimina. Eso hacía
que la clonación de la base de pruebas fallara y que todas las pruebas de
integración se omitieran. La migración 5.0 ahora crea ese índice solo si la
columna existe, de modo que puede reaplicarse sobre una base ya migrada.

## 7. Conclusiones

- El chat de inventario es interactivo: la primera respuesta ronda los 118 ms y
  las consultas calientes están por debajo de 1 s.
- Las consultas de ventas y el reporte anual tardan segundos porque leen la
  copia DBISAM completa en cada solicitud. Es aceptable para el uso previsto,
  pero es el punto a optimizar si aumenta la concurrencia.
- Las exportaciones XLSX quedan por debajo de 2 s en los casos medidos.
- El buscador no comparte recursos de base de datos con DBISAM; solo podría
  competir por CPU y disco bajo carga simultánea, que no se midió.
- Permisos y trazabilidad quedaron verificados con pruebas unitarias y de
  integración.

## 8. Reproducción

Desde la raíz del proyecto, con la copia DBISAM disponible:

```powershell
venv\Scripts\python.exe tests\medir_chat_dbisam.py --repeticiones 10 --repeticiones-ventas 3
```

Para guardar el informe generado y los datos crudos en otra ruta:

```powershell
venv\Scripts\python.exe tests\medir_chat_dbisam.py `
  --repeticiones 10 --repeticiones-ventas 3 `
  --salida "$env:TEMP\medicion_chat_dbisam.md" `
  --json "$env:TEMP\medicion_chat_dbisam.json"
```

No apuntes `--salida` a este documento: el medidor escribe solo las tablas y el
método, sin la introducción ni el análisis de este archivo.

Si la copia no está en `DBISAM_DATA_PATH`, se indica con `--datos`. El medidor
no escribe en la copia y no requiere PostgreSQL.
