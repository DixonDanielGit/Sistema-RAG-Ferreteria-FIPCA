"""Agrupador de rutas de la version 1 de la API."""

from fastapi import APIRouter

from app.api.v1 import (
    alertas_reposicion,
    auth,
    bitacora,
    chat,
    estadisticas_ventas,
    historial_busquedas,
    inventario,
    notificaciones,
    preferencias,
    respaldos,
    sincronizacion,
)

api_router = APIRouter(prefix="/api/v1")

api_router.include_router(auth.router)
api_router.include_router(alertas_reposicion.router)
api_router.include_router(bitacora.router)
api_router.include_router(chat.router)
api_router.include_router(estadisticas_ventas.router)
api_router.include_router(historial_busquedas.router)
api_router.include_router(inventario.router)
api_router.include_router(notificaciones.router)
api_router.include_router(preferencias.router)
api_router.include_router(respaldos.router)
api_router.include_router(sincronizacion.router)

# Se incorporan a medida que se implementan en las semanas siguientes:
#   CRUD de inventario y busqueda -> Semanas 4-7
