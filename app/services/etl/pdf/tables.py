"""Lectura tabular determinista de catalogos PDF."""

from __future__ import annotations

import csv
import io
import re
from typing import Any

from app.services.etl.config import MAX_ERRORES_DETALLE, MAX_LINEAS_TEXTO_ARCHIVO
from app.services.etl.errors import ErrorIngesta
from app.services.etl.parsers.base import (
    mapear_cabecera,
    producto_desde_fila,
    separador,
)


def filas_pdf(texto: str) -> list[list[str]]:
    resultado: list[list[str]] = []
    for numero, linea in enumerate(io.StringIO(texto), start=1):
        if numero > MAX_LINEAS_TEXTO_ARCHIVO:
            raise ErrorIngesta(
                f"El archivo supera el maximo de {MAX_LINEAS_TEXTO_ARCHIVO} lineas de texto"
            )
        if not linea.strip():
            continue
        delimitador = separador(linea)
        if delimitador:
            resultado.append(
                next(
                    csv.reader(
                        [linea],
                        delimiter=delimitador,
                        skipinitialspace=True,
                    )
                )
            )
        elif re.search(r"\s{2,}", linea.strip()):
            resultado.append(re.split(r"\s{2,}", linea.strip()))
        else:
            resultado.append(linea.split())
    return resultado


def es_codigo_pdf(valor: str) -> bool:
    valor = valor.strip()
    if re.fullmatch(r"\d+[.,]\d{2,}", valor):
        return False
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9._/-]{2,}", valor, re.IGNORECASE):
        return False
    if re.search(r"\d{7,}", valor):
        return False
    if re.fullmatch(r"\d+[/]\d+[Xx]\d+", valor):
        return False
    if re.fullmatch(r"\d+[Xx]\d+(?:[/]\d+)?", valor, re.IGNORECASE):
        return False
    if re.fullmatch(r"\d+(?:[.,]\d+)?\s*(?:MM|CM|MTS?|M|KGS?|GRS?|LTS?|L|PUL|UN|U|X|PULG|\"|''|/)", valor, re.IGNORECASE):
        return False
    if re.match(r"\d{1,2}[-/]\d{1,2}[-/]\d{2,4}", valor):
        return False
    tiene_digito = any(caracter.isdigit() for caracter in valor)
    tiene_letra = any(caracter.isalpha() for caracter in valor)
    if not tiene_digito:
        return False
    if not tiene_letra and len(valor) < 5:
        return False
    return True


def es_precio_pdf(valor: str) -> bool:
    return bool(re.fullmatch(r"\$?\s*\d[\d.,]*", valor.replace(" ", "")))


def extraer_pdf_tabla(
    texto: str,
) -> tuple[list[dict[str, Any]], int, list[str]]:
    filas = texto.splitlines()
    indice_cabecera = next(
        (
            indice
            for indice, linea in enumerate(filas[:100])
            if {"codigo", "nombre", "precio"}.issubset(
                set(mapear_cabecera(linea.split()) or {})
            )
        ),
        None,
    )
    if indice_cabecera is None:
        return [], 0, []

    productos: list[dict[str, Any]] = []
    errores: list[str] = []
    fila_producto = re.compile(
        r"^\s*([A-Z0-9][A-Z0-9._/-]{5,})\s+(.+?)\s{2,}\$?\s*(\d[\d.,]*)\s*$",
        re.IGNORECASE,
    )
    for numero, linea in enumerate(
        filas[indice_cabecera + 1 :],
        start=1,
    ):
        coincidencia = fila_producto.match(linea)
        if not coincidencia:
            continue
        try:
            productos.append(
                producto_desde_fila(
                    list(coincidencia.groups()),
                    {"codigo": 0, "nombre": 1, "precio": 2},
                    numero,
                )
            )
        except ErrorIngesta as exc:
            errores.append(str(exc))
    return productos, len(errores), errores[:MAX_ERRORES_DETALLE]
