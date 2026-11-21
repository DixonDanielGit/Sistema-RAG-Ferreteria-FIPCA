"""Componentes internos de extraccion e ingesta de catalogos."""

from app.services.etl.errors import (
    ArchivoSinFilasValidas,
    CabeceraIngestaAusente,
    ErrorIngesta,
    SeleccionPrecioRequerida,
)
from app.services.etl.dispatcher import extraer_por_formato
from app.services.etl.parsers.base import extraer_filas
from app.services.etl.parsers.txt import extraer_txt
from app.services.etl.parsers.xlsx import extraer_xlsx
from app.services.etl.parsers.docx import extraer_docx, contar_paginas_docx
from app.services.etl.parsers.pdf import extraer_pdf
from app.services.etl import service
from app.services.etl import persistence
from app.services.etl.pdf import cards, inferred, labeled, merger, tables, total_tools

__all__ = [
    "ArchivoSinFilasValidas",
    "CabeceraIngestaAusente",
    "ErrorIngesta",
    "SeleccionPrecioRequerida",
    "extraer_por_formato",
    "extraer_filas",
    "extraer_txt",
    "extraer_xlsx",
    "extraer_docx",
    "contar_paginas_docx",
    "extraer_pdf",
    "service",
    "persistence",
    "cards",
    "inferred",
    "labeled",
    "merger",
    "tables",
    "total_tools",
]
