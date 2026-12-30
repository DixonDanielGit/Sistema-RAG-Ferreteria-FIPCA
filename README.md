# Sistema Web de Gestión de Inventario y Buscador Comercial

Aplicación web para **FERRE-INVERSIONES PEREZ C.A.** que combina la gestión del
inventario con un buscador comercial sobre el catálogo real de productos y sus
proveedores.

- **Backend:** Python 3.11+ / FastAPI / Uvicorn / Pydantic
- **Base de datos:** PostgreSQL 16 con Full-Text Search nativo (`tsvector`/`tsquery`)
- **Frontend:** Jinja2 + Bootstrap 5 + JavaScript vanilla (fetch/AJAX) y
  Chart.js 4.5.1 para las gráficas de estadísticas
- **Interfaz:** SweetAlert2 global y DataTables Responsive en tablas; recursos
  locales en `app/static/vendor/` sin dependencia de CDN
- **Ingesta:** ETL 100 % local y determinista (openpyxl, PyMuPDF, python-docx y lectura de texto plano), sin modelos de IA ni servicios externos
- **Infraestructura:** Docker + Docker Compose

> Estado actual: **Fase 1 — Buscador Comercial de Proveedores y Productos**. La
> búsqueda se resuelve en milisegundos con PostgreSQL, sin embeddings, sin
> llamadas a modelos generativos y sin costo por consulta.

Las versiones fuente de las dependencias JavaScript se fijan en `package.json`.
Los archivos de distribución y sus licencias están incluidos en
`app/static/vendor/`, por lo que ejecutar la interfaz no requiere Node.js ni
conexión a un CDN. Se incluyen Chart.js 4.5.1, jQuery 3.7.1, DataTables 2.3.4,
Responsive 3.0.7, SweetAlert2 11.26.25 y el visor PDF.js 6.5.438 (Apache-2.0),
que dibuja el PDF del catálogo en cualquier navegador con el producto resaltado.

## Requisitos

- Docker Desktop con Docker Compose
- Python 3.11 o superior
- Git

## Puesta en marcha

```bash
# 1. Crear la configuración local a partir de la plantilla
cp .env.example .env
#    Edita .env y cambia TODAS las contraseñas y JWT_SECRET por valores propios

# 2. Instalar dependencias en el entorno virtual
python -m venv venv
venv\Scripts\activate            # Windows
source venv/bin/activate         # Linux / WSL / macOS
pip install -r requirements.txt

# 3. Levantar PostgreSQL + pgAdmin
docker compose up -d

# 4. Arrancar la API
uvicorn app.main:app --reload
```

| Servicio | URL | Credenciales |
|---|---|---|
| Aplicación (acceso) | http://localhost:8000/login | Usuario y contraseña de la base |
| Panel | http://localhost:8000/dashboard | Requiere sesión |
| Buscador | http://localhost:8000/search | Requiere sesión |
| Roles | http://localhost:8000/roles | Solo administradores |
| API (Swagger UI) | http://localhost:8000/docs | — |
| Estado del servicio | http://localhost:8000/salud | — |
| pgAdmin | http://localhost:8080 | `PGADMIN_DEFAULT_*` de `.env` |
| PostgreSQL | `localhost:5432` | `POSTGRES_*` de `.env` |

Generar un `JWT_SECRET` propio:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

### Levantar la aplicación en Docker

El `Dockerfile` construye la misma API que se ejecuta con `uvicorn`, sin
necesidad de instalar Python ni las dependencias en el equipo:

```bash
docker compose up -d --build          # PostgreSQL, pgAdmin y API
docker compose ps                     # deben verse los tres servicios
docker compose logs -f api            # registro de la aplicación
```

| Detalle | Valor |
|---|---|
| Imagen | `ferreteria-api:4.0` (Python 3.12 slim) |
| Contenedor | `api_ferreteria`, usuario sin privilegios `uid 10001` |
| Puerto | `API_HOST_PORT` de `.env` (8000 por defecto), solo en `BIND_ADDRESS` |
| Origen público | `URL_BASE` de `.env`, debe coincidir con la barra del navegador |
| Salud | `healthcheck` sobre `/salud` cada 30 s |
| Disco | Solo lectura (`read_only`); `/tmp` en memoria y originales en `/app/uploads` persistentes |

Dos avisos:

- **Cambia `API_HOST_PORT` si el 8000 está ocupado** (por ejemplo, porque la API
  de desarrollo sigue corriendo con `uvicorn`). El puerto del contenedor no
  cambia; solo el publicado en el equipo.
- **`URL_BASE` debe ser el origen real** con el que se abre el sistema. Si el
  puerto publicado es 8099, `URL_BASE=http://localhost:8099`; de lo contrario el
  CSRF rechaza los formularios con 403.

Para detener solo la aplicación:

```bash
docker compose stop api
docker compose rm -f api
```

### Iniciar Uvicorn localmente al iniciar sesion en Windows

En un equipo que use PostgreSQL en Docker y la API desde el entorno virtual,
registre una tarea de Windows desde PowerShell, en la raiz del proyecto:

```powershell
.\scripts\registrar_inicio_uvicorn.ps1
```

La tarea `FIPCA Uvicorn` se ejecuta en segundo plano al iniciar sesion con la
cuenta actual. Espera a que PostgreSQL de Docker este saludable, desactiva el
reinicio del contenedor `api` y lo detiene para evitar que compita por el puerto
8000. Luego inicia `venv\Scripts\python.exe -m uvicorn app.main:app` en
`0.0.0.0:8000`; PostgreSQL, pgAdmin y el worker de respaldos permanecen en
Docker. Agregue `-IniciarAhora` si tambien quiere ejecutar la tarea sin cerrar
sesion:

```powershell
.\scripts\registrar_inicio_uvicorn.ps1 -IniciarAhora
```

El proceso solo funciona mientras esa cuenta de Windows tenga una sesion
iniciada. Los registros quedan en
`%LOCALAPPDATA%\FIPCA\logs\uvicorn-windows.log`. No ejecute a la vez la API de
Compose y Uvicorn local en el mismo puerto. Para volver al modo API en Docker,
detenga y elimine la tarea, y luego levante la API y restaure su politica de
reinicio:

```powershell
Stop-ScheduledTask -TaskName "FIPCA Uvicorn"
Unregister-ScheduledTask -TaskName "FIPCA Uvicorn" -Confirm:$false
docker compose up -d api
docker update --restart=always api_ferreteria
```

### Conectar la fuente DBISAM (solo lectura)

Las consultas de catálogo, existencias y ventas de la aplicación se ejecutan
contra el espejo PostgreSQL. DBISAM/Dbsys se lee en modo de solo lectura
únicamente durante la sincronización; la aplicación no escribe en A2 ni usa
ODBC. Contrasta los supuestos funcionales con A2 antes de usar los indicadores
como cifras oficiales.

La ruta DBISAM se configura para el proceso de sincronización, según dónde se
ejecute la API:

**API nativa en Windows:** `DBISAM_DATA_PATH` debe ser accesible para la misma
cuenta de Windows que inicia Uvicorn. Para la unidad de red mapeada de esta
instalación:

```dotenv
DBISAM_DATA_PATH="Z:/a2_FIPCA_SE/Empre001/Data"
```

**API en Docker:** no uses la unidad mapeada `Z:` como montaje del contenedor.
Configura `DBISAM_HOST_PATH` con una copia local consistente y accesible para
Docker Desktop; Compose la monta como `/dbisam` en modo de solo lectura.
`DBISAM_HOST_PATH` tiene prioridad sobre `DBISAM_DATA_PATH` para elegir la ruta
del host, y la configuración del contenedor establece
`DBISAM_DATA_PATH=/dbisam`.

La aplicación exige `FUENTE_CATALOGO=postgres` y `FUENTE_VENTAS=postgres`.
No inicia ni refresca un snapshot DBISAM. Por tanto, las consultas normales
no vuelven a leer A2; el proceso de sincronización es el único lector operativo
de los archivos fuente. No montes la carpeta activa mientras A2 la modifica:
usa una copia estable y coordina las sincronizaciones, descritas en la
[guía de sincronización DBISAM](docs/sincronizacion_dbisam.md).

Para la modalidad Docker, construye y arranca la API con:

```bash
docker compose -f docker-compose.yml -f docker-compose.dbisam.yml up -d --build api
```

`Sinventario` alimenta el catálogo y `SinvDep` las existencias; los productos
sin fila se informan como “sin registro”, nunca como stock cero. La suma de
existencias se rechaza si aparece más de un depósito, en vez de consolidarlos
silenciosamente. La sincronización compara las marcas de los archivos antes y
después de leerlos; si cambian durante la lectura, no avanza sus marcas y el
conjunto podrá sincronizarse de nuevo. Esto detecta algunas escrituras
concurrentes, pero no garantiza una transacción coherente entre archivos
mientras A2 escribe. El flujo de ventas usa las cabeceras, líneas y anulaciones
indicadas en [el mapa estructural DBISAM](docs/dbisam.md); sus estados y
totales siguen sujetos a contraste con A2. Mínimos y productos agotados no se
ofrecen como indicadores validados. Para validar estructura, índices presentes
y relaciones sin mostrar registros:

```bash
docker compose -f docker-compose.yml -f docker-compose.dbisam.yml run --rm --no-deps api python -m scripts.validar_dbisam_copia /dbisam
```

El validador informa únicamente nombres de tablas, tamaños, conteos y
agregados de integridad; no muestra valores de registros. Comprueba que los
archivos `.idx` existan, pero no interpreta sus árboles ni confirma índices
declarados. La identidad, autorización, auditoría e historial de la aplicación
permanecen en PostgreSQL.

### Acceso desde la red local (LAN)

Para que otras computadoras y teléfonos de la oficina accedan por la IP fija
del servidor (por ejemplo `http://192.168.0.111:8000`), fije esa IP en el
router (reserva DHCP o IP estática), abra solo `API_HOST_PORT` (8000/tcp) en
el firewall del servidor para la subred local y ajuste `.env`:

```bash
BIND_ADDRESS=0.0.0.0     # la API se publica en la red local
API_HOST_PORT=8000
URL_BASE=http://192.168.0.111:8000
CORS_ORIGENES=http://192.168.0.111:8000,http://localhost:8000,http://127.0.0.1:8000
COOKIE_SEGURA=false      # sin HTTPS el navegador descartaria la cookie
CONFIAR_EN_PROXY=false
```

`db` (5432) y pgAdmin (8080) quedan siempre en `127.0.0.1` y no salen a la
red. Después de editar `.env` ejecute `docker compose up -d
--force-recreate` (el contenedor no relee `.env` al reiniciar) y compruebe
`http://192.168.0.111:8000/salud` desde otro dispositivo. Si cambia
`API_HOST_PORT`, cambie también `URL_BASE` y `CORS_ORIGENES`: con el origen
equivocado el CSRF rechaza los formularios con 403.

### Crear la primera cuenta

Mientras no exista ningún usuario, el alta está abierta: la primera cuenta
**debe** ser administradora (es el arranque del sistema). Después, solo un
administrador o una cuenta con la capacidad `usuarios:gestionar` puede
administrar cuentas. Solo el administrador puede asignar el rol protegido
`admin`.

```bash
curl -X POST http://localhost:8000/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{
    "cedula": "V-12345678",
    "nombre": "Dixon",
    "apellido": "Bastias",
    "usuario": "admin",
    "password": "ClaveSegura2026",
    "rol": "admin"
  }'
```

### Iniciar sesión

```bash
curl -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"identificador": "admin", "password": "ClaveSegura2026"}'
```

La respuesta trae `access_token`. Para usarlo:

```bash
curl http://localhost:8000/api/v1/auth/me \
  -H "Authorization: Bearer <access_token>"
```

En Swagger UI también puedes pulsar **Authorize** y pegar el token.

### Interfaz web

La aplicación sirve las pantallas desde el mismo proceso. Al iniciar sesión en
`/login`, el servidor deja el JWT en una cookie `HttpOnly` y un token CSRF en
una cookie legible; no hay que copiar nada a mano.

| Ruta | Descripción |
|---|---|
| `/login` | Acceso con nombre de usuario |
| `/dashboard` | Indicadores del catálogo, existencias sincronizadas desde A2 y gráficas de actividad |
| `/estadisticas-ventas` | Resumen y rankings de ventas del espejo PostgreSQL; requiere `estadisticas:ventas:consultar` |
| `/search` | Buscador comercial con el panel de fuentes |
| `/ayuda/manual` | Descarga del manual PDF; requiere sesión iniciada |

El Dashboard presenta indicadores del catálogo, existencias del espejo
PostgreSQL sincronizado desde A2, existencias registradas por categoría y
actividad de cargas de los últimos 30 días. El desglose por categoría usa
cantidades registradas del depósito indicado. Los códigos de
`Sinventario.FI_CATEGORIA` se traducen con la relación
`Scategoria.FD_CODIGO` → `Scategoria.FD_DESCRIPCION`; las categorías vacías se
agrupan como “Sin categoría” y los productos sin fila de existencia se
excluyen. Las cantidades cero o negativas se conservan tal como están
registradas. El validador también comprueba la relación de categorías sin
exponer registros. Sus gráficas usan Chart.js servido localmente e incluyen
leyendas, tooltips y una tabla accesible con los datos. El chat ya no genera
paneles estadísticos ni PDF:
responde en texto y ofrece Excel para descargar listas completas cuando está
disponible. Los informes de consultas agregadas incluyen un resumen, indicadores
y datos de detalle; las consultas de lista incluyen sus filas cuando están
disponibles.
Preguntar “Dame una lista de todos los productos del inventario” descarga el
catálogo completo con código, producto, marca, categoría y existencia
registrada. Una existencia sin fila en SinvDep queda indicada como “Sin fila” y
no como cero. Los filtros de categoría usan `Sinventario.FI_CATEGORIA`; las
consultas de stock cercano a cero aplican de -15 a 15 unidades, inclusive, y
excluyen filas ausentes. “Stock bajo” sin un rango no supone un mínimo no
validado.
Para una consulta de lista como “productos vendidos la semana pasada con stock
entre 0 y 15” o “productos vendidos la semana pasada con existencia cercana a
0”, el chat devuelve un resumen y permite descargar un XLSX. “Cercana a 0” usa
el rango de -15 a 15 unidades, inclusive. El dashboard y el
módulo independiente de estadísticas de ventas conservan sus gráficas.
El período corresponde a la semana completa anterior (lunes a domingo, hora de
Caracas); el stock procede del espejo PostgreSQL actualizado por la
sincronización y se excluyen productos sin fila de existencia.
Debajo de cada bloque estadístico del Dashboard y de estadísticas de ventas
hay un botón «Descargas». Cada botón genera un XLSX con las filas y columnas
de su propia estadística: indicadores, productos con existencia positiva,
categorías, actividad diaria, resumen del período, evolución o ranking.
Las consultas de ventas admiten hoy (también “esta mañana”), ayer (también “día
anterior” y “anoche”), anteayer, esta semana, la semana completa anterior, este
mes, el mes anterior, el trimestre y semestre actual o anterior, fechas
concretas, “hace N días” y ventanas móviles de
“últimos N días” que incluyen hoy (máximo 365), siempre con fecha local de
Caracas. Si no se indica período, se usa el mes actual hasta hoy y se menciona
en la respuesta. Los rankings respetan el N pedido hasta 100;
para límites superiores, el chat explica el máximo. El total reportado es neto
facturado y no equivale al dinero cobrado. Los datos sincronizados se consultan
en modo de solo lectura y las ventas inválidas o anuladas se excluyen según el
servicio de ventas. En modo estándar también se consultan desde el espejo
PostgreSQL precios P01 e IVA, categorías y marcas, proveedores y compras. Los
análisis admitidos incluyen comparación de
ventas, ticket promedio y ventas máximas/mínimas; no se infieren mínimos de
reposición ni métricas para las que falte una fuente. Las búsquedas entienden
formulaciones comunes y variantes tipográficas; si no hay una coincidencia
confiable, el chat no sustituye el producto por otro. Un seguimiento como
“¿Y el precio?” puede reutilizar el producto de la conversación; si hay varias
coincidencias, muestra las opciones en vez de escoger una al azar.
Las respuestas con listas o análisis habilitan la descarga en Excel solo si
hay datos para exportar: se usa el exportador estructurado cuando está
disponible y, en los demás casos, se exporta el resultado textual que mostró
el chat. Si la consulta no devuelve datos, no se muestra el botón ni se genera
un archivo vacío.

Las respuestas con datos y la cabecera del chat muestran el corte de los datos
sincronizados desde A2. Si el archivo fuente más antiguo supera 24 horas, se
advierte que los datos pueden estar desactualizados; los ceros posteriores al
corte no se presentan como confirmación de actividad en vivo. Los conteos
distinguen el inventario sincronizado desde A2 del catálogo cargado en el
Buscador. Los rankings de precios
muestran hasta cinco opciones; los de ventas admiten hasta 100, y las listas
extensas de existencias remiten a Excel.
Tras iniciar sesión, se abre esta vista; el buscador está disponible en la
navegación.

El panel y el buscador se adaptan a escritorio y móvil, y siguen el tema del
sistema operativo (claro u oscuro) hasta que se cambie con el conmutador.
El buscador también ofrece las últimas 50 búsquedas únicas de cada cuenta:
aparecen al enfocar el campo, se filtran al escribir y pueden borrarse desde la
misma pantalla.

## Despliegue en producción (Dokploy)

El despliegue usa la rama `Production` (así está creada en el repositorio) y el
archivo `docker-compose.prod.yml`. El `docker-compose.yml` sigue siendo el
entorno local y no se modifica.

| Detalle | Producción |
|---|---|
| Orquestación | Dokploy sobre Ubuntu, con Traefik y HTTPS automático |
| Servicios | `db` (PostgreSQL 16 + pgvector) y `api` (FastAPI) |
| Puertos publicados | Ninguno: Traefik entra al puerto interno `8000` de `api` |
| pgAdmin | No se despliega |
| Persistencia | Volúmenes `postgres_data` y `uploads` |
| Configuración | Variables de entorno de Dokploy, no archivos del repositorio |

### Requisitos previos

- VPS con Ubuntu y acceso SSH.
- Dominio con un registro DNS `A` apuntando a la IP del VPS.
- Puertos 22, 80 y 443 abiertos en el firewall del proveedor.

Instalación de Dokploy (en el VPS):

```bash
sudo apt update && sudo apt full-upgrade -y
curl -sSL https://dokploy.com/install.sh | sudo sh
```

El panel de Dokploy escucha en el puerto 3000. Restríngelo a tu IP o entra por
un túnel SSH; no lo dejes abierto a Internet.

### Crear el servicio en Dokploy

1. Sube la rama: `git push origin Production`.
2. En Dokploy: **Create Project → Compose**, conecta el repositorio y elige la
   rama `Production`.
3. Archivo Compose: `docker-compose.prod.yml`.
4. Define las variables de la tabla siguiente en **Environment**.
5. En **Domains**, agrega el dominio al servicio `api`, puerto de contenedor
   `8000`, y activa **HTTPS**.
6. Despliega. La primera construcción instala LibreOffice y las dependencias de
   Python, por lo que tarda varios minutos.

El Compose declara la red externa `dokploy-network` en `api` y `db`. Dokploy la
usa para enrutar el dominio y, al mismo tiempo, la API conserva acceso a la base
sin publicar ningún puerto en el host.

### Variables obligatorias

| Variable | Valor |
|---|---|
| `POSTGRES_USER` | `admin_ferreteria` |
| `POSTGRES_PASSWORD` | contraseña larga y aleatoria del superusuario |
| `POSTGRES_DB` | `ferreteria` |
| `APP_DB_PASSWORD` | contraseña URL-safe de 16+ caracteres para `app_ferreteria` |
| `JWT_SECRET` | secreto aleatorio de 32+ caracteres |
| `URL_BASE` | `https://tu-dominio` |
| `CORS_ORIGENES` | `https://tu-dominio` |

Opcionales: `JWT_EXPIRACION_MINUTOS`, `LOGIN_*` y los límites `ETL_*`.

Genera los secretos con:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

`APP_DB_PASSWORD` se inserta en la URL de conexión de PostgreSQL, así que debe
ser URL-safe: usa `secrets.token_urlsafe` y evita `@`, `:`, `/`, `?` y `#`.

> `ENTORNO`, `CONFIAR_EN_PROXY` y `COOKIE_SEGURA` están fijados en el Compose de
> producción. No los cambies: activan las cookies `Secure` y la confianza en el
> proxy TLS de Dokploy.

### Comprobar el despliegue

```bash
curl -fsS https://tu-dominio/salud
```

Después:

1. Abre `https://tu-dominio/login`.
2. Crea la primera cuenta administradora (mientras no exista ninguna, el alta
   está abierta; ver [Crear la primera cuenta](#crear-la-primera-cuenta)).
3. Verifica el certificado HTTPS, el inicio de sesión y la carga de un catálogo
   de prueba.

### Copias de seguridad

En **Configuración → Respaldos**, un administrador puede solicitar una copia
manual o programar una automática. Por defecto se ejecuta los lunes a las 02:00
(hora de Venezuela) y normalmente se conserva una sola copia: la anterior se
elimina solo después de crear la nueva correctamente. Cada archivo incluye las
bases `ferreteria_rag` y `ferreteria_usuarios`, los originales de `uploads/` y
un manifiesto. El administrador debe confirmar con su contraseña actual
cualquier solicitud de respaldo manual o restauración.

En el PC anfitrión, `BACKUP_HOST_PATH=../Respaldos` guarda los archivos en una
carpeta hermana del repositorio. Para producción, define `BACKUP_HOST_PATH` como
una ruta absoluta persistente fuera del repositorio y de `uploads/`; en Linux,
asegúrate de que el usuario del contenedor (UID 10001) pueda escribir en ella.
Al ejecutar la API directamente en Windows, `BACKUP_HOST_PATH` también se usa
como destino cuando `BACKUP_DIR` no está definido. En Docker Compose,
`BACKUP_DIR=/respaldos` apunta al montaje del anfitrión. Si cambias esta ruta,
reinicia la aplicación nativa o recrea los servicios `api` y `respaldo` con
Docker Compose.
La interfaz muestra el estado del worker y el último archivo. Esta copia queda
en el mismo equipo: copia periódicamente el archivo a otro dispositivo o una
ubicación externa para protegerte ante una falla del PC/VPS. El botón
**Restaurar último respaldo** reemplaza las dos bases de datos y los originales
de `uploads/`; antes crea una copia del estado actual. La copia restaurada debe
ser un archivo completo generado por el sistema. Prueba la restauración antes
de depender de las copias. Al completar, la copia del estado anterior queda
disponible; si la restauración falla, se conservan ambos archivos para recuperar
los datos.

Como alternativa de emergencia, se puede generar una copia manual desde consola.
Guarda ambos conjuntos fuera del VPS:

```bash
# PostgreSQL (las dos bases)
docker compose -f docker-compose.prod.yml exec -T db \
  pg_dumpall -U admin_ferreteria > respaldo_$(date +%F).sql

# Originales del ETL
docker run --rm -v <proyecto>_uploads:/datos -v "$PWD":/salida alpine \
  tar czf /salida/uploads_$(date +%F).tar.gz -C /datos .
```

El nombre real del volumen lo muestra `docker volume ls` (Dokploy lo prefija
con el nombre del proyecto). Para restaurar el SQL:

```bash
cat respaldo_2026-01-01.sql | docker compose -f docker-compose.prod.yml exec -T db \
  psql -U admin_ferreteria -d postgres
```

El nombre real del volumen lo muestra `docker volume ls` (Dokploy lo prefija
con el nombre del proyecto). La programación de la interfaz requiere que los
servicios `api`, `respaldo` y `db` estén activos.

> **Nunca uses `docker compose down -v` en producción**: elimina
> `postgres_data` y `uploads` sin posibilidad de recuperación.

### Primer arranque y esquema

`init.sql` solo se ejecuta cuando el volumen `postgres_data` está vacío. En un
VPS nuevo eso crea las bases `ferreteria_rag` y `ferreteria_usuarios`, los roles
y las tablas. Si el volumen ya contiene datos, no vuelvas a inicializarlo:
aplica las migraciones de `scripts/aplicar_migracion.py` y respalda antes.

### Validar el Compose antes de subir cambios

Con un `.env.production` local (ignorado por Git) que contenga las variables
anteriores con valores de prueba:

```bash
docker compose --env-file .env.production -f docker-compose.prod.yml config --quiet
docker compose --env-file .env.production -f docker-compose.prod.yml build api
```

## Sistema de Ayuda Interactiva (Driver.js)

Las pantallas ofrecen tours paso a paso en español, implementados con JavaScript
vanilla. Driver.js 1.14.0 se fija en `package.json` y `package-lock.json`; su
distribución y licencia se sirven desde `app/static/vendor/`, sin CDN ni
dependencia de red en el navegador.

- `app/static/js/tour-manager.js` configura Driver.js, traduce los controles,
  inicia tours mediante delegación de eventos y omite objetivos que no existen
  o no están visibles en la pantalla actual. También destruye el tour cuando se
  cierra un modal de Bootstrap o un `<dialog>`.
- `app/static/js/tour-steps.js` centraliza los pasos y el contenido de cada
  vista, formulario y diálogo.
- `app/static/css/tour-custom.css` aplica la paleta FIPCA, los tokens de
  `estilos.css`, contraste por tema claro/oscuro y capas por encima de los
  modales.
- `templates/_tour_button.html` mantiene el botón de ayuda accesible y uniforme.
  Los recursos comunes se cargan desde `templates/base.html`.

### Incorporar ayuda a una vista, módulo o formulario

1. Añada un botón de ayuda en el encabezado de la vista; en un modal o diálogo,
   colóquelo junto al título y separado del botón de cierre.
2. Marque con `data-tour` el encabezado, control o sección que explique cada
   paso. Use nombres únicos y descriptivos.
3. Agregue una entrada con el mismo nombre que `data-tour-start` en
   `tour-steps.js`. Describa qué hacer, si el campo es obligatorio y sus reglas
   de formato/validación reales.
4. Compruebe el tour con el elemento visible y en ambos temas. Los pasos de
   contenido dinámico u opcional se omiten hasta que su elemento esté visible.

Ejemplo mínimo:

```html
{% set tour_name = 'inventario' %}
{% include "_tour_button.html" %}
<input type="search" data-tour="inventario-busqueda">
```

```js
inventario: [
  {
    element: '[data-tour="inventario-busqueda"]',
    popover: {
      title: "Buscar productos",
      description: "Escriba el nombre o código del producto.",
    },
  },
],
```

**Estándar obligatorio:** toda nueva funcionalidad con vista o formulario debe
incluir su botón `data-tour-start`, atributos `data-tour` en los elementos
relevantes y los pasos correspondientes en `tour-steps.js`, con soporte para
modo claro y oscuro. No se debe cargar Driver.js desde un CDN.

**Panel de fuentes.** El administrador puede cargar lotes de hasta 20 archivos
PDF, XLSX, DOCX o TXT (máximo 100 MB cada uno). Durante el envío se muestra el
porcentaje de avance de cada archivo. Antes de guardarlo, el sistema previsualiza
cada catálogo y solicita confirmación; si un Excel tiene varias columnas de
precio, usted elige cuál importar y registra proveedor y vendedor para cada
archivo. El teléfono y correo del vendedor son opcionales; la moneda inicia en
USD y puede cambiarse a VES. Cada archivo conserva su propia nota (por ejemplo,
“descuento válido hasta mañana”), aunque se carguen varios. Si el lector no
encuentra información de IVA, la oferta se guarda como sin IVA (0 %); el
descuento por producto es opcional y la disponibilidad que informa el proveedor
no modifica el stock de la ferretería. Se leen tablas PDF con columnas
separadas, productos alineados por su posición en la página, hojas Excel con
encabezados en varias filas y fichas de productos en PDF o Word con etiquetas
como `SKU`, `Descripción` y `Precio`. Los datos que no se puedan reconocer o
validar se reportan y no se inventan. Si el PDF sí trae precios pero no una
cabecera legible, se activa un lector inferido según su formato (columnas de
presentación, bloques `PRECIO =`, códigos con etiqueta o rejillas de tarjetas);
sus resultados solo sustituyen al lector estándar cuando aportan al menos cinco
fichas creíbles. Un catálogo sin ninguna señal de precio se rechaza en lugar de
cargar medidas o modelos como productos. TOTAL TOOLS usa un lector por columnas que vincula el SKU, el nombre y el precio de cada producto sin tomar sus especificaciones técnicas como códigos. Los productos, sus ofertas y el historial
se guardan en una única transacción; si falla una oferta, se revierte el lote
completo. Los PDF escaneados sin capa de texto no se procesan porque todavía no
hay OCR. Un archivo con errores no detiene los demás. El panel muestra el
resultado y el historial de las últimas 100 cargas. Los códigos repetidos con
datos idénticos se consolidan en una sola ficha; si el mismo código aparece con
precios o datos distintos, ninguna variante se guarda hasta revisar el catálogo.
La vista previa muestra el total que se guardaría después de esa consolidación.
Ventas puede consultar el historial, pero no cargar catálogos. Los originales se
guardan bajo un nombre UUID en `UPLOADS_DIR` (un volumen persistente
`/app/uploads` en Docker), nunca en los estáticos. TXT también admite el orden
posicional documentado `codigo;nombre;precio;descripcion;marca`.

La extracción es **100 % local y determinista**: cada formato se interpreta con
su lector (pandas/openpyxl para Excel, pdfplumber para PDF, python-docx para
Word y lectura nativa para TXT) y la normalización se hace con reglas y
expresiones regulares auditables. No se envían archivos ni fragmentos a
servicios externos, no se usan modelos generativos ni embeddings y el ETL no
requiere claves de API de IA. Un archivo con formato incompatible o dañado se
rechaza solo a él con un mensaje claro —por ejemplo, «Formato de catálogo no
compatible, por favor verifique las columnas o use la plantilla estándar»— y el
resto del lote continúa. El ETL no admite CSV ni XLS.

**Recuperación de acceso.** El sistema local no solicita ni almacena correos de
usuarios. Si una persona olvida su contraseña, un administrador genera una
contraseña temporal desde la gestión de usuarios; la persona debe cambiarla al
iniciar sesión.

**Sesión por cookie y CSRF.** Además del encabezado `Authorization`, la API
acepta la cookie de sesión. Toda petición que modifique datos debe enviar el
encabezado `X-CSRF-Token` con el valor de la cookie `csrf_token`; los formularios
de la interfaz lo hacen automáticamente. Con `curl`, usa `-c cookies.txt` al
iniciar sesión y `-b cookies.txt` en las llamadas siguientes.

## Endpoints de la API

| Método | Ruta | Acceso | Descripción |
|---|---|---|---|
| POST | `/api/v1/auth/login` | público | Valida credenciales y entrega JWT + cookies |
| POST | `/api/v1/auth/register` | `usuarios:gestionar` (o público si no hay cuentas) | Alta de usuarios |
| GET | `/api/v1/auth/me` | autenticado | Datos de la cuenta actual |
| PUT | `/api/v1/auth/me` | autenticado | Actualiza nombre, apellido, usuario y cédula propios |
| PATCH | `/api/v1/auth/me/password` | autenticado | Cambia la contraseña propia y limpia el cambio obligatorio |
| GET | `/api/v1/auth/me/imagen` | autenticado | Obtiene la imagen de perfil propia |
| POST / DELETE | `/api/v1/auth/me/imagen` | autenticado | Guarda o quita la imagen propia |
| GET | `/api/v1/auth/usuarios` | `usuarios:gestionar` | Lista cuentas sin hashes ni imágenes |
| PUT | `/api/v1/auth/usuarios/{id}` | `usuarios:gestionar` | Actualiza cuenta y rol |
| PATCH | `/api/v1/auth/usuarios/{id}/rol` | `usuarios:gestionar` | Cambia el rol de una cuenta |
| PATCH | `/api/v1/auth/usuarios/{id}/estado` | `usuarios:gestionar` | Activa o desactiva una cuenta |
| POST | `/api/v1/auth/usuarios/{id}/restablecer-password` | `usuarios:gestionar` | Genera una clave temporal y obliga a cambiarla al entrar |
| GET | `/api/v1/auth/configuracion/admin` | `configuracion:diagnostico` | Consulta estado de bases y límites técnicos |
| POST | `/api/v1/auth/logout` | autenticado | Revoca las sesiones de todos los dispositivos, borra las cookies actuales y exige iniciar sesión otra vez |
| POST | `/api/v1/auth/logout-todos` | autenticado | Revoca todos los tokens de la cuenta, incluido el actual |
| GET | `/api/v1/notificaciones` | admin | Lista notificaciones recientes y pendientes |
| GET | `/api/v1/notificaciones/{id}` | admin | Consulta el detalle de una notificación propia |
| PATCH | `/api/v1/notificaciones/{id}/leida` | admin | Marca una notificación propia como leída |
| PATCH | `/api/v1/notificaciones/leidas` | admin | Marca como leídas todas las notificaciones propias |
| WS | `/api/v1/notificaciones/ws` | admin con cookie de sesión | Recibe el ID de avisos nuevos; el detalle se consulta por REST |
| GET | `/api/v1/auth/roles` | `usuarios:gestionar` | Catálogo de roles para asignarlos a cuentas |
| GET | `/api/v1/auth/roles/permisos` | admin | Catálogo fijo de capacidades |
| POST / PUT / DELETE | `/api/v1/auth/roles[/{id}]` | admin | Administra roles y sus capacidades |
| POST | `/api/v1/inventario/previsualizacion` | `catalogos:ingestar` | Analiza un catálogo sin guardarlo |
| POST | `/api/v1/inventario/extraccion-prueba` | autenticado | Extrae los productos en memoria y los devuelve en JSON, sin escribir en la base ni en disco |
| POST | `/api/v1/inventario/ingesta` | `catalogos:ingestar` | Importa los catálogos confirmados |
| GET | `/api/v1/inventario/archivos` | autenticado | Historial de las últimas 100 cargas |
| GET | `/api/v1/inventario/busqueda` | autenticado | Busca y pagina coincidencias; permite ordenar por código, producto, proveedor, precio o existencias |
| GET | `/api/v1/inventario/catalogo` | autenticado | Lista y pagina productos activos con orden por código, producto, proveedor, precio o existencias |
| GET | `/api/v1/inventario/productos/{id_producto}` | autenticado | Ficha del producto, proveedor, ofertas y archivo de origen |
| DELETE | `/api/v1/inventario/archivos/{id}` | `catalogos:eliminar` | Elimina un catálogo y sus productos |
| GET | `/api/v1/bitacora` | `bitacora:consultar` | Consulta la bitácora con filtros de fecha, usuario, módulo, IP y límite |
| GET | `/api/v1/bitacora/modulos` | `bitacora:consultar` | Módulos disponibles para el filtro del visor |
| GET | `/api/v1/historial-busquedas` | `consultar_historial_busquedas_global` | Consulta las búsquedas de cualquier cuenta con filtros de fecha, usuario, rol y texto; pagina de 50 en 50 (máximo 100) |
| GET | `/api/v1/estadisticas-ventas?desde=AAAA-MM-DD&hasta=AAAA-MM-DD` | `estadisticas:ventas:consultar` | Totales netos, tendencia y rankings por unidades desde el espejo PostgreSQL |
| GET / PUT | `/api/v1/estadisticas-ventas/preferencia` | `estadisticas:ventas:consultar` | Consulta o guarda por cuenta el período inicial del módulo |
| POST | `/api/v1/chat/exportaciones/xlsx` | autenticado | Descarga Excel de las consultas de lista y agregadas admitidas por el chat |
| GET | `/salud` | público | Estado de las bases de datos |
| GET | `/docs` | público | Documentación interactiva |

La búsqueda del catálogo registra un evento en el historial central solo
cuando es una búsqueda real. La interfaz envía `registrar_historial_global=1`
después del debounce de 350 ms, al enviar el formulario y al elegir un término
del historial; envía `0` al paginar o reordenar. Si el parámetro falta, el
servidor registra únicamente la primera página sin reordenamiento, de modo que
clientes antiguos tampoco duplican eventos.

Reglas de autenticación:

- El JWT expira a los `JWT_EXPIRACION_MINUTOS` (480 por defecto, 8 horas). La
  vigencia se cuenta desde que se emite el token (RF-01.3); `0` lo
  desactiva y no se recomienda.
- Cada token lleva la versión de sesión (`token_version`) de la cuenta. Cambiar
  la contraseña, restablecerla o cerrar todas las sesiones
  sube esa versión y deja obsoletos los tokens anteriores, aunque su firma siga
  siendo válida. El cambio voluntario de contraseña devuelve un token nuevo al
  cliente actual.
- El login bloquea temporalmente tras `LOGIN_MAX_INTENTOS` fallos por cuenta o
  por IP dentro de `LOGIN_VENTANA_MINUTOS`. Los bloqueos progresan por cada
  umbral repetido: 1, 5 y hasta 15 minutos; durante el bloqueo el endpoint
  responde `429` con el tiempo restante en `Retry-After`. Un acceso correcto
  reinicia el contador y el nivel progresivo. El estado se guarda en memoria:
  se pierde al reiniciar la API y no se comparte entre varios procesos o
  instancias; este limitador corresponde al piloto de un solo proceso.
- Los eventos sensibles (alta de administrador, cambio de rol,
  cambio o restablecimiento de contraseña, desactivación de cuentas, cierre de
  sesiones y bloqueo de login) generan una notificación persistente para cada
  administrador activo. Los avisos de bloqueo se agrupan por episodio. La
  campana actualiza en tiempo real mediante WebSocket; tras una desconexión,
  recupera el estado por REST. Al consultar la bandeja, se depuran los registros
  con más de 180 días.
  El WebSocket distribuye dentro de un solo proceso; con varias instancias se
  conserva la bandeja REST, pero para difusión inmediata se requiere un pub/sub
  compartido.
- La tabla de notificaciones vive en `ferreteria_usuarios`; aplique su
  migración incremental una vez antes de habilitar esta versión:

  ```powershell
  venv\Scripts\python.exe scripts\aplicar_migracion.py 19_0
  ```
- El token incluye el rol; la cuenta y sus capacidades vigentes se releen de la
  base en cada petición. Un cambio o revocación de permisos tiene efecto sin
  renovar el JWT, y desactivar una cuenta invalida sus tokens de inmediato.
- Solo `admin` puede crear, editar o eliminar roles y capacidades. `admin` está
  protegido y conserva acceso total; los roles asignados a cuentas no se
  pueden eliminar. Las capacidades se seleccionan de una lista fija del
  sistema, no son permisos CRUD arbitrarios.
- La administración de roles está en `/roles`, una pantalla exclusiva para
  `admin` con tarjetas ilustradas, búsqueda, cuatro resultados por página,
  edición, eliminación y consulta de capacidades y cuentas asignadas.
  Configuración conserva los datos del sistema y el diagnóstico técnico.
- La capacidad `consultar_historial_busquedas_global` habilita la vista
  **Historial de búsquedas** (`/historial-busquedas`), de solo lectura. Muestra
  las búsquedas de cualquier cuenta, incluidas las del rol administrador, con
  filtros por fecha, usuario, rol y texto. No se concede a `ventas` por
  defecto: se asigna de forma independiente desde **Roles**. Cada consulta a la
  vista queda registrada en la bitácora de auditoría.
- La capacidad `estadisticas:ventas:consultar` habilita el módulo de ventas
  `/estadisticas-ventas` y su API. La migración `24_0` la asigna a `admin`;
  queda disponible para delegarse desde **Roles**, pero no se concede por
  defecto al rol `ventas`. El rango de fechas es inclusivo. Se consultan
  operaciones tipo 11 con detalle y estado vigente, usando la fecha de
  operación `FDI_FECHAOPERACION` de sus líneas; se
  excluyen las operaciones que aparecen en `Anulaciones`. Los rankings de
  menos vendidos incluyen solo productos con unidades netas positivas. El
  total usa `FTI_TOTALNETO` y no equivale a dinero cobrado. Cada cuenta puede
  guardar desde el engranaje si quiere abrir el mes actual o un rango
  personalizado.
- Las pantallas `/usuarios`, `/perfil` y `/configuracion` muestran funciones
  según las capacidades. Las cuentas se desactivan en vez de borrarse; el
  último administrador activo no puede desactivarse ni perder su rol.
- La foto de perfil se almacena como WebP normalizado en `BYTEA`; se reciben
  JPEG, PNG o WebP de hasta 2 MB. Sin foto se muestra el avatar local.
- El buscador solo devuelve productos reales de la base de datos, con precio,
  proveedor y número de contacto; cuando no hay coincidencias lo indica
  claramente y nunca inventa productos ni precios.

La carga acepta un campo multipart repetido `archivos`. Para probarla desde
terminal con un token Bearer:

```bash
curl -X POST http://localhost:8000/api/v1/inventario/ingesta \
  -H "Authorization: Bearer <token>" \
  -F "archivos=@catalogo.txt"
```

Para verificar **solo la extracción** (el buscador trabaja con librerías
locales: `pypdf`, `pdfplumber`, `openpyxl` y `python-docx`) existe
`/api/v1/inventario/extraccion-prueba`. Lee el archivo en memoria y devuelve
los productos en JSON: no guarda el original en `uploads`, no crea el registro
en `archivos_subidos`, no inserta productos ni ofertas y no escribe en la
bitácora. Cualquier columna que el catálogo no traiga se devuelve en `null`,
para que se distinga "el proveedor no la envió" de "se perdió en la lectura":

```bash
curl -X POST http://localhost:8000/api/v1/inventario/extraccion-prueba \
  -H "Authorization: Bearer <token>" \
  -F "archivos=@catalogo.pdf" \
  -F "archivos=@lista.xlsx"
```

La respuesta trae un resultado por archivo (`estado`, `filas_ok`, `filas_error`,
`filas_duplicadas`, `detalle` y la lista completa en `productos`) más el
`persistido: false` que confirma que nada se guardó. Acepta el mismo
`selecciones_precio` que `/ingesta` cuando un `.xlsx` tiene varias columnas de
precio: en ese caso el archivo queda en `estado: pendiente` con sus
`opciones_precio`. Solo exige sesión válida, así que una cuenta sin capacidad
`catalogos:ingestar` también puede usarlo para revisar la lectura.

Desde la interfaz hay un atajo: en `/search`, el panel **Fuentes** muestra el
bloque violeta **"Probar extraccion (desarrollo)"**, visible solo mientras
`ENTORNO` no sea `produccion`. Se eligen los archivos ahí (usa su propio
selector, porque la zona de carga sube a `/ingesta` en cuanto se suelta el
archivo), se pulsa el botón y el JSON extraído se imprime en pantalla. Para
verlo en la pestaña **Red** de Firefox: abrir `/search`, pulsar `F12` →
pestaña **Red**, ejecutar la prueba y seleccionar la petición
`extraccion-prueba` → pestaña **Respuesta**. Si el catálogo es muy grande el
bloque se trunca a 300 000 caracteres y el JSON completo queda en esa pestaña.

Los `.xlsx` y `.docx` se revisan además contra paquetes ZIP dañados o con
relaciones de compresión anómalas. Cada archivo se limita a 20 000 filas de
catálogo; los PDF y documentos Word se limitan a 500 páginas. Esos límites, junto
con el techo de líneas de texto que se recorre al parsear un PDF o un TXT, se
pueden ampliar por entorno sin tocar el código: `ETL_MAX_FILAS_ARCHIVO`,
`ETL_MAX_LINEAS_TEXTO`, `ETL_MAX_PAGINAS_PDF` y `ETL_MAX_PAGINAS_DOCX`. Word se renderiza con LibreOffice
en la API para validar el número de páginas. Los productos se actualizan por
código; el proceso conserva el stock existente y fija el IVA en 16 %.

### Conectar pgAdmin a PostgreSQL

pgAdmin corre en otro contenedor, por lo que **no** debe usarse `localhost`
como host:

1. Abre http://localhost:8080 e inicia sesión.
2. Clic derecho en **Servers → Register → Server…**
3. **General** → Name: `Ferreteria`.
4. **Connection**:
   - Host: `db`
   - Port: `5432`
   - Maintenance database: `ferreteria`
   - Username / Password: los de `.env`
5. Guarda y despliega `ferreteria_rag` o `ferreteria_usuarios`.

Para ver el MER: clic derecho sobre una base → **ERD For Database**.

## Bases de datos

El esquema se define en `init.sql` y crea dos bases:

| Base | Tablas | Uso |
|---|---|---|
| `ferreteria_rag` | `archivos_subidos`, `proveedores`, `categoria`, `productos` | Catálogo, ofertas y proveedores; búsqueda con `tsvector` e índices GIN |
| `ferreteria_usuarios` | `rol`, `permiso`, `rol_permiso`, `usuarios`, `notificaciones_seguridad`, `configuracion_alertas_reposicion`, `estado_alertas_reposicion`, `notificaciones_reposicion`, `historial_busquedas`, `bitacora_busquedas`, `bitacora` | Autenticación local, capacidades, perfiles, preferencias, avisos e historial/auditoría |
| `ferreteria` | — | Base de mantenimiento (la usa pgAdmin para conectarse) |

### Dos roles de base de datos

| Rol | Uso | Privilegios |
|---|---|---|
| `admin_ferreteria` | Administración y tareas puntuales | Superusuario |
| `app_ferreteria` | **La API** | Solo datos: catálogo, cuentas y roles; catálogo de capacidades de solo lectura; `SELECT/INSERT` en la bitácora. Sin `CREATE`, sin `DELETE` de usuarios, sin acceso a la estructura |

La contraseña de `app_ferreteria` se define en `APP_DB_PASSWORD` (`.env`) y
`init.sql` la aplica al crear el volumen. La API nunca usa la cuenta de
superusuario.

### Recrear el esquema

`init.sql` solo se ejecuta cuando el volumen `postgres_data` se crea por
primera vez. Para volver a aplicarlo:

```bash
docker compose down -v   # ¡elimina todos los datos!
docker compose up -d
```

Si ya tienes datos, aplica las migraciones idempotentes sin borrar nada. La
migración `3_0` agrega los metadatos de ingesta y `9_0` prepara los índices de
Full-Text Search:

```bash
venv\Scripts\python.exe scripts\aplicar_migracion.py 2_5
venv\Scripts\python.exe scripts\aplicar_migracion.py 3_0
venv\Scripts\python.exe scripts\aplicar_migracion.py 5_0
venv\Scripts\python.exe scripts\aplicar_migracion.py 6_0
venv\Scripts\python.exe scripts\aplicar_migracion.py 7_0
venv\Scripts\python.exe scripts\aplicar_migracion.py 8_0
venv\Scripts\python.exe scripts\aplicar_migracion.py 9_0
venv\Scripts\python.exe scripts\aplicar_migracion.py 12_0
venv\Scripts\python.exe scripts\aplicar_migracion.py 13_0
venv\Scripts\python.exe scripts\aplicar_migracion.py 14_0
venv\Scripts\python.exe scripts\aplicar_migracion.py 15_0
venv\Scripts\python.exe scripts\aplicar_migracion.py 16_0
venv\Scripts\python.exe scripts\aplicar_migracion.py 17_0
venv\Scripts\python.exe scripts\aplicar_migracion.py 18_0
venv\Scripts\python.exe scripts\aplicar_migracion.py 19_0
venv\Scripts\python.exe scripts\aplicar_migracion.py 20_0
venv\Scripts\python.exe scripts\aplicar_migracion.py 21_0
```

> La migración `18_0` agrega `usuarios.token_version`, que permite revocar los
> JWT emitidos antes de un cambio de contraseña, rol o del cierre de
> todas las sesiones.

> La migración `20_0` agrega el historial privado de búsquedas en
> `ferreteria_usuarios`. Aplícala antes de habilitar esta versión; los términos
> se conservan por cuenta hasta un máximo de 50 y se pueden borrar desde el
> buscador.
>
> La migración `21_0` agrega `bitacora_busquedas`, el historial central de
> búsquedas, y la capacidad `consultar_historial_busquedas_global`. Es
> independiente del historial privado: borrar los términos propios no elimina
> los eventos centrales. El rol `admin` conserva el acceso total; la capacidad
> puede asignarse a cualquier otro rol desde **Roles**. Aplícala antes de
> habilitar la vista **Historial de búsquedas**.

> Las migraciones `4_0` y `7_0` conservan columnas heredadas de un diseño
> anterior con embeddings. La aplicación actual no las lee ni las escribe: toda
> la búsqueda usa Full-Text Search nativo.

La migración `5_0` agrega la imagen de perfil y protege la unicidad sin
distinguir mayúsculas; se ejecuta en `ferreteria_usuarios` y conserva los datos.
Debe aplicarse antes de desplegar una versión que use las vistas de cuenta.

La migración `6_0` agrega el catálogo cerrado `permiso`, la relación
`rol_permiso` y protección del rol `admin`. Asigna todas las capacidades
vigentes al rol `admin` y es seguro volver a ejecutarla para completar esas
asignaciones si una ejecución anterior dejó la relación vacía. Conserva
usuarios y roles existentes; aplíquela antes de arrancar la API de esta versión.

La migración `8_0` completa el proveedor de los productos a partir del archivo
de origen cuando ese archivo ya tiene proveedor registrado. No adivina la
asociación de los catálogos históricos que no guardaron ese dato.

La migración `9_0` agrega la capacidad `bitacora:consultar` y la asigna al rol
`admin`. Se ejecuta en `ferreteria_usuarios`, es idempotente y no altera los
eventos ya registrados; después de aplicarla, la capacidad aparece en la
pantalla de Roles para asignarla a otros perfiles.

La migración `12_0` agrega observaciones comerciales compartidas por catálogo
y notas particulares por producto. Se ejecuta en `ferreteria_rag` sin alterar
los datos existentes. Los cambios se registran en la bitácora y están
disponibles para cualquier usuario autenticado.

La migración `13_0` agrega `token_confirmacion` a `archivos_subidos` para la
ingesta diferida: la previsualización genera el token y la confirmación consume
el mismo registro, sin volver a subir ni volver a extraer el archivo. Se
ejecuta en `ferreteria_rag`, es idempotente y conserva los catálogos ya
cargados. **Aplíquela antes de usar la carga normal**: sin esta columna, la
prueba de extracción puede leer el PDF correctamente, pero la carga falla al
registrar la previsualización en la base de datos.

La migración `14_0` agrega los pesos A/B/C/D al `tsvector` del Buscador
Comercial para que el nombre del producto pese más que la descripción. Recrea
la columna generada y su índice GIN; se ejecuta en `ferreteria_rag`, conserva
los productos y puede repetirse sin cambiar los datos. Aplíquela después de
`9_0` para que las mediciones de relevancia usen el mismo índice que la API.

La migración `15_0` agrega `debe_cambiar_clave` a `usuarios`: cuando un
administrador restablece una contraseña entrega una clave temporal y la persona
debe cambiarla al entrar. Se ejecuta en
`ferreteria_usuarios`, conserva todas las cuentas, reafirma los mismos permisos
del rol `app_ferreteria` y puede repetirse sin riesgo.

La migración `23_0` elimina `usuarios.correo` y la tabla
`tokens_recuperacion`. Aplíquela en instalaciones existentes con
`venv\Scripts\python.exe scripts\aplicar_migracion.py 23_0`. No modifica los
datos de contacto de proveedores.

La migración `24_0` agrega la capacidad `estadisticas:ventas:consultar` en
`ferreteria_usuarios` y se la asigna a `admin`. Aplíquela en instalaciones
existentes antes de habilitar `/estadisticas-ventas`:

```powershell
venv\Scripts\python.exe scripts\aplicar_migracion.py 24_0
```

La migración `25_0` crea la preferencia personal del período inicial de
estadísticas de ventas. Aplíquela en `ferreteria_usuarios` para habilitar el
engranaje de configuración:

```powershell
venv\Scripts\python.exe scripts\aplicar_migracion.py 25_0
```

La migración `26_0` guarda el estado del tour guiado por cuenta y `27_0` crea
la configuración compartida y la bandeja separada de sugerencias de reposición.
En instalaciones existentes aplique ambas en `ferreteria_usuarios`:

```powershell
venv\Scripts\python.exe scripts\aplicar_migracion.py 26_0
venv\Scripts\python.exe scripts\aplicar_migracion.py 27_0
```

La migración `28_0` agrega estados independientes de completado y posposición
para Seguridad y Reposición. Aplíquela después de `27_0` en
`ferreteria_usuarios` para habilitar el centro `/notificaciones`:

```powershell
venv\Scripts\python.exe scripts\aplicar_migracion.py 28_0
```

La migración `29_0` guarda junto con cada respuesta del chat si tiene una
exportación disponible. Así, abrir conversaciones no vuelve a analizar el
catálogo sincronizado para reconstruir el botón de Excel. Los mensajes guardados antes
de esta migración conservan su contenido, pero no tendrán el botón de descarga.
Aplíquela en `ferreteria_usuarios`:

```powershell
venv\Scripts\python.exe scripts\aplicar_migracion.py 29_0
```

La migración `30_0` crea las concesiones individuales de la categoría
Administrativa. Aplíquela en `ferreteria_usuarios` antes de desplegar esta
funcionalidad:

```powershell
venv\Scripts\python.exe scripts\aplicar_migracion.py 30_0
```

La cuenta cuyo username sea `admin` (sin distinguir mayúsculas) tiene acceso
directo y es la única que puede concederlo o revocarlo desde **Usuarios**. Las
concesiones no pertenecen a los roles ni se heredan. En **Chatbot**, las cuentas
autorizadas pueden activar **Modo Administrativo** para consultar ventas por
período. El campo queda vacío al cambiar de modo; abre **Preguntas sugeridas** y
elige una consulta administrativa para cargarla. Después de enviarla, usa
**Descargar Excel** si hay ventas en el período. Si no hay datos, no se genera
el archivo ni se muestra el botón. Mientras el modo esté activo, solo están
disponibles las consultas administrativas; desactívalo para volver al chat
normal. La categoría
administrativa ofrece seis ejemplos adicionales: hoy, esta semana, este mes, el
mes pasado, los últimos tres meses y el año pasado. Al activar o desactivar el
modo, el campo de consulta queda vacío; selecciona una sugerencia para cargar
la pregunta que quieras enviar. El Excel administrativo sigue el formato de
`formato a seguir.xlsx` y contiene una sola hoja **Detalle de ventas** con una
fila por línea vigente. Más arriba de la tabla se muestran el título, el período
consultado, las tasas **BCV** y **Paralelo**, la brecha cambiaria y una
descripción de cómo analizar el archivo. Los importes y porcentajes muestran
exactamente dos decimales visibles, mientras que los cálculos conservan su
precisión. Si no hay ventas en el período, no se muestra el botón ni se genera
un Excel vacío.
Las columnas son **Fecha de venta**, **Codigo**, **Nombre**, **Cantidad
vendida**, **Precio por unidad ($) paralelo**, **Precio por unidad ($) BCV**,
**Conversión total en Bs**, **Descuento (%)** y **Precio base**. La conversión
total en Bs conserva su cálculo con el precio fuente de venta y la última tasa
Paralelo registrada. Precio por unidad paralelo se calcula como conversión
total en Bs dividida entre la tasa BCV vigente y la cantidad vendida. Precio
por unidad BCV se toma directamente de
`a2InvCostosPrecios.FIC_P01PRECIOTOTALEXT` (P01 vigente en moneda extranjera),
no representa necesariamente el precio histórico de la operación. Descuento
(%) compara el Precio base con el precio por unidad paralelo:
`(Precio base − Precio por unidad paralelo) ÷ Precio base`. Positivo indica
que se vendió por debajo del P01 y negativo por encima; no equivale a
rentabilidad, que requiere conocer el costo. Si no se encuentra Precio base,
muestra “No calculable”. Precio base sigue siendo el P01 actual. Todas las
filas usan la última tasa Paralelo registrada en
`Smoneda.FM_FACTOR` y el promedio BCV más reciente publicado por DolarAPI; las
tasas se consultan una vez al generar el archivo. Si falta una tasa válida, la
descarga responde 503. Se excluyen operaciones anuladas.

Las preguntas y descargas de esta intención se conservan en la bitácora con el
marcador `modo_administrativo`; solo el username `admin` puede ver esas filas
desde la API y sus filtros de módulos. La visibilidad no depende del rol ni de
la concesión para usar la función. Aplique también la migración `31_0` en
`ferreteria_usuarios` para conservar la marca administrativa en los mensajes
del chat y volver a comprobar el permiso antes de ofrecer una descarga al
restaurar una conversación:

```powershell
venv\Scripts\python.exe scripts\aplicar_migracion.py 31_0
```

En **Modo Administrativo** se pueden pedir productos vendidos para una fecha
(`30/11/2026`), un rango de fechas explícito o relativo (`entre ayer y hoy`),
un mes (`noviembre 2026`), el mes actual o pasado, los últimos N meses, el año
actual hasta hoy, el año pasado completo, un año calendario explícito o los
últimos N años. Los rangos de «últimos N meses/años» son
móviles; `año pasado` y un año explícito son años calendario. Cuando hay resultados, la respuesta indica que el Excel está disponible para
descarga. El chat muestra hasta 50 productos ordenados por unidades
vendidas y recorta la lista si el mensaje superaría el límite de 5000
caracteres, indicando cuántos se muestran; el Excel conserva el detalle completo
por fecha y documento.

Los análisis de **descuento histórico** y **recargo sobre costo** también son
exclusivos del Modo Administrativo. El descuento compara
`SDetalleVenta.FDI_PRECIOSINDESCUENTO` con `FDI_PRECIOCONDESCUENTO`:
`((precio sin descuento - precio final) / precio sin descuento) * 100`.
El recargo compara el precio sin descuento con el costo capturado en esa misma
línea (`FDI_COSTOACTUALEXT`):
`((precio sin descuento - costo de la línea) / costo de la línea) * 100`.
Ambos valores se normalizan a USD cuando la operación requiere conversión.
Un resultado positivo indica, respectivamente, venta por debajo del precio de
lista o precio de lista superior al costo; cero indica igualdad y negativo
indica precio de venta por encima del precio de lista o precio de lista por
debajo del costo. Bases ausentes o no positivas se marcan como “No calculable”,
nunca como cero. Se pueden filtrar resultados negativos, cero, positivos o por
comparaciones/rangos porcentuales. Su Excel muestra el detalle histórico de las
líneas que coinciden, separado del informe administrativo general que usa P01
y costo actuales. La consulta de listas detalladas de ventas y cualquier
análisis financiero requiere el Modo Administrativo; los conteos y rankings
operativos de unidades vendidas siguen disponibles en modo estándar.

Como atajo, «vendidos por debajo de costo» filtra recargos históricos
negativos. Una solicitud de lista con «utilidad 0» (o margen/ganancia cero)
conserva el resumen y el Excel general de ventas del período: no filtra las
líneas por porcentaje y usa la misma hoja «Detalle de ventas» que una consulta
sin esa frase. Los demás filtros porcentuales siguen usando el análisis
histórico. Sin período explícito se consulta el mes actual. Los rangos se
pueden indicar como `desde el 1 al 9 de diciembre` o, para días del mismo mes
y año, `desde el 1-29/11/2026`.

En el Excel administrativo, el PVP se toma de
`a2InvCostosPrecios.FIC_P01PRECIOSINIMPUESTO` (lista P01 actual), relacionado
por `FIC_CODEITEM` con `SDetalleVenta.FDI_CODIGO`; el PVF es
`FDI_PRECIOCONDESCUENTO`. El porcentaje usa
`((PVP actual - PVF) / PVP actual) * 100`; compara el precio de lista de hoy con
el precio de una venta pasada y no representa necesariamente el descuento
histórico aplicado en esa venta. Si P01 falta o no es positivo, el precio de
referencia muestra “No se encontró registro” y el porcentaje queda en 0 %.
La copia no permite confirmar por estos campos la forma real de pago en USD.

En **Modo Administrativo**, una auditoría de una operación puede solicitarse
con los campos `Venta en Bs` o `Venta en efectivo USD`, `Monto Sistema USD` y,
si aplica, `descuento comercial` en porcentaje (por ejemplo: “Venta en Bs;
Monto Sistema USD: 100; descuento comercial: 5 %”). Para ventas en Bs se
calcula el total como monto USD por tasa BCV oficial (`promedio` de
`https://ve.dolarapi.com/v1/dolares/oficial`), el ingreso real como total Bs
dividido entre la tasa Paralelo actual de la fila Dólares en `Smoneda.FM_FACTOR`
y la pérdida cambiaria respecto al monto del sistema. Si se proporciona el
`Total Bs` efectivamente cobrado, se usa ese importe; si no, se estima como
monto USD por BCV. La BCV se consulta para expresar la factura en Bs y la tasa
Paralelo se lee en cada análisis solo para pagos en Bs; si una fuente necesaria
falla o no entrega un valor válido, no hay cálculo ni Excel. Para efectivo USD,
la factura se expresa en Bs a la tasa BCV, pero Bs cobrados y tasa Paralelo
indican “No aplica”; el ingreso real es el monto de USDT netos recibidos y su
diferencia frente al monto del sistema mide la ganancia o pérdida de la
conversión USD→USDT. Por eso, en efectivo USD la consulta debe incluir
`USDT netos recibidos` (por ejemplo: “Venta en efectivo USD; Monto Sistema
USD: 100; USDT netos recibidos: 97,50”); sin ese dato no se calcula. El
monto se considera ya neto después del descuento comercial: el porcentaje
informado se agrega al total de brecha, pero no se vuelve a descontar del
importe. Hasta 20 % inclusive se marca rentable; por encima se advierte
pérdida de margen. La respuesta incluye el resumen y una fila tabulada con las
mismas once columnas del Excel; **Descargar Excel** genera una hoja de una
fila. Este análisis no modifica A2 ni valida por sí mismo la forma de pago
registrada históricamente.

Después, un administrador puede configurar en **Configuración → Reposición**
el período completo de ventas que se analizará (día, semana, mes o año), los
días de cobertura objetivo, la frecuencia de los avisos y el depósito. El valor
inicial propuesto es el mes calendario anterior, 14 días de cobertura y un
resumen diario. Las ventas y existencias se consultan desde el espejo
PostgreSQL; A2 se lee únicamente durante la sincronización. Si falta un
depósito o información válida de ventas/existencia, el
sistema no debe inferir valores y registrará el error para su diagnóstico.
Stock negativo se marca como urgente; los avisos son sugerencias, no órdenes de
compra. La campana suma las sugerencias pendientes al contador de avisos y cada
bandeja ofrece **Marcar como leídas** para limpiar el contador sin borrar la
sugerencia. Las sugerencias se pueden quitar de la bandeja del administrador sin
eliminar las notificaciones de seguridad ni reiniciar la deduplicación.

La migración `16_0` agrega `bitacora.detalle` (JSONB) para conservar el estado
anterior y posterior de las operaciones sensibles sobre cuentas y roles. La
aplicación elimina contraseñas, hashes y tokens antes de escribir; la bitácora
sigue siendo inmutable y solo admite `SELECT` e `INSERT`. Se ejecuta en
`ferreteria_usuarios` y puede repetirse sin riesgo.

La migración `17_0` agrega `productos.origen_ubicacion` (JSONB): la página donde
quedó cada ficha en un PDF y la hoja/fila en un XLSX. Alimenta el botón **Ver en
el catálogo** del buscador, que abre el original en el punto exacto del producto.
En DOCX/TXT y en los catálogos cargados antes de esta versión la columna queda
`NULL` y el visor abre el archivo sin posicionar. Se ejecuta en `ferreteria_rag`,
conserva los datos y puede repetirse sin riesgo. Para rellenar la ubicación de
catálogos ya cargados existe `scripts/rellenar_ubicaciones.py` (por defecto solo
informa; con `--aplicar` guarda los cambios).

#### Ver en el catálogo (botón del buscador)

Al abrir la ficha de un producto, quien tenga la capacidad `catalogos:ingestar`
—la misma que permite cargar catálogos— ve el botón **Ver en el catálogo**:

- **PDF:** se abre en una pestaña nueva, en el visor del navegador, posicionado
  en la página del producto y resaltando el código cuando el visor lo admite
  (`#page=N&search=…`).
- **XLSX:** se abre en una pestaña nueva con una página (`/catalogo/{id}`) que
  muestra una ventana de filas alrededor del producto, con la fila objetivo
  resaltada y un enlace para descargar el original.
- DOCX y TXT no se posicionan.

El original nunca se expone como carpeta: se sirve por `id_archivo`, solo para
catálogos procesados, confinado a `UPLOADS_DIR`, con peticiones de rango (para
no cargar 100 MB en memoria) y con cada apertura registrada en la bitácora.

#### Ver qué está cargando realmente la API

El contenedor no lee `.env` al arrancar uvicorn: Compose inyecta esas variables
al crear el contenedor. Si cambia `.env` y solo reinicia (`restart`), el proceso
conserva el entorno viejo. Por eso, tras editar `.env`:

```powershell
docker compose up -d --force-recreate api
```

Y para comprobarlo sin subir archivos, abra **Configuración** (requiere la
capacidad `configuracion:diagnostico`): muestra el estado de las bases y los
límites vigentes de la ingesta local (formatos, tamaño máximo, filas y páginas).
En el arranque también se registran los límites del ETL:

```powershell
docker compose logs api | Select-String 'Limites ETL'
```

El navegador puede cancelar un análisis largo con el botón **Cancelar** del
panel, y la espera se corta a los 10 minutos por archivo.

## Pruebas

```bash
venv\Scripts\python.exe -m pytest tests/ -q
```

| Carpeta | Contenido |
|---|---|
| `unit/` | Caja blanca: esquema SQL, hashing, JWT, ETL, tokens y pool |
| `integration/` | Caja negra: login, registro, roles, auditoría y páginas web |
| `boundary/` | Valores límite: expiración exacta del JWT |
| `security/` | Inyección SQL, permisos de BD, CSRF, endurecimiento de Docker |
| `stress/` | Lote real de 20 archivos / 5000 productos (Semana 3, optativo) |

```text
Última verificación: **561 pruebas aprobadas y 28 omitidas** con PostgreSQL en
Docker. Las pruebas de integración clonan las bases y no alteran los datos de
desarrollo.
```

Las pruebas de integración **no tocan las bases de desarrollo**: al iniciar la
sesión clonan `ferreteria_rag` y `ferreteria_usuarios` como
`ferreteria_rag_test` y `ferreteria_usuarios_test`, y las eliminan al terminar.
La copia de prueba recibe automáticamente las migraciones de ingesta, índices de
búsqueda y perfil de usuario; la base de desarrollo no se altera. Si PostgreSQL
no responde, esas pruebas se omiten en lugar de fallar.

La prueba de carga reducida es optativa:

```powershell
$env:PRUEBA_ESTRES = "1"
venv\Scripts\python.exe -m pytest tests\stress -q -s
```

> Si pgAdmin tiene sesiones abiertas sobre las bases, PostgreSQL no permite
> clonarlas. En ese caso cierra las pestañas de consulta en pgAdmin y vuelve a
> ejecutar las pruebas.

## Estructura del proyecto

```text
app/                Código del backend (FastAPI)
  api/v1/           Rutas REST (/api/v1/...) y páginas HTML
  core/             Seguridad, JWT, sesión por cookie y auditoría
  db/               Pools de conexión a PostgreSQL
  models/           Acceso a datos (SQL parametrizado)
  schemas/          DTOs de Pydantic
  services/         ETL local, alertas y utilidades del catálogo
  static/           CSS, JS, imágenes y Bootstrap servido localmente
templates/          Vistas Jinja2
tests/              Suite de pruebas
scripts/            Migraciones incrementales (sin borrar datos)
init.sql            Esquema de las dos bases
docker-compose.yml  PostgreSQL + pgAdmin + API (desarrollo local)
docker-compose.prod.yml  PostgreSQL + API para Dokploy (sin puertos públicos)
Dockerfile          Imagen de la API (usuario sin privilegios)
DESIGN.md           Sistema de diseño de la interfaz
PRODUCT.md          Verdad de producto para el diseño
docs/actas/         Actas de entrega semanales
```

## Seguridad aplicada

- Contraseñas **fuera del repositorio** (`.env` ignorado por Git).
- Contraseñas con **scrypt** (16 MiB de costo por verificación) y sal aleatoria;
  nunca se guardan ni se registran en claro.
- JWT firmado con **HS256** y secreto de 48 bytes; sin secreto válido la
  aplicación no arranca.
- **Consultas parametrizadas** en todo el acceso a datos (anti-SQL Injection).
- Validación estricta de entrada con Pydantic (`extra="forbid"`).
- Rol de base de datos de **mínimo privilegio** para la API.
- Bitácora **inmutable**: solo `INSERT` y `SELECT`; los triggers bloquean
  `UPDATE`, `DELETE` y `TRUNCATE` incluso para el propietario.
- Puertos publicados solo en `127.0.0.1`: la API depende de `BIND_ADDRESS` y
  `API_HOST_PORT`; db y pgAdmin quedan siempre en loopback.
- `no-new-privileges` en los tres contenedores e imágenes con versión fija.
- La imagen de la API corre como `uid 10001` con el sistema de archivos en solo
  lectura y `/tmp` en memoria; no incluye `.env` ni credenciales.
- JWT en cookie `HttpOnly` + `SameSite=Lax`, con CSRF de doble envío y
  validación de `Origin` en las peticiones que cambian datos.
- Las contraseñas temporales las emite un administrador y se deben cambiar al
  iniciar sesión.

## Problemas frecuentes

| Síntoma | Causa / solución |
|---|---|
| pgAdmin no conecta con host `localhost` | Usa `db` (nombre del servicio) |
| Solo aparece la base `ferreteria` | El volumen es antiguo: `docker compose down -v && docker compose up -d` |
| Cambios en `init.sql` no se aplican | El script solo corre con volumen nuevo |
| «Probar extracción» funciona, pero la carga dice que no pudo procesar el archivo | Falta la migración `13_0`: aplica `venv\Scripts\python.exe scripts\aplicar_migracion.py 13_0` y reinicia la API |
| `Configuracion invalida: Falta JWT_SECRET` | Copia `.env.example` a `.env` y define los valores |
| `password authentication failed for user "app_ferreteria"` | Recrea el volumen para que `init.sql` aplique `APP_DB_PASSWORD` |
| Las pruebas de integración se omiten | PostgreSQL apagado o pgAdmin con sesiones abiertas sobre las bases |
| `403` al enviar un formulario | Falta el encabezado `X-CSRF-Token` o el origen no coincide con `URL_BASE` |
| `docker: command not found` en WSL | Activa la integración WSL 2 en Docker Desktop o usa PowerShell |
| Puerto 5432/8000/8080 ocupado | Cambia `POSTGRES_HOST_PORT` / `API_HOST_PORT` / `PGADMIN_HOST_PORT` en `.env` |
| La API en Docker no arranca: puerto 8000 en uso | Detén `uvicorn` o define otro `API_HOST_PORT`; recuerda ajustar `URL_BASE` |

## Documentación del proyecto

- `prompts/requisitos_funcionales_y_no_funcionales_del_sistema.md`
- `prompts/lista_de_tareas_y_checklist_de_ejecucion_del_proyecto.md`
- `prompts/estructura_y_arquitectura_del_proyecto.md`
- `DESIGN.md` — sistema de diseño (colores, tipografía, componentes)
- `docs/mediciones_buscador_semana_5.md` — relevancia, latencia y ajuste del índice
- `docs/dbisam.md` — mapa estructural de la copia DBISAM del sistema de ventas
- `docs/mediciones_chat_dbisam.md` — latencia del chat, reportes y exportaciones DBISAM
- `docs/verificacion_sin_ia_semana_5.md` — búsqueda y ETL sin IA ni APIs externas
- `docs/pruebas_fallos_etl_semana_5.md` — rechazo por archivo y límites del ETL
- `docs/seguridad_busqueda_etl_semana_5.md` — SQL parametrizado, configuración y logs
- `docs/actas/` — actas de entrega