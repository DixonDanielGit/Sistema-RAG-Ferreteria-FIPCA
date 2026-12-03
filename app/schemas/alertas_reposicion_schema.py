"""Esquemas de configuración y bandeja de alertas de reposición."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


PeriodoVentas = Literal["diario", "semanal", "mensual", "anual"]
FrecuenciaAlertas = Literal[
    "diaria_1", "diaria_2", "diaria_3", "semanal", "mensual"
]


class ConfiguracionAlertasReposicion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    periodo_ventas: PeriodoVentas = "mensual"
    dias_cobertura: int = Field(default=14, ge=1, le=365)
    frecuencia: FrecuenciaAlertas = "diaria_1"
    deposito_codigo: int | None = Field(default=None, ge=0)
    habilitada: bool = False

    @model_validator(mode="after")
    def validar_activacion(self) -> "ConfiguracionAlertasReposicion":
        if self.habilitada and self.deposito_codigo is None:
            raise ValueError(
                "Seleccione un depósito antes de activar las sugerencias."
            )
        return self


class ConfiguracionAlertasRespuesta(ConfiguracionAlertasReposicion):
    ultimo_slot_ejecutado: str | None = None


class DepositoReposicion(BaseModel):
    codigo: int
    descripcion: str


class NotificacionReposicion(BaseModel):
    id_notificacion: int
    titulo: str
    resumen: str
    detalle: dict[str, Any]
    creada_en: datetime
    leida_en: datetime | None = None


class ListaNotificacionesReposicion(BaseModel):
    notificaciones: list[NotificacionReposicion]
    pendientes: int = 0
    siguiente_cursor: int | None = None


class MensajeReposicion(BaseModel):
    mensaje: str
    eliminadas: int = 0
    actualizadas: int = 0
