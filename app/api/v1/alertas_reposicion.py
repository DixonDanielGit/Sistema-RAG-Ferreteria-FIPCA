"""API de configuración y bandeja de sugerencias de reposición."""

from __future__ import annotations

from typing import Any

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Path,
    Query,
    Request,
    status,
)

from app.api.deps import requiere_admin
from app.core.logging import registrar_evento
from app.models import alertas_reposicion as alertas_model
from app.schemas.alertas_reposicion_schema import (
    ConfiguracionAlertasReposicion,
    ConfiguracionAlertasRespuesta,
    DepositoReposicion,
    ListaNotificacionesReposicion,
    MensajeReposicion,
)
from app.services import alertas_reposicion as alertas_service
from app.services.chat_dbisam import FuenteDBISAMNoDisponible

router = APIRouter(
    prefix="/alertas-reposicion",
    tags=["Alertas de reposición"],
)


@router.get(
    "/configuracion",
    response_model=ConfiguracionAlertasRespuesta,
)
def obtener_configuracion(
    _: dict[str, Any] = Depends(requiere_admin),
) -> dict[str, Any]:
    return alertas_model.obtener_configuracion()


@router.get("/depositos", response_model=list[DepositoReposicion])
def listar_depositos(
    _: dict[str, Any] = Depends(requiere_admin),
) -> list[dict[str, Any]]:
    try:
        return alertas_service.listar_depositos()
    except FuenteDBISAMNoDisponible as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.put(
    "/configuracion",
    response_model=ConfiguracionAlertasRespuesta,
)
def guardar_configuracion(
    datos: ConfiguracionAlertasReposicion,
    request: Request,
    usuario: dict[str, Any] = Depends(requiere_admin),
) -> dict[str, Any]:
    if datos.habilitada and datos.deposito_codigo is not None:
        try:
            depositos = alertas_service.listar_depositos()
        except FuenteDBISAMNoDisponible as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        if not any(
            deposito["codigo"] == datos.deposito_codigo
            for deposito in depositos
        ):
            raise HTTPException(
                status_code=422,
                detail="El depósito seleccionado no existe en la copia DBISAM.",
            )
    guardada = alertas_model.guardar_configuracion(
        datos.model_dump(), int(usuario["id"])
    )
    registrar_evento(
        request,
        "actualizó la configuración de alertas de reposición",
        id_usuario=usuario["id"],
        detalle={
            "periodo_ventas": datos.periodo_ventas,
            "dias_cobertura": datos.dias_cobertura,
            "frecuencia": datos.frecuencia,
            "deposito_codigo": datos.deposito_codigo,
            "habilitada": datos.habilitada,
        },
    )
    return guardada


@router.get(
    "/notificaciones",
    response_model=ListaNotificacionesReposicion,
)
def listar_notificaciones(
    limite: int = Query(default=50, ge=1, le=100),
    antes_de: int | None = Query(default=None, gt=0),
    usuario: dict[str, Any] = Depends(requiere_admin),
) -> dict[str, Any]:
    return alertas_model.listar(
        int(usuario["id"]), limite=limite, antes_de=antes_de
    )


@router.patch(
    "/notificaciones/leidas",
    response_model=MensajeReposicion,
    summary="Marcar las sugerencias como leídas",
)
def marcar_todas_leidas(
    usuario: dict[str, Any] = Depends(requiere_admin),
) -> MensajeReposicion:
    actualizadas = alertas_model.marcar_todas_leidas(int(usuario["id"]))
    return MensajeReposicion(
        mensaje="Sugerencias marcadas como leídas.",
        actualizadas=actualizadas,
    )


@router.delete(
    "/notificaciones/{id_notificacion}",
    response_model=MensajeReposicion,
)
def eliminar_notificacion(
    id_notificacion: int = Path(..., gt=0),
    usuario: dict[str, Any] = Depends(requiere_admin),
) -> MensajeReposicion:
    if not alertas_model.eliminar(int(usuario["id"]), id_notificacion):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Sugerencia no encontrada.",
        )
    return MensajeReposicion(
        mensaje="Sugerencia eliminada de su bandeja.",
        eliminadas=1,
    )
