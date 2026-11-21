"""Lectura de libros XLSX."""

from __future__ import annotations

import io
import re
import zipfile
from typing import Any, Iterable

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from app.services.etl.config import MAX_FILAS_ARCHIVO
from app.services.etl.domain import clave, texto
from app.services.etl.errors import CabeceraIngestaAusente, ErrorIngesta, SeleccionPrecioRequerida
from app.services.etl.parsers.base import (
    POR_SINONIMO,
    extraer_filas,
    mapear_cabecera,
    validar_paquete,
)


def columnas_precio(fila: Iterable[Any]) -> list[int]:
    indices = []
    for indice, valor in enumerate(fila):
        valor_clave = clave(valor)
        if POR_SINONIMO.get(valor_clave) == "precio" or valor_clave.startswith("precio") or valor_clave.startswith("pvp") or valor_clave.startswith("bsf"):
            indices.append(indice)
    return indices


def cabecera_compuesta(filas: list[Iterable[Any]], indice: int) -> list[str]:
    inicio = max(0, indice - 4)
    ancho = max((len(fila) for fila in filas[inicio:indice + 1]), default=0)
    return [
        " ".join(texto(fila[columna]) for fila in filas[inicio:indice + 1] if columna < len(fila) and texto(fila[columna]))
        for columna in range(ancho)
    ]


def inferir_columnas(filas: list[Iterable[Any]], inicio: int, indice_precio: int) -> dict[str, int] | None:
    filas_datos = [list(fila) for fila in filas[inicio + 1:inicio + 31]]
    if not filas_datos:
        return None
    ancho = max(map(len, filas_datos), default=0)
    codigos: list[tuple[int, int]] = []
    nombres: list[tuple[int, int]] = []
    for columna in range(ancho):
        if columna == indice_precio:
            continue
        valores = [fila[columna] if columna < len(fila) else None for fila in filas_datos]
        textos = [texto(valor) for valor in valores]
        codigo = sum(bool(isinstance(valor, str) and re.fullmatch(r"[A-Z0-9][A-Z0-9._/-]{5,}", valor.strip(), re.IGNORECASE) and any(c.isdigit() for c in valor)) for valor in valores)
        nombre = sum(len(valor) >= 4 and any(c.isalpha() for c in valor) and not re.fullmatch(r"[A-Z0-9._/-]+", valor, re.IGNORECASE) for valor in textos)
        codigos.append((codigo, columna))
        nombres.append((nombre, columna))
    if not codigos:
        return None
    indice_codigo = max(codigos)[1]
    posibles_nombres = [par for par in nombres if par[1] != indice_codigo]
    if not posibles_nombres or max(codigos)[0] < 2:
        return None
    cantidad_nombre, indice_nombre = max(posibles_nombres)
    if cantidad_nombre < 2:
        return None
    return {"codigo": indice_codigo, "nombre": indice_nombre, "precio": indice_precio}


def origen_xlsx(hoja: Any, indice_hoja: int, indice_cabecera: int) -> dict[str, Any]:
    return {"hoja": hoja.title, "hoja_indice": indice_hoja, "cabecera": indice_cabecera + 1}


def extraer_xlsx(contenido: bytes, selecciones_precio: dict[int, int] | None = None) -> tuple[list[dict[str, Any]], int, list[str]]:
    validar_paquete(contenido)
    try:
        libro = load_workbook(io.BytesIO(contenido), read_only=True, data_only=True, keep_links=False)
    except (InvalidFileException, zipfile.BadZipFile, OSError, ValueError, KeyError) as exc:
        raise ErrorIngesta("No se pudo leer el archivo Excel") from exc
    productos: list[dict[str, Any]] = []
    errores = 0
    detalles: list[str] = []
    opciones_pendientes: list[dict[str, Any]] = []
    selecciones_precio = selecciones_precio or {}
    try:
        for indice_hoja, hoja in enumerate(libro.worksheets):
            filas = list(hoja.iter_rows(values_only=True))
            encontrada = next(((indice, mapear_cabecera(fila), list(fila)) for indice, fila in enumerate(filas[:100]) if mapear_cabecera(fila) is not None), None)
            if encontrada is None:
                encontrada = next(((indice, mapear_cabecera(cabecera), cabecera) for indice in range(min(100, len(filas))) for cabecera in [cabecera_compuesta(filas, indice)] if mapear_cabecera(cabecera) is not None), None)
            if encontrada is None:
                fila_precio = next(((indice, precios[0]) for indice, fila in enumerate(filas[:100]) if (precios := columnas_precio(fila))), None)
                if fila_precio is None:
                    continue
                indice_cabecera, indice_precio = fila_precio
                columnas = inferir_columnas(filas, indice_cabecera, indice_precio)
                if columnas is None:
                    continue
                filas_hoja, errores_hoja, detalle_hoja = extraer_filas(filas, precio_indice=indice_precio, columnas_forzadas=columnas, indice_cabecera_forzado=indice_cabecera, origen_base=origen_xlsx(hoja, indice_hoja, indice_cabecera))
                productos.extend(filas_hoja)
                errores += errores_hoja
                detalles.extend(detalle_hoja)
                continue
            indice_cabecera, columnas, cabecera = encontrada
            precios = columnas_precio(cabecera)
            indice_precio = selecciones_precio.get(indice_hoja)
            if len(precios) > 1 and indice_precio is None:
                opciones_pendientes.extend({"hoja": hoja.title, "hoja_indice": indice_hoja, "columna": texto(cabecera[indice]), "columna_indice": indice} for indice in precios)
                continue
            if indice_precio is not None and indice_precio not in precios:
                raise ErrorIngesta(f"La columna de precio seleccionada no existe en la hoja {hoja.title}")
            if len(precios) == 1:
                indice_precio = precios[0]
            try:
                filas_hoja, errores_hoja, detalle_hoja = extraer_filas(filas, precio_indice=indice_precio, columnas_forzadas=columnas, indice_cabecera_forzado=indice_cabecera, origen_base=origen_xlsx(hoja, indice_hoja, indice_cabecera))
            except CabeceraIngestaAusente:
                continue
            productos.extend(filas_hoja)
            errores += errores_hoja
            detalles.extend(detalle_hoja)
            if len(productos) + errores > MAX_FILAS_ARCHIVO:
                raise ErrorIngesta(f"El archivo supera el maximo de {MAX_FILAS_ARCHIVO} filas")
    finally:
        libro.close()
    if opciones_pendientes:
        raise SeleccionPrecioRequerida(opciones_pendientes)
    if not productos:
        raise ErrorIngesta("El libro no contiene una tabla con codigo, nombre y precio")
    return productos, errores, detalles
