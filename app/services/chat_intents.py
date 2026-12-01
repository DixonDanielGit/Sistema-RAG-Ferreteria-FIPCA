"""Catalogo de intents y deteccion determinista para el chat comercial."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any


def normalizar(texto: str) -> str:
    sin_acentos = unicodedata.normalize("NFKD", texto)
    texto_simple = "".join(
        caracter for caracter in sin_acentos if not unicodedata.combining(caracter)
    )
    return re.sub(
        r"\s+",
        " ",
        re.sub(r"[^a-z0-9]+", " ", texto_simple.lower()),
    ).strip()


def _coincide(texto: str, *patrones: str) -> bool:
    return any(re.search(patron, texto) for patron in patrones)


@dataclass(frozen=True)
class Intent:
    clave: str
    patrones: tuple[str, ...]


@dataclass(frozen=True)
class DeteccionIntent:
    clave: str
    producto: dict[str, Any] | None = None
    marca: str | None = None
    terminos_corregidos: tuple[tuple[str, str], ...] = ()
    categoria: str | None = None


# 21 intents cubren consultas de existencias, ventas y resumen del catalogo.
# Cada patron acepta varias variantes habituales de redaccion.
CATALOGO_INTENTS = (
    Intent(
        "stock_agotado",
        (r"\b(sin stock|agotad[oa]s?|stock cero|no tienen stock)\b",),
    ),
    Intent(
        "stock_bajo",
        (
            r"\b(poco stock|stock bajo|bajo stock|existencias bajas|bajo inventario)\b",
            r"\b(productos con|productos de) stock bajo\b",
        ),
    ),
    Intent(
        "stock_total",
        (
            r"\b(stock total|total de unidades en stock|unidades en inventario)\b",
            r"\b(cuantas|total)\b.*\b(unidades|stock)\b.*\b(inventario|stock)\b",
        ),
    ),
    Intent(
        "stock_categoria",
        (r"\b(stock|existencias|unidades)\b.*\b(de|del|para)\b",),
    ),
    Intent(
        "stock_marca",
        (r"\b(stock|existencias)\b.*\b(marca|fabricante)\b",),
    ),
    Intent(
        "stock_producto",
        (r"\b(stock|existencias)\b.*\b(producto|articulo)\b",),
    ),
    Intent("producto_mas_stock", (r"\b(mas stock|mayor stock|mas existencias)\b",)),
    Intent(
        "producto_menos_stock",
        (r"\b(menos stock|menor stock|menos existencias)\b",),
    ),
    Intent(
        "listar_productos",
        (
            r"\b(lista|listar|mostrar|muestrame)\b.*\b(productos|catalogo)\b",
            r"\b(que|cuales)\b.*\b(productos|catalogo)\b.*\b(hay|tienen)\b",
            r"^(el )?(inventario|catalogo)$",
        ),
    ),
    Intent(
        "cantidad_productos",
        (r"\b(cuantos|cantidad|numero)\b.*\b(productos|articulos|items)\b",),
    ),
    Intent(
        "cantidad_generadores",
        (
            r"\b(cuantos|cantidad|numero)\b.*\b(generador(?:es)?)\b",
            r"\btotal\b.*\b(generador(?:es)?)\b",
        ),
    ),
    Intent(
        "productos_mas_vendidos",
        (
            r"\b(top|ranking|lista de)\b.*\b(productos|articulos)\b.*"
            r"\b(vendidos|ventas)\b",
        ),
    ),
    Intent(
        "producto_mas_vendido",
        (
            r"\b(mas vendidos?|mas se vendio|mas ventas|vend\w* mas|mayor venta)\b",
        ),
    ),
    Intent(
        "producto_menos_vendido",
        (r"\b(menos vendidos?|menos se vendio|menor venta)\b",),
    ),
    Intent(
        "resumen_inventario",
        (r"\b(resumen|estado)\b.*\b(inventario|stock)\b",),
    ),
    Intent(
        "transacciones_hoy",
        (
            r"\b(cuantas|numero de)\b.*\b(ventas|transacciones|facturas)\b.*\b(hoy|dia de hoy)\b",
        ),
    ),
    Intent(
        "ventas_hoy",
        (
            r"\b(hoy|dia de hoy)\b.*\b(ventas?|vend\w*|recaud\w*|factur\w*|total)\b",
            r"\b(ventas?|vend\w*|recaud\w*|factur\w*|total)\b.*\b(hoy|dia de hoy)\b",
        ),
    ),
    Intent(
        "transacciones_mes",
        (
            r"\b(cuantas|numero de)\b.*\b(ventas|transacciones|facturas)\b.*\b(mes|mensual)\b",
        ),
    ),
    Intent(
        "ventas_mes",
        (
            r"\b(este mes|del mes|mensual|mes actual)\b.*\b(ventas?|vend\w*|recaud\w*|factur\w*|total)\b",
            r"\b(ventas?|vend\w*|recaud\w*|factur\w*|total)\b.*\b(este mes|del mes|mensual|mes actual)\b",
        ),
    ),
    Intent(
        "ventas_producto_hoy",
        (
            r"\b(unidades)\b.*\b(vend\w*|ventas?)\b.*\b(hoy|dia de hoy)\b",
            r"\b(vend\w*|ventas?)\b.*\b(producto|unidades)\b.*\b(hoy|dia de hoy)\b",
        ),
    ),
    Intent(
        "ventas_producto_mes",
        (
            r"\b(unidades)\b.*\b(vend\w*|ventas?)\b.*\b(mes|mensual)\b",
            r"\b(vend\w*|ventas?)\b.*\b(producto|unidades)\b.*\b(mes|mensual)\b",
            r"\b(unidades)\b.*\b(vend\w*|ventas?)\b.*\b(producto|articulo)\b",
        ),
    ),
)

PATRONES_POR_INTENT = {intent.clave: intent.patrones for intent in CATALOGO_INTENTS}

_PALABRAS_IGNORADAS_CATEGORIA = frozenset(
    {
        "cuanto",
        "cuanta",
        "cuantos",
        "cuantas",
        "de",
        "del",
        "el",
        "la",
        "las",
        "los",
        "un",
        "una",
        "unos",
        "unas",
        "stock",
        "existencia",
        "existencias",
        "unidad",
        "unidades",
        "hay",
        "tengo",
        "tenemos",
        "disponemos",
        "contamos",
        "queda",
        "quedan",
        "tiene",
        "tienen",
        "en",
        "inventario",
        "registrado",
        "registrados",
        "registrada",
        "registradas",
        "disponible",
        "disponibles",
        "total",
        "producto",
        "productos",
        "articulo",
        "articulos",
        "modelo",
        "modelos",
        "marca",
        "fabricante",
        "con",
        "por",
        "favor",
    }
)

PALABRAS_CLAVE = frozenset(
    {
        "agotada",
        "agotadas",
        "agotado",
        "agotados",
        "articulo",
        "articulos",
        "baja",
        "bajas",
        "bajo",
        "cantidad",
        "catalogo",
        "cuantas",
        "cuantos",
        "disponibles",
        "estado",
        "existencias",
        "fabricante",
        "facturado",
        "facturas",
        "generador",
        "generadores",
        "hay",
        "hoy",
        "inventario",
        "lista",
        "listar",
        "marca",
        "mas",
        "mes",
        "menos",
        "mensual",
        "mostrar",
        "muestrame",
        "numero",
        "poco",
        "producto",
        "productos",
        "recaudado",
        "resumen",
        "stock",
        "total",
        "transacciones",
        "unidades",
        "venta",
        "ventas",
        "vendida",
        "vendidas",
        "vendido",
        "vendidos",
        "vendemos",
        "venden",
        "vendieron",
        "vendimos",
        "vendio",
    }
)


def extraer_categoria_stock(pregunta: str) -> str | None:
    consulta = normalizar(pregunta)
    if re.search(r"\b(marca|fabricante)\b", consulta):
        return None
    coincidencia = re.search(
        r"\b(stock|existencias|unidades)\b.*\b(de|del|para)\s+(.+)$",
        consulta,
    )
    if coincidencia is None:
        return None
    palabras = [
        palabra
        for palabra in coincidencia.group(3).split()
        if palabra not in _PALABRAS_IGNORADAS_CATEGORIA
        and len(palabra) >= 2
        and palabra.isalpha()
    ]
    return " ".join(palabras) or None


def _frase_en_consulta(frase: str, consulta: str) -> bool:
    return bool(frase) and f" {frase} " in f" {consulta} "


def _formas_termino_categoria(termino: str) -> set[str]:
    formas = {termino}
    if termino.endswith("ces") and len(termino) > 4:
        formas.add(termino[:-3] + "z")
    if termino.endswith("es") and len(termino) > 4:
        formas.add(termino[:-2])
    if termino.endswith("s") and len(termino) > 3:
        formas.add(termino[:-1])
    if termino.endswith("z") and len(termino) > 3:
        formas.add(termino[:-1] + "ces")
    elif termino[-1] in "aeiou":
        formas.add(termino + "s")
    else:
        formas.add(termino + "es")
    return formas


def productos_por_categoria(
    categoria: str, productos: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    terminos_categoria = categoria.split()
    formas_categoria = [
        _formas_termino_categoria(termino) for termino in terminos_categoria
    ]
    return [
        producto
        for producto in productos
        if all(
            any(
                formas_termino.intersection(
                    _formas_termino_categoria(palabra)
                )
                for palabra in normalizar(producto["nombre"]).split()
            )
            for formas_termino in formas_categoria
        )
    ]


def _una_edicion(texto: str, palabra: str) -> bool:
    """Acepta una insercion, eliminacion, sustitucion o transposicion adyacente."""
    if abs(len(texto) - len(palabra)) > 1:
        return False
    if len(texto) == len(palabra):
        diferencias = [
            indice
            for indice, (actual, esperado) in enumerate(zip(texto, palabra))
            if actual != esperado
        ]
        if len(diferencias) == 1:
            return True
        return (
            len(diferencias) == 2
            and diferencias[1] == diferencias[0] + 1
            and texto[diferencias[0]] == palabra[diferencias[1]]
            and texto[diferencias[1]] == palabra[diferencias[0]]
        )

    corto, largo = sorted((texto, palabra), key=len)
    indice_corto = 0
    indice_largo = 0
    diferencia_encontrada = False
    while indice_corto < len(corto) and indice_largo < len(largo):
        if corto[indice_corto] == largo[indice_largo]:
            indice_corto += 1
            indice_largo += 1
            continue
        if diferencia_encontrada:
            return False
        diferencia_encontrada = True
        indice_largo += 1
    return True


def _normalizar_con_tolerancia(
    pregunta: str,
) -> tuple[str, tuple[tuple[str, str], ...]]:
    corregidos: list[tuple[str, str]] = []
    tokens = []
    for token in normalizar(pregunta).split():
        if token in PALABRAS_CLAVE or len(token) < 4:
            tokens.append(token)
            continue
        candidatos = [
            palabra
            for palabra in PALABRAS_CLAVE
            if palabra not in token and _una_edicion(token, palabra)
        ]
        if len(candidatos) == 1:
            tokens.append(candidatos[0])
            corregidos.append((token, candidatos[0]))
        else:
            tokens.append(token)
    return " ".join(tokens), tuple(corregidos)


def _buscar_producto(
    pregunta: str, productos: list[dict[str, Any]]
) -> dict[str, Any] | None:
    consulta = normalizar(pregunta)
    palabras_consulta = set(consulta.split())
    candidatos = sorted(
        productos,
        key=lambda item: max(
            len(normalizar(item["nombre"])),
            len(normalizar(item["codigo"])),
        ),
        reverse=True,
    )
    for producto in candidatos:
        nombre = normalizar(producto["nombre"])
        codigo = normalizar(producto["codigo"])
        if nombre in consulta or codigo in consulta:
            return producto
        palabras_distintivas = [
            palabra
            for palabra in nombre.split()
            if len(palabra) >= 5 and palabra not in {"pulgadas", "reforzados"}
        ]
        if palabras_distintivas and all(
            palabra in palabras_consulta for palabra in palabras_distintivas
        ):
            return producto

    coincidencias = [
        item
        for item in productos
        if any(
            palabra in palabras_consulta
            for palabra in normalizar(item["nombre"]).split()
            if len(palabra) >= 5 and palabra not in {"pulgadas", "reforzados"}
        )
    ]
    return coincidencias[0] if len(coincidencias) == 1 else None


def _buscar_marca(pregunta: str, productos: list[dict[str, Any]]) -> str | None:
    consulta = normalizar(pregunta)
    marcas = {
        producto["marca"]
        for producto in productos
        if producto.get("marca")
    }
    for marca in sorted(marcas, key=len, reverse=True):
        if normalizar(marca) in consulta:
            return marca
    return None


def detectar(
    pregunta: str, productos: list[dict[str, Any]]
) -> DeteccionIntent | None:
    """Devuelve el intent y las entidades que coinciden con el catalogo local."""
    consulta, corregidos = _normalizar_con_tolerancia(pregunta)
    intents_generales = (
        "stock_agotado",
        "stock_bajo",
        "stock_total",
        "producto_mas_stock",
        "producto_menos_stock",
        "listar_productos",
        "cantidad_generadores",
        "cantidad_productos",
        "resumen_inventario",
    )
    for clave in intents_generales:
        if _coincide(consulta, *PATRONES_POR_INTENT[clave]):
            return DeteccionIntent(clave, terminos_corregidos=corregidos)

    categoria = extraer_categoria_stock(consulta)
    codigo_explicito = any(
        _frase_en_consulta(normalizar(producto["codigo"]), consulta)
        for producto in productos
    )
    nombre_explicito = any(
        _frase_en_consulta(normalizar(producto["nombre"]), consulta)
        for producto in productos
    )
    categoria_plural = bool(
        categoria
        and any(
            termino.endswith(("s", "es")) and len(termino) > 3
            for termino in categoria.split()
        )
    )
    if categoria and not codigo_explicito and (
        categoria_plural or not nombre_explicito
    ):
        return DeteccionIntent(
            "stock_categoria",
            terminos_corregidos=corregidos,
            categoria=categoria,
        )

    producto = _buscar_producto(pregunta, productos)
    marca = _buscar_marca(pregunta, productos)

    if producto:
        if _coincide(consulta, r"\b(hoy|dia de hoy)\b") and _coincide(
            consulta, r"\b(unidades|vend\w*|ventas?)\b"
        ):
            return DeteccionIntent(
                "ventas_producto_hoy", producto, marca, corregidos
            )
        if _coincide(consulta, r"\b(mes|mensual)\b") and _coincide(
            consulta, r"\b(unidades|vend\w*|ventas?)\b"
        ):
            return DeteccionIntent(
                "ventas_producto_mes", producto, marca, corregidos
            )
        if _coincide(consulta, r"\b(unidades|vend\w*|ventas?)\b"):
            return DeteccionIntent(
                "ventas_producto_mes", producto, marca, corregidos
            )
        if _coincide(
            consulta, r"\b(stock|existencias|disponibles|quedan|queda|hay)\b"
        ):
            return DeteccionIntent("stock_producto", producto, marca, corregidos)

    if marca and _coincide(consulta, *PATRONES_POR_INTENT["stock_marca"]):
        return DeteccionIntent("stock_marca", producto, marca, corregidos)

    if _coincide(
        consulta,
        r"\b(unidades)\b.*\b(vend\w*|ventas?)\b.*\b(hoy|dia de hoy)\b",
        r"\b(vend\w*|ventas?)\b.*\b(producto|unidades)\b.*\b(hoy|dia de hoy)\b",
    ):
        return DeteccionIntent("ventas_producto_hoy", producto, marca, corregidos)

    if _coincide(
        consulta,
        r"\b(unidades)\b.*\b(vend\w*|ventas?)\b.*\b(mes|mensual)\b",
        r"\b(vend\w*|ventas?)\b.*\b(producto|unidades)\b.*\b(mes|mensual)\b",
        r"\b(unidades)\b.*\b(vend\w*|ventas?)\b.*\b(producto|articulo)\b",
    ):
        return DeteccionIntent("ventas_producto_mes", producto, marca, corregidos)

    for intent in CATALOGO_INTENTS:
        if intent.clave == "stock_categoria":
            continue
        if _coincide(consulta, *intent.patrones):
            return DeteccionIntent(intent.clave, producto, marca, corregidos)
    return None
