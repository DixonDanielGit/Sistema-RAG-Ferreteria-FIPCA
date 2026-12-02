# Registro de pruebas finales

## Semana 8: pruebas funcionales, permisos, seguridad y recuperacion

- **Fecha:** 2026-11-25
- **Estado actual:** Parcial; los flujos principales pasan, pero los objetivos de rendimiento de las pruebas de carga no se cumplen en esta maquina.
- **Alcance:** Primera ronda automatizada para respaldos/restauracion, autorizacion de sus rutas y controles estaticos/de seguridad. No se hizo una restauracion real.
- **Entorno:** Windows, interprete del entorno `venv` del proyecto y PostgreSQL local.

### Proteccion de datos durante las pruebas

No se ejecuto `docker compose down -v`, no se borraron volumenes y no se restauraron bases reales.

`tests/conftest.py` prepara las pruebas de integracion clonando las bases como `ferreteria_rag_test` y `ferreteria_usuarios_test`, aplica migraciones y elimina esas bases de prueba al terminar. Al iniciar una nueva sesion puede borrar y recrear esos dos nombres con `DROP DATABASE ... WITH (FORCE)`. Antes de volver a ejecutar pruebas que usan esta fixture, confirmar que esas bases son desechables y que no contienen datos que se deban conservar.

### Proceso y resultados

#### Pruebas aisladas sin dependencia de la base de datos

Comando ejecutado:

```powershell
venv\Scripts\python.exe -m pytest tests\unit\test_respaldos.py tests\unit\test_api_respaldos.py tests\unit\test_security.py tests\security\test_compose_hardening.py tests\security\test_seguridad_busqueda_etl.py tests\security\test_sin_ia_en_busqueda_y_etl.py -q
```

**Resultado: 101 passed, 2 warnings, 7.54 s.**

La ejecucion cubrio:

- Formato, contenido y rotacion de respaldos; proteccion del respaldo anterior ante fallos de exportacion.
- Validacion del archivo de restauracion, rechazo de rutas inseguras, restauracion transaccional y reaplicacion de permisos minimos de `app_ferreteria`.
- Autorizacion administrativa de las rutas de respaldo/restauracion y respuestas ante worker no disponible, ausencia de respaldo y trabajos activos.
- Endurecimiento estatico de Docker Compose/Dockerfile, seguridad de busqueda/ETL, politica de contrasenas y reglas que impiden incorporar IA a la busqueda.

Estas pruebas de restauracion usan sustitutos y archivos temporales: **no prueban una restauracion real contra PostgreSQL ni validan el contenido de un respaldo real**.

#### Suite completa y diagnostico de la primera falla

Se intento la suite normal:

```powershell
venv\Scripts\python.exe -m pytest tests\ -q
```

La ejecucion mostro fallos y errores desde el inicio y se detuvo manualmente para diagnosticar; por tanto, no es una suite completa aprobada.

Luego se ejecuto:

```powershell
venv\Scripts\python.exe -m pytest tests\ -q -x
```

**Resultado: 15 passed, 1 failed; 21.12 s.** La primera falla fue `tests/boundary/test_jwt_expiracion.py::TestExpiracionEnLaApi::test_un_token_vencido_no_accede_a_la_cuenta`. La prueba no pudo crear la cuenta porque la aplicacion no logro autenticarse en `ferreteria_usuarios_test` como `app_ferreteria`; PostgreSQL reporto fallo de autenticacion para ese rol. La prueba funcional no llego a verificar el comportamiento del token vencido.

En un intento que incluia `tests/security/test_csrf.py`, la primera corrida informo `39 passed, 9 skipped`; al repetirla con reporte de errores, informo `40 passed, 1 failed, 7 errors`. Los errores de configuracion tambien indicaron fallo de autenticacion del rol de aplicacion contra la base de prueba. Debido a esa variacion, las pruebas CSRF y las demas que dependen de la base se consideran **no verificadas**, no aprobadas.

### Evaluacion

- **Optimo:** 101 pruebas aisladas de respaldos, autorizacion de rutas y controles de seguridad pasaron.
- **Malo / bloqueante:** la suite integral y las verificaciones con PostgreSQL no terminan por el fallo de autenticacion de `app_ferreteria` contra la base de prueba.
- **Mejorable:** aparecieron dos avisos de dependencias (deprecacion en `starlette.testclient`/`httpx` y en PyMuPDF). No causaron fallos en las 101 pruebas aprobadas.
- **Pendiente:** probar autenticacion y permisos reales, CSRF, integraciones funcionales, seguridad de base de datos y recuperacion ante fallos; realizar la restauracion solo en un entorno/base desechable y verificar datos antes de aprobarla.

### Siguiente paso registrado en la primera ronda

Revisar de forma local y sin compartir secretos que la credencial configurada para `app_ferreteria` coincida con la del rol en PostgreSQL. Confirmar tambien que las bases `_test` son desechables. Cuando la conexion de prueba funcione, repetir primero las pruebas de integracion/seguridad con PostgreSQL y registrar aqui los resultados; despues planificar una restauracion de prueba aislada. No ejecutar esas pruebas contra los datos que aun se estan recuperando.

> **Seguimiento:** el desajuste local de credenciales se corrigio y los flujos se repitieron; ver la seccion siguiente. El registro de arriba conserva el resultado de la primera ronda.

## Semana 8: pruebas de carga (primera corrida)

- **Fecha:** 2026-11-25
- **Resultado de esa corrida:** Ambas pruebas quedaron bloqueadas por la autenticacion del rol de aplicacion contra las bases de prueba; se repitieron despues de alinear la configuracion local.
- **Alcance de esta ronda:** Pruebas opt-in existentes del repositorio. No se genero trafico concurrente contra el servidor en uso ni se inicio la API.

### Pruebas ejecutadas

#### Latencia de busqueda con 8.000 productos sinteticos

Comando:

```powershell
$env:PRUEBA_RENDIMIENTO='1'
venv\Scripts\python.exe -m pytest tests\stress\test_buscador_rendimiento.py -q -s
```

**Resultado: 1 failed, 2 warnings, 22.07 s.** El fixture preparo el catalogo sintetico de 8.000 productos en la copia de prueba, pero la primera consulta Full-Text no pudo conectarse como `app_ferreteria` a `ferreteria_rag_test`. La prueba fallo antes de medir latencias SQL o HTTP; por ello no hay valores p50/p95/p99 y no se puede evaluar el umbral p95 < 100 ms.

#### Ingesta de 20 archivos / 5.000 productos

Comando:

```powershell
$env:PRUEBA_ESTRES='1'
venv\Scripts\python.exe -m pytest tests\stress\test_etl_ingesta.py -q -s
```

**Resultado: 1 failed, 2 warnings, 20.16 s.** La prueba limpio las tablas `productos` y `archivos_subidos` de `ferreteria_rag_test`, pero fallo al crear la cuenta de prueba por el mismo error de autenticacion de `app_ferreteria` contra `ferreteria_usuarios_test`. No llego a enviar los 20 archivos ni produjo una medicion de duracion; el objetivo < 4.25 s no se evaluo. La limpieza se limita a la copia de prueba creada por `tests/conftest.py`, no a la base original.

### Evaluacion de carga

- **Optimo:** el conjunto sintetico de 8.000 productos pudo prepararse en la copia aislada de prueba.
- **Malo / bloqueante:** ninguna de las dos pruebas obtuvo una medicion valida debido al acceso fallido del rol de aplicacion a las bases `_test`.
- **Mejorable:** estas pruebas existentes son mediciones secuenciales con `pytest`/`TestClient`, no una prueba de concurrencia desde la red contra el PC anfitrion. Aunque pasaran, por si solas no cubririan usuarios concurrentes ni carga de red.
- **Pendiente:** resolver la autenticacion de prueba y repetir ambas mediciones; acordar usuarios concurrentes, duracion y criterio de aceptacion para una prueba adicional contra el anfitrion. No lanzar carga sobre el sistema real hasta validar su respaldo y ventana de prueba.

## Semana 8: correccion de defectos y revalidacion de flujos principales

- **Fecha:** 2026-11-25
- **Estado:** Flujos principales aprobados en las pruebas seleccionadas. La carga sigue parcialmente pendiente por incumplir los umbrales.

### Defecto corregido

La configuracion local tenia `DATABASE_URL_RAG` y `DATABASE_URL_USUARIOS` con la clave de ejemplo, mientras que `APP_DB_PASSWORD` contenia la credencial configurada. Las pruebas locales se conectan usando las URLs directas, por eso PostgreSQL rechazaba `app_ferreteria`. Se actualizaron unicamente las contrasenas de esas dos URLs para que coincidan con `APP_DB_PASSWORD`, codificandolas correctamente para URL. No se imprimio ni se registro el secreto y no se cambio la contrasena del rol en PostgreSQL.

### Ajustes de pruebas

- La expectativa de permisos del administrador se actualizo para incluir `consultar_historial_busquedas_global`, agregado por la migracion `21_0`.
- Las expectativas de la vista del buscador se alinearon con el panel de fuentes actual: el administrador ve los controles de carga y previsualizacion; ventas conserva la lista de fuentes sin controles de ingesta o eliminacion.
- La prueba de comodines/inyeccion ahora incluye un token aleatorio para que los datos ya existentes en la copia de catalogo no provoquen coincidencias accidentales.
- La prueba de ingesta de carga usaba nombres de vendedor numerados que el validador rechaza. El escenario usa ahora un nombre valido; no se relajaron las reglas de negocio.

### Verificacion de flujos

Comprobacion de conexion y expiracion de sesion:

```powershell
venv\Scripts\python.exe -m pytest tests\boundary\test_jwt_expiracion.py -q
```

**Resultado: 19 passed, 2 warnings, 21.49 s.**

Flujos de autenticacion, roles, buscador, CSRF e inyeccion SQL:

```powershell
venv\Scripts\python.exe -m pytest tests\integration\test_auth_login.py tests\integration\test_gestion_roles.py tests\integration\test_buscador.py tests\security\test_csrf.py tests\security\test_sql_injection.py -q
```

**Resultado: 145 passed, 51 warnings, 104.42 s.** Los avisos son deprecaciones de dependencias (Starlette/httpx, PyMuPDF y una constante HTTP de Starlette); no causaron fallos.

### Revalidacion de carga

Con 8.000 productos, 20 repeticiones SQL y 10 HTTP por consulta:

- SQL: p50 **79.24 ms**, p95 **95.37 ms**, p99 **111.75 ms**. Cumple por poco el umbral p95 < 100 ms.
- Endpoint HTTP: p50 **104.29 ms**, p95 **184.77 ms**, p99 **487.03 ms**. No cumple p95 < 100 ms.

Se repitio con 50 repeticiones SQL y 25 HTTP por consulta:

- SQL: p50 **85.63 ms**, p95 **147.21 ms**, p99 **246.78 ms**.
- Endpoint HTTP: p50 **128.42 ms**, p95 **461.82 ms**, p99 **700.86 ms**, maximo **2169.84 ms**.

La variacion es alta; ambas metricas p95 incumplieron el umbral en la repeticion mayor. No se cambio el limite para ocultar el resultado.

La ingesta de 20 archivos (5.000 productos) termino correctamente con HTTP 200 y 5.000 filas aceptadas, pero tardo **24.89 s** frente al limite configurado de **4.25 s**. La prueba falla solo en el tiempo; se confirma el guardado de las filas antes de esa asercion.

### Evaluacion y pendientes

- **Optimo:** autenticacion, autorizacion por roles, busqueda, CSRF e intentos de inyeccion pasaron; la ingesta guardo los 5.000 productos en la copia de prueba.
- **Mejorable:** las latencias de busqueda son variables y el endpoint excede el objetivo; la ingesta tambien excede su umbral por un factor aproximado de 5.9.
- **No verificado:** carga concurrente desde la red contra el PC anfitrion. Las mediciones de busqueda usan `TestClient` y son secuenciales.
- **Siguiente paso:** perfilar el coste de las consultas y de la ingesta antes de proponer optimizaciones o cambiar umbrales. Para la prueba del anfitrion, acordar cantidad de usuarios concurrentes, duracion y criterio de aceptacion. No extrapolar estas mediciones a otra maquina.

## Fase 2: latencia del chat y reportes DBISAM (2026-12-02)

La medicion completa esta en `docs/mediciones_chat_dbisam.md` y se reproduce con
`tests/medir_chat_dbisam.py`. Se ejecuto sobre la copia DBISAM de solo lectura
(7.795 productos, 30.503 ventas validas en 2026) sin conectarse a PostgreSQL.

- Primera respuesta del chat tras arrancar: **117,61 ms**.
- Inventario caliente: **0,60 a 6,18 ms**; stock por producto **519,43 ms** de
  mediana por la busqueda difusa sobre el catalogo.
- Ventas del chat: **1.551,00 a 3.079,80 ms** de mediana; maximo **3.665,73 ms**.
- Reporte anual de estadisticas: **1.662,28 ms** de mediana, p95 **1.966,61 ms**.
- Exportaciones XLSX: **745,36 ms** (catalogo) y **1.677,34 ms** (mas vendidos).

Permisos, propiedad de conversaciones y auditoria: **39 pruebas unitarias
pasan**. Bitacora: **21 pruebas de integracion pasan** con la API detenida, como
exige `tests/conftest.py` para clonar las bases. La busqueda Full-Text no
comparte bloqueos ni cache con DBISAM; no se midio una carga mixta
buscador+reportes, que queda como limite de esta corrida.
