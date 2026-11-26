from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from app.api.deps import usuario_actual
from app.core.logging import registrar_evento
from app.models import chat as chat_model
from app.services import chat_dbisam, chat_estadisticas
from app.schemas.chat_schema import (
    ConsultaChat,
    Conversacion,
    CrearConversacion,
    CrearMensaje,
    DetalleConversacion,
    EliminarConversaciones,
    RespuestaEstadisticas,
    Mensaje,
    RespuestaConversaciones,
    RespuestaConsultaChat,
)

router = APIRouter(prefix="/chat", tags=["Conversaciones"])


@router.post(
    "/estadisticas",
    response_model=RespuestaEstadisticas,
)
def generar_estadisticas(
    datos: ConsultaChat,
    request: Request,
    usuario: dict[str, Any] = Depends(usuario_actual),
) -> RespuestaEstadisticas:
    try:
        informe = chat_estadisticas.generar_estadisticas(datos.pregunta)
    except chat_dbisam.FuenteDBISAMNoDisponible as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    registrar_evento(
        request,
        "genero estadisticas de una respuesta del chat",
        id_usuario=usuario["id"],
        detalle={"intencion": informe["intencion"]},
    )
    return RespuestaEstadisticas(**informe)


@router.post("/estadisticas/pdf")
def descargar_estadisticas_pdf(
    datos: ConsultaChat,
    request: Request,
    usuario: dict[str, Any] = Depends(usuario_actual),
) -> Response:
    try:
        informe = chat_estadisticas.generar_estadisticas(datos.pregunta)
        contenido = chat_estadisticas.generar_pdf(informe)
    except chat_dbisam.FuenteDBISAMNoDisponible as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    registrar_evento(
        request,
        "descargo estadisticas PDF del chat",
        id_usuario=usuario["id"],
        detalle={"intencion": informe["intencion"]},
    )
    return Response(
        content=contenido,
        media_type="application/pdf",
        headers={
            "Content-Disposition": 'attachment; filename="estadisticas-chat.pdf"'
        },
    )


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


@router.delete("/conversaciones", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_conversaciones(
    datos: EliminarConversaciones,
    request: Request,
    usuario: dict[str, Any] = Depends(usuario_actual),
) -> None:
    try:
        eliminadas = chat_model.eliminar_varias(usuario["id"], datos.ids)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if eliminadas is None:
        raise HTTPException(
            status_code=404,
            detail="No se encontraron todas las conversaciones seleccionadas",
        )
    registrar_evento(
        request,
        "elimino varias conversaciones del chat",
        id_usuario=usuario["id"],
        detalle={"cantidad": len(eliminadas)},
    )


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
    pregunta_pendiente = None
    for mensaje in detalle["mensajes"]:
        if mensaje["rol"] == "usuario":
            pregunta_pendiente = mensaje["contenido"]
        elif mensaje["rol"] == "asistente":
            try:
                mensaje["estadisticas_disponibles"] = (
                    chat_dbisam.estadisticas_disponibles(
                        pregunta_pendiente or ""
                    )
                )
            except chat_dbisam.FuenteDBISAMNoDisponible:
                mensaje["estadisticas_disponibles"] = False
            pregunta_pendiente = None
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


@router.post(
    "/conversaciones/{id_conversacion}/consultar",
    response_model=RespuestaConsultaChat,
)
def consultar_chat(
    id_conversacion: int,
    datos: ConsultaChat,
    request: Request,
    usuario: dict[str, Any] = Depends(usuario_actual),
) -> RespuestaConsultaChat:
    if id_conversacion < 1:
        raise HTTPException(status_code=400, detail="La conversacion no es valida")

    if chat_model.obtener(usuario["id"], id_conversacion) is None:
        raise HTTPException(status_code=404, detail="Conversacion no encontrada")
    try:
        resultado = chat_dbisam.responder(datos.pregunta)
    except chat_dbisam.FuenteDBISAMNoDisponible as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    try:
        mensajes = chat_model.guardar_interaccion(
            usuario["id"],
            id_conversacion,
            datos.pregunta,
            resultado["respuesta"],
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if mensajes is None:
        raise HTTPException(status_code=404, detail="Conversacion no encontrada")
    estadisticas_disponibles = bool(
        resultado.get("estadisticas_disponibles", False)
    )
    for mensaje in mensajes:
        if mensaje["rol"] == "asistente":
            mensaje["estadisticas_disponibles"] = estadisticas_disponibles

    registrar_evento(
        request,
        "consulto el chat con la copia DBISAM",
        id_usuario=usuario["id"],
        detalle={
            "id_conversacion": id_conversacion,
            "intencion": resultado["intencion"],
            "fuente": resultado["fuente"],
        },
    )
    return RespuestaConsultaChat(**resultado, mensajes=mensajes)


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
