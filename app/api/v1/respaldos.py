"""Administracion de respaldos del sistema."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.api.deps import requiere_admin
from app.api.v1.auth import _confirmar_identidad
from app.config import get_settings
from app.core.logging import registrar_evento
from app.schemas.respaldos_schema import ProgramacionRespaldo
from app.schemas.usuario_schema import ConfirmacionPasswordRequest
from app.services import respaldo_service
from app.services.respaldo_service import ErrorRespaldos, RespaldosNoConfigurados

logger = logging.getLogger("ferreteria.respaldos.api")
router = APIRouter(prefix="/respaldos", tags=["Respaldos"])


@router.get("", summary="Consultar estado de los respaldos")
def estado_respaldos(
    _: dict[str, Any] = Depends(requiere_admin),
) -> dict[str, Any]:
    if get_settings().backup_dir is None:
        return {
            "configurado": False,
            "destino": None,
            "worker_disponible": False,
            "mensaje": (
                "No hay una carpeta de respaldos configurada. Defina "
                "BACKUP_HOST_PATH en .env y reinicie la aplicacion; si usa "
                "Docker, recree los servicios api y respaldo."
            ),
        }
    try:
        return respaldo_service.estado_general()
    except ErrorRespaldos as exc:
        logger.warning("No se pudo consultar la configuracion de respaldos: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc


@router.put("/programacion", summary="Actualizar la programacion semanal")
def actualizar_programacion(
    programacion: ProgramacionRespaldo,
    request: Request,
    usuario: dict[str, Any] = Depends(requiere_admin),
) -> dict[str, Any]:
    try:
        datos = respaldo_service.guardar_programacion(programacion)
    except RespaldosNoConfigurados as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except ErrorRespaldos as exc:
        logger.exception("No se pudo guardar la programacion de respaldos")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    registrar_evento(
        request,
        (
            "programacion de respaldos actualizada "
            f"(dia {datos['dia_semana']}, hora {datos['hora']}, "
            f"automaticos {'activos' if datos['automaticos_activos'] else 'inactivos'})"
        ),
        id_usuario=usuario["id"],
    )
    return {"programacion": datos}


@router.post(
    "",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Solicitar un respaldo manual",
)
def crear_respaldo_manual(
    request: Request,
    datos: ConfirmacionPasswordRequest | None = None,
    usuario: dict[str, Any] = Depends(requiere_admin),
) -> dict[str, Any]:
    _confirmar_identidad(
        request,
        usuario,
        datos.password_confirmacion if datos else None,
        obligatorio=True,
        accion="respaldo_manual",
    )
    try:
        estado = respaldo_service.estado_general()
        if not estado["worker_disponible"]:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="El servicio de respaldos no esta disponible. Intente de nuevo en unos segundos.",
            )
        trabajo = respaldo_service.crear_trabajo_manual(usuario["id"])
    except RespaldosNoConfigurados as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except ErrorRespaldos as exc:
        logger.exception("No se pudo solicitar el respaldo manual")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    registrar_evento(
        request,
        f"respaldo manual solicitado ({trabajo['id']})",
        id_usuario=usuario["id"],
    )
    return {"trabajo": trabajo}


@router.post(
    "/restaurar",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Restaurar el ultimo respaldo",
)
def restaurar_ultimo_respaldo(
    request: Request,
    datos: ConfirmacionPasswordRequest | None = None,
    usuario: dict[str, Any] = Depends(requiere_admin),
) -> dict[str, Any]:
    _confirmar_identidad(
        request,
        usuario,
        datos.password_confirmacion if datos else None,
        obligatorio=True,
        accion="restauracion_respaldo",
    )
    try:
        estado = respaldo_service.estado_general()
        if not estado["worker_disponible"]:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="El servicio de respaldos no esta disponible. Intente de nuevo en unos segundos.",
            )
        ultimo_archivo = estado["ultimo_archivo"]
        if ultimo_archivo is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Todavia no hay un respaldo disponible para restaurar.",
            )
        if any(
            trabajo.get("estado") in {"pendiente", "ejecutando"}
            for trabajo in respaldo_service.listar_trabajos()
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Espere a que termine el trabajo de respaldos actual antes de restaurar.",
            )
        trabajo = respaldo_service.crear_trabajo_restauracion(
            usuario["id"], ultimo_archivo["nombre"]
        )
    except RespaldosNoConfigurados as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except ErrorRespaldos as exc:
        logger.exception("No se pudo solicitar la restauracion del respaldo")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    registrar_evento(
        request,
        f"restauracion del respaldo solicitada ({trabajo['archivo']})",
        id_usuario=usuario["id"],
    )
    return {"trabajo": trabajo}


@router.get("/{id_trabajo}", summary="Consultar un trabajo de respaldo")
def consultar_trabajo(
    id_trabajo: str,
    _: dict[str, Any] = Depends(requiere_admin),
) -> dict[str, Any]:
    try:
        trabajo = respaldo_service.obtener_trabajo(id_trabajo)
    except ErrorRespaldos as exc:
        logger.exception("No se pudo consultar el trabajo de respaldo")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    if trabajo is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Trabajo de respaldo no encontrado.",
        )
    return {"trabajo": trabajo}
