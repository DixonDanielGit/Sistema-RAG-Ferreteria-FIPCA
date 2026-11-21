"""Despacho PDF durante la migracion de las heuristicas."""

from __future__ import annotations

from typing import Any


def extraer_pdf(contenido: bytes) -> tuple[list[dict[str, Any]], int, list[str]]:
    from app.services import etl_service
    return etl_service._extraer_pdf(contenido)
