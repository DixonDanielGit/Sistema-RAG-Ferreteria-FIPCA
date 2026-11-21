"""Centro de notificaciones de seguridad para administradores activos."""

from __future__ import annotations

import asyncio
import time
from urllib.parse import urlsplit
from typing import Any

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from starlette.concurrency import run_in_threadpool

from app.api.deps import requiere_admin, usuario_de_token
from app.config import get_settings
from app.models import notificaciones as notificaciones_model
from app.schemas.notificaciones_schema import (
    MensajeNotificaciones,
    NotificacionDetalle,
    NotificacionesRespuesta,
)
from app.services.notificaciones_realtime import gestor_notificaciones

router = APIRouter(prefix="/notificaciones", tags=["Notificaciones"])
INTERVALO_REVALIDACION_SEGUNDOS = 30


@router.get(
    "",
    response_model=NotificacionesRespuesta,
    summary="Listar notificaciones de seguridad",
)
def listar(
    limite: int = Query(default=10, ge=1, le=50),
    usuario: dict[str, Any] = Depends(requiere_admin),
) -> dict[str, Any]:
    return notificaciones_model.listar(usuario["id"], limite=limite)


@router.get(
    "/{id_notificacion}",
    response_model=NotificacionDetalle,
    summary="Consultar el detalle de una notificacion",
)
def consultar_detalle(
    id_notificacion: int,
    usuario: dict[str, Any] = Depends(requiere_admin),
) -> dict[str, Any]:
    notificacion = notificaciones_model.detalle(usuario["id"], id_notificacion)
    if notificacion is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notificacion no encontrada",
        )
    return notificacion


@router.patch(
    "/leidas",
    response_model=MensajeNotificaciones,
    summary="Marcar todas las notificaciones como leidas",
)
def marcar_todas_leidas(
    usuario: dict[str, Any] = Depends(requiere_admin),
) -> MensajeNotificaciones:
    actualizadas = notificaciones_model.marcar_todas_leidas(usuario["id"])
    return MensajeNotificaciones(
        mensaje="Notificaciones marcadas como leidas",
        actualizadas=actualizadas,
    )


@router.patch(
    "/{id_notificacion}/leida",
    response_model=MensajeNotificaciones,
    summary="Marcar una notificacion como leida",
)
def marcar_leida(
    id_notificacion: int,
    usuario: dict[str, Any] = Depends(requiere_admin),
) -> MensajeNotificaciones:
    if not notificaciones_model.marcar_leida(usuario["id"], id_notificacion):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notificacion no encontrada",
        )
    return MensajeNotificaciones(
        mensaje="Notificacion marcada como leida",
        actualizadas=1,
    )


def _normalizar_origen(url: str) -> str | None:
    partes = urlsplit(url)
    if partes.scheme not in {"http", "https"} or not partes.netloc:
        return None
    return f"{partes.scheme.lower()}://{partes.netloc.lower()}"


def _origen_permitido(websocket: WebSocket) -> bool:
    origen = _normalizar_origen(websocket.headers.get("origin", ""))
    if origen is None:
        return False

    config = get_settings()
    permitidos = {
        normalizado
        for normalizado in (
            _normalizar_origen(config.url_base),
            *(_normalizar_origen(item) for item in config.cors_origenes),
        )
        if normalizado is not None
    }
    return origen in permitidos


async def _revalidar_socket(websocket: WebSocket, token: str) -> bool:
    try:
        usuario = await run_in_threadpool(usuario_de_token, token)
    except HTTPException:
        await websocket.close(code=4401)
        return False
    if usuario.get("rol") != "admin":
        await websocket.close(code=4403)
        return False
    return True


async def _enviar_avisos(
    websocket: WebSocket,
    cola: asyncio.Queue[dict[str, str | int]],
) -> None:
    while True:
        await websocket.send_json(await cola.get())


@router.websocket("/ws")
async def websocket_notificaciones(websocket: WebSocket) -> None:
    """Entrega solo IDs; el contenido siempre se obtiene por la API REST."""
    if not _origen_permitido(websocket):
        await websocket.close(code=1008)
        return

    token = websocket.cookies.get(get_settings().cookie_nombre)
    if not token:
        await websocket.close(code=4401)
        return

    try:
        usuario = await run_in_threadpool(usuario_de_token, token)
    except HTTPException:
        await websocket.close(code=4401)
        return
    if usuario.get("rol") != "admin":
        await websocket.close(code=4403)
        return

    await websocket.accept()
    id_usuario = int(usuario["id"])
    cola = gestor_notificaciones.suscribir(
        id_usuario, asyncio.get_running_loop()
    )
    ultima_revalidacion = time.monotonic()
    emisor = asyncio.create_task(_enviar_avisos(websocket, cola))

    try:
        while True:
            try:
                mensaje = await asyncio.wait_for(
                    websocket.receive_text(),
                    timeout=INTERVALO_REVALIDACION_SEGUNDOS,
                )
            except asyncio.TimeoutError:
                if not await _revalidar_socket(websocket, token):
                    return
                ultima_revalidacion = time.monotonic()
                continue

            if mensaje != "ping":
                await websocket.close(code=1008)
                return
            if (
                time.monotonic() - ultima_revalidacion
                >= INTERVALO_REVALIDACION_SEGUNDOS
            ):
                if not await _revalidar_socket(websocket, token):
                    return
                ultima_revalidacion = time.monotonic()
    except WebSocketDisconnect:
        pass
    finally:
        emisor.cancel()
        await asyncio.gather(emisor, return_exceptions=True)
        gestor_notificaciones.cancelar_suscripcion(id_usuario, cola)
