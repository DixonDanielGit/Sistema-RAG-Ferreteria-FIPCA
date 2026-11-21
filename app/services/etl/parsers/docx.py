"""Lectura de documentos DOCX."""

from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path
from typing import Any

import pymupdf
from docx import Document
from docx.opc.exceptions import PackageNotFoundError
from pypdf.errors import PdfReadError

from app.services.etl.config import (
    MAX_ERRORES_DETALLE,
    MAX_FILAS_ARCHIVO,
    MAX_PAGINAS_DOCX,
    TIEMPO_MAXIMO_PAGINACION_DOCX_SEGUNDOS,
)
from app.services.etl.domain import clave
from app.services.etl.errors import (
    ArchivoSinFilasValidas,
    CabeceraIngestaAusente,
    ErrorIngesta,
)
from app.services.etl.parsers.base import POR_SINONIMO, extraer_filas, validar_paquete


def fichas_etiquetadas(texto: str) -> tuple[list[dict[str, Any]], int, list[str]]:
    productos: list[dict[str, Any]] = []
    errores: list[str] = []
    ficha: dict[str, str] = {}
    numero = 0
    def guardar() -> None:
        nonlocal ficha, numero
        if not ficha:
            return
        numero += 1
        codigo = ficha.get("codigo", "")
        nombre = ficha.get("nombre", "")
        precio = ficha.get("precio", "")
        if not (codigo and nombre and precio):
            errores.append(f"Ficha {numero}: faltan codigo, descripcion o precio")
        else:
            try:
                productos.append(
                    extraer_fila_productos(
                        [codigo, nombre, precio, ficha.get("marca", "")],
                        {"codigo": 0, "nombre": 1, "precio": 2, "marca": 3},
                        numero,
                    )
                )
            except ErrorIngesta as exc:
                errores.append(str(exc))
        ficha = {}
    for linea in texto.splitlines():
        coincidencia = re.match(r"\s*([^:]{2,30})\s*:\s*(.*?)\s*$", linea)
        if not coincidencia:
            continue
        etiqueta = clave(coincidencia.group(1))
        campo = POR_SINONIMO.get(etiqueta)
        if campo is None:
            if etiqueta.startswith(("sku", "codigo", "cod", "referencia")):
                campo = "codigo"
            elif etiqueta.startswith(("descripcion", "description", "producto", "nombre", "articulo")):
                campo = "nombre"
            elif etiqueta.startswith(("precio", "pvp")):
                campo = "precio"
            elif etiqueta.startswith(("marca", "fabricante")):
                campo = "marca"
        if not campo:
            continue
        if campo == "descripcion":
            campo = "nombre"
        if campo == "codigo" and ficha.get("codigo"):
            guardar()
        ficha[campo] = coincidencia.group(2).strip()
    guardar()
    return productos, len(errores), errores[:MAX_ERRORES_DETALLE]


def extraer_fila_productos(fila: list[Any], columnas: dict[str, int], numero: int) -> dict[str, Any]:
    from app.services.etl.parsers.base import producto_desde_fila
    return producto_desde_fila(fila, columnas, numero)


def extraer_docx(contenido: bytes, paginas: int | None = None) -> tuple[list[dict[str, Any]], int, list[str]]:
    validar_paquete(contenido)
    paginas = contar_paginas_docx(contenido) if paginas is None else paginas
    validar_paginas_docx(paginas)
    try:
        documento = Document(io.BytesIO(contenido))
    except (PackageNotFoundError, zipfile.BadZipFile, OSError, ValueError) as exc:
        raise ErrorIngesta("No se pudo leer el documento Word") from exc
    productos: list[dict[str, Any]] = []
    errores = 0
    detalles: list[str] = []
    for tabla in documento.tables:
        try:
            productos_tabla, errores_tabla, detalle_tabla = extraer_filas(([celda.text for celda in fila.cells] for fila in tabla.rows))
        except CabeceraIngestaAusente:
            continue
        productos.extend(productos_tabla)
        errores += errores_tabla
        detalles.extend(detalle_tabla)
        if len(productos) + errores > MAX_FILAS_ARCHIVO:
            raise ErrorIngesta(f"El archivo supera el maximo de {MAX_FILAS_ARCHIVO} filas")
    if not productos:
        texto_documento = "\n".join(parrafo.text.strip() for parrafo in documento.paragraphs if parrafo.text.strip())
        productos, errores, detalles = fichas_etiquetadas(texto_documento)
    if not productos:
        if errores:
            raise ArchivoSinFilasValidas(errores, "No se encontro ninguna ficha valida: " + "; ".join(detalles))
        raise ErrorIngesta("El documento no contiene tablas ni fichas con codigo, descripcion y precio")
    return productos, errores, detalles


def validar_paginas_docx(paginas: int) -> None:
    if paginas > MAX_PAGINAS_DOCX:
        raise ErrorIngesta(f"El documento Word supera el maximo de {MAX_PAGINAS_DOCX} paginas")


def contar_paginas_docx(contenido: bytes) -> int:
    ejecutable = shutil.which("libreoffice") or shutil.which("soffice")
    if not ejecutable:
        raise ErrorIngesta("No esta disponible el conversor de documentos Word para validar sus paginas")
    try:
        with tempfile.TemporaryDirectory(prefix="fipca-docx-") as temporal:
            directorio = Path(temporal)
            entrada = directorio / "documento.docx"
            salida = directorio / "convertido"
            perfil = directorio / "perfil-libreoffice"
            salida.mkdir()
            entrada.write_bytes(contenido)
            cache = directorio / "cache"
            configuracion = directorio / "config"
            cache.mkdir()
            configuracion.mkdir()
            entorno = os.environ.copy()
            entorno.update({"HOME": str(directorio), "XDG_CACHE_HOME": str(cache), "XDG_CONFIG_HOME": str(configuracion)})
            conversion = subprocess.run([ejecutable, "--headless", f"-env:UserInstallation={perfil.as_uri()}", "--convert-to", "pdf", "--outdir", str(salida), str(entrada)], capture_output=True, text=True, env=entorno, timeout=TIEMPO_MAXIMO_PAGINACION_DOCX_SEGUNDOS, check=False)
            archivo_pdf = salida / "documento.pdf"
            if conversion.returncode != 0 or not archivo_pdf.is_file():
                raise ErrorIngesta("No se pudo determinar la cantidad de paginas del documento Word")
            contenido_pdf = archivo_pdf.read_bytes()
            with pymupdf.open(stream=contenido_pdf, filetype="pdf") as documento_pdf:
                paginas_resultado = documento_pdf.page_count
    except ErrorIngesta:
        raise
    except subprocess.TimeoutExpired as exc:
        raise ErrorIngesta("La paginacion del documento Word excedio el tiempo permitido") from exc
    except (OSError, PdfReadError, ValueError) as exc:
        raise ErrorIngesta("No se pudo determinar la cantidad de paginas del documento Word") from exc
    if paginas_resultado < 1:
        raise ErrorIngesta("No se pudo determinar la cantidad de paginas del documento Word")
    return paginas_resultado
