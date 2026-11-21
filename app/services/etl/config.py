"""Limites y constantes compartidas del proceso ETL."""

from __future__ import annotations

import os


def limite_positivo(nombre: str, defecto: int) -> int:
    valor = os.getenv(nombre, "").strip()
    if not valor:
        return defecto
    try:
        numero = int(valor)
    except ValueError:
        return defecto
    return numero if numero > 0 else defecto


EXTENSIONES_PERMITIDAS = frozenset({".pdf", ".xlsx", ".docx", ".txt"})
MAX_ARCHIVO_MB = 100
MAX_ARCHIVO_BYTES = MAX_ARCHIVO_MB * 1024 * 1024

MAX_ARCHIVOS_INGESTA = limite_positivo("ETL_MAX_ARCHIVOS", 50)
MAX_FILAS_ARCHIVO = limite_positivo("ETL_MAX_FILAS_ARCHIVO", 20_000)
MAX_LINEAS_TEXTO_ARCHIVO = limite_positivo("ETL_MAX_LINEAS_TEXTO", 1_000_000)
MAX_PAGINAS_PDF = limite_positivo("ETL_MAX_PAGINAS_PDF", 500)
MAX_PAGINAS_DOCX = limite_positivo("ETL_MAX_PAGINAS_DOCX", 500)
TIEMPO_MAXIMO_PAGINACION_DOCX_SEGUNDOS = 120

MAX_ENTRADAS_ZIP = 500
MAX_DESCOMPRIMIDO_ZIP = 100 * 1024 * 1024
MAX_RAZON_COMPRESION = 100
MAX_DETALLE = 4000
MAX_ERRORES_DETALLE = 20

TXT_COLUMNAS_POSICIONALES = (
    "codigo",
    "nombre",
    "precio",
    "descripcion",
    "marca",
)

CAMPOS_PRODUCTO_EXTRAIBLE = (
    "codigo",
    "nombre",
    "marca",
    "precio",
    "descuentos",
    "descripcion",
    "descuento_oferta",
    "cantidad_disponible_proveedor",
    "politica_ventas",
    "proveedor",
    "telefono",
    "correo",
    "moneda",
    "iva_oferta",
    "iva_incluido",
)
