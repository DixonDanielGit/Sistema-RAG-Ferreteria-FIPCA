from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.api.deps import usuario_actual
from app.core.logging import registrar_evento
from app.models import chat as chat_model
from app.schemas.chat_schema import (
    Conversacion,
    CrearConversacion,
    CrearMensaje,
    DetalleConversacion,
    Mensaje,
    RespuestaConversaciones,
)

router = APIRouter(prefix="/chat", tags=["Conversaciones"])


@router.get("/conversaciones", response_model=RespuestaConversaciones)
def listar_conversaciones(
    request: Request,
    usuario: dict[str, Any] = Depends(usuario_actual),
) -> RespuestaConversaciones:
    conversaciones = chat_model.listar(usuario["id"])
    registrar_evento(
        request,
        "consulto sus conversaciones del chat",
        id_usuario=usuario["id"],
        detalle={"cantidad": len(conversaciones)},
    )
    return RespuestaConversaciones(conversaciones=conversaciones)


@router.post(
    "/conversaciones",
    response_model=Conversacion,
    status_code=status.HTTP_201_CREATED,
)
def crear_conversacion(
    datos: CrearConversacion,
    request: Request,
    usuario: dict[str, Any] = Depends(usuario_actual),
) -> Conversacion:
    try:
        creada = chat_model.crear(usuario["id"], datos.titulo)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    registrar_evento(
        request,
        "creo una conversacion del chat",
        id_usuario=usuario["id"],
        detalle={"id_conversacion": creada["id_conversacion"]},
    )
    return Conversacion(**creada)


@router.get("/conversaciones/{id_conversacion}", response_model=DetalleConversacion)
def obtener_conversacion(
    id_conversacion: int,
    request: Request,
    usuario: dict[str, Any] = Depends(usuario_actual),
) -> DetalleConversacion:
    if id_conversacion < 1:
        raise HTTPException(status_code=400, detail="La conversacion no es valida")
    detalle = chat_model.obtener(usuario["id"], id_conversacion)
    if detalle is None:
        raise HTTPException(status_code=404, detail="Conversacion no encontrada")
    registrar_evento(
        request,
        "consulto una conversacion del chat",
        id_usuario=usuario["id"],
        detalle={"id_conversacion": id_conversacion},
    )
    return DetalleConversacion(**detalle)


@router.post(
    "/conversaciones/{id_conversacion}/mensajes",
    response_model=Mensaje,
)
def agregar_mensaje(
    id_conversacion: int,
    datos: CrearMensaje,
    request: Request,
    usuario: dict[str, Any] = Depends(usuario_actual),
) -> Mensaje:
    if id_conversacion < 1:
        raise HTTPException(status_code=400, detail="La conversacion no es valida")
    try:
        mensaje = chat_model.agregar_mensaje(
            usuario["id"], id_conversacion, datos.rol, datos.contenido
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if mensaje is None:
        raise HTTPException(status_code=404, detail="Conversacion no encontrada")
    registrar_evento(
        request,
        "agrego un mensaje a una conversacion",
        id_usuario=usuario["id"],
        detalle={"id_conversacion": id_conversacion, "rol": datos.rol},
    )
    return Mensaje(**mensaje)


@router.delete("/conversaciones/{id_conversacion}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_conversacion(
    id_conversacion: int,
    request: Request,
    usuario: dict[str, Any] = Depends(usuario_actual),
) -> None:
    if id_conversacion < 1:
        raise HTTPException(status_code=400, detail="La conversacion no es valida")
    if not chat_model.eliminar(usuario["id"], id_conversacion):
        raise HTTPException(status_code=404, detail="Conversacion no encontrada")
    registrar_evento(
        request,
        "elimino una conversacion del chat",
        id_usuario=usuario["id"],
        detalle={"id_conversacion": id_conversacion},
    )
