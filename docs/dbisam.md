# Mapa estructural de la copia DBISAM

La aplicación consume una copia A2 separada y montada en `/dbisam` en modo
solo lectura. Los conteos y tamaños siguientes corresponden a la copia
validada en diciembre de 2026; no son valores de registros comerciales.

## Tablas y campos utilizados

| Tabla | Campos (tipo DBISAM observado) | Uso |
|---|---|---|
| `Sinventario` | `FI_CODIGO` texto(30), `FI_DESCRIPCION` texto(40), `FI_CATEGORIA` texto(30), `FI_STATUS` booleano, `FI_MARCA` texto(30) | Catálogo y etiquetas |
| `SinvDep` | `FT_CODIGOPRODUCTO` texto(30), `FT_CODIGODEPOSITO` entero, `FT_EXISTENCIA` float64 | Existencia por producto y depósito |
| `Sdepositos` | `FDP_CODIGO` autoincremental, `FDP_DESCRIPCION` texto(40) | Catálogo de depósitos |
| `SFixed` | `FX_TIPO` texto(10), `FX_CODIGO` texto(50), `FX_EXISTENCIA` float64, `FX_EXISTENCIAMINIMA` float64 | Campos candidatos para mínimos; no habilitan alertas |
| `SOperacionInv` | `FTI_AUTOINCREMENT` autoincremental, `FTI_DOCUMENTO` texto(15), `FTI_TIPO` entero, `FTI_STATUS` entero, `FTI_VISIBLE` booleano, `FTI_TOTALNETO` float64 | Cabeceras de operaciones |
| `SDetalleVenta` | `FDI_OPERACION_AUTOINCREMENT` entero, `FDI_TIPOOPERACION` entero, `FDI_DOCUMENTO` texto(20), `FDI_CODIGO` texto(40), `FDI_CANTIDAD` float64, `FDI_STATUS` entero, `FDI_FECHAOPERACION` fecha | Líneas y fechas de operación |
| `a2InvCostosPrecios` | `FIC_CODEITEM` texto(50), `FIC_P01PRECIOSINIMPUESTO` float64 | PVP de lista P01 actual para la exportación administrativa |
| `Anulaciones/SOperacionInv` | `FTI_AUTOINCREMENT` autoincremental, `FTI_TIPO` entero | Referencias candidatas a operaciones anuladas |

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
- Los indicadores de ventas se basan en tipo 11, estado 1 y cabecera visible;
  la fecha usa `FDI_FECHAOPERACION` y el importe `FTI_TOTALNETO`. La
  interpretación contable y el significado de estados deben contrastarse con
  A2 antes de tomar cifras como oficiales. El importe neto no equivale al
  dinero cobrado.
- El Excel administrativo contiene Código, Nombre, Cantidad vendida, Precio de Venta, Precio Final y Porcentaje de descuento. Compara en base sin IVA el P01 actual (`a2InvCostosPrecios.FIC_P01PRECIOSINIMPUESTO`) con el precio final de línea (`SDetalleVenta.FDI_PRECIOCONDESCUENTO`) mediante `((PVP actual - PVF) / PVP actual) * 100`; no suma el IVA solo al PVP. P01 no conserva el precio histórico, así que el resultado es una comparación indicativa. Si P01 falta o no es positivo, Precio de Venta muestra “No se encontró registro” y el porcentaje queda en 0 %.
- `SFixed` se ha inspeccionado estructuralmente, pero no se infiere su
  semántica de mínimos. Los mínimos y agotados siguen deshabilitados.
- Cuentas, roles, permisos, bitácora e historial permanecen en PostgreSQL.
