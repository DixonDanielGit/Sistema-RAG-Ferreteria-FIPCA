"""Esquemas de la campana de notificaciones de seguridad."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class NotificacionLista(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id_notificacion: int
    tipo: str
    titulo: str
    resumen: str
    creada_en: datetime
    leida_en: datetime | None = None


class NotificacionDetalle(NotificacionLista):
    detalle: dict[str, Any]


class NotificacionesRespuesta(BaseModel):
    notificaciones: list[NotificacionLista]
    pendientes: int


class MensajeNotificaciones(BaseModel):
    mensaje: str
    actualizadas: int = 0
