"""Esquemas de la preferencia del tour global de bienvenida."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class PreferenciaTourGlobal(BaseModel):
    """Cuerpo del PUT: marcar como visto o reiniciar el recorrido."""

    model_config = ConfigDict(extra="forbid")

    visto: bool


class EstadoTourGlobal(BaseModel):
    """Estado devuelto al cliente para decidir si debe abrir el tour."""

    model_config = ConfigDict(extra="forbid")

    pendiente: bool
    version: int
    visto_en: datetime | None = None
