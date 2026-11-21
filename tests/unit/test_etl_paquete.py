"""Compatibilidad de imports del paquete ETL desacoplado."""

from app.services import etl_service
from app.services.etl import (
    ArchivoSinFilasValidas,
    CabeceraIngestaAusente,
    ErrorIngesta,
    SeleccionPrecioRequerida,
    extraer_filas,
)
from app.services.etl.parsers import txt, xlsx, docx
from app.services.etl.pdf.layout import cargar_pdf_en_paginas


def test_paquete_reexporta_excepciones_y_lectores():
    assert issubclass(ArchivoSinFilasValidas, etl_service.ErrorIngesta)
    assert issubclass(CabeceraIngestaAusente, etl_service.ErrorIngesta)
    assert issubclass(ErrorIngesta, etl_service.ErrorIngesta)
    assert issubclass(SeleccionPrecioRequerida, etl_service.ErrorIngesta)
    assert callable(extraer_filas)
    assert callable(txt.extraer_txt)
    assert callable(xlsx.extraer_xlsx)
    assert callable(docx.extraer_docx)
    assert callable(cargar_pdf_en_paginas)
