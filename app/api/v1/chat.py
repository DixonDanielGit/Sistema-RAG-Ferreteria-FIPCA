from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from app.api.deps import (
    puede_acceder_administrativa,
    requiere_permiso,
    usuario_actual,
)
from app.core.logging import registrar_evento
from app.models import chat as chat_model
from app.services import chat_dbisam, chat_exportaciones
from app.schemas.chat_schema import (
    ConsultaChat,
    Conversacion,
    CrearConversacion,
    CrearMensaje,
    DetalleConversacion,
    EliminarConversaciones,
    EliminarMensajesSeleccionados,
    Mensaje,
    RespuestaConversaciones,
    RespuestaConsultaChat,
)

router = APIRouter(prefix="/chat", tags=["Conversaciones"])
PERMISO_CHAT = "chat:consultar"


def _validar_consulta_administrativa(
    datos: ConsultaChat,
    usuario: dict[str, Any],
    *,
    descarga: bool = False,
) -> bool:
    es_pregunta_administrativa = chat_dbisam.es_pregunta_administrativa(
        datos.pregunta
    )
    if not (datos.modo_administrativo or es_pregunta_administrativa):
        return False
    if not puede_acceder_administrativa(usuario):
        detalle = (
            "No tiene permiso para descargar el reporte Administrativo"
            if descarga
            else "No tiene permiso para consultar la sección Administrativa"
        )
        raise HTTPException(status_code=403, detail=detalle)
    return es_pregunta_administrativa


@router.post("/exportaciones/xlsx")
def descargar_exportacion_excel(
    datos: ConsultaChat,
    request: Request,
    usuario: dict[str, Any] = Depends(requiere_permiso(PERMISO_CHAT)),
) -> Response:
    es_pregunta_administrativa = _validar_consulta_administrativa(
        datos, usuario, descarga=True
    )
    if es_pregunta_administrativa and not datos.modo_administrativo:
        raise HTTPException(
            status_code=422,
            detail=(
                "Activa el Modo Administrativo para descargar este informe."
            ),
        )
    try:
        archivo = chat_exportaciones.generar_excel(
            datos.pregunta,
            modo_administrativo=datos.modo_administrativo,
        )
    except chat_dbisam.FuenteDBISAMNoDisponible as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except chat_dbisam.auditoria_cambiaria.TasaCambioNoDisponible as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if archivo.filas < 1:
        raise HTTPException(
            status_code=422,
            detail="No hay datos para generar el archivo Excel.",
        )
    registrar_evento(
        request,
        "descargo un informe Excel desde el chat",
        id_usuario=usuario["id"],
        detalle={
            "intencion": archivo.intencion,
            "filas": archivo.filas,
            "modo_administrativo": (
                archivo.intencion
                in {
                    chat_dbisam.INTENT_AUDITORIA_CAMBIARIA,
                    chat_dbisam.INTENT_EXPORTACION_ADMIN_VENTAS_AYER,
                    chat_dbisam.INTENT_EXPORTACION_ADMIN_VENTAS_PERIODO,
                    chat_dbisam.INTENT_RECARGO_ADMINISTRATIVO,
                    chat_dbisam.INTENT_DESCUENTO_ADMINISTRATIVO,
                }
            ),
        },
    )
    return Response(
        content=archivo.contenido,
        media_type=chat_exportaciones.TIPO_XLSX,
        headers={
            "Content-Disposition": (
                f'attachment; filename="{archivo.nombre}"'
            )
        },
    )


@router.get("/conversaciones", response_model=RespuestaConversaciones)
def listar_conversaciones(
    request: Request,
    usuario: dict[str, Any] = Depends(requiere_permiso(PERMISO_CHAT)),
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
    usuario: dict[str, Any] = Depends(requiere_permiso(PERMISO_CHAT)),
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
    usuario: dict[str, Any] = Depends(requiere_permiso(PERMISO_CHAT)),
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
    usuario: dict[str, Any] = Depends(requiere_permiso(PERMISO_CHAT)),
) -> DetalleConversacion:
    if id_conversacion < 1:
        raise HTTPException(status_code=400, detail="La conversacion no es valida")
    detalle = chat_model.obtener(usuario["id"], id_conversacion)
    if detalle is None:
        raise HTTPException(status_code=404, detail="Conversacion no encontrada")
    pregunta_restringida = False
    mensajes_restringidos = []
    pregunta_asociada = None
    for mensaje in detalle["mensajes"]:
        if mensaje["rol"] == "usuario":
            pregunta_asociada = mensaje["contenido"]
        elif mensaje["rol"] == "asistente":
            if mensaje.get("modo_administrativo") or chat_dbisam.es_pregunta_administrativa(
                pregunta_asociada or ""
            ):
                pregunta_restringida = True
                mensajes_restringidos.append(mensaje)
            pregunta_asociada = None
    if pregunta_restringida and not puede_acceder_administrativa(usuario):
        for mensaje in mensajes_restringidos:
            mensaje["exportacion_disponible"] = False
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
    usuario: dict[str, Any] = Depends(requiere_permiso(PERMISO_CHAT)),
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


@router.delete(
    "/conversaciones/{id_conversacion}/mensajes/seleccionados",
    status_code=status.HTTP_204_NO_CONTENT,
)
def eliminar_mensajes_seleccionados(
    id_conversacion: int,
    datos: EliminarMensajesSeleccionados,
    request: Request,
    usuario: dict[str, Any] = Depends(requiere_permiso(PERMISO_CHAT)),
) -> None:
    if id_conversacion < 1:
        raise HTTPException(status_code=400, detail="La conversacion no es valida")
    try:
        eliminados = chat_model.eliminar_mensajes_seleccionados(
            usuario["id"], id_conversacion, datos.ids
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if eliminados is None:
        raise HTTPException(
            status_code=404,
            detail="No se encontraron todos los mensajes seleccionados",
        )
    registrar_evento(
        request,
        "elimino mensajes seleccionados de una conversacion del chat",
        id_usuario=usuario["id"],
        detalle={"id_conversacion": id_conversacion, "cantidad": len(eliminados)},
    )


@router.delete(
    "/conversaciones/{id_conversacion}/mensajes/{id_mensaje}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def eliminar_mensaje(
    id_conversacion: int,
    id_mensaje: int,
    request: Request,
    usuario: dict[str, Any] = Depends(requiere_permiso(PERMISO_CHAT)),
) -> None:
    if id_conversacion < 1 or id_mensaje < 1:
        raise HTTPException(status_code=400, detail="El mensaje no es valido")
    try:
        eliminado = chat_model.eliminar_mensaje(
            usuario["id"], id_conversacion, id_mensaje
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if eliminado is None:
        raise HTTPException(status_code=404, detail="Mensaje no encontrado")
    registrar_evento(
        request,
        "elimino un mensaje de una conversacion del chat",
        id_usuario=usuario["id"],
        detalle={
            "id_conversacion": id_conversacion,
            "id_mensaje": eliminado["id_mensaje"],
            "rol": eliminado["rol"],
        },
    )


@router.delete(
    "/conversaciones/{id_conversacion}/mensajes",
    status_code=status.HTTP_204_NO_CONTENT,
)
def vaciar_mensajes_conversacion(
    id_conversacion: int,
    request: Request,
    usuario: dict[str, Any] = Depends(requiere_permiso(PERMISO_CHAT)),
) -> None:
    if id_conversacion < 1:
        raise HTTPException(status_code=400, detail="La conversacion no es valida")
    try:
        cantidad = chat_model.vaciar_mensajes(usuario["id"], id_conversacion)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if cantidad is None:
        raise HTTPException(status_code=404, detail="Conversacion no encontrada")
    registrar_evento(
        request,
        "vacio los mensajes de una conversacion del chat",
        id_usuario=usuario["id"],
        detalle={"id_conversacion": id_conversacion, "cantidad": cantidad},
    )


@router.post(
    "/conversaciones/{id_conversacion}/consultar",
    response_model=RespuestaConsultaChat,
)
def consultar_chat(
    id_conversacion: int,
    datos: ConsultaChat,
    request: Request,
    usuario: dict[str, Any] = Depends(requiere_permiso(PERMISO_CHAT)),
) -> RespuestaConsultaChat:
    if id_conversacion < 1:
        raise HTTPException(status_code=400, detail="La conversacion no es valida")

    detalle_conversacion = chat_model.obtener(usuario["id"], id_conversacion)
    if detalle_conversacion is None:
        raise HTTPException(status_code=404, detail="Conversacion no encontrada")
    es_pregunta_administrativa = _validar_consulta_administrativa(
        datos, usuario
    )
    try:
        if datos.modo_administrativo:
            resultado = chat_dbisam.responder_ventas_administrativas(
                datos.pregunta
            )
        elif es_pregunta_administrativa:
            resultado = (
                chat_dbisam.respuesta_modo_administrativo_requerido()
            )
        else:
            mensajes_previos = detalle_conversacion.get("mensajes")
            if mensajes_previos:
                historial_estandar = [
                    mensaje
                    for mensaje in mensajes_previos
                    if not mensaje.get("modo_administrativo", False)
                ]
                resultado = chat_dbisam.responder(
                    datos.pregunta, historial=historial_estandar
                )
            else:
                resultado = chat_dbisam.responder(datos.pregunta)
    except chat_dbisam.FuenteDBISAMNoDisponible as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except chat_dbisam.auditoria_cambiaria.TasaCambioNoDisponible as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    es_modo_administrativo = (
        datos.modo_administrativo
        or resultado["intencion"]
        in {
            chat_dbisam.INTENT_EXPORTACION_ADMIN_VENTAS_AYER,
            chat_dbisam.INTENT_EXPORTACION_ADMIN_VENTAS_PERIODO,
            "ventas_periodo_administrativa_invalido",
            "ventas_periodo_administrativa_no_reconocido",
            chat_dbisam.INTENT_TASAS_ADMINISTRATIVAS,
            chat_dbisam.INTENT_RECARGO_ADMINISTRATIVO,
            chat_dbisam.INTENT_DESCUENTO_ADMINISTRATIVO,
            f"{chat_dbisam.INTENT_AUDITORIA_CAMBIARIA}_invalida",
            chat_dbisam.INTENT_AUDITORIA_CAMBIARIA,
        }
    )
    try:
        mensajes = chat_model.guardar_interaccion(
            usuario["id"],
            id_conversacion,
            datos.pregunta,
            resultado["respuesta"],
            exportacion_disponible=bool(
                resultado.get("exportacion_disponible", False)
            ),
            modo_administrativo=es_modo_administrativo,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if mensajes is None:
        raise HTTPException(status_code=404, detail="Conversacion no encontrada")
    exportacion_disponible = bool(resultado.get("exportacion_disponible", False))
    for mensaje in mensajes:
        if mensaje["rol"] == "asistente":
            mensaje["estadisticas_disponibles"] = False
            mensaje["exportacion_disponible"] = exportacion_disponible
            mensaje["modo_administrativo"] = es_modo_administrativo
        elif es_modo_administrativo:
            mensaje["modo_administrativo"] = True
    registrar_evento(
        request,
        f'Se le preguntó al chatbot "{datos.pregunta}"',
        id_usuario=usuario["id"],
        detalle={
            "id_conversacion": id_conversacion,
            "intencion": resultado["intencion"],
            "fuente": resultado["fuente"],
            "modo_administrativo": es_modo_administrativo,
        },
    )
    return RespuestaConsultaChat(**resultado, mensajes=mensajes)


@router.delete("/conversaciones/{id_conversacion}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_conversacion(
    id_conversacion: int,
    request: Request,
    usuario: dict[str, Any] = Depends(requiere_permiso(PERMISO_CHAT)),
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
