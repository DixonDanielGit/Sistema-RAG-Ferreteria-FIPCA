# Lista de despliegue — Servidor Windows en la red local (LAN)

Lista de verificación para montar el sistema en la **PC servidor con Windows**,
conectada por **cable Ethernet** a la red de la oficina, de modo que sea
accesible desde otras computadoras y teléfonos por `http://<IP>:8000`.

- **IP usada en esta guía:** `192.168.0.111` (cámbiela por la suya en todos los
  lugares donde aparezca).
- **Arquitectura:** Docker Compose (PostgreSQL 16 + pgAdmin + API FastAPI).
- **Internet:** solo se necesita para instalar Docker Desktop y descargar las
  imágenes en el primer arranque. Una vez instalado, el sistema funciona
  completo sin conexión a Internet (el ETL y la búsqueda son 100 % locales).
- **Ethernet:** para un servidor siempre es preferible el cable: IP más
  estable y menor latencia que el Wi-Fi.

---

## 1. Red e Internet (Windows + Ethernet)

### 1.1 Reservar la IP de la PC servidor (recomendado)

- [ ] En el **router**, haga una **reserva DHCP** que asigne `192.168.0.111` a
      la **MAC del adaptador Ethernet** de la PC servidor (la MAC se obtiene en
      la PC servidor con `getmac` o `ipconfig /all`, columna *Dirección física*).
- [ ] Verifique que `192.168.0.111` **no** esté dentro del rango DHCP que
      reparte el router (para evitar conflictos de IP).

> Alternativa: fijar la IP directamente en Windows (paso 1.2). La reserva en el
> router suele ser más segura: evita duplicados si alguien replica la
> configuración.

### 1.2 IP estática en Windows (solo si no reservó en el router)

PowerShell **como administrador**:

```powershell
# Ver configuración actual y nombre exacto del adaptador
ipconfig /all
netsh interface show interface

# Fijar IP (el adaptador Ethernet suele llamarse "Ethernet")
netsh interface ip set address name="Ethernet" static 192.168.0.111 255.255.255.0 192.168.0.1
netsh interface ip set dns name="Ethernet" static 192.168.0.1
netsh interface ip add dns name="Ethernet" 8.8.8.8 index=2
```

| Parámetro | Valor | Nota |
|---|---|---|
| IP | `192.168.0.111` | Fuera del rango DHCP del router |
| Máscara | `255.255.255.0` | Clase C estándar |
| Puerta de enlace | `192.168.0.1` | La de **su** router; verifíquela con `ipconfig /all` en una PC ya conectada |
| DNS | `192.168.0.1` y `8.8.8.8` | El del router + respaldo público |

También puede hacerlo por gráficas: **Configuración → Red e internet →
Ethernet → Editar** (Asignación de IP → *Manual*).

### 1.3 Perfil de red

- [ ] El perfil debe ser **Privado**: *Configuración → Red e internet →
      Ethernet → Tipo de perfil de red → **Privado***. En perfil «Público» el
      firewall de Windows puede bloquear el tráfico.

### 1.4 Firewall: abrir solo el puerto de la API

PowerShell **como administrador**:

```powershell
netsh advfirewall firewall add rule name="Ferreteria API 8000" dir=in action=allow protocol=TCP localport=8000
netsh advfirewall firewall show rule name="Ferreteria API 8000"
```

- [ ] Regla creada y habilitada.
- [ ] **No abra** el 5432 (PostgreSQL) ni el 8080 (pgAdmin): en este proyecto
      quedan en `127.0.0.1` y no deben salir a la red.

### 1.5 Verificación de conectividad

```powershell
ping 192.168.0.111                  # la propia PC
ping 192.168.0.1                   # puerta de enlace
ping 8.8.8.8                       # salida a Internet
Test-NetConnection 192.168.0.111 -Port 8000   # puerto de la API
```

- [ ] Desde **otra computadora o el teléfono** (misma LAN): `ping 192.168.0.111`.

---

## 2. Docker Desktop en Windows

- [ ] Instalar **Docker Desktop** con backend **WSL2** (requiere
      virtualización habilitada en la BIOS).
- [ ] Verificar: `docker compose version`.
- [ ] Docker Desktop → *Settings → General* → marcar
      **"Start Docker Desktop when you sign in"**.
- [ ] *(Opcional, para que vuelva solo tras un reinicio sin iniciar sesión)*:
      `netplwiz` → desmarque «Los usuarios deben ingresar con su contraseña…»
      y elija la cuenta del servidor.

---

## 3. Copiar el proyecto

```powershell
git clone <URL_DEL_REPOSITORIO> C:\ferreteria   # o copie la carpeta a mano
cd C:\ferreteria
Copy-Item .env.example .env
```

---

## 4. Configurar `.env` (obligatorio **antes** del primer arranque)

### 4.1 Red — valores exactos

| Variable | Valor | Por qué |
|---|---|---|
| `BIND_ADDRESS` | `0.0.0.0` | Publica la API en la red local. `127.0.0.1` = solo la propia PC |
| `API_HOST_PORT` | `8000` | Puerto que usarán los navegadores (`http://192.168.0.111:8000`) |
| `URL_BASE` | `http://192.168.0.111:8000` | Origen del navegador para validar el origen de los formularios |
| `CORS_ORIGENES` | `http://192.168.0.111:8000,http://localhost:8000,http://127.0.0.1:8000` | Orígenes permitidos (formularios/CSRF, AJAX y WebSocket). La IP es la de la LAN; `localhost` sirve para trabajar desde el servidor |
| `COOKIE_SEGURA` | `false` | **Imprescindible sin HTTPS:** con la cookie `Secure` el navegador la descarta y la sesión nunca persiste |
| `CONFIAR_EN_PROXY` | `false` | No hay proxy TLS/Traefik en la LAN; `true` permitiría falsificar la IP del cliente |
| `ENTORNO` | `desarrollo` | Con HTTP plano es lo más simple. Si usa `produccion`, debe además `COOKIE_SEGURA=false` y un `JWT_SECRET` real de 32+ caracteres |

> **Regla de oro:** si cambia `API_HOST_PORT`, cambie también `URL_BASE` y
> `CORS_ORIGENES` con el mismo origen. Si el origen no coincide, el CSRF
> rechaza los formularios con **403**.

### 4.2 Credenciales y secretos (solo se aplican la PRIMERA vez)

`init.sql` solo se ejecuta cuando el volumen está **vacío**, así que en un
servidor nuevo estas contraseñas se crean una sola vez:

- [ ] `POSTGRES_PASSWORD` — contraseña fuerte del superusuario.
- [ ] `APP_DB_PASSWORD` — contraseña fuerte y **URL-safe** (sin `@ : / ? #`),
      mínimo 16 caracteres: es la que usa la aplicación.
- [ ] `PGADMIN_DEFAULT_PASSWORD` — contraseña fuerte de pgAdmin.
- [ ] `JWT_SECRET` — genere uno propio:

```powershell
# Opción A: con Python (si está instalado, el estándar del proyecto)
python -c "import secrets; print(secrets.token_urlsafe(48))"

# Opción B: sin Python (PowerShell puro, 64 caracteres URL-safe)
-join ((1..64) | ForEach-Object { 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_'[(Get-Random -Maximum 64)] })
```

> ⚠️ **No cambie estas contraseñas después del primer arranque**: `init.sql` no
> vuelve a correr y la API quedaría con `password authentication failed`.

### 4.3 Después de cada edición del `.env`

```powershell
docker compose up -d --force-recreate api
```

El contenedor **no relee** `.env` al reiniciar: Compose inyecta las variables
al crearlo.

---

## 5. Levantar el sistema

```powershell
docker compose up -d --build      # primera vez tarda varios minutos (descarga y construye)
docker compose ps                 # db, pgadmin y api deben verse "Up" / "healthy"
docker compose logs -f api        # registro de la aplicación
Invoke-WebRequest http://localhost:8000/salud   # debe responder {"estado":"ok",...}
```

- [ ] Los tres servicios arriba y sanos.
- [ ] En un servidor **nuevo no hace falta aplicar migraciones**: `init.sql`
      crea el esquema completo. (Solo si copia una base antigua, aplique
      `scripts\aplicar_migracion.py <version>` en orden.)
- [ ] Abrir `http://192.168.0.111:8000/login` **desde el servidor** y crear la
      primera cuenta (mientras no exista ninguna, el alta está abierta y debe
      ser administradora).

---

## 6. Pruebas de aceptación desde la LAN

- [ ] `http://192.168.0.111:8000/salud` responde desde el servidor y desde
      otro equipo.
- [ ] Inicio de sesión desde **otra computadora**.
- [ ] Inicio de sesión desde **el teléfono** (mismo Wi-Fi/LAN).
- [ ] La sesión persiste al recargar y un formulario (p. ej. perfil) **no**
      devuelve 403.
- [ ] Carga de un catálogo de prueba desde el panel de Fuentes.
- [ ] La campana de notificaciones se conecta (WebSocket).

---

## 7. Arranque automático al reiniciar la PC

- [ ] Docker Desktop con *"Start Docker Desktop when you sign in"* (paso 2).
- [ ] Si usa la API en Docker, los servicios del `docker-compose.yml` tienen
      `restart: always` y suben cuando arranca Docker. **Prueba:** reinicie la
      PC, inicie sesión y ejecute `docker compose ps`; deben aparecer db,
      pgAdmin y api.
- [ ] Si usa Uvicorn local con el entorno virtual, ejecute una vez desde la
      raiz del repositorio:

      ```powershell
      .\scripts\registrar_inicio_uvicorn.ps1
      ```

      La tarea `FIPCA Uvicorn` se inicia al iniciar sesion, espera PostgreSQL,
      desactiva el reinicio del contenedor api y lo detiene para reservar el
      puerto 8000 para Uvicorn. db, pgAdmin y el worker de respaldos siguen en
      Docker. Registros: `%LOCALAPPDATA%\FIPCA\logs\uvicorn-windows.log`.
- [ ] No use simultaneamente Uvicorn local y la API de Compose en el puerto
      8000. Para volver a Docker, detenga y elimine la tarea, luego ejecute:

      ```powershell
      Stop-ScheduledTask -TaskName "FIPCA Uvicorn"
      Unregister-ScheduledTask -TaskName "FIPCA Uvicorn" -Confirm:$false
      docker compose up -d api
      docker update --restart=always api_ferreteria
      ```

---

## 8. Solución de problemas

| Síntoma | Causa | Solución |
|---|---|---|
| No abre desde otros equipos | Firewall o perfil de red | Regla TCP 8000 (paso 1.4) y perfil **Privado** (1.3); verifique con `Test-NetConnection` |
| `403` al enviar formularios | El origen no coincide con la configuración | `URL_BASE` y `CORS_ORIGENES` con la IP y puerto exactos del navegador → `docker compose up -d --force-recreate api` |
| La sesión no persiste | Cookie `Secure` sobre HTTP | `COOKIE_SEGURA=false` → `--force-recreate api` |
| `429 Demasiados intentos fallidos` | Freno de login por intentos previos | Espere el tiempo indicado (bloqueos de 1, 5 y 15 minutos) o reinicie la API: `docker compose restart api` |
| `500` al iniciar sesión en una base antigua | Migraciones pendientes | Aplique `scripts\aplicar_migracion.py` en orden ascendente (ver README) |
| Los cambios en `.env` no efectan | El contenedor no relee `.env` | `docker compose up -d --force-recreate api` |
| Puerto 8000 ocupado | Otro servicio lo usa | Cambie `API_HOST_PORT` **y** `URL_BASE` **y** `CORS_ORIGENES` |
| pgAdmin no abre desde otra PC | Es intencional (queda en `127.0.0.1`) | Use `http://localhost:8080` **desde el servidor** |
| `password authentication failed` | Contraseñas cambiadas con volumen existente | No cambie las contraseñas después del primer arranque |

---

## 9. (Opcional) Llevar los datos de la máquina actual

Si el servidor nuevo debe heredar usuarios, catálogos y bitácora de la máquina
que está en uso, hágalo **justo después del primer arranque y antes de crear
cuentas**:

```powershell
# 1) En la máquina actual (Linux), generar el respaldo de datos:
docker compose exec -T db pg_dumpall -U admin_ferreteria --data-only > respaldo_datos.sql

# 2) Copiar respaldo_datos.sql al servidor Windows y restaurar ahí
#    (con el stack levantado y el volumen recién creado):
docker cp .\respaldo_datos.sql postgres_ferreteria:/tmp/respaldo.sql
docker compose exec -T db psql -U admin_ferreteria -d postgres -f /tmp/respaldo.sql
```

> Restaure con `docker cp` + `psql -f` (y **no** con `Get-Content | docker`):
> PowerShell puede reencodificar los textos y dañar los acentos. Los mensajes
> `ERROR: role … already exists` o `database … already exists` son normales si
> el respaldo incluye roles y bases: continúe; revise que al final no haya
> errores de `COPY`.

- [ ] El esquema de ambos equipos es el mismo (init.sql actual), por lo que el
      `--data-only` inserta los datos sin chocar con las tablas ya creadas.
- [ ] **Originales de los catálogos (volumen `uploads`):** el respaldo anterior
      no los incluye. Si necesita el botón «Ver en el catálogo», copie también
      el volumen `uploads` de la máquina actual antes de dar el sistema por
      operativo.
- [ ] Pruebe el inicio de sesión con una cuenta existente después de restaurar.
