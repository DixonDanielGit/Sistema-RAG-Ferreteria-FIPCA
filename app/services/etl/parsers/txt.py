"""Lectura de catalogos TXT."""

from __future__ import annotations

from typing import Any

from app.services.etl.domain import clave
from app.services.etl.errors import ErrorIngesta
from app.services.etl.parsers.base import (
    es_fila_de_cabecera,
    extraer_filas,
    filas_delimitadas,
    mapear_cabecera,
    separador,
)


def extraer_txt(contenido: bytes) -> tuple[list[dict[str, Any]], int, list[str]]:
    try:
        valor = contenido.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ErrorIngesta("El archivo TXT debe estar codificado en UTF-8") from exc
    filas = filas_delimitadas(valor)
    primera_linea = valor.partition("\n")[0]
    tiene_separador_no_ambiguo = bool(separador(primera_linea))
    tiene_cabecera = any(mapear_cabecera(fila) for fila in filas[:100])
    if not tiene_cabecera and not tiene_separador_no_ambiguo and "," in valor:
        raise ErrorIngesta("El TXT posicional debe separar columnas con punto y coma, barra vertical o tabulador")
    return extraer_filas(filas, permitir_posicional=True)
