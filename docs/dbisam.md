# Mapa estructural de la copia DBISAM

Los servicios DBISAM leen un snapshot inmutable en memoria. Si la API corre
nativamente en Windows, `DBISAM_DATA_PATH` identifica la carpeta local, UNC o
unidad mapeada accesible para la cuenta de Windows. Si la API corre en Docker,
el override monta una carpeta local del host en `/dbisam` en modo solo lectura.
Los conteos y tamaños siguientes corresponden a una copia validada en diciembre
de 2026; no son valores de registros comerciales.

Para la API nativa de Windows, las unidades mapeadas pertenecen a la sesión del
usuario y podrían no estar disponibles si la API se ejecuta como servicio. En
modo nativo, el snapshot usa la ruta configurada al arrancar y cada 30 minutos.
También se conserva el modo contenedorizado: usa `DBISAM_HOST_PATH` como origen
local del montaje y la API ve `/dbisam`. Si se lee la carpeta activa mientras
A2 escribe, las marcas detectan algunos cambios concurrentes, pero no
garantizan una transacción coherente entre todos los archivos.

## Tablas y campos utilizados

| Tabla | Campos (tipo DBISAM observado) | Uso |
|---|---|---|
| `Sinventario` | `FI_CODIGO` texto(30), `FI_DESCRIPCION` texto(40), `FI_CATEGORIA` texto(30), `FI_STATUS` booleano, `FI_MARCA` texto(30) | Catálogo y etiquetas |
| `SinvDep` | `FT_CODIGOPRODUCTO` texto(30), `FT_CODIGODEPOSITO` entero, `FT_EXISTENCIA` float64 | Existencia por producto y depósito |
| `Sdepositos` | `FDP_CODIGO` autoincremental, `FDP_DESCRIPCION` texto(40) | Catálogo de depósitos |
| `SFixed` | `FX_TIPO` texto(10), `FX_CODIGO` texto(50), `FX_EXISTENCIA` float64, `FX_EXISTENCIAMINIMA` float64 | Campos candidatos para mínimos; no habilitan alertas |
| `SOperacionInv` | `FTI_AUTOINCREMENT` autoincremental, `FTI_DOCUMENTO` texto(15), `FTI_TIPO` entero, `FTI_STATUS` entero, `FTI_VISIBLE` booleano, `FTI_TOTALNETO` float64 | Cabeceras de operaciones |
| `SDetalleVenta` | `FDI_OPERACION_AUTOINCREMENT` entero, `FDI_TIPOOPERACION` entero, `FDI_DOCUMENTO` texto(20), `FDI_CODIGO` texto(40), `FDI_CANTIDAD` float64, `FDI_STATUS` entero, `FDI_FECHAOPERACION` fecha | Líneas y fechas de operación |
| `a2InvCostosPrecios` | `FIC_CODEITEM` texto(50), `FIC_COSTOACTEXTRANJERO` float64, `FIC_P01PRECIOSINIMPUESTO` float64, `FIC_P01PRECIOTOTALEXT` float64 | Costo actual en moneda extranjera para Costo unitario base; P01 en moneda extranjera para Precio de venta unitario |
| `Anulaciones/SOperacionInv` | `FTI_AUTOINCREMENT` autoincremental, `FTI_TIPO` entero | Referencias candidatas a operaciones anuladas |

Para la auditoría cambiaria también se consultan `Smoneda.FM_DESCRIPCION`
(texto(50)) y `Smoneda.FM_FACTOR` (float64). Se busca exactamente una fila
identificada como Dólares para leer la tasa Paralelo vigente; no se fija el
valor 1100 en el código. Los campos se confirmaron en la cabecera de la copia.

El validador contrasta tipo y longitud de los campos requeridos y el lector
verifica la geometría de filas `.dat`. La copia contiene, respectivamente,
7.795, 5.945, 1, 13.222, 49.657, 106.232 y 2.365 filas en las tablas
anteriores. Sus archivos `.idx` correspondientes están presentes. El lector
actual no interpreta el
contenido de esos índices ni los necesita para consultar; por tanto, su
presencia no confirma qué claves declara A2.

## Indicadores de inventario del Dashboard

Las cuatro tarjetas clasifican cada referencia de `Sinventario` según su fila
en `SinvDep`: existencia mayor que cero, igual a cero, menor que cero o sin
fila. Los grupos son excluyentes; no tener fila significa que el stock es
desconocido, no que sea cero. Estos indicadores describen existencias actuales
y no duplican las estadísticas de ventas por período.

## Relaciones candidatas y comprobaciones

| Relación candidata | Resultado de la copia | Alcance |
|---|---|---|
| `Sinventario.FI_CODIGO` → `SinvDep.FT_CODIGOPRODUCTO` | 7.795 claves de producto no vacías ni duplicadas; cero existencias huérfanas | Coincide para los datos observados |
| `SinvDep.FT_CODIGODEPOSITO` → `Sdepositos.FDP_CODIGO` | Cero referencias huérfanas; un depósito usado | Coincide; no se habilita consolidación de depósitos múltiples |
| `(SOperacionInv.FTI_AUTOINCREMENT, FTI_TIPO)` → `(SDetalleVenta.FDI_OPERACION_AUTOINCREMENT, FDI_TIPOOPERACION)` | Cero claves duplicadas de cabecera. Entre líneas tipo 11/estado 1, cero cabeceras faltantes y cero documentos incoherentes | Coincide para las líneas vigentes según el filtro observado |
| `SDetalleVenta.FDI_CODIGO` → `Sinventario.FI_CODIGO` | Cero productos de catálogo faltantes en líneas tipo 11/estado 1 | Coincide para las líneas examinadas |
| `(Anulaciones.FTI_AUTOINCREMENT, FTI_TIPO)` → `SOperacionInv` | 141 referencias tipo 11 no tienen cabecera correspondiente en la tabla actual | No es una relación total confirmada; se reporta, no se repara ni se atribuye una causa |

Hay 103.913 líneas tipo 11 en total; 4.993 carecen de cabecera. Ninguna de
esas líneas pertenece al subconjunto de estado 1 usado por el cálculo actual.
Los conteos de estados observados son diagnósticos de esta copia, no una
definición universal de su semántica. El validador exige coherencia del
subconjunto vigente y deja visibles las referencias históricas fuera de él.

Las claves candidatas se comprobaron sobre filas decodificadas, no a partir
de restricciones declaradas por DBISAM. No se afirma que sean claves foráneas
del motor. La relación con anulaciones queda parcialmente sin resolver por
los registros sin cabecera; sus referencias se comparan por identificador y
tipo, no por número de documento.

## Límites operativos

- La copia debe estar detenida respecto de escrituras de A2 mientras se crea
  o reemplaza; no montar `Data` activa.
- El override Compose monta la ruta anfitriona en `/dbisam` con `read_only`.
  La aplicación no expone escrituras a esos archivos.
- La API captura las tablas requeridas al arrancar y publica el snapshot solo
  después de validar su estructura, relaciones y que las marcas de archivo no
  hayan cambiado durante la lectura. Se refresca cada 30 minutos. Ante un error
  se conserva la última captura válida; si no existe, la fuente responde como
  no disponible.
- Las relaciones de ventas se validan al publicar el snapshot. Las
  inconsistencias históricas de compras se validan al solicitar sus
  estadísticas, para que no impidan consultar ventas y el dashboard.
- El snapshot es inmutable y solo se comparte dentro de un proceso API. Compose
  ejecuta actualmente una instancia con un worker; múltiples workers o réplicas
  tendrían snapshots y refrescos independientes y requieren almacenamiento
  compartido o coordinación de un refrescador único.
- Comparar marcas antes y después ayuda a descartar algunas lecturas concurrentes,
  pero no aporta una transacción entre archivos. Para garantizar coherencia,
  A2 debe permanecer detenido mientras se genera o reemplaza la copia.
- Los indicadores de ventas se basan en tipo 11, estado 1 y cabecera visible;
  la fecha usa `FDI_FECHAOPERACION` y el importe `FTI_TOTALNETO`. La
  interpretación contable y el significado de estados deben contrastarse con
  A2 antes de tomar cifras como oficiales. El importe neto no equivale al
  dinero cobrado.
- El Excel administrativo contiene las hojas **Resumen por producto** y
  **Detalle de ventas**. El detalle conserva una fila por línea de venta e
  incluye Fecha de venta, Código de factura, Código, Producto, Unidades
  vendidas, Precio unitario estimado (+16%) (USD), Precio de venta unitario
  (USD), Total (Bs), Recargo sobre costo % y Costo unitario base (USD). Código
  de factura se obtiene de `SOperacionInv.FTI_DOCUMENTO`; las líneas se ordenan
  por producto. El resumen agrupa por código y nombre de producto y suma las
  unidades vendidas, sin reemplazar el detalle por factura. Precio de venta unitario
  se toma de `a2InvCostosPrecios.FIC_P01PRECIOTOTALEXT`; Precio unitario
  estimado es ese valor incrementado en 16%. Costo unitario base es el costo
  actual de compra en moneda extranjera (`FIC_COSTOACTEXTRANJERO`). Recargo
  sobre costo % se calcula como `(Precio de venta unitario − Costo unitario
  base) / Costo unitario base`. Total (Bs) se calcula como `Precio de venta
  unitario × tasa Paralelo de Smoneda.FM_FACTOR × unidades vendidas`; representa
  una estimación a partir del precio actual, no el importe histórico facturado.
  La tasa Paralelo se consulta una vez al generar el archivo. Los valores se
  muestran con dos decimales y los cálculos conservan precisión. Si falta el
  precio de venta unitario o el costo, se indica que no se encontró registro;
  si no hay una tasa válida, la exportación falla explícitamente. Se excluyen
  operaciones anuladas.
- La auditoría cambiaria es una función separada del Excel de ventas: opera solo
  en Modo Administrativo y genera un XLSX de una fila. Para cobros en Bs usa
  el promedio USD oficial `promedio` de DolarAPI y la tasa actual de Dólares en
  `Smoneda.FM_FACTOR`; la BCV expresa la factura en Bs y la tasa Paralelo se usa
  solo en pagos en Bs. Nunca envía importes a DolarAPI. Para efectivo en USD,
  la factura se expresa en Bs a la tasa BCV, mientras Bs cobrados y tasa
  Paralelo son “No aplica”; el ingreso real son los USDT netos recibidos y su
  diferencia frente al monto mide la conversión USD→USDT. En ese caso la
  consulta debe indicar `USDT netos recibidos`. El monto informado ya es neto:
  el descuento comercial indicado se suma al porcentaje de brecha, pero no se
  vuelve a aplicar al monto. Un descuento total de hasta 20 % es rentable;
  superar 20 % genera alerta. Si falta o no valida alguna tasa, la consulta
  falla explícitamente, sin usar valores de respaldo. La fuente DBISAM sigue
  siendo de solo lectura.
- `SFixed` se ha inspeccionado estructuralmente, pero no se infiere su
  semántica de mínimos. Los mínimos y agotados siguen deshabilitados.
- Cuentas, roles, permisos, bitácora e historial permanecen en PostgreSQL.

## Espejo incremental en PostgreSQL (migraciones `32_0` y `33_0`)

Las tablas `dbisam_*` en `ferreteria_rag` actúan como espejo de solo lectura
alimentado por `scripts/sincronizar_dbisam.py` (`app/services/dbisam_sync.py`),
usando marcas por archivo para evitar releer conjuntos sin cambios. Cuando
cambia un archivo de catálogo, existencias, precios, proveedores, tasas o
anulaciones, se lee ese archivo completo; las ventas usan una ventana temporal
con solape y una reconciliación completa periódica. Las banderas
`FUENTE_VENTAS` y `FUENTE_CATALOGO` (`dbisam` | `postgres`) permiten conmutar
las lecturas de la aplicación entre los archivos y el espejo, sin tocar A2.

La migración `33_0` agrega marcas persistidas por archivo en
`dbisam_sync_estado.marcas_fuente`. Una ejecución posterior compara esas marcas
antes de leer los archivos; si no cambiaron, no se vuelven a leer ni se
actualizan las filas de datos correspondientes. Si cambia un archivo, solo se
lee ese archivo y los UPSERT evitan reescribir filas idénticas. Las marcas,
ejecuciones e incidencias se guardan en PostgreSQL, por lo que una corrida sin
cambios todavía puede actualizar sus datos de seguimiento. La carga inicial y
cualquier reconciliación completa de ventas leen todos los archivos necesarios.

La fuente DBISAM permanece estrictamente de solo lectura; la lógica, los
destinos PostgreSQL y el procedimiento operativo están descritos en la
[guía de sincronización DBISAM](sincronizacion_dbisam.md).
