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
    limite: int | None = None
    stock_minimo: float | None = None
    stock_maximo: float | None = None
    productos: tuple[dict[str, Any], ...] = ()
    filtro_producto: str | None = None
    solo_electricos: bool = False


# Reglas deterministas para consultas de catálogo, existencias y ventas.
CATALOGO_INTENTS = (
    Intent(
        "productos_vendidos_stock_periodo",
        (
            r"(?=.*\b(productos?|articulos?)\b)"
            r"(?=.*\b(vend\w*|ventas?)\b)"
            r"(?=.*\b(stock|existencias?|inventario)\b)"
            r"(?=.*\b(ayer|anteayer|hoy|semana|mes|ultimos|ultimo|dias|"
            r"\d{1,2}\s+\d{1,2}\s+(?:\d{2}|\d{4})|"
            r"enero|febrero|marzo|abril|"
            r"mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre)\b).+",
        ),
    ),
    Intent(
        "stock_agotado",
        (r"\b(sin stock|agotad[oa]s?|stock cero|no tienen stock)\b",),
    ),
    Intent(
        "productos_stock_cercano_cero",
        (
            r"\b(productos?|articulos?)\b.*\b(stock|existencias?|inventario)\b.*"
            r"\b(cercan[oa]s? a (0|cero)|cerca de (0|cero))\b",
            r"\b(stock|existencias?|inventario)\b.*"
            r"\b(cercan[oa]s? a (0|cero)|cerca de (0|cero))\b",
        ),
    ),
    Intent(
        "productos_stock_rango",
        (
            r"\b(productos?|articulos?)\b.*\b(stock|existencias?|inventario)\b.*"
            r"\b(entre|de)\b.*\b(\d+|cero|uno|una|dos|tres|cuatro|cinco|"
            r"seis|siete|ocho|nueve|diez|quince)\b.*\b(y|a)\b.*"
            r"\b(\d+|cero|uno|una|dos|tres|cuatro|cinco|seis|siete|"
            r"ocho|nueve|diez|quince)\b",
            r"\b(stock|existencias?|inventario)\b.*\b(entre|de)\b.*"
            r"\b(\d+|cero|uno|una|dos|tres|cuatro|cinco|seis|siete|"
            r"ocho|nueve|diez|quince)\b.*\b(y|a)\b.*"
            r"\b(\d+|cero|uno|una|dos|tres|cuatro|cinco|seis|siete|"
            r"ocho|nueve|diez|quince)\b",
        ),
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
        "productos_generadores",
        (
            r"\b(generador(?:es)?)\b.*\b(catalogo|excel|lista|listar)\b",
            r"\b(catalogo|excel|lista|listar)\b.*\b(generador(?:es)?)\b",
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
        "productos_vendidos_stock_bajo_semana_anterior",
        (
            r"\b(productos?|articulos?)\b.*\b(vend\w*|ventas?)\b.*"
            r"\b(semana pasada|semana anterior|ultima semana)\b.*"
            r"\b(stock|existencias?|inventario)\b.*\b(0|cero)\b.*"
            r"\b(15|quince)\b",
            r"\b(semana pasada|semana anterior|ultima semana)\b.*"
            r"\b(productos?|articulos?)\b.*\b(vend\w*|ventas?)\b.*"
            r"\b(stock|existencias?|inventario)\b.*\b(0|cero)\b.*"
            r"\b(15|quince)\b",
            r"\b(productos?|articulos?)\b.*\b(vend\w*|ventas?)\b.*"
            r"\b(semana pasada|semana anterior|ultima semana)\b.*"
            r"\b(stock|existencias?|inventario)\b.*"
            r"\b(cercan[oa]s? a (0|cero)|cerca de (0|cero))\b",
            r"\b(semana pasada|semana anterior|ultima semana)\b.*"
            r"\b(productos?|articulos?)\b.*\b(vend\w*|ventas?)\b.*"
            r"\b(stock|existencias?|inventario)\b.*"
            r"\b(cercan[oa]s? a (0|cero)|cerca de (0|cero))\b",
        ),
    ),
    Intent(
        "productos_vendidos_periodo",
        (
            r"\b(lista|listar|muestrame|dame)\b.*\b(productos?|articulos?)\b.*"
            r"\b(vend\w*|ventas?)\b",
            r"\b(que|cuales)\b.*\b(productos?|articulos?)\b.*"
            r"\b(vend\w*|ventas?)\b",
        ),
    ),
    Intent(
        "productos_categoria",
        (
            r"\b(lista|listar|muestrame|dame|que|cuales)\b.*"
            r"\b(productos?|articulos?)\b.*\b(categoria)\b",
            r"\b(productos?|articulos?)\b.*\b(categoria)\b",
        ),
    ),
    Intent(
        "productos_marca",
        (
            r"\b(lista|listar|muestrame|dame|que|cuales)\b.*"
            r"\b(productos?|articulos?)\b.*\b(marca|fabricante)\b",
            r"\b(productos?|articulos?)\b.*\b(marca|fabricante)\b",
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
        "ventas_periodo",
        (
            r"\b(cuanto|total|importe)\b.*\b(vend\w*|ventas?|factur\w*|recaud\w*)\b",
            r"\b(vend\w*|ventas?|factur\w*|recaud\w*)\b.*\b(cuanto|total|importe)\b",
            r"\b(cuantas?)\b.*\b(unidades)\b.*\b(vend\w*|ventas?)\b",
            r"(?=.*\b(vend\w*|ventas?|factur\w*|recaud\w*)\b)"
            r"(?=.*\b(hoy|ayer|anteayer|dia anterior|dia previo|semana|mes|"
            r"ano|anos|ultimos|ultimo|dias|"
            r"\d{1,2}\s+\d{1,2}\s+(?:\d{2}|\d{4})|"
            r"\d{4}\s+\d{1,2}\s+\d{1,2}|"
            r"enero|febrero|marzo|abril|mayo|junio|julio|agosto|"
            r"septiembre|octubre|noviembre|diciembre)\b).+",
        ),
    ),
    Intent(
        "transacciones_periodo",
        (
            r"\b(cuantas|numero de|cantidad de)\b.*"
            r"\b(ventas|transacciones|facturas)\b",
            r"\b(ventas|transacciones|facturas)\b.*"
            r"\b(cuantas|numero|cantidad)\b",
        ),
    ),
    Intent(
        "ventas_mes",
        (
            r"\b(este mes|del mes(?: pasado| anterior| previo)?|mensual|"
            r"mes actual|mes pasado|mes anterior|mes previo|pasado mes)\b.*"
            r"\b(ventas?|vend\w*|recaud\w*|factur\w*|total)\b",
            r"\b(ventas?|vend\w*|recaud\w*|factur\w*|total)\b.*"
            r"\b(este mes|del mes(?: pasado| anterior| previo)?|mensual|"
            r"mes actual|mes pasado|mes anterior|mes previo|pasado mes)\b",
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
        "de",
        "dia",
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
        "categoria",
        "cuantas",
        "cuantos",
        "cercano",
        "cercana",
        "cero",
        "disponibles",
        "dia",
        "entre",
        "estado",
        "existencia",
        "existencias",
        "fabricante",
        "facturado",
        "facturas",
        "generador",
        "generadores",
        "hay",
        "hoy",
        "inventario",
        "ayer",
        "anteayer",
        "las",
        "lista",
        "listar",
        "marca",
        "mas",
        "mes",
        "semana",
        "pasada",
        "pasadas",
        "pasado",
        "pasados",
        "anterior",
        "previo",
        "ultima",
        "ultimas",
        "ultimo",
        "ultimos",
        "dias",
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
        "vendio",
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
        r"\b(categoria)\b(?:\s+(?:de|del))?\s+(.+)$",
        consulta,
    )
    if coincidencia is None:
        coincidencia = re.search(
            r"\b(stock|existencias|unidades)\b.*\b(de|del|para)\s+(.+)$",
            consulta,
        )
    if coincidencia is None:
        return None
    texto = coincidencia.group(coincidencia.lastindex or 1)
    palabras = [
        palabra
        for palabra in texto.split()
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
                for palabra in normalizar(
                    producto.get("categoria", "")
                ).split()
            )
            for formas_termino in formas_categoria
        )
    ]


def productos_por_descripcion(
    termino: str, productos: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    formas_termino = _formas_termino_categoria(normalizar(termino))
    return [
        producto
        for producto in productos
        if any(
            formas_termino.intersection(_formas_termino_categoria(palabra))
            for palabra in normalizar(producto["nombre"]).split()
        )
    ]


_NUMEROS_LIMITE = {
    "cero": 0,
    "uno": 1,
    "una": 1,
    "dos": 2,
    "tres": 3,
    "cuatro": 4,
    "cinco": 5,
    "seis": 6,
    "siete": 7,
    "ocho": 8,
    "nueve": 9,
    "diez": 10,
    "quince": 15,
    "veinte": 20,
    "treinta": 30,
    "cincuenta": 50,
    "cien": 100,
}


def _extraer_limite(pregunta: str) -> int | None:
    consulta = normalizar(pregunta)
    numeros_en_texto = "|".join(
        sorted(_NUMEROS_LIMITE, key=len, reverse=True)
    )
    limite = rf"(?:\d+|{numeros_en_texto})"
    patrones = (
        rf"\btop\s+(?:de\s+)?({limite})\b",
        rf"\b(?:los|las)\s+({limite})\s+"
        r"(?:productos?|produtos?|articulos?|items?)\b",
        rf"\b({limite})\s+(?:productos?|produtos?|articulos?|items?)\b",
    )
    valor = None
    for patron in patrones:
        coincidencia = re.search(patron, consulta)
        if coincidencia is not None:
            valor = coincidencia.group(1)
            break
    if valor is None:
        return None
    return int(valor) if valor.isdigit() else _NUMEROS_LIMITE[valor]


def _extraer_rango_stock(pregunta: str) -> tuple[float | None, float | None]:
    consulta = normalizar(pregunta)
    coincidencia = re.search(
        r"\b(?:entre|de)\s+(-?\d+(?:\.\d+)?|cero|uno|una|dos|tres|"
        r"cuatro|cinco|seis|siete|ocho|nueve|diez|quince)\s+(?:y|a)\s+"
        r"(-?\d+(?:\.\d+)?|cero|uno|una|dos|tres|cuatro|cinco|seis|"
        r"siete|ocho|nueve|diez|quince)\b",
        consulta,
    )
    if coincidencia is None:
        return None, None

    def convertir(valor: str) -> float:
        return float(
            valor if valor.lstrip("-").replace(".", "", 1).isdigit()
            else _NUMEROS_LIMITE[valor]
        )

    return convertir(coincidencia.group(1)), convertir(coincidencia.group(2))


def _menciona_periodo(consulta: str) -> bool:
    return _coincide(
        consulta,
        r"\b(hoy|ayer|anteayer|semana|mes|ultimos|ultimo|dias)\b",
        r"\b(este ano|ano actual|ano en curso)\b",
        r"\b(dia anterior|dia previo)\b",
        r"\b\d{1,2}\s+\d{1,2}\s+(?:\d{2}|\d{4})\b",
        r"\b\d{4}\s+\d{1,2}\s+\d{1,2}\b",
        r"\b(enero|febrero|marzo|abril|mayo|junio|julio|agosto|"
        r"septiembre|octubre|noviembre|diciembre)\b",
    )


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


def _buscar_productos_mencionados(
    pregunta: str, productos: list[dict[str, Any]]
) -> tuple[dict[str, Any], ...]:
    consulta = normalizar(pregunta)
    coincidencias = [
        producto
        for producto in productos
        if _frase_en_consulta(normalizar(producto["codigo"]), consulta)
        or _frase_en_consulta(normalizar(producto["nombre"]), consulta)
    ]
    return tuple(
        sorted(
            coincidencias,
            key=lambda producto: (
                producto["nombre"].casefold(),
                producto["codigo"],
            ),
        )
    )


_PALABRAS_IGNORADAS_VENTAS = frozenset(
    {
        "articulo",
        "articulos",
        "actual",
        "al",
        "anterior",
        "abril",
        "agosto",
        "ano",
        "anos",
        "anteayer",
        "ayer",
        "con",
        "cuanto",
        "cuanta",
        "cuantos",
        "cuantas",
        "diciembre",
        "dias",
        "de",
        "del",
        "dia",
        "dame",
        "desde",
        "el",
        "en",
        "enero",
        "esta",
        "este",
        "febrero",
        "favor",
        "familia",
        "familias",
        "fue",
        "fueron",
        "grupo",
        "grupos",
        "hacer",
        "hasta",
        "hoy",
        "hubo",
        "inventario",
        "julio",
        "la",
        "las",
        "lista",
        "listar",
        "linea",
        "lineas",
        "los",
        "marzo",
        "mas",
        "mayo",
        "me",
        "mes",
        "meses",
        "menos",
        "muestra",
        "muestrame",
        "necesito",
        "noviembre",
        "numero",
        "octubre",
        "para",
        "por",
        "pasada",
        "pasado",
        "puede",
        "puedes",
        "previo",
        "producto",
        "productos",
        "que",
        "quiero",
        "registrada",
        "registradas",
        "registrado",
        "registrados",
        "registraron",
        "realizadas",
        "realizados",
        "realizaron",
        "se",
        "semana",
        "septiembre",
        "saber",
        "son",
        "total",
        "trimestre",
        "un",
        "una",
        "unas",
        "unos",
        "unidades",
        "ultimos",
        "ultimo",
        "ultima",
        "ultimas",
        "vend",
        "vende",
        "venden",
        "vendemos",
        "vendimos",
        "vendida",
        "vendidas",
        "vendido",
        "vendidos",
        "vendio",
        "vendieron",
        "venta",
        "ventas",
        "ver",
        "dime",
        "quisiera",
        "tipo",
        "tipos",
        "y",
        "junio",
    }
)


def _terminos_filtro_ventas(consulta: str) -> tuple[str, ...]:
    return tuple(
        palabra
        for palabra in normalizar(consulta).split()
        if palabra not in _PALABRAS_IGNORADAS_VENTAS
        and not palabra.isdigit()
        and len(palabra) > 1
    )


def _buscar_productos_por_terminos(
    terminos: tuple[str, ...], productos: list[dict[str, Any]]
) -> tuple[dict[str, Any], ...]:
    formas_terminos = [
        _formas_termino_categoria(termino) for termino in terminos
    ]

    def coincide_con_palabra(
        formas_termino: set[str], palabra: str
    ) -> bool:
        formas_producto = _formas_termino_categoria(palabra)
        if formas_termino.intersection(formas_producto):
            return True
        return any(
            len(forma) >= 5
            and len(forma_producto) >= 5
            and _una_edicion(forma, forma_producto)
            for forma in formas_termino
            for forma_producto in formas_producto
        )

    coincidencias = []
    for producto in productos:
        palabras_producto = set(
            normalizar(
                f"{producto['nombre']} {producto.get('categoria', '')}"
            ).split()
        )
        if all(
            any(
                coincide_con_palabra(formas_termino, palabra)
                for palabra in palabras_producto
            )
            for formas_termino in formas_terminos
        ):
            coincidencias.append(producto)
    return tuple(coincidencias)


def _corregir_terminos_catalogo(
    terminos: tuple[str, ...],
    productos: list[dict[str, Any]],
) -> tuple[str, ...]:
    vocabulario = {
        palabra
        for producto in productos
        for palabra in normalizar(
            f"{producto['nombre']} {producto.get('categoria', '')}"
        ).split()
    }
    resultado = []
    for termino in terminos:
        formas = _formas_termino_categoria(termino)
        exactas = [
            palabra
            for palabra in vocabulario
            if formas.intersection(_formas_termino_categoria(palabra))
        ]
        if exactas:
            resultado.append(termino)
            continue
        cercanas = [
            palabra
            for palabra in vocabulario
            if len(palabra) >= 5
            and any(
                len(forma) >= 5 and _una_edicion(forma, palabra)
                for forma in formas
            )
        ]
        if len(cercanas) == 1:
            corregido = cercanas[0]
            if termino.endswith("s") and not corregido.endswith("s"):
                corregido += "s"
            resultado.append(corregido)
        else:
            resultado.append(termino)
    return tuple(resultado)


def _producto_mencionado_explicito(
    consulta: str, productos: list[dict[str, Any]]
) -> bool:
    return any(
        _frase_en_consulta(normalizar(producto["codigo"]), consulta)
        or _frase_en_consulta(normalizar(producto["nombre"]), consulta)
        for producto in productos
    )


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
    consulta_sin_espacios = consulta.replace(" ", "")
    menciona_generadores = "generador" in consulta_sin_espacios
    solicita_listado_generadores = any(
        termino in consulta_sin_espacios
        for termino in ("catalog", "excel", "lista", "listar", "muestr", "dame")
    )
    solicita_cantidad_generadores = _coincide(
        consulta,
        r"\b(cuantos|cantidad|numero|total)\b",
    )
    if (
        menciona_generadores
        and solicita_listado_generadores
        and not solicita_cantidad_generadores
    ):
        return DeteccionIntent(
            "productos_generadores",
            terminos_corregidos=corregidos,
            solo_electricos="electric" in consulta_sin_espacios,
        )

    clave = "productos_vendidos_stock_bajo_semana_anterior"
    if _coincide(consulta, *PATRONES_POR_INTENT[clave]):
        cercano_a_cero = _coincide(
            consulta,
            r"\b(cercan[oa]s? a (0|cero)|cerca de (0|cero))\b",
        )
        return DeteccionIntent(
            clave,
            terminos_corregidos=corregidos,
            stock_minimo=-15.0 if cercano_a_cero else 0.0,
            stock_maximo=15.0,
        )

    if (
        _coincide(
            consulta,
            r"\b(productos?|articulos?|lista|listar|muestrame|dame|que|cuales)\b",
        )
        and _coincide(consulta, r"\b(vend\w*|ventas?)\b")
        and _coincide(consulta, r"\b(stock|existencias?|inventario)\b")
        and _menciona_periodo(consulta)
    ):
        minimo, maximo = _extraer_rango_stock(pregunta)
        if minimo is None or maximo is None:
            if _coincide(
                consulta,
                r"\b(cercan[oa]s? a (0|cero)|cerca de (0|cero))\b",
            ):
                minimo, maximo = -15.0, 15.0
        return DeteccionIntent(
            "productos_vendidos_stock_periodo",
            terminos_corregidos=corregidos,
            stock_minimo=minimo,
            stock_maximo=maximo,
        )

    terminos_filtro = _terminos_filtro_ventas(consulta)
    if (
        terminos_filtro
        and _menciona_periodo(consulta)
        and _coincide(consulta, r"\b(vend\w*|ventas?)\b")
        and not _coincide(consulta, r"\b(mas|menos|top|ranking)\b")
        and not _producto_mencionado_explicito(consulta, productos)
    ):
        return DeteccionIntent(
            "productos_vendidos_periodo",
            terminos_corregidos=corregidos,
            productos=_buscar_productos_por_terminos(
                terminos_filtro, productos
            ),
            filtro_producto=" ".join(
                _corregir_terminos_catalogo(terminos_filtro, productos)
            ),
        )

    if (
        _menciona_periodo(consulta)
        and _coincide(consulta, r"\b(que|cuales)\b.*\b(vend\w*)\b")
        and not _coincide(consulta, r"\b(mas|menos)\b")
    ):
        return DeteccionIntent(
            "productos_vendidos_periodo",
            terminos_corregidos=corregidos,
        )

    if (
        _menciona_periodo(consulta)
        and _coincide(
            consulta,
            r"\b(cuantas?)\b.*\b(unidades)\b.*\b(vend\w*|ventas?)\b",
        )
    ):
        productos_mencionados = _buscar_productos_mencionados(
            pregunta, productos
        )
        if len(productos_mencionados) > 1:
            return DeteccionIntent(
                "productos_vendidos_periodo",
                terminos_corregidos=corregidos,
                productos=productos_mencionados,
            )

    for clave in (
        "productos_stock_cercano_cero",
        "productos_stock_rango",
        "stock_agotado",
        "productos_categoria",
        "productos_marca",
        "productos_vendidos_periodo",
    ):
        if _coincide(consulta, *PATRONES_POR_INTENT[clave]):
            if clave == "productos_stock_cercano_cero":
                minimo, maximo = -15.0, 15.0
                return DeteccionIntent(
                    clave,
                    terminos_corregidos=corregidos,
                    stock_minimo=minimo,
                    stock_maximo=maximo,
                )
            if clave == "productos_stock_rango":
                minimo, maximo = _extraer_rango_stock(pregunta)
                return DeteccionIntent(
                    clave,
                    terminos_corregidos=corregidos,
                    stock_minimo=minimo,
                    stock_maximo=maximo,
                )
            if clave == "stock_agotado":
                return DeteccionIntent(
                    "stock_agotado",
                    terminos_corregidos=corregidos,
                    stock_minimo=0.0,
                    stock_maximo=0.0,
                )
            if clave == "productos_categoria":
                categoria = extraer_categoria_stock(pregunta)
                return DeteccionIntent(
                    "productos_categoria",
                    terminos_corregidos=corregidos,
                    categoria=categoria,
                )
            if clave == "productos_marca":
                return DeteccionIntent(
                    "productos_marca",
                    marca=_buscar_marca(pregunta, productos),
                    terminos_corregidos=corregidos,
                )
            return DeteccionIntent(
                clave,
                terminos_corregidos=corregidos,
                limite=_extraer_limite(pregunta),
            )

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
            limite = (
                _extraer_limite(pregunta)
                if clave in {"producto_mas_stock", "producto_menos_stock"}
                else None
            )
            return DeteccionIntent(
                clave,
                terminos_corregidos=corregidos,
                limite=limite,
            )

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
                "ventas_producto_periodo",
                producto,
                marca,
                corregidos,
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
        if intent.clave in {"ventas_periodo", "transacciones_periodo"} and (
            _coincide(consulta, r"\b(hoy|dia de hoy|mes|mensual)\b")
        ):
            continue
        if intent.clave == "ventas_periodo" and _coincide(
            consulta, *PATRONES_POR_INTENT["transacciones_periodo"]
        ):
            continue
        if _coincide(consulta, *intent.patrones):
            if intent.clave == "productos_mas_vendidos":
                return DeteccionIntent(
                    intent.clave,
                    producto,
                    marca,
                    corregidos,
                    limite=_extraer_limite(pregunta),
                )
            return DeteccionIntent(intent.clave, producto, marca, corregidos)
    return None
