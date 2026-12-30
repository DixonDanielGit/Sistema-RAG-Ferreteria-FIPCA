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


_PATRONES_SIN_VENTAS = (
    r"\bsin\s+(?:ventas?|movimiento(?:\s+de\s+ventas?)?)\b",
    r"\bno\s+(?:se\s+)?(?:han?|habian|habia|hubier[ao]n?|hubiese[n]?)?\s*"
    r"vend\w*\b",
    r"\bno\s+(?:han?|habian|habia|hubieron|tuvieron|tuvo|tienen|tiene|"
    r"registran|registra|registraron|registro|presentan|presenta|"
    r"muestran|muestra)\s+(?:ventas?|movimiento)\b",
    r"\bnunca\s+(?:se\s+)?(?:han?\s+)?vend\w*\b",
)


def es_consulta_sin_ventas(pregunta: str) -> bool:
    """Reconoce consultas de inventario sobre productos sin ventas."""
    return _coincide(normalizar(pregunta), *_PATRONES_SIN_VENTAS)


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
    precio_minimo: float | None = None
    precio_maximo: float | None = None
    codigo_buscado: str | None = None
    proveedor_buscado: str | None = None
    criterio_no_soportado: str | None = None
    subintenciones: tuple[str, ...] = ()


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
        (
            r"\b(sin stock|agotad[oa]s?|stock cero|no tienen stock|"
            r"se agotaron|se acabaron|quedaron sin stock)\b",
        ),
    ),
    Intent(
        "productos_stock_cercano_cero",
        (
            r"\b(productos?|articulos?)\b.*\b(stock|existencias?|inventario)\b.*"
            r"\b(cercan[oa]s? a (0|cero)|cerca de (0|cero))\b",
            r"\b(stock|existencias?|inventario)\b.*"
            r"\b(cercan[oa]s? a (0|cero)|cerca de (0|cero))\b",
            r"\b(por agotarse|a punto de agotarse|por acabarse|"
            r"a punto de acabarse|quedan pocas|pocas unidades|"
            r"poquitas unidades)\b",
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
            r"\b(stock|existencias?|inventario|unidades)\b.*"
            r"\b(menor(?:es)?|menos|inferior(?:es)?)\b.*\b(a|de|que)\b.*"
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
            r"\b(cuantas|total)\b.*\b(unidades)\b.*\b(registradas?|total)\b",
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
            r"\b(lista|listar|mostrar|muestrame|dame)\b.*\b(todos\s+(?:los\s+)?)?(productos|catalogo)\b",
            r"\b(que|cuales)\b.*\b(productos|catalogo)\b.*\b(hay|tienen)\b$",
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
            r"\b(lista|listar|muestrame|dame|exporta|exportar)\b.*\b(productos?|articulos?|ventas)\b.*"
            r"\b(vend\w*|ventas?|mes|semana|ayer|hoy|ano)\b",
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
        "producto_segundo_mas_vendido",
        (
            r"\bsegundo\b.*\bmas vendidos?\b",
            r"\b2(?:do|da|o|a)\b.*\bmas vendidos?\b",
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
            r"\b(cuantas|numero de)\b.*\b(ventas|transacciones|facturas)\b.*\b(esta manana|hoy en la manana)\b",
        ),
    ),
    Intent(
        "ventas_hoy",
        (
            r"\b(hoy|dia de hoy|esta manana|hoy en la manana)\b.*\b(ventas?|vend\w*|recaud\w*|factur\w*|total)\b",
            r"\b(ventas?|vend\w*|recaud\w*|factur\w*|total)\b.*\b(hoy|dia de hoy|esta manana|hoy en la manana)\b",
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
            r"\b(cuanto|total|importe)\b.*\b(vend\w*|ventas?|factur\w*|recaud\w*|ingres\w*)\b",
            r"\b(vend\w*|ventas?|factur\w*|recaud\w*|ingres\w*)\b.*\b(cuanto|total|importe)\b",
            r"\b(ventas?|facturacion|monto)\b.*\b(en|expresad[oa]s? en)\s+(bolivares|bs)\b",
            r"\b(en|expresad[oa]s? en)\s+(bolivares|bs)\b.*\b(ventas?|facturacion|monto)\b",
            r"\b(cuantas?)\b.*\b(unidades)\b.*\b(vend\w*|ventas?)\b",
            r"(?=.*\b(vend\w*|ventas?|factur\w*|recaud\w*|ingres\w*)\b)"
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
            r"\b(unidades)\b.*\b(vend\w*|ventas?)\b.*\b(esta manana|hoy en la manana)\b",
            r"\b(vend\w*|ventas?)\b.*\b(producto|unidades)\b.*\b(esta manana|hoy en la manana)\b",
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
        "este",
        "esta",
        "ano",
        "anos",
        "mes",
        "meses",
        "semana",
        "semanas",
        "ayer",
        "hoy",
        "anteayer",
        "pasado",
        "pasada",
        "anterior",
        "vendieron",
        "vendio",
        "vendido",
        "vendidas",
        "venta",
        "ventas",
        "codigo",
        "codigos",
        "aparecen",
        "mas",
        "menos",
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
        "promedio",
        "media",
        "ingreso",
        "ingresos",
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
        "vende",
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
    if "ll" in termino:
        formas.add(termino.replace("ll", "y"))
    if "y" in termino:
        formas.add(termino.replace("y", "ll"))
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
        umbral = re.search(
            r"\b(?:menor(?:es)?|menos|inferior(?:es)?)\s+(?:a|de|que)\s+"
            r"(-?\d+(?:\.\d+)?|cero|uno|una|dos|tres|cuatro|cinco|seis|"
            r"siete|ocho|nueve|diez|quince)\b",
            consulta,
        )
        if umbral is None:
            return None, None
        valor = umbral.group(1)
        return 0.0, float(
            valor if valor.lstrip("-").replace(".", "", 1).isdigit()
            else _NUMEROS_LIMITE[valor]
        )

    def convertir(valor: str) -> float:
        return float(
            valor if valor.lstrip("-").replace(".", "", 1).isdigit()
            else _NUMEROS_LIMITE[valor]
        )

    return convertir(coincidencia.group(1)), convertir(coincidencia.group(2))


def _menciona_periodo(consulta: str) -> bool:
    return _coincide(
        consulta,
        r"\b(hoy|ayer|anteayer|semana|semanas|mes|meses|ultimos|ultimo|ultima|ultimas|dias|trimestre|semestre|hace)\b",
        r"\b(esta manana|hoy en la manana)\b",
        r"\b(este ano|ano actual|ano en curso|ano pasado|ano anterior|ano previo|pasado ano|ultimo ano)\b",
        r"\b(?:19|20)\d{2}\b",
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
        if token == "venbndido":
            tokens.append("vendido")
            corregidos.append((token, "vendido"))
            continue
        if (
            token in PALABRAS_CLAVE
            or token in _PALABRAS_RUIDO_BUSQUEDA
            or len(token) < 4
        ):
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


_PALABRAS_RUIDO_BUSQUEDA = frozenset(
    {
        "a",
        "nos",
        "les",
        "sido",
        "cantidad",
        "compre",
        "compro",
        "comprado",
        "comprada",
        "compramos",
        "vez",
        "quedaba",
        "quedaban",
        "quedo",
        "quedaron",
        "habia",
        "hubo",
        "existia",
        "existian",
        "existio",
        "existieron",
        "tenia",
        "tenian",
        "teniamos",
        "tuvo",
        "tuvieron",
        "tuvimos",
        "sobro",
        "sobraron",
        "sobraba",
        "sobraban",
        "restaba",
        "restaban",
        "resto",
        "actual",
        "actuales",
        "ahora",
        "al",
        "algun",
        "alguna",
        "algunas",
        "algunos",
        "ano",
        "anos",
        "anteayer",
        "anterior",
        "articulo",
        "articulos",
        "ayer",
        "barato",
        "bolivar",
        "bolivares",
        "bolsa",
        "bolsas",
        "bs",
        "busca",
        "busco",
        "calibre",
        "caro",
        "catalogo",
        "categoria",
        "categorias",
        "cinco",
        "codigo",
        "codigos",
        "como",
        "comparada",
        "comparadas",
        "comparado",
        "compra",
        "compramos",
        "compras",
        "con",
        "consulta",
        "correo",
        "cual",
        "cuales",
        "cuanta",
        "cuantas",
        "cuanto",
        "cuantos",
        "cuesta",
        "cuestan",
        "dame",
        "sale",
        "salen",
        "datos",
        "de",
        "del",
        "desde",
        "dia",
        "dias",
        "dime",
        "disponible",
        "disponibles",
        "dolar",
        "dolares",
        "donde",
        "el",
        "en",
        "entre",
        "enero",
        "febrero",
        "marzo",
        "abril",
        "mayo",
        "junio",
        "julio",
        "agosto",
        "septiembre",
        "octubre",
        "noviembre",
        "diciembre",
        "entre",
        "es",
        "esta",
        "estan",
        "este",
        "excel",
        "exceso",
        "existencia",
        "existencias",
        "exporta",
        "exportar",
        "fabricante",
        "factura",
        "facturas",
        "favor",
        "galon",
        "galones",
        "hay",
        "hola",
        "hoy",
        "impuesto",
        "inventario",
        "item",
        "items",
        "iva",
        "la",
        "las",
        "le",
        "lista",
        "listar",
        "lo",
        "los",
        "manejan",
        "marca",
        "marcas",
        "mas",
        "mayor",
        "me",
        "menor",
        "menos",
        "mes",
        "manana",
        "meses",
        "metro",
        "metros",
        "mostrar",
        "muestra",
        "muestrame",
        "necesito",
        "no",
        "numero",
        "o",
        "para",
        "pasada",
        "pasado",
        "por",
        "precio",
        "precios",
        "primero",
        "primeros",
        "producto",
        "productos",
        "proveedor",
        "proveedores",
        "puedes",
        "pulgada",
        "pulgadas",
        "que",
        "queda",
        "quedan",
        "quien",
        "quiero",
        "quisiera",
        "registrada",
        "registradas",
        "registrado",
        "registrados",
        "saber",
        "saco",
        "sacos",
        "se",
        "semana",
        "semanas",
        "si",
        "sin",
        "sobre",
        "son",
        "stock",
        "tambien",
        "telefono",
        "tenemos",
        "tiene",
        "tienen",
        "tienes",
        "tipo",
        "tipos",
        "todos",
        "total",
        "ultima",
        "ultimas",
        "ultimo",
        "ultimos",
        "un",
        "una",
        "unas",
        "unidad",
        "unidades",
        "unos",
        "usd",
        "vale",
        "valen",
        "vende",
        "venden",
        "vendemos",
        "vendida",
        "vendidas",
        "vendido",
        "vendidos",
        "vendieron",
        "vendimos",
        "vendio",
        "venta",
        "ventas",
        "ver",
        "y",
    }
)

_ADJETIVOS_SECUNDARIOS = frozenset(
    {
        "acero",
        "amarilla",
        "amarillo",
        "azul",
        "blanca",
        "blanco",
        "economica",
        "economico",
        "electrica",
        "electrico",
        "estrella",
        "galvanizada",
        "galvanizado",
        "grande",
        "gris",
        "industrial",
        "jardin",
        "led",
        "manual",
        "metal",
        "negra",
        "negro",
        "pequena",
        "pequeno",
        "portatil",
        "profesional",
        "reforzada",
        "reforzado",
        "reforzados",
        "roja",
        "rojo",
        "seguridad",
        "verde",
    }
)

_GRUPOS_SINONIMOS: tuple[frozenset[str], ...] = (
    frozenset({"taladro", "taladros", "rotomartillo", "rotomartillos"}),
    frozenset({"bombillo", "bombillos", "lampara", "lamparas", "foco", "focos"}),
    frozenset({"destornillador", "destornilladores", "desarmador", "desarmadores"}),
    frozenset({"tuberia", "tuberias", "tubo", "tubos"}),
    frozenset({"pintura", "pinturas"}),
    frozenset({"esmalte", "esmaltes"}),
    frozenset({"plast", "plastica", "plasticas", "plastico", "plasticos"}),
    frozenset({"sensac", "sensacolor"}),
    frozenset({"pego", "pega", "pegamento", "pegamentos"}),
    frozenset({"martillo", "martillos", "mazo", "mazos"}),
    frozenset({"guante", "guantes"}),
    frozenset({"manguera", "mangueras"}),
    frozenset({"llave", "llaves", "valvula", "valvulas", "grifo", "grifos", "chorro"}),
    frozenset({"brocha", "brochas", "pincel", "pinceles"}),
    frozenset({"escalera", "escaleras"}),
    frozenset({"disco", "discos"}),
    frozenset({"cemento", "cementos"}),
    frozenset({"cabilla", "cabillas"}),
    frozenset({"cable", "cables", "conductor", "conductores"}),
    frozenset({"tornillo", "tornillos"}),
    frozenset({"arandela", "arandelas"}),
    frozenset({"tuerca", "tuercas"}),
    frozenset({"alambre", "alambres"}),
    frozenset({"lamina", "laminas"}),
    frozenset({"teipe", "teipes", "cinta", "cintas"}),
    frozenset({"silicon", "silicona"}),
    frozenset({"esmeril", "esmeriles", "esmeriladora", "pulidora", "pulidoras"}),
    frozenset({"cerradura", "cerraduras", "chapa", "chapas"}),
    frozenset({"elec", "elect", "electrica", "electricas", "electrico", "electricos"}),
    frozenset({"curva", "curvas", "codo", "codos"}),
    frozenset({"malla", "mallas", "mallazo", "mallazos"}),
    frozenset(
        {
            "pajarera",
            "pajareras",
            "gallinero",
            "gallineros",
            "gallinera",
            "gallineras",
            "avicola",
            "avicolas",
            "ave",
            "aves",
            "pajaro",
            "pajaros",
        }
    ),
    frozenset({"hex", "hexagonal", "hexagonales"}),
    frozenset({"galv", "galvanizada", "galvanizadas", "galvanizado", "galvanizados"}),
)

_MAPA_SINONIMOS: dict[str, frozenset[str]] = {
    termino: grupo
    for grupo in _GRUPOS_SINONIMOS
    for termino in grupo
}

_UNIDADES_MEDIDA_PATRON = (
    r"mm|cm|kg|gr|gl|gal|lt|ml|pulg|m|g|l|w|v|amp|a"
)

_PATRON_ESPACIO_MEDIDA = re.compile(
    rf"(?<![\d/.,-])("
    rf"\d+-\d+/\d+|\d+/\d+|\d+(?:[.,]\d+)?"
    rf")\s+({_UNIDADES_MEDIDA_PATRON})\b",
    re.IGNORECASE,
)
_PATRON_SEPARADOR_X = re.compile(
    r"(?<![\d/.,-])("
    r"\d+-\d+/\d+|\d+/\d+|\d+(?:\.\d+)?[a-z]*"
    r")\s*x\s*(?=\d)",
    re.IGNORECASE,
)
_PATRON_MEDIDA_EXACTA = re.compile(
    rf"(?<![a-z0-9/.\-])(?:"
    rf"(?:\d+-\d+/\d+|\d+/\d+)x\d+(?:\.\d+)?(?:{_UNIDADES_MEDIDA_PATRON})?|"
    rf"\d+(?:\.\d+)?x\d+(?:\.\d+)?(?:{_UNIDADES_MEDIDA_PATRON})?|"
    rf"\d+(?:\.\d+)?(?:{_UNIDADES_MEDIDA_PATRON})x\d+(?:\.\d+)?"
    rf"(?:{_UNIDADES_MEDIDA_PATRON})?|"
    rf"\d+-\d+/\d+(?:{_UNIDADES_MEDIDA_PATRON})?|"
    rf"\d+/\d+(?:{_UNIDADES_MEDIDA_PATRON})?|"
    rf"\d+(?:\.\d+)?(?:{_UNIDADES_MEDIDA_PATRON})"
    rf")(?![a-z0-9/])",
    re.IGNORECASE,
)
_REEMPLAZOS_FRACCIONES = (
    (r"\btres\s+cuartos\b", "3/4"),
    (r"\bun\s+cuarto\b", "1/4"),
    (
        r"\b(?:un|una|uno)\s+(pulgadas?|pulg|plg)\s+y\s+media\b",
        r"1-1/2 \1",
    ),
    (
        r"\b(\d+)\s+(pulgadas?|pulg|plg)\s+y\s+media\b",
        r"\1-1/2 \2",
    ),
    (
        r"\bcuarto\s+de\s+(?=(?:galon(?:es)?|gl|litro?s?|lt|"
        r"pulgada?s?|pulg|plg)\b)",
        "1/4 de ",
    ),
    (r"\btres\s+octavos\b", "3/8"),
    (r"\bun\s+octavo\b", "1/8"),
    (r"\bun\s+medio\b", "1/2"),
    (
        r"\bmedio\s+(?=(?:galon(?:es)?|gl|litro?s?|lt|kilo(?:s|gramos?)?|"
        r"kg|gr|metro?s?|mts?|mm|cm|pulgada?s?|pulg|plg)\b)",
        "1/2 ",
    ),
    (
        r"\bmedia\s+(?=(?:pulgada?s?|pulg|plg|galon(?:es)?|gl|"
        r"litro?s?|lt)\b)",
        "1/2 ",
    ),
    (r"\bde\s+(?:media|medio)\b", "de 1/2"),
)
_REEMPLAZOS_UNIDADES = (
    (r"(?<![a-z])milimetros?(?![a-z])", "mm"),
    (r"(?<![a-z])centimetros?(?![a-z])", "cm"),
    (r"(?<![a-z])kilogramos?(?![a-z])", "kg"),
    (r"(?<![a-z])kilos?(?![a-z])", "kg"),
    (r"(?<![a-z])gramos?(?![a-z])", "gr"),
    (r"(?<![a-z])mililitros?(?![a-z])", "ml"),
    (r"(?<![a-z])litros?(?![a-z])", "lt"),
    (r"(?<![a-z])galones?(?![a-z])", "gl"),
    (r"(?<![a-z])gal(?![a-z])", "gl"),
    (r"(?<![a-z])pulgadas?(?![a-z])", "pulg"),
    (r"(?<![a-z])plg(?![a-z])", "pulg"),
    (r"(?<![a-z])metros?(?![a-z])", "m"),
    (r"(?<![a-z])mts?(?![a-z])", "m"),
    (r"(?<![a-z])watts?(?![a-z])", "w"),
    (r"(?<![a-z])vatios?(?![a-z])", "w"),
    (r"(?<![a-z])voltios?(?![a-z])", "v"),
    (r"(?<![a-z])amperios?(?![a-z])", "amp"),
)
_ACCESORIOS_PINTURA = frozenset(
    {"brocha", "brochas", "espatula", "espatulas", "rodillo", "rodillos", "funda", "fundas", "bandeja", "bandejas", "mgo"}
)


def _normalizar_medidas_texto(texto: str) -> str:
    sin_acentos = unicodedata.normalize("NFKD", texto or "")
    limpio = "".join(c for c in sin_acentos if not unicodedata.combining(c)).lower()
    limpio = re.sub(r"\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b", " ", limpio)
    for patron, reemplazo in _REEMPLAZOS_FRACCIONES:
        limpio = re.sub(patron, reemplazo, limpio)
    for patron, reemplazo in _REEMPLAZOS_UNIDADES:
        limpio = re.sub(patron, reemplazo, limpio)
    limpio = limpio.replace(",", ".")
    limpio = re.sub(r"(\d)\s*[\"']\s*(?=x\s*\d)", r"\1", limpio)
    limpio = _PATRON_ESPACIO_MEDIDA.sub(r"\1\2", limpio)
    limpio = _PATRON_SEPARADOR_X.sub(r"\1x", limpio)
    return limpio


def _canonicalizar_medida(medida: str) -> str:
    limpio = medida.lower().replace('"', "").replace("'", "")
    if "x" not in limpio and "/" in limpio:
        limpio = re.sub(r"[a-z]+$", "", limpio)
    return limpio


def _extraer_medidas_exactas(texto: str) -> tuple[str, ...]:
    """Extrae medidas fraccionarias (1/2, 1-1/2) y con unidad (7mm, 5.2mm) exactas."""
    limpio = _normalizar_medidas_texto(texto)
    return tuple(
        dict.fromkeys(
            _canonicalizar_medida(coincidencia.group(0))
            for coincidencia in _PATRON_MEDIDA_EXACTA.finditer(limpio)
        )
    )


def _producto_cumple_medidas(producto: dict[str, Any], medidas: tuple[str, ...]) -> bool:
    if not medidas:
        return True
    limpio = _normalizar_medidas_texto(producto.get("nombre", ""))
    for medida in medidas:
        patron = (
            rf"(?<![a-z0-9/.\-]){re.escape(medida)}"
            rf"(?=$|[^a-z0-9/]|x\d|\*\d|(?:{_UNIDADES_MEDIDA_PATRON})\b)"
        )
        if not re.search(patron, limpio):
            return False
    return True


def _es_falso_positivo_pintura(
    terminos_consulta: set[str],
    producto: dict[str, Any],
) -> bool:
    """Evita colar brochas/espátulas con mango plástico al buscar pintura plástica."""
    if not ({"pintura", "pinturas", "plast", "plastica", "plasticas"} & terminos_consulta):
        return False
    palabras_prod = set(normalizar(producto.get("nombre", "")).split())
    if _ACCESORIOS_PINTURA & terminos_consulta:
        return False
    return bool(_ACCESORIOS_PINTURA & palabras_prod)


def _variantes_termino(termino: str) -> set[str]:
    formas = set(_formas_termino_categoria(termino))
    for base in list(formas):
        if base in _MAPA_SINONIMOS:
            for sinonimo in _MAPA_SINONIMOS[base]:
                formas.update(_formas_termino_categoria(sinonimo))
    return formas


def _token_coincide_vocabulario(
    variantes: set[str],
    palabras_producto: set[str],
    *,
    longitud_origen: int = 0,
    permitir_edicion: bool = True,
) -> bool:
    for palabra in palabras_producto:
        formas_prod = _formas_termino_categoria(palabra)
        if variantes.intersection(formas_prod):
            return True
        if (
            permitir_edicion
            and longitud_origen >= 5
            and len(palabra) >= 5
            and any(
                len(forma) >= 5
                and len(forma_prod) >= 5
                and _una_edicion(forma, forma_prod)
                for forma in variantes
                for forma_prod in formas_prod
            )
        ):
            return True
    return False


_FRASES_CATALOGO = (
    (re.compile(r"\bsensa\s+color\b"), "sensacolor"),
    (re.compile(r"\bcinta\s+aislante\b"), "teipe"),
)


def _normalizar_frases_catalogo(texto: str) -> str:
    resultado = texto
    for patron, reemplazo in _FRASES_CATALOGO:
        resultado = patron.sub(reemplazo, resultado)
    return resultado


def _normalizar_consulta_catalogo(texto: str) -> str:
    sin_medidas = _PATRON_MEDIDA_EXACTA.sub(
        " ", _normalizar_medidas_texto(texto)
    )
    return _normalizar_frases_catalogo(normalizar(sin_medidas))


def _normalizar_mencion(texto: str) -> str:
    return normalizar(_normalizar_medidas_texto(texto))


def extraer_terminos_producto(pregunta: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Separa sustantivos principales y modificadores de una consulta."""
    consulta = _normalizar_consulta_catalogo(pregunta)
    primarios: list[str] = []
    secundarios: list[str] = []
    for token in consulta.split():
        if token in _PALABRAS_RUIDO_BUSQUEDA:
            continue
        if token in _ADJETIVOS_SECUNDARIOS:
            secundarios.append(token)
            continue
        if token.isdigit() or len(token) < 3:
            continue
        primarios.append(token)
    return tuple(primarios), tuple(secundarios)


def buscar_productos_confiables(
    pregunta: str, productos: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Busca productos exigiendo coincidencia del sustantivo principal."""
    consulta = _normalizar_mencion(pregunta)
    por_codigo_o_nombre = [
        producto
        for producto in productos
        if _frase_en_consulta(normalizar(producto["codigo"]), consulta)
        or _frase_en_consulta(_normalizar_mencion(producto["nombre"]), consulta)
    ]
    if por_codigo_o_nombre:
        return sorted(
            por_codigo_o_nombre,
            key=lambda item: (-len(normalizar(item["nombre"])), item["codigo"]),
        )

    primarios, secundarios = extraer_terminos_producto(pregunta)
    medidas = _extraer_medidas_exactas(pregunta)
    medidas_set = set(medidas)
    primarios_filtrados = tuple(t for t in primarios if t not in medidas_set)
    secundarios_filtrados = tuple(t for t in secundarios if t not in medidas_set)
    if not primarios_filtrados and not secundarios_filtrados and not medidas:
        return []
    obligatorios = primarios_filtrados if primarios_filtrados else secundarios_filtrados
    variantes_obligatorias = [(t, _variantes_termino(t)) for t in obligatorios]
    terminos_consulta = set(obligatorios) | set(secundarios_filtrados)

    coincidencias: list[dict[str, Any]] = []
    exactas_sin_edicion: list[dict[str, Any]] = []
    for producto in productos:
        if not _producto_cumple_medidas(producto, medidas):
            continue
        if _es_falso_positivo_pintura(terminos_consulta, producto):
            continue
        palabras_prod = set(
            normalizar(f"{producto['nombre']} {producto.get('categoria', '')}").split()
        )
        if all(
            _token_coincide_vocabulario(
                variantes,
                palabras_prod,
                longitud_origen=len(termino),
                permitir_edicion=False,
            )
            for termino, variantes in variantes_obligatorias
        ):
            exactas_sin_edicion.append(producto)
        elif all(
            _token_coincide_vocabulario(
                variantes, palabras_prod, longitud_origen=len(termino)
            )
            for termino, variantes in variantes_obligatorias
        ):
            coincidencias.append(producto)
    if exactas_sin_edicion:
        coincidencias = exactas_sin_edicion

    if primarios and secundarios and coincidencias:
        variantes_sec = [(t, _variantes_termino(t)) for t in secundarios]
        exactas_sec = [
            producto
            for producto in coincidencias
            if all(
                _token_coincide_vocabulario(
                    variantes,
                    set(normalizar(f"{producto['nombre']} {producto.get('categoria', '')}").split()),
                    longitud_origen=len(termino),
                )
                for termino, variantes in variantes_sec
            )
        ]
        if exactas_sec:
            coincidencias = exactas_sec

    return sorted(
        coincidencias,
        key=lambda item: (item["nombre"].casefold(), item["codigo"]),
    )


def _extraer_patron_codigo(pregunta: str) -> tuple[str, str] | None:
    """Detecta consultas por prefijo o fragmento de código (p.ej. 'comience por 0t5')."""
    consulta = normalizar(pregunta)
    coincidencia_prefijo = re.search(
        r"\bcodigos?\b(?:\s+(?:de|del|que))?\s+"
        r"(?:comienc\w+|emp[ie]c\w+|inici\w+|arranqu\w+)\s+"
        r"(?:por|con|en)\s+([a-z0-9_-]{2,})\b",
        consulta,
    )
    if coincidencia_prefijo:
        return ("prefijo", coincidencia_prefijo.group(1).upper())

    coincidencia_contiene = re.search(
        r"\bcodigos?\b(?:\s+(?:de|del|que))?\s+"
        r"(?:conteng\w+|incluy\w+|teng\w+)\s+([a-z0-9_-]{2,})\b",
        consulta,
    )
    if coincidencia_contiene:
        return ("contiene", coincidencia_contiene.group(1).upper())
    return None


def _filtrar_productos_por_patron_codigo(
    modo: str,
    patron: str,
    productos: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    patron_up = patron.upper()
    if modo == "prefijo":
        return [p for p in productos if p["codigo"].upper().startswith(patron_up)]
    return [p for p in productos if patron_up in p["codigo"].upper()]


def _extraer_codigos_explicitos(pregunta: str) -> tuple[str, ...]:
    if _extraer_patron_codigo(pregunta) is not None:
        return ()
    tokens_crudos = re.findall(r"\b[A-Za-z0-9]+(?:[-_/][A-Za-z0-9]+)+\b", pregunta)
    codigos: list[str] = []
    for token in tokens_crudos:
        if "/" in token and re.fullmatch(r"\d{1,2}/\d{1,2}(?:/\d{2,4})?", token):
            continue
        if "-" in token and re.fullmatch(r"\d{4}-\d{1,2}-\d{1,2}", token):
            continue
        if "-" in token and re.fullmatch(r"\d{1,2}-\d{1,2}-\d{2,4}", token):
            continue
        if re.search(r"\d", token) and re.search(r"[A-Za-z]", token):
            codigos.append(token.upper())
    coincidencia_codigo = re.search(
        r"\bcodigo\s+([a-z0-9_-]{3,})\b", normalizar(pregunta)
    )
    if coincidencia_codigo and not codigos:
        candidato = coincidencia_codigo.group(1).upper()
        if candidato not in {"QUE", "COMIENCE", "EMPIECE", "INICIE", "CONTENGA", "POR", "CON"}:
            codigos.append(candidato)
    return tuple(dict.fromkeys(codigos))


def _extraer_rango_precios(pregunta: str) -> tuple[float | None, float | None]:
    consulta = normalizar(pregunta)
    coincidencia = re.search(
        r"\b(?:entre|de)\s+(\d+(?:\.\d+)?)\s+(?:y|a)\s+(\d+(?:\.\d+)?)\b",
        consulta,
    )
    if coincidencia is None:
        return None, None
    return float(coincidencia.group(1)), float(coincidencia.group(2))


def _buscar_producto(
    pregunta: str, productos: list[dict[str, Any]]
) -> dict[str, Any] | None:
    coincidencias = buscar_productos_confiables(pregunta, productos)
    if not coincidencias:
        return None
    consulta = _normalizar_mencion(pregunta)
    for producto in coincidencias:
        nombre = _normalizar_mencion(producto["nombre"])
        codigo = normalizar(producto["codigo"])
        if _frase_en_consulta(codigo, consulta) or _frase_en_consulta(nombre, consulta):
            return producto
    return coincidencias[0] if len(coincidencias) == 1 else None


def _buscar_productos_mencionados(
    pregunta: str, productos: list[dict[str, Any]]
) -> tuple[dict[str, Any], ...]:
    consulta = _normalizar_mencion(pregunta)
    coincidencias = [
        producto
        for producto in productos
        if _frase_en_consulta(normalizar(producto["codigo"]), consulta)
        or _frase_en_consulta(_normalizar_mencion(producto["nombre"]), consulta)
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
        "anoche",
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
        "grado",
        "grados",
        "hacer",
        "hace",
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
        "manana",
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
        "semestre",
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
        "exporta",
        "exportar",
        "excel",
        "comparada",
        "comparadas",
        "comparado",
        "como",
        "van",
        "no",
        "han",
        "ver",
        "dime",
        "quisiera",
        "tipo",
        "tipos",
        "y",
        "junio",
        "cual",
        "cuales",
        "fueron",
        "entro",
        "entraron",
        "ingreso",
        "ingresos",
        "facturacion",
        "facturado",
        "factura",
        "facturas",
        "departamento",
        "departamentos",
        "comience",
        "empiece",
        "inicie",
        "contenga",
        "cuyo",
        "cuya",
        "cuyos",
        "cuyas",
        "compre",
        "compro",
        "comprado",
        "compramos",
        "vez",
        "promedio",
        "media",
    }
)


def _terminos_filtro_ventas(consulta: str) -> tuple[str, ...]:
    return tuple(
        palabra
        for palabra in _normalizar_consulta_catalogo(consulta).split()
        if palabra not in _PALABRAS_IGNORADAS_VENTAS
        and not palabra.isdigit()
        and len(palabra) > 1
    )


def _buscar_productos_por_terminos(
    terminos: tuple[str, ...],
    productos: list[dict[str, Any]],
    *,
    pregunta: str = "",
) -> tuple[dict[str, Any], ...]:
    medidas = _extraer_medidas_exactas(pregunta) if pregunta else ()
    medidas_set = set(medidas)
    terminos_filtrados = tuple(t for t in terminos if t not in medidas_set)
    formas_terminos = [
        (termino, _variantes_termino(termino)) for termino in terminos_filtrados
    ]
    terminos_set = set(terminos_filtrados)

    coincidencias = []
    for producto in productos:
        if medidas and not _producto_cumple_medidas(producto, medidas):
            continue
        if _es_falso_positivo_pintura(terminos_set, producto):
            continue
        palabras_producto = set(
            normalizar(
                f"{producto['nombre']} {producto.get('categoria', '')}"
            ).split()
        )
        if all(
            _token_coincide_vocabulario(
                variantes, palabras_producto, longitud_origen=len(termino)
            )
            for termino, variantes in formas_terminos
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
    consulta_normalizada = _normalizar_mencion(consulta)
    return any(
        _frase_en_consulta(normalizar(producto["codigo"]), consulta_normalizada)
        or _frase_en_consulta(
            _normalizar_mencion(producto["nombre"]), consulta_normalizada
        )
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


def _detectar_criterio_no_soportado(consulta: str) -> str | None:
    reglas = (
        ("exceso_stock", (r"\b(exceso de stock|sobrestock|sobre stock)\b",)),
        (
            "precio_desactualizado",
            (r"\bprecios?\s+desactualizados?\b",),
        ),
        (
            "rotacion_inventario",
            (r"\b(rotacion de inventario|rotacion)\b",),
        ),
        (
            "margen_utilidad",
            (r"\b(margen|utilidad|rentabilidad)\b",),
        ),
        (
            "valor_inventario",
            (
                r"\b(valor del inventario|vale el inventario|"
                r"dinero.*invertido.*inventario|inversion en inventario)\b",
            ),
        ),
        (
            "clientes_ventas",
            (r"\b(clientes? que mas compran|mejores clientes)\b",),
        ),
        (
            "cobros_formas_pago",
            (
                r"\b(formas? de pago|dinero.*cobro|se cobro|cobro en efectivo|"
                r"dinero cobrado)\b",
            ),
        ),
    )
    for codigo, patrones in reglas:
        if _coincide(consulta, *patrones):
            return codigo
    return None


def _detectar_saludo_o_ayuda(consulta: str) -> bool:
    if _coincide(
        consulta,
        r"\b(cemento|martillo|taladro|pintura|cable|tubo|stock|precio|"
        r"cuesta|vale|vend\w*|compr\w*|proveedor|agotad\w*)\b",
    ):
        return False
    return _coincide(
        consulta,
        r"^(hola|buenos dias|buenas tardes|buenas noches|ayuda|quien eres)\b",
        r"\b(que puedes hacer|como funciona|que datos tienes disponibles|"
        r"gracias eso es todo|menu de ayuda)\b",
    )


_SUFIJOS_TEMPORALES_PROVEEDOR = (
    r"\s+(?:en\s+)?(?:la\s+|el\s+)?ultim[oa]\s+(?:vez|compra|pedido)\b.*$",
    r"\s+(?:en\s+)?(?:el|este|del)\s+(?:ultim[oa]\s+)?"
    r"(?:mes|ano|semana|dia)\s*(?:pasado|anterior|actual|en\s+curso)?\b.*$",
    r"\s+(?:hoy|ayer|esta\s+semana|este\s+mes)\b.*$",
    r"\s+(?:durante|desde|hasta)\b.*$",
    r"\s+por\s+favor\b.*$",
)


def _limpiar_proveedor_extraido(texto: str) -> str | None:
    frase = texto.strip(" .,;:¿?¡!\"'")
    for patron in _SUFIJOS_TEMPORALES_PROVEEDOR:
        frase = re.sub(patron, "", frase).strip(" .,;:¿?¡!\"'")
    frase = re.sub(
        r"^(?:el|la|los|las)\s+(?:proveedor(?:es)?|empresa)\s+",
        "",
        frase,
    )
    frase = re.sub(r"^(?:proveedor(?:es)?|empresa)\s*:?\s*", "", frase)
    frase = frase.strip(" .,;:¿?¡!\"'")
    if len(frase) < 2 or not re.search(r"[a-z0-9]", frase):
        return None
    return frase


def _extraer_proveedor_compra(consulta: str) -> tuple[str | None, bool]:
    """Devuelve la frase del proveedor y si provino de «última compra de ...»."""
    coincidencia = re.search(
        r"\b(?:ultima|ultimo)\s+(?:compra|pedido)\b.*?\b(?:a|al|del?)\s+"
        r"proveedor(?:es)?\s+(.+)$",
        consulta,
    )
    if coincidencia is not None:
        return _limpiar_proveedor_extraido(coincidencia.group(1)), False

    coincidencia = re.search(
        r"\b(?:a|al|del?)\s+proveedor(?:es)?\s+(.+)$",
        consulta,
    )
    if coincidencia is not None:
        return _limpiar_proveedor_extraido(coincidencia.group(1)), False

    coincidencia = re.search(r"\bproveedor(?:es)?\s*:\s*(.+)$", consulta)
    if coincidencia is not None:
        return _limpiar_proveedor_extraido(coincidencia.group(1)), False

    coincidencia = re.search(
        r"\b(?:compre|compro|compramos|compraron|comprado|comprada|"
        r"comprados|compradas|adquir\w*|compra|compras|comprarle?|"
        r"pedimos?|pedi)\b.*?\b(?:a|al)\s+(.+)$",
        consulta,
    )
    if coincidencia is not None:
        return _limpiar_proveedor_extraido(coincidencia.group(1)), False

    coincidencia = re.search(
        r"\b(?:ultima|ultimo)\s+(?:compra|pedido)\b(?:\s+registrad[ao])?\s+"
        r"(?:de|del)\s+(.+)$",
        consulta,
    )
    if coincidencia is not None:
        return _limpiar_proveedor_extraido(coincidencia.group(1)), True
    return None, False


def _es_compra_de_producto(
    frase: str, pregunta: str, productos: list[dict[str, Any]]
) -> bool:
    terminos = _terminos_filtro_ventas(frase)
    if not terminos:
        return False
    return bool(
        _buscar_productos_por_terminos(terminos, productos, pregunta=pregunta)
    )


def _detectar_ultima_compra_proveedor(
    pregunta: str,
    consulta: str,
    productos: list[dict[str, Any]],
    corregidos: tuple[tuple[str, str], ...],
) -> DeteccionIntent | None:
    if not _coincide(
        consulta,
        r"\b(compra|compras|compre|compro|compramos|compraron|comprado|"
        r"comprada|comprados|compradas|adquir\w*|pedido|pedimos|pedi)\b",
    ):
        return None
    frase, desde_ultima_compra = _extraer_proveedor_compra(consulta)
    if not frase:
        return None
    if not _coincide(
        consulta,
        r"\b(ultim[oa]s?|productos?|articulos?|lista|listar|cual|cuales|"
        r"que|proveedor(?:es)?|compra|compras)\b",
    ):
        return None
    if desde_ultima_compra and _es_compra_de_producto(
        frase, pregunta, productos
    ):
        return None
    return DeteccionIntent(
        "ultima_compra_proveedor",
        proveedor_buscado=frase,
        terminos_corregidos=corregidos,
    )


_PALABRAS_FOCO_COMPRA_PROVEEDOR = frozenset(
    {
        "a",
        "adquirido",
        "adquirida",
        "adquirieron",
        "adquirio",
        "al",
        "cual",
        "cuales",
        "compra",
        "comprada",
        "compradas",
        "comprado",
        "comprados",
        "compramos",
        "compraron",
        "compras",
        "compraste",
        "compre",
        "compro",
        "comprarle",
        "de",
        "del",
        "distribuidor",
        "distribuidores",
        "distribuidora",
        "el",
        "empresa",
        "empresas",
        "en",
        "la",
        "las",
        "le",
        "les",
        "lo",
        "los",
        "nos",
        "para",
        "pedi",
        "pedido",
        "pedimos",
        "proveedor",
        "proveedores",
        "que",
        "quien",
        "quienes",
        "se",
        "vendida",
        "vendidas",
        "vendido",
        "vendidos",
        "vendieron",
        "vendio",
    }
)


def _detectar_proveedor_compra_periodo(
    pregunta: str,
    consulta: str,
    productos: list[dict[str, Any]],
    corregidos: tuple[tuple[str, str], ...],
) -> DeteccionIntent | None:
    """Detecta a quien se compro o quien nos vendio un producto."""
    if not _coincide(
        consulta,
        r"\b(?:(?:a|de|para)\s+)?(?:quien(?:es)?|"
        r"(?:que|cual(?:es)?)\s+(?:proveedor(?:es)?|empresa|"
        r"distribuidor(?:a|es)?))\b",
    ):
        return None
    if not _coincide(
        consulta,
        r"\b(?:compra\w*|compre\w*|compro\w*|adquir\w*|pedi\w*|"
        r"vendio|vendieron|vendid[oa]s?|vendier\w*)\b",
    ):
        return None
    terminos = tuple(
        termino
        for termino in _terminos_filtro_ventas(pregunta)
        if termino not in _PALABRAS_FOCO_COMPRA_PROVEEDOR
    )
    if not terminos:
        return DeteccionIntent(
            "proveedor_compra_periodo",
            terminos_corregidos=corregidos,
        )
    consulta_sin_ultima_compra = re.sub(
        r"\b(?:la\s+)?ultim[oa]\s+(?:vez|compra(?:\s+registrada)?)\b",
        " ",
        consulta,
    )
    clave = (
        "proveedor_compra_periodo"
        if _menciona_periodo(consulta_sin_ultima_compra)
        else "ultima_compra_producto"
    )
    terminos = _corregir_terminos_catalogo(terminos, productos)
    coincidencias = _buscar_productos_por_terminos(
        terminos, productos, pregunta=pregunta
    )
    if not coincidencias:
        coincidencias = _buscar_productos_por_terminos(
            terminos, productos, pregunta=" ".join(terminos)
        )
    return DeteccionIntent(
        clave,
        producto=coincidencias[0] if len(coincidencias) == 1 else None,
        productos=tuple(coincidencias),
        terminos_corregidos=corregidos,
        filtro_producto=" ".join(terminos) or None,
    )


def _detectar_fecha_compra_producto(
    pregunta: str,
    consulta: str,
    productos: list[dict[str, Any]],
    corregidos: tuple[tuple[str, str], ...],
) -> DeteccionIntent | None:
    solicita_fecha = _coincide(
        consulta,
        r"\b(cuando|fecha|dia|momento)\b",
        r"\b(?:ultima|ultimo)\s+(?:vez|compra)\b",
        r"\bcompra\s+(?:mas\s+)?reciente\b",
    )
    solicita_compra = _coincide(
        consulta,
        r"\b(?:compr\w*|adquir\w*|ped\w*|solicit\w*)\b",
    )
    solicita_cantidad = _coincide(
        consulta,
        r"\b(cantidad|cantidades|cuanto|cuanta|cuantos|cuantas|unidades)\b",
    )
    if not solicita_fecha or not solicita_compra or solicita_cantidad:
        return None

    terminos_foco = _PALABRAS_FOCO_COMPRA_PROVEEDOR | {
        "cuando",
        "fecha",
        "fechas",
        "momento",
        "reciente",
        "recientes",
        "mas",
    }
    terminos = tuple(
        termino
        for termino in _terminos_filtro_ventas(pregunta)
        if termino not in terminos_foco
        and not re.match(r"^(?:compr|adquir|ped|solicit)", termino)
    )
    if not terminos:
        return None

    terminos = _corregir_terminos_catalogo(terminos, productos)
    coincidencias = _buscar_productos_por_terminos(
        terminos, productos, pregunta=pregunta
    )
    if not coincidencias:
        coincidencias = _buscar_productos_por_terminos(
            terminos, productos, pregunta=" ".join(terminos)
        )
    return DeteccionIntent(
        "ultima_compra_producto",
        producto=coincidencias[0] if len(coincidencias) == 1 else None,
        productos=tuple(coincidencias),
        terminos_corregidos=corregidos,
        filtro_producto=" ".join(terminos),
    )


def _detectar_cantidad_tipos_producto(
    pregunta: str,
    productos: list[dict[str, Any]],
    corregidos: tuple[tuple[str, str], ...],
) -> DeteccionIntent | None:
    consulta = normalizar(pregunta)
    if not _coincide(
        consulta,
        r"\b(?:cuant[oa]s?|cantidad|numero)\b.*"
        r"\b(?:tipos?|variedades|modelos|referencias)\b",
        r"\b(?:que|cuales)\s+(?:tipos?|variedades|modelos|referencias)\b",
    ):
        return None

    palabras_contexto = {
        "cantidad",
        "cuanto",
        "cuantos",
        "cuanta",
        "cuantas",
        "numero",
        "tipos",
        "tipo",
        "variedades",
        "variedad",
        "modelos",
        "modelo",
        "referencias",
        "referencia",
        "tenemos",
        "hay",
        "existe",
        "existen",
        "manejamos",
        "manejan",
        "vendemos",
        "disponemos",
        "disponible",
        "disponibles",
        "contamos",
        "catalogo",
        "que",
        "cuales",
    }
    terminos = tuple(
        termino
        for termino in _terminos_filtro_ventas(pregunta)
        if termino not in palabras_contexto
    )
    if not terminos:
        return None

    terminos = _corregir_terminos_catalogo(terminos, productos)
    coincidencias = _buscar_productos_por_terminos(
        terminos, productos, pregunta=pregunta
    )
    if not coincidencias:
        coincidencias = _buscar_productos_por_terminos(
            terminos, productos, pregunta=" ".join(terminos)
        )
    productos_unicos = {
        producto["codigo"]: producto for producto in coincidencias
    }
    return DeteccionIntent(
        "cantidad_tipos_producto",
        productos=tuple(productos_unicos.values()),
        terminos_corregidos=corregidos,
        filtro_producto=" ".join(terminos),
    )


def _detectar_consulta_multiple(
    consulta: str,
    pregunta: str,
    productos: list[dict[str, Any]],
    corregidos: tuple[tuple[str, str], ...],
) -> DeteccionIntent | None:
    faceta_precio = _coincide(
        consulta, r"\b(cuesta|precio|vale|iva)\b"
    )
    faceta_stock = _coincide(
        consulta, r"\b(stock|existencias?|queda|quedan|hay)\b"
    )
    faceta_ventas = _coincide(
        consulta, r"\b(vend\w*|ventas?)\b"
    )
    activas = tuple(
        nombre
        for nombre, activa in (
            ("precio", faceta_precio),
            ("stock", faceta_stock),
            ("ventas", faceta_ventas),
        )
        if activa
    )
    if len(activas) < 2:
        return None
    primarios, _ = extraer_terminos_producto(pregunta)
    coincidencias = buscar_productos_confiables(pregunta, productos)
    if not coincidencias and not primarios:
        return None
    return DeteccionIntent(
        "consulta_multiple_producto",
        producto=coincidencias[0] if len(coincidencias) == 1 else None,
        productos=tuple(coincidencias),
        terminos_corregidos=corregidos,
        filtro_producto=" ".join(primarios) or None,
        subintenciones=activas,
    )


def detectar(
    pregunta: str, productos: list[dict[str, Any]]
) -> DeteccionIntent | None:
    """Devuelve el intent y las entidades que coinciden con el catalogo local."""
    consulta, corregidos = _normalizar_con_tolerancia(pregunta)
    consulta_sin_espacios = consulta.replace(" ", "")

    if _coincide(
        consulta,
        r"\b(monto (?:del )?sistema|venta en efectivo usd)\b",
    ):
        return None

    if _detectar_saludo_o_ayuda(consulta):
        return DeteccionIntent("saludo_ayuda", terminos_corregidos=corregidos)

    if _coincide(
        consulta,
        r"\b(corte de los datos|fecha de corte|cuando se actualizo|"
        r"ultima actualizacion|que tan actualizados)\b",
    ):
        return DeteccionIntent("corte_datos", terminos_corregidos=corregidos)

    criterio = _detectar_criterio_no_soportado(consulta)
    if criterio is not None:
        return DeteccionIntent(
            "criterio_no_disponible",
            terminos_corregidos=corregidos,
            criterio_no_soportado=criterio,
        )

    cantidad_tipos = _detectar_cantidad_tipos_producto(
        pregunta, productos, corregidos
    )
    if cantidad_tipos is not None:
        return cantidad_tipos

    if _coincide(
        consulta,
        r"\b(por debajo del stock minimo|bajo el minimo|bajo minimo|"
        r"debo reponer|que productos.*reponer|debo pedir|"
        r"recomiendas.*comprar.*reponer|cuesta reponer|que debo comprar)\b",
    ):
        return DeteccionIntent("stock_bajo", terminos_corregidos=corregidos)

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

    if _coincide(
        consulta,
        r"\bventas?\b.*\b(en|expresad[oa]s? en)\s+(bolivares|bs)\b",
        r"\b(en|expresad[oa]s? en)\s+(bolivares|bs)\b.*\bventas?\b",
    ):
        return DeteccionIntent("ventas_periodo", terminos_corregidos=corregidos)

    if _coincide(
        consulta,
        r"\b(segundo|2(?:do|da|o|a))\b.*\bmas vendid[oa]s?\b",
    ):
        return DeteccionIntent(
            "producto_segundo_mas_vendido",
            terminos_corregidos=corregidos,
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
        and not _coincide(consulta, r"\b(cuesta|precio|vale)\b")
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

    multiple = _detectar_consulta_multiple(
        consulta, pregunta, productos, corregidos
    )
    if multiple is not None:
        return multiple

    proveedor_compra = _detectar_proveedor_compra_periodo(
        pregunta, consulta, productos, corregidos
    )
    if proveedor_compra is not None:
        return proveedor_compra

    # Proveedores y compras.
    compra_proveedor = _detectar_ultima_compra_proveedor(
        pregunta, consulta, productos, corregidos
    )
    if compra_proveedor is not None:
        return compra_proveedor

    fecha_compra = _detectar_fecha_compra_producto(
        pregunta, consulta, productos, corregidos
    )
    if fecha_compra is not None:
        return fecha_compra

    if (
        not _coincide(consulta, r"\bultima compra(?: registrada)?\b$")
        and _coincide(
            consulta,
            r"\b(ultima|ultimo)\b.*\b(comprad[oa]|compra)\b",
            r"\b(comprad[oa]|compre|compro|compramos)\b.*\b(ultima vez|ultima|ultimo)\b",
            r"\bultima compra\b.*\bde\b",
        )
    ):
        coincidencias_compra = buscar_productos_confiables(pregunta, productos)
        primarios_compra, secundarios_compra = extraer_terminos_producto(pregunta)
        terminos_compra = tuple(
            t for t in (primarios_compra + secundarios_compra)
            if t not in {
                "compra", "compras", "comprado", "comprada", "compre",
                "compro", "compramos", "vez", "fue", "registrada", "registrado",
            }
        )
        if not coincidencias_compra and terminos_compra:
            coincidencias_compra = list(
                _buscar_productos_por_terminos(
                    terminos_compra, productos, pregunta=pregunta
                )
            )
        if coincidencias_compra or terminos_compra:
            return DeteccionIntent(
                "ultima_compra_producto",
                producto=coincidencias_compra[0] if len(coincidencias_compra) == 1 else None,
                productos=tuple(coincidencias_compra),
                terminos_corregidos=corregidos,
                filtro_producto=" ".join(terminos_compra) or None,
            )

    if _coincide(
        consulta,
        r"\b(cuant[oa]s?.*compr\w*|ultima compra|compras? del?\b|compras? este|"
        r"compras? mes|compras? ayer|compras? semana|que compras|que se compro|"
        r"cuanto gastamos en compras?)\b",
    ):
        return DeteccionIntent(
            "compras_periodo", terminos_corregidos=corregidos
        )

    if _coincide(
        consulta,
        r"\b(cuales son los proveedores|proveedores registrados|lista de proveedores|listar proveedores)\b",
    ):
        return DeteccionIntent(
            "proveedores_lista", terminos_corregidos=corregidos
        )

    if _coincide(
        consulta,
        r"\b(proveedor|proveedores|a que proveedor|que productos compramos a|"
        r"quien nos vende|que proveedor vende)\b",
    ):
        primarios, _ = extraer_terminos_producto(pregunta)
        coincidencias = buscar_productos_confiables(pregunta, productos)
        return DeteccionIntent(
            "proveedor_producto",
            producto=coincidencias[0] if len(coincidencias) == 1 else None,
            productos=tuple(coincidencias),
            terminos_corregidos=corregidos,
            filtro_producto=" ".join(primarios) or None,
        )

    # Analítica de ventas calculable sobre la copia DBISAM.
    if _coincide(
        consulta,
        r"\b(compar\w*|comparacion)\b.*\b(ventas?|vend\w*|mes|periodo)\b",
        r"\b(ventas?|vend\w*)\b.*\b(compar\w*|frente a)\b",
    ):
        return DeteccionIntent(
            "comparacion_ventas_periodos", terminos_corregidos=corregidos
        )

    if es_consulta_sin_ventas(pregunta):
        return DeteccionIntent(
            "productos_sin_ventas_periodo", terminos_corregidos=corregidos
        )

    if _coincide(consulta, r"\b(ultima venta|ultimo comprobante|ultima factura)\b"):
        return DeteccionIntent("ultima_venta", terminos_corregidos=corregidos)

    if _coincide(
        consulta,
        r"\b(venta mas alta|mayor factura|factura mas alta)\b",
    ):
        return DeteccionIntent(
            "venta_mas_alta_periodo", terminos_corregidos=corregidos
        )

    if _coincide(
        consulta,
        r"\b(venta mas baja|menor factura|factura mas baja)\b",
    ):
        return DeteccionIntent(
            "venta_mas_baja_periodo", terminos_corregidos=corregidos
        )

    if _coincide(
        consulta,
        r"\b(ticket promedio|promedio de venta|venta diaria promedio|"
        r"promedio (?:de )?ventas|venta promedio|media de ventas)\b",
        r"\b(promedio|media)\b.*\b(ventas?|facturacion)\b.*\b(dia|diario|diaria)\b",
        r"\b(promedio|media)\b.*\b(dia|diario|diaria)\b.*\b(ventas?|facturacion)\b",
    ):
        return DeteccionIntent(
            "ticket_promedio_periodo", terminos_corregidos=corregidos
        )

    if _coincide(
        consulta,
        r"\b(que categoria vend\w* mas|categoria que mas vend\w*|"
        r"categoria mas vendida)\b",
    ):
        return DeteccionIntent(
            "categoria_mas_vendida", terminos_corregidos=corregidos
        )

    if _coincide(
        consulta,
        r"\b(top|ranking)\b.*\b(mas|menos)\b.*\b(vendid\w*)\b",
    ):
        limite = _extraer_limite(pregunta)
        return DeteccionIntent(
            "productos_mas_vendidos",
            terminos_corregidos=corregidos,
            limite=5 if limite is None else limite,
        )

    # Precios e IVA.
    if _coincide(consulta, r"\b(producto|articulo)?\s*mas car[oa]\b"):
        return DeteccionIntent(
            "producto_mas_caro", terminos_corregidos=corregidos
        )

    if _coincide(consulta, r"\b(producto|articulo)?\s*mas barat[oa]\b"):
        return DeteccionIntent(
            "producto_mas_barato", terminos_corregidos=corregidos
        )

    if _coincide(
        consulta,
        r"\b(cuestan|valen|precio|precios)\b.*\b(entre|de)\b.*\d+.*\b(y|a)\b.*\d+",
    ):
        pmin, pmax = _extraer_rango_precios(pregunta)
        return DeteccionIntent(
            "productos_rango_precio",
            terminos_corregidos=corregidos,
            precio_minimo=pmin,
            precio_maximo=pmax,
        )

    if _coincide(
        consulta,
        r"\b(productos?|articulos?)\b.*\b(iva|impuesto)\b",
        r"\b(iva|impuesto)\b.*\b(productos?|articulos?)\b",
    ):
        return DeteccionIntent("productos_iva", terminos_corregidos=corregidos)

    patron_precio = _coincide(
        consulta,
        r"\b(cuesta|cuestan|precio|precios|vale|valen|sale|salen|iva|impuesto)\b",
        r"\bcuanto esta\b",
        r"\ba\s+como\s+(?:esta|estan|sale|salen)\b",
        r"\ba\s+cuanto\s+(?:esta|estan|sale|salen)\b",
    )
    if (
        not patron_precio
        and re.search(r"\bcuanto\s+es\b", consulta)
        and not _coincide(
            consulta,
            r"\b(stock|existencias?|quedan?|queda|hay|unidades|"
            r"vend\w*|ventas?)\b",
        )
    ):
        patron_precio = True
    if patron_precio:
        codigos = _extraer_codigos_explicitos(pregunta)
        coincidencias = buscar_productos_confiables(pregunta, productos)
        primarios, _ = extraer_terminos_producto(pregunta)
        return DeteccionIntent(
            "precio_producto",
            producto=coincidencias[0] if len(coincidencias) == 1 else None,
            productos=tuple(coincidencias),
            terminos_corregidos=corregidos,
            filtro_producto=" ".join(primarios) or None,
            codigo_buscado=codigos[0] if codigos and not coincidencias else None,
        )

    # Categorías y marcas explícitas.
    if _coincide(
        consulta,
        r"\b(cuantas categorias|que categorias|lista las categorias|cuales categorias|"
        r"cuantos departamentos|que departamentos|lista los departamentos|cuales departamentos)\b",
    ):
        return DeteccionIntent(
            "listar_categorias", terminos_corregidos=corregidos
        )

    if _coincide(
        consulta,
        r"\b(que marcas|cuales marcas|marcas de|marcas hay|"
        r"marcas registradas|marcas manejan|lista las marcas|"
        r"listar marcas)\b",
    ):
        marca = _buscar_marca(pregunta, productos)
        if marca is None:
            return DeteccionIntent(
                "listar_marcas", terminos_corregidos=corregidos
            )
        primarios, _ = extraer_terminos_producto(pregunta)
        return DeteccionIntent(
            "productos_marca",
            marca=marca,
            terminos_corregidos=corregidos,
            filtro_producto=" ".join(primarios) or None,
        )

    # Atributos de un producto concreto (categoría o marca).
    producto_atributo = _buscar_producto(pregunta, productos)
    if producto_atributo is not None:
        if _coincide(consulta, r"\b(categoria|familia|rubro)\b"):
            return DeteccionIntent(
                "categoria_producto",
                producto=producto_atributo,
                terminos_corregidos=corregidos,
            )
        if _coincide(consulta, r"\b(marca|fabricante)\b"):
            return DeteccionIntent(
                "marca_producto",
                producto=producto_atributo,
                terminos_corregidos=corregidos,
            )

    # Listado por marca mencionada sin la palabra «marca».
    marca_mencionada = _buscar_marca(pregunta, productos)
    if marca_mencionada and _coincide(
        consulta,
        r"\b(productos?|articulos?|catalogo|lista|listar|muestrame|dame|"
        r"que|cuales|vende|venden)\b",
    ):
        primarios, _ = extraer_terminos_producto(pregunta)
        return DeteccionIntent(
            "productos_marca",
            marca=marca_mencionada,
            terminos_corregidos=corregidos,
            filtro_producto=" ".join(primarios) or None,
        )

    # Ventas por período / producto.
    if _coincide(
        consulta,
        r"\b(exporta|exportar)\b.*\bventas\b",
        r"\binforme en excel\b",
    ):
        return DeteccionIntent(
            "productos_vendidos_periodo",
            terminos_corregidos=corregidos,
        )

    patron_codigo = _extraer_patron_codigo(pregunta)
    if patron_codigo is not None:
        modo_cod, valor_cod = patron_codigo
        coincidencias_pref = tuple(
            _filtrar_productos_por_patron_codigo(modo_cod, valor_cod, productos)
        )
        if _coincide(consulta, r"\b(vend\w*|ventas?|unidades|facturas?)\b"):
            return DeteccionIntent(
                "productos_vendidos_periodo",
                productos=coincidencias_pref,
                terminos_corregidos=corregidos,
                codigo_buscado=f"{modo_cod}:{valor_cod}",
                filtro_producto=f"codigo {modo_cod} {valor_cod}",
            )
        return DeteccionIntent(
            "consultar_producto",
            producto=coincidencias_pref[0] if len(coincidencias_pref) == 1 else None,
            productos=coincidencias_pref,
            terminos_corregidos=corregidos,
            codigo_buscado=f"{modo_cod}:{valor_cod}",
            filtro_producto=valor_cod,
        )

    codigos_explicitos = _extraer_codigos_explicitos(pregunta)
    if (
        codigos_explicitos
        and _coincide(consulta, r"\b(vend\w*|ventas?|unidades)\b")
        and not _buscar_productos_mencionados(pregunta, productos)
    ):
        return DeteccionIntent(
            "ventas_producto_periodo",
            terminos_corregidos=corregidos,
            codigo_buscado=", ".join(codigos_explicitos),
        )

    if (
        _menciona_periodo(consulta)
        and _coincide(
            consulta,
            r"\b(cuanto|total|importe)\b.*\b(vend\w*|ventas?|factur\w*|recaud\w*|ingres\w*)\b",
        )
        and not _coincide(consulta, *PATRONES_POR_INTENT["ventas_hoy"])
        and not _coincide(consulta, *PATRONES_POR_INTENT["ventas_mes"])
    ):
        return DeteccionIntent(
            "ventas_periodo",
            terminos_corregidos=corregidos,
        )

    terminos_filtro = _terminos_filtro_ventas(pregunta)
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
                terminos_filtro, productos, pregunta=pregunta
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

    if _coincide(
        consulta,
        r"^(cuales son los productos mas vendidos|productos mas vendidos)\b",
    ):
        return DeteccionIntent(
            "productos_mas_vendidos",
            terminos_corregidos=corregidos,
            limite=_extraer_limite(pregunta) or 5,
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
                return DeteccionIntent(
                    clave,
                    terminos_corregidos=corregidos,
                    stock_minimo=-15.0,
                    stock_maximo=15.0,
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
                marca_encontrada = _buscar_marca(pregunta, productos)
                primarios, _ = extraer_terminos_producto(pregunta)
                return DeteccionIntent(
                    "productos_marca",
                    marca=marca_encontrada,
                    terminos_corregidos=corregidos,
                    filtro_producto=" ".join(primarios) or None,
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

    # Código explícito sin coincidencia en inventario.
    if codigos_explicitos and _coincide(
        consulta, r"\b(stock|existencias?|disponibles?|queda|quedan|hay|codigo)\b"
    ):
        coincidencias_cod = _buscar_productos_mencionados(pregunta, productos)
        if not coincidencias_cod:
            return DeteccionIntent(
                "stock_producto",
                terminos_corregidos=corregidos,
                codigo_buscado=", ".join(codigos_explicitos),
            )

    # Categoría registrada o consulta de categoría explícita.
    categoria = extraer_categoria_stock(consulta)
    codigo_explicito = any(
        _frase_en_consulta(normalizar(producto["codigo"]), consulta)
        for producto in productos
    )
    coincidencias_prod = buscar_productos_confiables(pregunta, productos)
    menciona_categoria_literal = _coincide(consulta, r"\bcategoria\b")
    categoria_existe = bool(
        categoria and productos_por_categoria(categoria, productos)
    )
    if (
        categoria
        and not codigo_explicito
        and not codigos_explicitos
        and not _coincide(consulta, r"\b(vend\w*|ventas?|factur\w*)\b")
        and (
            menciona_categoria_literal
            or categoria_existe
            or not coincidencias_prod
        )
    ):
        return DeteccionIntent(
            "stock_categoria",
            terminos_corregidos=corregidos,
            categoria=categoria,
        )

    producto = _buscar_producto(pregunta, productos)
    marca = _buscar_marca(pregunta, productos)

    if _coincide(consulta, *PATRONES_POR_INTENT["stock_marca"]):
        primarios, _ = extraer_terminos_producto(pregunta)
        return DeteccionIntent(
            "stock_marca",
            producto,
            marca,
            corregidos,
            filtro_producto=" ".join(primarios) or None,
        )

    if producto:
        if _coincide(
            consulta,
            r"\b(hoy|dia de hoy|esta manana|hoy en la manana)\b",
        ) and _coincide(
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
        if _menciona_periodo(consulta) and _coincide(
            consulta,
            r"\b(stock|existencias?|disponibles?|qued[ao][n]?|quedaba[n]?|quedaron|habia|hubo|"
            r"exist[ia][n]?|existio|existieron|tenia[n]?|teniamos|tuvo|tuvieron|tuvimos|"
            r"sobr[oa][n]?|sobraba[n]?|sobraron|restaba[n]?|resto|hay|unidades)\b",
        ):
            return DeteccionIntent(
                "stock_producto_fecha",
                producto=producto,
                productos=(producto,),
                marca=marca,
                terminos_corregidos=corregidos,
            )
        if _coincide(
            consulta,
            r"\b(stock|existencias?|disponibles?|quedan|queda|hay|unidades|tienen|tienes|venden|busco)\b",
        ):
            return DeteccionIntent("stock_producto", producto, marca, corregidos)

    # Stock histórico por fecha puntual para producto o familia.
    if (
        _menciona_periodo(consulta)
        and not _coincide(
            consulta,
            r"\b(vend\w*|ventas?|factur\w*|compr\w*|cost\w*|cuest\w*|preci\w*|valor\w*)\b",
        )
        and _coincide(
            consulta,
            r"\b(quedaba[n]?|quedo|quedaron|habia|hubo|existia[n]?|existio|existieron|"
            r"tenia[n]?|teniamos|tuvo|tuvieron|tuvimos|sobro|sobraron|sobraba[n]?|"
            r"restaba[n]?|resto)\b",
            r"\b(stock|existencias?|disponibles?|quedan|queda)\b",
            r"^(?:cuant[oa]s?|que cantidad)\b",
        )
    ):
        primarios, secundarios = extraer_terminos_producto(pregunta)
        termino = " ".join(primarios or secundarios)
        if termino or coincidencias_prod:
            return DeteccionIntent(
                "stock_producto_fecha",
                producto=coincidencias_prod[0] if len(coincidencias_prod) == 1 else None,
                productos=tuple(coincidencias_prod),
                terminos_corregidos=corregidos,
                filtro_producto=termino or None,
            )

    # Búsqueda natural de productos (plurales, sinónimos, disponibilidad, código).
    if _coincide(
        consulta,
        r"\b(tienen|tienes|venden|busco|busca|hay|stock|existencias?|disponibles?|queda|quedan|quedaba|quedaban|unidades)\b",
        r"\bquiero saber sobre\b",
        r"\bcual es el codigo\b",
    ):
        primarios, secundarios = extraer_terminos_producto(pregunta)
        termino = " ".join(primarios or secundarios)
        if termino or coincidencias_prod:
            return DeteccionIntent(
                "consultar_producto",
                producto=coincidencias_prod[0] if len(coincidencias_prod) == 1 else None,
                productos=tuple(coincidencias_prod),
                terminos_corregidos=corregidos,
                filtro_producto=termino or None,
            )

    if marca and _coincide(consulta, *PATRONES_POR_INTENT["stock_marca"]):
        return DeteccionIntent("stock_marca", producto, marca, corregidos)

    if _coincide(
        consulta,
        r"\b(unidades)\b.*\b(vend\w*|ventas?)\b.*\b(hoy|dia de hoy)\b",
        r"\b(vend\w*|ventas?)\b.*\b(producto|unidades)\b.*\b(hoy|dia de hoy)\b",
        r"\b(unidades)\b.*\b(vend\w*|ventas?)\b.*\b(esta manana|hoy en la manana)\b",
        r"\b(vend\w*|ventas?)\b.*\b(producto|unidades)\b.*\b(esta manana|hoy en la manana)\b",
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
            and not _coincide(
                consulta,
                r"\b(enero|febrero|marzo|abril|mayo|junio|julio|agosto|"
                r"septiembre|octubre|noviembre|diciembre)\b",
            )
            and not _coincide(
                consulta, r"\b\d{1,2}\s+\d{1,2}\s+(?:\d{2}|\d{4})\b"
            )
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
            if intent.clave in {
                "transacciones_periodo",
                "transacciones_hoy",
                "transacciones_mes",
            }:
                m_dep = re.search(
                    r"\b(?:departamento|categoria)\s+(?:de\s+)?([a-z0-9\s]+)$",
                    consulta,
                )
                categoria_filtro: str | None = None
                prods_filtro: tuple[dict[str, Any], ...] = ()
                filtro_texto: str | None = None
                if m_dep:
                    cat_cand = m_dep.group(1).strip()
                    prods_cat = tuple(productos_por_categoria(cat_cand, productos))
                    if prods_cat:
                        categoria_filtro = cat_cand
                        prods_filtro = prods_cat
                        filtro_texto = cat_cand
                if not prods_filtro:
                    terminos_tx = _terminos_filtro_ventas(pregunta)
                    if terminos_tx:
                        prods_cat = tuple(
                            productos_por_categoria(" ".join(terminos_tx), productos)
                        )
                        if prods_cat:
                            categoria_filtro = " ".join(terminos_tx)
                            prods_filtro = prods_cat
                        else:
                            prods_filtro = _buscar_productos_por_terminos(
                                terminos_tx, productos, pregunta=pregunta
                            )
                        filtro_texto = " ".join(terminos_tx)
                if filtro_texto is not None:
                    return DeteccionIntent(
                        intent.clave,
                        producto,
                        marca,
                        corregidos,
                        categoria=categoria_filtro,
                        productos=prods_filtro,
                        filtro_producto=filtro_texto,
                    )
            return DeteccionIntent(intent.clave, producto, marca, corregidos)

    # Un código de producto suelto («A-1», «código A-1») abre su ficha.
    if codigos_explicitos:
        coincidencias_codigo = _buscar_productos_mencionados(
            pregunta, productos
        )
        if coincidencias_codigo:
            return DeteccionIntent(
                "consultar_producto",
                producto=(
                    coincidencias_codigo[0]
                    if len(coincidencias_codigo) == 1
                    else None
                ),
                productos=coincidencias_codigo,
                terminos_corregidos=corregidos,
                filtro_producto=" ".join(codigos_explicitos),
            )
    return None
