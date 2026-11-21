"""Selecciona el lector segun la extension del catalogo."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.services.etl.errors import ErrorIngesta
from app.services.etl.parsers.docx import extraer_docx
from app.services.etl.parsers.txt import extraer_txt
from app.services.etl.parsers.xlsx import extraer_xlsx
from app.services.etl.parsers.pdf import extraer_pdf


def extraer_por_formato(
    nombre: str,
    contenido: bytes,
    *,
    selecciones_precio: dict[int, int] | None = None,
    paginas_docx: int | None = None,
    extraer_pdf: Any = None,
) -> tuple[list[dict[str, Any]], int, list[str]]:
    extension = Path(nombre).suffix.lower()
    if extension == ".xlsx":
        return extraer_xlsx(contenido, selecciones_precio)
    if extension == ".docx":
        return extraer_docx(contenido, paginas_docx)
    if extension == ".txt":
        return extraer_txt(contenido)
    if extension == ".pdf":
        lector = extraer_pdf if extraer_pdf is not None else globals()["extraer_pdf"]
        return lector(contenido)
    raise ErrorIngesta("Formato no permitido; use PDF, XLSX, DOCX o TXT")
