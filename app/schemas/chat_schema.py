from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class CrearConversacion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    titulo: str = Field(default="Nueva conversacion", min_length=1, max_length=120)


class EliminarConversaciones(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ids: list[int] = Field(min_length=1, max_length=50)

    @field_validator("ids")
    @classmethod
    def ids_validos(cls, valores: list[int]) -> list[int]:
        if any(id_conversacion < 1 for id_conversacion in valores):
            raise ValueError("Los identificadores deben ser positivos")
        if len(set(valores)) != len(valores):
            raise ValueError("No se permiten identificadores repetidos")
        return valores


class EliminarMensajesSeleccionados(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ids: list[int] = Field(min_length=1, max_length=500)

    @field_validator("ids")
    @classmethod
    def ids_validos(cls, valores: list[int]) -> list[int]:
        if any(id_mensaje < 1 for id_mensaje in valores):
            raise ValueError("Los identificadores deben ser positivos")
        if len(set(valores)) != len(valores):
            raise ValueError("No se permiten identificadores repetidos")
        return valores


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


class ConsultaChat(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pregunta: str = Field(min_length=1, max_length=500)
    modo_administrativo: bool = False

    @field_validator("pregunta")
    @classmethod
    def pregunta_no_vacia(cls, valor: str) -> str:
        valor = " ".join(valor.split())
        if not valor:
            raise ValueError("La pregunta no puede estar vacia")
        return valor


class Mensaje(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id_mensaje: int
    rol: Literal["usuario", "asistente", "sistema"]
    contenido: str
    creado_en: datetime
    estadisticas_disponibles: bool = False
    exportacion_disponible: bool = False
    modo_administrativo: bool = False


class DetalleConversacion(Conversacion):
    mensajes: list[Mensaje]


class RespuestaConversaciones(BaseModel):
    model_config = ConfigDict(extra="ignore")

    conversaciones: list[Conversacion]


class RespuestaConsultaChat(BaseModel):
    model_config = ConfigDict(extra="ignore")

    intencion: str
    respuesta: str
    fuente: str
    estadisticas_disponibles: bool = False
    exportacion_disponible: bool = False
    mensajes: list[Mensaje]


class IndicadorEstadistico(BaseModel):
    model_config = ConfigDict(extra="forbid")

    etiqueta: str
    valor: str
    descripcion: str


class DetalleEstadistico(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nombre: str
    valor: str
    descripcion: str = ""


class PuntoGrafico(BaseModel):
    model_config = ConfigDict(extra="forbid")

    etiqueta: str
    valor: float
    valor_secundario: float | None = None
    acumulado: float | None = None


class GraficoEstadistico(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tipo: Literal["barras", "circular", "barras_apiladas", "pareto"]
    titulo: str
    descripcion: str
    valores: list[PuntoGrafico]


class RespuestaEstadisticas(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pregunta: str
    intencion: str
    titulo: str
    descripcion: str
    lectura: str
    corte: str
    fuente: str
    indicadores: list[IndicadorEstadistico]
    detalle_titulo: str
    detalles: list[DetalleEstadistico]
    grafico: GraficoEstadistico | None = None
