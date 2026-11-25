"""Visor central del historial de busquedas (solo lectura).

Solo las cuentas con la capacidad ``consultar_historial_busquedas_global``
pueden consultar las busquedas de cualquier usuario, incluidas las del rol
administrador. La identidad del consultante sale siempre de la sesion y cada
acceso queda registrado en la bitacora de auditoria.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from app.api.deps import requiere_permiso
from app.core.logging import registrar_evento
from app.models import bitacora_busquedas as bitacora_busquedas_model
from app.schemas.historial_busquedas_schema import RespuestaHistorialGlobal

router = APIRouter(
    prefix="/historial-busquedas",
    tags=["Historial de busquedas"],
)

CAPACIDAD = "consultar_historial_busquedas_global"


@router.get(
    "",
    response_model=RespuestaHistorialGlobal,
    summary="Consultar las busquedas de cualquier cuenta",
    responses={400: {"description": "Rango de fechas invalido"}},
)
def consultar(
    request: Request,
    desde: date | None = Query(default=None, description="Fecha inicial (AAAA-MM-DD)"),
    hasta: date | None = Query(default=None, description="Fecha final (AAAA-MM-DD)"),
    usuario: str | None = Query(
        default=None,
        max_length=50,
        description="Nombre de usuario, coincidencia parcial",
    ),
    rol: str | None = Query(
        default=None,
        max_length=50,
        description="Nombre exacto del rol",
    ),
    texto: str | None = Query(
        default=None,
        max_length=200,
        description="Texto de la consulta, coincidencia parcial",
    ),
    buscar: str | None = Query(
        default=None,
        max_length=200,
        description="Coincidencia parcial en todos los campos visibles",
    ),
    ordenar_por: Literal["fecha", "usuario", "rol", "consulta"] = Query(
        default="fecha",
        description="Campo visible para ordenar los eventos",
    ),
    direccion: Literal["asc", "desc"] = Query(
        default="desc",
        description="Direccion del ordenamiento",
    ),
    pagina: int = Query(default=1, ge=1, description="Pagina de resultados"),
    limite: int = Query(
        default=10,
        ge=1,
        le=100,
        description="Eventos por pagina (maximo 100)",
    ),
    actor: dict[str, Any] = Depends(requiere_permiso(CAPACIDAD)),
) -> RespuestaHistorialGlobal:
    """Devuelve una pagina de eventos filtrados y ordenados."""
    if desde and hasta and desde > hasta:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El rango de fechas es invalido",
        )

    eventos, total, roles = bitacora_busquedas_model.listar(
        desde=desde,
        hasta=hasta,
        usuario=usuario,
        rol=rol,
        texto=texto,
        buscar=buscar,
        ordenar_por=ordenar_por,
        direccion=direccion,
        pagina=pagina,
        limite=limite,
    )

    detalle: dict[str, Any] = {"pagina": pagina, "limite": limite}
    if desde:
        detalle["desde"] = str(desde)
    if hasta:
        detalle["hasta"] = str(hasta)
    if usuario:
        detalle["usuario"] = usuario
    if rol:
        detalle["rol"] = rol
    if texto:
        detalle["texto"] = texto
    if buscar:
        detalle["buscar"] = buscar
    detalle["ordenar_por"] = ordenar_por
    detalle["direccion"] = direccion

    registrar_evento(
        request,
        "consulto el historial global de busquedas",
        id_usuario=actor["id"],
        detalle=detalle,
    )

    return RespuestaHistorialGlobal(
        total=total,
        pagina=pagina,
        limite=limite,
        eventos=eventos,
        roles=roles,
    )
