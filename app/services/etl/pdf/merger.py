"""Combinacion y seleccion de estrategias PDF."""

from __future__ import annotations

from typing import Any


def unir_estrategias_pdf(resultados: list[Any]) -> tuple[list[dict[str, Any]], int, list[str]]:
    from app.services import etl_service
    return etl_service._unir_estrategias_pdf(resultados)
