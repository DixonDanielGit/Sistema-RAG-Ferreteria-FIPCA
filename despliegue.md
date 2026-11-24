# Guía rápida de despliegue interno

Objetivo: preparar un **piloto interno** de la aplicación en una VM Ubuntu Server, usando Docker y Dokploy. Esta guía no sustituye la autorización ni los procedimientos de TI. La VM comparte recursos con el servidor físico.

> **Regla de seguridad:** no reinstalar, formatear ni reiniciar el servidor físico que comparte archivos. Ubuntu se instala dentro de una VM creada en el hipervisor existente. Si no hay hipervisor, respaldo verificado o autorización para intervenir, detenerse y replanificar.

## 1. Antes de empezar

### Confirmaciones con el encargado/TI

- [ ] Identificar sistema operativo y plataforma de virtualización del servidor físico (por ejemplo, Hyper-V, VMware o KVM).
- [ ] Confirmar que existe capacidad libre de CPU, RAM y disco bajo carga normal, no solo cuando el servidor está inactivo.
- [ ] Confirmar respaldo reciente de los archivos compartidos y cómo restaurarlo.
- [ ] Acordar una ventana de trabajo y quién puede detener la instalación si afecta al servidor.
- [ ] Solicitar una IP interna reservada, nombre DNS interno y certificado HTTPS confiable para los equipos de la empresa.
- [ ] Confirmar que la VM tendrá salida a Internet para instalar paquetes, descargar imágenes y obtener el código.
- [ ] Definir quién administra la VM, Dokploy, la aplicación y los respaldos.

**No instalar un hipervisor sobre el sistema operativo actual del servidor sin un plan aprobado de migración y recuperación.** La visibilidad del equipo en “Red” no confirma qué sistema operativo usa ni qué virtualización tiene.

### Recursos iniciales de la VM

Asignarlos solo después de revisar el margen del host. Como punto de partida para evaluar, no como garantía: 4 vCPU, 8 GB de RAM y disco de sistema de 100 GB, más almacenamiento ampliable para datos. Los catálogos y documentos pueden requerir bastante espacio. No se debe consumir todo el disco físico ni quitar recursos al servicio de archivos.

## 2. Secuencia de trabajo de dos horas

Los tiempos son una guía optimista **solo si ya existe hipervisor y acceso administrativo**. La instalación de Ubuntu, la construcción de la imagen o la configuración de HTTPS pueden tardar más. No omitir verificaciones para cumplir el reloj.

### Minutos 0–15: preflight

- [ ] Confirmar las condiciones de la sección anterior.
- [ ] Anotar IP/nombre de la VM, responsable, recursos asignados y plan de reversa.
- [ ] Asegurarse de que el servicio de archivos sigue funcionando.
- [ ] Si no hay hipervisor, respaldo o espacio libre confirmado: **no continuar con cambios en el servidor**.

La creación de la VM se hace en la consola del hipervisor existente. No hay un comando universal seguro: Hyper-V, VMware y KVM tienen herramientas y opciones diferentes. No ejecutar comandos de creación hasta confirmar cuál usan y cuál es el almacenamiento correcto.

### Minutos 15–40: crear la VM e instalar Ubuntu

- [ ] Crear una VM nueva en el hipervisor existente; no modificar la máquina que comparte archivos.
- [ ] Instalar Ubuntu Server LTS dentro de esa VM.
- [ ] Conectar la VM a la red interna y reservar su IP mediante TI.
- [ ] Instalar actualizaciones de Ubuntu y configurar una cuenta administrativa individual.
- [ ] Restringir SSH a TI; usar claves si la política de la empresa lo permite.

Los siguientes comandos se ejecutan **dentro de la VM Ubuntu**, no en el servidor físico:

```bash
# Confirmar el sistema operativo y revisar recursos/red asignados.
cat /etc/os-release
hostnamectl
nproc
free -h
df -h
ip -br address
ip route

# Actualizar Ubuntu. Reinicia únicamente la VM si las actualizaciones lo piden.
sudo apt update
sudo apt full-upgrade -y
```

Si Ubuntu indica que se requiere reiniciar, hacerlo solo a la VM y volver a conectarse:

```bash
sudo reboot
```

### Minutos 40–75: Docker y Dokploy

- [ ] Revisar que los puertos 80, 443 y 3000 estén libres antes de instalar Dokploy.
- [ ] Instalar Docker Engine desde el repositorio APT oficial y verificarlo.
- [ ] Instalar Dokploy siguiendo la documentación oficial vigente.
- [ ] Proteger el panel de Dokploy: permitir acceso solo al equipo o subred de administración.
- [ ] Confirmar que Dokploy creó la red Docker externa `dokploy-network`, requerida por `docker-compose.prod.yml`.
- [ ] No abrir puertos en el router de Internet. Coordinar las reglas del firewall interno con TI.

Revisar puertos en uso. Si alguno está ocupado, identificar el servicio y consultar con TI; no detener procesos desconocidos:

```bash
sudo ss -lntp
```

Instalar Docker Engine para Ubuntu siguiendo el repositorio oficial:

```bash
sudo apt update
sudo apt install -y ca-certificates curl
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg \
  -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc

sudo tee /etc/apt/sources.list.d/docker.sources <<EOF
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: $(. /etc/os-release && echo "${UBUNTU_CODENAME:-$VERSION_CODENAME}")
Components: stable
Architectures: $(dpkg --print-architecture)
Signed-By: /etc/apt/keyrings/docker.asc
EOF

sudo apt update
sudo apt install -y docker-ce docker-ce-cli containerd.io \
  docker-buildx-plugin docker-compose-plugin
sudo systemctl enable --now docker

# Comprobar el motor y Compose.
sudo systemctl --no-pager --full status docker
sudo docker run hello-world
docker compose version
```

Instalar Dokploy solo después de comprobar que es una VM nueva/limpia y que los puertos requeridos están disponibles. El instalador oficial se ejecuta con privilegios de administrador:

```bash
curl -fsSL https://dokploy.com/install.sh -o /tmp/install-dokploy.sh

# Inspeccionar el instalador antes de ejecutarlo.
less /tmp/install-dokploy.sh

sudo sh /tmp/install-dokploy.sh

# Revisar los contenedores/servicios y redes creados por Dokploy.
sudo docker ps
sudo docker service ls
sudo docker network ls
sudo docker network inspect dokploy-network
```

La instalación de Dokploy requiere los puertos 80, 443 y 3000. No configures reglas de firewall copiadas de Internet sin TI: los puertos publicados por Docker pueden no quedar limitados por reglas simples de UFW. La restricción del panel en 3000 y SSH debe verificarse desde el firewall/red de la empresa. La documentación oficial: [Docker Engine en Ubuntu](https://docs.docker.com/engine/install/ubuntu/) y [instalación de Dokploy](https://docs.dokploy.com/docs/core/installation).

### Minutos 75–100: configurar y desplegar la aplicación

- [ ] Desplegar desde la rama acordada del repositorio y seleccionar `docker-compose.prod.yml`.
- [ ] Cargar las variables de entorno en Dokploy, no en archivos versionados ni en mensajes.
- [ ] Configurar el dominio interno y HTTPS con un certificado confiable por los navegadores corporativos.
- [ ] Construir la imagen y revisar los logs de `api` y `db`; no seguir si hay errores.

Desde el equipo de desarrollo, comprobar qué rama se va a publicar. Publicar solo después de revisar los cambios:

```bash
git status --short
git branch --show-current
```

El README documenta la rama `Production`; confirmar con el encargado que sea la rama aprobada. Solo después de revisar y confirmar los cambios, publicar desde el equipo de desarrollo:

```bash
git push origin Production
```

No ejecutar `git push` si la rama no es la acordada o hay cambios sin revisar. En Dokploy:

1. Abrir el panel desde un equipo autorizado: `http://<IP-interna-de-la-VM>:3000`.
2. Crear la cuenta administradora inicial de Dokploy.
3. Crear un proyecto de tipo **Compose**, conectar el repositorio y seleccionar la rama aprobada.
4. Indicar `docker-compose.prod.yml` como archivo Compose.
5. Agregar las variables de la sección 3 en el entorno de ese servicio.
6. Desplegar y revisar los logs de compilación y ejecución.
7. En **Domains**, enrutar el dominio interno al servicio `api`, puerto de contenedor `8000`.

Para generar secretos distintos, ejecutar cada comando y copiar su resultado directamente al gestor de secretos aprobado/Dokploy. No guardarlos en el repositorio ni en capturas:

```bash
# Ejecutar una vez para POSTGRES_PASSWORD.
python3 -c 'import secrets; print(secrets.token_urlsafe(48))'

# Ejecutar otra vez para APP_DB_PASSWORD (URL-safe, longitud mayor a 16).
python3 -c 'import secrets; print(secrets.token_urlsafe(24))'

# Ejecutar otra vez para JWT_SECRET.
python3 -c 'import secrets; print(secrets.token_urlsafe(48))'
```

`URL_BASE` y `CORS_ORIGENES` deben ser exactamente el origen HTTPS interno, sin una ruta como `/login`; por ejemplo, ambos pueden ser `https://inventario.intra.empresa`. Para un dominio solo interno, Let's Encrypt normalmente no puede validar un nombre privado: TI debe proporcionar un certificado de la autoridad certificadora interna o aprobar otra configuración de dominio/certificado. No usar la opción de HTTP gratuito de `sslip.io` para autenticación de producción.

### Minutos 100–120: validar antes de dar acceso

- [ ] Abrir `https://<nombre-interno>/salud` y confirmar una respuesta saludable.
- [ ] Abrir el inicio de sesión desde otro equipo de la red interna.
- [ ] Crear/verificar la cuenta administradora inicial y confirmar que el acceso de registro no queda abierto innecesariamente.
- [ ] Cargar un documento de prueba no sensible y comprobar búsqueda y persistencia.
- [ ] Confirmar que no se publicaron PostgreSQL, el puerto interno de API ni el panel administrativo para todos.
- [ ] Comunicar el resultado como **piloto** hasta probar respaldos, restauración y operación sostenida.

Comprobaciones desde la VM (el DNS y el certificado deben estar configurados):

```bash
# Debe resolver al IP interno reservado para la VM.
getent hosts inventario.intra.empresa

# Debe responder correctamente y validar el certificado; no agregar -k.
curl -fsS https://inventario.intra.empresa/salud

# Revisar estado y logs de servicios desde el panel de Dokploy.
sudo docker service ls
```

Si `curl` falla por certificado, DNS o estado de salud, no desactivar la validación TLS ni habilitar usuarios: corregirlo con TI y volver a probar. Para logs, usar la pestaña **Logs** del servicio en Dokploy.

## 3. Variables de producción

Configurar estos valores en el entorno del servicio Compose en Dokploy:

| Variable | Configuración |
|---|---|
| `POSTGRES_USER` | `admin_ferreteria` |
| `POSTGRES_PASSWORD` | Contraseña fuerte y única para el rol administrador de PostgreSQL |
| `POSTGRES_DB` | `ferreteria` |
| `APP_DB_PASSWORD` | Secreto URL-safe de al menos 16 caracteres; evitar `@`, `:`, `/`, `?` y `#` |
| `JWT_SECRET` | Secreto aleatorio de al menos 32 caracteres |
| `URL_BASE` | Origen HTTPS interno exacto, por ejemplo `https://inventario.intra.empresa` |
| `CORS_ORIGENES` | El mismo origen HTTPS exacto de la aplicación |

El Compose de producción fija `ENTORNO=produccion`, `CONFIAR_EN_PROXY=true` y `COOKIE_SEGURA=true`; no cambiarlos para evitar corregir problemas de HTTPS de forma insegura. Si no se dispone de DNS y certificado interno confiable, dejar el piloto restringido y resolverlo con TI antes de habilitar usuarios.

Opcionales importantes:

- `SMTP_HOST`, `SMTP_PUERTO`, `SMTP_USUARIO`, `SMTP_PASSWORD`, `SMTP_REMITENTE`, `SMTP_TLS`: configurar correo para recuperación de contraseña. Sin SMTP, revisar el comportamiento documentado antes de poner el sistema en uso.
- `ETL_MAX_FILAS_ARCHIVO`, `ETL_MAX_LINEAS_TEXTO`, `ETL_MAX_PAGINAS_PDF`, `ETL_MAX_PAGINAS_DOCX`: mantener valores prudentes; archivos grandes pueden consumir CPU, RAM y disco.
- `JWT_EXPIRACION_MINUTOS`, `LOGIN_*`, `RECUPERACION_*`: ajustar solo con una decisión de seguridad de TI.

Generar secretos aleatorios con un generador aprobado por TI; nunca reutilizar contraseñas ni pegarlas en Git. La contraseña `APP_DB_PASSWORD` se inserta en una URL de PostgreSQL y debe ser URL-safe.

## 4. Bases de datos y persistencia

- `POSTGRES_DB=ferreteria` crea la base inicial del contenedor PostgreSQL.
- En el primer inicio con un volumen vacío, [`init.sql`](./init.sql) crea `ferreteria_rag`, `ferreteria_usuarios`, el rol `app_ferreteria`, las tablas y permisos.
- El Compose de producción conserva PostgreSQL en `postgres_data` y archivos cargados en `uploads`.
- `init.sql` se ejecuta **solo al inicializar un volumen vacío**. Cambiarlo luego no modifica una base ya existente.
- **Nunca ejecutar `docker compose down -v` para “volver a correr” la inicialización:** `-v` elimina los volúmenes y puede borrar los datos.
- Respaldar base de datos y archivos cargados en almacenamiento separado del servidor físico/VM. Probar restauración; una instantánea de VM no reemplaza el respaldo.

## 5. Red y acceso

Coordinar las reglas exactas con TI:

- Usuarios internos: permitir HTTPS a la aplicación.
- Administradores: SSH y panel de Dokploy solo desde equipos/subred autorizados.
- No publicar PostgreSQL (`5432`) ni la API (`8000`) directamente a los usuarios.
- No abrir puertos del servidor hacia Internet para este despliegue interno.
- Usar el nombre DNS interno de la empresa y un certificado cuyo emisor sea confiable en los equipos cliente.

## 6. Comprobaciones y criterios de parada

**Detener el despliegue y no habilitar usuarios** si ocurre cualquiera de estos casos:

- La instalación requiere modificar, formatear o reiniciar el servidor físico sin ventana aprobada.
- No hay respaldo verificado, disco suficiente, IP reservada o responsable de operación.
- Dokploy no encuentra `dokploy-network`, el Compose no valida o los contenedores fallan.
- `/salud`, HTTPS, inicio de sesión, carga de archivo o búsqueda fallan.
- La base de datos o el panel administrativo quedan accesibles desde segmentos no autorizados.
- No se ha definido cómo hacer y restaurar respaldos.

Antes de habilitar usuarios, revisar [`docker-compose.prod.yml`](./docker-compose.prod.yml), [la guía de producción del README](./README.md#despliegue-en-producción-dokploy), logs, límites de almacenamiento, respaldos y responsables de soporte. Probar primero con datos de prueba, no con el único ejemplar de un catálogo importante.
