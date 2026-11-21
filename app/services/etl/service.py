"""API de orquestacion del proceso ETL.

Durante la migracion delega a la fachada legacy; permite que consumidores
nuevos dependan de una API estable del paquete ETL.
"""

from __future__ import annotations

from typing import Any


def __getattr__(nombre: str) -> Any:
    """Reexporta temporalmente el contrato legacy durante la migracion."""
    from app.services import etl_service
    return getattr(etl_service, nombre)


def extraer_productos_con_ubicacion(nombre: str, contenido: bytes) -> list[dict[str, Any]]:
    from app.services.etl_service import extraer_productos_con_ubicacion as operacion
    return operacion(nombre, contenido)


def previsualizar_archivo(nombre: str, contenido: bytes, selecciones_precio: dict[int, int] | None = None, ruta_json: str | None = None) -> dict[str, Any]:
    from app.services.etl_service import previsualizar_archivo as operacion
    return operacion(nombre, contenido, selecciones_precio, ruta_json)


def extraer_catalogo_en_memoria(nombre: str, contenido: bytes, selecciones_precio: dict[int, int] | None = None) -> dict[str, Any]:
    from app.services.etl_service import extraer_catalogo_en_memoria as operacion
    return operacion(nombre, contenido, selecciones_precio)


def procesar_archivo(nombre: str, contenido: bytes, id_usuario: int, selecciones_precio: dict[int, int] | None = None, metadatos: dict[str, Any] | None = None, productos_pre_extraidos: list[dict[str, Any]] | None = None, id_archivo_existente: int | None = None) -> dict[str, Any]:
    from app.services.etl_service import procesar_archivo as operacion
    return operacion(nombre, contenido, id_usuario, selecciones_precio, metadatos, productos_pre_extraidos, id_archivo_existente)
