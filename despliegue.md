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
- En una base existente, aplique las migraciones incrementales sin borrar datos. Para esta versión, después de `20_0`, ejecute `venv\Scripts\python.exe scripts\aplicar_migracion.py 21_0` para crear el historial central de búsquedas y la capacidad `consultar_historial_busquedas_global`.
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


# Pasos adicionales para la maquina virtual.
# Guía de Instalación de Máquina Virtual y Despliegue (Ferre-Inversiones Pérez C.A.)

Esta guía detalla cómo crear una máquina virtual (VM) con **Ubuntu Server LTS** dentro de un servidor físico existente que almacena archivos críticos de la empresa, sin formatear discos ni interrumpir los recursos compartidos, para posteriormente desplegar el **Sistema Web de Gestión de Inventario y Buscador Comercial** mediante Docker y Dokploy.

> **Regla crítica de seguridad:** No reinstale, formatee ni reinicie el servidor físico sin autorización, ventana de mantenimiento acordada y un respaldo externo verificado de los archivos compartidos. Nunca instale hipervisores *Bare-Metal* (como Proxmox VE o VMware ESXi) directamente en este equipo, ya que borran el disco por completo.

---

## 1. Verificación inicial del servidor físico (Sin modificar nada)

Antes de instalar cualquier programa, verifique qué sistema operativo tiene el servidor físico y si ya cuenta con un hipervisor instalado:

* **En Windows (10/11 Pro o Windows Server):**
  1. Presione `Win + R`, escriba `virtmgmt.msc` y pulse **Enter**. Si abre el *Administrador de Hyper-V*, ya está disponible.
  2. Si no abre, revise en el menú Inicio si está instalado **VMware Workstation Pro**.
* **En Linux (Terminal):**
  Ejecute `virsh list --all` o `lsmod | grep kvm`. Si responde sin errores, **KVM** ya está operativo.

### Requisitos mínimos recomendados para la VM
Asegúrese de que el servidor físico conserve al menos un **40–50 % de sus recursos libres** para seguir sirviendo archivos sin lentitud. Para la VM asigne:
* **Sistema operativo invitado:** Ubuntu Server 24.04 LTS (64 bits).
* **CPU:** 4 vCPU.
* **Memoria RAM:** 8 GB (8192 MB) fijos (sin memoria dinámica).
* **Almacenamiento:** 100 GB mínimo (almacenado en una partición o disco distinto al de los archivos críticos si es posible).
* **Red:** Modo **Puente / Externo** (*Bridged / External*) para que obtenga su propia dirección IP fija en la red local de la empresa.

---

## 2. Creación de la VM según el sistema del servidor físico

### Escenario A: Servidor físico con Linux (KVM / QEMU + Cockpit)

#### 1. Instalación del hipervisor (solo si no está instalado)
```bash
sudo apt update
sudo apt install -y qemu-kvm libvirt-daemon-system libvirt-clients bridge-utils cockpit cockpit-machines
sudo systemctl enable --now cockpit.socket
```
*(En AlmaLinux/Rocky/RHEL utilice `dnf install -y @virtualization cockpit cockpit-machines`).*

#### 2. Creación y configuración de la VM
1. Desde otro equipo de la oficina, abra el navegador en `https://<IP-DEL-SERVIDOR>:9090` e inicie sesión con las credenciales del servidor Linux.
2. En el menú lateral izquierdo, vaya a **Máquinas virtuales** → **Crear máquina virtual**.
3. Configure los parámetros:
   * **Nombre:** `vm-inventario-fipca`
   * **Tipo de instalación:** Archivo de imagen de instalación local (seleccione la ISO de Ubuntu Server LTS).
   * **Almacenamiento:** 100 GiB.
   * **Memoria:** 8 GiB.
   * **vCPU:** 4 núcleos.
4. En **Red**, seleccione la interfaz puente (`bridge`) vinculada a la red local de la empresa.
5. Pulse **Crear y ejecutar**.
6. En los detalles de la VM, active la casilla **Arranque automático** para que la máquina virtual inicie sola tras cualquier corte de energía.

---

### Escenario B: Servidor físico con Windows (Microsoft Hyper-V — Recomendado)

#### 1. Instalación del rol (solo si no está activo)
Abra **PowerShell como Administrador** y ejecute (requiere reiniciar el servidor físico en ventana autorizada):
```powershell
Enable-WindowsOptionalFeature -Online -FeatureName Microsoft-Hyper-V -All
```

#### 2. Creación y configuración de la VM
1. Abra el **Administrador de Hyper-V**.
2. En el panel derecho, vaya a **Administrador de conmutadores virtuales** → **Nuevo conmutador de red virtual** → **Externo** → **Crear conmutador virtual**. Seleccione la tarjeta de red física conectada a la red local y acepte.
3. En el panel derecho, haga clic en **Nuevo** → **Máquina virtual**:
   * **Nombre y ubicación:** Asigne `vm-inventario-fipca` y guarde los archivos en una ruta con suficiente espacio libre.
   * **Generación:** Seleccione **Generación 2**.
   * **Memoria:** Asigne `8192` MB y **desmarque** *Usar memoria dinámica para esta máquina virtual*.
   * **Funciones de red:** Conecte al **Conmutador Externo** creado en el paso 2.
   * **Disco duro virtual:** Cree un disco de `100` GB.
   * **Opciones de instalación:** Seleccione *Instalar un sistema operativo desde un archivo de imagen de arranque* y busque la ISO de Ubuntu Server LTS.
4. **Ajuste obligatorio para Ubuntu (Arranque seguro):**
   * Clic derecho sobre la VM creada → **Configuración** → **Seguridad**.
   * En *Plantilla*, cambie *Microsoft Windows* por **Entidad de certificación de Microsoft UEFI**.
5. **Inicio automático tras cortes eléctricos:**
   * En la misma ventana de **Configuración** → **Acción de inicio automático**, marque **Iniciar siempre este servicio automáticamente**.
6. Haga clic en **Aceptar**, conecte a la VM e iníciela.

---

### Escenario C: Servidor físico con Windows (VMware Workstation Pro)

#### 1. Instalación
1. Ejecute el instalador oficial de **VMware Workstation Pro** y complete el asistente sin modificar particiones existentes.
2. Reinicie el servidor si el instalador lo solicita.

#### 2. Creación y configuración de la VM
1. Abra VMware Workstation Pro y pulse **Create a New Virtual Machine**.
2. Elija **Typical (recommended)** → **Next**.
3. Seleccione **Installer disc image file (iso)** y cargue la ISO de Ubuntu Server LTS.
4. Asigne el nombre `vm-inventario-fipca` y la ruta de almacenamiento.
5. Defina el tamaño máximo de disco en `100` GB y seleccione **Store virtual disk as a single file** para mayor rendimiento.
6. Pulse **Customize Hardware**:
   * **Memory:** `8 GB` (8192 MB).
   * **Processors:** `4`.
   * **Network Adapter:** Seleccione **Bridged (Automatic)** para que la VM reciba una IP dentro de la red de la empresa.
7. Pulse **Finish** y luego **Power on this virtual machine**.

---

## 3. Instalación de Ubuntu Server dentro de la VM

Durante el asistente de instalación de Ubuntu Server dentro de la máquina virtual:
1. **Red:** Configure una **IPv4 estática** dentro del rango local de la ferretería (coordinada con TI) para evitar que cambie tras un reinicio.
2. **Almacenamiento:** Use el disco virtual completo de 100 GB (con LVM activado por defecto).
3. **Perfil:** Cree una cuenta administrativa dedicada (ej. `admin_fipca`).
4. **SSH:** Marque obligatoriamente la casilla **Install OpenSSH server** para administrar la VM de forma remota sin tocar el servidor físico.
5. Al finalizar y reiniciar la VM, conéctese por SSH desde su equipo (`ssh admin_fipca@<IP-DE-LA-VM>`) y actualice el sistema:
   ```bash
   sudo apt update && sudo apt full-upgrade -y
   sudo reboot
   ```

---

## 4. Instalación de Docker y Dokploy en la VM Ubuntu

Ejecute los siguientes comandos **dentro de la VM Ubuntu** (nunca en el servidor físico):

### 1. Instalar Docker Engine oficial
```bash
sudo apt update
sudo apt install -y ca-certificates curl
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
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
sudo apt install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo systemctl enable --now docker
```

### 2. Verificar puertos e instalar Dokploy
Compruebe que los puertos `80`, `443` y `3000` estén libres:
```bash
sudo ss -lntp
```
Instale Dokploy y verifique que se cree la red `dokploy-network`:
```bash
curl -sSL https://dokploy.com/install.sh | sudo sh
sudo docker network inspect dokploy-network
```
*(Nota de seguridad: Restrinja el acceso al puerto `3000` de Dokploy únicamente a las IP de administración).*

---

## 5. Despliegue de la aplicación (Ferre-Inversiones Pérez C.A.)

1. **Acceso a Dokploy:** Abra `http://<IP-DE-LA-VM>:3000` en su navegador y cree la cuenta administradora inicial de Dokploy.
2. **Crear proyecto:**
   * Seleccione **Create Project → Compose**.
   * Conecte el repositorio Git y seleccione la rama **`Production`**.
   * Indique **`docker-compose.prod.yml`** como archivo Compose.
3. **Generar secretos seguros:** Ejecute estos comandos en la terminal de la VM para obtener claves únicas:
   ```bash
   # Contraseña para POSTGRES_PASSWORD
   python3 -c 'import secrets; print(secrets.token_urlsafe(48))'

   # Contraseña URL-safe para APP_DB_PASSWORD (sin @, :, /, ? ni #)
   python3 -c 'import secrets; print(secrets.token_urlsafe(24))'

   # Secreto para JWT_SECRET
   python3 -c 'import secrets; print(secrets.token_urlsafe(48))'
   ```
4. **Configurar variables de entorno en Dokploy (pestaña Environment):**

| Variable | Valor / Formato |
| :--- | :--- |
| `POSTGRES_USER` | `admin_ferreteria` |
| `POSTGRES_PASSWORD` | Contraseña larga generada en el paso anterior |
| `POSTGRES_DB` | `ferreteria` |
| `APP_DB_PASSWORD` | Contraseña URL-safe de 16+ caracteres |
| `JWT_SECRET` | Secreto aleatorio de 32+ caracteres |
| `URL_BASE` | Origen HTTPS exacto (ej. `https://inventario.intra.empresa`) |
| `CORS_ORIGENES` | Mismo origen HTTPS exacto de `URL_BASE` |

*(No modifique `ENTORNO=produccion`, `CONFIAR_EN_PROXY=true` ni `COOKIE_SEGURA=true`, ya que vienen fijados en el Compose de producción).*

5. **Dominio y HTTPS:** En **Domains**, apunte el dominio interno al servicio **`api`** en el puerto interno **`8000`** y active **HTTPS** (utilizando un certificado interno confiable para los equipos de la red local, ya que las cookies de sesión requieren `https://`).
6. **Desplegar:** Pulse **Deploy**. La primera compilación tardará varios minutos mientras instala LibreOffice y las dependencias de Python.

---

## 6. Validación y respaldos operativos

1. **Verificar salud del sistema:**
   ```bash
   curl -fsS https://inventario.intra.empresa/salud
   ```
2. **Primer usuario administrador:** Entre a `https://inventario.intra.empresa/login` y registre la primera cuenta administradora (el registro público se cierra automáticamente tras crear esta primera cuenta).
3. **Respaldos periódicos:** Programe copias de seguridad fuera de la VM para los dos volúmenes críticos (`postgres_data` y `uploads`):
   ```bash
   # Respaldo de bases de datos PostgreSQL
   docker compose -f docker-compose.prod.yml exec -T db      pg_dumpall -U admin_ferreteria > respaldo_$(date +%F).sql

   # Respaldo de catálogos originales subidos
   docker run --rm -v <proyecto>_uploads:/datos -v "$PWD":/salida alpine      tar czf /salida/uploads_$(date +%F).tar.gz -C /datos .
   ```
   > **Advertencia:** Nunca ejecute `docker compose down -v` en producción, ya que elimina permanentemente los volúmenes de base de datos y archivos cargados.
