"""Heuristicas PDF inferidas."""

from __future__ import annotations

from typing import Any


def productos_inferidos_pdf(paginas: list[Any], texto: str, semilla: str) -> tuple[list[dict[str, Any]], list[str]]:
    from app.services import etl_service
    return etl_service._productos_inferidos_pdf(paginas, texto, semilla)

