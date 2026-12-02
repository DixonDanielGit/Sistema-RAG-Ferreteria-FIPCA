"""API de la preferencia personal del tour global de bienvenida."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from app.api.deps import usuario_actual
from app.models import preferencia_tour
from app.schemas.preferencias_tour_schema import (
    EstadoTourGlobal,
    PreferenciaTourGlobal,
)

router = APIRouter(tags=["Preferencias"])


def _respuesta(estado: dict[str, Any]) -> dict[str, Any]:
    version = int(estado.get("version") or 0)
    visto_en = estado.get("visto_en")
    return {
        "pendiente": visto_en is None
        or version < preferencia_tour.TOUR_GLOBAL_VERSION,
        "version": version,
        "visto_en": visto_en,
    }


@router.get(
    "/preferencias/tour-global",
    response_model=EstadoTourGlobal,
    summary="Consultar el estado del tour global",
)
def consultar_tour_global(
    usuario: dict[str, Any] = Depends(usuario_actual),
) -> dict[str, Any]:
    return _respuesta(preferencia_tour.obtener(usuario["id"]))


@router.put(
    "/preferencias/tour-global",
    response_model=EstadoTourGlobal,
    summary="Marcar como visto o reiniciar el tour global",
)
def actualizar_tour_global(
    datos: PreferenciaTourGlobal,
    usuario: dict[str, Any] = Depends(usuario_actual),
) -> dict[str, Any]:
    if datos.visto:
        estado = preferencia_tour.marcar_visto(usuario["id"])
    else:
        estado = preferencia_tour.reiniciar(usuario["id"])
    return _respuesta(estado)
