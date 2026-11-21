"""Heuristicas PDF de fichas y columnas etiquetadas."""

from __future__ import annotations

from typing import Any


def extraer_pdf_fichas(paginas: list[Any]) -> tuple[list[dict[str, Any]], int, list[str]]:
    from app.services import etl_service
    return etl_service._extraer_pdf_fichas(paginas)


def extraer_pdf_columnas(paginas: list[Any]) -> tuple[list[dict[str, Any]], int, list[str]]:
    from app.services import etl_service
    return etl_service._extraer_pdf_columnas(paginas)


def extraer_pdf_etiquetas(paginas: list[Any]) -> tuple[list[dict[str, Any]], int, list[str]]:
    from app.services import etl_service
    return etl_service._extraer_pdf_etiquetas(paginas)

