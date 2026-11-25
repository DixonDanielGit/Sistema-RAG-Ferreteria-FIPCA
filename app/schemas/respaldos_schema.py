"""Modelos para la programacion de respaldos."""

from pydantic import BaseModel, ConfigDict, Field


class ProgramacionRespaldo(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    automaticos_activos: bool = True
    dia_semana: int = Field(default=0, ge=0, le=6)
    hora: str = Field(default="02:00", pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
