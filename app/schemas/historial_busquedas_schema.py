"""Esquemas del visor central del historial de busquedas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class EventoHistorialGlobal(BaseModel):
    """Busqueda realizada por una cuenta, vista por un usuario autorizado."""

    model_config = ConfigDict(extra="ignore")

    id_evento: int
    id_usuario: int
    usuario: str
    rol: str
    consulta: str
    consultada_en: datetime


class RespuestaHistorialGlobal(BaseModel):
    """Pagina de eventos y catalogo de roles presentes en el historial."""

    model_config = ConfigDict(extra="ignore")

    total: int
    pagina: int
    limite: int
    eventos: list[EventoHistorialGlobal]
    roles: list[str]
