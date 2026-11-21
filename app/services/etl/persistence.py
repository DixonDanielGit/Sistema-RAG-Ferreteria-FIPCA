"""Eliminacion de catalogos persistidos y archivos originales asociados."""

from __future__ import annotations

import logging
from typing import Any

from app.models import inventario as inventario_model
from app.services.etl.storage import directorio_cargas_seguro


logger = logging.getLogger("ferreteria.etl")


def insertar_y_verificar(*args: Any, **kwargs: Any) -> dict[str, Any]:
    """Delegacion temporal a la implementacion legacy de insercion."""
    from app.services import etl_service
    return etl_service._insertar_y_verificar(*args, **kwargs)


def eliminar_archivo_original(ruta_relativa: str | None) -> bool:
    if not ruta_relativa or not ruta_relativa.strip():
        return False
    try:
        directorio = directorio_cargas_seguro()
    except RuntimeError as exc:
        logger.warning("No se elimina el original: %s", exc)
        return False
    try:
        ruta = (directorio / ruta_relativa).resolve()
    except (OSError, ValueError):
        logger.warning("Ruta de original invalida: %r", ruta_relativa[:255])
        return False
    if ruta.parent != directorio:
        logger.warning(
            "Ruta de original fuera de %s; no se elimina: %r",
            directorio,
            ruta_relativa[:255],
        )
        return False
    try:
        ruta.unlink(missing_ok=True)
    except OSError as exc:
        logger.warning("No se pudo eliminar el original %s: %s", ruta.name, exc)
        return False
    return True


def eliminar_catalogo_completo(id_archivo: int) -> dict[str, Any] | None:
    resultado_base = inventario_model.eliminar_catalogo(id_archivo)
    if resultado_base is None:
        return None
    ruta_original = resultado_base.pop("ruta_original")
    archivo_original_eliminado = eliminar_archivo_original(ruta_original)
    return {
        "id_archivo": resultado_base["id_archivo"],
        "nombre": resultado_base["nombre"],
        "productos_eliminados": resultado_base["productos_eliminados"],
        "archivo_original_eliminado": archivo_original_eliminado,
    }


def eliminar_catalogos_completos(
    ids_archivos: list[int],
) -> dict[str, Any]:
    resultado_base = inventario_model.eliminar_catalogos(ids_archivos)
    eliminados = []
    for catalogo in resultado_base["catalogos"]:
        ruta_original = catalogo.pop("ruta_original")
        archivo_original_eliminado = eliminar_archivo_original(ruta_original)
        eliminados.append(
            {
                **catalogo,
                "archivo_original_eliminado": archivo_original_eliminado,
            }
        )
    return {
        "eliminados": eliminados,
        "ids_no_encontrados": resultado_base["ids_no_encontrados"],
    }
