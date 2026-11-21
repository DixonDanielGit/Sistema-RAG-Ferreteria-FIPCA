"""Carga y reconstruccion geometrica de paginas PDF."""

from __future__ import annotations

from typing import Any

import pymupdf

from app.services.etl.config import MAX_PAGINAS_PDF
from app.services.etl.errors import ErrorIngesta
from app.services.etl.pdf_model import PaginaPlana


def palabras_a_texto(palabras: list[dict[str, Any]]) -> str:
    if not palabras:
        return ""
    agrupadas: list[list[dict[str, Any]]] = []
    ordenadas = sorted(palabras, key=lambda palabra: (round(palabra["top"]), palabra["x0"]))
    for palabra in ordenadas:
        if agrupadas and abs(round(agrupadas[-1][0]["top"]) - round(palabra["top"])) <= 2:
            agrupadas[-1].append(palabra)
        else:
            agrupadas.append([palabra])
    lineas: list[str] = []
    for grupo in agrupadas:
        ordenadas_x = sorted(grupo, key=lambda palabra: palabra["x0"])
        partes: list[str] = []
        for indice, palabra in enumerate(ordenadas_x):
            if indice > 0:
                hueco = palabra["x0"] - ordenadas_x[indice - 1]["x1"]
                partes.append("   " if hueco > 8.0 else " ")
            partes.append(palabra["text"])
        lineas.append("".join(partes))
    return "\n".join(lineas)


def cargar_pdf_en_paginas(contenido: bytes) -> tuple[str, list[PaginaPlana]]:
    try:
        documento = pymupdf.open(stream=contenido, filetype="pdf")
    except Exception as exc:
        raise ErrorIngesta("No se pudo abrir el PDF") from exc
    if len(documento) > MAX_PAGINAS_PDF:
        documento.close()
        raise ErrorIngesta(f"El PDF supera el maximo de {MAX_PAGINAS_PDF} paginas")
    textos: list[str] = []
    paginas: list[PaginaPlana] = []
    try:
        for numero in range(len(documento)):
            pagina = documento[numero]
            palabras: list[dict[str, Any]] = []
            for palabra in pagina.get_text("words") or []:
                x0, y0, x1, y1 = map(float, palabra[:4])
                palabras.append({
                    "x0": x0, "top": y0, "x1": x1, "bottom": y1,
                    "text": str(palabra[4]), "width": x1 - x0, "height": y1 - y0,
                })
            texto = palabras_a_texto(palabras)
            textos.append(texto)
            rectangulos: list[dict[str, Any]] = []
            lineas: list[dict[str, Any]] = []
            dibujos: list[dict[str, Any]] = []
            for dibujo in pagina.get_drawings() or []:
                rect = dibujo.get("rect")
                if rect is not None:
                    items = dibujo.get("items") or []
                    primer = str(items[0][0]) if items and items[0] else ""
                    dibujos.append({
                        "tipo": str(dibujo.get("type") or ""),
                        "item": primer,
                        "x0": rect.x0, "top": rect.y0, "x1": rect.x1, "bottom": rect.y1,
                    })
                if dibujo.get("type") == "rect":
                    rect = dibujo["rect"]
                    rectangulos.append({
                        "x0": rect.x0, "top": rect.y0, "x1": rect.x1, "bottom": rect.y1,
                        "width": rect.width, "height": rect.height,
                    })
                elif dibujo.get("type") == "line":
                    puntos = dibujo.get("points")
                    if puntos and len(puntos) >= 2:
                        lineas.append({
                            "x0": puntos[0][0], "top": puntos[0][1],
                            "x1": puntos[1][0], "bottom": puntos[1][1],
                        })
            paginas.append(PaginaPlana(texto=texto, palabras=palabras, rects=rectangulos, lines=lineas, dibujos=dibujos))
    finally:
        documento.close()
    return "\n".join(textos), paginas
