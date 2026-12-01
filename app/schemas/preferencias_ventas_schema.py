"""Esquema de preferencias personales para el módulo de ventas."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, model_validator


class PreferenciaPeriodoVentas(BaseModel):
    model_config = ConfigDict(extra="forbid")

    periodo: Literal["mes_actual", "personalizado"]
    desde: date | None = None
    hasta: date | None = None

    @model_validator(mode="after")
    def validar_periodo(self) -> "PreferenciaPeriodoVentas":
        if self.periodo == "mes_actual":
            if self.desde is not None or self.hasta is not None:
                raise ValueError(
                    "El período mes actual no debe incluir fechas personalizadas."
                )
        elif self.desde is None or self.hasta is None:
            raise ValueError(
                "El período personalizado requiere las fechas inicial y final."
            )
        return self
