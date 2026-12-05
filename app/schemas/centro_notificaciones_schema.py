"""Contratos del centro unificado de notificaciones."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

OrigenNotificacion = Literal["seguridad", "reposicion"]
VistaNotificaciones = Literal["bandeja", "pospuestas", "completadas"]


class NotificacionCentro(BaseModel):
    model_config = ConfigDict(extra="forbid")

    origen: OrigenNotificacion
    tipo: str
    id_notificacion: int
    titulo: str
    resumen: str
    detalle: dict[str, Any]
    creada_en: datetime
    leida_en: datetime | None
    completada_en: datetime | None
    pospuesta_hasta: datetime | None


class TotalesCentro(BaseModel):
    bandeja: int
    pospuestas: int
    completadas: int


class CentroNotificacionesRespuesta(BaseModel):
    notificaciones: list[NotificacionCentro]
    totales: TotalesCentro
    siguiente_desplazamiento: int | None


class ReferenciaNotificacion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    origen: OrigenNotificacion
    id_notificacion: int = Field(gt=0)


class CambioLoteNotificaciones(BaseModel):
    model_config = ConfigDict(extra="forbid")

    notificaciones: list[ReferenciaNotificacion] = Field(
        min_length=1,
        max_length=5100,
    )


class MensajeCentroNotificaciones(BaseModel):
    mensaje: str
    actualizadas: int = 0
