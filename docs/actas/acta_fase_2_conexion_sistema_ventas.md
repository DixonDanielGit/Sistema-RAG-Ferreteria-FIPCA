# Acta de la Fase 2 — Conexión con el Sistema de Ventas

| Campo | Detalle |
|---|---|
| **Proyecto** | Sistema Web de Gestión de Inventario con Inteligencia Artificial |
| **Empresa** | FERRE-INVERSIONES PEREZ C.A. |
| **Desarrollador** | Dixon Daniel Bastias Hernandez |
| **Fase reportada** | Fase 2: conexión con el Sistema de Ventas de la ferretería |
| **Fecha de emisión** | 2 de diciembre de 2026 |
| **Fuente de datos** | Copia DBISAM de solo lectura, montada en `/dbisam` |
| **Estado** | Implementado y verificado técnicamente. Documento emitido para revisión y firma; aceptación formal pendiente |

---

## 1. Resumen para la gerencia

La Fase 2 quedó implementada. El sistema ya puede **consultar la información
del Sistema de Ventas sin modificarla**: catálogo, existencias, operaciones de
venta y detalles de venta. Sobre esa información funcionan el chat, el tablero
de indicadores, el módulo de estadísticas de ventas y las descargas en Excel.

En palabras sencillas:

- El personal puede preguntar por existencias, ventas de un período, productos
  más vendidos o productos con bajo stock, y recibir una respuesta redactada.
- El sistema **no escribe** en la base de ventas. La copia se monta en modo
  solo lectura y el lector no ejecuta operaciones de modificación.
- El chat usa **reglas deterministas**, no un modelo de lenguaje ni un servicio
  externo. No se envía información de la empresa a Internet.
- Los reportes de ventas están protegidos por la capacidad
  `estadisticas:ventas:consultar`; el rol `ventas` no la recibe por defecto.
- Las consultas del chat y las descargas XLSX quedan registradas en la
  bitácora.

La copia DBISAM validada tiene la misma estructura que la base real del Sistema
de Ventas. La puesta en marcha actual también permite ejecutar la API
nativamente en Windows y apuntar `DBISAM_DATA_PATH` a una ruta local, UNC o
unidad mapeada accesible para la cuenta de Windows; PostgreSQL permanece en
Docker. Para el modo contenedorizado se usa `DBISAM_HOST_PATH` con una carpeta
local del host. En ambos casos la aplicación no escribe en DBISAM. Leer la
carpeta activa de A2 es de mejor esfuerzo y no garantiza una transacción
coherente entre archivos mientras A2 los modifica. La interpretación contable
de estados y totales debe contrastarse con A2 antes de publicar cifras oficiales.

**Resultado técnico:** la suite unitaria reportó **833 pruebas aprobadas y 22
omitidas**; las 21 pruebas de integración de bitácora pasaron; las pruebas
focalizadas de la Fase 2, seguridad y validez DBISAM también pasaron. La
latencia quedó documentada en `docs/mediciones_chat_dbisam.md`.

---

## 2. Alcance entregado

### 2.1 Conexión de solo lectura con DBISAM

| Componente | Entrega |
|---|---|
| Lector DBISAM | `app/services/dbisam_lector.py` interpreta la geometría de los archivos `.dat` sin depender de ODBC ni de un motor SQL |
| Montaje | API nativa: `DBISAM_DATA_PATH`; API en Docker: `DBISAM_HOST_PATH` se monta en `/dbisam` con `read_only: true` |
| Validación | `scripts/validar_dbisam_copia.py` contrasta tablas, campos, índices presentes, conteos y relaciones sin exponer registros |
| Catálogo | `app/services/chat_dbisam.py` lee `Sinventario`, `SinvDep` y `Scategoria` |
| Ventas | `app/services/estadisticas_ventas.py` lee `SOperacionInv`, `SDetalleVenta` y `Anulaciones/SOperacionInv` |

DBISAM no es una base SQL: es un motor de archivos planos. Por eso la entrega
no incluye credenciales de base de datos para ventas ni consultas SQL
parametrizadas contra ese motor. La separación es deliberada: PostgreSQL
conserva cuentas, roles, permisos, bitácora e historial; DBISAM se lee
únicamente como fuente de catálogo y ventas.

### 2.2 Chat de inventario y ventas

- Interfaz en `/chat`, con conversaciones privadas por cuenta, estados de
  carga, error, respuesta y sin resultados.
- Persistencia en `chat_conversaciones` y `chat_mensajes` (migración `22_0`),
  con un máximo de 50 conversaciones por cuenta y 500 mensajes por conversación.
- **30 intenciones deterministas** y **47 variantes de redacción** cubiertas por
  pruebas.
- Fechas relativas y absolutas: hoy, ayer, anteayer, esta semana, semana
  anterior, este mes, mes pasado, año actual, fechas concretas y ventanas de
  “últimos N días”, con hora de Caracas.
- Productos por nombre o código, límites de ranking y rangos de existencia.
- Respuestas breves con total neto, unidades, rankings y período consultado.
  Las respuestas aclaran que el total neto **no equivale al dinero cobrado**.
- Exportaciones XLSX para catálogo, rankings, ventas por período y productos
  vendidos con stock bajo.

### 2.3 Tablero y reportes

| Pantalla | Contenido |
|---|---|
| `/dashboard` | Indicadores del catálogo, existencias DBISAM, desglose por categoría, actividad de cargas de los últimos 30 días y gráficas con Chart.js local |
| `/estadisticas-ventas` | Resumen del período, evolución, productos más y menos vendidos, período inicial por cuenta y descargas XLSX por sección |

El módulo de ventas usa operaciones tipo 11 con detalle y estado vigente, toma
la fecha de `FDI_FECHAOPERACION`, el importe de `FTI_TOTALNETO` y excluye las
operaciones registradas en `Anulaciones`. Los rankings de menos vendidos solo
incluyen productos con unidades netas positivas.

### 2.4 Seguridad, permisos y trazabilidad

- Capacidad `estadisticas:ventas:consultar` (migración `24_0`), asignada a
  `admin` y delegable desde **Roles**; no se concede por defecto a `ventas`.
- Preferencia personal del período inicial (migración `25_0`).
- CSRF de doble envío, JWT en cookie `HttpOnly`, control de sesión y permisos
  por capacidad.
- Copia DBISAM en solo lectura y API sin escritura sobre los archivos de ventas.
- Bitácora inmutable para consultas del chat, descargas XLSX y accesos a los
  reportes.
- Pruebas estáticas que verifican que `app/` no importa SDK de IA, `pgvector`,
  `requests`, `httpx` ni `aiohttp`, y que no hay claves de proveedores de IA.

---

## 3. Decisiones y límites

### 3.1 Decisiones de arquitectura

| Decisión | Motivo |
|---|---|
| Leer archivos `.dat` directamente | DBISAM no ofrece una conexión SQL estándar; el lector local evita depender de un driver propietario |
| Mantener la copia en solo lectura | La aplicación nunca debe modificar el Sistema de Ventas |
| Reglas deterministas en lugar de IA generativa | El alcance pide respuestas predecibles y auditables, sin enviar datos a servicios externos |
| Separar PostgreSQL y DBISAM | Las cuentas y la auditoría no se mezclan con el catálogo de ventas |
| No usar VPS ni VPN | La PC anfitriona y los depósitos están en la misma red local de la empresa |

### 3.2 Límites conocidos

- **La copia debe ser consistente.** No se debe montar la carpeta `Data` activa
  mientras A2 está escribiendo. Se recomienda una copia detenida o un respaldo
  consistente.
- **El stock no se presume cero.** Un producto sin fila en `SinvDep` se informa
  como “sin registro”; no se consolidan varios depósitos en silencio.
- **Los mínimos de `SFixed` no están habilitados.** La alerta de “stock bajo”
  sin un rango explícito no se calcula porque la semántica de mínimos no está
  validada.
- **Las cifras de ventas son netas, no cobradas.** `FTI_TOTALNETO` no equivale
  al dinero efectivamente cobrado. La interpretación de estados y anulaciones
  debe contrastarse con A2 antes de usarlas como cifras oficiales.
- **Las consultas de ventas releen los archivos grandes.** Cada consulta de
  ventas recorre aproximadamente 240 MB y tarda entre 1,5 y 3,7 segundos. Es
  aceptable para el uso previsto, pero es el punto a optimizar si aumenta la
  concurrencia.
- **No se midió una carga mixta buscador + reportes.** La búsqueda Full-Text
  vive en PostgreSQL y no comparte bloqueos ni caché con DBISAM; solo podría
  competir por CPU y disco bajo carga simultánea.
- **La lectura GET de `/estadisticas-ventas` no genera un evento por sí sola.**
  El acceso está protegido por la capacidad y la descarga XLSX sí se audita;
  si se requiere registrar cada consulta del reporte, debe agregarse un evento
  explícito en esa ruta.

---

## 4. Verificación ejecutada

### 4.1 Pruebas automatizadas

| Suite | Resultado |
|---|---|
| Suite unitaria completa (`tests/unit`) | **833 aprobadas, 22 omitidas** |
| Pruebas de bitácora (`tests/integration/test_bitacora_api.py`) | **21 aprobadas** |
| Pruebas de permisos, chat y propiedad de conversaciones | **39 aprobadas** |
| Pruebas de seguridad sin IA/red (`tests/security/test_sin_ia_en_busqueda_y_etl.py`) | **6 aprobadas** |
| Pruebas de endurecimiento de Compose y Dockerfile | **17 aprobadas** |
| Pruebas del validador DBISAM | **5 aprobadas** |

Las 21 pruebas de integración se ejecutaron con la API detenida porque
`tests/conftest.py` clona las bases y PostgreSQL no permite clonar una base en
uso. Al terminar, la API se volvió a levantar y `/salud` respondió `200`.

Durante la verificación se corrigió un defecto en `scripts/migracion_5_0.sql`:
creaba un índice sobre `usuarios.correo`, columna que la migración `23_0`
elimina. Eso impedía clonar la base de pruebas y hacía que las pruebas de
integración se omitieran. La migración ahora crea el índice solo si la columna
existe.

### 4.2 Latencia

Medición del 2 de diciembre de 2026 sobre la copia DBISAM validada, con 7.795
productos y 30.503 ventas en el rango anual. Detalle completo en
`docs/mediciones_chat_dbisam.md`.

| Escenario | Resultado |
|---|---:|
| Primera respuesta del chat tras arrancar | **117,61 ms** |
| Consultas de inventario calientes | **0,60 a 6,18 ms** |
| Stock por producto | **519,43 ms** p50 / **614,49 ms** p95 |
| Ventas del chat | **1,55 a 3,08 s** p50; máximo **3,67 s** |
| Reporte anual de ventas | **1,66 s** p50 / **1,97 s** p95 |
| Exportación XLSX de catálogo | **745 ms** p50 |
| Exportación XLSX de más vendidos | **1,68 s** p50 |

Referencia de uso interactivo: inventario con p95 menor a 1 s y ventas,
reportes y exportaciones con p95 menor a 5 s. Todos los casos medidos cumplen.

### 4.3 Validación de la copia DBISAM

El validador confirmó, para la copia observada:

- 7.795 productos en `Sinventario`, sin códigos vacíos ni duplicados.
- Cero existencias huérfanas entre `SinvDep` y `Sinventario`.
- Cero referencias huérfanas de depósito en `SinvDep`.
- Coherencia del subconjunto vigente de ventas tipo 11/estado 1.
- Presencia de los archivos `.idx` correspondientes.

El validador también deja visibles las referencias históricas de `Anulaciones`
que no tienen cabecera actual; no las repara ni les atribuye una causa. Esas
referencias quedan fuera del subconjunto vigente usado por el cálculo.

---

## 5. Puesta en marcha definitiva

### 5.1 Requisitos

- Para API nativa: ruta DBISAM accesible para la misma cuenta de Windows que inicia Uvicorn.
- Para API en Docker: copia local consistente accesible desde Docker Desktop.
- Migraciones `22_0`, `24_0` y `25_0` aplicadas en `ferreteria_usuarios`.
- Variables de producción configuradas fuera del repositorio.

### 5.2 Pasos

1. Para API nativa, configura `DBISAM_DATA_PATH` en `.env`. Si la unidad `Z:`
   está mapeada para la sesión de Windows que ejecutará Uvicorn:

   ```text
   DBISAM_DATA_PATH='Z:/a2_FIPCA_SE/Empre001/Data'
   ```

2. Asegura que las URL de PostgreSQL en `.env` usen `localhost` y el puerto
   publicado por Compose; inicia solo PostgreSQL:

   ```powershell
   docker compose up -d db
   ```

3. Aplica las migraciones pendientes, si las hubiera:

   ```powershell
   venv\Scripts\python.exe scripts\aplicar_migracion.py 22_0
   venv\Scripts\python.exe scripts\aplicar_migracion.py 24_0
   venv\Scripts\python.exe scripts\aplicar_migracion.py 25_0
   ```

4. Ejecuta la API nativamente en Windows para que use el acceso de la cuenta
   al recurso SMB:

   ```powershell
   venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
   ```

5. Permite TCP 8000 en el Firewall de Windows solo para la red privada y
   configura `URL_BASE` con el origen que usarán los navegadores. Comprueba la
   salud local:

   ```powershell
   Invoke-WebRequest -UseBasicParsing http://localhost:8000/salud
   ```

Para usar la API en Docker en lugar de la modalidad nativa, define
`DBISAM_HOST_PATH` con una copia local consistente y sigue el comando Docker
del [README](../../README.md). No uses una unidad mapeada SMB como origen bind
de Docker Desktop. En la modalidad nativa, si la ruta no existe o no es
accesible a la cuenta de Windows, la fuente DBISAM responde como no disponible.

---

## 6. Pendientes y observaciones

| Pendiente | Tipo | Observación |
|---|---|---|
| Firma del representante de la empresa | Administrativo | Este documento queda emitido para revisión y firma |
| Contrastar semántica de estados y anulaciones con A2 | Validación funcional | Necesario antes de publicar cifras como oficiales |
| Confirmar que la copia definitiva es consistente | Operativo | No montar `Data` activa |
| Medir carga mixta buscador + reportes | Rendimiento | No forma parte de la medición secuencial actual |
| Optimizar consultas de ventas si crece la concurrencia | Mejora | Hoy tardan entre 1,5 y 3,7 s por la lectura completa de DBISAM |

Estos pendientes no impiden la operación del módulo en el alcance validado. Los
que afectan la aceptación formal se registran en el Acta 8.

---

## 7. Conformidad

El suscrito declara haber ejecutado y verificado los trabajos descritos en este
informe, correspondientes a la Fase 2 del cronograma aprobado, sobre una copia
DBISAM de solo lectura con la misma estructura que la base real del Sistema de
Ventas.

| Rol | Nombre | Firma | Fecha |
|---|---|---|---|
| Desarrollador | Dixon Daniel Bastias Hernandez | | |
| Representante de la empresa | | | |
| Responsable del Sistema de Ventas (A2) | | | |

**Observaciones:**

______________________________________________________________________________

______________________________________________________________________________

---

## Anexo técnico

*Sección dirigida al personal técnico. No es necesaria para comprender el
informe.*

### A.1 Endpoints de la Fase 2

| Método | Ruta | Acceso | Uso |
|---|---|---|---|
| GET | `/dashboard` | sesión | Tablero de indicadores |
| GET | `/estadisticas-ventas` | `estadisticas:ventas:consultar` | Módulo de ventas |
| GET | `/chat` | sesión | Interfaz del chat |
| GET | `/api/v1/chat/conversaciones` | sesión | Lista las conversaciones propias |
| POST | `/api/v1/chat/conversaciones` | sesión | Crea una conversación |
| GET | `/api/v1/chat/conversaciones/{id}` | sesión y propiedad | Detalle de la conversación |
| POST | `/api/v1/chat/conversaciones/{id}/consultar` | sesión y propiedad | Responde una pregunta contra DBISAM |
| POST | `/api/v1/chat/exportaciones/xlsx` | sesión | Descarga Excel de una consulta admitida |
| GET | `/api/v1/estadisticas-ventas` | `estadisticas:ventas:consultar` | Totales, tendencia y rankings |
| GET | `/api/v1/estadisticas-ventas/xlsx` | `estadisticas:ventas:consultar` | Descarga Excel por sección |
| GET / PUT | `/api/v1/estadisticas-ventas/preferencia` | `estadisticas:ventas:consultar` | Período inicial por cuenta |

### A.2 Tablas DBISAM utilizadas

| Tabla | Uso |
|---|---|
| `Sinventario` | Código, descripción, categoría y marca |
| `SinvDep` | Existencia por producto y depósito |
| `Sdepositos` | Catálogo de depósitos |
| `Scategoria` | Traducción de códigos de categoría |
| `SFixed` | Campos candidatos de mínimos; no habilitan alertas |
| `SOperacionInv` | Cabeceras de operaciones |
| `SDetalleVenta` | Líneas, cantidades y fechas de operación |
| `Anulaciones/SOperacionInv` | Referencias de operaciones anuladas |

### A.3 Archivos principales

| Archivo | Función |
|---|---|
| `app/services/dbisam_lector.py` | Lectura binaria de tablas DBISAM |
| `app/services/chat_dbisam.py` | Intenciones, períodos, respuestas y stock |
| `app/services/chat_intents.py` | Catálogo de intenciones y entidades |
| `app/services/estadisticas_ventas.py` | Totales, evolución y rankings |
| `app/services/chat_exportaciones.py` | Exportaciones XLSX del chat |
| `app/services/reportes_excel.py` | Exportaciones del módulo de ventas |
| `app/api/v1/chat.py` | API de conversaciones y consultas |
| `app/api/v1/estadisticas_ventas.py` | API de reportes y preferencia |
| `docs/dbisam.md` | Mapa estructural de la copia |
| `docs/mediciones_chat_dbisam.md` | Medición de latencia |
| `tests/medir_chat_dbisam.py` | Medidor reproducible |

### A.4 Reproducción de las pruebas

```powershell
venv\Scripts\python.exe -m pytest tests\unit -q
venv\Scripts\python.exe -m pytest tests\integration\test_bitacora_api.py -q
venv\Scripts\python.exe -m pytest tests\security\test_sin_ia_en_busqueda_y_etl.py tests\security\test_compose_hardening.py tests\unit\test_validar_dbisam_copia.py -q
```

La suite de integración requiere detener la API para que `tests/conftest.py`
pueda clonar las bases. La API debe volver a levantarse al terminar.

### A.5 Medición de latencia

```powershell
venv\Scripts\python.exe tests\medir_chat_dbisam.py --repeticiones 10 --repeticiones-ventas 3
```

El medidor no escribe en la copia DBISAM y no requiere PostgreSQL.
