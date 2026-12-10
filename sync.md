# Sincronización DBISAM → PostgreSQL para ventas y catálogo

**Versión:** 1.0 · **Fecha:** 2026-12-10 · **Destinatario:** agente que implementará la migración.

Este documento es una especificación ejecutable, no un resumen. Describe qué tablas DBISAM se consumen hoy, qué se guarda en PostgreSQL, cómo se sincroniza sin depender de una copia nocturna, cómo se consulta y cómo se revierte. La implementación debe seguir el orden de fases y no adelantar la sustitución de la fuente sin cumplir las compuertas de aceptación.

# Punto super importante para ahorra tiempo ya yo copie la carpeta data en  C:\Users\Usuario\Documents\GitHub\Sistema-RAG-Ferreteria-FIPCA\dbsys_copia obico los datos se van a guardar en postgrsql como dato espejo pero teniendo esos datos en esas carpeta puedes tener migracion con datos y todos

---

## 0. Cómo trabajar con este documento

1. Lee `AGENTS.md`, `README.md` y `docs/dbisam.md` antes de tocar código.
2. Trabaja **una tarea por sesión** y **una prueba nueva por cambio**, como exige `prompts/prompt_de_instruccion_para_opencode.md`.
3. No implementes el ETL completo de una vez. Sigue las fases de la sección 11.
4. No escribas jamás en `Z:\a2_FIPCA_SE\Empre001\Data` ni en `dbsys_copia\Data`. Los `.dat`, `.idx` y `.blb` son de solo lectura.
5. No agregues dependencias de red ni SDK de IA. `tests/security/test_sin_ia_en_busqueda_y_etl.py` prohíbe `requests`, `httpx`, `aiohttp`, `pgvector` y cualquier SDK de IA dentro de `app/`. La sincronización usa solo `psycopg2` y el lector DBISAM existente.
6. Toda migración se prueba primero en la base clonada de pruebas (`tests/conftest.py`). Nunca ejecutes la baja (`DROP TABLE`) sobre `ferreteria_rag` de desarrollo sin un respaldo manual.
7. Al terminar, reporta: archivos tocados, migración aplicada, pruebas ejecutadas, conteos comparados y riesgos pendientes.

---

## 1. Resumen ejecutivo

Hoy el sistema copia los archivos DBISAM de A2 y los lee completos en memoria. Eso obliga a que exista una copia consistente y a que alguien la reemplace; la ferretería no garantiza una copia nocturna. La propuesta es mantener un **espejo incremental en PostgreSQL** dentro de `ferreteria_rag`:

- Se leen los `.dat` directamente de la ruta activa, en modo solo lectura.
- Las ventas, sus líneas y las anulaciones se cargan por **ventana temporal con solape** y se reconcilian periódicamente.
- El catálogo, existencias, precios, proveedores y tasas se cargan completos en cada corrida, porque son conjuntos pequeños y cambian por reemplazo.
- Todas las escrituras son **upsert idempotente**; una carga parcial nunca borra ni marca ausencias.
- Las consultas de dashboard, estadísticas, Excel y chat se migran por fases mediante banderas de configuración, comparando totales contra DBISAM antes de cambiar.
- La migración `32_0` crea el esquema y tiene un archivo de baja explícito.

La fuente sigue siendo A2. PostgreSQL no reemplaza a A2 ni escribe en él: es una réplica de lectura para reportes y consultas.

---

## 2. Problema actual y objetivo

### 2.1 Problema

- El snapshot DBISAM se arma leyendo archivos completos y se refresca cada 30 minutos. Si la copia no se reemplaza, los datos quedan congelados.
- La operación depende de que alguien copie `Data`; la ferretería no se compromete a hacerlo cada noche.
- Leer la carpeta activa de A2 sin coordinación puede producir lecturas incoherentes entre archivos.
- Los reportes recorren y validan decenas de miles de filas en cada solicitud; el costo crece con el historial.
- No hay historial consultable en SQL, ni forma de auditar qué se cargó y cuándo.

### 2.2 Objetivo

Tener una fuente PostgreSQL para ventas y catálogo que:

1. Se actualice sola, sin copia nocturna, leyendo los `.dat` de solo lectura.
2. Tolere escrituras concurrentes de A2 mediante solape, marcas de archivo y reconciliación.
3. Sea idempotente: repetir una carga no duplica ni pierde filas.
4. No invente datos: las filas inválidas se registran como incidencias, no se corrigen a ciegas.
5. Permita comparar los mismos indicadores que hoy calcula DBISAM.
6. Se pueda revertir sin tocar A2.

### 2.3 No objetivos

- No se implementa un CDC a nivel de bloque ni un trigger en DBISAM.
- No se escribe en los `.dat`.
- No se reemplaza la lógica contable ni se reinterpretan estados.
- No se agrega IA, embeddings ni servicios externos.
- No se migran usuarios, roles, bitácora ni historial: siguen en `ferreteria_usuarios`.

---

## 3. Alcance

### 3.1 Incluido

| Dominio | Tablas DBISAM | Destino PostgreSQL |
|---|---|---|
| Ventas | `SOperacionInv`, `SDetalleVenta` | `dbisam_venta`, `dbisam_venta_linea` |
| Anulaciones | `Anulaciones/SOperacionInv` | `dbisam_anulacion` |
| Catálogo | `Sinventario`, `Scategoria` | `dbisam_producto`, `dbisam_categoria` |
| Existencias | `SinvDep`, `Sdepositos` | `dbisam_existencia`, `dbisam_deposito` |
| Precios | `a2InvCostosPrecios` | `dbisam_precio` |
| Proveedores | `Sproveedor`, `Sprovinvent` | `dbisam_proveedor`, `dbisam_producto_proveedor` |
| Tasas | `Smoneda` | `dbisam_tasa` |
| Compras (fase 3) | `SDetalleCompra` | `dbisam_compra_linea` |
| Control | — | `dbisam_sync_estado`, `dbisam_sync_ejecucion`, `dbisam_sync_incidencia` |

### 3.2 Excluido de la primera entrega

- Sustituir el chat y las alertas de reposición: se hace en fase 3.
- Cambiar la semántica de estados, impuestos o precios.
- Eliminar el snapshot DBISAM: se conserva como respaldo de lectura y rollback.
- Crear una pantalla nueva de administración: la fase 4 solo agrega estado y un botón admin.

---

## 4. Fuente: columnas que realmente se consumen

La regla es **no cargar columnas “por si acaso”**. La tabla de destino debe cubrir exactamente lo que hoy usan `estadisticas_ventas.py`, `chat_dbisam.py`, `chat_estadisticas.py`, `alertas_reposicion.py`, `reportes_excel.py` y `chat_exportaciones.py`, más lo mínimo para sincronizar e idempotencia.

### 4.1 Matriz de trazabilidad

| Consumidor | Tabla DBISAM | Columnas usadas hoy | Destino | Uso |
|---|---|---|---|---|
| Estadísticas, dashboard, Excel | `SOperacionInv` | `FTI_AUTOINCREMENT`, `FTI_DOCUMENTO`, `FTI_TIPO`, `FTI_STATUS`, `FTI_VISIBLE`, `FTI_TOTALNETO`, `FTI_FACTORREFERENCIA` | `dbisam_venta` | Cabecera, filtros, total, factor de precio |
| Estadísticas, dashboard, Excel | `SDetalleVenta` | `FDI_OPERACION_AUTOINCREMENT`, `FDI_DOCUMENTO`, `FDI_TIPOOPERACION`, `FDI_STATUS`, `FDI_CODIGO`, `FDI_CANTIDAD`, `FDI_FECHAOPERACION`, `FDI_PRECIOCONDESCUENTO` | `dbisam_venta_linea` | Línea, fecha de venta, unidades, precio |
| Estadísticas, Excel | `Anulaciones/SOperacionInv` | `FTI_AUTOINCREMENT`, `FTI_TIPO` | `dbisam_anulacion` | Excluir ventas anuladas |
| Estadísticas, Excel | `Sinventario` | `FI_CODIGO`, `FI_DESCRIPCION` | `dbisam_producto` | Nombre del producto |
| Chat, dashboard | `Sinventario` | `FI_CATEGORIA`, `FI_MARCA` | `dbisam_producto` | Categoría y marca |
| Chat | `Scategoria` | `FD_CODIGO`, `FD_DESCRIPCION` | `dbisam_categoria` | Descripción de categoría |
| Chat, dashboard, alertas | `SinvDep` | `FT_CODIGOPRODUCTO`, `FT_CODIGODEPOSITO`, `FT_EXISTENCIA` | `dbisam_existencia` | Stock actual |
| Alertas de reposición | `Sdepositos` | `FDP_CODIGO`, `FDP_DESCRIPCION` | `dbisam_deposito` | Nombre del depósito |
| Chat, Excel | `a2InvCostosPrecios` | `FIC_CODEITEM`, `FIC_COSTOACTEXTRANJERO`, `FIC_P01PRECIOSINIMPUESTO`, `FIC_P01IPRECIOTOTAL`, `FIC_P01PRECIOTOTALEXT`, `FIC_IMP01ACTIVO`, `FIC_IMP01EXENTO`, `FIC_IMP01MONTO` | `dbisam_precio` | Costo, P01, IVA |
| Chat | `Sproveedor` | `FP_CODIGO`, `FP_DESCRIPCION`, `FP_TELEFONO`, `FP_EMAIL`, `FP_CONTACTO`, `FP_RIF` | `dbisam_proveedor` | Proveedores |
| Chat | `Sprovinvent` | `FTP_CODEPRODUCTO`, `FTP_CODPROVEEDOR` | `dbisam_producto_proveedor` | Relación producto-proveedor |
| Chat, auditoría cambiaria | `Smoneda` | `FM_DESCRIPCION`, `FM_FACTOR` | `dbisam_tasa` | Tasa paralelo |
| Estadísticas de compras | `SDetalleCompra` | `FDI_OPERACION_AUTOINCREMENT`, `FDI_DOCUMENTO`, `FDI_TIPOOPERACION`, `FDI_STATUS`, `FDI_CODIGO`, `FDI_CANTIDAD`, `FDI_FECHAOPERACION` | `dbisam_compra_linea` | Líneas de compra |
| Sincronización | `SOperacionInv` | `FTI_FECHAEMISION`, `FTI_HORA`, `FTI_FECHAFACTURA`, `FTI_DEPOSITOSOURCE` | `dbisam_venta` | Ventana temporal y auditoría |
| Sincronización | `SDetalleVenta` | `FDI_AUTOINCREMENT`, `FDI_LINEA`, `FDI_VISIBLE`, `FDI_PRECIOSINDESCUENTO`, `FDI_COSTOACTUALEXT` | `dbisam_venta_linea` | Clave e idempotencia |
| Sincronización | `SinvDep` | `FT_LOTE`, `FT_TIPO`, `FT_STATUS`, `FT_VISIBLE` | `dbisam_existencia` | Granularidad por lote/depósito |
| Sincronización | `Sinventario` | `FI_STATUS` | `dbisam_producto` | Estado del producto |
| Sincronización | `Sdepositos` | `FDP_CODIGO`, `FDP_DESCRIPCION` | `dbisam_deposito` | Clave del depósito |
| Sincronización | `Smoneda` | `FM_CODE`, `FM_STATUS` | `dbisam_tasa` | Clave y vigencia |

Las filas marcadas **Sincronización** no las consume hoy ningún reporte: `SinvDep.FT_LOTE`, `FT_TIPO`, `FT_STATUS` y `FT_VISIBLE`, y `Sinventario.FI_STATUS`, se guardan para conservar la granularidad y poder auditar, no para cambiar los cálculos. No los uses para filtrar salvo que el negocio lo confirme. El chat actual lee `FM_DESCRIPCION` y `FM_FACTOR` de `Smoneda`; no lee `FM_CODE` ni `FM_STATUS`.

### 4.2 Filtros de negocio que no se deben cambiar

Estos filtros son los que usan hoy los reportes. La copia a PostgreSQL los conserva; la lectura desde PostgreSQL debe aplicar exactamente los mismos:

- Venta: `FTI_TIPO = 11`, `FTI_STATUS = 1`, `FTI_VISIBLE = true`.
- Línea: `FDI_TIPOOPERACION = 11`, `FDI_STATUS = 1`.
- Venta anulada: existe `(FTI_AUTOINCREMENT, FTI_TIPO=11)` en `Anulaciones/SOperacionInv`; se excluye.
- La clave de una venta es `(FTI_AUTOINCREMENT, FTI_TIPO)`. **`FTI_DOCUMENTO` no es única**: la copia observada repite `PENDIENTE`, `00007259` y `00008506`. Nunca uses el documento como clave primaria ni para unir cabecera y línea; une por `FDI_OPERACION_AUTOINCREMENT`.
- Fecha de la venta: `FDI_FECHAOPERACION` (no `FTI_FECHAEMISION`, no `FTI_FECHAFACTURA`).
- Total de la venta: `FTI_TOTALNETO`, contado una vez por cabecera.
- La venta solo cuenta si tiene al menos una línea vigente.
- Compra: `FTI_TIPO = 6`, `FTI_STATUS = 1`, `FTI_VISIBLE = true`, `FDI_TIPOOPERACION = 6`, `FDI_STATUS = 1`; sin filtro de anulaciones.

No cambies estos filtros “para mejorar” los números. Si el negocio confirma otro significado, se cambia en una tarea separada y con comparación previa.

### 4.3 Tipos DBISAM y decodificación

El lector `app/services/dbisam_lector.py` solo entiende hoy los tipos `1, 2, 4, 5, 6, 7, 5383, 7430`. La sincronización necesita además:

| Campo | Tipo DBISAM | Bytes | Decodificación |
|---|---|---|---|
| `FTI_FECHAEMISION` | `11` | 8 | `double` little-endian: milisegundos desde `0001-01-01`; devolver `datetime` o `None` si está fuera de rango |
| `FTI_HORA` | `10` | 4 | `uint32` little-endian: milisegundos desde medianoche; devolver `time` o `None` si `>= 86_400_000` |
| `FTI_FECHAFACTURA` | `2` | 4 | fecha ordinal; `1899-12-30` se normaliza a `None` |

Reglas de decodificación:

- Respetar el byte de nulabilidad: para tipos distintos de `4`, si el byte anterior al campo es `0`, el valor es `None`.
- Tipo `11`: aceptar solo `0 < ms < 3e14`; convertir con `datetime(1, 1, 1) + timedelta(milliseconds=ms)`. No usar `fromtimestamp` (zona horaria).
- Tipo `10`: aceptar `0 <= ms < 86_400_000`; construir `time(hour, minute, second, microsecond)`.
- Nunca lanzar una excepción por un valor fuera de rango: devolver `None` y registrar incidencia.
- Los campos `FIC_*` son `double` (`7`); redondear solo al mostrar, no al guardar.

### 4.4 Diferencia deliberada con los datos inválidos

La lectura DBISAM actual **falla la consulta completa** si encuentra una línea sin cabecera, un documento incoherente, fechas distintas dentro de una venta o un producto de línea ausente del catálogo. El espejo no puede hacer eso: una fila mala no debe impedir que se actualice todo lo demás.

La regla del espejo es:

1. El ETL guarda la fila, registra la incidencia y sigue.
2. La lectura de **ventas** desde PostgreSQL no falla por una fila inválida: la omite o usa el texto de respaldo que ya usa el reporte (por ejemplo, `Producto sin catálogo (código)` en los rankings). La venta con fechas distintas queda con `fecha_operacion = NULL` y no entra en ningún período.
3. La lectura de **catálogo/chat** sí reproduce las validaciones actuales (`FuenteDBISAMNoDisponible`): códigos vacíos, existencia duplicada, producto sin catálogo en `SinvDep`, cantidad inválida o varios depósitos. Están listadas en 9.4.
4. La equivalencia con DBISAM se exige sobre datos válidos. Si el negocio prefiere que las ventas tampoco fallen, se cambia a “omitir con aviso” en una tarea separada y se actualizan las pruebas.

Con los datos actuales no hay diferencias: las comprobaciones sobre el subconjunto vigente no encontraron huérfanas ni documentos incoherentes. La diferencia solo aparecerá si A2 introduce una fila inválida.

---

## 5. Radiografía de la copia observada

Datos medidos sobre `Z:\a2_FIPCA_SE\Empre001\Data` el 2026-12-10. Son una línea base de aceptación, no constantes del código. **La carpeta está viva**: A2 sigue escribiendo y los conteos cambian en decenas de filas entre lecturas. No escribas aserciones que exijan un número exacto; compara contra un conteo fresco de la misma corrida.

### 5.1 Conteos

| Tabla | Filas | Observación |
|---|---:|---|
| `SOperacionInv` | 51.436 | 48.541 tipo 11 |
| `SDetalleVenta` | 109.862 | 107.465 tipo 11; 62.728 vigentes (estado 1) |
| `Anulaciones/SOperacionInv` | 2.372 | 2.338 tipo 11; claves únicas |
| `Sinventario` | 7.834 | códigos únicos, sin vacíos |
| `SinvDep` | 5.986 | un solo depósito (1), sin lotes, sin duplicados |
| `a2InvCostosPrecios` | 8.254 | códigos únicos |
| `Sproveedor` | 409 | — |
| `Sprovinvent` | 4.803 | pares únicos, sin proveedor huérfano |
| `Smoneda` | 2 | Bs. Soberanos (factor 1) y Dólares (factor 1.110) |
| `Sdepositos` | 1 | ALMACEN |
| `SDetalleCompra` | 6.598 | tipo 6 |

### 5.2 Distribuciones relevantes

- Ventas tipo 11 por estado/visible: `(1, true)` 34.040; `(3, false)` 14.491; `(2, true)` 10.
- Líneas tipo 11 por estado: `1` 62.728; `3` 42.296; `2` 2.441.
- `FTI_FECHAEMISION`: 2026-01-06 a 2026-12-11, sin nulos.
- `FDI_FECHAOPERACION`: 2026-01-05 a 2026-12-10, sin nulos.
- `FTI_FECHAFACTURA`: **todas** las filas en `1899-12-30`; no sirve para filtrar ni para fecha de venta.
- `FTI_HORA`: 07:16:25 a 18:24:33, sin nulos.
- `FTI_DEPOSITOSOURCE`: siempre `1`.
- `FTI_FACTORREFERENCIA`: valores variables (630, 640, 790, 965, 1.015, 1.100, …), no una constante.
- `SinvDep`: `FT_STATUS` nulo, `FT_VISIBLE` verdadero, `FT_TIPO=4`, `FT_LOTE` vacío, existencia total ~299.248,29.
- `Sinventario`: `FI_STATUS` verdadero en todas; 21 categorías en `Scategoria`.
- Anulaciones tipo 11 sin cabecera: 141 referencias históricas; se reportan, no se reparan. Ninguna afecta las líneas vigentes del conjunto actual.
- Líneas tipo 11 sin cabecera: 775 en total (históricas). La comprobación del subconjunto vigente (`estado = 1` con fecha válida) no encontró huérfanas; aun así, el ETL debe registrar la incidencia y no abortar.

### 5.3 Hallazgos que condicionan el diseño

1. **`FTI_FECHAEMISION` es un día posterior a `FDI_FECHAOPERACION`** en las 32.892 ventas vigentes con líneas (delta siempre `+1`). La fecha de reporte es la de la línea; la de emisión sirve para la ventana.
2. **El reloj de A2 puede estar adelantado** respecto del reloj de la API (la copia observada tiene emisión 2026-12-11 y la sesión corre 2026-12-10). Nunca uses `now()` de la API para acotar la fuente; usa los máximos leídos.
3. **Hay ventas estado 1 visibles sin líneas**: 34.040 cabeceras frente a 32.892 con líneas. Los reportes actuales las excluyen porque solo cuentan operaciones con líneas; el espejo debe hacer lo mismo.
4. **Los estados 2 y 3 no están documentados**. No los interpretes: guárdalos y aplica el mismo filtro que hoy (`estado = 1` y `visible`).
5. **Una venta puede editarse sin cambiar `FTI_FECHAEMISION`**. No hay `updated_at` en DBISAM; por eso el solape y la reconciliación son obligatorios.
6. **No hay copia nocturna garantizada**. La sincronización debe correr desde la aplicación o desde una tarea del mismo host, no depender de un respaldo.
7. **El documento de venta no es único**. La clave real es el identificador de operación; los reportes actuales ya usan `FTI_AUTOINCREMENT` y solo comparan el documento para detectar incoherencias.
8. **Una operación puede tener hasta 80 líneas** (observado). El upsert debe usar `FDI_AUTOINCREMENT` como clave de línea, no `(operación, línea)`, aunque hoy ambos sean únicos.

---

## 6. Diseño del destino PostgreSQL

### 6.1 Convenciones

- Base: `ferreteria_rag` (catálogo y búsqueda). La API usa el rol `app_ferreteria`.
- Prefijo `dbisam_` para dejar claro que son datos espejo, no datos propios del sistema.
- Fechas de negocio: `DATE` y `TIMESTAMP` **sin zona horaria**, porque DBISAM guarda hora local de la ferretería y los reportes comparan fechas locales. No conviertas a UTC.
- Auditoría: `TIMESTAMPTZ` con `CURRENT_TIMESTAMP` para `cargado_en`, `actualizado_en`, `ultima_carga`.
- Numéricos: `NUMERIC(18,6)` en lugar de `DOUBLE PRECISION`. Evita el arrastre binario y permite sumas reproducibles. La lectura redondea a 2 decimales donde el reporte actual lo hace.
- Booleanos: `BOOLEAN`; un `NULL` significa “el origen no traía el campo” y se conserva, salvo en las columnas que participan de un filtro (`dbisam_venta.visible`): ahí un `NULL` se normaliza a `false`, porque el código actual usa `is True` y no lo distingue de falso.
- Texto: `TEXT` para descripciones; `VARCHAR(n)` para códigos y documentos con límites holgados.
- Sin claves foráneas entre ventas y líneas: DBISAM tiene líneas históricas sin cabecera y no queremos bloquear la carga por una fila mala. La integridad se controla con incidencias y con `JOIN` en la lectura.
- Sin `TRUNCATE` desde la aplicación: el rol `app_ferreteria` no lo necesita y no se le concede.

### 6.2 Tablas

El DDL completo está en el **Anexo A**. Esta es la semántica de cada una.

#### `dbisam_venta`

Cabecera de operación (venta tipo 11 y, opcionalmente, compra tipo 6).

| Columna | Origen | Nota |
|---|---|---|
| `id_operacion` | `FTI_AUTOINCREMENT` | PK. Única junto con `tipo`. |
| `tipo` | `FTI_TIPO` | 11 venta, 6 compra; se guardan todos los tipos leídos. |
| `documento` | `FTI_DOCUMENTO` | No único. |
| `estado` | `FTI_STATUS` | No interpretar. |
| `visible` | `FTI_VISIBLE` | Filtro de reportes. |
| `total_neto` | `FTI_TOTALNETO` | Se suma una vez por cabecera. |
| `factor_referencia` | `FTI_FACTORREFERENCIA` | Factor de la fecha de la venta, no la tasa actual. |
| `fecha_operacion` | derivada de `MIN(FDI_FECHAOPERACION)` de sus líneas vigentes | Fecha que usan los reportes. `NULL` si no tiene líneas o si las líneas tienen fechas distintas (incidencia). |
| `fecha_emision` | `FTI_FECHAEMISION::date` | Fecha de emisión; suele ser un día después de la operación. |
| `hora_emision` | `FTI_HORA` | Hora local. |
| `emitida_en` | `fecha_emision + hora_emision` | `TIMESTAMP`; si falta la hora, medianoche. |
| `fecha_factura` | `FTI_FECHAFACTURA` | Se guarda, pero `1899-12-30` se normaliza a `NULL`. |
| `deposito_origen` | `FTI_DEPOSITOSOURCE` | Trazabilidad. |
| `presente_origen` | — | `false` solo tras una reconciliación completa que no encontró la fila. |
| `cargado_en`, `actualizado_en` | — | Auditoría. |

#### `dbisam_venta_linea`

| Columna | Origen | Nota |
|---|---|---|
| `id_linea` | `FDI_AUTOINCREMENT` | PK. |
| `id_operacion` | `FDI_OPERACION_AUTOINCREMENT` | Clave de unión con la cabecera; une también por `tipo_operacion = tipo`. |
| `linea` | `FDI_LINEA` | Número de línea; puede ser 0. |
| `documento` | `FDI_DOCUMENTO` | Se compara con la cabecera; no es clave. |
| `tipo_operacion` | `FDI_TIPOOPERACION` | 11 venta, 6 compra. |
| `estado` | `FDI_STATUS` | Filtro. |
| `visible` | `FDI_VISIBLE` | Se guarda para auditoría; el filtro actual de reportes no lo usa. |
| `codigo` | `FDI_CODIGO` | Producto. |
| `cantidad` | `FDI_CANTIDAD` | Unidades. |
| `fecha_operacion` | `FDI_FECHAOPERACION` | Fecha de la venta. |
| `precio_con_descuento` | `FDI_PRECIOCONDESCUENTO` | Precio final bruto. |
| `precio_sin_descuento` | `FDI_PRECIOSINDESCUENTO` | Lista; se guarda para auditoría. |
| `costo_actual_ext` | `FDI_COSTOACTUALEXT` | Se guarda; el reporte usa el costo de `a2InvCostosPrecios`. |
| `presente_origen` | — | Igual que en la cabecera. |
| `cargado_en`, `actualizado_en` | — | Auditoría. |

#### `dbisam_anulacion`

`(id_operacion, tipo)` como PK. Se guarda aunque no exista cabecera; la lectura usa `NOT EXISTS` y las anulaciones huérfanas no rompen nada.

#### `dbisam_producto`

`codigo` PK (`FI_CODIGO`), `descripcion`, `categoria_codigo`, `marca`, `estado`, `presente_origen`, `actualizado_en`.

#### `dbisam_categoria`

`codigo` PK (`FD_CODIGO`), `descripcion`, `estado`, `presente_origen`, `actualizado_en`.

#### `dbisam_deposito`

`codigo` PK (`FDP_CODIGO`), `descripcion`, `estado`, `presente_origen`, `actualizado_en`.

#### `dbisam_existencia`

PK `(codigo, deposito, lote)`. Se conserva la granularidad de depósito y lote. Hoy hay un solo depósito y ningún lote; si mañana aparecen, no se pierden. `lote` usa `''` cuando el origen trae `NULL`, porque una PK no admite `NULL`.

Columnas: `existencia`, `tipo` (`FT_TIPO`), `estado` (`FT_STATUS`), `visible` (`FT_VISIBLE`), `presente_origen`, `actualizado_en`.

`existencia` es `NUMERIC` **nullable**: si el origen trae un valor no numérico o no finito, se guarda `NULL`, se registra `cantidad_invalida` y **no se descarta la fila**. El detalle de ventas muestra la cantidad actual como `None`; el catálogo del chat, para conservar el comportamiento actual, la considera inválida y falla (ver 9.4). La consulta de stock usada por ventas debe propagar el nulo:

```sql
CASE
    WHEN COUNT(*) FILTER (WHERE existencia IS NULL) > 0 THEN NULL
    ELSE MAX(existencia)
END AS stock
```

El chat actual **no agrega depósitos**: si encuentra más de uno, lanza `FuenteDBISAMNoDisponible`. Mientras se valida el espejo, `catalogo_postgres` debe reproducir esa restricción (`SELECT COUNT(DISTINCT deposito)` sobre filas presentes; si es `> 1`, fallar). Agregar por depósito es una decisión de negocio posterior, no un efecto colateral de la migración.

#### `dbisam_precio`

`codigo` PK (`FIC_CODEITEM`). Columnas: `costo_actual_ext`, `p01_sin_impuesto`, `p01_total`, `p01_total_ext`, `iva_activo`, `iva_exento`, `iva_monto`, `presente_origen`, `actualizado_en`.

#### `dbisam_proveedor`

`codigo` PK (`FP_CODIGO`). Columnas: `descripcion`, `telefono`, `email`, `contacto`, `rif`, `estado`, `presente_origen`, `actualizado_en`. En la base la columna se llama `email`; el diccionario que consume el chat usa la clave `correo`. No confundas ambos nombres.

#### `dbisam_producto_proveedor`

PK `(codigo_producto, codigo_proveedor)`. Columnas: `presente_origen`, `actualizado_en`.

#### `dbisam_tasa`

`codigo` PK (`FM_CODE`). Columnas: `descripcion`, `factor`, `estado`, `presente_origen`, `actualizado_en`. La lectura normaliza la descripción (sin acentos ni mayúsculas), exige **exactamente una** fila `dolares` y `factor > 0`; no fija 1.110 en el código. Si no la encuentra, el chat devuelve `tasa_paralelo = None` y la auditoría cambiaria falla con su error habitual.

#### `dbisam_compra_linea`

Misma estructura que `dbisam_venta_linea`, alimentada desde `SDetalleCompra`. Se crea en la migración aunque la fase 1 no la llene; así la fase 3 no requiere otra migración.

#### Tablas de control

- `dbisam_sync_estado`: una fila por conjunto (`ventas`, `anulaciones`, `catalogo`, `existencias`, `precios`, `proveedores`, `tasas`, `compras`). Guarda `marca_agua`, `ultima_carga`, `ultima_reconciliacion`, `ultimo_modo`, `ultimo_resultado`, contadores, `duracion_ms`, `mensaje`.
- `dbisam_sync_ejecucion`: una fila por corrida, con `inicio`, `fin`, `modo`, `tabla`, rango, contadores, `resultado` (`en_curso`, `ok`, `parcial`, `error`, `no_disponible`), `mensaje`.
- `dbisam_sync_incidencia`: filas inválidas o incoherentes, con `id_ejecucion`, `tabla`, `clave`, `motivo`, `datos JSONB`, `detectada_en`. Se conservan 90 días por defecto; las ejecuciones, 365 días.

### 6.3 Índices

Los índices mínimos están en el Anexo A. Reglas:

- Índices parciales `WHERE presente_origen` para ventas, líneas y existencias. La lectura debe incluir `presente_origen` para que el planificador los use.
- `dbisam_venta (fecha_operacion)` y `(tipo, estado, visible)`.
- `dbisam_venta_linea (fecha_operacion, tipo_operacion, estado)`, `(id_operacion, tipo_operacion)`, `(codigo)`.
- `dbisam_anulacion (tipo)`.
- `dbisam_existencia (codigo)`.
- `dbisam_producto (categoria_codigo)`.
- `dbisam_sync_incidencia (tabla, detectada_en DESC)` y `(detectada_en)` para la retención.
- No agregues índices de texto completo: el espejo no reemplaza el buscador.

### 6.4 Permisos

`app_ferreteria` recibe `SELECT, INSERT, UPDATE, DELETE` sobre todas las tablas `dbisam_*` y `USAGE, SELECT` sobre las secuencias de las tablas de control. No recibe `TRUNCATE`, `REFERENCES`, `TRIGGER` ni permisos de esquema. La baja se ejecuta con `ADMIN_DATABASE_URL`, nunca con el rol de la aplicación.

### 6.5 `init.sql`

`init.sql` solo corre con un volumen nuevo. Para que una instalación nueva nazca completa:

1. Inserta el mismo DDL del Anexo A (sin el encabezado de migración) antes del bloque de `GRANT` de `ferreteria_rag`.
2. Agrega los nombres de las tablas nuevas a la lista del `GRANT SELECT, INSERT, UPDATE, DELETE ON ...`.
3. Agrega las secuencias de `dbisam_sync_ejecucion` y `dbisam_sync_incidencia` al `GRANT USAGE, SELECT`.
4. Agrega `COMMENT ON TABLE` para cada tabla, igual que en la migración.

La prueba `tests/unit/test_migracion_32_0.py` debe verificar que cada tabla del Anexo A existe también en `init.sql`.

---

## 7. ETL: sincronización

### 7.1 Módulos y responsabilidades

| Archivo | Responsabilidad |
|---|---|
| `app/services/dbisam_sync_ventana.py` | Funciones puras de ventana: solape, recuperación, marca de agua, detección de atraso. Sin base de datos ni archivos. |
| `app/services/dbisam_sync_normalizacion.py` | Funciones puras fila DBISAM → diccionario destino: fechas, nulos, booleanos, documentos, claves. Sin base de datos ni archivos. |
| `app/services/dbisam_sync.py` | Orquestación: leer archivos, validar marcas, abrir conexión, upserts, incidencias, marcas de agua, lock. |
| `scripts/sincronizar_dbisam.py` | CLI: argumentos, `.env`, resumen, código de salida. Es el único punto de entrada para programar la tarea. |
| `app/services/ventas_postgres.py` | Lectura de ventas desde PostgreSQL con la misma forma que `estadisticas_ventas`. |
| `app/services/catalogo_postgres.py` | Lectura de catálogo/existencias/precios/proveedores/tasas con la misma forma que `chat_dbisam._leer_datos()`. |
| `app/services/ventas_precios.py` | Normalización de precios compartida, extraída de `estadisticas_ventas` sin cambiar fórmulas. |

No pongas lógica de negocio en el CLI ni en los endpoints. El CLI solo llama a `dbisam_sync.sincronizar`.

El ETL **no usa el snapshot en memoria** de `dbisam_snapshot.py`: lee los archivos con `dbisam_lector.leer_tabla_dbisam` para obtener los campos nuevos (`FTI_FECHAEMISION`, `FTI_HORA`, `FDI_AUTOINCREMENT`, etc.). El snapshot sigue sirviendo a la lectura DBISAM mientras las banderas estén en `dbisam`.

### 7.2 Configuración

Agrega a `app/config.py` (con `_booleano` y `_entero`, como el resto):

```python
dbisam_sync_habilitado: bool = field(
    default_factory=lambda: _booleano("DBISAM_SYNC_HABILITADO", False)
)
dbisam_sync_intervalo_minutos: int = field(
    default_factory=lambda: _entero("DBISAM_SYNC_INTERVALO_MINUTOS", 15)
)
dbisam_sync_solape_dias: int = field(
    default_factory=lambda: _entero("DBISAM_SYNC_SOLAPE_DIAS", 7)
)
dbisam_sync_recuperacion_dias: int = field(
    default_factory=lambda: _entero("DBISAM_SYNC_RECUPERACION_DIAS", 30)
)
dbisam_sync_reconciliacion_horas: int = field(
    default_factory=lambda: _entero("DBISAM_SYNC_RECONCILIACION_HORAS", 168)
)
dbisam_sync_lote: int = field(
    default_factory=lambda: _entero("DBISAM_SYNC_LOTE", 2000)
)
fuente_ventas: str = field(
    default_factory=lambda: os.getenv("FUENTE_VENTAS", "dbisam").strip().lower()
)
fuente_catalogo: str = field(
    default_factory=lambda: os.getenv("FUENTE_CATALOGO", "dbisam").strip().lower()
)
```

Validaciones al arrancar:

- `dbisam_sync_intervalo_minutos >= 1`.
- `dbisam_sync_solape_dias >= 2` (por el desfase de +1 día observado).
- `dbisam_sync_recuperacion_dias >= dbisam_sync_solape_dias`.
- `dbisam_sync_reconciliacion_horas >= 1`.
- `fuente_ventas` y `fuente_catalogo` en `{"dbisam", "postgres"}`; cualquier otro valor falla con un mensaje claro.

`.env.example` (sin secretos):

```dotenv
# Sincronizacion DBISAM -> PostgreSQL
DBISAM_SYNC_HABILITADO=false
DBISAM_SYNC_INTERVALO_MINUTOS=15
DBISAM_SYNC_SOLAPE_DIAS=7
DBISAM_SYNC_RECUPERACION_DIAS=30
DBISAM_SYNC_RECONCILIACION_HORAS=168
DBISAM_SYNC_LOTE=2000

# Fuente de lectura: dbisam | postgres
FUENTE_VENTAS=dbisam
FUENTE_CATALOGO=dbisam
```

`DBISAM_SYNC_HABILITADO` solo controla el bucle automático de la API. El CLI siempre se puede ejecutar a mano, aunque la bandera esté en `false`.

### 7.3 Modos del CLI

`--modo` acepta exactamente estos valores:

| Modo | Qué hace | Marca ausencias |
|---|---|---|
| `auto` | Si no hay marca o el destino está vacío, carga completa. Si la última reconciliación está vencida, reconcilia. Si no, incremental con solape. | Solo en la rama de reconciliación. |
| `incremental` | Fuerza la ventana con solape, aunque la reconciliación esté vencida. | No. |
| `completa` | Lee y hace upsert de todo; no marca ausencias. Sirve para una primera carga controlada. | No. |
| `reconciliacion` | Lee todo, hace upsert y marca `presente_origen = false` para lo que no apareció. Exige lectura estable. | Sí. |
| `ventas` | Ejecuta solo el conjunto de ventas (cabeceras, líneas, anulaciones) en modo `auto`. | Según la rama. |
| `catalogo` | Ejecuta solo catálogo, existencias, precios, proveedores y tasas. | Sí, por ser carga completa. |

Opciones adicionales:

- `--desde AAAA-MM-DD` y `--hasta AAAA-MM-DD`: limitan la ventana de ventas. No mueven la marca de agua hacia atrás; si la marca calculada es posterior, se usa la marca. `--hasta` solo sirve para reproducir un rango, no para recortar la carga normal.
- `--dry-run`: lee, valida y reporta conteos e incidencias, pero no escribe en PostgreSQL ni mueve marcas.
- `--json`: imprime el resumen como JSON, útil para el programador externo y para las pruebas.
- `--tabla NOMBRE`: limita a un conjunto concreto (`ventas`, `anulaciones`, `catalogo`, `existencias`, `precios`, `proveedores`, `tasas`, `compras`). Es para depuración; no lo uses en el cron.

Códigos de salida: `0` éxito o “ya hay una sincronización en curso”; `1` error controlado; `2` baja sin `--confirmar`. El cron debe alertar solo con códigos distintos de `0`.

### 7.4 Dónde corre el ETL

Recomendación: **subproceso**, no hilo dentro de la API.

- El ETL lee `SOperacionInv.dat` (~155 MB) y `SDetalleVenta.dat` (~106 MB) y construye decenas de miles de diccionarios. Hacerlo dentro del proceso web duplica el pico de memoria y compite por el GIL.
- La API programa `python -m scripts.sincronizar_dbisam --modo auto` cada `DBISAM_SYNC_INTERVALO_MINUTOS`.
- El subproceso hereda el entorno y el `venv`; en Docker, `sys.executable` es el Python del contenedor y `DBISAM_DATA_PATH` ya está montado.
- El lock de PostgreSQL impide que dos corridas se solapen, aunque haya dos workers o una ejecución manual.
- La API lee `dbisam_sync_estado` para mostrar el estado; no importa el módulo pesado en cada solicitud.

Si el despliegue prefiere un programador externo (Task Scheduler o cron), el CLI es el mismo y la API no necesita el bucle. Documenta la elección en `README.md`.

### 7.5 Ciclo de una corrida

```
1. Cargar .env y validar DBISAM_DATA_PATH.
2. Abrir conexión propia a DATABASE_URL_RAG (rol app_ferreteria).
3. SET statement_timeout = '10min'; SET idle_in_transaction_session_timeout = '15min'.
4. pg_try_advisory_lock(hashtext('ferreteria.dbisam_sync')); si false, salir con "en curso".
5. Marcar ejecuciones 'en_curso' con más de 1 hora como 'error' (interrumpidas).
6. Crear fila en dbisam_sync_ejecucion (modo, inicio).
7. Leer y sincronizar, en este orden:
   a. anulaciones (conjunto pequeño, refresco completo)
   b. catálogo: categorías, productos, depósitos, existencias
   c. precios, proveedores y relación producto-proveedor, tasas
   d. ventas: cabeceras + líneas + recálculo de fecha_operacion
   e. compras (si está habilitado)
8. Actualizar contadores, resultado y fin de la ejecución.
9. Actualizar dbisam_sync_estado por conjunto.
10. Liberar el lock y cerrar la conexión.
```

Cada conjunto se escribe en **su propia transacción**. Si un conjunto falla, los anteriores quedan confirmados, el fallido se revierte y la corrida termina como `parcial`. Nunca dejes una tabla a medio escribir.

### 7.6 Marcas de archivo y lecturas coherentes

Antes y después de leer cada tabla:

```python
marca = (st_dev, st_ino, st_size, st_mtime_ns, st_ctime_ns)
```

- Si la marca cambia durante la lectura, la tabla se considera inestable.
- Reintenta una vez; si vuelve a cambiar, no avances la marca de agua de ese conjunto y registra `parcial`.
- Si el archivo no existe y la tabla es opcional, registra `no_disponible` y **no marques ausencias**.
- Si el archivo no existe y la tabla es obligatoria, falla el conjunto, no la corrida completa.

Esto no garantiza una transacción entre archivos; reduce el riesgo. El solape y la reconciliación corrigen la mayoría de las lecturas a medias.

### 7.7 Marca de agua y ventana

La marca de agua se guarda en `dbisam_sync_estado.marca_agua` como `TIMESTAMP` local.

`ahora_local` debe calcularse con la zona de la ferretería, no con la del contenedor: `datetime.now(ZONA_HORARIA_VENTAS).replace(tzinfo=None)`. Si el contenedor corre en UTC y usas `datetime.now()` a secas, la detección de atraso se desvía varias horas.

Definiciones:

```python
def calcular_ventana(
    marca_agua: datetime | None,
    solape_dias: int,
    recuperacion_dias: int,
    ahora_local: datetime,
) -> tuple[datetime | None, datetime | None]:
    if marca_agua is None:
        return None, None  # carga completa
    desde = marca_agua - timedelta(days=solape_dias)
    atraso = ahora_local - marca_agua
    if atraso > timedelta(hours=24):
        desde = marca_agua - timedelta(days=recuperacion_dias)
    return desde, None
```

Reglas:

- **Nunca** uses `datetime.now()` para acotar la fuente. `ahora_local` es solo para detectar atraso; la ventana se calcula desde la marca de agua leída del origen.
- La marca de una corrida de ventas es `max(max(emitida_en), max(fecha_operacion))` de las filas leídas, ignorando `None`. Si el reloj de A2 está adelantado, la marca también lo estará; el solape absorbe el desfase.
- Si la corrida no leyó nada, la marca no avanza.
- Si el destino está vacío (`SELECT COUNT(*) FROM dbisam_venta = 0`) o no hay fila de estado, se fuerza carga completa aunque exista marca.
- Si la última reconciliación supera `DBISAM_SYNC_RECONCILIACION_HORAS`, la corrida `auto` hace reconciliación completa.

### 7.8 Carga incremental de ventas

Algoritmo obligatorio:

```
1. Leer TODAS las cabeceras tipo 11 (y 6 si compras) con los campos del Anexo A.
2. Leer TODAS las líneas tipo 11 (y 6) con los campos del Anexo A.
3. Si la marca es NULL:
     cabeceras_seleccionadas = todas
     lineas_seleccionadas = todas
   Si no:
     desde = marca - solape
     ids_por_emision = {(c.id, c.tipo) | c.emitida_en >= desde}
     # Si emitida_en es NULL, usa fecha_emision; si ambas faltan, no lo selecciones
     # por emisión: una línea con fecha reciente lo arrastra por ids_por_fecha.
     ids_por_fecha   = {(l.id_operacion, l.tipo_operacion)
                        | l.fecha_operacion >= desde}
     ids = ids_por_emision | ids_por_fecha
     cabeceras_seleccionadas = [c for c in cabeceras if (c.id, c.tipo) in ids]
     lineas_seleccionadas = [
         l for l in lineas
         if (l.id_operacion, l.tipo_operacion) in ids
     ]
       # NO filtres las líneas por fecha: una línea nueva de una venta vieja
       # debe entrar completa; la cabecera ya fue seleccionada por emisión.
       # ids_por_fecha se calcula con las fechas de las líneas, no con una
       # columna inventada en la cabecera.
4. Validar y normalizar; registrar incidencias; no abortar por una fila.
5. Upsert de cabeceras y líneas en una sola transacción.
6. Recalcular dbisam_venta.fecha_operacion de las operaciones afectadas.
7. Actualizar la marca de agua.
```

Por qué se seleccionan todas las líneas de una cabecera seleccionada: una venta vieja puede recibir una línea nueva con fecha vieja. Si filtraras las líneas por `fecha_operacion >= desde`, esa línea se perdería. La cabecera se detecta por emisión y arrastra todas sus líneas.

Aclaración de rendimiento: DBISAM no ofrece un índice consultable desde archivo; el ETL recorre el `.dat` completo aunque la ventana sea de 7 días. El ahorro del incremental está en las **escrituras, validaciones y reconciliaciones**, no en el parseo. No prometas lecturas parciales del archivo.

Por qué se incluye `ids_por_fecha`: una línea nueva con fecha reciente pero cabecera con emisión vieja (caso raro) también debe entrar.

Recálculo de `fecha_operacion` (después del upsert de líneas, en la misma transacción):

```sql
WITH fechas AS (
    SELECT id_operacion, tipo_operacion,
           MIN(fecha_operacion) AS minima,
           COUNT(DISTINCT fecha_operacion) AS distintas,
           COUNT(*) FILTER (WHERE fecha_operacion IS NULL) AS nulas
      FROM dbisam_venta_linea
     WHERE presente_origen
       AND estado = 1
       AND (id_operacion, tipo_operacion) IN (...)
     GROUP BY id_operacion, tipo_operacion
)
UPDATE dbisam_venta v
   SET fecha_operacion = CASE
           WHEN f.distintas = 1 AND f.nulas = 0 THEN f.minima
           ELSE NULL
       END,
       actualizado_en = CURRENT_TIMESTAMP
  FROM fechas f
 WHERE v.id_operacion = f.id_operacion
   AND v.tipo = f.tipo_operacion;
```

Las operaciones seleccionadas que no tengan ninguna línea vigente se ponen en `NULL` con un `UPDATE` aparte. No inventes una fecha a partir de `fecha_emision`.

### 7.9 Catálogo, existencias, precios, proveedores y tasas

Son conjuntos completos y pequeños. En cada corrida:

1. Leer el archivo completo.
2. Validar claves únicas. Si hay duplicados, registrar incidencia y conservar la última fila leída; no abortar el catálogo completo. **Deduplica en memoria por PK antes de escribir**: PostgreSQL rechaza un mismo `ON CONFLICT` dos veces en el mismo lote.
3. Upsert por clave.
4. Marcar `presente_origen = false` para las filas que no aparecieron **solo si la lectura fue completa y estable**. Si el archivo faltaba o cambió durante la lectura, no marques nada.
5. Confirmar en una transacción.

Reglas específicas:

- `SinvDep`: la PK es `(codigo, deposito, lote)`. Si el origen trae `FT_LOTE` nulo, usa `''`. Si aparecen dos filas para la misma terna, es incidencia; no sumes a ciegas.
- `Sinventario`: si `FI_CATEGORIA` no existe en `Scategoria`, no inventes la descripción; la lectura usará el texto `Categoría {codigo} (sin descripción)`.
- `a2InvCostosPrecios`: `FIC_CODEITEM` puede no existir en `Sinventario`; se guarda igual y la lectura lo ignora si no hay producto.
- `Sproveedor`/`Sprovinvent`: relaciones sin proveedor se guardan y se reportan; no se borran.
- `Smoneda`: `FM_FACTOR` puede ser 0 o negativo; se guarda, pero la lectura exige `factor > 0` y falla explícitamente si no hay tasa válida, como hoy. `FM_CODE` se convierte a entero para la PK; si no es numérico, es incidencia y la fila no se guarda.
- `Sdepositos`: `FDP_CODIGO` se convierte a entero; un código no numérico es incidencia y no se guarda.
- Si una tabla opcional no está disponible, su conjunto queda `no_disponible` y las demás siguen.

### 7.10 Anulaciones

`Anulaciones/SOperacionInv` es pequeña (2.372 filas). Se refresca completa en cada corrida:

1. Leer `FTI_AUTOINCREMENT`, `FTI_TIPO`.
2. Upsert por `(id_operacion, tipo)`.
3. Marcar ausentes solo si la lectura fue completa y estable.
4. No exigir cabecera: 141 referencias históricas no la tienen. Se guardan y se cuentan en el resumen; no son un error de la corrida.

La lectura de ventas usa `NOT EXISTS` contra esta tabla. No guardes un flag `anulada` en `dbisam_venta`: se desincronizaría.

### 7.11 Reconciliación

La reconciliación es una lectura completa que corrige lo que el incremental no puede ver: ventas retroactivas con emisión vieja, ediciones sin cambio de fecha, anulaciones nuevas o retiradas, y filas borradas en A2.

Frecuencia:

- `auto`: si la última reconciliación supera `DBISAM_SYNC_RECONCILIACION_HORAS` (168 h por defecto), ejecuta reconciliación.
- Manual: `--modo reconciliacion`.
- Después de una caída de más de 24 h: la ventana de recuperación amplía el incremental, pero la reconciliación completa se recomienda igual.

Algoritmo:

```
1. Leer todas las filas de la tabla.
2. Verificar que la lectura fue completa y estable (marcas iguales).
3. Upsert de todas las filas.
4. En la misma transacción, marcar presente_origen = false
   para las claves que existen en el destino y no aparecieron en la lectura.
5. No borrar filas. No borrar incidencias históricas.
6. Actualizar ultima_reconciliacion.
```

Regla de oro: **una carga parcial nunca marca ausencias**. Solo una lectura completa y estable puede hacerlo. Si hay duda, deja `presente_origen` como estaba y registra `parcial`.

Para las tablas de catálogo, la “reconciliación” es la carga completa de cada corrida; no necesitan un modo separado.

### 7.12 Upsert idempotente

Patrón para ventas:

```sql
INSERT INTO dbisam_venta (
    id_operacion, tipo, documento, estado, visible, total_neto,
    factor_referencia, fecha_emision, hora_emision, emitida_en,
    fecha_factura, deposito_origen, presente_origen, actualizado_en
)
VALUES %s
ON CONFLICT (id_operacion, tipo) DO UPDATE SET
    tipo = EXCLUDED.tipo,
    documento = EXCLUDED.documento,
    estado = EXCLUDED.estado,
    visible = EXCLUDED.visible,
    total_neto = EXCLUDED.total_neto,
    factor_referencia = EXCLUDED.factor_referencia,
    fecha_emision = EXCLUDED.fecha_emision,
    hora_emision = EXCLUDED.hora_emision,
    emitida_en = EXCLUDED.emitida_en,
    fecha_factura = EXCLUDED.fecha_factura,
    deposito_origen = EXCLUDED.deposito_origen,
    presente_origen = TRUE,
    actualizado_en = CURRENT_TIMESTAMP
WHERE (
    dbisam_venta.tipo,
    dbisam_venta.documento,
    dbisam_venta.estado,
    dbisam_venta.visible,
    dbisam_venta.total_neto,
    dbisam_venta.factor_referencia,
    dbisam_venta.fecha_emision,
    dbisam_venta.hora_emision,
    dbisam_venta.emitida_en,
    dbisam_venta.fecha_factura,
    dbisam_venta.deposito_origen,
    dbisam_venta.presente_origen
) IS DISTINCT FROM (
    EXCLUDED.tipo,
    EXCLUDED.documento,
    EXCLUDED.estado,
    EXCLUDED.visible,
    EXCLUDED.total_neto,
    EXCLUDED.factor_referencia,
    EXCLUDED.fecha_emision,
    EXCLUDED.hora_emision,
    EXCLUDED.emitida_en,
    EXCLUDED.fecha_factura,
    EXCLUDED.deposito_origen,
    TRUE
);
```

- Usa `psycopg2.extras.execute_values(cursor, sql, filas, template=..., page_size=DBISAM_SYNC_LOTE)`.
- No uses `INSERT ... ON CONFLICT DO NOTHING`: no actualizaría cambios.
- No uses `DELETE` + `INSERT` para ventas: rompe la idempotencia y pierde `cargado_en`.
- Para las líneas, la PK es `id_linea`; el `WHERE ... IS DISTINCT FROM` evita escrituras innecesarias.
- Para las tablas de catálogo, la PK es el código; para existencias, la terna; para precios, el código; para tasas, el código.
- Deduplica por PK antes de cada `execute_values`. Si el origen trae dos filas con la misma clave, conserva la última y registra `clave_duplicada`; no dejes que el lote falle completo.

### 7.13 Incidencias

Cada fila inválida se guarda en `dbisam_sync_incidencia` con `id_ejecucion`, `tabla`, `clave`, `motivo`, `datos JSONB`. La corrida continúa. Motivos normalizados:

| Motivo | Cuándo | Acción |
|---|---|---|
| `fecha_invalida` | `None`, `1899-12-30`, fuera de rango | Guardar `NULL`; la fila no entra en reportes por fecha. |
| `linea_sin_cabecera` | `id_operacion` no está en cabeceras | Guardar la línea; la lectura la ignora; incidencia. |
| `linea_sin_operacion` | `FDI_OPERACION_AUTOINCREMENT` nulo | No se guarda; incidencia. |
| `linea_sin_id` | `FDI_AUTOINCREMENT` nulo | No se guarda; incidencia. |
| `documento_incoherente` | Documento de línea ≠ cabecera | Guardar; incidencia. |
| `fechas_distintas` | Líneas vigentes de una venta con fechas distintas | `fecha_operacion = NULL`; incidencia; la venta no se reporta. |
| `clave_duplicada` | Dos filas con la misma PK | Conservar la última; incidencia. |
| `cantidad_invalida` | `NULL`, `NaN`, `Inf` | Guardar `NULL`; la línea no suma. |
| `producto_sin_catalogo` | `FDI_CODIGO` no está en `Sinventario` | Guardar; la lectura usa “Producto sin catálogo (código)”. |
| `anulacion_sin_cabecera` | Anulación sin cabecera | Guardar; contar en el resumen; no es error. |
| `archivo_inestable` | Marcas cambiaron durante la lectura | No avanzar marca; `parcial`. |
| `tabla_no_disponible` | Archivo opcional ausente | No marcar ausencias; `no_disponible`. |

No corrijas datos a ciegas. Si una fila no se puede interpretar, se guarda lo que se pueda y se registra el motivo.

### 7.14 Bloqueo y concurrencia

- Lock de sesión: `SELECT pg_try_advisory_lock(hashtext('ferreteria.dbisam_sync'));`
- Si devuelve `false`, el CLI termina con código `0` y mensaje “ya hay una sincronización en curso”; no es un error.
- Libera con `pg_advisory_unlock(hashtext(...))` en `finally`; al cerrar la conexión también se libera.
- No uses un lock de transacción si la corrida abarca varias transacciones.
- El lock evita que dos workers o un cron solapado escriban a la vez. No evita que A2 escriba; para eso están las marcas y el solape.

### 7.15 Rendimiento

- Lotes de 2.000 filas; ajusta con `DBISAM_SYNC_LOTE`.
- `execute_values`, no `executemany` fila por fila.
- Una transacción por conjunto, no por fila.
- Índices creados antes de la primera carga; si la carga inicial es muy grande, considera crearlos después y recrearlos, pero con 50k/107k no es necesario.
- No ejecutes `ANALYZE` con `app_ferreteria`: no es dueño de las tablas y PostgreSQL no se lo permite. Deja que autovacuum lo haga o pide al DBA un `ANALYZE` manual después de la carga inicial. Si se necesita automatizar, usa una función `SECURITY DEFINER` propiedad de la cuenta administrativa; no le des ownership de las tablas al rol de la aplicación.
- Tiempo objetivo: incremental < 5 min; completa < 30 min; lectura de dashboard < 500 ms p95.
- No leas el archivo dos veces por tabla. Una lectura, varias fases en memoria.

### 7.16 Seguridad y retención

- El ETL usa `DATABASE_URL_RAG`, nunca `ADMIN_DATABASE_URL`.
- No registres contraseñas, cadenas DSN ni contenido completo de filas en logs.
- Las incidencias pueden contener códigos y documentos; no incluyas datos personales de proveedores en `datos` si no son necesarios.
- Retención: incidencias 90 días; ejecuciones 365 días. Un `DELETE` programado por el mismo ETL, con índice por fecha.
- El subproceso no acepta entrada del usuario; no hay inyección de SQL. Aun así, todos los valores van parametrizados.

---

## 8. Migración `32_0`

### 8.1 Registro

`scripts/aplicar_migracion.py` es global: el número `32_0` es el siguiente libre (RAG va por `17_0`, usuarios por `31_0`).

Agrega:

```python
MIGRACIONES = {
    # ...
    "31_0": ("database_url_usuarios", "ferreteria_usuarios"),
    "32_0": ("database_url_rag", "ferreteria_rag"),
}
```

y el modo de baja:

```python
argumentos.add_argument(
    "--baja",
    action="store_true",
    help="elimina la migracion en lugar de aplicarla",
)
argumentos.add_argument(
    "--confirmar",
    action="store_true",
    help="confirma que la baja eliminara datos",
)
# ...
if opciones.baja and not opciones.confirmar:
    print(
        "La baja elimina las tablas dbisam_* y sus datos. "
        "Repita con --confirmar si hizo un respaldo.",
        file=sys.stderr,
    )
    return 2

nombre_sql = (
    f"eliminar_migracion_{opciones.version}.sql"
    if opciones.baja
    else f"migracion_{opciones.version}.sql"
)
sql = RAIZ / "scripts" / nombre_sql
```

Comandos:

```powershell
venv\Scripts\python.exe scripts\aplicar_migracion.py 32_0
venv\Scripts\python.exe scripts\aplicar_migracion.py 32_0 --baja --confirmar
```

### 8.2 Script de subida

`scripts/migracion_32_0.sql` debe ser idempotente y contener el DDL del **Anexo A**. Requisitos:

- `CREATE TABLE IF NOT EXISTS` para todas las tablas.
- `CREATE INDEX IF NOT EXISTS`.
- `COMMENT ON TABLE` y `COMMENT ON COLUMN` para las columnas no obvias.
- `GRANT` explícito a `app_ferreteria`.
- Sin `DROP` de tablas existentes.
- Sin datos de ejemplo.
- Encabezado con el comando de aplicación, como `migracion_17_0.sql`.

### 8.3 Script de baja

`scripts/eliminar_migracion_32_0.sql` debe contener el **Anexo B**. Requisitos:

- `DROP TABLE IF EXISTS` en orden inverso al de dependencias.
- Sin `CASCADE`: si algo depende de las tablas, la baja falla y se revisa a mano.
- Encabezado de advertencia: elimina datos; hacer `pg_dump` antes.
- No borra datos de A2 (solo lee).
- No toca `usuarios`, `bitacora`, `productos` ni ninguna tabla del sistema.

### 8.4 Pruebas de migración

1. `tests/unit/test_migracion_32_0.py` (sin PostgreSQL):
   - `"32_0"` está en `MIGRACIONES` y apunta a `database_url_rag`.
   - `--baja` y `--confirmar` existen en `aplicar_migracion.py`.
   - Cada `CREATE TABLE IF NOT EXISTS dbisam_` del Anexo A aparece en `init.sql`.
   - Cada tabla tiene un `DROP TABLE IF EXISTS` en el Anexo B.
   - Cada tabla tiene `GRANT` a `app_ferreteria`.
2. `tests/integration/test_migracion_32_0.py` (con PostgreSQL):
   - Aplica la migración dos veces sobre la base de prueba; no falla y no duplica objetos.
   - Verifica columnas, PK, índices y permisos.
   - Ejecuta el script de baja dentro de una transacción y hace `ROLLBACK`; verifica que las tablas desaparecen y vuelven al revertir. No destruye la base de prueba.
   - Después de la baja, vuelve a aplicar la migración y confirma que el esquema queda igual.

---

## 9. Lectura desde PostgreSQL

### 9.1 Banderas y despacho

Dos banderas independientes permiten una migración por partes:

- `FUENTE_VENTAS=postgres`: dashboard, estadísticas, Excel y las funciones de ventas del chat.
- `FUENTE_CATALOGO=postgres`: catálogo, existencias, precios, proveedores, tasas y el resumen de inventario del chat.

Con ambas en `dbisam` (valor por defecto) nada cambia. Con una en `postgres`, solo ese dominio usa el espejo; la otra sigue leyendo archivos. Esto permite comparar y revertir sin mezclar. Ojo: el detalle de ventas y los rankings necesitan nombres y stock del catálogo; si `FUENTE_VENTAS=postgres` y `FUENTE_CATALOGO=dbisam`, la ruta DBISAM debe seguir disponible. En la fase 2 conviene activar ambas o mantener la copia montada.

Puntos de despacho:

```python
# app/services/estadisticas_ventas.py
def _usar_postgres_ventas() -> bool:
    return get_settings().fuente_ventas == "postgres"

def obtener_estadisticas(desde, hasta, *, incluir_productos=False):
    if _usar_postgres_ventas():
        from app.services import ventas_postgres
        return ventas_postgres.obtener_estadisticas(
            desde, hasta, incluir_productos=incluir_productos
        )
    # ... implementacion DBISAM actual, sin cambios ...
```

Haz lo mismo en `obtener_ventas_detalladas_periodo`, `obtener_resumen_ventas_avanzado` y `obtener_estadisticas_compras`. El despacho va **antes** de cualquier `if not RUTA_DBISAM.is_dir()`; si no, la consulta falla aunque `FUENTE_VENTAS=postgres`. Usa import local para evitar ciclos.

Para el catálogo hay que despachar en **dos** puntos, no solo en `_leer_datos()`: `_cargar_datos()` exige un snapshot DBISAM antes de llamar a `_leer_datos()`, y con `FUENTE_CATALOGO=postgres` ese snapshot puede no existir. Hazlo así:

```python
def _leer_datos() -> dict[str, Any]:
    if get_settings().fuente_catalogo == "postgres":
        from app.services import catalogo_postgres
        return catalogo_postgres.obtener_datos_chat()
    # ... lectura DBISAM actual ...

def _cargar_datos() -> dict[str, Any]:
    if get_settings().fuente_catalogo == "postgres":
        from app.services import catalogo_postgres
        return catalogo_postgres.obtener_datos_chat()
    snapshot = obtener_snapshot_actual()
    if snapshot is None:
        raise FuenteDBISAMNoDisponible(
            "La copia DBISAM todavía no tiene una captura validada."
        )
    return _cargar_datos_cache(snapshot.capturado_en)

def obtener_catalogo_actual() -> dict[str, Any]:
    if get_settings().fuente_catalogo == "postgres":
        from app.services import catalogo_postgres
        return catalogo_postgres.obtener_datos_chat()
    return _leer_datos()
```

Así todas las funciones del chat que consumen `_cargar_datos()` siguen igual y el chat no falla por no tener snapshot cuando la fuente es PostgreSQL. `catalogo_postgres` debe tener su propio cache (por ejemplo, `lru_cache` con la marca de `dbisam_sync_estado.ultima_carga`) para no consultar PostgreSQL en cada mensaje.

No cambies los esquemas Pydantic de respuesta. `fuente` y `snapshot` se llenan distinto, pero la forma es la misma.

### 9.2 Ventas: consultas de equivalencia

La lectura desde PostgreSQL debe reproducir los filtros de la sección 4.2. Usa CTE para no repetir la lógica.

#### Resumen y tendencia

```sql
WITH ventas_vigentes AS (
    SELECT v.id_operacion, v.total_neto, v.fecha_operacion
      FROM dbisam_venta v
     WHERE v.tipo = 11
       AND v.estado = 1
       AND v.visible
       AND v.presente_origen
       AND v.fecha_operacion BETWEEN %(desde)s AND %(hasta)s
       AND EXISTS (
           SELECT 1
             FROM dbisam_venta_linea l
            WHERE l.id_operacion = v.id_operacion
              AND l.tipo_operacion = v.tipo
              AND l.estado = 1
              AND l.presente_origen
       )
       AND NOT EXISTS (
           SELECT 1
             FROM dbisam_anulacion a
            WHERE a.id_operacion = v.id_operacion
              AND a.tipo = 11
              AND a.presente_origen
       )
),
unidades AS (
    SELECT l.id_operacion, l.tipo_operacion, SUM(l.cantidad) AS unidades
      FROM dbisam_venta_linea l
      JOIN ventas_vigentes v
        ON v.id_operacion = l.id_operacion
       AND v.tipo = l.tipo_operacion
     WHERE l.tipo_operacion = 11
       AND l.estado = 1
       AND l.presente_origen
     GROUP BY l.id_operacion, l.tipo_operacion
)
SELECT COUNT(*) AS ventas_validas,
       COALESCE(SUM(v.total_neto), 0) AS total_neto,
       COALESCE(SUM(u.unidades), 0) AS unidades_netas
  FROM ventas_vigentes v
  LEFT JOIN unidades u
    ON u.id_operacion = v.id_operacion
   AND u.tipo_operacion = v.tipo;
```

- `ventas_validas` cuenta cabeceras con al menos una línea vigente, igual que el código actual.
- `total_neto` suma `FTI_TOTALNETO` una vez por cabecera.
- `unidades_netas` suma cantidades de líneas.

Tendencia: agrupa por `fecha_operacion` (día), `date_trunc('week', fecha_operacion)::date` (semana, lunes) o `date_trunc('month', fecha_operacion)::date` (mes). Genera los períodos vacíos en Python con la misma función `_seleccionar_agrupacion` y `_siguiente_periodo` del código actual, para no cambiar la forma de la respuesta.

#### Rankings

```sql
WITH lineas AS (
    SELECT l.codigo, SUM(l.cantidad) AS unidades
      FROM dbisam_venta_linea l
      JOIN dbisam_venta v ON v.id_operacion = l.id_operacion AND v.tipo = l.tipo_operacion
     WHERE l.tipo_operacion = 11
       AND l.estado = 1
       AND l.presente_origen
       AND v.tipo = 11
       AND v.estado = 1
       AND v.visible
       AND v.presente_origen
       AND v.fecha_operacion BETWEEN %(desde)s AND %(hasta)s
       AND NOT EXISTS (
           SELECT 1 FROM dbisam_anulacion a
            WHERE a.id_operacion = v.id_operacion
              AND a.tipo = 11
              AND a.presente_origen
       )
     GROUP BY l.codigo
    HAVING SUM(l.cantidad) > 0
)
SELECT l.codigo,
       COALESCE(NULLIF(p.descripcion, ''),
                'Producto sin catálogo (' || l.codigo || ')') AS nombre,
       l.unidades
  FROM lineas l
  LEFT JOIN dbisam_producto p
    ON p.codigo = l.codigo AND p.presente_origen
 ORDER BY l.unidades DESC, lower(nombre), l.codigo
 LIMIT 5;
```

Para `menos_vendidos`, invierte el orden de unidades y conserva `lower(nombre), codigo` como desempate. Mantén `HAVING SUM(l.cantidad) > 0`: los productos sin ventas no entran en el ranking, solo se cuentan en `productos_sin_ventas`. Para `productos_sin_ventas`:

```sql
SELECT COUNT(*)
  FROM dbisam_producto p
 WHERE p.presente_origen
   AND COALESCE((
        SELECT SUM(l.cantidad)
          FROM dbisam_venta_linea l
          JOIN dbisam_venta v ON v.id_operacion = l.id_operacion AND v.tipo = l.tipo_operacion
         WHERE l.codigo = p.codigo
           AND l.tipo_operacion = 11
           AND l.estado = 1
           AND l.presente_origen
           AND v.tipo = 11
           AND v.estado = 1
           AND v.visible
           AND v.presente_origen
           AND v.fecha_operacion BETWEEN %(desde)s AND %(hasta)s
           AND NOT EXISTS (
               SELECT 1 FROM dbisam_anulacion a
                WHERE a.id_operacion = v.id_operacion
                  AND a.tipo = 11
                  AND a.presente_origen
           )
   ), 0) <= 0;
```

Si el volumen crece, reescribe con un `LEFT JOIN` y `GROUP BY`; con 7.834 productos y 107k líneas, la subconsulta es aceptable, pero mide.

#### Detalle de ventas

Trae las filas crudas y normaliza en Python con la función compartida. No reimplementes la fórmula en SQL en la primera versión.

```sql
SELECT l.fecha_operacion AS fecha_venta,
       v.documento,
       l.codigo,
       COALESCE(NULLIF(p.descripcion, ''),
                'Producto ' || l.codigo) AS nombre,
       l.cantidad AS cantidad_vendida,
       stock.stock AS cantidad_actual,
       stock.filas AS filas_existencia,
       l.precio_con_descuento AS precio_final_bruto,
       v.factor_referencia,
       pr.costo_actual_ext,
       pr.p01_sin_impuesto,
       pr.p01_total_ext
  FROM dbisam_venta_linea l
  JOIN dbisam_venta v ON v.id_operacion = l.id_operacion AND v.tipo = l.tipo_operacion
  LEFT JOIN dbisam_producto p
    ON p.codigo = l.codigo AND p.presente_origen
  LEFT JOIN dbisam_precio pr
    ON pr.codigo = l.codigo AND pr.presente_origen
  LEFT JOIN (
        SELECT codigo,
               COUNT(*) AS filas,
               CASE
                   WHEN COUNT(*) FILTER (WHERE existencia IS NULL) > 0 THEN NULL
                   ELSE MAX(existencia)
               END AS stock
          FROM dbisam_existencia
         WHERE presente_origen
         GROUP BY codigo
  ) stock ON stock.codigo = l.codigo
 WHERE l.tipo_operacion = 11
   AND l.estado = 1
   AND l.presente_origen
   AND v.tipo = 11
   AND v.estado = 1
   AND v.visible
   AND v.presente_origen
   AND v.fecha_operacion BETWEEN %(desde)s AND %(hasta)s
   AND NOT EXISTS (
       SELECT 1 FROM dbisam_anulacion a
        WHERE a.id_operacion = v.id_operacion
          AND a.tipo = 11
          AND a.presente_origen
   )
   AND l.cantidad > 0
 ORDER BY l.id_linea;
```

El código actual no ordena el detalle: lo devuelve en el orden en que aparecen las líneas. `ORDER BY l.id_linea` reproduce ese orden de forma estable. Si el Excel debe mantener otro orden, ajústalo en Python y no en la consulta.

Luego, en Python:

- Si `stock.filas > 1`, lanza `FuenteDBISAMNoDisponible` (el catálogo actual no agrega filas duplicadas).
- Si `p.codigo` es `NULL`, omite la línea y registra la incidencia. No inventes un nombre ni un stock.
- `precio_final, precio_lista, precio_final_es_usd = normalizar_precios_usd(precio_final_bruto, p01_sin_impuesto, p01_total_ext, factor_referencia)`.
- `precio_unidad_bcv_dbisam = p01_total_ext` si `> 0`, si no `None`.
- `precio_base = costo_actual_ext` si `> 0`, si no `None`.
- `cantidad_actual` es `stock` o `None`; nunca 0 por ausencia.
- `porcentaje_descuento = 0` si `precio_lista is None`; si no, `(precio_lista - precio_final) / precio_lista`.
- Descarta `precio_final <= 0`, igual que hoy.
- Redondea a 2 decimales solo al construir la respuesta.

Extrae `normalizar_precios_usd` de `estadisticas_ventas._normalizar_precios_usd` a `app/services/ventas_precios.py` y úsala desde ambos lados. Conserva exactamente las ramas, incluido `math.sqrt(factor)` y el umbral de precio ingresado en USD.

### 9.3 Resumen avanzado y compras

#### Resumen avanzado

Reutiliza la CTE `ventas_vigentes` sin el filtro de fechas para calcular `ultima_fecha_copia` y `ultima_venta` globales:

```sql
WITH ventas AS (
    SELECT v.id_operacion, v.documento, v.total_neto, v.fecha_operacion
      FROM dbisam_venta v
     WHERE v.tipo = 11
       AND v.estado = 1
       AND v.visible
       AND v.presente_origen
       AND EXISTS (
           SELECT 1 FROM dbisam_venta_linea l
            WHERE l.id_operacion = v.id_operacion
              AND l.tipo_operacion = v.tipo
              AND l.estado = 1
              AND l.presente_origen
       )
       AND NOT EXISTS (
           SELECT 1 FROM dbisam_anulacion a
            WHERE a.id_operacion = v.id_operacion
              AND a.tipo = v.tipo
              AND a.presente_origen
       )
)
SELECT id_operacion, documento, total_neto, fecha_operacion
  FROM ventas
 ORDER BY fecha_operacion DESC NULLS LAST, id_operacion DESC
 LIMIT 1;
```

Luego, en Python:

- `ultima_fecha_copia = MAX(fecha_operacion)` de todas las ventas vigentes; `None` si no hay.
- `ultima_venta` es la operación con esa fecha y **mayor `id_operacion`**; no la primera que devuelva el motor.
- Para el período, reutiliza la misma CTE con `fecha_operacion BETWEEN` y calcula `ventas_validas`, `total_neto`, `ticket_promedio = total / ventas`, `promedio_diario_calendario = total / días del rango`, `promedio_diario_activo = total / días con ventas`, `dias_con_ventas`, `venta_mas_alta` y `venta_mas_baja`.
- Desempates de extremos: `(total_neto, fecha, id)` como el código actual. Redondea a 2 decimales al armar la respuesta.

#### Compras

Misma forma que ventas, con `tipo = 6` y sin `dbisam_anulacion`:

```sql
SELECT v.id_operacion, v.documento, v.total_neto, v.fecha_operacion,
       l.codigo, l.cantidad
  FROM dbisam_venta v
  JOIN dbisam_venta_linea l
    ON l.id_operacion = v.id_operacion
   AND l.tipo_operacion = v.tipo
 WHERE v.tipo = 6
   AND v.estado = 1
   AND v.visible
   AND v.presente_origen
   AND l.tipo_operacion = 6
   AND l.estado = 1
   AND l.presente_origen;
```

`compras_validas` cuenta cabeceras con al menos una línea vigente; `total_neto` suma `FTI_TOTALNETO` una vez por cabecera; `unidades` suma `FDI_CANTIDAD`. `ultima_compra` y `ultima_fecha_compra` se calculan globalmente, con la misma regla de desempate que ventas. No uses `fecha_emision` para compras.

### 9.4 Catálogo y chat: forma exacta

`catalogo_postgres.obtener_datos_chat()` debe devolver el mismo diccionario que `chat_dbisam._leer_datos()`:

```python
{
    "productos": [
        {
            "codigo": str,
            "nombre": str,
            "categoria": str,
            "marca": str,
            "stock": float | None,
            "precio_usd": float | None,
            "precio_bs": float | None,
            "precio_bs_con_iva": float | None,
            "exento_iva": bool,
            "iva_porcentaje": float,
        },
        ...
    ],
    "categorias": list[str],
    "tasa_paralelo": float | None,
    "precios_disponibles": bool,
    "proveedores": dict[str, dict[str, str]],  # incluye "codigo" y "correo"
    "proveedores_por_producto": dict[str, list[str]],  # codigo casefold -> codigos de proveedor
    "proveedores_disponibles": bool,
    "fecha_archivo_copia": datetime | None,
    "ultima_fecha_venta": date | None,
    "ultima_fecha_venta_disponible": bool,
    "resumen": {
        "productos_catalogo": int,
        "productos_con_existencia": int,
        "productos_sin_fila_existencia": int,
        "unidades_registradas": float,
    },
    "deposito": str | None,
    "corte": str,
}
```

Validaciones de paridad (antes de construir el diccionario). Si alguna devuelve filas, lanza `FuenteDBISAMNoDisponible` con un mensaje equivalente al actual; no sirvas datos parciales al chat:

- Código de producto vacío: `dbisam_producto.codigo = ''`.
- Código de categoría vacío en `dbisam_categoria`.
- Fila de existencia con `codigo` que no existe en `dbisam_producto` (presente).
- Fila de existencia con `existencia IS NULL`.
- Más de una fila de existencia para el mismo `codigo` (incluye varios lotes o depósitos).
- Más de un `deposito` distinto en `dbisam_existencia` (presente).

En SQL, las dos últimas se detectan con `GROUP BY codigo HAVING COUNT(*) > 1` y `COUNT(DISTINCT deposito) > 1`; las demás con un `LEFT JOIN` o un `COUNT(*) FILTER`. Con los datos actuales todas pasan.

Consultas base:

```sql
SELECT p.codigo, p.descripcion, p.categoria_codigo, p.marca,
       c.descripcion AS categoria_descripcion,
       stock.stock,
       pr.costo_actual_ext, pr.p01_sin_impuesto, pr.p01_total, pr.p01_total_ext,
       pr.iva_activo, pr.iva_exento, pr.iva_monto
  FROM dbisam_producto p
  LEFT JOIN dbisam_categoria c
    ON c.codigo = p.categoria_codigo AND c.presente_origen
  LEFT JOIN (
        SELECT codigo,
               COUNT(*) AS filas,
               CASE
                   WHEN COUNT(*) FILTER (WHERE existencia IS NULL) > 0 THEN NULL
                   ELSE MAX(existencia)
               END AS stock
          FROM dbisam_existencia
         WHERE presente_origen
         GROUP BY codigo
  ) stock ON stock.codigo = p.codigo
  LEFT JOIN dbisam_precio pr
    ON pr.codigo = p.codigo AND pr.presente_origen
 WHERE p.presente_origen
 ORDER BY lower(COALESCE(NULLIF(p.descripcion, ''), 'Producto ' || p.codigo)),
          p.codigo;
```

La última fecha de venta que muestra el chat se calcula aparte, sobre líneas y no sobre cabeceras:

```sql
SELECT MAX(fecha_operacion) AS ultima
  FROM dbisam_venta_linea
 WHERE tipo_operacion = 11
   AND estado = 1
   AND presente_origen;
```

Reglas de forma:

- `nombre`: `descripcion` o `Producto {codigo}`.
- `categoria`: `categoria_descripcion`; si el código existe pero no la descripción, `Categoría {codigo} (sin descripción)`; si no hay código, `""`.
- `stock`: si hay exactamente una fila presente, su `existencia`; si no hay filas, `None`; si hay más de una, **error** (`FuenteDBISAMNoDisponible`), igual que hoy. No conviertas ausencia en cero ni sumes filas duplicadas sin una decisión de negocio.
- `precio_usd`: `p01_total_ext` si es finito y `> 0`; si no, `None`.
- `precio_bs`: `p01_sin_impuesto` si es finito y `> 0`; si no, `None`.
- `precio_bs_con_iva`: `p01_total` si es finito y `> 0`; si no, `None`.
- `exento_iva`: `iva_exento`.
- `iva_porcentaje`: `0` si exento; si no, `iva_monto` si es finito y `> 0`, si no `16.0`.
- `precios_disponibles`: `True` si el conjunto `precios` terminó `ok` en la última corrida (`dbisam_sync_estado`), aunque la tabla no tenga filas. Si el archivo faltaba o la lectura falló, `False`. Es el equivalente a que `a2InvCostosPrecios.dat` exista y se pueda leer.
- `proveedores`: `{codigo: {codigo, nombre, telefono, correo, contacto, rif}}`. La clave de correo es **`correo`**, no `email`, y el diccionario incluye `codigo`. Si la descripción viene vacía, `nombre` usa el código, igual que hoy. Es la forma que consume `chat_dbisam`; no la cambies sin actualizar el chat y sus pruebas.
- `proveedores_por_producto`: código de producto **en `casefold`** → lista de **códigos de proveedor**, en el orden en que aparecen en `Sprovinvent`, sin duplicados. No son nombres ni están ordenados alfabéticamente. Se omiten las relaciones cuyo proveedor no exista.
- `proveedores_disponibles`: `True` solo si el conjunto `proveedores` terminó `ok` en la última corrida (ambos archivos legibles); si falta `Sproveedor.dat` o `Sprovinvent.dat`, `False`. No lo deduzcas de que el diccionario esté vacío.
- `tasa_paralelo`: factor de la única fila cuya descripción normalizada sea `dolares` y `factor > 0`; si no hay, `None`.
- `fecha_archivo_copia`: `dbisam_sync_estado.ultima_carga` de `ventas` (o el máximo entre conjuntos). Es un `datetime` con zona horaria; no el mtime de un archivo. Esto cambia el texto mostrado respecto de DBISAM, que usaba el mtime más antiguo de cuatro archivos; es un cambio esperado y la prueba de la nota debe reflejarlo.
- `ultima_fecha_venta`: `MAX(fecha_operacion)` de `dbisam_venta_linea` con `tipo_operacion = 11`, `estado = 1` y `presente_origen`; no exige cabecera vigente ni excluye anuladas, igual que `_leer_ultima_fecha_venta_opcional()`. `ultima_fecha_venta_disponible = True` si hay al menos una.
- `deposito`: si hay un solo depósito distinto, su código **como texto** (`str(next(...))`, por ejemplo `"1"`), igual que `_texto(FT_CODIGODEPOSITO)`; si hay varios, el adaptador falla (ver 9.4). Hoy hay uno.
- `corte`: conserva `"Tabla SinvDep"` para no romper la UI ni las pruebas actuales. Si se cambia a `"dbisam_sync_estado"`, actualiza las pruebas y el texto de la pantalla en el mismo cambio.

No agregues campos nuevos al diccionario sin actualizar `chat_dbisam` y sus pruebas; el chat asume esta forma.

### 9.5 Resumen del dashboard

`catalogo_postgres.obtener_resumen_dashboard()` debe devolver la misma forma que `chat_dbisam.obtener_resumen_dashboard()`. Reutiliza el diccionario de `obtener_datos_chat()` y replica el cálculo actual:

- `productos_con_existencia_positiva`: stock `> 0`.
- `productos_agotados`: stock `== 0`.
- `productos_con_existencia_negativa`: stock `< 0`.
- `productos_mayor_existencia`: top 5 por stock, luego “Otros productos” si hay más.
- `existencias_por_categoria`: agrupa por categoría, suma unidades y cuenta referencias; `Sin categoría` para vacío.
- `unidades_positivas_registradas`.
- `resumen` del catálogo.

Ordena igual que hoy: unidades descendentes y nombre `casefold`/`lower`, luego código.

### 9.6 Metadatos de corte

La respuesta de estadísticas incluye:

```python
"fuente": "PostgreSQL · espejo DBISAM",
"snapshot": {
    "estado": "disponible" | "desactualizada" | "no_disponible",
    "fecha_actualizacion": ultima_carga.isoformat(),
    "antiguedad_segundos": int,
},
```

- `disponible`: última corrida `ok`.
- `desactualizada`: última corrida `parcial` o `error`, igual que `dbisam_snapshot.obtener_metadatos()` cuando falla el refresco. Conserva el mensaje actual “falló el último refresco”.
- `no_disponible`: no hay fila de estado o el ETL nunca corrió.
- `fecha_actualizacion` y `antiguedad_segundos` conservan la forma de `dbisam_snapshot.obtener_metadatos()`: la primera es una cadena ISO o `None`, el segundo un entero o `None`.
- La antigüedad de 24 h **no** cambia `estado`: se advierte aparte en la nota con `antiguedad_segundos > 86_400` (“La última sincronización tiene más de 24 horas.”). Así no se reutiliza el mensaje de “falló el refresco” para dos causas distintas.

`chat_dbisam.obtener_resumen_dashboard()` y `obtener_nota_corte_datos()` llaman directamente a `obtener_metadatos_snapshot()`. Con `FUENTE_CATALOGO=postgres` eso devolvería `no_disponible` aunque el espejo esté sano. Crea `catalogo_postgres.obtener_metadatos()` con la misma forma (estado, fecha_actualizacion, antiguedad_segundos) a partir de `dbisam_sync_estado`, y despacha también esa llamada. Usa como `fecha_actualizacion` el **mínimo** `ultima_carga` entre los conjuntos que alimentan el catálogo (`catalogo`, `existencias`, `precios`); si alguno está `no_disponible`, el estado es `no_disponible`. No mezcles con `ventas`.

```python
def _obtener_metadatos() -> dict[str, Any]:
    if get_settings().fuente_catalogo == "postgres":
        from app.services import catalogo_postgres
        return catalogo_postgres.obtener_metadatos()
    return obtener_metadatos_snapshot()
```

Sustituye las llamadas directas en `obtener_resumen_dashboard()` y `obtener_nota_corte_datos()`. No cambies la forma del diccionario. En el texto de la nota, cambia “Snapshot DBISAM publicado” por “Última sincronización PostgreSQL” cuando la fuente sea `postgres`; es una etiqueta, no un dato. Si `desactualizada`, conserva el mensaje de fallo; si solo es antigua, agrega la advertencia de 24 h sin reutilizar ese mensaje.

La `nota` debe decir que la fuente es el espejo PostgreSQL y que el corte es la última sincronización; conserva la advertencia de que `FTI_TOTALNETO` no es el dinero cobrado.

### 9.7 Rendimiento y planes

- Ejecuta `EXPLAIN (ANALYZE, BUFFERS)` de las consultas de resumen, ranking y detalle con un rango de un mes y de un año.
- Si el planificador no usa los índices parciales, agrega `presente_origen` en la consulta (ya está) y verifica que el índice exista.
- Evita `SELECT *`; pide solo las columnas que la respuesta usa.
- Para el detalle de un año completo (decenas de miles de filas), pagina o exporta en streaming; el Excel actual ya materializa la lista, así que mantén el mismo límite de 10 años y mide.
- Cachea el catálogo del chat igual que hoy (el `lru_cache` de `chat_dbisam`); no consultes PostgreSQL por cada mensaje.

---

## 10. API y UI

### 10.1 Estado y ejecución manual

Agrega `app/api/v1/sincronizacion.py` (o integrate en `inventario.py` si el equipo prefiere menos routers):

| Método | Ruta | Permiso | Respuesta |
|---|---|---|---|
| `GET` | `/api/v1/sincronizacion/dbisam/estado` | `requiere_admin` | Estado por conjunto, marca de agua, última carga, atraso, incidencias recientes |
| `POST` | `/api/v1/sincronizacion/dbisam` | `requiere_admin` | `202` con `ejecucion_id` o `409` si hay una corrida en curso |

Requisitos:

- CSRF de doble envío (`X-CSRF-Token`) y `Origin` según `URL_BASE`; usa `Fipca.pedir` en el frontend.
- El `POST` no ejecuta el ETL en la petición: lanza el subproceso y responde. Si el lock está tomado, `409`.
- Registra el evento en la bitácora con `registrar_evento`: usuario, acción, resultado.
- No expongas rutas, DSN ni contenido de archivos.

### 10.2 Botón de la barra

`templates/_navbar.html` ya tiene un botón `data-sincronizar` con `data-tour="nav-sync"`, pero hoy no tiene manejador. En la fase 4:

- Renderízalo solo si `usuario.rol == "admin"` (o el permiso que se defina). Un usuario no admin no debe ver un botón que devuelve 403.
- En `app/static/js/comun.js`, agrega un manejador que llame al `POST`, muestre un toast de “sincronización iniciada” y consulte el estado cada pocos segundos.
- Mantén el botón accesible: `aria-label`, `title`, estado `disabled` mientras corre.
- Si agregas un paso de tour, actualiza `app/static/js/tour-steps.js` con `data-tour="nav-sync"` y soporte de tema claro/oscuro. Si no agregas paso, no inventes uno.

### 10.3 Sin pantalla nueva en la primera entrega

No crees una página de administración de la sincronización en la fase 1. El CLI y las tablas de estado son suficientes para operar y depurar. Una pantalla nueva obliga a botón `data-tour-start`, atributos `data-tour`, pasos en `tour-steps.js`, pruebas de navbar y soporte de temas; agrégala solo si el negocio la pide.

### 10.4 Compatibilidad de endpoints

- `/api/v1/estadisticas-ventas` no cambia de ruta ni de esquema.
- `/api/v1/inventario/dashboard/dbisam` se mantiene por compatibilidad; el nombre queda heredado aunque la fuente sea PostgreSQL. Si se renombra, hazlo con un alias y una prueba.
- Las descargas Excel no cambian de ruta; solo cambia la fuente interna.
- El chat no cambia de ruta.

---

## 11. Plan por fases

Cada fase termina con una compuerta. No pases a la siguiente sin cumplirla.

### Fase 0 — Esquema y lector

- Agregar tipos `10` y `11` a `dbisam_lector.py` y sus pruebas.
- Crear `migracion_32_0.sql`, `eliminar_migracion_32_0.sql`, registrar en `aplicar_migracion.py`.
- Agregar el DDL a `init.sql` y `32_0` a `tests/conftest.py`.
- Aplicar la migración en la base de prueba y en desarrollo.
- **Compuerta:** migración idempotente; baja reversible en la base de prueba; pruebas del lector pasan; `init.sql` coincide.

### Fase 1 — ETL completo e incremental (sin cambiar la fuente de lectura)

- Implementar `dbisam_sync_ventana.py`, `dbisam_sync_normalizacion.py`, `dbisam_sync.py` y el CLI.
- Cargar todo el catálogo, existencias, precios, proveedores y tasas.
- Cargar ventas completas la primera vez; luego incremental con solape.
- Implementar incidencias, lock, marcas de archivo y reconciliación.
- **Compuerta:** conteos de destino vs. origen; segunda corrida sin cambios no duplica; una fila modificada se actualiza; una fila borrada no se elimina en incremental y sí se marca en reconciliación; no cambia ningún archivo de `Z:`.

### Fase 2 — Lectura de ventas desde PostgreSQL

- Extraer `ventas_precios.py` y crear `ventas_postgres.py`.
- Despachar `estadisticas_ventas` con `FUENTE_VENTAS`.
- Comparar resumen, tendencia, rankings, avanzado y detalle contra DBISAM en tres rangos: un día, un mes y un año.
- Probar el Excel de ventas.
- **Compuerta:** diferencias de conteo cero; diferencias de importes ≤ 0.01 por agregado y ≤ 0.05 en totales anuales; detalle equivalente salvo tolerancia de coma flotante; tiempos dentro del objetivo.

### Fase 3 — Catálogo, chat e inventario desde PostgreSQL

- Crear `catalogo_postgres.py` con la forma exacta de `_leer_datos()`.
- Despachar `chat_dbisam._leer_datos()` y `obtener_resumen_dashboard()` con `FUENTE_CATALOGO`.
- Migrar compras si el chat las usa; si no, dejarlas en DBISAM y documentarlo.
- Migrar `alertas_reposicion` y `auditoria_cambiaria` en una tarea separada, con comparación.
- **Compuerta:** las mismas preguntas del chat devuelven los mismos productos, stock, precios y totales; el dashboard coincide; no hay `None` convertidos en 0.

### Fase 4 — Automatización y operación

- Bucle de sincronización en `app/main.py` (subproceso cada N minutos) o cron externo.
- Endpoints de estado y ejecución manual; botón admin si se decide.
- Retención de incidencias/ejecuciones.
- Actualizar `README.md`, `docs/dbisam.md` y `docs/actas/`.
- **Compuerta:** 48 h de corridas automáticas sin solapes; estado visible; una caída de red/ruta se recupera sin perder la marca; no hay errores 500 en dashboard/chat.

### Fase 5 — Retiro de la dependencia de copia

- Mantener el snapshot DBISAM como rollback durante dos semanas.
- Si la reconciliación está limpia y los totales coinciden, dejar de depender de la copia para ventas.
- No borres el código DBISAM: queda como fuente alternativa y para auditoría.
- **Compuerta:** dos semanas sin incidencias críticas; rollback probado; acta de entrega firmada.

---

## 12. Pruebas

Agrega una prueba por cambio. Usa `venv\Scripts\python.exe -m pytest ... --import-mode=importlib` para evitar el choque de nombres de `test_alertas_reposicion.py`.

### 12.1 Unitarias

| Archivo | Qué prueba |
|---|---|
| `tests/unit/test_dbisam_lector_tipos.py` | Tipos `10` y `11`: valores válidos, nulos, fuera de rango, geometría de fila. |
| `tests/unit/test_dbisam_sync_ventana.py` | Primera carga, solape, recuperación por atraso, marca nula, reloj adelantado, no invertir la ventana. |
| `tests/unit/test_dbisam_sync_normalizacion.py` | Cabecera y línea: `1899-12-30` → `None`, `hora` nula, visible/estado, documento vacío, `NaN`/`Inf`. |
| `tests/unit/test_dbisam_sync_incidencias.py` | Línea sin cabecera, documento incoherente, fechas distintas, clave duplicada; la corrida sigue. |
| `tests/unit/test_migracion_32_0.py` | Registro, archivos up/down, `--baja`/`--confirmar`, tablas en `init.sql`, `GRANT`, `DROP` de cada tabla. |
| `tests/unit/test_fuente_config.py` | Banderas válidas, valores inválidos, solape mínimo, recuperación ≥ solape. |
| `tests/unit/test_navbar.py` | Si se agrega el botón admin: visible para admin, oculto para no admin; el tour no se rompe. |

### 12.2 Integración

| Archivo | Qué prueba |
|---|---|
| `tests/integration/test_migracion_32_0.py` | Aplicar dos veces; columnas/PK/índices/permisos; baja en transacción con `ROLLBACK`; reaplicar. |
| `tests/integration/test_dbisam_sync_idempotente.py` | Directorio DBISAM sintético; dos corridas; sin duplicados; upsert de una fila; incremental no borra; reconciliación marca ausencia. |
| `tests/integration/test_dbisam_sync_ventas.py` | Carga completa, incremental con solape, venta retroactiva con emisión nueva y fecha vieja, venta sin líneas, anulación. |
| `tests/integration/test_ventas_postgres_equivalencia.py` | Mismos datos en DBISAM sintético y PostgreSQL; comparar resumen, rankings, avanzado y detalle. |
| `tests/integration/test_catalogo_postgres.py` | Forma exacta de `obtener_datos_chat()`, stock `None` vs `0`, precios, IVA, proveedores, tasa. |
| `tests/integration/test_sincronizacion_api.py` | `GET` estado admin, `POST` con CSRF, `409` con lock tomado, `403` sin admin. |

### 12.3 Seguridad y estrés

- `tests/security/test_sin_ia_en_busqueda_y_etl.py` debe seguir pasando: no agregues `requests`, `httpx`, `aiohttp`, `pgvector` ni SDK de IA.
- `tests/security/test_compose_hardening.py` no se toca.
- `tests/stress/test_sync_volumen.py`, opt-in con `PRUEBA_SINCRONIZACION=1`: carga el volumen real y mide tiempo/memoria. No forma parte de la suite normal.

### 12.4 Cómo simular DBISAM

Reutiliza el helper de `tests/unit/test_dbisam_lector.py` (`_tabla_dbisam`) para construir archivos `.dat` mínimos con cabecera, campos y filas. Para el ETL, crea un directorio temporal con:

- `SOperacionInv.dat`
- `SDetalleVenta.dat`
- `Anulaciones/SOperacionInv.dat`
- `Sinventario.dat`
- `SinvDep.dat`
- `Scategoria.dat`
- `Sdepositos.dat`
- `a2InvCostosPrecios.dat`
- `Sproveedor.dat`
- `Sprovinvent.dat`
- `Smoneda.dat`

Apunta `DBISAM_DATA_PATH` con `monkeypatch` y usa la base de prueba. Limpia las tablas `dbisam_*` antes de cada prueba, en orden inverso a las dependencias.

---

## 13. Criterios de aceptación

### 13.1 Esquema y migración

- [ ] `scripts/migracion_32_0.sql` aplica dos veces sin error y sin duplicar objetos.
- [ ] `scripts/eliminar_migracion_32_0.sql` elimina las tablas y permite reaplicar la migración.
- [ ] `init.sql` contiene las mismas tablas, columnas, índices y permisos.
- [ ] `app_ferreteria` puede leer/escribir datos y no puede `TRUNCATE`, `ALTER` ni crear objetos.
- [ ] `tests/conftest.py` aplica `32_0` a la base de prueba.

### 13.2 Carga

- [ ] La primera carga completa termina sin errores y deja contadores en `dbisam_sync_estado`.
- [ ] Los conteos de destino coinciden con un conteo fresco del origen para: ventas tipo 11, líneas tipo 11, anulaciones tipo 11, productos, existencias, precios, proveedores y relaciones.
- [ ] Una segunda corrida sin cambios no inserta ni actualiza filas (contadores de escritura en 0 o solo `actualizado_en` si hubo cambios reales).
- [ ] Una fila modificada en el origen se actualiza en el destino.
- [ ] Una fila nueva se inserta en la siguiente corrida.
- [ ] Una fila borrada en el origen **no** se elimina en una corrida incremental; una reconciliación completa la marca `presente_origen = false`.
- [ ] Una venta retroactiva (emisión nueva, fecha de operación vieja) entra completa en la siguiente corrida incremental y aparece en el período viejo.
- [ ] Una venta sin líneas no cuenta como venta válida.
- [ ] Una venta anulada no cuenta.
- [ ] Una línea sin cabecera se registra como incidencia y no rompe la corrida.
- [ ] Una venta con líneas de fechas distintas se registra como incidencia y no se reporta con una fecha inventada.
- [ ] El ETL no modifica el tamaño, la fecha de modificación ni el hash de ningún archivo de `Z:`.
- [ ] Si la ruta no está disponible, la corrida falla de forma controlada y conserva los datos anteriores.
- [ ] El lock impide dos corridas simultáneas; la segunda termina con “en curso” sin escribir.

### 13.3 Equivalencia de lectura

- [ ] Resumen (total neto, ventas válidas, unidades netas, promedio, productos sin ventas) coincide para un día, un mes y un año.
- [ ] Tendencia coincide en períodos y valores.
- [ ] Rankings `mas_vendidos` y `menos_vendidos` coinciden en orden y unidades.
- [ ] Resumen avanzado (ticket, promedios, extremos, última venta) coincide.
- [ ] Detalle de ventas coincide en filas, precios normalizados, descuentos y stock.
- [ ] Excel de dashboard y ventas se genera con los mismos datos.
- [ ] Chat: mismas respuestas para catálogo, stock, precios, proveedores y ventas.
- [ ] El dashboard muestra el corte y advierte si la última carga supera 24 h.
- [ ] Un producto sin fila de existencia se muestra como desconocido, no como 0.
- [ ] Un producto con existencia 0 se distingue de uno sin fila.

### 13.4 Operación

- [ ] 48 h de corridas automáticas sin solapes ni errores 500.
- [ ] El estado es visible para admin y el `POST` manual respeta CSRF y permisos.
- [ ] La retención de incidencias/ejecuciones no crece sin límite.
- [ ] `README.md` y `docs/dbisam.md` describen la nueva fuente y las banderas.
- [ ] El rollback a `dbisam` funciona sin reiniciar la base ni perder el espejo.

---

## 14. Rollback

### 14.1 Rollback de lectura (sin tocar datos)

1. En `.env`, cambia `FUENTE_VENTAS=dbisam` y/o `FUENTE_CATALOGO=dbisam`.
2. Reinicia la API (`docker compose up -d --force-recreate api` si usas Docker; un `restart` no recarga variables).
3. Verifica que dashboard, estadísticas, Excel y chat vuelven a leer los archivos.
4. No borres las tablas `dbisam_*`: quedan disponibles para volver a activar.

### 14.2 Rollback del ETL

1. Detén el bucle o el cron.
2. Si el problema es una corrida, revisa `dbisam_sync_ejecucion` y `dbisam_sync_incidencia`.
3. Corrige la causa (ruta, permisos, archivo inestable, dato inválido).
4. Reanuda con `--modo auto`; la marca de agua y la reconciliación recuperan el atraso.

### 14.3 Rollback de esquema

1. Haz un respaldo manual: `pg_dump` de `ferreteria_rag` (la ferretería no garantiza copias, así que este paso es obligatorio antes de una baja).
2. Ejecuta:
   ```powershell
   venv\Scripts\python.exe scripts\aplicar_migracion.py 32_0 --baja --confirmar
   ```
3. Verifica que las tablas `dbisam_*` desaparecieron y que la aplicación sigue funcionando con DBISAM.
4. Si necesitas volver a subir, aplica `32_0` y ejecuta una carga completa.

La baja **no** toca A2 ni las tablas del sistema. Solo elimina el espejo.

---

## 15. Forma de trabajo para el agente implementador

1. **Una tarea por sesión.** No mezcles lector, migración, ETL, lectura y UI en el mismo cambio.
2. **Una prueba nueva por cambio.** Si no puedes probar algo, dilo y explica por qué; no lo marques como hecho.
3. **Lee antes de escribir.** `AGENTS.md`, `README.md`, `docs/dbisam.md`, este documento y los módulos que vas a tocar.
4. **Respeta el estilo.** SQL parametrizado, DTOs Pydantic con `extra="forbid"`, comentarios en español, migraciones idempotentes, `GRANT` explícito.
5. **No agregues dependencias.** `psycopg2` ya está. No uses `pandas`, `requests`, `httpx`, `sqlalchemy` ni SDK de IA.
6. **No escribas en DBISAM.** Si una prueba necesita modificar datos, usa un directorio temporal con archivos sintéticos, nunca `Z:`.
7. **Prueba en la base clonada.** `tests/conftest.py` crea `ferreteria_rag_test` y `ferreteria_usuarios_test`. Si PostgreSQL está apagado, las pruebas de integración se omiten; no las cuentes como éxito.
8. **Cierra uvicorn y las pestañas de pgAdmin** si la clonación falla por sesiones abiertas.
9. **Aplica migraciones en orden.** `32_0` va a `ferreteria_rag`; no la apliques a `ferreteria_usuarios`.
10. **Actualiza la documentación en el mismo cambio.** `README.md` para comandos y variables; `docs/dbisam.md` para tablas, filtros y límites.
11. **Registra el acta** en `docs/actas/` si el cambio se entrega como hito. Incluye fecha, alcance, migración, pruebas y riesgos.
12. **Commit en español, imperativo y sin secretos.** No commitees `.env`, `*.dat`, dumps ni archivos de `Z:`.
13. **Reporta al final:** archivos tocados, migración aplicada, pruebas ejecutadas (con nombre), conteos comparados, diferencias encontradas y pendientes.

Si encuentras una decisión no documentada (por ejemplo, el significado de un estado), no la inventes: registra la pregunta en la sección 16 y sigue con un valor conservador.

---

## 16. Riesgos y preguntas abiertas

### 16.1 Riesgos

| Riesgo | Mitigación |
|---|---|
| A2 edita una venta sin cambiar `FTI_FECHAEMISION` | Solape + reconciliación periódica; no confiar solo en la fecha de emisión. |
| Lectura a medias mientras A2 escribe | Marcas antes/después, reintento, no avanzar marca, solape. |
| Reloj de A2 adelantado o atrasado | Usar máximos del origen, no `now()`; solape de 7 días. |
| Documento repetido | Clave por `(id_operacion, tipo)`; nunca por documento. |
| Líneas sin cabecera | Incidencia; no abortar; guardar para una carga posterior. |
| Fechas distintas en una venta | Incidencia; `fecha_operacion = NULL`; no inventar. |
| Múltiples depósitos/lotes | PK por terna; la lectura falla como hoy y no suma filas sin decisión de negocio. |
| Diferencias de coma flotante | `NUMERIC`; tolerancia de aceptación; comparar redondeado. |
| `statement_timeout` de 15 s | `SET LOCAL`/sesión a 10 min solo en la conexión del ETL. |
| Varios workers/replicas | Lock de PostgreSQL; un solo programador o subproceso. |
| Crecimiento de incidencias | Retención de 90 días; índice por fecha. |
| Ruta `Z:` no disponible como servicio | Documentar el requisito de unidad mapeada o usar una ruta UNC; probar al arrancar. |
| Cambio de significado de estados | No interpretar; confirmar con A2 antes de cambiar filtros. |

### 16.2 Preguntas para el negocio / A2

1. ¿Editar una venta actualiza `FTI_FECHAEMISION` o `FTI_HORA`? Si no, la reconciliación es la única red.
2. ¿Qué significan `FTI_STATUS = 2` y `FTI_STATUS = 3`? ¿Una venta estado 2 es válida, pendiente o crediticia?
3. ¿`FTI_VISIBLE = false` implica anulación o solo ocultamiento?
4. ¿Se esperan múltiples depósitos o lotes? ¿El stock debe sumarse o mostrarse por depósito?
5. ¿La fecha contable es `FDI_FECHAOPERACION` o `FTI_FECHAEMISION`? Hoy los reportes usan la primera.
6. ¿Se debe conservar el historial de anulaciones aunque la cabecera ya no exista?
7. ¿Cuánto tiempo se conserva el espejo y las incidencias?
8. ¿La ruta de A2 será una unidad mapeada, una UNC o una copia local? ¿Estará disponible cuando la API corra como servicio?
9. ¿El negocio acepta que un dato inválido se omita con incidencia en lugar de fallar toda la consulta?
10. ¿Se requiere una pantalla de administración o basta el estado por API/CLI?

Mientras no haya respuesta, usa los valores conservadores de este documento: filtros actuales, sin interpretar estados, sin borrar datos y sin inventar fechas.

---

## Anexo A — `scripts/migracion_32_0.sql`

Copia este contenido en el archivo. Es idempotente.

```sql
-- =====================================================================
-- Migracion 32.0 - Espejo DBISAM para ventas y catalogo
--
-- Crea las tablas de aterrizaje del ETL que lee los archivos DBISAM de A2
-- en modo solo lectura. No modifica A2 ni las tablas del sistema.
--
-- Se ejecuta en ferreteria_rag, conserva todos los datos y puede repetirse
-- de forma segura.
--
-- Aplicar con:
--     venv\Scripts\python.exe scripts\aplicar_migracion.py 32_0
--
-- Baja (destructiva, hacer respaldo antes):
--     venv\Scripts\python.exe scripts\aplicar_migracion.py 32_0 --baja --confirmar
-- =====================================================================

-- ---------------------------------------------------------------------
-- Ventas: cabeceras
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dbisam_venta (
    id_operacion        INTEGER NOT NULL,
    tipo                SMALLINT NOT NULL,
    documento           VARCHAR(40) NOT NULL DEFAULT '',
    estado              SMALLINT,
    visible             BOOLEAN NOT NULL DEFAULT FALSE,
    total_neto          NUMERIC(18, 6),
    factor_referencia   NUMERIC(18, 6),
    fecha_operacion     DATE,
    fecha_emision       DATE,
    hora_emision        TIME(3),
    emitida_en          TIMESTAMP,
    fecha_factura       DATE,
    deposito_origen     INTEGER,
    presente_origen     BOOLEAN NOT NULL DEFAULT TRUE,
    cargado_en          TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    actualizado_en      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT pk_dbisam_venta PRIMARY KEY (id_operacion, tipo)
);

COMMENT ON TABLE dbisam_venta IS
    'Espejo de SOperacionInv. La clave real es (id_operacion, tipo); el documento no es unico.';
COMMENT ON COLUMN dbisam_venta.fecha_operacion IS
    'Fecha de venta usada por los reportes: MIN(FDI_FECHAOPERACION) de las lineas vigentes. NULL si no hay lineas o si sus fechas difieren.';
COMMENT ON COLUMN dbisam_venta.fecha_emision IS
    'FTI_FECHAEMISION. No se usa como fecha de venta; suele ser un dia posterior a la operacion.';
COMMENT ON COLUMN dbisam_venta.emitida_en IS
    'fecha_emision + hora_emision en hora local de la ferreteria.';
COMMENT ON COLUMN dbisam_venta.presente_origen IS
    'FALSE solo despues de una reconciliacion completa y estable que no encontro la fila.';

-- ---------------------------------------------------------------------
-- Ventas: lineas
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dbisam_venta_linea (
    id_linea             BIGINT PRIMARY KEY,
    id_operacion         INTEGER NOT NULL,
    linea                SMALLINT,
    documento            VARCHAR(40) NOT NULL DEFAULT '',
    tipo_operacion       SMALLINT NOT NULL,
    estado               SMALLINT,
    visible              BOOLEAN NOT NULL DEFAULT FALSE,
    codigo               VARCHAR(64) NOT NULL DEFAULT '',
    cantidad             NUMERIC(18, 6),
    fecha_operacion      DATE,
    precio_con_descuento NUMERIC(18, 6),
    precio_sin_descuento NUMERIC(18, 6),
    costo_actual_ext     NUMERIC(18, 6),
    presente_origen      BOOLEAN NOT NULL DEFAULT TRUE,
    cargado_en           TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    actualizado_en       TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE dbisam_venta_linea IS
    'Espejo de SDetalleVenta. Se une a dbisam_venta por (id_operacion, tipo_operacion).';
COMMENT ON COLUMN dbisam_venta_linea.id_linea IS
    'FDI_AUTOINCREMENT. Clave estable para el upsert; no usar (operacion, linea) aunque hoy sea unico.';

-- ---------------------------------------------------------------------
-- Anulaciones
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dbisam_anulacion (
    id_operacion     INTEGER NOT NULL,
    tipo             SMALLINT NOT NULL,
    presente_origen  BOOLEAN NOT NULL DEFAULT TRUE,
    actualizado_en   TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT pk_dbisam_anulacion PRIMARY KEY (id_operacion, tipo)
);

COMMENT ON TABLE dbisam_anulacion IS
    'Espejo de Anulaciones/SOperacionInv. Puede contener referencias sin cabecera; se conservan.';

-- ---------------------------------------------------------------------
-- Catalogo
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dbisam_producto (
    codigo            VARCHAR(64) PRIMARY KEY,
    descripcion       TEXT NOT NULL DEFAULT '',
    categoria_codigo  VARCHAR(64) NOT NULL DEFAULT '',
    marca             VARCHAR(64) NOT NULL DEFAULT '',
    estado            BOOLEAN,
    presente_origen   BOOLEAN NOT NULL DEFAULT TRUE,
    actualizado_en    TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE dbisam_producto IS
    'Espejo de Sinventario. El estado es FI_STATUS; no se interpreta.';

CREATE TABLE IF NOT EXISTS dbisam_categoria (
    codigo            VARCHAR(64) PRIMARY KEY,
    descripcion       TEXT NOT NULL DEFAULT '',
    estado            BOOLEAN,
    presente_origen   BOOLEAN NOT NULL DEFAULT TRUE,
    actualizado_en    TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE dbisam_categoria IS
    'Espejo de Scategoria.';

CREATE TABLE IF NOT EXISTS dbisam_deposito (
    codigo            INTEGER PRIMARY KEY,
    descripcion       TEXT NOT NULL DEFAULT '',
    estado            BOOLEAN,
    presente_origen   BOOLEAN NOT NULL DEFAULT TRUE,
    actualizado_en    TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE dbisam_deposito IS
    'Espejo de Sdepositos.';

-- ---------------------------------------------------------------------
-- Existencias
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dbisam_existencia (
    codigo            VARCHAR(64) NOT NULL,
    deposito          INTEGER NOT NULL,
    lote              VARCHAR(128) NOT NULL DEFAULT '',
    existencia        NUMERIC(18, 6),
    tipo              SMALLINT,
    estado            SMALLINT,
    visible           BOOLEAN,
    presente_origen   BOOLEAN NOT NULL DEFAULT TRUE,
    actualizado_en    TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT pk_dbisam_existencia PRIMARY KEY (codigo, deposito, lote)
);

COMMENT ON TABLE dbisam_existencia IS
    'Espejo de SinvDep por producto, deposito y lote. Lote vacio se guarda como cadena vacia porque la PK no admite NULL.';

-- ---------------------------------------------------------------------
-- Precios
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dbisam_precio (
    codigo              VARCHAR(64) PRIMARY KEY,
    costo_actual_ext    NUMERIC(18, 6),
    p01_sin_impuesto    NUMERIC(18, 6),
    p01_total           NUMERIC(18, 6),
    p01_total_ext       NUMERIC(18, 6),
    iva_activo          BOOLEAN,
    iva_exento          BOOLEAN,
    iva_monto           NUMERIC(18, 6),
    presente_origen     BOOLEAN NOT NULL DEFAULT TRUE,
    actualizado_en      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE dbisam_precio IS
    'Espejo de a2InvCostosPrecios. P01 se conserva en moneda nacional y extranjera; la normalizacion se hace al leer.';

-- ---------------------------------------------------------------------
-- Proveedores
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dbisam_proveedor (
    codigo            VARCHAR(64) PRIMARY KEY,
    descripcion       TEXT NOT NULL DEFAULT '',
    telefono          TEXT NOT NULL DEFAULT '',
    email             TEXT NOT NULL DEFAULT '',
    contacto          TEXT NOT NULL DEFAULT '',
    rif               TEXT NOT NULL DEFAULT '',
    estado            BOOLEAN,
    presente_origen   BOOLEAN NOT NULL DEFAULT TRUE,
    actualizado_en    TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE dbisam_proveedor IS
    'Espejo de Sproveedor.';

CREATE TABLE IF NOT EXISTS dbisam_producto_proveedor (
    codigo_producto   VARCHAR(64) NOT NULL,
    codigo_proveedor  VARCHAR(64) NOT NULL,
    presente_origen   BOOLEAN NOT NULL DEFAULT TRUE,
    actualizado_en    TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT pk_dbisam_producto_proveedor
        PRIMARY KEY (codigo_producto, codigo_proveedor)
);

COMMENT ON TABLE dbisam_producto_proveedor IS
    'Espejo de Sprovinvent. No se exige que el proveedor exista para conservar la relacion.';

-- ---------------------------------------------------------------------
-- Tasas
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dbisam_tasa (
    codigo            INTEGER PRIMARY KEY,
    descripcion       TEXT NOT NULL DEFAULT '',
    factor            NUMERIC(18, 6),
    estado            BOOLEAN,
    presente_origen   BOOLEAN NOT NULL DEFAULT TRUE,
    actualizado_en    TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE dbisam_tasa IS
    'Espejo de Smoneda. La lectura busca Dolares y exige factor > 0; no fija un valor.';

-- ---------------------------------------------------------------------
-- Compras (fase 3)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dbisam_compra_linea (
    id_linea             BIGINT PRIMARY KEY,
    id_operacion         INTEGER NOT NULL,
    linea                SMALLINT,
    documento            VARCHAR(40) NOT NULL DEFAULT '',
    tipo_operacion       SMALLINT NOT NULL,
    estado               SMALLINT,
    visible              BOOLEAN NOT NULL DEFAULT FALSE,
    codigo               VARCHAR(64) NOT NULL DEFAULT '',
    cantidad             NUMERIC(18, 6),
    fecha_operacion      DATE,
    precio_con_descuento NUMERIC(18, 6),
    precio_sin_descuento NUMERIC(18, 6),
    costo_actual_ext     NUMERIC(18, 6),
    presente_origen      BOOLEAN NOT NULL DEFAULT TRUE,
    cargado_en           TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    actualizado_en       TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE dbisam_compra_linea IS
    'Espejo de SDetalleCompra. Se crea en la fase 1 y se llena en la fase 3.';

-- ---------------------------------------------------------------------
-- Control de sincronizacion
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dbisam_sync_estado (
    tabla                 TEXT PRIMARY KEY,
    marca_agua            TIMESTAMP,
    ultima_carga          TIMESTAMPTZ,
    ultima_reconciliacion TIMESTAMPTZ,
    ultimo_modo           TEXT,
    ultimo_resultado      TEXT,
    filas_leidas          BIGINT,
    filas_escritas        BIGINT,
    filas_incidencia      BIGINT,
    duracion_ms           INTEGER,
    mensaje               TEXT,
    actualizado_en        TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE dbisam_sync_estado IS
    'Una fila por conjunto sincronizado. La marca de agua es local y solo avanza si la lectura fue estable.';

CREATE TABLE IF NOT EXISTS dbisam_sync_ejecucion (
    id_ejecucion      BIGSERIAL PRIMARY KEY,
    inicio            TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    fin               TIMESTAMPTZ,
    modo              TEXT NOT NULL,
    tabla             TEXT,
    desde             TIMESTAMP,
    hasta             TIMESTAMP,
    filas_leidas      BIGINT NOT NULL DEFAULT 0,
    filas_escritas    BIGINT NOT NULL DEFAULT 0,
    filas_incidencia  BIGINT NOT NULL DEFAULT 0,
    resultado         TEXT NOT NULL DEFAULT 'en_curso',
    mensaje           TEXT,
    duracion_ms       INTEGER,
    CONSTRAINT chk_dbisam_sync_ejecucion_resultado
        CHECK (resultado IN ('en_curso', 'ok', 'parcial', 'error', 'no_disponible'))
);

CREATE TABLE IF NOT EXISTS dbisam_sync_incidencia (
    id_incidencia   BIGSERIAL PRIMARY KEY,
    id_ejecucion    BIGINT REFERENCES dbisam_sync_ejecucion(id_ejecucion)
                    ON DELETE CASCADE,
    tabla           TEXT NOT NULL,
    clave           TEXT,
    motivo          TEXT NOT NULL,
    datos           JSONB,
    detectada_en    TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE dbisam_sync_incidencia IS
    'Filas invalidas o incoherentes. No se corrigen a ciegas; se conservan 90 dias por defecto.';

-- ---------------------------------------------------------------------
-- Indices
-- ---------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS idx_dbisam_venta_fecha
    ON dbisam_venta (fecha_operacion, tipo, estado)
    WHERE presente_origen;
CREATE INDEX IF NOT EXISTS idx_dbisam_venta_emision
    ON dbisam_venta (emitida_en)
    WHERE presente_origen;
CREATE INDEX IF NOT EXISTS idx_dbisam_venta_filtros
    ON dbisam_venta (tipo, estado, visible)
    WHERE presente_origen;
CREATE INDEX IF NOT EXISTS idx_dbisam_venta_linea_fecha
    ON dbisam_venta_linea (fecha_operacion, tipo_operacion, estado)
    WHERE presente_origen;
CREATE INDEX IF NOT EXISTS idx_dbisam_venta_linea_operacion
    ON dbisam_venta_linea (id_operacion, tipo_operacion);
CREATE INDEX IF NOT EXISTS idx_dbisam_venta_linea_codigo
    ON dbisam_venta_linea (codigo);
CREATE INDEX IF NOT EXISTS idx_dbisam_anulacion_tipo
    ON dbisam_anulacion (tipo);
CREATE INDEX IF NOT EXISTS idx_dbisam_existencia_codigo
    ON dbisam_existencia (codigo);
CREATE INDEX IF NOT EXISTS idx_dbisam_producto_categoria
    ON dbisam_producto (categoria_codigo);
CREATE INDEX IF NOT EXISTS idx_dbisam_compra_linea_fecha
    ON dbisam_compra_linea (fecha_operacion, tipo_operacion, estado)
    WHERE presente_origen;
CREATE INDEX IF NOT EXISTS idx_dbisam_sync_incidencia_tabla
    ON dbisam_sync_incidencia (tabla, detectada_en DESC);
CREATE INDEX IF NOT EXISTS idx_dbisam_sync_incidencia_detectada
    ON dbisam_sync_incidencia (detectada_en);
CREATE INDEX IF NOT EXISTS idx_dbisam_sync_ejecucion_inicio
    ON dbisam_sync_ejecucion (inicio DESC);

-- ---------------------------------------------------------------------
-- Permisos del rol de aplicacion
-- ---------------------------------------------------------------------
GRANT SELECT, INSERT, UPDATE, DELETE ON
    dbisam_venta,
    dbisam_venta_linea,
    dbisam_anulacion,
    dbisam_producto,
    dbisam_categoria,
    dbisam_deposito,
    dbisam_existencia,
    dbisam_precio,
    dbisam_proveedor,
    dbisam_producto_proveedor,
    dbisam_tasa,
    dbisam_compra_linea,
    dbisam_sync_estado,
    dbisam_sync_ejecucion,
    dbisam_sync_incidencia
TO app_ferreteria;

GRANT USAGE, SELECT ON SEQUENCE
    dbisam_sync_ejecucion_id_ejecucion_seq,
    dbisam_sync_incidencia_id_incidencia_seq
TO app_ferreteria;
```

---

## Anexo B — `scripts/eliminar_migracion_32_0.sql`

Copia este contenido en el archivo. **Es destructivo**: elimina las tablas y todos los datos sincronizados. No toca A2 ni las tablas del sistema.

```sql
-- =====================================================================
-- Baja de la migracion 32.0 - Espejo DBISAM
--
-- ADVERTENCIA: elimina las tablas dbisam_* y todos los datos
-- sincronizados. No toca A2 ni las tablas del sistema.
--
-- Antes de ejecutarla, haga un respaldo manual:
--     pg_dump -Fc -d ferreteria_rag -f ferreteria_rag_antes_baja_32_0.dump
--
-- Ejecutar con:
--     venv\Scripts\python.exe scripts\aplicar_migracion.py 32_0 --baja --confirmar
-- =====================================================================

DROP TABLE IF EXISTS dbisam_sync_incidencia;
DROP TABLE IF EXISTS dbisam_sync_ejecucion;
DROP TABLE IF EXISTS dbisam_sync_estado;
DROP TABLE IF EXISTS dbisam_compra_linea;
DROP TABLE IF EXISTS dbisam_venta_linea;
DROP TABLE IF EXISTS dbisam_venta;
DROP TABLE IF EXISTS dbisam_anulacion;
DROP TABLE IF EXISTS dbisam_existencia;
DROP TABLE IF EXISTS dbisam_precio;
DROP TABLE IF EXISTS dbisam_producto_proveedor;
DROP TABLE IF EXISTS dbisam_proveedor;
DROP TABLE IF EXISTS dbisam_tasa;
DROP TABLE IF EXISTS dbisam_deposito;
DROP TABLE IF EXISTS dbisam_categoria;
DROP TABLE IF EXISTS dbisam_producto;
```

No uses `CASCADE`. Si una tabla dependiente impide la baja, es una señal de que hay un objeto no previsto: investígalo antes de forzar nada.

---

## Anexo C — Lista de verificación de entrega

### Documentación y decisiones

- [ ] Leí `AGENTS.md`, `README.md`, `docs/dbisam.md` y este documento.
- [ ] Confirmé el siguiente número de migración libre (`32_0`).
- [ ] Confirmé que `32_0` va a `ferreteria_rag`.
- [ ] Registré las preguntas abiertas de la sección 16 con el negocio.

### Esquema

- [ ] `scripts/migracion_32_0.sql` creado con el Anexo A.
- [ ] `scripts/eliminar_migracion_32_0.sql` creado con el Anexo B.
- [ ] `MIGRACIONES["32_0"]` agregado a `scripts/aplicar_migracion.py`.
- [ ] `--baja` y `--confirmar` agregados y probados.
- [ ] DDL agregado a `init.sql` y a la lista de `GRANT`.
- [ ] `32_0` agregado a `tests/conftest.py`.
- [ ] Migración aplicada dos veces en la base de prueba.
- [ ] Baja probada con `ROLLBACK` y reaplicación.

### Lector

- [ ] Tipos `10` y `11` agregados a `_TAMANO_TIPOS` y `_decodificar_valor`.
- [ ] Límites de `FTI_FECHAEMISION` y `FTI_HORA` probados.
- [ ] Valores nulos y fuera de rango devuelven `None`, no excepción.

### ETL

- [ ] `dbisam_sync_ventana.py` con pruebas puras.
- [ ] `dbisam_sync_normalizacion.py` con pruebas puras.
- [ ] `dbisam_sync.py` con lock, transacciones, upserts e incidencias.
- [ ] `scripts/sincronizar_dbisam.py` con `--modo`, `--desde`, `--hasta`, `--dry-run`, `--json`.
- [ ] Carga completa inicial.
- [ ] Incremental con solape.
- [ ] Reconciliación completa.
- [ ] Marcas de archivo y reintento.
- [ ] Anulaciones completas.
- [ ] Catálogo/existencias/precios/proveedores/tasas.
- [ ] Retención de incidencias/ejecuciones.

### Lectura

- [ ] `ventas_precios.py` extraído sin cambiar fórmulas.
- [ ] `ventas_postgres.py` con resumen, tendencia, rankings, avanzado y detalle.
- [ ] `catalogo_postgres.py` con la forma exacta de `_leer_datos()`.
- [ ] `FUENTE_VENTAS` y `FUENTE_CATALOGO` con validación.
- [ ] Equivalencia probada en día, mes y año.
- [ ] Excel de dashboard y ventas probado.
- [ ] Chat y dashboard probados.

### Operación

- [ ] Bucle o cron configurado.
- [ ] `GET`/`POST` de sincronización con permisos y CSRF.
- [ ] Botón admin (si se decide) con tour y tema.
- [ ] Estado y corte visibles.
- [ ] `README.md` y `docs/dbisam.md` actualizados.
- [ ] Acta en `docs/actas/` si corresponde.

### Seguridad y datos

- [ ] `app_ferreteria` sin privilegios de estructura.
- [ ] Sin `requests`, `httpx`, `aiohttp`, `pgvector` ni SDK de IA.
- [ ] Sin secretos en logs, código ni commits.
- [ ] Sin escrituras en `Z:`.
- [ ] Respaldo manual antes de cualquier baja.

---

## Referencias rápidas

| Tema | Archivo |
|---|---|
| Mapa DBISAM actual | `docs/dbisam.md` |
| Lector DBISAM | `app/services/dbisam_lector.py` |
| Snapshot DBISAM | `app/services/dbisam_snapshot.py` |
| Estadísticas de ventas | `app/services/estadisticas_ventas.py` |
| Chat y catálogo | `app/services/chat_dbisam.py` |
| Estadísticas del chat | `app/services/chat_estadisticas.py` |
| Alertas de reposición | `app/services/alertas_reposicion.py` |
| Excel | `app/services/reportes_excel.py`, `app/services/chat_exportaciones.py` |
| Migraciones | `scripts/aplicar_migracion.py`, `scripts/migracion_*.sql` |
| Esquema inicial | `init.sql` |
| Pruebas | `tests/`, `tests/conftest.py` |
| Seguridad sin IA | `tests/security/test_sin_ia_en_busqueda_y_etl.py` |

Comandos útiles:

```powershell
# Aplicar la migracion
venv\Scripts\python.exe scripts\aplicar_migracion.py 32_0

# Baja (solo con respaldo y confirmacion)
venv\Scripts\python.exe scripts\aplicar_migracion.py 32_0 --baja --confirmar

# Sincronizacion manual
venv\Scripts\python.exe -m scripts.sincronizar_dbisam --modo auto

# Sincronizacion completa forzada
venv\Scripts\python.exe -m scripts.sincronizar_dbisam --modo completa

# Pruebas enfocadas
venv\Scripts\python.exe -m pytest tests/unit/test_dbisam_lector_tipos.py -q --import-mode=importlib
venv\Scripts\python.exe -m pytest tests/integration/test_dbisam_sync_idempotente.py -q --import-mode=importlib

# Suite completa
venv\Scripts\python.exe -m pytest tests/ -q --import-mode=importlib
```

---

**Fin del documento.** Si algo de este plan no se puede cumplir, no lo improvises: registra la limitación, propone una alternativa y actualiza este archivo antes de cambiar el código.




