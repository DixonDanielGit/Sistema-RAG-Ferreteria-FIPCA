"""Esquemas de respuesta del módulo de estadísticas de ventas."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ResumenVentas(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total_neto: float = Field(allow_inf_nan=False)
    ventas_validas: int = Field(ge=0)
    unidades_netas: float = Field(allow_inf_nan=False)
    promedio_neto: float = Field(allow_inf_nan=False)
    productos_sin_ventas: int = Field(ge=0)


class PuntoTendenciaVentas(BaseModel):
    model_config = ConfigDict(extra="forbid")

    periodo: str
    total_neto: float = Field(allow_inf_nan=False)
    unidades_netas: float = Field(allow_inf_nan=False)


class ProductoRankingVentas(BaseModel):
    model_config = ConfigDict(extra="forbid")

    codigo: str
    nombre: str
    unidades_netas: float = Field(gt=0, allow_inf_nan=False)


class EstadoSnapshotDBISAM(BaseModel):
    model_config = ConfigDict(extra="forbid")

    estado: Literal["disponible", "desactualizada", "no_disponible"]
    fecha_actualizacion: str | None
    antiguedad_segundos: int | None = Field(ge=0)


class RespuestaEstadisticasVentas(BaseModel):
    model_config = ConfigDict(extra="forbid")

    desde: date
    hasta: date
    agrupacion: Literal["dia", "semana", "mes"]
    resumen: ResumenVentas
    tendencia: list[PuntoTendenciaVentas]
    mas_vendidos: list[ProductoRankingVentas]
    menos_vendidos: list[ProductoRankingVentas]
    fuente: str
    snapshot: EstadoSnapshotDBISAM
    nota: str
