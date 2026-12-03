"""Worker aislado que genera y rota respaldos completos del sistema."""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import tarfile
import tempfile
import threading
import time
import uuid
from datetime import datetime, time as hora, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from app.config import get_settings
from app.services import respaldo_service
from app.services.respaldo_service import ErrorRespaldos

logger = logging.getLogger("ferreteria.respaldos.worker")
ZONA_HORARIA = ZoneInfo("America/Caracas")
BASES = ("ferreteria_rag", "ferreteria_usuarios")
INTERVALO_REVISION_SEGUNDOS = 5
INTERVALO_LATIDO_SEGUNDOS = 15
TIEMPO_MAXIMO_DUMP_SEGUNDOS = 60 * 60
PERMISOS_APLICACION = {
    "ferreteria_rag": """
        GRANT CONNECT ON DATABASE ferreteria_rag TO app_ferreteria;
        GRANT USAGE ON SCHEMA public TO app_ferreteria;
        GRANT SELECT, INSERT, UPDATE, DELETE
            ON archivos_subidos, proveedores, categoria, productos,
               producto_proveedor, historial_precios, compras, detalle_compra,
               evaluacion_proveedor, stock_movimientos, producto_alias, tasa_cambio
            TO app_ferreteria;
        GRANT SELECT, INSERT, UPDATE
            ON configuracion_stock TO app_ferreteria;
        GRANT USAGE, SELECT
            ON ALL SEQUENCES IN SCHEMA public TO app_ferreteria;
    """,
    "ferreteria_usuarios": """
        GRANT CONNECT ON DATABASE ferreteria_usuarios TO app_ferreteria;
        GRANT USAGE ON SCHEMA public TO app_ferreteria;
        GRANT SELECT ON permiso TO app_ferreteria;
        GRANT SELECT, INSERT, UPDATE, DELETE ON rol TO app_ferreteria;
        GRANT SELECT, INSERT, DELETE ON rol_permiso TO app_ferreteria;
        GRANT SELECT, INSERT, UPDATE ON usuarios TO app_ferreteria;
        GRANT SELECT, INSERT, UPDATE, DELETE
            ON notificaciones_seguridad TO app_ferreteria;
        GRANT SELECT, INSERT, UPDATE, DELETE
            ON configuracion_alertas_reposicion,
               estado_alertas_reposicion,
               notificaciones_reposicion TO app_ferreteria;
        GRANT SELECT, INSERT, UPDATE, DELETE
            ON historial_busquedas TO app_ferreteria;
            GRANT SELECT, INSERT, UPDATE, DELETE
            ON chat_conversaciones, chat_mensajes TO app_ferreteria;
        GRANT SELECT, INSERT ON bitacora_busquedas TO app_ferreteria;
        GRANT SELECT, INSERT ON bitacora TO app_ferreteria;
        GRANT USAGE, SELECT
            ON ALL SEQUENCES IN SCHEMA public TO app_ferreteria;
    """,
}


def _hora_programada(programacion: dict[str, Any], ahora: datetime) -> datetime | None:
    if not programacion["automaticos_activos"]:
        return None
    fecha = ahora.astimezone(ZONA_HORARIA)
    dia = int(programacion["dia_semana"])
    hora_objetivo = hora.fromisoformat(programacion["hora"])
    dias_desde_programacion = (fecha.weekday() - dia) % 7
    fecha_candidata = (fecha - timedelta(days=dias_desde_programacion)).date()
    candidata = datetime.combine(
        fecha_candidata,
        hora_objetivo,
        tzinfo=ZONA_HORARIA,
    )
    if candidata > fecha:
        candidata -= timedelta(days=7)

    vigente_desde = datetime.fromisoformat(programacion["vigente_desde"])
    if vigente_desde.tzinfo is None or candidata <= vigente_desde:
        return None
    if candidata > fecha:
        return None
    return candidata


def _programar_respaldo_si_corresponde() -> None:
    programacion = respaldo_service.obtener_programacion()
    candidata = _hora_programada(programacion, datetime.now(ZONA_HORARIA))
    if candidata is not None:
        respaldo_service.crear_trabajo_programado(candidata)


def _ambiente_pg() -> dict[str, str]:
    usuario = os.getenv("BACKUP_DB_USER", "").strip()
    contrasena = os.getenv("BACKUP_DB_PASSWORD", "")
    host = os.getenv("BACKUP_DB_HOST", "").strip()
    puerto = os.getenv("BACKUP_DB_PORT", "5432").strip()
    if not usuario or not contrasena or not host:
        raise ErrorRespaldos(
            "Faltan las credenciales del servicio aislado de respaldos."
        )
    ambiente = os.environ.copy()
    ambiente.update(
        {
            "PGHOST": host,
            "PGPORT": puerto,
            "PGUSER": usuario,
            "PGPASSWORD": contrasena,
            "PGCONNECT_TIMEOUT": "10",
        }
    )
    return ambiente


def _validar_configuracion_pg() -> None:
    faltantes = [
        variable
        for variable in ("BACKUP_DB_USER", "BACKUP_DB_PASSWORD", "BACKUP_DB_HOST")
        if not os.getenv(variable, "").strip()
    ]
    if faltantes:
        raise ErrorRespaldos(
            "Faltan variables del servicio de respaldos: " + ", ".join(faltantes)
        )


def _exportar_base(nombre: str, destino: Path, ambiente: dict[str, str]) -> None:
    ejecutable = shutil.which("pg_dump")
    if ejecutable is None:
        raise ErrorRespaldos(
            "No esta disponible pg_dump en el servicio de respaldos."
        )
    resultado = subprocess.run(
        [
            ejecutable,
            "--no-owner",
            "--no-acl",
            "--format=custom",
            f"--file={destino}",
            f"--dbname={nombre}",
        ],
        env=ambiente,
        capture_output=True,
        text=True,
        timeout=TIEMPO_MAXIMO_DUMP_SEGUNDOS,
        check=False,
    )
    if resultado.returncode != 0:
        detalle = (resultado.stderr or "").strip()
        logger.error("pg_dump fallo para %s: %s", nombre, detalle[:1000])
        raise ErrorRespaldos(
            f"No se pudo exportar la base de datos {nombre}. Revise la conexion de PostgreSQL."
        )
    if not destino.is_file() or destino.stat().st_size == 0:
        raise ErrorRespaldos(f"pg_dump no genero un archivo valido para {nombre}.")


def _anadir_cargas(archivo: tarfile.TarFile, raiz: Path) -> None:
    if not raiz.is_dir():
        raise ErrorRespaldos("No se encontro el volumen de catalogos cargados.")
    raiz_real = raiz.resolve()
    archivo.add(raiz, arcname="uploads", recursive=False)
    for ruta in sorted(raiz.rglob("*")):
        if ruta.is_symlink():
            raise ErrorRespaldos(
                "Se encontro un enlace simbolico en los catalogos; revise el volumen de cargas."
            )
        destino_real = ruta.resolve(strict=True)
        if not respaldo_service.esta_dentro(destino_real, raiz_real):
            raise ErrorRespaldos(
                "Un archivo de cargas esta fuera de su carpeta permitida."
            )
        if ruta.is_dir():
            archivo.add(ruta, arcname=f"uploads/{ruta.relative_to(raiz).as_posix()}", recursive=False)
        elif ruta.is_file():
            archivo.add(ruta, arcname=f"uploads/{ruta.relative_to(raiz).as_posix()}", recursive=False)


def _rotar_respaldos(
    directorio: Path,
    archivo_actual: Path,
    *,
    excepto_trabajo: str | None = None,
) -> list[str]:
    protegidos = {
        trabajo.get("archivo")
        for trabajo in respaldo_service.listar_trabajos()
        if trabajo.get("tipo") == "restauracion"
        and trabajo.get("estado") in {"pendiente", "ejecutando"}
        and trabajo.get("id") != excepto_trabajo
    }
    archivos = sorted(
        (
            ruta
            for ruta in directorio.glob(
                f"{respaldo_service.PREFIJO_ARCHIVO}*.tar.gz"
            )
            if ruta.is_file() and not ruta.is_symlink()
        ),
        key=lambda ruta: ruta.stat().st_mtime,
        reverse=True,
    )
    avisos = []
    for ruta in archivos:
        if ruta == archivo_actual or ruta.name in protegidos:
            continue
        try:
            ruta.unlink()
        except OSError:
            logger.exception("No se pudo rotar el respaldo anterior %s", ruta.name)
            avisos.append(
                "El respaldo se creo, pero no se pudo eliminar un archivo anterior."
            )
    return avisos


def _crear_archivo_respaldo(
    trabajo: dict[str, Any], *, rotar: bool = True
) -> dict[str, Any]:
    directorio = respaldo_service.obtener_directorio()
    uploads = get_settings().uploads_dir
    ambiente = _ambiente_pg()
    marca_tiempo = datetime.now(ZONA_HORARIA).strftime("%Y%m%d-%H%M%S")
    nombre = (
        f"{respaldo_service.PREFIJO_ARCHIVO}{marca_tiempo}-"
        f"{trabajo['id'][:8]}.tar.gz"
    )
    archivo_final = directorio / nombre
    archivo_temporal = directorio / f".{nombre}.{uuid.uuid4().hex}.partial"
    manifiesto = {
        "version_formato": 1,
        "creado_en": datetime.now(ZONA_HORARIA).isoformat(),
        "bases": list(BASES),
        "incluye_cargas": True,
    }

    try:
        with tempfile.TemporaryDirectory(prefix="fipca-respaldo-") as temporal:
            carpeta_temporal = Path(temporal)
            for base in BASES:
                _exportar_base(base, carpeta_temporal / f"{base}.dump", ambiente)
            ruta_manifiesto = carpeta_temporal / "manifiesto.json"
            ruta_manifiesto.write_text(
                json.dumps(manifiesto, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            descriptor = os.open(
                archivo_temporal,
                os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                0o600,
            )
            with os.fdopen(descriptor, "wb") as destino:
                with tarfile.open(fileobj=destino, mode="w:gz") as archivo:
                    archivo.add(
                        ruta_manifiesto,
                        arcname="manifiesto.json",
                        recursive=False,
                    )
                    for base in BASES:
                        archivo.add(
                            carpeta_temporal / f"{base}.dump",
                            arcname=f"bases/{base}.dump",
                            recursive=False,
                        )
                    _anadir_cargas(archivo, uploads)
                destino.flush()
                os.fsync(destino.fileno())
        os.replace(archivo_temporal, archivo_final)
    except (
        EOFError,
        ErrorRespaldos,
        OSError,
        tarfile.TarError,
        subprocess.SubprocessError,
    ):
        archivo_temporal.unlink(missing_ok=True)
        raise

    avisos = _rotar_respaldos(directorio, archivo_final) if rotar else []
    return {
        "archivo": archivo_final.name,
        "bytes": archivo_final.stat().st_size,
        "avisos": avisos,
    }


def _miembros_respaldo(archivo: tarfile.TarFile) -> dict[str, tarfile.TarInfo]:
    miembros: dict[str, tarfile.TarInfo] = {}
    nombres_normalizados: set[str] = set()
    nombres_obligatorios = {
        "manifiesto.json",
        *(f"bases/{base}.dump" for base in BASES),
        "uploads",
    }

    for miembro in archivo.getmembers():
        nombre = miembro.name.rstrip("/")
        partes = nombre.split("/")
        if (
            not nombre
            or "\\" in nombre
            or "\x00" in nombre
            or any(parte in {"", ".", ".."} for parte in partes)
            or nombre.startswith("/")
            or nombre in nombres_normalizados
        ):
            raise ErrorRespaldos("El archivo de respaldo contiene rutas no validas.")
        nombres_normalizados.add(nombre)

        es_base = nombre in {
            f"bases/{base}.dump" for base in BASES
        }
        es_carga = partes[0] == "uploads"
        if nombre == "manifiesto.json" or es_base:
            if not miembro.isfile():
                raise ErrorRespaldos("El archivo de respaldo tiene un formato no valido.")
            if es_base and miembro.size == 0:
                raise ErrorRespaldos("El respaldo contiene una base de datos vacia.")
        elif es_carga:
            if not (miembro.isdir() or miembro.isfile()):
                raise ErrorRespaldos("El archivo de respaldo contiene archivos no permitidos.")
        else:
            raise ErrorRespaldos("El archivo de respaldo contiene elementos no permitidos.")
        if miembro.size < 0:
            raise ErrorRespaldos("El archivo de respaldo contiene un tamaño no valido.")
        miembros[nombre] = miembro

    if not nombres_obligatorios.issubset(miembros):
        raise ErrorRespaldos("El respaldo no contiene todos los datos necesarios.")
    if not miembros["uploads"].isdir():
        raise ErrorRespaldos("El respaldo no contiene una carpeta de catalogos valida.")

    manifiesto_archivo = miembros["manifiesto.json"]
    if manifiesto_archivo.size > 64 * 1024:
        raise ErrorRespaldos("El manifiesto del respaldo supera el tamaño permitido.")
    contenido = archivo.extractfile(manifiesto_archivo)
    if contenido is None:
        raise ErrorRespaldos("No se pudo leer el manifiesto del respaldo.")
    try:
        manifiesto = json.loads(contenido.read().decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ErrorRespaldos("El manifiesto del respaldo no es valido.") from exc
    if (
        not isinstance(manifiesto, dict)
        or manifiesto.get("version_formato") != 1
        or manifiesto.get("bases") != list(BASES)
        or manifiesto.get("incluye_cargas") is not True
    ):
        raise ErrorRespaldos("La version o el contenido del respaldo no es compatible.")
    return miembros


def _extraer_miembro(
    archivo: tarfile.TarFile, miembro: tarfile.TarInfo, destino: Path
) -> None:
    contenido = archivo.extractfile(miembro)
    if contenido is None:
        raise ErrorRespaldos("No se pudo leer un archivo del respaldo.")
    destino.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with contenido, destino.open("xb") as salida:
        shutil.copyfileobj(contenido, salida)
    if destino.stat().st_size != miembro.size:
        raise ErrorRespaldos("Un archivo del respaldo esta incompleto.")


def _extraer_cargas(
    archivo: tarfile.TarFile,
    miembros: dict[str, tarfile.TarInfo],
    destino: Path,
) -> None:
    destino.mkdir(mode=0o700)
    for nombre, miembro in miembros.items():
        if not nombre.startswith("uploads/"):
            continue
        ruta_relativa = Path(*nombre.split("/")[1:])
        ruta_destino = destino / ruta_relativa
        if miembro.isdir():
            ruta_destino.mkdir(parents=True, exist_ok=True, mode=0o700)
        else:
            _extraer_miembro(archivo, miembro, ruta_destino)


def _restaurar_base(
    nombre: str, archivo_dump: Path, ambiente: dict[str, str]
) -> None:
    ejecutable = shutil.which("pg_restore")
    if ejecutable is None:
        raise ErrorRespaldos(
            "No esta disponible pg_restore en el servicio de respaldos."
        )
    resultado = subprocess.run(
        [
            ejecutable,
            "--exit-on-error",
            "--no-owner",
            "--no-acl",
            "--clean",
            "--if-exists",
            "--single-transaction",
            f"--dbname={nombre}",
            str(archivo_dump),
        ],
        env=ambiente,
        capture_output=True,
        text=True,
        timeout=TIEMPO_MAXIMO_DUMP_SEGUNDOS,
        check=False,
    )
    if resultado.returncode != 0:
        detalle = (resultado.stderr or "").strip()
        logger.error("pg_restore fallo para %s: %s", nombre, detalle[:1000])
        raise ErrorRespaldos(
            f"No se pudo restaurar la base de datos {nombre}. "
            "La copia previa permanece disponible."
        )


def _restablecer_permisos_aplicacion(
    nombre: str, ambiente: dict[str, str]
) -> None:
    ejecutable = shutil.which("psql")
    if ejecutable is None:
        raise ErrorRespaldos(
            "No esta disponible psql para restablecer los permisos de la aplicacion."
        )
    resultado = subprocess.run(
        [
            ejecutable,
            "--no-psqlrc",
            "--set=ON_ERROR_STOP=1",
            "--single-transaction",
            f"--dbname={nombre}",
            f"--command={PERMISOS_APLICACION[nombre]}",
        ],
        env=ambiente,
        capture_output=True,
        text=True,
        timeout=TIEMPO_MAXIMO_DUMP_SEGUNDOS,
        check=False,
    )
    if resultado.returncode != 0:
        detalle = (resultado.stderr or "").strip()
        logger.error(
            "No se pudieron restablecer los permisos de la aplicacion en %s: %s",
            nombre,
            detalle[:1000],
        )
        raise ErrorRespaldos(
            f"No se pudieron restablecer los permisos de la aplicacion en {nombre}. "
            "La copia previa permanece disponible."
        )


def _reemplazar_cargas(directorio: Path, restauradas: Path) -> None:
    for ruta in directorio.iterdir():
        if ruta == restauradas:
            continue
        if ruta.is_symlink() or not ruta.is_dir():
            ruta.unlink()
        else:
            shutil.rmtree(ruta)
    for ruta in restauradas.iterdir():
        os.replace(ruta, directorio / ruta.name)
    restauradas.rmdir()


def _restaurar_archivo_respaldo(trabajo: dict[str, Any]) -> dict[str, Any]:
    directorio = respaldo_service.obtener_directorio()
    nombre = trabajo.get("archivo", "")
    if not respaldo_service.NOMBRE_ARCHIVO_VALIDO.fullmatch(nombre):
        raise ErrorRespaldos("El archivo de respaldo seleccionado no es valido.")
    archivo_respaldo = directorio / nombre
    if archivo_respaldo.is_symlink() or not archivo_respaldo.is_file():
        raise ErrorRespaldos("El archivo de respaldo ya no esta disponible.")

    uploads = get_settings().uploads_dir
    if uploads.is_symlink() or not uploads.is_dir():
        raise ErrorRespaldos("No se encontro el volumen de catalogos cargados.")
    ambiente = _ambiente_pg()
    try:
        with tarfile.open(archivo_respaldo, "r:gz") as respaldo:
            miembros = _miembros_respaldo(respaldo)
    except (EOFError, OSError, tarfile.TarError) as exc:
        raise ErrorRespaldos("No se pudo abrir el archivo de respaldo.") from exc

    respaldo_previo = _crear_archivo_respaldo(
        {"id": uuid.uuid4().hex}, rotar=False
    )
    archivo_previo = directorio / respaldo_previo["archivo"]
    identificador_etapa = uuid.uuid4().hex
    cargas_restauradas = uploads / f".restauracion-{identificador_etapa}"

    try:
        with tempfile.TemporaryDirectory(prefix="fipca-restauracion-") as temporal:
            carpeta_temporal = Path(temporal)
            archivos_bases: dict[str, Path] = {}
            with tarfile.open(archivo_respaldo, "r:gz") as respaldo:
                miembros = _miembros_respaldo(respaldo)
                for base in BASES:
                    nombre_miembro = f"bases/{base}.dump"
                    destino = carpeta_temporal / f"{base}.dump"
                    _extraer_miembro(respaldo, miembros[nombre_miembro], destino)
                    archivos_bases[base] = destino
                _extraer_cargas(respaldo, miembros, cargas_restauradas)

            for base in BASES:
                _restaurar_base(base, archivos_bases[base], ambiente)
            for base in BASES:
                _restablecer_permisos_aplicacion(base, ambiente)
            _reemplazar_cargas(uploads, cargas_restauradas)
    except (ErrorRespaldos, OSError, tarfile.TarError, subprocess.SubprocessError):
        if cargas_restauradas.is_dir() and not cargas_restauradas.is_symlink():
            shutil.rmtree(cargas_restauradas, ignore_errors=True)
        raise

    avisos = _rotar_respaldos(
        directorio, archivo_previo, excepto_trabajo=trabajo["id"]
    )
    return {
        "archivo": nombre,
        "respaldo_previo": respaldo_previo["archivo"],
        "avisos": avisos,
    }


def _mensaje_error(exc: Exception) -> str:
    if isinstance(exc, ErrorRespaldos):
        return str(exc)
    if isinstance(exc, EOFError):
        return "El archivo de respaldo esta incompleto o dañado."
    if isinstance(exc, subprocess.TimeoutExpired):
        return "La operacion excedio el tiempo permitido. Intente de nuevo."
    if isinstance(exc, subprocess.SubprocessError):
        return "No se pudieron exportar las bases de datos. Revise el servicio PostgreSQL."
    if isinstance(exc, tarfile.TarError):
        return "No se pudieron incluir los catalogos en el respaldo."
    return "No se pudo escribir el respaldo en la carpeta configurada."


def _procesar_trabajo(trabajo: dict[str, Any]) -> None:
    trabajo["estado"] = "ejecutando"
    trabajo["iniciado_en"] = datetime.now(ZONA_HORARIA).isoformat()
    trabajo.pop("error", None)
    respaldo_service.actualizar_trabajo(trabajo)
    logger.info("Iniciando respaldo %s (%s)", trabajo["id"], trabajo["tipo"])
    try:
        resultado = _crear_archivo_respaldo(trabajo)
    except (
        ErrorRespaldos,
        OSError,
        tarfile.TarError,
        subprocess.SubprocessError,
    ) as exc:
        logger.exception("Fallo el respaldo %s", trabajo["id"])
        trabajo.update(
            {
                "estado": "fallido",
                "terminado_en": datetime.now(ZONA_HORARIA).isoformat(),
                "error": _mensaje_error(exc),
            }
        )
    else:
        trabajo.update(
            {
                "estado": "completado",
                "terminado_en": datetime.now(ZONA_HORARIA).isoformat(),
                **resultado,
            }
        )
        logger.info("Respaldo %s completado: %s", trabajo["id"], resultado["archivo"])
    respaldo_service.actualizar_trabajo(trabajo)


def _procesar_restauracion(trabajo: dict[str, Any]) -> None:
    trabajo["estado"] = "ejecutando"
    trabajo["iniciado_en"] = datetime.now(ZONA_HORARIA).isoformat()
    trabajo.pop("error", None)
    respaldo_service.actualizar_trabajo(trabajo)
    logger.info("Iniciando restauracion %s (%s)", trabajo["id"], trabajo["archivo"])
    try:
        resultado = _restaurar_archivo_respaldo(trabajo)
    except (
        ErrorRespaldos,
        EOFError,
        KeyError,
        OSError,
        tarfile.TarError,
        subprocess.SubprocessError,
        TypeError,
        ValueError,
    ) as exc:
        logger.exception("Fallo la restauracion %s", trabajo["id"])
        trabajo.update(
            {
                "estado": "fallido",
                "terminado_en": datetime.now(ZONA_HORARIA).isoformat(),
                "error": _mensaje_error(exc),
            }
        )
    else:
        trabajo.update(
            {
                "estado": "completado",
                "terminado_en": datetime.now(ZONA_HORARIA).isoformat(),
                **resultado,
            }
        )
        logger.info("Restauracion %s completada: %s", trabajo["id"], resultado["archivo"])
    respaldo_service.actualizar_trabajo(trabajo)


def _recuperar_trabajos_interrumpidos() -> None:
    for trabajo in reversed(respaldo_service.listar_trabajos()):
        if trabajo.get("estado") != "ejecutando":
            continue
        trabajo["estado"] = "pendiente"
        trabajo.pop("iniciado_en", None)
        respaldo_service.actualizar_trabajo(trabajo)
        logger.warning("Se reanuda el respaldo interrumpido %s", trabajo["id"])


def _pulso_periodico(detener: threading.Event) -> None:
    while not detener.is_set():
        try:
            respaldo_service.escribir_latido()
        except ErrorRespaldos:
            logger.exception("No se pudo actualizar el estado del worker de respaldos")
        detener.wait(INTERVALO_LATIDO_SEGUNDOS)


def ejecutar_worker() -> None:
    os.umask(0o077)
    directorio = respaldo_service.obtener_directorio()
    if not get_settings().uploads_dir.is_dir():
        raise ErrorRespaldos("No se encontro el volumen de archivos cargados.")
    _validar_configuracion_pg()
    if shutil.which("pg_dump") is None or shutil.which("pg_restore") is None:
        raise ErrorRespaldos(
            "No estan disponibles pg_dump y pg_restore en el servicio de respaldos."
        )

    for temporal in directorio.glob(f".{respaldo_service.PREFIJO_ARCHIVO}*.partial"):
        if temporal.is_file() and not temporal.is_symlink():
            temporal.unlink()
    _recuperar_trabajos_interrumpidos()

    detener = threading.Event()
    latido = threading.Thread(
        target=_pulso_periodico,
        args=(detener,),
        name="pulso-respaldos",
        daemon=True,
    )
    latido.start()
    logger.info("Worker de respaldos iniciado en %s", directorio)
    try:
        while True:
            try:
                _programar_respaldo_si_corresponde()
                pendientes = [
                    trabajo
                    for trabajo in reversed(respaldo_service.listar_trabajos())
                    if trabajo.get("estado") == "pendiente"
                ]
                if pendientes:
                    trabajo = pendientes[0]
                    if trabajo.get("tipo") == "restauracion":
                        _procesar_restauracion(trabajo)
                    else:
                        _procesar_trabajo(trabajo)
            except (ErrorRespaldos, OSError, ValueError):
                logger.exception("No se pudo revisar la cola de respaldos")
            time.sleep(INTERVALO_REVISION_SEGUNDOS)
    except KeyboardInterrupt:
        logger.info("Deteniendo worker de respaldos")
    finally:
        detener.set()
        latido.join(timeout=INTERVALO_LATIDO_SEGUNDOS + 1)


def main() -> None:
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    ejecutar_worker()


if __name__ == "__main__":
    main()
