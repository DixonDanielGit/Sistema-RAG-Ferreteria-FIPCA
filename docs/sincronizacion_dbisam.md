# Sincronización DBISAM → PostgreSQL

## Propósito y límites

La sincronización mantiene un espejo de los datos seleccionados de A2 en
`ferreteria_rag`. El origen DBISAM/Dbsys es **estrictamente de solo lectura**:
la aplicación interpreta archivos `.dat` y nunca ejecuta escrituras contra
DBISAM. Las operaciones `INSERT`, `UPDATE` y `DELETE` del sincronizador se
ejecutan mediante PostgreSQL y afectan las tablas `dbisam_*` y sus tablas de
seguimiento, no los archivos de A2.

Las consultas de catálogo, existencias y ventas leen el espejo PostgreSQL.
La aplicación valida que `FUENTE_CATALOGO=postgres` y
`FUENTE_VENTAS=postgres`; no se admite DBISAM como fuente de consulta. Esto no
cambia la dirección de la sincronización.

## Componentes

- `app/services/dbisam_lector.py` decodifica campos de archivos DBISAM `.dat`
  usando lectura binaria en modo `rb` por bloques alineados al tamaño de fila
  (`iterar_tabla_dbisam`). No carga el archivo completo en memoria y no usa
  ODBC ni una conexión SQL al motor DBISAM.
- `app/services/dbisam_sync.py` detecta cambios, normaliza y valida los
  registros, y escribe el espejo en PostgreSQL.
- `app/services/dbisam_sync_ventana.py` calcula la ventana de ventas, su marca
  de agua y cuándo corresponde reconciliar.
- `scripts/sincronizar_dbisam.py` es el punto de entrada CLI del sincronizador.
- `app/api/v1/sincronizacion.py` expone el inicio manual y el estado de las
  ejecuciones para administradores.
- `scripts/migracion_32_0.sql` crea el espejo en `ferreteria_rag`;
  `scripts/migracion_33_0.sql` agrega las marcas de fuente persistidas allí.

Las consultas de la aplicación leen el espejo PostgreSQL y no cargan un
snapshot DBISAM. La sincronización descrita en esta guía es el único proceso
operativo que lee los archivos fuente de A2.

## Recorrido de una ejecución

1. La ejecución obtiene la ruta DBISAM configurada y verifica que exista.
2. Abre una conexión a PostgreSQL usando `DATABASE_URL_RAG` y adquiere un
   bloqueo asesor para evitar dos sincronizaciones simultáneas.
3. Registra una ejecución en `dbisam_sync_ejecucion`.
4. Comprueba las marcas de cada archivo fuente. Lee y normaliza los archivos
   que corresponda procesar.
5. Escribe el espejo con lotes y UPSERT, registra incidencias de datos y
   actualiza el estado de cada conjunto.
6. Registra el resultado, duración y cantidades; libera el bloqueo de
   PostgreSQL.

Cuando un archivo se lee dos veces durante la comprobación de estabilidad, sus
marcas se comparan antes y después. Si cambia mientras se está leyendo, la
carga se reporta como parcial/inestable y no avanza su marca de fuente; otra
ejecución podrá intentarla nuevamente. Esta comprobación detecta cambios
observables, pero no crea una transacción coherente entre varios archivos.
Para una captura consistente, se debe usar una copia estable y coordinada con
A2.

### Archivos por conjunto

| Conjunto | Archivos fuente |
|---|---|
| Anulaciones | `Anulaciones/SOperacionInv.dat` |
| Catálogo | `Scategoria.dat`, `Sinventario.dat`, `Sdepositos.dat` |
| Existencias | `SinvDep.dat` |
| Precios | `a2InvCostosPrecios.dat` |
| Proveedores | `Sproveedor.dat`, `Sprovinvent.dat` |
| Tasas | `Smoneda.dat` |
| Ventas | `SOperacionInv.dat`, `SDetalleVenta.dat` |

Algunos archivos son opcionales. Si falta uno requerido, el conjunto puede
fallar; si falta uno opcional, se informa como no disponible y no se usa para
eliminar datos del espejo.

## Cómo decide qué leer

### Marcas de archivo

La migración `33_0` añade `marcas_fuente` en `dbisam_sync_estado`. Para cada
archivo se guarda en PostgreSQL una firma basada en dispositivo, identificador,
tamaño y fechas de modificación/cambio del sistema de archivos. **No es un
hash del contenido.**

- En la primera carga no hay marcas; se leen los archivos necesarios.
- Si la firma de un archivo no cambió, el sincronizador lo omite.
- Si cambia, se vuelve a leer ese archivo completo y se actualizan en
  PostgreSQL los datos correspondientes.
- Las marcas se avanzan solo después de una lectura estable. Si no hubo cambios
  de origen, todavía se puede actualizar el estado de la ejecución y del
  conjunto, aunque no se relean ni se vuelvan a escribir las filas de datos.
- La incrementalidad de ventas reduce qué operaciones se escriben, no qué
  bytes se leen: cuando cambian las cabeceras o las líneas de venta, se releen
  completos esos archivos y después se aplica la ventana temporal. Las líneas
  de compra se releen cuando cambian ellas, cambian las cabeceras compartidas
  o toca una carga completa; no se vuelven a leer solo porque cambió el archivo
  de líneas de venta. Si solo cambian las compras, las cabeceras se leen como
  contexto de la ventana, pero no se reescriben ventas ni se releen líneas de
  venta o usuarios. Un cambio solo en `Susuarios.dat` relee las cabeceras y
  líneas de venta para remapear el usuario, pero no vuelve a leer
  `SDetalleCompra.dat`. La reconciliación periódica y una carga inicial también
  procesan ventas completas.

Los conjuntos de catálogo, existencias, precios, proveedores, tasas y
anulaciones usan esta comparación por archivo. Para ventas, una marca de
archivo cambiada provoca la lectura de cabeceras y líneas, seguida de selección
temporal cuando no se requiere una carga completa.

### Ventana de ventas

El sincronizador guarda una marca de agua calculada a partir de las fechas de
emisión y de operación de los registros leídos.

- Si el espejo de ventas está vacío, no existe marca de agua o se pide una
  reconciliación completa, carga todas las cabeceras y líneas disponibles.
- En una carga incremental procesa operaciones dentro de la ventana desde la
  marca de agua, incluyendo todas las líneas de las operaciones seleccionadas.
- El solape predeterminado es de 7 días para capturar modificaciones recientes.
- Si la marca de agua tiene más de 24 horas, la ventana usa al menos el período
  de recuperación configurado, 30 días por defecto.
- La reconciliación periódica se ejecuta cada 168 horas por defecto. Lee ventas
  completas y permite marcar en el espejo registros que ya no están presentes
  en una lectura estable.

Los valores se pueden ajustar mediante `DBISAM_SYNC_SOLAPE_DIAS`,
`DBISAM_SYNC_RECUPERACION_DIAS` y
`DBISAM_SYNC_RECONCILIACION_HORAS`. Las incidencias —por ejemplo, una línea
sin cabecera— se registran para revisión; la aplicación no repara los datos de
origen.

El proyecto no dispone de un registro de cambios de DBSYS ni de un campo por
fila que identifique de forma fiable actualizaciones y borrados. Los IDs
autoincrementales y las fechas de operación no bastan para detectar cambios en
registros antiguos. Por ello, no se usa un cursor de último ID para omitir filas
del origen: primero habría que confirmar con el proveedor de DBSYS una interfaz
de cambios consultable en solo lectura. Si se incorpora, el cursor debe
persistirse en PostgreSQL y conservarse una reconciliación completa periódica.

### Diagnóstico de duración

El estado de sincronización informa `duracion_ms`, `filas_leidas` y
`filas_escritas` por conjunto. Compara varias ejecuciones: un conjunto de
ventas con muchas filas leídas y pocas escritas suele indicar el costo de
releer el historial completo cuando cambian los archivos fuente. Un conjunto
que tarda mucho sin filas leídas puede señalar latencia de PostgreSQL, estado
del proceso o acceso lento al sistema de archivos. Una ejecución `dry-run`
omite las escrituras de datos y ayuda a comparar el costo de lectura y
normalización, aunque conserva la conexión a PostgreSQL para consultar las
marcas y el estado.

Antes de aumentar el intervalo de sincronización, revisa el tamaño y el tiempo
de lectura de `SOperacionInv.dat`, `SDetalleVenta.dat` y
`SDetalleCompra.dat`, además del rendimiento de la carpeta de red montada en
`/dbisam`. Si la red es el cuello de botella, la mejora más efectiva es ejecutar
el sincronizador en un host cercano a la fuente y mantener el montaje de DBISAM
en solo lectura; PostgreSQL puede seguir siendo remoto. Copiar todos los
archivos por la red antes de cada corrida no elimina ese costo y nunca se deben
leer archivos mientras A2 los está modificando. El lector recorre registros por
bloques y el sincronizador normaliza y deduplica por streaming, de modo que no
se mantiene una copia completa del archivo ni de las filas crudas en memoria.
Sin embargo, cada conjunto conserva en memoria los registros normalizados
únicos para deduplicarlos antes del UPSERT. En ventas, la ventana temporal se
aplica después de leer, normalizar y deduplicar las cabeceras y líneas
completas; por ello reduce las filas enviadas a PostgreSQL, pero no los bytes
leídos ni la memoria necesaria para conservar el historial normalizado. La
marca de agua se calcula en una pasada adicional con memoria constante. La
duración también depende del tamaño de los archivos, la CPU, la memoria
disponible y el costo de los UPSERT e índices en PostgreSQL. Los registros
seleccionados se envían por lotes a PostgreSQL.

## Qué escribe y dónde

El sincronizador conecta explícitamente a PostgreSQL por `DATABASE_URL_RAG`.
Allí actualiza:

- tablas espejo como `dbisam_producto`, `dbisam_existencia`,
  `dbisam_venta` y `dbisam_venta_linea`;
- `dbisam_sync_estado`, con marcas, último resultado y métricas por conjunto;
- `dbisam_sync_ejecucion`, con inicio, fin y resultado de cada corrida;
- `dbisam_sync_incidencia`, con anomalías detectadas.

El mantenimiento de PostgreSQL elimina incidencias de más de 90 días y
ejecuciones de más de 365 días. Ninguna de estas operaciones abre un archivo
DBISAM para escritura. En Docker, el volumen de la fuente se monta con
`read_only: true`. Si la API se ejecuta nativamente en Windows, conviene además
dar a la cuenta del servicio permisos de solo lectura sobre la carpeta fuente.

## Configuración de la fuente

El valor de la ruta depende del modo de ejecución:

- **API nativa de Windows:** `DBISAM_DATA_PATH` puede apuntar a la unidad de
  red mapeada `Z:/a2_FIPCA_SE/Empre001/Data`, siempre que esté disponible para
  la misma cuenta que inicia Uvicorn.
- **API en Docker:** configura `DBISAM_HOST_PATH` con una copia local,
  consistente y accesible desde Docker Desktop. Compose la monta como
  `/dbisam` en modo de solo lectura y define dentro del contenedor
  `DBISAM_DATA_PATH=/dbisam`. `DBISAM_HOST_PATH` tiene prioridad sobre
  `DBISAM_DATA_PATH` al resolver el origen del montaje. No uses una unidad de
  red mapeada como origen del bind mount de Docker Desktop.

Al cambiar el origen montado o las variables de entorno, recrea la API para que
aplique la configuración. La ruta que realmente ve un contenedor se puede
comprobar inspeccionando el montaje `/dbisam` y confirmando que `RW` sea
`false`.

## Inicio, programación y estado

La sincronización automática está desactivada por defecto. Con
`DBISAM_SYNC_HABILITADO=true`, la API lanza `scripts.sincronizar_dbisam` en
modo `auto` cada `DBISAM_SYNC_INTERVALO_MINUTOS` (15 minutos por defecto).
Como la sincronización es el único proceso operativo que lee A2, programa las
ejecuciones teniendo en cuenta la carga del sistema de origen. Para reducirla,
se recomienda sincronizar una vez por la mañana, otra al mediodía y otra por
la tarde, en lugar de habilitar el intervalo de 15 minutos. Desactivarla solo
detiene esa programación: el inicio manual del administrador sigue disponible.

El botón **Sincronizar datos** llama a `POST /api/v1/sincronizacion/dbisam`,
que acepta la solicitud y lanza el proceso en segundo plano. La ruta requiere
rol de administrador, protección CSRF y confirmación de contraseña. Antes de
lanzar el ETL comprueba en solo lectura que la fuente responde, en un subproceso
con timeout (`DBISAM_SYNC_PREFLIGHT_SEGUNDOS`, 10 s por defecto): si la unidad
de A2 está desconectada, falla con `503` sin dejar ejecución `en_curso` ni lock
advisory tomado.

La interfaz **no bloquea la pantalla**: muestra una barra no modal con el botón
**Cancelar sincronización**, sigue el identificador de ejecución y avisa al
usuario cuando termina (éxito, parcial, error, timeout o cancelada). El
seguimiento se conserva durante una recarga de la página y también detecta
ejecuciones activas iniciadas desde otra pestaña o por la programación
periódica.

**Cancelar en cualquier momento:** `POST /api/v1/sincronizacion/dbisam/cancelar`
(admin, CSRF y contraseña actual) detiene el subproceso del ETL, cierra su
backend de PostgreSQL para liberar de inmediato el lock advisory y marca la
fila como `cancelada`. Los conjuntos ya confirmados en el espejo permanecen
íntegros; el conjunto en curso se revierte y se reintentará con solape en la
próxima corrida. A2 nunca se abre para escritura.

El límite duro de una ejecución se configura con
`DBISAM_SYNC_TIMEOUT_SEGUNDOS` (1800 s / 30 min por defecto). Un vigilancia en
la API interrumpe las ejecuciones `en_curso` que superan ese tiempo y libera el
lock, tanto para corridas manuales como periódicas.

El estado y la última ejecución se consultan en
`GET /api/v1/sincronizacion/dbisam/estado`, también con rol de administrador.
Revisa `en_curso`, `puede_cancelar`, `timeout_segundos`,
`ejecucion_en_curso.pid`, `ultima_ejecucion.resultado`, `filas_leidas`,
`filas_escritas`, `filas_incidencia`, `duracion_ms` y las incidencias recientes.
El endpoint no ofrece porcentaje ni tiempo restante estimado.

Durante una sincronización, la salida de CMD registra por cada archivo leído
su tamaño en bytes, filas procesadas, claves únicas, número de intento y tiempo
de lectura/normalización. El resumen por conjunto sigue mostrando las filas
escritas y la duración total, que incluye el trabajo de PostgreSQL. Estos
detalles son solo logs de la ejecución: no se guardan en una tabla ni requieren
migración. En la API nativa aparecen en la misma consola del servidor.

Para comprobar la lectura y validación sin escribir filas de datos ni
seguimiento en PostgreSQL, se puede ejecutar un dry-run:

```powershell
docker compose -f docker-compose.yml -f docker-compose.dbisam.yml run --rm --no-deps api python -m scripts.sincronizar_dbisam --modo auto --dry-run --json
```

El dry-run aún necesita acceso de lectura a la fuente y conexión de lectura a
`ferreteria_rag` para obtener las marcas y el estado existentes. No inicia una
ejecución persistente ni aplica cambios al espejo. La prueba real del botón no
es dry-run: realiza los UPSERT correspondientes en PostgreSQL.

## Migraciones requeridas

Aplicar en `ferreteria_rag`, en orden:

```powershell
venv\Scripts\python.exe scripts\aplicar_migracion.py 32_0
venv\Scripts\python.exe scripts\aplicar_migracion.py 33_0
venv\Scripts\python.exe scripts\aplicar_migracion.py 40_0
venv\Scripts\python.exe scripts\aplicar_migracion.py 41_0
venv\Scripts\python.exe scripts\aplicar_migracion.py 42_0
```

`32_0` crea el espejo y las tablas de ejecución/estado/incidencias.
`33_0` agrega las marcas persistidas por archivo. La migración 33 no toca
DBISAM/Dbsys; altera únicamente el esquema PostgreSQL del espejo. `40_0`
agrega el cliente de la venta y `41_0` agrega el nombre del usuario A2;
esta última reinicia las marcas de ventas para que la próxima sincronización
manual vuelva a leer el histórico. El usuario se obtiene uniendo
`SOperacionInv.FTI_USER` con `Susuarios.Code` y `Susuarios.Nombre`.
`42_0` agrega `pid` y `backend_pid` a `dbisam_sync_ejecucion` y permite el
resultado `cancelada`, para poder detener corridas colgadas y liberar el lock
advisory. Todas estas migraciones alteran solo PostgreSQL; ninguna escribe en
A2.

## Referencias de implementación

- Lector binario: `app/services/dbisam_lector.py`
- Lógica incremental y escrituras PostgreSQL:
  `app/services/dbisam_sync.py`
- Cálculo de ventana: `app/services/dbisam_sync_ventana.py`
- CLI: `scripts/sincronizar_dbisam.py`
- API de estado, inicio y cancelación: `app/api/v1/sincronizacion.py`
- Supervisión de timeout y cancelación: `app/services/dbisam_sync_supervision.py`
- Esquema: `scripts/migracion_32_0.sql`, `scripts/migracion_33_0.sql` y
  `scripts/migracion_42_0.sql`
- Usuario del espejo de ventas: `scripts/migracion_41_0.sql`
- Mapa estructural de tablas: [DBISAM](dbisam.md)
