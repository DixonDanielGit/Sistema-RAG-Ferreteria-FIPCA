"""Heuristica PDF especifica de TOTAL TOOLS."""

from __future__ import annotations

from typing import Any


def extraer_pdf_total_tools(paginas: list[Any]) -> tuple[list[dict[str, Any]], int, list[str]]:
    from app.services import etl_service
    return etl_service._extraer_pdf_total_tools(paginas)

