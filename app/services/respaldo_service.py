"""Estado persistente y cola de trabajos del servicio de respaldos."""

from __future__ import annotations

import json
import logging
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, ValidationError

from app.config import RAIZ_PROYECTO, get_settings
from app.schemas.respaldos_schema import ProgramacionRespaldo

logger = logging.getLogger("ferreteria.respaldos")
ZONA_HORARIA = ZoneInfo("America/Caracas")
RETENCION_RESPALDOS = 1
PREFIJO_ARCHIVO = "ferreteria-respaldo-"
ID_TRABAJO_VALIDO = re.compile(r"^[0-9a-f]{32}$")
NOMBRE_ARCHIVO_VALIDO = re.compile(
    rf"^{re.escape(PREFIJO_ARCHIVO)}\d{{8}}-\d{{6}}-[0-9a-f]{{8}}\.tar\.gz$"
)


class ErrorRespaldos(RuntimeError):
    """Error operativo del almacenamiento o la cola de respaldos."""


class RespaldosNoConfigurados(ErrorRespaldos):
    """La carpeta de respaldos no esta montada en la aplicacion."""


class ProgramacionPersistida(ProgramacionRespaldo):
    model_config = ConfigDict(extra="forbid")

    zona_horaria: str = "America/Caracas"
    retencion: int = RETENCION_RESPALDOS
    vigente_desde: datetime


def esta_dentro(ruta: Path, raiz: Path) -> bool:
    return ruta == raiz or raiz in ruta.parents


def obtener_directorio() -> Path:
    """Devuelve la carpeta montada y rechaza destinos dentro del repositorio."""
    settings = get_settings()
    if settings.backup_dir is None:
        raise RespaldosNoConfigurados(
            "Configure BACKUP_HOST_PATH o BACKUP_DIR para definir la carpeta "
            "de respaldos."
        )

    directorio = settings.backup_dir.resolve()
    raiz_proyecto = RAIZ_PROYECTO.resolve()
    cargas = settings.uploads_dir.resolve()
    if esta_dentro(directorio, raiz_proyecto):
        raise RespaldosNoConfigurados(
            "La carpeta de respaldos debe estar fuera del repositorio."
        )
    if esta_dentro(directorio, cargas) or esta_dentro(cargas, directorio):
        raise RespaldosNoConfigurados(
            "La carpeta de respaldos no puede coincidir ni solaparse con las cargas."
        )

    try:
        directorio.mkdir(parents=True, exist_ok=True, mode=0o700)
    except OSError as exc:
        raise ErrorRespaldos(
            "No se pudo acceder a la carpeta de respaldos del equipo."
        ) from exc
    if not directorio.is_dir() or not os.access(directorio, os.W_OK):
        raise ErrorRespaldos(
            "La carpeta de respaldos no existe o no permite escritura."
        )
    return directorio


def _escribir_json_atomico(ruta: Path, datos: dict[str, Any]) -> None:
    temporal = ruta.with_name(f".{ruta.name}.{uuid.uuid4().hex}.tmp")
    try:
        descriptor = os.open(temporal, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as archivo:
            json.dump(datos, archivo, ensure_ascii=False, sort_keys=True)
            archivo.flush()
            os.fsync(archivo.fileno())
        os.replace(temporal, ruta)
    except OSError as exc:
        temporal.unlink(missing_ok=True)
        raise ErrorRespaldos(
            "No se pudo guardar el estado del servicio de respaldos."
        ) from exc


def _escribir_json_exclusivo(ruta: Path, datos: dict[str, Any]) -> bool:
    temporal = ruta.with_name(f".{ruta.name}.{uuid.uuid4().hex}.tmp")
    try:
        descriptor = os.open(temporal, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except OSError as exc:
        raise ErrorRespaldos(
            "No se pudo inicializar el servicio de respaldos."
        ) from exc

    try:
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as archivo:
                json.dump(datos, archivo, ensure_ascii=False, sort_keys=True)
                archivo.flush()
                os.fsync(archivo.fileno())
            os.link(temporal, ruta)
        except FileExistsError:
            return False
        except OSError as exc:
            raise ErrorRespaldos(
                "No se pudo inicializar el servicio de respaldos."
            ) from exc
    finally:
        try:
            temporal.unlink(missing_ok=True)
        except OSError:
            logger.warning("No se pudo retirar el temporal %s", temporal)
    return True


def _leer_json(ruta: Path) -> dict[str, Any]:
    try:
        with ruta.open(encoding="utf-8") as archivo:
            datos = json.load(archivo)
    except (OSError, json.JSONDecodeError) as exc:
        raise ErrorRespaldos(
            "No se pudo leer el estado del servicio de respaldos."
        ) from exc
    if not isinstance(datos, dict):
        raise ErrorRespaldos("El estado del servicio de respaldos no es valido.")
    return datos


def obtener_programacion() -> dict[str, Any]:
    directorio = obtener_directorio()
    ruta = directorio / "programacion.json"
    if ruta.is_symlink():
        raise ErrorRespaldos("El archivo de programacion no puede ser un enlace simbolico.")
    if not ruta.exists():
        inicial = ProgramacionPersistida(
            automaticos_activos=True,
            dia_semana=0,
            hora="02:00",
            vigente_desde=datetime.now(ZONA_HORARIA),
        ).model_dump(mode="json")
        _escribir_json_exclusivo(ruta, inicial)

    try:
        datos = ProgramacionPersistida.model_validate(_leer_json(ruta))
    except ValidationError as exc:
        raise ErrorRespaldos(
            "La programacion de respaldos esta dañada; revise el archivo programacion.json."
        ) from exc
    return datos.model_dump(mode="json")


def guardar_programacion(programacion: ProgramacionRespaldo) -> dict[str, Any]:
    directorio = obtener_directorio()
    datos = ProgramacionPersistida(
        **programacion.model_dump(),
        vigente_desde=datetime.now(ZONA_HORARIA),
    ).model_dump(mode="json")
    _escribir_json_atomico(directorio / "programacion.json", datos)
    return datos


def _directorio_trabajos(directorio: Path) -> Path:
    ruta = directorio / "trabajos"
    if ruta.is_symlink():
        raise ErrorRespaldos("La cola de respaldos no puede ser un enlace simbolico.")
    try:
        ruta.mkdir(mode=0o700, exist_ok=True)
    except OSError as exc:
        raise ErrorRespaldos(
            "No se pudo acceder a la cola de respaldos."
        ) from exc
    return ruta


def crear_trabajo_manual(id_usuario: int) -> dict[str, Any]:
    directorio = obtener_directorio()
    trabajo_id = uuid.uuid4().hex
    datos = {
        "id": trabajo_id,
        "tipo": "manual",
        "estado": "pendiente",
        "creado_en": datetime.now(timezone.utc).isoformat(),
        "solicitado_por": id_usuario,
    }
    _escribir_json_exclusivo(
        _directorio_trabajos(directorio) / f"{trabajo_id}.json", datos
    )
    return datos


def crear_trabajo_restauracion(id_usuario: int, nombre_archivo: str) -> dict[str, Any]:
    if not NOMBRE_ARCHIVO_VALIDO.fullmatch(nombre_archivo):
        raise ErrorRespaldos("El archivo de respaldo seleccionado no es valido.")
    directorio = obtener_directorio()
    archivo = directorio / nombre_archivo
    if archivo.is_symlink() or not archivo.is_file():
        raise ErrorRespaldos("El archivo de respaldo ya no esta disponible.")

    trabajo_id = uuid.uuid4().hex
    datos = {
        "id": trabajo_id,
        "tipo": "restauracion",
        "estado": "pendiente",
        "creado_en": datetime.now(timezone.utc).isoformat(),
        "solicitado_por": id_usuario,
        "archivo": nombre_archivo,
    }
    _escribir_json_exclusivo(
        _directorio_trabajos(directorio) / f"{trabajo_id}.json", datos
    )
    return datos


def crear_trabajo_programado(instante: datetime) -> dict[str, Any] | None:
    directorio = obtener_directorio()
    trabajo_id = uuid.uuid5(
        uuid.NAMESPACE_URL,
        f"ferreteria-respaldo:{instante.isoformat(timespec='minutes')}",
    ).hex
    datos = {
        "id": trabajo_id,
        "tipo": "automatico",
        "estado": "pendiente",
        "creado_en": datetime.now(timezone.utc).isoformat(),
        "programado_para": instante.isoformat(),
    }
    creado = _escribir_json_exclusivo(
        _directorio_trabajos(directorio) / f"{trabajo_id}.json", datos
    )
    return datos if creado else None


def obtener_trabajo(trabajo_id: str) -> dict[str, Any] | None:
    if not ID_TRABAJO_VALIDO.fullmatch(trabajo_id):
        return None
    ruta = _directorio_trabajos(obtener_directorio()) / f"{trabajo_id}.json"
    if not ruta.is_file() or ruta.is_symlink():
        return None
    return _leer_json(ruta)


def actualizar_trabajo(datos: dict[str, Any]) -> None:
    trabajo_id = str(datos.get("id", ""))
    if not ID_TRABAJO_VALIDO.fullmatch(trabajo_id):
        raise ErrorRespaldos("El identificador del trabajo de respaldo no es valido.")
    ruta = _directorio_trabajos(obtener_directorio()) / f"{trabajo_id}.json"
    if not ruta.is_file():
        raise ErrorRespaldos("El trabajo de respaldo ya no existe.")
    _escribir_json_atomico(ruta, datos)


def escribir_latido() -> None:
    directorio = obtener_directorio()
    if (directorio / "worker.json").is_symlink():
        raise ErrorRespaldos("El estado del worker no puede ser un enlace simbolico.")
    _escribir_json_atomico(
        directorio / "worker.json",
        {"latido_en": datetime.now(timezone.utc).isoformat()},
    )


def listar_trabajos() -> list[dict[str, Any]]:
    trabajos = _directorio_trabajos(obtener_directorio())
    resultados = [
        _leer_json(ruta)
        for ruta in trabajos.glob("*.json")
        if ruta.is_file() and not ruta.is_symlink()
    ]
    return sorted(
        resultados,
        key=lambda item: item.get("creado_en", ""),
        reverse=True,
    )


def _worker_disponible(directorio: Path) -> bool:
    ruta = directorio / "worker.json"
    if ruta.is_symlink() or not ruta.is_file():
        return False
    try:
        latido = datetime.fromisoformat(_leer_json(ruta)["latido_en"])
        if latido.tzinfo is None:
            return False
    except (ErrorRespaldos, KeyError, TypeError, ValueError):
        logger.warning("El latido del servicio de respaldos no es valido")
        return False
    segundos = (datetime.now(timezone.utc) - latido.astimezone(timezone.utc)).total_seconds()
    return -5 <= segundos <= 90


def estado_general() -> dict[str, Any]:
    directorio = obtener_directorio()
    programacion = obtener_programacion()
    trabajos = listar_trabajos()
    archivos = sorted(
        (
            ruta
            for ruta in directorio.glob(f"{PREFIJO_ARCHIVO}*.tar.gz")
            if NOMBRE_ARCHIVO_VALIDO.fullmatch(ruta.name)
            and ruta.is_file()
            and not ruta.is_symlink()
        ),
        key=lambda ruta: ruta.stat().st_mtime,
        reverse=True,
    )
    settings = get_settings()
    return {
        "configurado": True,
        "destino": settings.backup_host_path or "Carpeta montada en el PC anfitrion",
        "retencion": RETENCION_RESPALDOS,
        "worker_disponible": _worker_disponible(directorio),
        "programacion": programacion,
        "ultimo_trabajo": trabajos[0] if trabajos else None,
        "ultimo_archivo": (
            {
                "nombre": archivos[0].name,
                "modificado_en": datetime.fromtimestamp(
                    archivos[0].stat().st_mtime, timezone.utc
                ).isoformat(),
                "bytes": archivos[0].stat().st_size,
            }
            if archivos
            else None
        ),
    }
