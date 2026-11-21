"""Acceso seguro a archivos originales y datos temporales del ETL."""

from __future__ import annotations

import json
import os
import uuid
from pathlib import Path
from typing import Any

from app.config import get_settings
from app.services.etl.errors import ErrorIngesta


def nombre_seguro(nombre: str) -> str:
    nombre = nombre.replace("\\", "/").rsplit("/", 1)[-1]
    nombre = "".join(caracter for caracter in nombre if caracter.isprintable())
    nombre = nombre.strip()
    if not nombre or len(nombre) > 255:
        raise ErrorIngesta(
            "El nombre del archivo esta vacio o supera 255 caracteres"
        )
    return nombre


def directorio_cargas_seguro() -> Path:
    directorio = get_settings().uploads_dir.resolve()
    estaticos = (Path(__file__).resolve().parents[2] / "static").resolve()
    if directorio == estaticos or estaticos in directorio.parents:
        raise RuntimeError("UPLOADS_DIR no puede estar dentro del directorio de estaticos")
    return directorio


def ruta_json_por_token(token: str) -> Path:
    return directorio_cargas_seguro() / f"{token}.productos.json"


def escribir_productos_json(ruta: Path, productos: list[dict[str, Any]]) -> None:
    directorio = ruta.parent
    directorio.mkdir(parents=True, exist_ok=True)
    try:
        descriptor = os.open(ruta, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as archivo:
            json.dump(productos, archivo, ensure_ascii=False, default=str)
    except OSError:
        ruta.unlink(missing_ok=True)
        raise


def leer_productos_json(ruta: Path) -> list[dict[str, Any]]:
    with open(ruta, "r", encoding="utf-8") as archivo:
        return json.load(archivo)


def ruta_original(nombre: str) -> tuple[Path, str]:
    directorio = directorio_cargas_seguro()
    directorio.mkdir(parents=True, exist_ok=True)
    extension = Path(nombre).suffix.lower()
    nombre_archivo = f"{uuid.uuid4().hex}{extension}"
    ruta = directorio / nombre_archivo
    if ruta.resolve().parent != directorio:
        raise RuntimeError("La ruta configurada para cargas no es segura")
    return ruta, nombre_archivo


def escribir_original(ruta: Path, contenido: bytes) -> None:
    try:
        descriptor = os.open(ruta, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "wb") as archivo:
            archivo.write(contenido)
    except OSError:
        ruta.unlink(missing_ok=True)
        raise
