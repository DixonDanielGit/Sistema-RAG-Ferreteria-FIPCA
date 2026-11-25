from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class CrearConversacion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    titulo: str = Field(default="Nueva conversacion", min_length=1, max_length=120)


class Conversacion(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id_conversacion: int
    titulo: str
    creada_en: datetime
    actualizada_en: datetime


class CrearMensaje(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rol: Literal["usuario", "asistente", "sistema"]
    contenido: str = Field(min_length=1, max_length=5000)


class Mensaje(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id_mensaje: int
    rol: Literal["usuario", "asistente", "sistema"]
    contenido: str
    creado_en: datetime


class DetalleConversacion(Conversacion):
    mensajes: list[Mensaje]


class RespuestaConversaciones(BaseModel):
    model_config = ConfigDict(extra="ignore")

    conversaciones: list[Conversacion]
