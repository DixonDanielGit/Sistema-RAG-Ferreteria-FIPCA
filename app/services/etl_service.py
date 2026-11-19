"""Extraccion, normalizacion y carga de catalogos de proveedores."""

from __future__ import annotations

import csv
import hashlib
import io
import itertools
import json
import logging
import os
import re
import time
import shutil
import subprocess
import tempfile
import unicodedata
import uuid
import zipfile
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Iterable
from xml.etree.ElementTree import ParseError

import pymupdf
from docx import Document
from docx.opc.exceptions import PackageNotFoundError
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.config import get_settings
from app.db.session import BaseDeDatosNoDisponible
from app.models import inventario as inventario_model
from psycopg2 import Error as ErrorPostgres

logger = logging.getLogger("ferreteria.etl")

EXTENSIONES_PERMITIDAS = frozenset({".pdf", ".xlsx", ".docx", ".txt"})
MAX_ARCHIVO_MB = 100
MAX_ARCHIVO_BYTES = MAX_ARCHIVO_MB * 1024 * 1024


def _limite_positivo(nombre: str, defecto: int) -> int:
    """Lee un limite entero del entorno, ignorando valores invalidos."""
    valor = os.getenv(nombre, "").strip()
    if not valor:
        return defecto
    try:
        numero = int(valor)
    except ValueError:
        return defecto
    return numero if numero > 0 else defecto


# Archivos por lote de ingesta. Se puede ampliar por entorno para lotes
# grandes de catalogos.
MAX_ARCHIVOS_INGESTA = _limite_positivo("ETL_MAX_ARCHIVOS", 50)
# Filas de catalogo (productos u ofertas) por archivo. Se puede ampliar por
# entorno para proveedores con listados muy extensos.
MAX_FILAS_ARCHIVO = _limite_positivo("ETL_MAX_FILAS_ARCHIVO", 20_000)
# Techo de lineas de texto que se recorren al parsear un PDF o un TXT. Un PDF
# grande produce muchas mas lineas que productos, asi que este guardavias es
# mucho mas alto que MAX_FILAS_ARCHIVO y evita rechazar catalogos validos.
MAX_LINEAS_TEXTO_ARCHIVO = _limite_positivo("ETL_MAX_LINEAS_TEXTO", 1_000_000)
MAX_PAGINAS_PDF = _limite_positivo("ETL_MAX_PAGINAS_PDF", 500)
MAX_PAGINAS_DOCX = _limite_positivo("ETL_MAX_PAGINAS_DOCX", 500)
TIEMPO_MAXIMO_PAGINACION_DOCX_SEGUNDOS = 120
MAX_ENTRADAS_ZIP = 500
MAX_DESCOMPRIMIDO_ZIP = 100 * 1024 * 1024
MAX_RAZON_COMPRESION = 100
MAX_DETALLE = 4000
MAX_ERRORES_DETALLE = 20

# La cabecera de PDF/XLSX/DOCX es obligatoria. TXT puede usar el orden indicado
# en la documentacion cuando no contiene una cabecera reconocible.
TXT_COLUMNAS_POSICIONALES = ("codigo", "nombre", "precio", "descripcion", "marca")

# Campos que todo catalogo deberia traer. La extraccion en memoria siempre
# devuelve esta forma, con ``None`` donde el archivo no trajo el dato, para que
# se pueda revisar columna por columna sin adivinar el origen de cada ficha.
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

SINONIMOS = {
    "codigo": {
        "codigo", "cod", "sku", "referencia", "ref", "item", "itemnumber",
        "productcode", "code",
    },
    "nombre": {"nombre", "producto", "articulo", "product", "name"},
    "precio": {
        "precio", "preciounitario", "precioventa", "pvp", "costo", "cost",
        "price", "unitprice",
    },
    "marca": {"marca", "fabricante", "brand", "manufacturer"},
    "descripcion": {"descripcion", "description", "detalle", "observacion", "notes"},
    "presentacion": {
        "presentacion",
        "empaque",
        "undpemp",
        "pemp",
        "ndpemp",
        "unidadesporem",
        "unidadesporempaque",
        "porempaque",
    },
    "descuentos": {"descuento", "descuentos", "discount", "discounts"},
    "iva": {"iva", "impuesto", "porcentajeiva", "tasaiva", "tax"},
    "iva_incluido": {"ivaincluido", "incluyeiva", "precioconiva"},
    "cantidad_disponible_proveedor": {
        "cantidaddisponibleproveedor",
        "cantidaddisp",
        "cantidaddisponible",
        "disponibilidadproveedor",
        "qtyavailable",
    },
    "politica_ventas": {"politicaventas", "condicionesventa", "politicacomercial"},
    "proveedor": {"proveedor", "supplier", "vendor", "distribuidor"},
    "telefono": {"telefono", "telefono_proveedor", "phone", "contacto"},
    "correo": {"correo", "correo_proveedor", "email", "e_mail", "mail"},
    "moneda": {"moneda", "currency", "divisa"},
}
_POR_SINONIMO = {
    sinonimo: campo
    for campo, sinonimos in SINONIMOS.items()
    for sinonimo in sinonimos
}


class ErrorIngesta(ValueError):
    """Error de formato o contenido que debe aislarse a un archivo."""


class CabeceraIngestaAusente(ErrorIngesta):
    """La hoja o tabla no contiene una cabecera de productos reconocible."""


class ArchivoSinFilasValidas(ErrorIngesta):
    """Todas las filas del catalogo fallaron la validacion."""

    def __init__(self, cantidad: int, detalle: str) -> None:
        self.filas_error = cantidad
        super().__init__(detalle)


class SeleccionPrecioRequerida(ErrorIngesta):
    """El catalogo tiene varias columnas de precio y requiere confirmacion."""

    def __init__(self, opciones: list[dict[str, Any]]) -> None:
        self.opciones = opciones
        super().__init__("Seleccione la columna de precio que desea importar")


@dataclass
class _PaginaPlana:
    """Datos pre-extraidos de una pagina de PDF, sin depender de pdfplumber.

    Se obtienen abriendo el PDF una sola vez con PyMuPDF (fitz). Todas las
    estrategias de extraccion consumen esta estructura, evitando las 5-7
    aperturas del archivo que ocurrian al usar pdfplumber + pypdf.
    """
    texto: str = ""
    palabras: list[dict[str, Any]] = field(default_factory=list)
    rects: list[dict[str, Any]] = field(default_factory=list)
    lines: list[dict[str, Any]] = field(default_factory=list)
    # Dibujos crudos de PyMuPDF (get_drawings). Se guardan aparte de
    # ``rects``/``lines`` para poder leer las tarjetas enmarcadas y las
    # rejillas de los catalogos, sin alterar las estrategias que ya existen.
    dibujos: list[dict[str, Any]] = field(default_factory=list)


def _palabras_a_texto(palabras_list: list[dict[str, Any]]) -> str:
    """Reconstruye texto plano desde palabras con posicion, agrupando por fila.

    pdfplumber hace esto internamente en ``extract_text()``: agrupa palabras
    por su posicion vertical (``top``) para formar lineas completas, y
    conserva los espacios entre columnas (multiples espacios) para que las
    estrategias de tabla (``_filas_pdf``, ``_extraer_pdf_tabla``) puedan
    detectar la separacion entre codigo, descripcion y precio.

    La heuristica de separacion: si el hueco entre dos palabras consecutivas
    supera 8 puntos tipograficos, se considera un salto de columna y se
    insertan al menos 3 espacios (``\\s{3,}``) para que los detectores de
    tabla puedan identificar las columnas.
    """
    if not palabras_list:
        return ""
    agrupadas: list[list[dict[str, Any]]] = []
    ordenadas = sorted(palabras_list, key=lambda p: (round(p["top"]), p["x0"]))
    for palabra in ordenadas:
        if agrupadas and abs(round(agrupadas[-1][0]["top"]) - round(palabra["top"])) <= 2:
            agrupadas[-1].append(palabra)
        else:
            agrupadas.append([palabra])
    SALTO_COLUMNA_PTS = 8.0
    lineas: list[str] = []
    for grupo in agrupadas:
        ordenadas_x = sorted(grupo, key=lambda x: x["x0"])
        partes: list[str] = []
        for i, palabra in enumerate(ordenadas_x):
            if i > 0:
                hueco = palabra["x0"] - ordenadas_x[i - 1]["x1"]
                if hueco > SALTO_COLUMNA_PTS:
                    partes.append("   ")  # 3+ espacios = salto de columna
                else:
                    partes.append(" ")
            partes.append(palabra["text"])
        lineas.append("".join(partes))
    return "\n".join(lineas)


def _cargar_pdf_en_paginas_planas(contenido: bytes) -> tuple[str, list[_PaginaPlana]]:
    """Abre el PDF una sola vez con PyMuPDF y extrae datos de cada pagina.

    Devuelve ``(texto_completo, lista_de_paginas)``. ``texto_completo`` se
    reconstruye agrupando palabras por posicion vertical (igual que pdfplumber),
    para que las estrategias basadas en texto (tabla, generica) funcionen
    correctamente. Cada ``_PaginaPlana`` contiene el texto, las palabras
    (formato ``{x0, top, x1, bottom, text}``) y los dibujos (rects y lines)
    de esa pagina.
    """
    try:
        doc = pymupdf.open(stream=contenido, filetype="pdf")
    except Exception as exc:
        raise ErrorIngesta("No se pudo abrir el PDF") from exc

    if len(doc) > MAX_PAGINAS_PDF:
        doc.close()
        raise ErrorIngesta(
            f"El PDF supera el maximo de {MAX_PAGINAS_PDF} paginas"
        )

    textos_pagina: list[str] = []
    paginas: list[_PaginaPlana] = []

    for pagina_num in range(len(doc)):
        pagina = doc[pagina_num]

        # Palabras con posicion: (x0, y0, x1, y1, palabra, ...)
        palabras_raw = pagina.get_text("words") or []
        palabras_list: list[dict[str, Any]] = []
        for palabra in palabras_raw:
            x0, y0, x1, y1 = float(palabra[0]), float(palabra[1]), float(palabra[2]), float(palabra[3])
            word = str(palabra[4])
            palabras_list.append({
                "x0": x0, "top": y0, "x1": x1, "bottom": y1,
                "text": word, "width": x1 - x0, "height": y1 - y0,
            })

        # Texto plano reconstruido desde palabras (como pdfplumber)
        texto = _palabras_a_texto(palabras_list)
        textos_pagina.append(texto)

        # Dibujos: rects y lines
        rects_list: list[dict[str, Any]] = []
        lines_list: list[dict[str, Any]] = []
        dibujos_list: list[dict[str, Any]] = []
        for dibujo in pagina.get_drawings() or []:
            r = dibujo.get("rect")
            if r is not None:
                items = dibujo.get("items") or []
                primer = str(items[0][0]) if items and items[0] else ""
                dibujos_list.append({
                    "tipo": str(dibujo.get("type") or ""),
                    "item": primer,
                    "x0": r.x0, "top": r.y0, "x1": r.x1, "bottom": r.y1,
                })
            if dibujo.get("type") == "rect":
                r = dibujo["rect"]
                rects_list.append({
                    "x0": r.x0, "top": r.y0, "x1": r.x1, "bottom": r.y1,
                    "width": r.width, "height": r.height,
                })
            elif dibujo.get("type") == "line":
                puntos = dibujo.get("points")
                if puntos and len(puntos) >= 2:
                    lines_list.append({
                        "x0": puntos[0][0], "top": puntos[0][1],
                        "x1": puntos[1][0], "bottom": puntos[1][1],
                    })

        paginas.append(_PaginaPlana(
            texto=texto,
            palabras=palabras_list,
            rects=rects_list,
            lines=lines_list,
            dibujos=dibujos_list,
        ))

    doc.close()
    texto_completo = "\n".join(textos_pagina)
    return texto_completo, paginas


def _texto(valor: Any) -> str:
    if valor is None:
        return ""
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    return str(valor).strip()


def _normalizar_texto(valor: Any) -> str:
    texto = _texto(valor)
    if any(ord(caracter) < 32 and caracter not in "\t\r\n" for caracter in texto):
        raise ErrorIngesta("El texto contiene caracteres de control")
    return " ".join(texto.split())


_TABLA_TILDES = str.maketrans("áéíóúüñÁÉÍÓÚÜÑ", "aeiouunAEIOUUN")


def _sin_tildes(valor: str) -> str:
    """Quita las tildes para comparar contra los patrones ("galon" = "galón")."""
    return valor.translate(_TABLA_TILDES)


# Rellenos que algunos catalogos escriben en la columna del nombre cuando la
# ficha continua en otra fila ("-----", "---- ---", "***"). No son parte del
# nombre del producto: separan el nombre base de la presentacion, la
# referencia o el stock que vienen despues.
PATRON_RELLENO_NOMBRE = re.compile(r"[-_*=~]{2,}")


def _limpiar_nombre_producto(valor: Any) -> str:
    """Devuelve el nombre base del producto, sin rellenos ni datos pegados.

    Solo recorta cuando encuentra un separador repetido (dos o mas guiones,
    guiones bajos, asteriscos, iguales o virgulillas). Los nombres normales se
    conservan intactos: los que usan un guion simple o terminan en medidas
    ("1/2", "S-400", "3M"), los que cierran con punto o dos puntos, y los que
    son solo numeros (posibles modelos). Si el relleno ocupa todo el nombre, se
    devuelve cadena vacia para rechazar la fila en vez de guardar un producto
    sin nombre base.
    """
    nombre = _normalizar_texto(valor)
    if not nombre:
        return ""
    relleno = PATRON_RELLENO_NOMBRE.search(nombre)
    if relleno:
        nombre = nombre[: relleno.start()].strip(" -_*=~")
        nombre = " ".join(nombre.split())
    return nombre


PATRON_DECIMAL_EXTRA = re.compile(r"^\d+[.,]\d{2,}$")
PATRON_ENTERO_EXTRA = re.compile(r"^\d+$")


def _precio_coincide(token: str, precio: Any) -> bool:
    try:
        return _leer_precio(token) == precio
    except ErrorIngesta:
        return False


def _quitar_numeros_extra_al_final(nombre: str, precio: Any = None) -> str:
    """Descarta precios, referencias o empaques pegados al final del nombre.

    En catalogos como TAMBOTORCA el lector por lineas une "REF" y "UND P/EMP"
    al nombre: ``TORN. AUTO. C/PAN 12 X 3/4 16.77 300``. Solo se recortan
    numeros que delatan ese origen:

    - un decimal seguido de un entero (columna REF + UND P/EMP);
    - un decimal de tres o mas cifras que empieza por cero (``0.045``);
    - un decimal que coincide exactamente con el precio de esa fila.

    Las medidas del producto, incluidas las que terminan en entero
    (``... 12 X 3/4``) o en un decimal con otro valor (``ALAMBRE 0,50``), se
    conservan.
    """
    tokens = nombre.split()
    if len(tokens) < 2:
        return nombre
    if (
        len(tokens) >= 3
        and PATRON_DECIMAL_EXTRA.fullmatch(tokens[-2])
        and PATRON_ENTERO_EXTRA.fullmatch(tokens[-1])
    ):
        return " ".join(tokens[:-2])
    ultimo = tokens[-1]
    if not PATRON_DECIMAL_EXTRA.fullmatch(ultimo):
        return nombre
    decimales = ultimo.replace(",", ".").split(".", 1)[1]
    if ultimo.startswith(("0.", "0,")) and len(decimales) >= 3:
        return " ".join(tokens[:-1])
    if _precio_coincide(ultimo, precio):
        return " ".join(tokens[:-1])
    return nombre


# --- Validacion del nombre comercial ---------------------------------------
# Varios catalogos escriben en la columna del nombre la presentacion ("Tambor
# 220 Kg"), la cantidad ("100"), el empaque ("PZA") o directamente el precio
# ("4,13"). Eso no es un nombre de producto: si se guarda, el buscador no
# encuentra nada y el nombre real se pierde. Estas reglas se aplican una sola
# vez, al final de la extraccion, y son las mismas que usa el upsert para no
# pisar un nombre bueno con uno malo.

UNIDADES_NOMBRE = (
    "l|lt|lts|litro|litros|ml|cc|cm3|m3|kg|kgs|kilo|kilos|g|gr|grs|gramos|"
    "gal|galon|galones|gl|oz|onz|lb|lbs|pza|pzas|pz|un|und|uni|unid|"
    "m|mt|mts|m2|cm|mm|pulg|pulgada|pulgadas|ton|hp|kw|w|v|a|bar|psi|rpm|mic"
)
_NUMERO_NOMBRE = r"\d+(?:[.,]\d+)?"
PATRON_SOLO_NUMERO = re.compile(r"^[\d.,/%$\s]+$")
PATRON_MEDIDA_SOLA = re.compile(
    rf"^[(\[]?\s*(?:{_NUMERO_NOMBRE}\s*(?:{UNIDADES_NOMBRE})\b"
    rf"|(?:{UNIDADES_NOMBRE})\s*{_NUMERO_NOMBRE})[)\]]?$",
    re.IGNORECASE,
)
# Igual que el anterior, pero exige espacio en la forma "unidad numero". Para
# un codigo rotulado en su propia columna ("G0001", "M0024", "A030000271") no
# hay espacio, y esas letras son el codigo, no una unidad de medida.
PATRON_MEDIDA_CODIGO = re.compile(
    rf"^[(\[]?\s*(?:{_NUMERO_NOMBRE}\s*(?:{UNIDADES_NOMBRE})\b"
    rf"|(?:{UNIDADES_NOMBRE})\s+{_NUMERO_NOMBRE})[)\]]?$",
    re.IGNORECASE,
)
PATRON_UNIDAD_SOLA = re.compile(
    r"^(?:mm|cm|m|mts?|km|kg|kgs|gr|g|mg|lb|lbs|oz|ml|cc|lt|lts|l|"
    r"gal|psi|rpm|hz|w|kw|v|a|hp|bar|pulg(?:adas?)?)\.?$",
    re.IGNORECASE,
)
ENVASES_NOMBRE = (
    "tambor|tambores|paila|pailas|garrafa|garrafas|garrafon|saco|sacos|"
    "litro|litros|granel|galon|galones|gal|caja|cajas|bolsa|bolsas|cubeta|"
    "cubetas|balde|baldes|juego|juegos|"
    "bidon|bidones|rollo|rollos|lata|latas|pote|potes|frasco|frascos|"
    "envase|envases|botella|botellas|paquete|paquetes|display|blister|"
    "estuche|estuches|unidad|unidades"
)
PATRON_SOLO_PRESENTACION = re.compile(
    rf"^(?:{ENVASES_NOMBRE})(?:\s+(?:de|con))?(?:\s+{_NUMERO_NOMBRE})?"
    rf"(?:\s*(?:{UNIDADES_NOMBRE}))?[.\s)\]]*$",
    re.IGNORECASE,
)
PATRON_SOLO_ETIQUETA = re.compile(
    r"^(?:pza|pzas|pz|und|unid|unidad|unidades|jgo|juego|juegos|par|pares|"
    r"docena|docenas|prc\.?:?|precio|precios|disponible|existencia|cantidad|"
    r"marca|codigo|referencia|presentacion|presentaciones|empaque|empaques|"
    r"venta\s+minima|oferta|contenido|tarifa|pvp|imagen|foto|modelo|"
    r"observacion(?:es)?|nota(?:s)?|para|con|de|del|la|el|los|las|y)$",
    re.IGNORECASE,
)
PATRON_ETIQUETA_LINEA = re.compile(
    r"^(?:presentaci[oó]n(?:es)?|empaque(?:s)?|venta\s+m[ií]nima|oferta|"
    r"disponible|existencia|cantidad|precio(?:s)?|pvp|tarifa|marca|"
    r"unidad(?:es)?|medida(?:s)?|contenido|descripci[oó]n(?:es)?|"
    r"c[oó]digo(?:s)?|referencia|ref\.?|sku|imagen|foto|modelo|"
    r"observaci[oó]n(?:es)?|nota(?:s)?)(?:\s*[:.]|$)",
    re.IGNORECASE,
)
# Encabezados que abren un renglon sin ser el nombre del producto. A
# diferencia del patron anterior no exigen ":" ni fin de linea, porque el
# valor de la columna viene pegado ("Empaque PAQ-12", "Presentacion XL").
PATRON_ETIQUETA_INICIO = re.compile(
    r"^(?:presentaci[oó]n(?:es)?|empaque(?:s)?|venta\s+m[ií]nima|venta\b|"
    r"oferta\b|min\.?\s*(?:venta|emp)|precio(?:s)?|prc\.?|pvp|tarifa|"
    r"volta(?:je|ge)|corriente|carga\s+m[aá]x\w*|disponible|existencia|"
    r"cantidad|marca|unidad(?:es)?|medida(?:s)?|contenido|"
    r"descripci[oó]n(?:es)?|c[oó]digo(?:s)?|sku|imagen|foto|modelo|"
    r"observaci[oó]n(?:es)?|nota(?:s)?)\b",
    re.IGNORECASE,
)
# Etiquetas con dos puntos que delatan texto de ficha ("CARGA Prc:", "Precio:").
PATRON_ETIQUETA_DENTRO = re.compile(
    r"\b(?:prc|precio(?:s)?|marca|ref|cod\.?|c[oó]digo|medida|unidad|"
    r"cantidad|existencia|disponible|carga\s+m[aá]x\w*)\s*:",
    re.IGNORECASE,
)
# Encabezado de empaque en parentesis ("(1X40= 40UND)", "1X50= 50UND").
PATRON_PAQUETE_LINEA = re.compile(
    r"^[\[(]?\s*\d+\s*[xX]\s*\d+(?:\s*[xX]\s*\d+)*[=)]", re.IGNORECASE
)
# Un codigo puede ser numerico (100150, 0630001000-3), pero nunca un precio
# decimal ni una medida que se colo en esa columna.
PATRON_CODIGO_DECIMAL = re.compile(r"^\d{1,3}(?:[.,]\d{3})*[.,]\d{1,2}$")
# Un nombre que en realidad es un codigo de producto ("1100063019A3",
# "UTH1153256"): el lector puso el codigo en la columna del nombre.
PATRON_NOMBRE_CODIGO = re.compile(r"^[A-Z]{0,4}\d{4,}[A-Z0-9]{0,4}$", re.IGNORECASE)
# Cuantas lineas hacia atras se busca el nombre del producto cuando la ficha
# solo trae la presentacion (catalogos con varias presentaciones por nombre).
MAX_LINEAS_HERENCIA_NOMBRE = 12


def motivo_nombre_invalido(valor: Any) -> str | None:
    """Explica por que un texto no sirve como nombre de producto.

    Devuelve ``None`` cuando el texto si es un nombre comercial. Los motivos
    posibles son ``vacio``, ``largo``, ``sin_letras``, ``parentesis``,
    ``precio``, ``medida``, ``presentacion`` y ``etiqueta``.
    """
    texto = " ".join(_texto(valor).split())
    if not texto:
        return "vacio"
    if len(texto) > 255:
        return "largo"
    if not re.search(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]", texto):
        return "sin_letras"
    if texto.count("(") != texto.count(")"):
        return "parentesis"
    # Las tildes no cambian el motivo: "Galón" y "Galon" son una presentacion.
    plano = _sin_tildes(texto)
    if PATRON_SOLO_NUMERO.fullmatch(plano):
        return "precio"
    if PATRON_NOMBRE_CODIGO.fullmatch(plano):
        return "codigo"
    if PATRON_MEDIDA_SOLA.fullmatch(plano):
        return "medida"
    if PATRON_UNIDAD_SOLA.fullmatch(plano):
        return "medida"
    if PATRON_SOLO_PRESENTACION.fullmatch(plano):
        return "presentacion"
    if PATRON_SOLO_ETIQUETA.fullmatch(plano):
        return "etiqueta"
    # "Empaque BULTO-12", "Venta Minima 3,00", "Presentacion CAJA": son
    # encabezados de columna, no nombres de producto.
    if PATRON_ETIQUETA_LINEA.match(plano):
        return "etiqueta"
    if PATRON_ETIQUETA_INICIO.match(plano):
        return "etiqueta"
    if PATRON_ETIQUETA_DENTRO.search(plano):
        return "etiqueta"
    if PATRON_PAQUETE_LINEA.match(plano):
        return "etiqueta"
    return None


def nombre_valido_producto(valor: Any) -> bool:
    """Un texto utilizable como nombre comercial del producto."""
    return motivo_nombre_invalido(valor) is None


def motivo_codigo_invalido(valor: Any) -> str | None:
    """Explica por que un texto no sirve como codigo de producto.

    Un codigo real puede ser solo numerico (``100150``) o alfanumerico
    (``SF-70042``). Lo que nunca es un codigo es un precio con decimales
    (``20.00``), una medida (``4GAL``, ``140MIC``) o un codigo con espacios,
    que delata que el lector pego el nombre en esa columna.
    """
    texto = _normalizar_texto(valor)
    if not texto:
        return "vacio"
    if len(texto) > 50 or any(caracter.isspace() for caracter in texto):
        return "formato"
    if PATRON_CODIGO_DECIMAL.fullmatch(texto):
        return "precio"
    if PATRON_MEDIDA_PDF.fullmatch(texto) or PATRON_MEDIDA_SOLA.fullmatch(texto):
        return "medida"
    if PATRON_SOLO_PRESENTACION.fullmatch(texto):
        return "presentacion"
    return None


def _token_codigo(texto: str) -> str | None:
    """Primer token del texto que parece un codigo de catalogo."""
    for token in texto.split():
        limpio = token.strip(" ,;:")
        if len(limpio) < 4 or not any(c.isdigit() for c in limpio):
            continue
        if PATRON_CODIGO_DECIMAL.fullmatch(limpio):
            continue
        if (
            PATRON_MEDIDA_PDF.fullmatch(limpio)
            or PATRON_MEDIDA_SOLA.fullmatch(limpio)
        ):
            continue
        return limpio
    return None


def _separar_codigo_y_nombre(codigo: Any, nombre: Any) -> tuple[str, str]:
    """Separa un codigo que trae el nombre pegado y recupera ese nombre.

    Algunos lectores de tarjetas guardan ``0632510000-3 ALCAYATA TIPO L 2`` en
    la columna del codigo y dejan la cantidad (``12``) como nombre. Aqui el
    codigo queda en su token y el texto sobrante se propone como nombre, pero
    solo se usa cuando el nombre actual no sirve.
    """
    texto = " ".join(_texto(codigo).split())
    actual = " ".join(_texto(nombre).split())
    if " " not in texto:
        return texto, actual
    token = _token_codigo(texto)
    if token is None:
        return texto, actual
    partes = texto.split()
    indice = partes.index(token)
    sobrante = " ".join(partes[:indice] + partes[indice + 1 :]).strip(" -_.,;:")
    if not nombre_valido_producto(actual) and nombre_valido_producto(sobrante):
        return token, sobrante
    return token, actual


def _unificar_codigos_extraidos(
    productos: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], int]:
    """Deja una sola ficha por codigo, conservando la mas completa.

    Un mismo producto puede llegar dos veces si dos lectores lo interpretaron
    distinto (por ejemplo, uno con el nombre pegado al codigo). Como el upsert
    de la base va por codigo, sin esta union la ficha pobre reemplazaria a la
    buena.
    """
    unicos: dict[str, dict[str, Any]] = {}
    for producto in productos:
        clave = producto["codigo"].upper()
        previo = unicos.get(clave)
        if previo is None:
            unicos[clave] = producto
            continue
        actual_puntaje = (
            sum(
                bool(producto.get(campo))
                for campo in ("nombre", "marca", "descripcion")
            ),
            len(producto.get("nombre") or ""),
        )
        previo_puntaje = (
            sum(
                bool(previo.get(campo))
                for campo in ("nombre", "marca", "descripcion")
            ),
            len(previo.get("nombre") or ""),
        )
        if actual_puntaje > previo_puntaje:
            elegido, complemento = producto, previo
        else:
            elegido, complemento = previo, producto
        for campo, valor in complemento.items():
            if elegido.get(campo) is None and valor is not None:
                elegido[campo] = valor
        unicos[clave] = elegido
    return list(unicos.values()), len(productos) - len(unicos)


def _normalizar_nombres_extraidos(
    productos: list[dict[str, Any]],
    filas_error: int,
    detalles: list[str],
) -> tuple[list[dict[str, Any]], int, list[str]]:
    """Repara y valida codigo y nombre antes de guardar el catalogo.

    Se hace al final, despues de unir las estrategias, para no alterar la
    eleccion de ficha ni los precios que ya funcionaban. Aqui se separa el
    codigo que trae el nombre pegado, se recupera el nombre desde la
    descripcion y se descartan las filas cuyo nombre o codigo no sirven: nunca
    se guarda un producto con nombre inventado. Al final se unifican los
    codigos repetidos.
    """
    limpios: list[dict[str, Any]] = []
    sin_nombre = 0
    codigo_invalido = 0
    duplicados = 0
    heredados = 0
    # Codigos que si sirven: sirven para detectar una fila cuyo "nombre" es en
    # realidad el codigo de otro producto (lector con las columnas corridas).
    codigos = {
        _normalizar_texto(_separar_codigo_y_nombre(p.get("codigo"), p.get("nombre"))[0])
        for p in productos
    }
    codigos.discard("")
    ultimo_nombre: str | None = None
    for producto in productos:
        codigo, nombre = _separar_codigo_y_nombre(
            producto.get("codigo"), producto.get("nombre")
        )
        nombre = _quitar_numeros_extra_al_final(
            _limpiar_nombre_producto(nombre),
            producto.get("precio"),
        )
        motivo = motivo_nombre_invalido(nombre)
        if motivo is not None:
            # La fila cuyo "nombre" es el codigo de otra fila es una lectura
            # duplicada con las columnas corridas: se descarta y la ficha
            # buena (que ya trae el nombre) se conserva.
            if motivo == "codigo" and _normalizar_texto(nombre) in codigos:
                duplicados += 1
                continue
            descripcion = producto.get("descripcion")
            if nombre_valido_producto(descripcion):
                nombre = _quitar_numeros_extra_al_final(
                    _limpiar_nombre_producto(descripcion),
                    producto.get("precio"),
                )
        motivo = motivo_nombre_invalido(nombre)
        if (
            motivo is not None
            and ultimo_nombre is not None
            and motivo in {"vacio", "sin_letras", "codigo"}
        ):
            # Renglon con el nombre en blanco o con guiones ("---"): hereda el
            # nombre del producto anterior del mismo bloque.
            nombre = ultimo_nombre
            heredados += 1
        if not nombre_valido_producto(nombre):
            sin_nombre += 1
            continue
        motivo_codigo = motivo_codigo_invalido(codigo)
        if (
            motivo_codigo == "medida"
            and producto.get("codigo_rotulado")
            and PATRON_MEDIDA_CODIGO.fullmatch(_normalizar_texto(codigo)) is None
        ):
            # "G0001" o "A030000271" vienen de una columna "Codigo:" propia: la
            # letra inicial es el codigo, no una unidad de medida.
            motivo_codigo = None
        if motivo_codigo is not None:
            codigo_invalido += 1
            continue
        producto["codigo"] = codigo
        producto["nombre"] = nombre
        if motivo_nombre_invalido(producto.get("descripcion")) in {
            "precio",
            "sin_letras",
            "vacio",
        }:
            # La descripcion guarda notas del catalogo ("Venta Minima 3,00",
            # "se vende por unidad"), por eso solo se limpia si es un numero.
            producto["descripcion"] = None
        ultimo_nombre = nombre
        limpios.append(producto)
    limpios, unificados = _unificar_codigos_extraidos(limpios)
    if sin_nombre:
        filas_error += sin_nombre
        detalles = [
            *detalles,
            f"{sin_nombre} fila(s) sin nombre util se descartaron",
        ]
    if codigo_invalido:
        filas_error += codigo_invalido
        detalles = [
            *detalles,
            f"{codigo_invalido} fila(s) con codigo invalido se descartaron",
        ]
    if heredados:
        detalles = [
            *detalles,
            f"{heredados} fila(s) heredaron el nombre del producto anterior",
        ]
    if duplicados:
        detalles = [
            *detalles,
            f"{duplicados} fila(s) con el codigo en la columna del nombre "
            "se descartaron",
        ]
    if unificados:
        detalles = [
            *detalles,
            f"{unificados} codigo(s) duplicado(s) se unificaron",
        ]
    return limpios, filas_error, detalles[:MAX_ERRORES_DETALLE]


def _clave(valor: Any) -> str:
    texto = unicodedata.normalize("NFKD", _texto(valor).casefold())
    sin_tildes = "".join(caracter for caracter in texto if not unicodedata.combining(caracter))
    return re.sub(r"[^a-z0-9]+", "", sin_tildes)


def _es_fila_de_cabecera(fila: Iterable[Any]) -> bool:
    """Heuristica: la fila usa palabras de cabecera, no valores del catalogo.

    Evita confundir un codigo como ``SKU-1`` con la columna ``sku``.
    """
    exactas = {
        "codigo", "cod", "sku", "referencia", "nombre", "producto",
        "articulo", "descripcion", "detalle", "precio", "pvp", "marca",
    }
    prefijos = (
        "codigo ", "nombre ", "producto ", "articulo ",
        "descripcion ", "detalle ", "precio ", "pvp ",
    )
    for valor in fila:
        clave = _clave(valor)
        if clave in exactas or clave.startswith(prefijos):
            return True
    return False


def _cabecera_ref_tabla(claves: list[str]) -> dict[str, int] | None:
    """Mapea la tabla CODIGO / DESCRIPCION / REF / UND P/EMP / PRECIO UNIT.

    Es el formato de TAMBOTORCA y de otros catalogos de tornilleria: ``REF`` es
    el precio del empaque y ``PRECIO UNIT`` el precio por unidad. Aqui el
    ``REF`` es el precio y el unitario se guarda en la descripcion, porque el
    nombre lo trae la columna DESCRIPCION.
    """
    if not any(clave.startswith("ref") for clave in claves):
        return None
    if not any("preciounit" in clave for clave in claves):
        return None
    if "codigo" in claves and "descripcion" in claves:
        # CODIGO | DESCRIPCION | REF | UND P/EMP | PRECIO UNIT
        return {
            "codigo": 0,
            "nombre": 1,
            "precio": 2,
            "presentacion": 3,
            "precio_unitario": 4,
        }
    if "codigo" in claves and "medida" in claves:
        # CODIGO | MEDIDA | PRECIO UNITARIO | REF X 100 UND
        return {"codigo": 0, "nombre": 1, "precio_unitario": 2, "precio": 3}
    return None


def _campos_de_cabecera(fila: Iterable[Any]) -> dict[str, int]:
    """Devuelve los campos reconocidos en una fila, aunque falten obligatorios."""
    valores = list(fila)
    claves = [_clave(valor) for valor in valores]
    familia_ref = _cabecera_ref_tabla(claves)
    if familia_ref is not None:
        return familia_ref
    columnas: dict[str, int] = {}
    precios: list[int] = []
    for indice, valor in enumerate(valores):
        clave = claves[indice]
        campo = _POR_SINONIMO.get(clave)
        if campo is None:
            if clave.startswith(("codigo", "cod", "sku", "referencia")):
                campo = "codigo"
            elif clave.startswith(("nombre", "producto", "articulo")):
                campo = "nombre"
            elif clave.startswith(("descripcion", "description", "detalle")):
                campo = "descripcion"
        if campo is None and (
            clave.startswith("precio")
            or clave.startswith("pvp")
            or clave.startswith("bsf")
        ):
            campo = "precio"
        if campo:
            if campo == "precio":
                precios.append(indice)
            elif campo not in columnas:
                columnas[campo] = indice
    if "nombre" not in columnas and "descripcion" in columnas:
        columnas["nombre"] = columnas["descripcion"]
    if precios:
        columnas["precio"] = precios[0]
    return columnas


def _mapear_cabecera(fila: Iterable[Any]) -> dict[str, int] | None:
    columnas = _campos_de_cabecera(fila)
    if {"codigo", "nombre", "precio"}.issubset(columnas):
        return columnas
    return None


def _separador(texto: str) -> str | None:
    for separador in ("\t", ";", "|"):
        if separador in texto:
            return separador
    return None


def _filas_delimitadas(texto: str) -> list[list[str]]:
    lineas: list[str] = []
    for numero, linea in enumerate(io.StringIO(texto), start=1):
        if numero > MAX_LINEAS_TEXTO_ARCHIVO:
            raise ErrorIngesta(
                f"El archivo supera el maximo de {MAX_LINEAS_TEXTO_ARCHIVO} lineas de texto"
            )
        if linea.strip():
            lineas.append(linea.rstrip("\r\n"))
    if not lineas:
        return []
    separador = _separador(lineas[0])
    if separador is None:
        separador = max(
            ("\t", ";", "|", ","),
            key=lambda candidato: sum(linea.count(candidato) for linea in lineas[:10]),
        )
        if not any(separador in linea for linea in lineas):
            return [[linea.strip()] for linea in lineas]
    return [next(csv.reader([linea], delimiter=separador, skipinitialspace=True)) for linea in lineas]


def _leer_precio(valor: Any, *, campo: str = "precio") -> Decimal:
    if isinstance(valor, bool):
        raise ErrorIngesta(f"{campo.capitalize()} invalido")
    if isinstance(valor, (int, float, Decimal)):
        texto = str(valor)
    else:
        texto = _texto(valor)
    if "(" in texto or ")" in texto:
        raise ErrorIngesta(f"{campo.capitalize()} no puede usar notacion negativa")
    texto = re.sub(r"(?i)(?:US\$|USD|VES|BS(?:\.F)?\.?)", "", texto)
    texto = texto.replace("$", "").replace(" ", "").replace("\u00a0", "")
    if re.search(r"[^0-9,.\-]", texto):
        raise ErrorIngesta(f"{campo.capitalize()} invalido")
    texto = re.sub(r"[^0-9,.\-]", "", texto)
    if not texto or texto.startswith("-") or "-" in texto:
        raise ErrorIngesta(f"{campo.capitalize()} vacio o negativo")

    coma = texto.rfind(",")
    punto = texto.rfind(".")
    if coma >= 0 and punto >= 0:
        decimal_sep = "," if coma > punto else "."
        millares = "." if decimal_sep == "," else ","
        texto = texto.replace(millares, "").replace(decimal_sep, ".")
    elif coma >= 0 or punto >= 0:
        separador = "," if coma >= 0 else "."
        partes = texto.split(separador)
        if len(partes) > 2:
            if all(len(parte) == 3 for parte in partes[1:]):
                texto = "".join(partes)
            else:
                raise ErrorIngesta(f"{campo.capitalize()} tiene separadores invalidos")
        elif len(partes) == 2 and len(partes[1]) == 3 and partes[0]:
            texto = "".join(partes)
        else:
            texto = ".".join(partes)

    try:
        numero = Decimal(texto).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError) as exc:
        raise ErrorIngesta(f"{campo.capitalize()} invalido") from exc
    if not numero.is_finite() or numero < 0 or numero > Decimal("99999999.99"):
        raise ErrorIngesta(f"{campo.capitalize()} fuera del rango permitido")
    return numero


def _producto_desde_fila(
    fila: Iterable[Any],
    columnas: dict[str, int],
    numero_fila: int,
    *,
    origen: dict[str, Any] | None = None,
) -> dict[str, Any]:
    valores = list(fila)

    def obtener(campo: str) -> Any:
        indice = columnas.get(campo)
        return valores[indice] if indice is not None and indice < len(valores) else None

    try:
        codigo = _normalizar_texto(obtener("codigo")).upper()
        nombre = _normalizar_texto(obtener("nombre"))
        marca = _normalizar_texto(obtener("marca")) or None
        descripcion = _normalizar_texto(obtener("descripcion")) or None
        presentacion = _normalizar_texto(obtener("presentacion")) or None
        precio_unitario = _normalizar_texto(obtener("precio_unitario"))
    except ErrorIngesta as exc:
        raise ErrorIngesta(f"Fila {numero_fila}: {exc}") from exc
    if not codigo or not nombre:
        raise ErrorIngesta(f"Fila {numero_fila}: codigo y nombre son obligatorios")
    if len(codigo) > 50 or len(nombre) > 255:
        raise ErrorIngesta(f"Fila {numero_fila}: codigo o nombre excede el limite")

    if marca and len(marca) > 100:
        raise ErrorIngesta(f"Fila {numero_fila}: marca excede 100 caracteres")
    descuento = obtener("descuentos")
    try:
        precio = _leer_precio(obtener("precio"))
        descuentos = (
            _leer_precio(descuento, campo="descuento")
            if _texto(descuento)
            else Decimal("0.00")
        )
    except ErrorIngesta as exc:
        raise ErrorIngesta(f"Fila {numero_fila}: {exc}") from exc

    producto = {
        "codigo": codigo,
        "nombre": nombre,
        "marca": marca,
        "precio": precio,
        "descuentos": descuentos,
        "descripcion": descripcion,
        **({"presentacion": presentacion} if presentacion else {}),
        **(
            {"descuento_oferta": descuentos}
            if _texto(descuento)
            else {}
        ),
    }
    # El precio unitario de la tabla (columna PRECIO UNIT) va a la descripcion,
    # porque el nombre y el precio del empaque ya tienen su columna.
    if precio_unitario and not producto["descripcion"]:
        producto["descripcion"] = f"Precio unitario: {precio_unitario}"
    cantidad_disponible = obtener("cantidad_disponible_proveedor")
    if _texto(cantidad_disponible):
        try:
            cantidad = _leer_precio(
                cantidad_disponible, campo="cantidad disponible"
            )
        except ErrorIngesta as exc:
            raise ErrorIngesta(f"Fila {numero_fila}: {exc}") from exc
        if cantidad != cantidad.to_integral_value():
            raise ErrorIngesta(
                f"Fila {numero_fila}: cantidad disponible no entera"
            )
        producto["cantidad_disponible_proveedor"] = int(cantidad)

    politica = _normalizar_texto(obtener("politica_ventas"))
    if politica:
        producto["politica_ventas"] = politica[:4000]

    proveedor = _normalizar_texto(obtener("proveedor"))
    if proveedor:
        if len(proveedor) > 255:
            raise ErrorIngesta(f"Fila {numero_fila}: proveedor excede 255 caracteres")
        producto["proveedor"] = proveedor

    telefono = _normalizar_texto(obtener("telefono"))
    if telefono:
        if len(telefono) > 40:
            raise ErrorIngesta(f"Fila {numero_fila}: telefono excede 40 caracteres")
        producto["telefono"] = telefono

    correo = _normalizar_texto(obtener("correo"))
    if correo:
        if len(correo) > 255:
            raise ErrorIngesta(f"Fila {numero_fila}: correo excede 255 caracteres")
        producto["correo"] = correo

    moneda = _normalizar_texto(obtener("moneda")).upper()
    if moneda:
        if moneda not in {"USD", "VES"}:
            raise ErrorIngesta(
                f"Fila {numero_fila}: moneda invalida; use USD o VES"
            )
        producto["moneda"] = moneda

    iva = obtener("iva")
    if _texto(iva):
        try:
            porcentaje_iva = _leer_precio(
                str(iva).replace("%", ""), campo="IVA"
            )
        except ErrorIngesta as exc:
            raise ErrorIngesta(f"Fila {numero_fila}: {exc}") from exc
        if porcentaje_iva > 100:
            raise ErrorIngesta(f"Fila {numero_fila}: porcentaje de IVA invalido")
        producto["iva_oferta"] = porcentaje_iva

    iva_incluido = obtener("iva_incluido")
    if _texto(iva_incluido):
        valor_iva = _clave(iva_incluido)
        if valor_iva in {"si", "yes", "true", "1", "incluido", "incluida"}:
            producto["iva_incluido"] = True
        elif valor_iva in {"no", "false", "0", "noincluido", "noincluida"}:
            producto["iva_incluido"] = False
        else:
            raise ErrorIngesta(
                f"Fila {numero_fila}: indique si el precio incluye IVA"
            )
    # La ubicacion (pagina en PDF, hoja/fila en XLSX) viaja con la ficha para
    # que el visor pueda abrir el catalogo en el punto exacto del producto.
    if origen:
        producto["origen_ubicacion"] = {
            clave: valor for clave, valor in origen.items() if valor is not None
        }
    return producto


def _extraer_filas(
    filas: Iterable[Iterable[Any]],
    *,
    permitir_posicional: bool = False,
    desplazamiento: int = 0,
    precio_indice: int | None = None,
    columnas_forzadas: dict[str, int] | None = None,
    indice_cabecera_forzado: int | None = None,
    origen_base: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], int, list[str]]:
    iterador = iter(filas)
    prefijo: list[list[Any]] = []
    indice_cabecera: int | None = indice_cabecera_forzado
    columnas: dict[str, int] | None = columnas_forzadas
    if columnas is not None and indice_cabecera is not None:
        iterador = itertools.islice(iter(filas), indice_cabecera + 1, None)
    else:
        for indice in range(100):
            try:
                fila = list(next(iterador))
            except StopIteration:
                break
            columnas = _mapear_cabecera(fila)
            if columnas is not None:
                indice_cabecera = indice
                break
            prefijo.append(fila)
    if columnas is not None and precio_indice is not None:
        columnas = {**columnas, "precio": precio_indice}

    if columnas is None:
        if not permitir_posicional:
            raise CabeceraIngestaAusente(
                "No se encontro una cabecera reconocible de codigo, nombre y precio"
            )
        if prefijo and _es_fila_de_cabecera(prefijo[0]):
            parcial = _campos_de_cabecera(prefijo[0])
            reconocidos = set(parcial) & {"codigo", "nombre", "precio"}
            faltan = [
                campo
                for campo in ("codigo", "nombre", "precio")
                if campo not in parcial
            ]
            if reconocidos and faltan:
                raise CabeceraIngestaAusente(
                    "La cabecera no contiene las columnas obligatorias: "
                    + ", ".join(faltan)
                )
        columnas = {campo: indice for indice, campo in enumerate(TXT_COLUMNAS_POSICIONALES)}
        indice_cabecera = -1

    filas_datos = iterador if indice_cabecera >= 0 else itertools.chain(prefijo, iterador)
    numero_inicio = indice_cabecera + 2 + desplazamiento
    if indice_cabecera == -1:
        numero_inicio = 1 + desplazamiento

    productos: list[dict[str, Any]] = []
    errores: list[str] = []
    cantidad_errores = 0
    cantidad_con_datos = 0
    cantidad_filas_leidas = 0
    for indice, fila in enumerate(filas_datos, start=numero_inicio):
        cantidad_filas_leidas += 1
        if cantidad_filas_leidas > MAX_LINEAS_TEXTO_ARCHIVO:
            raise ErrorIngesta(
                f"El archivo supera el maximo de {MAX_LINEAS_TEXTO_ARCHIVO} lineas de texto"
            )
        fila = list(fila)
        if not any(_texto(valor) for valor in fila):
            continue
        cantidad_con_datos += 1
        if cantidad_con_datos > MAX_FILAS_ARCHIVO:
            raise ErrorIngesta(f"El archivo supera el maximo de {MAX_FILAS_ARCHIVO} filas")
        try:
            if indice_cabecera == -1 and len(fila) > len(TXT_COLUMNAS_POSICIONALES):
                raise ErrorIngesta(
                    f"Fila {indice}: el orden posicional admite maximo "
                    f"{len(TXT_COLUMNAS_POSICIONALES)} columnas"
                )
            origen = (
                {**origen_base, "fila": indice}
                if origen_base is not None
                else None
            )
            productos.append(
                _producto_desde_fila(fila, columnas, indice, origen=origen)
            )
        except ErrorIngesta as exc:
            cantidad_errores += 1
            if len(errores) < MAX_ERRORES_DETALLE:
                errores.append(str(exc))

    if not productos and not cantidad_errores:
        raise ErrorIngesta("El archivo no contiene productos")
    if not productos:
        raise ArchivoSinFilasValidas(
            cantidad_errores,
            "No se encontro ninguna fila valida: " + "; ".join(errores),
        )
    return productos, cantidad_errores, errores


def _validar_paquete(contenido: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(contenido)) as archivo:
            entradas = archivo.infolist()
    except (zipfile.BadZipFile, OSError) as exc:
        raise ErrorIngesta("El archivo comprimido esta danado") from exc
    if len(entradas) > MAX_ENTRADAS_ZIP:
        raise ErrorIngesta("El archivo contiene demasiados elementos comprimidos")
    total = sum(entrada.file_size for entrada in entradas)
    if total > MAX_DESCOMPRIMIDO_ZIP:
        raise ErrorIngesta("El contenido descomprimido supera el limite permitido")
    for entrada in entradas:
        if (
            entrada.file_size > 1024 * 1024
            and entrada.file_size / max(entrada.compress_size, 1) > MAX_RAZON_COMPRESION
        ):
            raise ErrorIngesta("El archivo excede el limite de compresion seguro")


def _columnas_precio(fila: Iterable[Any]) -> list[int]:
    indices = []
    for indice, valor in enumerate(fila):
        clave = _clave(valor)
        if _POR_SINONIMO.get(clave) == "precio" or (
            clave.startswith("precio")
            or clave.startswith("pvp")
            or clave.startswith("bsf")
        ):
            indices.append(indice)
    return indices


def _cabecera_compuesta(filas: list[Iterable[Any]], indice: int) -> list[str]:
    inicio = max(0, indice - 4)
    ancho = max((len(fila) for fila in filas[inicio : indice + 1]), default=0)
    return [
        " ".join(
            _texto(fila[columna])
            for fila in filas[inicio : indice + 1]
            if columna < len(fila) and _texto(fila[columna])
        )
        for columna in range(ancho)
    ]


def _inferir_columnas(filas: list[Iterable[Any]], inicio: int, indice_precio: int) -> dict[str, int] | None:
    filas_datos = [list(fila) for fila in filas[inicio + 1 : inicio + 31]]
    if not filas_datos:
        return None
    ancho = max(map(len, filas_datos), default=0)
    codigos: list[tuple[int, int]] = []
    nombres: list[tuple[int, int]] = []
    for columna in range(ancho):
        if columna == indice_precio:
            continue
        valores = [
            fila[columna] if columna < len(fila) else None for fila in filas_datos
        ]
        textos = [_texto(valor) for valor in valores]
        codigo = sum(
            bool(
                isinstance(valor, str)
                and re.fullmatch(
                    r"[A-Z0-9][A-Z0-9._/-]{5,}", valor.strip(), re.IGNORECASE
                )
                and any(caracter.isdigit() for caracter in valor)
            )
            for valor in valores
        )
        nombre = sum(
            len(texto) >= 4
            and any(caracter.isalpha() for caracter in texto)
            and not re.fullmatch(r"[A-Z0-9._/-]+", texto, re.IGNORECASE)
            for texto in textos
        )
        codigos.append((codigo, columna))
        nombres.append((nombre, columna))
    indice_codigo = max(codigos)[1]
    posibles_nombres = [par for par in nombres if par[1] != indice_codigo]
    if not codigos or not posibles_nombres or max(codigos)[0] < 2:
        return None
    cantidad_nombre, indice_nombre = max(posibles_nombres)
    if cantidad_nombre < 2:
        return None
    return {"codigo": indice_codigo, "nombre": indice_nombre, "precio": indice_precio}


def _origen_xlsx(hoja: Any, indice_hoja: int, indice_cabecera: int) -> dict[str, Any]:
    """Contexto de hoja para la ubicacion de las fichas de un XLSX.

    El numero de fila real lo agrega ``_extraer_filas``: su ``indice`` coincide
    con la fila de Excel porque las filas se leen como una lista desde la fila
    1. Aqui solo se aporta la hoja y su fila de cabecera (1-based).
    """
    return {
        "hoja": hoja.title,
        "hoja_indice": indice_hoja,
        "cabecera": indice_cabecera + 1,
    }


def _extraer_xlsx(
    contenido: bytes,
    selecciones_precio: dict[int, int] | None = None,
) -> tuple[list[dict[str, Any]], int, list[str]]:
    _validar_paquete(contenido)
    try:
        libro = load_workbook(
            io.BytesIO(contenido), read_only=True, data_only=True, keep_links=False
        )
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
            encontrada = next(
                (
                    (indice, _mapear_cabecera(fila), list(fila))
                    for indice, fila in enumerate(filas[:100])
                    if _mapear_cabecera(fila) is not None
                ),
                None,
            )
            if encontrada is None:
                encontrada = next(
                    (
                        (
                            indice,
                            _mapear_cabecera(cabecera),
                            cabecera,
                        )
                        for indice in range(min(100, len(filas)))
                        for cabecera in [_cabecera_compuesta(filas, indice)]
                        if _mapear_cabecera(cabecera) is not None
                    ),
                    None,
                )
            if encontrada is None:
                fila_precio = next(
                    (
                        (indice, precios[0])
                        for indice, fila in enumerate(filas[:100])
                        if (precios := _columnas_precio(fila))
                    ),
                    None,
                )
                if fila_precio is None:
                    continue
                indice_cabecera, indice_precio = fila_precio
                columnas = _inferir_columnas(filas, indice_cabecera, indice_precio)
                if columnas is None:
                    continue
                filas_hoja, errores_hoja, detalle_hoja = _extraer_filas(
                    filas,
                    precio_indice=indice_precio,
                    columnas_forzadas=columnas,
                    indice_cabecera_forzado=indice_cabecera,
                    origen_base=_origen_xlsx(hoja, indice_hoja, indice_cabecera),
                )
                productos.extend(filas_hoja)
                errores += errores_hoja
                detalles.extend(detalle_hoja)
                continue
            indice_cabecera, columnas, cabecera = encontrada
            precios = _columnas_precio(cabecera)
            indice_precio = selecciones_precio.get(indice_hoja)
            if len(precios) > 1 and indice_precio is None:
                # Se acumulan todas las hojas ambiguas para preguntar una sola
                # vez; antes se abortaba en la primera y el usuario tenia que
                # repetir la seleccion hoja por hoja.
                opciones_pendientes.extend(
                    {
                        "hoja": hoja.title,
                        "hoja_indice": indice_hoja,
                        "columna": _texto(cabecera[indice]),
                        "columna_indice": indice,
                    }
                    for indice in precios
                )
                continue
            if indice_precio is not None and indice_precio not in precios:
                raise ErrorIngesta(
                    f"La columna de precio seleccionada no existe en la hoja {hoja.title}"
                )
            if len(precios) == 1:
                indice_precio = precios[0]
            try:
                filas_hoja, errores_hoja, detalle_hoja = _extraer_filas(
                    filas,
                    precio_indice=indice_precio,
                    columnas_forzadas=columnas,
                    indice_cabecera_forzado=indice_cabecera,
                    origen_base=_origen_xlsx(hoja, indice_hoja, indice_cabecera),
                )
            except CabeceraIngestaAusente:
                continue
            productos.extend(filas_hoja)
            errores += errores_hoja
            detalles.extend(detalle_hoja)
            if len(productos) + errores > MAX_FILAS_ARCHIVO:
                raise ErrorIngesta(
                    f"El archivo supera el maximo de {MAX_FILAS_ARCHIVO} filas"
                )
    finally:
        libro.close()
    if opciones_pendientes:
        raise SeleccionPrecioRequerida(opciones_pendientes)
    if not productos:
        raise ErrorIngesta("El libro no contiene una tabla con codigo, nombre y precio")
    return productos, errores, detalles


def _extraer_fichas_etiquetadas(texto: str) -> tuple[list[dict[str, Any]], int, list[str]]:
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
                    _producto_desde_fila(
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
        etiqueta = _clave(coincidencia.group(1))
        campo = _POR_SINONIMO.get(etiqueta)
        if campo is None:
            if etiqueta.startswith(("sku", "codigo", "cod", "referencia")):
                campo = "codigo"
            elif etiqueta.startswith(
                ("descripcion", "description", "producto", "nombre", "articulo")
            ):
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


def _extraer_docx(
    contenido: bytes, paginas: int | None = None
) -> tuple[list[dict[str, Any]], int, list[str]]:
    _validar_paquete(contenido)
    paginas = _contar_paginas_docx(contenido) if paginas is None else paginas
    _validar_paginas_docx(paginas)
    try:
        documento = Document(io.BytesIO(contenido))
    except (PackageNotFoundError, zipfile.BadZipFile, OSError, ValueError) as exc:
        raise ErrorIngesta("No se pudo leer el documento Word") from exc

    productos: list[dict[str, Any]] = []
    errores = 0
    detalles: list[str] = []
    for tabla in documento.tables:
        try:
            productos_tabla, errores_tabla, detalle_tabla = _extraer_filas(
                ([celda.text for celda in fila.cells] for fila in tabla.rows)
            )
        except CabeceraIngestaAusente:
            continue
        productos.extend(productos_tabla)
        errores += errores_tabla
        detalles.extend(detalle_tabla)
        if len(productos) + errores > MAX_FILAS_ARCHIVO:
            raise ErrorIngesta(
                f"El archivo supera el maximo de {MAX_FILAS_ARCHIVO} filas"
            )
    if not productos:
        texto = "\n".join(
            parrafo.text.strip()
            for parrafo in documento.paragraphs
            if parrafo.text.strip()
        )
        productos, errores, detalles = _extraer_fichas_etiquetadas(texto)
    if not productos:
        if errores:
            raise ArchivoSinFilasValidas(
                errores,
                "No se encontro ninguna ficha valida: " + "; ".join(detalles),
            )
        raise ErrorIngesta(
            "El documento no contiene tablas ni fichas con codigo, descripcion y precio"
        )
    return productos, errores, detalles


def _validar_paginas_docx(paginas: int) -> None:
    if paginas > MAX_PAGINAS_DOCX:
        raise ErrorIngesta(
            f"El documento Word supera el maximo de {MAX_PAGINAS_DOCX} paginas"
        )


def _contar_paginas_docx(contenido: bytes) -> int:
    """Renderiza el DOCX aislado y cuenta sus páginas PDF resultantes."""
    ejecutable = shutil.which("libreoffice") or shutil.which("soffice")
    if not ejecutable:
        raise ErrorIngesta(
            "No esta disponible el conversor de documentos Word para validar sus paginas"
        )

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
            entorno.update(
                {
                    "HOME": str(directorio),
                    "XDG_CACHE_HOME": str(cache),
                    "XDG_CONFIG_HOME": str(configuracion),
                }
            )
            conversion = subprocess.run(
                [
                    ejecutable,
                    "--headless",
                    f"-env:UserInstallation={perfil.as_uri()}",
                    "--convert-to",
                    "pdf",
                    "--outdir",
                    str(salida),
                    str(entrada),
                ],
                capture_output=True,
                text=True,
                env=entorno,
                timeout=TIEMPO_MAXIMO_PAGINACION_DOCX_SEGUNDOS,
                check=False,
            )
            archivo_pdf = salida / "documento.pdf"
            if conversion.returncode != 0 or not archivo_pdf.is_file():
                logger.warning(
                    "No se pudo paginar el documento Word con LibreOffice: %s",
                    conversion.stderr.strip() or conversion.stdout.strip(),
                )
                raise ErrorIngesta(
                    "No se pudo determinar la cantidad de paginas del documento Word"
                )
            with archivo_pdf.open("rb") as archivo:
                paginas = len(PdfReader(archivo, strict=True).pages)
    except ErrorIngesta:
        raise
    except subprocess.TimeoutExpired as exc:
        raise ErrorIngesta(
            "La paginacion del documento Word excedio el tiempo permitido"
        ) from exc
    except (OSError, PdfReadError, ValueError) as exc:
        raise ErrorIngesta(
            "No se pudo determinar la cantidad de paginas del documento Word"
        ) from exc

    if paginas < 1:
        raise ErrorIngesta(
            "No se pudo determinar la cantidad de paginas del documento Word"
        )
    return paginas


def _filas_pdf(texto: str) -> list[list[str]]:
    resultado: list[list[str]] = []
    for numero, linea in enumerate(io.StringIO(texto), start=1):
        if numero > MAX_LINEAS_TEXTO_ARCHIVO:
            raise ErrorIngesta(
                f"El archivo supera el maximo de {MAX_LINEAS_TEXTO_ARCHIVO} lineas de texto"
            )
        if not linea.strip():
            continue
        separador = _separador(linea)
        if separador:
            resultado.append(next(csv.reader([linea], delimiter=separador, skipinitialspace=True)))
        elif re.search(r"\s{2,}", linea.strip()):
            resultado.append(re.split(r"\s{2,}", linea.strip()))
        else:
            resultado.append(linea.split())
    return resultado


# --- Lectura por coordenadas de PDF -----------------------------------------
# Un mismo PDF puede traer una tabla, varias columnas de productos o fichas.
# El lector por coordenadas reconstruye, por pagina, las lineas visuales y las
# divide en "bandas" (una por columna de codigos) para no perder los productos
# de la segunda columna ni mezclar el precio de una columna con el nombre de la
# otra. Las heuristicas descartan medidas (16MM, 3/8") como posibles codigos.
PATRON_CODIGO_PDF = re.compile(r"^[A-Z0-9][A-Z0-9._/-]{2,}$", re.IGNORECASE)
PATRON_PRECIO_PDF = re.compile(r"^\$?\s*\d[\d.,]*$")
PATRON_MEDIDA_PDF = re.compile(
    r"^\d+(?:[.,]\d+)?\s*(?:MM|CM|MTS?|M|KGS?|GRS?|LTS?|L|PUL|UN|U|X|PULG|\"|''|/)$",
    re.IGNORECASE,
)
# Patrones de textos que claramente NO son codigos de producto sino fechas,
# telefonos o medidas que se confunden con codigos.
PATRON_NO_CODIGO_TEXTO = re.compile(
    r"^(?:\d{1,2}[-/]\d{1,2}[-/]\d{2,4}"   # fechas: 04-5-2026
    r"|\d{7,}$"                               # solo numeros largos: 2373580
    r"|\d+[Xx]\d+(?:[/]\d+)?$"               # medidas: 14X1/2, 7.5MX25MM
    r"|\d+[/]\d+[Xx]\d+)"                     # medidas: 1/2X14
)
ETIQUETAS_PDF = frozenset(
    {
        "cod", "codigo", "codigos", "sku", "referencia", "ref", "item", "prc",
        "descripcion", "descripciones", "producto", "articulo", "imagen",
        "precio", "precios", "pvp", "bs", "bsf", "usd", "medida", "medidas",
        "unidad", "unidades", "cantidad", "disponible", "marca",
    }
)
TOLERANCIA_LINEA_PDF = 1.5
SALTO_COLUMNA_PDF = 25.0
DISTANCIA_MAXIMA_PDF = 15.0

# --- Catalogos en cuadros ----------------------------------------------------
# Algunos proveedores arman el catalogo como una rejilla de tarjetas dibujadas:
# cada producto es un recuadro con su descripcion, "CODIGO X", "MIN. EMP. N" y
# "Ref. precio". La rejilla real se reconstruye con los bordes verticales de la
# pagina, que a diferencia del texto no se desalinean: cada tarjeta queda
# delimitada por el borde vertical de su izquierda y el de su derecha. Leerla
# como filas de texto mezcla descripciones de tarjetas vecinas, y leerla como
# tabla con pdfplumber mezcla celdas de varias tarjetas en una sola columna.
PATRON_ETIQUETA_CODIGO = re.compile(r"^C[OÓ]DIGO$", re.IGNORECASE)
PATRON_ETIQUETA_PRECIO = re.compile(r"^Ref\.?$", re.IGNORECASE)
# Marcas de que la pagina usa el formato de cuadros. Se buscan sobre el texto
# ya extraido para no abrir el PDF con pdfplumber por segunda vez cuando el
# catalogo trae tablas o fichas normales.
PATRON_MARCA_CODIGO = re.compile(r"C[OÓ]DIGO", re.IGNORECASE)
PATRON_MARCA_CODIGO_COLUMNA = re.compile(r"C[OÓ]DIGO\s*:", re.IGNORECASE)
PATRON_MARCA_REF = re.compile(r"\bRef\s*:", re.IGNORECASE)
PATRON_MARCA_PRECIO = re.compile(r"Ref\.", re.IGNORECASE)
MINIMO_MARCAS_CUADROS = 5
LADO_MINIMO_BORDE = 20.0
ANCHO_MINIMO_TARJETA = 60.0
TOLERANCIA_BORDE_PDF = 2.0
TOLERANCIA_RENGLON_TARJETA = 3.0

# --- Catalogos de columnas sin bordes ---------------------------------------
# Muchos proveedores no dibujan la rejilla: la pagina trae bloques de texto
# alineados en columnas separadas por espacios en blanco. Dos familias:
#   * etiquetas por producto ("Ref:", "Marca:", "Precio:") en cada renglon;
#   * etiquetas de columna ("CODIGO:", "MARCA:", "MEDIDA:") bajo un titulo.
# En ambos casos la celda se reconstruye cortando el renglon por el hueco
# horizontal, porque dos productos vecinos comparten la misma linea base y
# separarlos por palabra mezcla el nombre de uno con el precio del otro.
SALTO_CELDA_PDF = 40.0
AGRUPE_RENGLON_PDF = 3
ANCHO_MAXIMO_COLUMNA_PDF = 80.0
PATRON_ETIQUETA_REF = re.compile(r"^Ref\s*:?\s*(\S+)$", re.IGNORECASE)
PATRON_ETIQUETA_PRECIO_COLUMNA = re.compile(
    r"^Precio\s*:\s*\$?\s*([\d.,]+)$", re.IGNORECASE
)
PATRON_MARCA_PRECIO_COLUMNA = re.compile(
    r"Precio\s*:\s*\$?\s*\d", re.IGNORECASE
)
PATRON_ETIQUETA_MARCA_COLUMNA = re.compile(r"^Marca\s*:\s*(.+)$", re.IGNORECASE)
PATRON_ETIQUETA_EXISTENCIA = re.compile(
    r"^Existencia\s*:?\s*(\d+)", re.IGNORECASE
)
PATRON_ETIQUETA_CODIGO_COLUMNA = re.compile(
    r"^C[oó]digo\s*:?\s*(\S*)$", re.IGNORECASE
)
PATRON_PRECIO_DOLAR = re.compile(r"^\$\s*([\d.,]+)$")
PATRON_MARCA_PRECIO_DOLAR = re.compile(r"\$\s*\d")

# --- Catalogos de tabla con precio en dolares -------------------------------
# Otro formato muy comun: cada renglon de cabecera de producto trae "COD." mas
# el codigo, debajo la descripcion repartida en varios renglones y al final una
# fila de tabla con "EMPAQUE PRECIO/UND MARCA", por ejemplo "$ 8,56 MAKITA".
# El precio y la marca se leen de esa fila; la descripcion es lo que queda
# entre el codigo y la seccion de origen/empaque.
# "COD." puede venir solo o pegado a su codigo ("COD. A-84109"); el ancla de
# columna es la palabra COD. y el inicio de bloque acepta las dos formas.
PATRON_ETIQUETA_COD_PUNTO = re.compile(r"^COD\.?$", re.IGNORECASE)
PATRON_INICIO_BLOQUE_COD = re.compile(r"^COD\.", re.IGNORECASE)
PATRON_MARCA_COD_PUNTO = re.compile(r"\bCOD\.", re.IGNORECASE)
PATRON_FIN_DESCRIPCION = re.compile(
    r"^(?:origen|importado|nacional|empaque|marca|precio)$", re.IGNORECASE
)
PATRON_PRECIO_EN_LINEA = re.compile(r"\$\s*([\d.,]+)")
PATRON_CODIGO_SUELTO = re.compile(r"^[A-Z0-9][A-Z0-9._/-]{2,}$", re.IGNORECASE)
# Renglones que forman parte de la ficha pero no son el nombre del producto.
PATRON_RUIDO_FICHA_PDF = re.compile(
    r"^(?:ref\.?$|precio\b|marca\s*:|min\.?|cant\.?|grupo\b|existencia\b|"
    r"bulto\b|sub\s*empaque|empaque\b|medida\s*:|origen\b)",
    re.IGNORECASE,
)


def _es_codigo_pdf(valor: str) -> bool:
    """Un codigo de catalogo real: alfanumerico, con digito y sin medidas."""
    texto = valor.strip()
    if not PATRON_CODIGO_PDF.fullmatch(texto):
        return False
    # Un decimal con uno o dos decimales es un precio, nunca un codigo.
    # Aceptarlo inventaba filas en catalogos con columnas "Uni/Pack" y precio
    # (por ejemplo, codigo "20.00" con nombre "PZA 5").
    if PATRON_CODIGO_DECIMAL.fullmatch(texto):
        return False
    # Rechazar textos que claramente no son codigos (fechas, telefonos,
    # medidas con formato 14X1/2, etc.)
    if PATRON_NO_CODIGO_TEXTO.fullmatch(texto):
        return False
    tiene_digito = any(caracter.isdigit() for caracter in texto)
    tiene_letra = any(caracter.isalpha() for caracter in texto)
    if not tiene_digito:
        return False
    # "U16" o "TA20" son codigos validos; "16" o "110" son medidas. Los
    # codigos puramente numericos se aceptan solo si son largos (10102006).
    if not tiene_letra and len(texto) < 5:
        return False
    return PATRON_MEDIDA_PDF.fullmatch(texto) is None


def _es_codigo_cuadro_pdf(valor: str) -> bool:
    """Codigo dentro de una tarjeta etiquetada "CODIGO".

    Ahi el valor despues de la etiqueta es el codigo por definicion, asi que se
    admiten codigos puramente numericos y largos (los 12 digitos de TAMBOTORCA),
    que fuera de ese contexto se confunden con telefonos. Se sigue rechazando
    una medida y un precio decimal.
    """
    texto = valor.strip()
    if not PATRON_CODIGO_PDF.fullmatch(texto):
        return False
    if not any(caracter.isdigit() for caracter in texto):
        return False
    if PATRON_CODIGO_DECIMAL.fullmatch(texto):
        return False
    return PATRON_MEDIDA_PDF.fullmatch(texto) is None


def _es_precio_pdf(valor: str) -> bool:
    return PATRON_PRECIO_PDF.fullmatch(valor.replace(" ", "")) is not None


def _es_catalogo_de_cuadros(texto: str) -> bool:
    """Decide si el PDF usa el formato de tarjetas dibujadas.

    Se cuenta sobre el texto ya extraido. Abrir el documento otra vez para
    decidirlo cuesta decenas de segundos en catalogos de cientos de paginas
    que no usan cuadros, y no aporta nada: los catalogos de tarjetas repiten
    las etiquetas "CODIGO" y "Ref." cientos de veces.
    """
    if len(PATRON_MARCA_CODIGO.findall(texto)) < MINIMO_MARCAS_CUADROS:
        return False
    return len(PATRON_MARCA_PRECIO.findall(texto)) >= MINIMO_MARCAS_CUADROS


def _es_catalogo_de_columnas(texto: str) -> bool:
    """Decide si el PDF usa columnas con etiquetas por producto (Ref:/Precio:)."""
    if len(PATRON_MARCA_REF.findall(texto)) < MINIMO_MARCAS_CUADROS:
        return False
    return (
        len(PATRON_MARCA_PRECIO_COLUMNA.findall(texto)) >= MINIMO_MARCAS_CUADROS
    )


def _es_catalogo_de_etiquetas(texto: str) -> bool:
    """Decide si el PDF usa etiquetas de columna (CODIGO:/MARCA:/MEDIDA:)."""
    if len(PATRON_MARCA_CODIGO_COLUMNA.findall(texto)) < MINIMO_MARCAS_CUADROS:
        return False
    return len(PATRON_MARCA_PRECIO_DOLAR.findall(texto)) >= MINIMO_MARCAS_CUADROS


def _pagina_en_cuadros(palabras: list[dict[str, Any]]) -> bool:
    """True si la pagina trae etiquetas de codigo y de precio."""
    etiquetas = {palabra["text"] for palabra in palabras}
    return any(PATRON_ETIQUETA_CODIGO.match(texto) for texto in etiquetas) and any(
        PATRON_ETIQUETA_PRECIO.match(texto) for texto in etiquetas
    )


def _bordes_verticales_pdf(pagina: _PaginaPlana) -> list[tuple[float, float, float]]:
    """Bordes verticales dibujados de la pagina, como (x, arriba, abajo).

    Son las lineas del recuadro de cada tarjeta. El texto se desalinea de un
    producto a otro, pero el dibujo no: por eso la rejilla se arma con ellos.

    Si no se detectan bordes dibujados (PyMuPDF puede no detectar las mismas
    lineas que pdfplumber), se intenta inferir las columnas a partir de la
    posicion de las etiquetas "C[OÓ]DIGO" en la pagina. Esto permite extraer
    catalogos como TAMBOTORCA que usan tarjetas sin bordes explicitos.
    """
    bordes: list[tuple[float, float, float]] = []
    for rect in pagina.rects:
        if rect.get("width", 0) <= 2 and rect.get("height", 0) >= LADO_MINIMO_BORDE:
            bordes.append(
                (
                    (float(rect["x0"]) + float(rect["x1"])) / 2,
                    float(rect["top"]),
                    float(rect["bottom"]),
                )
            )
    for linea in pagina.lines:
        x0, x1 = sorted((float(linea["x0"]), float(linea["x1"])))
        arriba, abajo = sorted((float(linea["top"]), float(linea["bottom"])))
        if x1 - x0 <= 2 and abajo - arriba >= LADO_MINIMO_BORDE:
            bordes.append(((x0 + x1) / 2, arriba, abajo))

    # Fallback: inferir columnas desde la posicion de etiquetas "CODIGO"
    if not bordes:
        COLUMNA_BUCKET_PTS = 20.0
        anchos_columna: dict[float, int] = {}
        for palabra in pagina.palabras:
            if PATRON_ETIQUETA_CODIGO.match(palabra["text"]):
                bucket = round(float(palabra["x0"]) / COLUMNA_BUCKET_PTS) * COLUMNA_BUCKET_PTS
                anchos_columna[bucket] = anchos_columna.get(bucket, 0) + 1
        # Filtrar por buckets con al menos 2 ocurrencias (descarta ruido)
        buckets_ordenados = sorted(
            x for x, count in anchos_columna.items() if count >= 2
        )
        if buckets_ordenados:
            # Crear bordes virtuales: borde izq al primer bucket - delta,
            # borde der al ultimo bucket + delta, y bordes entre columnas
            x_min = buckets_ordenados[0] - 10.0
            x_max = buckets_ordenados[-1] + 10.0
            bordes.append((x_min, 0.0, 900.0))
            for i in range(len(buckets_ordenados) - 1):
                x_medio = (buckets_ordenados[i] + buckets_ordenados[i + 1]) / 2
                bordes.append((x_medio, 0.0, 900.0))
            bordes.append((x_max, 0.0, 900.0))

    return bordes


def _caja_tarjeta_pdf(
    x0: float,
    x1: float,
    centro: float,
    bordes: list[tuple[float, float, float]],
) -> tuple[float, float, float, float] | None:
    """Delimita la tarjeta que contiene la etiqueta, con sus bordes vecinos."""
    izquierda = [
        borde
        for borde in bordes
        if borde[0] <= x0 + TOLERANCIA_BORDE_PDF
        and borde[1] - TOLERANCIA_BORDE_PDF
        <= centro
        <= borde[2] + TOLERANCIA_BORDE_PDF
    ]
    derecha = [
        borde
        for borde in bordes
        if borde[0] >= x1 - TOLERANCIA_BORDE_PDF
        and borde[1] - TOLERANCIA_BORDE_PDF
        <= centro
        <= borde[2] + TOLERANCIA_BORDE_PDF
    ]
    if not izquierda or not derecha:
        return None
    inicio = max(izquierda, key=lambda borde: borde[0])
    fin = min(derecha, key=lambda borde: borde[0])
    if fin[0] - inicio[0] < ANCHO_MINIMO_TARJETA:
        return None
    return (inicio[0], min(inicio[1], fin[1]), fin[0], max(inicio[2], fin[2]))


def _lineas_de_caja_pdf(
    palabras: list[dict[str, Any]],
    caja: tuple[float, float, float, float],
) -> list[list[str]]:
    """Agrupa en renglones las palabras que caen dentro de la tarjeta."""
    izquierda, arriba, derecha, abajo = caja
    dentro = [
        palabra
        for palabra in palabras
        if izquierda
        <= (float(palabra["x0"]) + float(palabra["x1"])) / 2
        <= derecha
        and arriba <= (float(palabra["top"]) + float(palabra["bottom"])) / 2 <= abajo
    ]
    dentro.sort(key=lambda palabra: (float(palabra["top"]), float(palabra["x0"])))
    renglones: list[list[Any]] = []
    for palabra in dentro:
        tope = float(palabra["top"])
        if renglones and abs(renglones[-1][0] - tope) <= TOLERANCIA_RENGLON_TARJETA:
            renglones[-1][1].append(palabra)
        else:
            renglones.append([tope, [palabra]])
    return [
        [
            str(palabra["text"])
            for palabra in sorted(grupo[1], key=lambda parte: float(parte["x0"]))
        ]
        for grupo in renglones
    ]


def _ficha_tarjeta_pdf(
    renglones: list[list[str]],
) -> tuple[str, str, str] | None:
    """Extrae (codigo, nombre, precio) de los renglones de una tarjeta.

    La descripcion es todo lo que esta antes de la etiqueta del codigo: asi el
    "MIN. EMP." de la misma tarjeta no se cuela en el nombre ni se mezcla con
    la descripcion del producto vecino.
    """
    codigo: str | None = None
    precio: str | None = None
    nombre: list[str] = []
    for tokens in renglones:
        primero = tokens[0]
        if PATRON_ETIQUETA_CODIGO.match(primero):
            if codigo is None and len(tokens) > 1:
                unido = "".join(tokens[1:])
                if _es_codigo_cuadro_pdf(unido):
                    codigo = unido
                elif _es_codigo_cuadro_pdf(tokens[1]):
                    codigo = tokens[1]
            continue
        if PATRON_ETIQUETA_PRECIO.match(primero):
            # El precio llega partido en dos fragmentos en muchas tarjetas
            # ("9 " + ".19"), por eso se unen sin espacios.
            if precio is None:
                precio = "".join(tokens[1:]).strip()
            continue
        if codigo is None:
            nombre.extend(tokens)
    if not codigo or not precio:
        return None
    return codigo, " ".join(nombre), precio


def _extraer_pdf_cuadros(
    paginas: list[_PaginaPlana],
) -> tuple[list[dict[str, Any]], int, list[str]]:
    """Extrae catalogos armados como tarjetas dibujadas, una ficha por recuadro.

    Cada tarjeta es un rectangulo con la descripcion arriba, "CODIGO X",
    "MIN. EMP. N" y "Ref. precio". Leerlo como texto plano mezcla los nombres
    de las tarjetas vecinas (vienen en el mismo renglon) y leerlo como tabla
    apila celdas de varias tarjetas en una columna. Aqui cada ficha se arma
    dentro de los bordes de su propio recuadro.
    """
    if not paginas:
        return [], 0, []
    productos: list[dict[str, Any]] = []
    errores: list[str] = []
    for numero_pagina, pagina in enumerate(paginas, start=1):
        try:
            fichas = _fichas_cuadros_pagina(pagina)
        except Exception as exc:
            logger.info(
                "No se pudo leer la pagina %s del PDF: %s", numero_pagina, exc
            )
            continue
        for codigo, nombre, precio in fichas:
            numero_fila = len(productos) + len(errores) + 1
            if numero_fila > MAX_FILAS_ARCHIVO:
                raise ErrorIngesta(
                    f"El archivo supera el maximo de {MAX_FILAS_ARCHIVO} filas"
                )
            if not nombre.strip():
                errores.append(
                    f"Fila {numero_fila}: la ficha {codigo} de la pagina "
                    f"{numero_pagina} no trae descripcion"
                )
                continue
            try:
                productos.append(
                    _producto_desde_fila(
                        [codigo, nombre, precio],
                        {"codigo": 0, "nombre": 1, "precio": 2},
                        numero_fila,
                        origen={
                            "pagina": numero_pagina,
                            "texto_ancla": codigo,
                        },
                    )
                )
            except ErrorIngesta as exc:
                errores.append(str(exc))
    return productos, len(errores), errores[:MAX_ERRORES_DETALLE]


def _fichas_cuadros_pagina(pagina: _PaginaPlana) -> list[tuple[str, str, str]]:
    """Devuelve las fichas (codigo, nombre, precio) de una pagina de tarjetas."""
    palabras = pagina.palabras
    if not palabras or not _pagina_en_cuadros(palabras):
        return []
    bordes = _bordes_verticales_pdf(pagina)

    if bordes:
        # Ruta con bordes: delimita tarjetas por los bordes verticales
        fichas: list[tuple[str, str, str]] = []
        vistas: set[tuple[float, float, float, float]] = set()
        for palabra in palabras:
            if not PATRON_ETIQUETA_CODIGO.match(palabra["text"]):
                continue
            caja = _caja_tarjeta_pdf(
                float(palabra["x0"]),
                float(palabra["x1"]),
                (float(palabra["top"]) + float(palabra["bottom"])) / 2,
                bordes,
            )
            if caja is None or caja in vistas:
                continue
            vistas.add(caja)
            ficha = _ficha_tarjeta_pdf(_lineas_de_caja_pdf(palabras, caja))
            if ficha is not None:
                fichas.append(ficha)
        return fichas

    # Ruta sin bordes: busca CODIGO y REF en la pagina y los empareja
    # por orden de aparicion (cada CODIGO con el REF de la misma fila).
    fichas: list[tuple[str, str, str]] = []
    ordenadas = sorted(palabras, key=lambda w: (w["top"], w["x0"]))

    # Encontrar CODIGO → code, nombre
    codigo_items: list[tuple[float, str, str]] = []
    i = 0
    while i < len(ordenadas):
        w = ordenadas[i]
        if not PATRON_ETIQUETA_CODIGO.match(w["text"]):
            i += 1
            continue
        # Codigo: palabra con digitos a la derecha en la misma linea
        codigo = None
        for j in range(i + 1, min(i + 5, len(ordenadas))):
            sig = ordenadas[j]
            if abs(sig["top"] - w["top"]) > 10:
                break
            if PATRON_CODIGO_PDF.fullmatch(sig["text"]) and any(c.isdigit() for c in sig["text"]):
                codigo = sig["text"]
                break
        if not codigo:
            i += 1
            continue
        # Nombre: palabras arriba del CODIGO (misma zona x)
        nombre_parts: list[str] = []
        for j in range(i - 1, max(i - 15, -1), -1):
            ant = ordenadas[j]
            if abs(ant["x0"] - w["x0"]) > 50 or abs(ant["top"] - w["top"]) > 25:
                continue
            if PATRON_ETIQUETA_CODIGO.match(ant["text"]):
                break
            nombre_parts.insert(0, ant["text"])
        codigo_items.append((w["top"], codigo, " ".join(nombre_parts).strip()))
        i += 1

    # Encontrar REF → price
    ref_items: list[tuple[float, str]] = []
    i = 0
    while i < len(ordenadas):
        w = ordenadas[i]
        if not PATRON_ETIQUETA_PRECIO.match(w["text"]):
            i += 1
            continue
        precio = None
        for j in range(i + 1, min(i + 5, len(ordenadas))):
            sig = ordenadas[j]
            if abs(sig["top"] - w["top"]) > 10:
                break
            try:
                val = sig["text"].replace(",", ".").replace("$", "")
                float(val)
                if any(c.isdigit() for c in val) and len(val.replace(".", "")) >= 2:
                    precio = val
                    break
            except ValueError:
                continue
        if precio:
            ref_items.append((w["top"], precio))
        i += 1

    if not codigo_items or not ref_items:
        return fichas

    # Emparejar CODIGO y REF por orden: cada fila tiene N CODIGOS (uno por
    # columna) seguidos por N REF (uno por columna).
    # Agrupar por fila (top cercano)
    grupos_c = []
    for item in codigo_items:
        if not grupos_c or abs(item[0] - grupos_c[-1][0][0]) > 25:
            grupos_c.append([item])
        else:
            grupos_c[-1].append(item)

    grupos_r = []
    for item in ref_items:
        if not grupos_r or abs(item[0] - grupos_r[-1][0][0]) > 25:
            grupos_r.append([item])
        else:
            grupos_r[-1].append(item)

    for gc in grupos_c:
        # Buscar grupo REF mas cercano debajo
        c_top = gc[0][0]
        mejor_gr = None
        for gr in grupos_r:
            if gr[0][0] > c_top - 10:
                mejor_gr = gr
                break
        if not mejor_gr:
            continue
        # Emparejar dentro del grupo: 1er CODIGO con 1er REF, etc.
        gc_ord = sorted(gc, key=lambda x: x[1])
        gr_ord = sorted(mejor_gr, key=lambda x: x[1])
        for ci, (_, codigo, nombre) in enumerate(gc_ord):
            if ci < len(gr_ord):
                precio = gr_ord[ci][1]
                if codigo and precio and nombre:
                    fichas.append((codigo, nombre, precio))

    return fichas


def _agrupar_tarjetas_en_columna(
    palabras: list[dict[str, Any]],
    fichas: list[tuple[str, str, str]],
) -> None:
    """Agrupa palabras de una columna en tarjetas individuales.

    Cada tarjeta tiene esta estructura:
        [nombre del producto]  ← una o mas lineas
        CÓDIGO <codigo>       ← linea con etiqueta CODIGO
        MIN. EMP. <n>         ← opcional
        Ref. <precio>         ← linea con etiqueta Ref.

    El nombre va ANTES del CODIGO. La tarjeta se delimita desde el
    CODIGO actual hasta el siguiente CODIGO de la misma columna.
    """
    renglones_agrupados: list[list[dict[str, Any]]] = []
    for w in palabras:
        if renglones_agrupados and abs(renglones_agrupados[-1][0]["top"] - w["top"]) <= 3:
            renglones_agrupados[-1].append(w)
        else:
            renglones_agrupados.append([w])

    lineas = [
        " ".join(str(p["text"]) for p in sorted(g, key=lambda x: x["x0"]))
        for g in renglones_agrupados
    ]

    # Identificar tarjetas: buscar CODIGO -> atras para nombre, adelante para precio
    indices_codigo = [
        i for i, linea in enumerate(lineas)
        if PATRON_ETIQUETA_CODIGO.match(linea.split()[0] if linea.split() else "")
    ]

    for idx, i in enumerate(indices_codigo):
        # Codigo
        codigo_texto = _extraer_codigo_desde_renglon(lineas[i])
        # Nombre: lineas entre el CODIGO anterior y este CODIGO
        inicio_nombre = (indices_codigo[idx - 1] + 1) if idx > 0 else 0
        nombre = " ".join(lineas[inicio_nombre:i]).strip()
        # Precio: buscar "Ref." en lineas despues del CODIGO
        fin_bloque = indices_codigo[idx + 1] if idx + 1 < len(indices_codigo) else len(lineas)
        precio = None
        for j in range(i + 1, fin_bloque):
            if "Ref." in lineas[j]:
                precio = lineas[j].split("Ref.")[-1].strip().replace(",", ".")
                break
        if codigo_texto and precio and nombre:
            fichas.append((codigo_texto, nombre, precio))


def _extraer_codigo_desde_renglon(linea: str) -> str:
    """Extrae el codigo de una linea tipo 'CÓDIGO 1100029009A3'."""
    partes = linea.split()
    if len(partes) >= 2:
        return partes[-1]
    return partes[0] if partes else ""


def _agregar_tarjeta(
    codigo: str,
    renglones: list[str],
    fichas: list[tuple[str, str, str]],
) -> None:
    """Extrae nombre y precio de los renglones entre CODIGO y Ref."""
    precio: str | None = None
    nombre: list[str] = []
    for linea in renglones:
        if linea.startswith("MIN.") or linea.startswith("CANT."):
            continue
        if "Ref." in linea:
            precio = linea.split("Ref.")[-1].strip().replace(",", ".")
            continue
        nombre.append(linea.strip())
    if codigo and precio:
        nombre_str = " ".join(nombre).strip()
        if nombre_str:
            fichas.append((codigo, nombre_str, precio))


def _celdas_pagina_pdf(pagina: _PaginaPlana) -> list[tuple[float, float, str]]:
    """Divide la pagina en celdas (tope, izquierda, texto) por huecos.

    Se conserva para los formatos donde cada renglon es una sola ficha. Los
    catalogos en columnas usan ``_columnas_de_palabras_pdf``, que reparte por
    la posicion de cada palabra y no depende del ancho del hueco.
    """
    palabras = pagina.palabras
    if not palabras:
        return []
    renglones: dict[int, list[dict[str, Any]]] = {}
    for palabra in palabras:
        indice = round(float(palabra["top"]) / AGRUPE_RENGLON_PDF)
        renglones.setdefault(indice, []).append(palabra)
    celdas: list[tuple[float, float, str]] = []
    for indice in sorted(renglones):
        grupo = sorted(renglones[indice], key=lambda parte: float(parte["x0"]))
        actual = [grupo[0]]
        for palabra in grupo[1:]:
            if float(palabra["x0"]) - float(actual[-1]["x1"]) >= SALTO_CELDA_PDF:
                celdas.append(_celda_de(actual))
                actual = [palabra]
            else:
                actual.append(palabra)
        celdas.append(_celda_de(actual))
    return celdas


def _columnas_de_palabras_pdf(
    palabras: list[dict[str, Any]],
    patron_ancla: re.Pattern[str],
) -> list[list[tuple[float, float, str]]]:
    """Reparte las palabras en columnas usando la x de la etiqueta ancla.

    La etiqueta ("Ref:" o "CODIGO:") aparece en todas las columnas a la misma
    altura horizontal, asi que su x marca el inicio de cada una. Entre dos
    anclas vecinas la frontera es su punto medio, y cada palabra cae en la
    columna donde esta su centro. Asi el nombre de una tarjeta nunca se mezcla
    con el precio de la vecina, aunque el hueco entre ellas sea pequeno.
    """
    anclas = sorted(
        {
            round(float(palabra["x0"]), 1)
            for palabra in palabras
            if patron_ancla.match(str(palabra["text"]))
        }
    )
    if not anclas:
        return []
    cortes = _cortes_de_columnas_pdf(anclas)
    columnas: dict[int, list[tuple[float, float, str]]] = {}
    for palabra in palabras:
        # Se usa el borde izquierdo, no el centro: un titulo largo puede
        # invadir la columna vecina y quedaria asignado a la tarjeta equivocada.
        columnas.setdefault(_banda_de_pdf(float(palabra["x0"]), cortes), []).append(
            (float(palabra["top"]), float(palabra["x0"]), str(palabra["text"]))
        )
    return [
        sorted(columnas[banda], key=lambda parte: (parte[0], parte[1]))
        for banda in sorted(columnas)
    ]


def _renglones_de_columna_pdf(
    columna: list[tuple[float, float, str]],
) -> list[str]:
    """Agrupa la columna en renglones de texto, de arriba abajo."""
    renglones: list[list[tuple[float, float, str]]] = []
    for palabra in columna:
        if renglones and abs(renglones[-1][0][0] - palabra[0]) <= AGRUPE_RENGLON_PDF:
            renglones[-1].append(palabra)
        else:
            renglones.append([palabra])
    return [
        " ".join(parte[2] for parte in sorted(grupo, key=lambda p: p[1]))
        for grupo in renglones
    ]


def _celda_de(palabras: list[dict[str, Any]]) -> tuple[float, float, str]:
    return (
        round(float(palabras[0]["top"]), 1),
        round(float(palabras[0]["x0"]), 1),
        " ".join(str(palabra["text"]) for palabra in palabras),
    )


def _agrupar_anclas_pdf(anclas: Iterable[float]) -> list[float]:
    """Agrupa anclas casi iguales: la misma columna puede tener x con pequenas
    diferencias entre productos (238.8 y 241.1), y tomarlas como dos columnas
    partiria la tarjeta por la mitad."""
    grupos: list[list[float]] = []
    for x in sorted(set(anclas)):
        if grupos and x - grupos[-1][-1] < ANCHO_MAXIMO_COLUMNA_PDF:
            grupos[-1].append(x)
        else:
            grupos.append([x])
    return [grupo[0] for grupo in grupos]


def _cortes_de_columnas_pdf(anclas: Iterable[float]) -> list[float]:
    """Punto medio entre anclas vecinas: la frontera real de cada columna."""
    ordenadas = _agrupar_anclas_pdf(anclas)
    return [
        (izquierda + derecha) / 2
        for izquierda, derecha in zip(ordenadas, ordenadas[1:])
    ]


def _banda_de_pdf(x: float, cortes: list[float]) -> int:
    for indice, corte in enumerate(cortes):
        if x < corte:
            return indice
    return len(cortes)


def _repartir_en_columnas_pdf(
    celdas: list[tuple[float, float, str]], anclas: Iterable[float]
) -> dict[int, list[tuple[float, float, str]]]:
    """Asigna cada celda a la columna de su ancla mas cercana."""
    cortes = _cortes_de_columnas_pdf(anclas)
    columnas: dict[int, list[tuple[float, float, str]]] = {}
    for celda in sorted(celdas):
        columnas.setdefault(_banda_de_pdf(celda[1], cortes), []).append(celda)
    return columnas


def _es_ruido_ficha_pdf(texto: str) -> bool:
    return PATRON_RUIDO_FICHA_PDF.match(texto.strip()) is not None


def _fichas_columnas_pagina(pagina: _PaginaPlana) -> list[tuple[str, str, str, str | None]]:
    """Fichas de catalogos con etiquetas por producto (Ref:/Marca:/Precio:).

    Cada producto ocupa un bloque vertical de renglones dentro de su columna;
    la columna se detecta por la x del propio "Ref:", que se repite en todas.
    """
    palabras = pagina.palabras
    if not palabras:
        return []
    fichas: list[tuple[str, str, str, str | None]] = []
    for columna in _columnas_de_palabras_pdf(palabras, PATRON_ETIQUETA_REF):
        actual: dict[str, Any] | None = None
        for texto in _renglones_de_columna_pdf(columna):
            referencia = PATRON_ETIQUETA_REF.match(texto)
            if referencia:
                if actual and actual["precio"]:
                    fichas.append(_ficha_desde_bloque_pdf(actual))
                actual = {
                    "codigo": referencia.group(1),
                    "nombre": [],
                    "precio": None,
                    "marca": None,
                }
                continue
            if actual is None:
                continue
            precio = PATRON_ETIQUETA_PRECIO_COLUMNA.match(texto)
            if precio:
                if actual["precio"] is None:
                    actual["precio"] = precio.group(1)
                continue
            marca = PATRON_ETIQUETA_MARCA_COLUMNA.match(texto)
            if marca:
                if actual["marca"] is None:
                    actual["marca"] = marca.group(1).strip()
                continue
            if _es_ruido_ficha_pdf(texto):
                continue
            if actual["precio"] is None and actual["nombre"] is not None:
                actual["nombre"].append(texto)
        if actual and actual["precio"]:
            fichas.append(_ficha_desde_bloque_pdf(actual))
    return fichas


def _ficha_desde_bloque_pdf(bloque: dict[str, Any]) -> tuple[str, str, str, str | None]:
    nombre = " ".join(bloque["nombre"] or []).strip()
    return (bloque["codigo"], nombre, bloque["precio"], bloque["marca"])


def _fichas_etiquetas_pagina(
    pagina: _PaginaPlana,
) -> list[tuple[str, str, str, str | None, int | None]]:
    """Fichas de catalogos con etiquetas de columna (CODIGO:/MARCA:/MEDIDA:).

    En cada columna el bloque de un producto se arma asi: arriba el nombre y el
    precio en dolares, despues su "CODIGO:", y debajo marca, medida y
    existencia. Por eso el nombre y el precio que vienen antes de un codigo son
    los de ESE codigo, y la marca y la existencia que vienen despues tambien.
    """
    palabras = pagina.palabras
    if not palabras:
        return []
    fichas: list[tuple[str, str, str, str | None, int | None]] = []
    for columna in _columnas_de_palabras_pdf(palabras, PATRON_ETIQUETA_CODIGO_COLUMNA):
        bloque: dict[str, Any] | None = None
        nombre: list[str] = []
        precio: str | None = None
        codigo_pendiente: str | None = None
        for texto in _renglones_de_columna_pdf(columna):
            encontrado = PATRON_ETIQUETA_CODIGO_COLUMNA.match(texto)
            if encontrado:
                if bloque and bloque["precio"]:
                    fichas.append(_ficha_etiquetas_desde_bloque(bloque))
                codigo_valor = encontrado.group(1) or ""
                if codigo_valor:
                    if precio:
                        bloque = {
                            "codigo": codigo_valor,
                            "nombre": " ".join(nombre).strip(),
                            "precio": precio,
                            "marca": None,
                            "existencia": None,
                        }
                    else:
                        bloque = None
                    codigo_pendiente = None
                else:
                    # "CODIGO:" sin el codigo adjunto: viene en la sgte linea
                    codigo_pendiente = True
                    bloque = None
                nombre = []
                precio = None
                continue
            if codigo_pendiente and any(c.isdigit() for c in texto):
                codigo_pendiente = None
                if precio:
                    bloque = {
                        "codigo": texto.strip(),
                        "nombre": " ".join(nombre).strip(),
                        "precio": precio,
                        "marca": None,
                        "existencia": None,
                    }
                nombre = []
                precio = None
                continue
            dolar = PATRON_PRECIO_DOLAR.match(texto)
            if dolar:
                if precio is None:
                    precio = dolar.group(1)
                continue
            encontrada_marca = PATRON_ETIQUETA_MARCA_COLUMNA.match(texto)
            if encontrada_marca:
                if bloque and bloque["marca"] is None:
                    bloque["marca"] = encontrada_marca.group(1).strip()
                continue
            encontrada_existencia = PATRON_ETIQUETA_EXISTENCIA.match(texto)
            if encontrada_existencia:
                if bloque and bloque["existencia"] is None:
                    bloque["existencia"] = int(encontrada_existencia.group(1))
                continue
            if _es_ruido_ficha_pdf(texto):
                continue
            if precio is None:
                nombre.append(texto)
        if bloque and bloque["precio"]:
            fichas.append(_ficha_etiquetas_desde_bloque(bloque))
    return fichas


def _ficha_etiquetas_desde_bloque(
    bloque: dict[str, Any],
) -> tuple[str, str, str, str | None, int | None]:
    return (
        bloque["codigo"],
        bloque["nombre"],
        bloque["precio"],
        bloque["marca"],
        bloque["existencia"],
    )


def _fichas_tabla_dolar_pagina(pagina: _PaginaPlana) -> list[tuple[str, str, str, str | None]]:
    """Fichas de catalogos con "COD." y una fila "PRECIO / UND" en dolares.

    La descripcion va entre el codigo y la seccion de origen; el precio y la
    marca salen de la fila de la tabla ("1 UND $ 8,56 MAKITA"). La marca se
    toma como las palabras que siguen al precio, nunca como el nombre.
    """
    palabras = pagina.palabras
    if not palabras:
        return []
    fichas: list[tuple[str, str, str, str | None]] = []
    for columna in _columnas_de_palabras_pdf(palabras, PATRON_ETIQUETA_COD_PUNTO):
        bloques: list[list[str]] = []
        actual: list[str] | None = None
        for texto in _renglones_de_columna_pdf(columna):
            if PATRON_INICIO_BLOQUE_COD.match(texto):
                if actual:
                    bloques.append(actual)
                actual = [texto]
                continue
            if actual is not None:
                actual.append(texto)
        if actual:
            bloques.append(actual)
        for bloque in bloques:
            ficha = _ficha_tabla_dolar_desde_bloque(bloque)
            if ficha is not None:
                fichas.append(ficha)
    return fichas


def _ficha_tabla_dolar_desde_bloque(bloque: list[str]) -> tuple[str, str, str, str | None] | None:
    """Arma una ficha desde el bloque de renglones de un producto."""
    cabecera = bloque[0]
    # "COD. A-84109" trae el codigo en el mismo renglon. Aqui solo se cuenta
    # hasta el final de la etiqueta, para no incluir la descripcion que
    # pdfplumber pega en el mismo renglon.
    codigo = cabecera[PATRON_INICIO_BLOQUE_COD.match(cabecera).end() :].strip()
    codigo = codigo.strip(":") or None
    resto = bloque[1:]
    if codigo is None:
        # El proveedor dejo el codigo suelto en el renglon siguiente
        # ("COD." y luego "DDU115"): se toma la primera palabra con digito.
        for indice, linea in enumerate(resto):
            primera = linea.split()[0] if linea.split() else ""
            if (
                PATRON_CODIGO_SUELTO.match(primera)
                and not PATRON_FIN_DESCRIPCION.match(primera)
                and any(caracter.isdigit() for caracter in primera)
            ):
                codigo = primera
                resto = resto[:indice] + resto[indice + 1 :]
                break
    if not codigo:
        return None
    nombre: list[str] = []
    precio: str | None = None
    marca: str | None = None
    for texto in resto:
        encontrado = PATRON_PRECIO_EN_LINEA.search(texto)
        if encontrado and precio is None:
            precio = encontrado.group(1)
            sobrante = texto[encontrado.end() :].strip()
            if sobrante and not sobrante.replace(" ", "").isdigit():
                marca = sobrante
            continue
        if precio is not None:
            continue
        if PATRON_FIN_DESCRIPCION.match(texto.split()[0] if texto.split() else ""):
            continue
        if "EMPAQUE" in texto.upper() or "PRECIO / UND" in texto.upper():
            # Encabezado de la fila de tabla, no es parte del nombre.
            continue
        nombre.append(texto)
    if not precio:
        return None
    return (codigo, " ".join(nombre).strip(), precio, marca)


def _es_catalogo_de_tabla_dolar(texto: str) -> bool:
    """Decide si el PDF usa "COD." con una fila de precio en dolares."""
    if len(PATRON_MARCA_COD_PUNTO.findall(texto)) < MINIMO_MARCAS_CUADROS:
        return False
    return len(PATRON_MARCA_PRECIO_DOLAR.findall(texto)) >= MINIMO_MARCAS_CUADROS


def _extraer_pdf_tabla_dolar(
    paginas: list[_PaginaPlana],
) -> tuple[list[dict[str, Any]], int, list[str]]:
    """Extrae catalogos con "COD." y una fila "PRECIO / UND" en dolares."""
    if not paginas:
        return [], 0, []
    productos: list[dict[str, Any]] = []
    errores: list[str] = []
    for numero_pagina, pagina in enumerate(paginas, start=1):
        try:
            fichas = _fichas_tabla_dolar_pagina(pagina)
        except Exception as exc:
            logger.info("No se pudo leer una pagina del PDF: %s", exc)
            continue
        for codigo, nombre, precio, marca in fichas:
            _agregar_ficha_pdf(
                productos,
                errores,
                codigo,
                nombre,
                precio,
                marca,
                origen={"pagina": numero_pagina, "texto_ancla": codigo},
            )
    return productos, len(errores), errores[:MAX_ERRORES_DETALLE]


def _extraer_pdf_columnas(
    paginas: list[_PaginaPlana],
) -> tuple[list[dict[str, Any]], int, list[str]]:
    """Extrae catalogos de columnas sin bordes, con etiquetas por producto."""
    if not paginas:
        return [], 0, []
    productos: list[dict[str, Any]] = []
    errores: list[str] = []
    for numero_pagina, pagina in enumerate(paginas, start=1):
        try:
            fichas = _fichas_columnas_pagina(pagina)
        except Exception as exc:
            logger.info("No se pudo leer una pagina del PDF: %s", exc)
            continue
        for codigo, nombre, precio, marca in fichas:
            _agregar_ficha_pdf(
                productos,
                errores,
                codigo,
                nombre,
                precio,
                marca,
                origen={"pagina": numero_pagina, "texto_ancla": codigo},
            )
    return productos, len(errores), errores[:MAX_ERRORES_DETALLE]


def _extraer_pdf_etiquetas(
    paginas: list[_PaginaPlana],
) -> tuple[list[dict[str, Any]], int, list[str]]:
    """Extrae catalogos de columnas con etiquetas CODIGO:/MARCA:/MEDIDA:."""
    if not paginas:
        return [], 0, []
    productos: list[dict[str, Any]] = []
    errores: list[str] = []
    for numero_pagina, pagina in enumerate(paginas, start=1):
        try:
            fichas = _fichas_etiquetas_pagina(pagina)
        except Exception as exc:
            logger.info("No se pudo leer una pagina del PDF: %s", exc)
            continue
        for codigo, nombre, precio, marca, existencia in fichas:
            _agregar_ficha_pdf(
                productos,
                errores,
                codigo,
                nombre,
                precio,
                marca,
                existencia=existencia,
                origen={"pagina": numero_pagina, "texto_ancla": codigo},
            )
    return productos, len(errores), errores[:MAX_ERRORES_DETALLE]


def _agregar_ficha_pdf(
    productos: list[dict[str, Any]],
    errores: list[str],
    codigo: str,
    nombre: str,
    precio: str,
    marca: str | None,
    existencia: int | None = None,
    *,
    origen: dict[str, Any] | None = None,
) -> None:
    """Valida y agrega una ficha leida por columnas; nunca inventa el nombre."""
    numero_fila = len(productos) + len(errores) + 1
    if numero_fila > MAX_FILAS_ARCHIVO:
        raise ErrorIngesta(
            f"El archivo supera el maximo de {MAX_FILAS_ARCHIVO} filas"
        )
    if not nombre.strip():
        errores.append(
            f"Fila {numero_fila}: la ficha {codigo} no trae descripcion"
        )
        return
    fila = [codigo, nombre, precio]
    columnas = {"codigo": 0, "nombre": 1, "precio": 2}
    if marca:
        fila.append(marca)
        columnas["marca"] = 3
    if existencia is not None:
        fila.append(str(existencia))
        columnas["cantidad_disponible_proveedor"] = len(fila) - 1
    try:
        productos.append(
            _producto_desde_fila(fila, columnas, numero_fila, origen=origen)
        )
    except ErrorIngesta as exc:
        errores.append(str(exc))


def _es_etiqueta_pdf(valor: str) -> bool:
    clave = _clave(valor)
    if not clave:
        return True
    if clave in ETIQUETAS_PDF:
        return True
    return clave.startswith(("precio", "medida", "descripcion", "codigo", "imagen"))


PALABRAS_NO_TITULO = (
    "lista", "precio", "valida", "válida", "garantia", "garantía", "producto",
    "resiste", "durabilidad", "elaborado", "politica", "política", "ventas",
    "descuento", "oferta", "telefono", "teléfono", "rif", "pagina", "página",
)


def _es_titulo_pdf(valor: str) -> bool:
    """Un encabezado de seccion: solo palabras, corto y sin datos."""
    texto = valor.strip()
    if not 4 <= len(texto) <= 40:
        return False
    if any(caracter.isdigit() for caracter in texto):
        return False
    if sum(caracter.isalpha() for caracter in texto) < 3:
        return False
    clave = _clave(texto)
    if not clave or clave in ETIQUETAS_PDF:
        return False
    # "Galones", "Pailas", "Litros" son presentaciones, no secciones: no deben
    # encabezar un bloque ni colarse en el nombre del producto.
    if motivo_nombre_invalido(texto) is not None:
        return False
    return not any(palabra in clave for palabra in PALABRAS_NO_TITULO)


def _lineas_pdf(fragmentos: list[tuple[float, float, str]]) -> list[list[tuple[float, str]]]:
    """Agrupa fragmentos por linea visual (y) y los ordena de izquierda a derecha."""
    grupos: list[list[tuple[float, float, str]]] = []
    for x, y, texto in sorted(fragmentos, key=lambda parte: (-parte[1], parte[0])):
        grupo = next(
            (actual for actual in grupos if abs(actual[0][1] - y) <= TOLERANCIA_LINEA_PDF),
            None,
        )
        if grupo is None:
            grupos.append([(x, y, texto)])
        else:
            grupo.append((x, y, texto))
    return [
        [(x, texto) for x, _y, texto in sorted(grupo, key=lambda parte: parte[0])]
        for grupo in grupos
    ]


def _bandas_pdf(lineas: list[list[tuple[float, str]]]) -> list[float]:
    """Detecta el borde izquierdo de cada columna de codigos de la pagina."""
    inicios: list[float] = []
    for linea in lineas:
        anterior: tuple[float, str] | None = None
        for x, texto in linea:
            if _es_codigo_pdf(texto) and (
                anterior is None or x - anterior[0] >= SALTO_COLUMNA_PDF
            ):
                inicios.append(x)
            anterior = (x, texto)
    bordes: list[float] = []
    for x in sorted(inicios):
        if not bordes or x - bordes[-1] > SALTO_COLUMNA_PDF * 1.6:
            bordes.append(x)
    return bordes


def _repartir_por_banda(
    linea: list[tuple[float, str]], bordes: list[float]
) -> dict[int, list[tuple[float, str]]]:
    """Asigna cada fragmento a su columna segun el borde izquierdo."""
    grupos: dict[int, list[tuple[float, str]]] = {}
    for x, texto in linea:
        banda = 0
        for indice, borde in enumerate(bordes):
            if x >= borde - TOLERANCIA_LINEA_PDF:
                banda = indice
        grupos.setdefault(banda, []).append((x, texto))
    return grupos


def _ficha_pdf(
    tokens: list[tuple[float, str]],
) -> tuple[str, str | None, str, str] | None:
    """Separa (codigo, descripcion, precio, texto previo) en una columna.

    El texto previo es lo que viene antes del codigo en la misma linea. Varios
    catalogos escriben ahi el nombre del producto ("- SikaCem Fluidicante
    100150 Garrafa 4,5 Kg $54,34"); se devuelve para poder recuperarlo cuando
    la columna de la descripcion solo trae la presentacion.
    """
    codes = [
        indice
        for indice, (_x, texto) in enumerate(tokens)
        if _es_codigo_pdf(texto)
        # Un decimal con uno o dos decimales es un precio, nunca un codigo.
        # Aceptarlo inventaba filas en catalogos con columnas "Uni/Pack" y
        # precio (por ejemplo, codigo "20.00" con nombre "PZA 5").
        and PATRON_CODIGO_DECIMAL.fullmatch(texto) is None
    ]
    if not codes:
        return None
    primero = codes[0]
    precio: int | None = None
    for indice in range(len(tokens) - 1, primero, -1):
        if _es_precio_pdf(tokens[indice][1]):
            precio = indice
            break
    if precio is None:
        return None
    descripcion = [
        texto
        for _x, texto in tokens[primero + 1 : precio]
        if not _es_etiqueta_pdf(texto)
    ]
    previo = " ".join(
        texto for _x, texto in tokens[:primero] if not _es_etiqueta_pdf(texto)
    ).strip(" -_.,;:")
    return (
        tokens[primero][1],
        " ".join(descripcion) or None,
        tokens[precio][1],
        previo,
    )


PATRON_LINEA_NO_NOMBRE = re.compile(
    r"^(?:distribuidor|lista\s+de\s+precios|precios?\b|fecha|rif|telefono|"
    r"correo|www\.|https?:|banco|deposito|gaceta|decreto|nota\b|incluye\b|"
    r"la\s+bateria|el\s+cargador|disponible\b|codigo\b)",
    re.IGNORECASE,
)
# Notas del catalogo que pertenecen a la descripcion del producto, no al
# nombre: "Venta Minima 3,00", "Se vende por unidad", "Minimo de compra 5".
PATRON_NOTA_DESCRIPCION = re.compile(
    r"^\s*(?:venta\s+m[ií]nima|m[ií]nimo\s+(?:de\s+)?(?:compra|venta)|"
    r"m[ií]nima\s+venta|se\s+vende\s+por|precio\s+por\s+unidad|"
    r"por\s+unidad|unidad(?:es)?\s+m[ií]nimas?)\b",
    re.IGNORECASE,
)
# El catalogo aclara si sus precios incluyen IVA o no. Se aplica a todos los
# productos del archivo, como la nota de SIKA ("Lista de precio no incluye IVA").
PATRON_IVA_NO_INCLUIDO = re.compile(
    r"(?:no\s+incluye\s+(?:el\s+)?iva|iva\s+no\s+incluid\w*|"
    r"precios?\s*\+\s*iva|m[aá]s\s+iva|sin\s+iva|"
    r"no\s+incluye\s+impuesto)",
    re.IGNORECASE,
)
PATRON_IVA_INCLUIDO = re.compile(
    r"(?:iva\s+incluid\w*|incluye\s+(?:el\s+)?iva|"
    r"precios?\s+(?:ya\s+)?incluyen\s+(?:el\s+)?iva|impuesto\s+incluido)",
    re.IGNORECASE,
)


def _iva_del_catalogo_pdf(texto: str) -> bool | None:
    """True/False si el catalogo aclara el IVA; ``None`` si no lo menciona."""
    if PATRON_IVA_NO_INCLUIDO.search(texto):
        return False
    if PATRON_IVA_INCLUIDO.search(texto):
        return True
    return None


def _texto_linea_pdf(tokens: list[tuple[float, str]]) -> str:
    """Texto de un renglon, sin etiquetas ni espacios de sobra."""
    return " ".join(texto for _x, texto in tokens if texto).strip()


def _nota_de_banda_pdf(
    columnas_linea: list[tuple[int, list[tuple[float, str]]]],
    posicion: int,
) -> str | None:
    """Nota de catalogo de una columna ("Venta Minima 6,00"), o ``None``.

    La etiqueta y su valor suelen venir en columnas vecinas del mismo renglon
    ("Venta Minima" | "6,00"), por eso se completa con el numero de al lado.
    """
    texto = _texto_linea_pdf(columnas_linea[posicion][1])
    if not PATRON_NOTA_DESCRIPCION.match(texto):
        return None
    if posicion + 1 < len(columnas_linea):
        siguiente = _texto_linea_pdf(columnas_linea[posicion + 1][1])
        if re.fullmatch(r"\d+(?:[.,]\d+)?", siguiente):
            return f"{texto} {siguiente}"
    return texto


def _completar_producto_pdf(
    producto: dict[str, Any],
    descripcion: str,
    notas: list[str] | None,
) -> dict[str, Any]:
    """Agrega la presentacion y las notas del catalogo a la ficha extraida.

    La presentacion ("Galon", "Tambor 240 Kg") va a su propio campo y nunca al
    nombre. Las notas ("Venta Minima 3,00", "se vende por unidad") van a la
    descripcion del producto.
    """
    if motivo_nombre_invalido(descripcion) == "presentacion":
        producto["presentacion"] = descripcion
    if notas:
        texto = "; ".join(dict.fromkeys(notas))
        actual = producto.get("descripcion")
        producto["descripcion"] = f"{actual}; {texto}" if actual else texto
    return producto


def _nombre_de_linea_pdf(tokens: list[tuple[float, str]]) -> str | None:
    """Nombre de producto de una linea que solo trae texto.

    Se usa para heredar el nombre en catalogos que listan varias
    presentaciones bajo un mismo producto (SIKA: un nombre y debajo "Tambor
    220 Kg", "Paila 20 L"...). Se descartan encabezados, notas y renglones de
    especificaciones para no arrastrar texto que no es un nombre.
    """
    if not 1 <= len(tokens) <= 10:
        return None
    # Un precio con simbolo o con dos decimales delata una fila de datos; un
    # numero suelto ("21") puede ser parte del nombre del producto.
    if any(
        _es_precio_pdf(texto) and ("$" in texto or re.search(r"[.,]\d{2}$", texto))
        for _x, texto in tokens
    ):
        return None
    texto = " ".join(
        texto for _x, texto in tokens if not _es_etiqueta_pdf(texto)
    ).strip(" -_.,;:")
    texto = " ".join(texto.split())
    if len(texto) < 3 or len(texto) > 80:
        return None
    if texto.upper() == texto and _es_titulo_pdf(texto):
        return None
    # Un renglon todo en minusculas suele ser una nota o un pie de pagina
    # ("sikaroofing 7"), no el nombre de un producto.
    if texto.islower():
        return None
    if re.search(r"\d{1,2}/\d{1,2}/\d{2,4}", texto):
        return None
    if ":" in texto or texto.endswith("."):
        return None
    if PATRON_LINEA_NO_NOMBRE.match(texto):
        return None
    if PATRON_ETIQUETA_LINEA.match(texto):
        return None
    if " " not in texto and _es_codigo_pdf(texto):
        return None
    # Plazos y tiempos ("21 DIAS", "30 dias") son condiciones de pago, no el
    # nombre de un producto.
    if re.fullmatch(
        r"\d+\s*(?:d[ií]as?|horas?|min(?:utos?)?|seg(?:undos?)?|mes(?:es)?|a[nñ]os?)",
        texto,
        re.IGNORECASE,
    ):
        return None
    # Un renglon que solo trae codigos ("SKU: BRK-0972 SKU: BRK-0475") no es un
    # nombre de producto, es otra fila de la tabla.
    palabras = [t for _x, t in tokens if not _es_etiqueta_pdf(t)]
    if palabras and all(_es_codigo_pdf(t) for t in palabras):
        return None
    if motivo_nombre_invalido(texto) is not None:
        return None
    return texto


def _nombre_mas_cercano_pdf(
    nombres: list[tuple[int, int, str]],
    banda: int,
    indice: int,
    ventana: int,
) -> str | None:
    """Nombre de producto mas cercano al renglon, en la misma columna o fuera.

    Algunos catalogos (SIKA) ponen el nombre en una columna y el codigo con el
    precio en la de al lado, un renglon arriba. Se prefiere el nombre del mismo
    renglon, luego el de arriba y por ultimo el de abajo; a igualdad de
    distancia, el de la misma columna.
    """
    def _clave(posicion: int, banda_candidata: int) -> tuple[int, int, int]:
        if posicion == indice:
            prioridad, distancia = 0, 0
        elif posicion > indice:
            prioridad, distancia = 1, posicion - indice
        else:
            prioridad, distancia = 2, indice - posicion
        return (prioridad, distancia, 0 if banda_candidata == banda else 1)

    candidatos = [
        (posicion, banda_candidata, texto)
        for posicion, banda_candidata, texto in nombres
        if abs(posicion - indice) <= ventana
    ]
    if not candidatos:
        return None
    _posicion, _banda, texto = min(
        candidatos, key=lambda item: _clave(item[0], item[1])
    )
    return texto


def _codigo_abre_renglon_pdf(tokens: list[tuple[float, str]], codigo: str) -> bool:
    """True si el codigo viene rotulado con SKU ("SKU: BRK-0972").

    Solo se acepta la etiqueta ``SKU``: en otros catalogos el codigo tambien
    aparece rotulado pero el renglon pertenece a otra estructura y tratarlo
    como fila de producto inventaria precios. Con SKU el dato es inequivoco.
    """
    etiquetas: list[str] = []
    for _x, texto in tokens:
        if texto == codigo:
            return any(_clave(etiqueta) == "sku" for etiqueta in etiquetas)
        if _es_etiqueta_pdf(texto):
            etiquetas.append(texto)
            continue
        if not any(caracter.isalnum() for caracter in texto):
            continue
        return False
    return False


def _extraer_pdf_espacial(paginas: list[_PaginaPlana]) -> tuple[list[dict[str, Any]], int, list[str]]:
    """Extrae productos por coordenadas, admitiendo varias columnas por pagina.

    Versión adaptada a los datos planos pre-extraidos (PyMuPDF). Los fragmentos
    de cada pagina se construyen desde las palabras con posicion.
    """
    productos: list[dict[str, Any]] = []
    errores: list[str] = []
    numero_fila = 0

    for numero_pagina, pagina in enumerate(paginas, start=1):
        fragmentos: list[tuple[float, float, str]] = [
            (float(p["x0"]), float(p["top"]), str(p["text"]))
            for p in pagina.palabras
            if str(p["text"]).strip()
        ]
        if not fragmentos:
            continue
        lineas = _lineas_pdf(fragmentos)
        bordes = _bandas_pdf(lineas)
        if not bordes:
            continue

        # Nombres de producto de la pagina con su renglon y su columna, para
        # heredarlos cuando la ficha solo trae la presentacion ("---", "Paila").
        nombres_pagina: list[tuple[int, int, str]] = []
        for indice, linea in enumerate(lineas):
            for banda, tokens in _repartir_por_banda(linea, bordes).items():
                tokens.sort()
                if _ficha_pdf(tokens) is not None:
                    continue
                nombre = _nombre_de_linea_pdf(tokens)
                if nombre:
                    nombres_pagina.append((indice, banda, nombre))

        pendientes: dict[int, dict[str, Any]] = {}
        descripciones: dict[int, tuple[str, int]] = {}
        secciones: dict[int, str] = {}
        # Notas del catalogo por columna ("Venta Minima 3,00") que pertenecen a
        # la descripcion del siguiente producto de esa columna.
        notas: dict[int, list[str]] = {}
        # Ultimo nombre de producto visto en la banda. Varios catalogos listan
        # las presentaciones de un mismo producto con el nombre una sola vez.
        nombres_banda: dict[int, tuple[str, int]] = {}
        for indice_linea, linea in enumerate(lineas):
            reparto = _repartir_por_banda(linea, bordes)
            columnas_linea = sorted(reparto.items())
            for posicion, (banda, tokens) in enumerate(columnas_linea):
                tokens.sort()
                ficha = _ficha_pdf(tokens)
                if ficha is not None:
                    codigo, descripcion, precio, previo = ficha
                    # La descripcion cruda de la ficha es la presentacion del
                    # producto ("Galon", "Tambor 240 Kg") aunque el nombre se
                    # herede de otra fila.
                    descripcion_ficha = descripcion
                    heredado = False
                    if motivo_nombre_invalido(descripcion) in {
                        "vacio",
                        "presentacion",
                        "medida",
                        "etiqueta",
                        "sin_letras",
                        "codigo",
                    }:
                        candidato = None
                        # 1. El nombre puede venir antes del codigo en la
                        #    misma linea ("- SikaCem Fluidicante 100150 ...").
                        if nombre_valido_producto(previo):
                            candidato = previo
                        if candidato is None:
                            # 2. ... o en la linea inmediatamente anterior
                            #    (p. ej. ASPERSOR / AS01 / BOQ).
                            anterior = descripciones.pop(banda, None)
                            if (
                                anterior
                                and indice_linea - anterior[1] <= 1
                                and nombre_valido_producto(anterior[0])
                            ):
                                candidato = anterior[0]
                        if candidato is None:
                            # 3. ... o al inicio del bloque, cuando varias
                            #    presentaciones comparten el nombre.
                            guardado = nombres_banda.get(banda)
                            if (
                                guardado
                                and indice_linea - guardado[1]
                                <= MAX_LINEAS_HERENCIA_NOMBRE
                                and nombre_valido_producto(guardado[0])
                            ):
                                candidato = guardado[0]
                        if candidato is None:
                            # 4. ... o en la columna de al lado, un renglon
                            #    arriba (SIKA: nombre a la izquierda, codigo y
                            #    precio a la derecha).
                            candidato = _nombre_mas_cercano_pdf(
                                nombres_pagina,
                                banda,
                                indice_linea,
                                MAX_LINEAS_HERENCIA_NOMBRE,
                            )
                        if candidato:
                            descripcion = candidato
                            heredado = True
                    else:
                        descripciones.pop(banda, None)
                    if not descripcion:
                        continue
                    seccion = secciones.get(banda)
                    if (
                        not heredado
                        and seccion
                        and len(descripcion) < 25
                        and _clave(seccion) not in _clave(descripcion)
                    ):
                        descripcion = f"{seccion} {descripcion}"
                    if not heredado and nombre_valido_producto(descripcion):
                        # Un nombre propio abre el bloque; uno heredado no,
                        # para no pisar el nombre de la ficha siguiente.
                        nombres_banda[banda] = (descripcion, indice_linea)
                    numero_fila += 1
                    pendientes.pop(banda, None)
                    try:
                        productos.append(
                            _completar_producto_pdf(
                                _producto_desde_fila(
                                    [codigo, descripcion, precio],
                                    {"codigo": 0, "nombre": 1, "precio": 2},
                                    numero_fila,
                                    origen={
                                        "pagina": numero_pagina,
                                        "texto_ancla": codigo,
                                    },
                                ),
                                descripcion_ficha,
                                notas.pop(banda, None),
                            )
                        )
                    except ErrorIngesta as exc:
                        errores.append(str(exc))
                    continue

                if len(tokens) == 1:
                    texto = tokens[0][1]
                    if _es_titulo_pdf(texto):
                        # Encabezado de seccion de esa columna (p. ej. "UNION
                        # RAPIDA"): da contexto a las medidas que vienen debajo.
                        secciones[banda] = texto
                    elif not _es_etiqueta_pdf(texto):
                        descripciones[banda] = (texto, indice_linea)
                    nombre = _nombre_de_linea_pdf(tokens)
                    if nombre:
                        nombres_banda[banda] = (nombre, indice_linea)
                    else:
                        nota = _nota_de_banda_pdf(columnas_linea, posicion)
                        if nota:
                            notas.setdefault(banda, []).append(nota)
                    continue

                codigos = [texto for _x, texto in tokens if _es_codigo_pdf(texto)]
                precios = [texto for _x, texto in tokens if _es_precio_pdf(texto)]
                if codigos and not precios and (
                    tokens[0][1] == codigos[0]
                    or _codigo_abre_renglon_pdf(tokens, codigos[0])
                ):
                    # El precio puede estar en la linea siguiente de la misma
                    # columna: se guarda la ficha y se completa al encontrarlo.
                    pendientes[banda] = {
                        "codigo": codigos[0],
                        "descripcion": " ".join(
                            texto for _x, texto in tokens if not _es_etiqueta_pdf(texto)
                            and texto != codigos[0]
                        ),
                        # El codigo venia rotulado con SKU: el nombre esta en el
                        # bloque y se puede heredar hacia abajo.
                        "etiquetado": tokens[0][1] != codigos[0],
                    }
                elif precios and not codigos and banda in pendientes:
                    pendiente = pendientes.pop(banda)
                    descripcion = pendiente["descripcion"]
                    if pendiente.get("etiquetado") and motivo_nombre_invalido(
                        descripcion
                    ) is not None:
                        # Herencia hacia abajo: con SKU rotulado el nombre del
                        # bloque esta arriba del codigo, que en el orden de
                        # lectura se ve despues.
                        descripcion = (
                            _nombre_mas_cercano_pdf(
                                nombres_pagina,
                                banda,
                                indice_linea,
                                MAX_LINEAS_HERENCIA_NOMBRE,
                            )
                            or descripcion
                        )
                    if descripcion:
                        numero_fila += 1
                        try:
                            productos.append(
                                _completar_producto_pdf(
                                    _producto_desde_fila(
                                        [
                                            pendiente["codigo"],
                                            descripcion,
                                            precios[-1],
                                        ],
                                        {"codigo": 0, "nombre": 1, "precio": 2},
                                        numero_fila,
                                        origen={
                                            "pagina": numero_pagina,
                                            "texto_ancla": pendiente["codigo"],
                                        },
                                    ),
                                    descripcion,
                                    notas.pop(banda, None),
                                )
                            )
                        except ErrorIngesta as exc:
                            errores.append(str(exc))
                else:
                    # Renglon de texto sin codigo ni precio: puede ser el
                    # nombre del bloque que sigue o una nota de la descripcion.
                    nombre = _nombre_de_linea_pdf(tokens)
                    if nombre:
                        nombres_banda[banda] = (nombre, indice_linea)
                    else:
                        nota = _nota_de_banda_pdf(columnas_linea, posicion)
                        if nota:
                            notas.setdefault(banda, []).append(nota)
    return productos, len(errores), errores[:MAX_ERRORES_DETALLE]


def _extraer_pdf_fichas(paginas: list[_PaginaPlana]) -> tuple[list[dict[str, Any]], int, list[str]]:
    productos: list[dict[str, Any]] = []
    errores: list[str] = []
    patron_codigo = re.compile(
        r"\b(?:sku|codigo|c[oó]digo|referencia)\s*:\s*([A-Z0-9][A-Z0-9._/-]{3,})",
        re.IGNORECASE,
    )
    patron_precio = re.compile(r"\bprecio\s*:\s*(.+)$", re.IGNORECASE)
    # Algunos catalogos (como CASAVEZLARA.pdf) ponen el precio como "$7.50"
    # sin la etiqueta "PRECIO:". Este patron detecta esos precios sueltos.
    patron_precio_dolar = re.compile(r"^\s*\$\s*([\d.,]+)\s*$")
    metadatos = ("politica", "cantidad", "marca", "unidad")

    for numero_pagina, pagina in enumerate(paginas, start=1):
        lineas = [
            linea.strip()
            for linea in (pagina.texto or "").splitlines()
            if linea.strip()
        ]
        posiciones = [
            (indice, patron_codigo.search(linea))
            for indice, linea in enumerate(lineas)
            if patron_codigo.search(linea)
        ]
        for numero, (indice, coincidencia) in enumerate(posiciones, start=1):
            inicio = posiciones[numero - 2][0] + 1 if numero > 1 else 0
            segmento = lineas[inicio:indice]
            fin = posiciones[numero][0] if numero < len(posiciones) else len(lineas)
            metadatos_ficha = lineas[indice + 1 : fin]
            precios = [
                (pos, patron_precio.search(linea))
                for pos, linea in enumerate(segmento)
                if patron_precio.search(linea)
            ]
            if not precios:
                # Fallback: buscar precios con "$" ("$7.50") sin etiqueta
                precios = [
                    (pos, patron_precio_dolar.match(linea))
                    for pos, linea in enumerate(segmento)
                    if patron_precio_dolar.match(linea)
                ]
            if not precios:
                errores.append(f"Ficha {numero}: no se encontro el precio")
                continue
            indice_precio, precio = precios[-1]
            nombre = " ".join(
                linea
                for linea in segmento[:indice_precio]
                if not any(_clave(linea).startswith(clave) for clave in metadatos)
                and _clave(linea) not in {"imp", "politicaventas"}
            ).strip()
            nombre = re.sub(r"(?<=\d)-\s+(?=\d)", "-", nombre)
            marca = next(
                (
                    coincidencia_marca.group(1).strip()
                    for linea in metadatos_ficha
                    if (
                        coincidencia_marca := re.search(
                            r"\bmarca\s*:\s*(.+)$", linea, re.IGNORECASE
                        )
                    )
                ),
                "",
            )
            try:
                producto = _producto_desde_fila(
                    [coincidencia.group(1), nombre, precio.group(1), marca],
                    {"codigo": 0, "nombre": 1, "precio": 2, "marca": 3},
                    numero,
                    origen={
                        "pagina": numero_pagina,
                        "texto_ancla": coincidencia.group(1),
                    },
                )
                for linea in metadatos_ficha:
                    cantidad = re.search(
                        r"\bcantidad\s*(?:disp\.?|disponible)\s*:\s*([\d.,]+)",
                        linea,
                        re.IGNORECASE,
                    )
                    if cantidad:
                        numero_cantidad = _leer_precio(
                            cantidad.group(1), campo="cantidad disponible"
                        )
                        if numero_cantidad != numero_cantidad.to_integral_value():
                            raise ErrorIngesta(
                                f"Ficha {numero}: cantidad disponible no entera"
                            )
                        producto["cantidad_disponible_proveedor"] = int(
                            numero_cantidad
                        )
                    politica = re.search(
                        r"\bpol[ií]tica\s+ventas?\s*:\s*(.*)$",
                        linea,
                        re.IGNORECASE,
                    )
                    if politica and politica.group(1).strip():
                        producto["politica_ventas"] = politica.group(1).strip()[:4000]
                    descuento = re.search(
                        r"\bdescuento\s*:\s*(.+)$", linea, re.IGNORECASE
                    )
                    if descuento and descuento.group(1).strip():
                        producto["descuento_oferta"] = _leer_precio(
                            descuento.group(1), campo="descuento"
                        )
                    iva = re.search(
                        r"\biva\s*:?\s*(\d{1,3}(?:[.,]\d{1,2})?)\s*%",
                        linea,
                        re.IGNORECASE,
                    )
                    if iva:
                        producto["iva_oferta"] = _leer_precio(
                            iva.group(1), campo="IVA"
                        )
                        if producto["iva_oferta"] > 100:
                            raise ErrorIngesta(
                                f"Ficha {numero}: porcentaje de IVA invalido"
                            )
                    texto_iva = _clave(linea)
                    if re.search(
                        r"iva.*noincluid|noincluid.*iva|masiva",
                        texto_iva,
                    ):
                        producto["iva_incluido"] = False
                    elif re.search(r"iva.*incluid|incluid.*iva", texto_iva):
                        producto["iva_incluido"] = True
                    if "iva_oferta" not in producto and re.search(
                        r"siniva|noiva", texto_iva
                    ):
                        producto["iva_oferta"] = Decimal("0.00")
                productos.append(producto)
            except ErrorIngesta as exc:
                errores.append(str(exc))
    return productos, len(errores), errores[:MAX_ERRORES_DETALLE]


def _extraer_pdf_tabla(texto: str) -> tuple[list[dict[str, Any]], int, list[str]]:
    filas = texto.splitlines()
    indice_cabecera = next(
        (
            indice
            for indice, linea in enumerate(filas[:100])
            if {"codigo", "nombre", "precio"}.issubset(
                set(_mapear_cabecera(linea.split()) or {})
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
    for numero, linea in enumerate(filas[indice_cabecera + 1 :], start=1):
        coincidencia = fila_producto.match(linea)
        if not coincidencia:
            continue
        try:
            productos.append(
                _producto_desde_fila(
                    list(coincidencia.groups()),
                    {"codigo": 0, "nombre": 1, "precio": 2},
                    numero,
                )
            )
        except ErrorIngesta as exc:
            errores.append(str(exc))
    return productos, len(errores), errores[:MAX_ERRORES_DETALLE]


# --- Lectores inferidos para catalogos sin columnas etiquetadas --------------
#
# Algunos proveedores publican listas con el precio visible pero sin una
# cabecera "codigo / nombre / precio" reconocible: la presentacion ocupa el
# lugar del nombre, el codigo falta o las columnas solo traen medidas. Las
# estrategias genericas toman entonces fechas, telefonos o normas como
# productos. Estos lectores se activan solo cuando el texto delata su formato,
# y sus resultados se desechan si no son creibles o si el lector estandar ya
# obtuvo una cantidad equivalente de fichas validas.

PATRON_PRECIO_INFERIDO_PDF = re.compile(r"^\$?\s*\d[\d.,]*\s*\$?$")
PATRON_CODIGO_TARJETA_PDF = re.compile(
    r"^(?=[A-Z0-9.*/_-]*\d)(?=[A-Z0-9.*/_-]*[-*])[A-Z0-9][A-Z0-9.*/_-]{3,}$",
    re.IGNORECASE,
)
PATRON_FAMILIA_TARJETA_PDF = re.compile(
    r"^[A-Z0-9]{1,6}-[A-Z0-9]{1,6}$", re.IGNORECASE
)
PATRON_CODIGO_ETIQUETA_PDF = re.compile(
    r"^C[oó]digo\s*:?\s*([A-Z0-9][A-Z0-9._/-]*)$", re.IGNORECASE
)
PATRON_CODIGO_ARTICULO_PDF = re.compile(r"^C[oó]digo$", re.IGNORECASE)
PATRON_PRECIO_ETIQUETA_PDF = re.compile(r"^\$\s*([\d.,]+)$")
PATRON_PRECIO_IGUAL_PDF = re.compile(r"^PRECIO\s*=\s*([\d.,]+)$", re.IGNORECASE)
PATRON_CODIGO_SSRG_PDF = re.compile(r"^(\d{3})\s+(\d{3})$")
PATRON_CODIGO_REDEVENCA_PDF = re.compile(r"^(\d{3}-\d{3})\b")

PALABRAS_NO_SECCION_PDF = (
    "presion", "trabajo", "rde", "empaque", "precio", "rendimiento",
    "presentacion", "medida", "disponible", "marca", "cantidad", "unidad",
    "color", "ventaja", "dato", "norma", "componente", "garantia",
    "observacion", "lista", "catalogo", "indice", "contenido", "pagina",
    "fecha", "telefono", "rif", "direccion", "nota", "descuento",
    "minima", "minimo", "bcv", "dct", "dcto", "metros", "mts", "unt",
)

PALABRAS_CABECERA_PDF = frozenset(
    {
        "minima", "min", "max", "bcv", "dct", "dcto", "descuento", "empaque",
        "rde", "presion", "trabajo", "a", "c", "unt", "unid", "unidad",
        "cantidad", "medida", "articulo", "codigo", "descripcion", "nombre",
        "presentacion", "rendimiento", "precio", "diametro", "modelo",
        "tamano", "capacidad", "color", "de", "del", "la", "el", "por",
        "con", "sin", "iva", "total", "galon", "cuarto", "c4", "mm", "cm",
        "metros", "mts", "m2", "m3", "pza", "pzas", "pieza", "piezas",
    }
)

PALABRAS_PRESENTACION_PDF = frozenset(
    {
        "litro", "litros", "galon", "galones", "paila", "pailas", "garrafa",
        "garrafas", "saco", "sacos", "tambor", "tambores", "rollo", "rollos",
        "caja", "cajas", "paquete", "paquetes", "blister", "display", "granel",
        "kilo", "kilos", "kg", "unidad", "unidades",
    }
)


def _es_precio_inferido_pdf(valor: str) -> bool:
    return PATRON_PRECIO_INFERIDO_PDF.fullmatch(valor.strip()) is not None


def _es_precio_tabla_pdf(valor: str) -> bool:
    """Precio de una tabla inferida.

    Los enteros largos y las normas (``399.090``) suelen caer en la banda del
    precio; los precios reales traen separador decimal o ``$``.
    """
    texto = valor.strip()
    if not _es_precio_inferido_pdf(texto):
        return False
    if "$" in texto:
        return True
    if re.fullmatch(r"\d+", texto):
        return len(texto) <= 3
    if re.fullmatch(r"\d{1,3}\.\d{3}", texto):
        return False
    return True


def _codigo_inferido_verosimil_pdf(valor: str) -> bool:
    return _codigo_fila_inferido_verosimil_pdf(valor.strip())


def _codigo_fila_inferido_verosimil_pdf(valor: str) -> bool:
    texto = " ".join(valor.split())
    if not (2 <= len(texto) <= 30):
        return False
    if not any(ch.isdigit() for ch in texto):
        return False
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9 ._/-]*", texto, re.IGNORECASE):
        return False
    if re.fullmatch(r"\d+[.,]\d+", texto):
        return False
    return True


def _nombre_inferido_verosimil_pdf(valor: str) -> bool:
    texto = " ".join(valor.split())
    if len(texto) < 3 or len(texto) > 180:
        return False
    if sum(c.isalpha() for c in texto) < 3:
        return False
    if _es_precio_inferido_pdf(texto) or re.fullmatch(r"[\d.,\s$%]+", texto):
        return False
    clave = _clave(texto)
    if not clave or clave in ETIQUETAS_PDF:
        return False
    if clave.startswith(
        ("disponible", "disponibilidad", "precio", "codigo", "marca", "medida",
         "unidad", "cantidad", "pvp", "referencia", "imagen")
    ):
        return False
    if re.fullmatch(
        r"\d+(?:[.,]\d+)?\s*(?:V|W|A|HP|PCS|PZA|RPM|MM|CM|M|MTS|KG|KGS|GR|GRS|L|LT|LTS|PUL)",
        texto,
        re.IGNORECASE,
    ):
        return False
    if re.search(
        r"\b(?:catalogo|catálogo|origen|empaque|precio|marca|lista de precio)\b",
        texto,
        re.IGNORECASE,
    ):
        return False
    if re.search(
        r"incluye\s+iva|gaceta\s+oficial|flete\s+y|manejo|precios?\s+ya\s+incluyen",
        texto,
        re.IGNORECASE,
    ):
        return False
    sin_medidas = re.sub(
        r"\d+(?:[.,]\d+)?\s*(?:mts|mm|cm|cal|kgs|kg|gr|in|pul|m|g|\"|\'|x|\*)",
        "",
        texto,
        flags=re.IGNORECASE,
    )
    sin_medidas = re.sub(r"[xX\*]\s*\d+(?:[.,]\d+)?", "", sin_medidas)
    if len(re.findall(r"\d+[.,]\d{2}", sin_medidas)) >= 2:
        return False
    return True


def _es_titulo_seccion_inferido_pdf(texto: str) -> bool:
    t = " ".join(texto.split())
    if not (2 <= len(t) <= 60):
        return False
    if t.endswith((".", ",", ";", ":")):
        return False
    if sum(c.isalpha() for c in t) < 2:
        return False
    if len(t.split()) > 9:
        return False
    clave = _clave(t)
    if not clave or clave in ETIQUETAS_PDF:
        return False
    if any(clave.startswith(p) for p in PALABRAS_NO_SECCION_PDF):
        return False
    if re.search(r"\b(?:19|20)\d{2}\b", t):
        return False
    if t.isupper() and len(t) > 30:
        return False
    if not (t[0].isupper() or t[0] in "-•"):
        return False
    if len(t) > 25 and re.search(
        r"\b(?:con|que|para|como|usado|es|son|del|de la|en el|y el)\b", t.lower()
    ):
        return False
    return True


def _renglones_visuales_inferidos_pdf(
    pagina: _PaginaPlana,
) -> list[tuple[float, list[dict[str, Any]]]]:
    grupos: list[tuple[float, list[dict[str, Any]]]] = []
    for palabra in sorted(pagina.palabras, key=lambda p: (p["top"], p["x0"])):
        if grupos and abs(grupos[-1][0] - float(palabra["top"])) <= 2:
            grupos[-1][1].append(palabra)
        else:
            grupos.append((float(palabra["top"]), [palabra]))
    return [(top, sorted(ws, key=lambda p: p["x0"])) for top, ws in grupos]


def _texto_linea_inferida_pdf(tokens: Iterable[dict[str, Any]]) -> str:
    return " ".join(str(t["text"]) for t in tokens)


def _tipo_columna_inferida_pdf(token: str) -> str | None:
    k = _clave(token)
    if not k:
        return None
    if k in SINONIMOS["codigo"] or k.startswith(("codigo", "sku", "referencia")):
        return "codigo"
    if k in SINONIMOS["precio"] or k.startswith(("precio", "pvp", "bsf")):
        return "precio"
    if k in SINONIMOS["nombre"] or k.startswith(
        ("nombre", "producto", "articulo", "descripcion")
    ):
        return "nombre"
    if k.startswith(
        ("presentacion", "medida", "diametro", "modelo", "tamano", "capacidad", "color")
    ):
        return "medida"
    return None


def _bandas_cabecera_pdf(
    tokens: list[dict[str, Any]],
) -> tuple[list[float], dict[str, list[int]]]:
    """Agrupa etiquetas de cabecera por columna y devuelve sus bandas."""
    anclas: list[float] = []
    for token in sorted(tokens, key=lambda t: float(t["x0"])):
        x = float(token["x0"])
        if not anclas or x - anclas[-1] > 8:
            anclas.append(x)
    bandas: dict[str, list[int]] = {}
    for token in tokens:
        tipo = _tipo_columna_inferida_pdf(str(token["text"]))
        if tipo is None:
            continue
        x = float(token["x0"])
        banda = 0
        for indice in range(1, len(anclas)):
            if x >= (anclas[indice - 1] + anclas[indice]) / 2:
                banda = indice
        bandas.setdefault(tipo, []).append(banda)
    return anclas, bandas


def _banda_de_anclas_pdf(x: float, anclas: list[float]) -> int:
    banda = 0
    for indice in range(1, len(anclas)):
        if x >= (anclas[indice - 1] + anclas[indice]) / 2:
            banda = indice
    return banda


def _linea_etiquetas_cabecera_pdf(tokens: list[dict[str, Any]]) -> bool:
    if not tokens:
        return False
    for token in tokens:
        texto = str(token["text"])
        clave = _clave(texto)
        if _tipo_columna_inferida_pdf(texto) is not None:
            continue
        if clave in PALABRAS_CABECERA_PDF:
            continue
        if re.fullmatch(r"\d{1,3}(?:[.,]\d+)?\s*%?|\$|%|[A-Z]", texto):
            continue
        return False
    return True


def _cabecera_inferida_pdf(
    lineas: list[tuple[float, list[dict[str, Any]]]], i: int
) -> tuple[int, list[float], dict[str, list[int]]] | None:
    """Reconstruye una cabecera que puede venir partida en dos renglones."""
    tokens: list[dict[str, Any]] = list(lineas[i][1])
    if not _linea_etiquetas_cabecera_pdf(tokens):
        return None
    fin = i
    tipos = {_tipo_columna_inferida_pdf(str(t["text"])) for t in tokens}
    for extra in (i + 1, i + 2):
        if "precio" in tipos and ({"codigo", "nombre", "medida"} & tipos):
            break
        if extra >= len(lineas):
            break
        siguientes = lineas[extra][1]
        if not _linea_etiquetas_cabecera_pdf(siguientes):
            break
        tokens.extend(siguientes)
        tipos = {_tipo_columna_inferida_pdf(str(t["text"])) for t in tokens}
        fin = extra
    if "precio" not in tipos or not ({"codigo", "nombre", "medida"} & tipos):
        return None
    anclas, bandas = _bandas_cabecera_pdf(tokens)
    if not bandas.get("precio"):
        return None
    return fin, anclas, bandas


def _fichas_tabla_inferida_pagina(
    pagina: _PaginaPlana, seccion_inicial: str | None = None
) -> tuple[list[dict[str, Any]], str | None]:
    lineas = _renglones_visuales_inferidos_pdf(pagina)
    fichas: list[dict[str, Any]] = []
    seccion = seccion_inicial
    for _top, tokens in lineas[:6]:
        if re.match(
            r"^(?:LISTA\s+DE\s+PRECIOS?|CAT[AÁ]LOGO)\b",
            _texto_linea_inferida_pdf(tokens),
            re.IGNORECASE,
        ):
            seccion = None
            break
    i = 0
    while i < len(lineas):
        _top, tokens = lineas[i]
        cabecera = _cabecera_inferida_pdf(lineas, i)
        if cabecera is None:
            texto = _texto_linea_inferida_pdf(tokens)
            if _es_titulo_seccion_inferido_pdf(texto):
                seccion = texto.lstrip("-• ").strip()
            i += 1
            continue

        fin_cabecera, anclas, bandas = cabecera
        i = fin_cabecera
        banda_codigo = (bandas.get("codigo") or [None])[0]
        banda_nombre = (bandas.get("nombre") or [None])[0]
        bandas_medida = bandas.get("medida") or []
        primera_banda_precio = (bandas.get("precio") or [None])[-1]
        bandas_precio = (
            list(range(primera_banda_precio, len(anclas)))
            if primera_banda_precio is not None
            else []
        )

        actual: dict[str, Any] | None = None
        ultimo_top: float | None = None
        k = i + 1
        while k < len(lineas):
            top2, toks2 = lineas[k]
            etiquetas2 = {_tipo_columna_inferida_pdf(str(t["text"])) for t in toks2}
            if "precio" in etiquetas2 and ({"codigo", "nombre", "medida"} & etiquetas2):
                break
            if _linea_etiquetas_cabecera_pdf(toks2):
                k += 1
                continue
            texto2 = _texto_linea_inferida_pdf(toks2)
            if _es_titulo_seccion_inferido_pdf(texto2) and not any(
                _es_precio_inferido_pdf(str(t["text"])) for t in toks2
            ):
                break
            columnas: dict[int, list[str]] = {}
            for t in toks2:
                columnas.setdefault(
                    _banda_de_anclas_pdf(float(t["x0"]), anclas), []
                ).append(str(t["text"]))
            precios = [
                v
                for banda in bandas_precio
                for v in columnas.get(banda, [])
                if _es_precio_tabla_pdf(v)
            ]
            codigos = (
                [v for v in columnas.get(banda_codigo, []) if _codigo_inferido_verosimil_pdf(v)]
                if banda_codigo is not None
                else []
            )
            nombre_partes: list[str] = []
            if banda_nombre is not None:
                nombre_partes.extend(columnas.get(banda_nombre, []))
            for banda in bandas_medida:
                nombre_partes.extend(columnas.get(banda, []))

            inicia = bool(codigos) or bool(
                banda_codigo is None
                and banda_nombre is not None
                and nombre_partes
                and precios
            )
            if inicia:
                if actual:
                    fichas.append(actual)
                actual = {
                    "codigo": codigos[0] if codigos else "",
                    "nombre": nombre_partes,
                    "precio": [],
                    "seccion": seccion,
                }
            elif (
                actual is not None
                and actual["precio"]
                and banda_codigo is None
                and len(nombre_partes) >= 2
                and not precios
            ):
                fichas.append(actual)
                actual = {
                    "codigo": "",
                    "nombre": nombre_partes,
                    "precio": [],
                    "seccion": seccion,
                }
            if actual is None:
                k += 1
                continue
            if ultimo_top is not None and abs(top2 - ultimo_top) > 30:
                k += 1
                continue
            for banda, valores in columnas.items():
                if banda == banda_nombre or banda in bandas_medida:
                    if not inicia and not _es_etiqueta_texto_inferido_pdf(
                        " ".join(valores)
                    ):
                        actual["nombre"].extend(valores)
            actual["precio"].extend(precios)
            ultimo_top = top2
            k += 1
        if actual:
            fichas.append(actual)
        i = k

    resultado: list[dict[str, Any]] = []
    for ficha in fichas:
        nombre = " ".join(ficha["nombre"])
        seccion_ficha = ficha.get("seccion") or ""
        if seccion_ficha and _clave(seccion_ficha) not in _clave(nombre):
            nombre = f"{seccion_ficha} {nombre}"
        nombre = " ".join(nombre.split())[:255]
        precios = [p for p in ficha["precio"] if _es_precio_tabla_pdf(p)]
        if not precios or not _nombre_inferido_verosimil_pdf(nombre):
            continue
        resultado.append(
            {
                "codigo": ficha["codigo"],
                "nombre": nombre,
                "precio": precios[-1],
            }
        )
    return resultado, seccion


# --- Bloques con etiquetas "Codigo del articulo" / "Precio sin IVA" --------


def _fichas_bloques_etiquetados_pagina(
    pagina: _PaginaPlana,
) -> list[dict[str, Any]]:
    fichas: list[dict[str, Any]] = []
    for columna in _columnas_por_etiqueta_inferida_pdf(
        pagina.palabras, PATRON_CODIGO_ARTICULO_PDF
    ):
        actual: dict[str, Any] | None = None
        fase = ""
        for texto in _renglones_de_columna_pdf(columna):
            k = _clave(texto)
            if k.startswith("codigodelarticulo") or k == "codigo":
                if actual:
                    _cerrar_bloque_etiquetado_pdf(actual, fichas)
                actual = {"codigos": [], "nombre": [], "precio": None}
                fase = "codigo"
                continue
            if actual is None:
                continue
            if k.startswith("nombredelarticulo") or k == "nombre":
                fase = "nombre"
                continue
            if k.startswith(("cantporbulto", "cantporcaja", "cantidadpor")):
                fase = "ignorar"
                continue
            if k.startswith("preciosiniva") or k.startswith("precio"):
                fase = "precio"
                continue
            if k.startswith(("disponibilidad", "unid", "marca")):
                fase = "ignorar"
                continue
            if fase == "codigo":
                for token in texto.split():
                    if _es_codigo_pdf(token):
                        actual["codigos"].append(token)
            elif fase == "nombre":
                if not _es_ruido_inferido_pdf(texto):
                    actual["nombre"].append(texto)
            elif fase == "precio":
                precio = PATRON_PRECIO_ETIQUETA_PDF.match(texto) or re.match(
                    r"^\$\s*([\d.,]+)", texto
                )
                if precio:
                    actual["precio"] = precio.group(1)
        if actual:
            _cerrar_bloque_etiquetado_pdf(actual, fichas)
    return fichas


def _cerrar_bloque_etiquetado_pdf(
    actual: dict[str, Any], fichas: list[dict[str, Any]]
) -> None:
    codigos = actual.get("codigos") or []
    nombre = " ".join(actual.get("nombre") or []).strip()
    precio = actual.get("precio")
    if not codigos or not precio or not _nombre_inferido_verosimil_pdf(nombre):
        return
    alfanumericos = [c for c in codigos if any(ch.isalpha() for ch in c)]
    codigo = (alfanumericos or codigos)[0]
    if not _codigo_inferido_verosimil_pdf(codigo):
        return
    fichas.append({"codigo": codigo, "nombre": nombre[:255], "precio": precio})


def _es_ruido_inferido_pdf(texto: str) -> bool:
    k = _clave(texto)
    return bool(k) and (
        k in ETIQUETAS_PDF
        or k.startswith(
            ("disponible", "cantidad", "marca", "unid", "precio", "codigo")
        )
    )


def _es_etiqueta_texto_inferido_pdf(texto: str) -> bool:
    k = _clave(texto)
    if not k:
        return True
    return k in ETIQUETAS_PDF or k.startswith(
        ("disponible", "cantidad", "marca", "unid", "precio", "codigo",
         "presentacion", "rendimiento", "empaque", "presion", "medida")
    )


def _columnas_por_etiqueta_inferida_pdf(
    palabras: list[dict[str, Any]], patron: re.Pattern[str]
) -> list[list[tuple[float, float, str]]]:
    """Columnas delimitadas por la x de la etiqueta que abre cada una."""
    anclas = sorted(
        {
            round(float(palabra["x0"]), 1)
            for palabra in palabras
            if patron.match(str(palabra["text"]))
        }
    )
    agrupadas: list[float] = []
    for x in anclas:
        if not agrupadas or x - agrupadas[-1] > 8:
            agrupadas.append(x)
    if not agrupadas:
        return []
    cortes = [ancla - 4.0 for ancla in agrupadas[1:]]
    columnas: dict[int, list[tuple[float, float, str]]] = {}
    for palabra in palabras:
        x = float(palabra["x0"])
        banda = 0
        for indice, corte in enumerate(cortes):
            if x >= corte:
                banda = indice + 1
        columnas.setdefault(banda, []).append(
            (float(palabra["top"]), x, str(palabra["text"]))
        )
    return [
        sorted(columnas[banda], key=lambda parte: (parte[0], parte[1]))
        for banda in sorted(columnas)
    ]


# --- Tarjetas con etiquetas propias (SKU:, Codigo:/Prc:, CODIGO:/PRECIO:) ---
#
# Varios catalogos dibujan una tarjeta por producto con el codigo y el precio
# rotulados ("SKU: BRK-0972", "Codigo : 1-1287", "CODIGO: FR0373") y el nombre
# en texto libre dentro de la tarjeta. El lector espacial confunde esas
# etiquetas con el nombre del producto vecino y el lector de filas no ve las
# columnas, por eso estos catalogos se leen aqui respetando las rejas y los
# recuadros dibujados en el PDF. Cada perfil declara sus propios rotulos; asi
# no se inventan precios en catalogos con otra estructura.

# Un renglon que empieza por una de estas palabras no es parte del nombre del
# producto: es otra etiqueta de la tarjeta ("Marca:", "Politica ventas:").
ETIQUETAS_FIN_NOMBRE_PDF = frozenset(
    {
        "marca", "politica", "ventas", "precio", "precios", "prc", "pvp",
        "codigo", "codigos", "sku", "ref", "referencia", "descripcion",
        "presentacion", "medida", "medidas", "cantidad", "cant", "min",
        "disponible", "disponibilidad", "unidad", "unidades", "empaque",
        "peso", "color", "material", "modelo", "stock", "existencia",
        "origen", "iva", "descuento", "oferta", "nota", "notas",
        "observacion", "garantia", "pais", "contenido", "rendimiento",
        "familia", "grupo", "subgrupo", "departamento", "categoria",
    }
)

PERFIL_TARJETAS_SKU_PDF: dict[str, Any] = {
    "formato": "tarjetas_sku",
    "codigo": re.compile(r"^SKU:?$", re.IGNORECASE),
    "precio": re.compile(r"^Precio:?$", re.IGNORECASE),
    "nombre": None,
    "fin_nombre": None,
    "presentacion": None,
    "nombre_arriba": True,
    "ancla": "codigo",
    "separar_presentacion": True,
}

PERFIL_TARJETAS_PRC_PDF: dict[str, Any] = {
    "formato": "tarjetas_prc",
    "codigo": re.compile(r"^C[oó]digo:?$", re.IGNORECASE),
    "precio": re.compile(r"^Prc:?$", re.IGNORECASE),
    "nombre": None,
    "fin_nombre": None,
    "presentacion": None,
    "nombre_arriba": True,
    "ancla": "codigo",
    "separar_presentacion": True,
}

PERFIL_TARJETAS_DESCRIPCION_REF_PDF: dict[str, Any] = {
    "formato": "tarjetas_descripcion_ref",
    "codigo": re.compile(r"^C[oó]digo:?$", re.IGNORECASE),
    "precio": re.compile(r"^Ref\.?$", re.IGNORECASE),
    "nombre": re.compile(r"^Descripci[oó]n$", re.IGNORECASE),
    "fin_nombre": re.compile(r"^Marca:?$", re.IGNORECASE),
    "presentacion": re.compile(r"^Presentaci[oó]n$", re.IGNORECASE),
    "nombre_arriba": True,
    "ancla": "codigo",
    "separar_presentacion": False,
}

PERFIL_TARJETAS_PRESENTACION_REF_PDF: dict[str, Any] = {
    "formato": "tarjetas_presentacion_ref",
    "codigo": re.compile(r"^C[oó]digo:?$", re.IGNORECASE),
    "precio": re.compile(r"^Ref\.?$", re.IGNORECASE),
    "nombre": None,
    "fin_nombre": re.compile(r"^Presentaci[oó]n$", re.IGNORECASE),
    "presentacion": re.compile(r"^Presentaci[oó]n$", re.IGNORECASE),
    "nombre_arriba": True,
    "ancla": "precio",
    "separar_presentacion": False,
}

PERFIL_TARJETAS_PRECIO_PDF: dict[str, Any] = {
    "formato": "tarjetas_precio",
    "codigo": re.compile(r"^C[OÓ]DIGO:?$"),
    "precio": re.compile(r"^PRECIO:?$"),
    "nombre": None,
    "fin_nombre": None,
    "presentacion": None,
    "nombre_arriba": False,
    "ancla": "codigo",
    "separar_presentacion": False,
}

PERFIL_TARJETAS_REF_PRECIO_PDF: dict[str, Any] = {
    "formato": "tarjetas_ref_precio",
    "codigo": re.compile(r"^Ref:$", re.IGNORECASE),
    "precio": re.compile(r"^Precio:$", re.IGNORECASE),
    "nombre": None,
    "fin_nombre": None,
    "presentacion": None,
    "nombre_arriba": False,
    "ancla": "codigo",
    "separar_presentacion": False,
}

MINIMO_ETIQUETAS_TARJETA_PDF = 20

# Salto vertical maximo entre dos renglones que siguen siendo el mismo nombre.
# Corta los encabezados o el pie de pagina, que quedan lejos de la tarjeta.
MAXIMO_SALTO_NOMBRE_PDF = 45.0


def _perfil_tarjetas_etiquetadas_pdf(texto: str) -> dict[str, Any] | None:
    """Elige el perfil de tarjetas etiquetadas que corresponde al catalogo.

    Cada perfil exige sus propios rotulos en cantidad suficiente y descarta los
    de los demas: sin esta separacion un catalogo con "Descripcion" y "Ref."
    (TAMBOTORCA) caeria en el perfil de PANAMERICANA y se inventarian filas.
    """
    sku = len(re.findall(r"\bSKU\s*:", texto, re.IGNORECASE))
    codigo = len(re.findall(r"\bC[oó]digo\s*:", texto, re.IGNORECASE))
    prc = len(re.findall(r"\bPrc\s*:", texto, re.IGNORECASE))
    precio = len(re.findall(r"\bPrecio\s*:", texto, re.IGNORECASE))
    ref_punto = len(re.findall(r"\bRef\.", texto, re.IGNORECASE))
    ref_dos_puntos = len(re.findall(r"\bRef\s*:", texto, re.IGNORECASE))
    descripcion = len(re.findall(r"\bDescripci[oó]n\b", texto, re.IGNORECASE))
    presentacion = len(re.findall(r"\bPresentaci[oó]n\b", texto, re.IGNORECASE))
    minimo = MINIMO_ETIQUETAS_TARJETA_PDF
    if sku >= minimo and precio >= minimo:
        return PERFIL_TARJETAS_SKU_PDF
    if prc >= minimo:
        return PERFIL_TARJETAS_PRC_PDF
    if descripcion >= minimo and ref_punto >= minimo and codigo >= minimo:
        return PERFIL_TARJETAS_DESCRIPCION_REF_PDF
    if (
        presentacion >= minimo
        and ref_punto >= minimo
        and codigo >= minimo
        and descripcion < 5
    ):
        return PERFIL_TARJETAS_PRESENTACION_REF_PDF
    if (
        codigo >= minimo
        and precio >= minimo
        and sku < 5
        and prc < 5
        and presentacion < 5
        and descripcion < 5
    ):
        return PERFIL_TARJETAS_PRECIO_PDF
    if ref_dos_puntos >= minimo and precio >= minimo and codigo < 5 and sku < 5:
        return PERFIL_TARJETAS_REF_PRECIO_PDF
    return None


def _cajas_tarjetas_pdf(
    pagina: _PaginaPlana,
) -> list[tuple[float, float, float, float]]:
    """Cajas (izq, arriba, der, abajo) de las tarjetas dibujadas de la pagina.

    Los catalogos enmarcan cada producto con un recuadro o con una reja. Leer
    cada producto dentro de su caja evita mezclar su nombre con el de la
    tarjeta vecina, que es lo que ocurre al leer el texto en lineas.
    """
    dibujos = pagina.dibujos
    if not dibujos:
        return []
    xs = [float(d["x1"]) for d in dibujos] + [
        float(p["x1"]) for p in pagina.palabras
    ]
    ys = [float(d["bottom"]) for d in dibujos] + [
        float(p["bottom"]) for p in pagina.palabras
    ]
    ancho_pagina = max(xs) if xs else 1.0
    alto_pagina = max(ys) if ys else 1.0
    limite_area = 0.25 * ancho_pagina * alto_pagina
    cajas: list[tuple[float, float, float, float]] = []
    horizontales: list[tuple[float, float, float]] = []
    for dibujo in dibujos:
        x0 = float(dibujo["x0"])
        top = float(dibujo["top"])
        x1 = float(dibujo["x1"])
        bottom = float(dibujo["bottom"])
        ancho = x1 - x0
        alto = bottom - top
        if dibujo["item"] == "re" and ancho >= 60 and alto >= 40:
            # Un fondo de pagina entera no es una tarjeta.
            if ancho >= 0.9 * ancho_pagina and alto >= 0.9 * alto_pagina:
                continue
            cajas.append((x0, top, x1, bottom))
        elif dibujo["item"] == "l":
            if alto <= 1.5 and ancho >= 20:
                horizontales.append(((top + bottom) / 2, x0, x1))
    # Una reja: las lineas horizontales del mismo ancho delimitan filas.
    grupos: list[dict[str, Any]] = []
    for y, x0, x1 in sorted(horizontales):
        for grupo in grupos:
            if abs(grupo["x0"] - x0) <= 3 and abs(grupo["x1"] - x1) <= 3:
                grupo["ys"].append(y)
                break
        else:
            grupos.append({"x0": x0, "x1": x1, "ys": [y]})
    for grupo in grupos:
        ys_grupo = sorted({round(y, 1) for y in grupo["ys"]})
        for arriba, abajo in zip(ys_grupo, ys_grupo[1:]):
            if abajo - arriba < 40:
                continue
            cajas.append((grupo["x0"], arriba, grupo["x1"], abajo))
    return [
        caja
        for caja in cajas
        if (caja[2] - caja[0]) * (caja[3] - caja[1]) <= limite_area
    ]


def _renglones_en_caja_pdf(
    palabras: list[dict[str, Any]], caja: tuple[float, float, float, float]
) -> list[list[tuple[float, float, str]]]:
    """Renglones ``(top, x, texto)`` de las palabras dentro de la tarjeta."""
    izq, arriba, der, abajo = caja
    dentro = [
        palabra
        for palabra in palabras
        if izq <= (float(palabra["x0"]) + float(palabra["x1"])) / 2 <= der
        and arriba <= (float(palabra["top"]) + float(palabra["bottom"])) / 2 <= abajo
        and str(palabra["text"]).strip()
    ]
    dentro.sort(key=lambda p: (float(p["top"]), float(p["x0"])))
    renglones: list[list[tuple[float, float, str]]] = []
    topes: list[float] = []
    for palabra in dentro:
        tope = float(palabra["top"])
        parte = (tope, float(palabra["x0"]), str(palabra["text"]))
        if renglones and abs(topes[-1] - tope) <= TOLERANCIA_RENGLON_TARJETA:
            renglones[-1].append(parte)
        else:
            renglones.append([parte])
            topes.append(tope)
    return [sorted(renglon, key=lambda parte: parte[1]) for renglon in renglones]


def _indice_etiqueta_pdf(
    renglon: list[tuple[float, float, str]], patron: re.Pattern[str] | None
) -> int | None:
    if patron is None:
        return None
    for indice, parte in enumerate(renglon):
        if patron.match(parte[2]):
            return indice
    return None


def _contiene_rotulo_tarjeta_pdf(texto: str, perfil: dict[str, Any]) -> bool:
    """True si el texto trae un rotulo de la tarjeta, no un dato.

    Evita que el valor de una etiqueta sea en realidad la etiqueta vecina: en
    PANAMERICANA la fila "Presentacion  Ref." no debe dejar "Ref." como
    presentacion.
    """
    genericos = {
        "marca", "codigo", "codigos", "precio", "precios", "prc", "ref",
        "referencia", "sku", "presentacion", "pvp", "disponible",
        "cantidad", "existencia", "imagen", "medida",
    }
    for parte in texto.split():
        for patron in (
            perfil.get("codigo"),
            perfil.get("precio"),
            perfil.get("nombre"),
            perfil.get("fin_nombre"),
            perfil.get("presentacion"),
        ):
            if patron is not None and patron.match(parte):
                return True
        if _clave(parte) in genericos:
            return True
    return False


def _limpiar_codigo_tarjeta_pdf(codigo: str) -> str:
    """Deja el codigo en un solo token.

    La columna "Codigo:" de algunos catalogos imprime la medida junto al
    codigo ("SW10 1/8"). El modelo y el normalizador exigen un codigo sin
    espacios, y con espacios cada medida chocaria contra las demas del mismo
    codigo base, asi que los fragmentos se unen con guion.
    """
    return "-".join(codigo.split())


def _valor_tras_etiqueta_pdf(
    renglon: list[tuple[float, float, str]],
    perfil: dict[str, Any],
    tipo: str,
) -> str | None:
    """Valor que acompana a la etiqueta en el mismo renglon, si lo hay."""
    patron = (
        perfil["codigo"]
        if tipo == "codigo"
        else perfil["precio"] if tipo == "precio" else perfil.get("presentacion")
    )
    indice = _indice_etiqueta_pdf(renglon, patron)
    if indice is None:
        return None
    restantes = [parte[2] for parte in renglon[indice + 1 :]]
    if tipo == "precio":
        for texto in restantes:
            limpio = texto.replace("$", "").strip()
            if _es_precio_pdf(limpio):
                return limpio
        return None
    if tipo == "codigo":
        partes = [texto.strip(" :;,") for texto in restantes]
        partes = [parte for parte in partes if parte]
        texto_unido = " ".join(partes).strip()
        if texto_unido and any(c.isdigit() for c in texto_unido):
            return texto_unido
        return None
    texto_unido = " ".join(restantes).strip(" :;,")
    if not texto_unido or _contiene_rotulo_tarjeta_pdf(texto_unido, perfil):
        return None
    return texto_unido


def _valor_pendiente_pdf(
    renglon: list[tuple[float, float, str]],
    x_etiqueta: float,
    tipo: str,
    perfil: dict[str, Any],
) -> str | None:
    """Valor de una etiqueta que quedo en un renglon anterior.

    En catalogos como DIVARCA la etiqueta ("Ref. Kg Codigo:") y su valor ("6,12
    XL810 3/16") viven en renglones distintos. Se toman los tokens que caen
    debajo de la etiqueta, en su misma columna.
    """
    cercanos = [
        (x, texto)
        for _tope, x, texto in renglon
        if x_etiqueta - 30 <= x <= x_etiqueta + 70
    ]
    if not cercanos:
        return None
    if tipo == "precio":
        for _x, texto in cercanos:
            limpio = texto.replace("$", "").strip()
            if _es_precio_pdf(limpio):
                return limpio
        return None
    partes = [texto for _x, texto in cercanos]
    texto_unido = " ".join(partes).strip(" :;,")
    if tipo == "codigo":
        if texto_unido and any(c.isdigit() for c in texto_unido):
            return texto_unido
        return None
    if not texto_unido or _contiene_rotulo_tarjeta_pdf(texto_unido, perfil):
        return None
    return texto_unido


def _renglon_es_nombre_pdf(renglon: list[tuple[float, float, str]]) -> bool:
    """True si el renglon es texto de nombre y no una etiqueta ni un dato."""
    tokens = [parte[2] for parte in renglon]
    if not tokens:
        return False
    if _clave(tokens[0]) in ETIQUETAS_FIN_NOMBRE_PDF:
        return False
    if not any(any(c.isalpha() for c in texto) for texto in tokens):
        return False
    texto = " ".join(tokens)
    if _es_precio_inferido_pdf(texto) or re.fullmatch(r"[\d.,\s$%/-]+", texto):
        return False
    if len(texto.strip()) < 3:
        return False
    return True


def _avanzar_borde_nombre_pdf(
    renglones: list[list[tuple[float, float, str]]], inicio: int, hacia_arriba: bool
) -> list[str]:
    """Renglones de nombre contiguos desde ``inicio`` en el sentido indicado."""
    nombres: list[str] = []
    indice = inicio
    pasos = 0
    tope_anterior = None
    while 0 <= indice < len(renglones) and pasos < 6:
        renglon = renglones[indice]
        if not renglon:
            break
        tope = renglon[0][0]
        if tope_anterior is not None and abs(tope - tope_anterior) > MAXIMO_SALTO_NOMBRE_PDF:
            break
        if not _renglon_es_nombre_pdf(renglon):
            break
        nombres.append(" ".join(parte[2] for parte in renglon))
        tope_anterior = tope
        indice += -1 if hacia_arriba else 1
        pasos += 1
    if hacia_arriba:
        nombres.reverse()
    return nombres


def _ficha_tarjeta_etiquetada_pdf(
    renglones: list[list[tuple[float, float, str]]], perfil: dict[str, Any]
) -> dict[str, Any] | None:
    """Arma (codigo, nombre, precio, presentacion) de una tarjeta etiquetada."""
    indice_codigo = None
    indice_precio = None
    indice_nombre = None
    indice_fin_nombre = None
    indice_presentacion = None
    for indice, renglon in enumerate(renglones):
        if indice_codigo is None and _indice_etiqueta_pdf(renglon, perfil["codigo"]) is not None:
            indice_codigo = indice
        if indice_precio is None and _indice_etiqueta_pdf(renglon, perfil["precio"]) is not None:
            indice_precio = indice
        if perfil.get("nombre") and indice_nombre is None:
            if _indice_etiqueta_pdf(renglon, perfil["nombre"]) is not None:
                indice_nombre = indice
        if perfil.get("fin_nombre") and indice_fin_nombre is None:
            if _indice_etiqueta_pdf(renglon, perfil["fin_nombre"]) is not None:
                indice_fin_nombre = indice
        if perfil.get("presentacion") and indice_presentacion is None:
            if _indice_etiqueta_pdf(renglon, perfil["presentacion"]) is not None:
                indice_presentacion = indice

    codigo = None
    precio = None
    presentacion = None
    pendientes: list[tuple[str, float, int]] = []

    def anotar_pendiente(tipo: str, indice_etiqueta: int) -> None:
        renglon = renglones[indice_etiqueta]
        x = None
        patron = perfil["codigo"] if tipo == "codigo" else (
            perfil["precio"] if tipo == "precio" else perfil.get("presentacion")
        )
        indice = _indice_etiqueta_pdf(renglon, patron)
        if indice is not None:
            x = renglon[indice][1]
        if x is not None:
            pendientes.append((tipo, x, indice_etiqueta))

    # Codigo y precio: primero en el mismo renglon de la etiqueta.
    if indice_codigo is not None:
        codigo = _valor_tras_etiqueta_pdf(renglones[indice_codigo], perfil, "codigo")
        if codigo is None:
            anotar_pendiente("codigo", indice_codigo)
    if indice_precio is not None:
        precio = _valor_tras_etiqueta_pdf(renglones[indice_precio], perfil, "precio")
        if precio is None:
            anotar_pendiente("precio", indice_precio)
    if indice_presentacion is not None:
        presentacion = _valor_tras_etiqueta_pdf(
            renglones[indice_presentacion], perfil, "texto"
        )
        if presentacion is None:
            anotar_pendiente("presentacion", indice_presentacion)

    # Valores diferidos: se buscan en los renglones siguientes al de la etiqueta.
    for tipo, x_etiqueta, indice_etiqueta in list(pendientes):
        for indice in range(indice_etiqueta + 1, min(indice_etiqueta + 6, len(renglones))):
            valor = _valor_pendiente_pdf(renglones[indice], x_etiqueta, tipo, perfil)
            if valor is None:
                continue
            if tipo == "codigo" and codigo is None:
                codigo = valor
            elif tipo == "precio" and precio is None:
                precio = valor
            elif tipo == "presentacion" and presentacion is None:
                presentacion = valor
            else:
                continue
            break

    # Nombre.
    lineas_nombre: list[str] = []
    if indice_nombre is not None:
        fin = indice_fin_nombre if indice_fin_nombre is not None else len(renglones)
        for indice in range(indice_nombre + 1, fin):
            if _renglon_es_nombre_pdf(renglones[indice]):
                lineas_nombre.append(
                    " ".join(parte[2] for parte in renglones[indice])
                )
    elif perfil["nombre_arriba"]:
        inicio = min(
            [
                indice
                for indice in (indice_codigo, indice_precio, indice_presentacion)
                if indice is not None
            ],
            default=None,
        )
        if inicio is not None and inicio > 0:
            lineas_nombre = _avanzar_borde_nombre_pdf(renglones, inicio - 1, True)
    else:
        if indice_codigo is not None:
            fin = indice_precio if indice_precio is not None else len(renglones)
            for indice in range(indice_codigo + 1, fin):
                if _renglon_es_nombre_pdf(renglones[indice]):
                    lineas_nombre.append(
                        " ".join(parte[2] for parte in renglones[indice])
                    )

    if perfil.get("separar_presentacion") and len(lineas_nombre) >= 2:
        ultima = lineas_nombre[-1]
        # Solo si ninguna linea deja un parentesis abierto: "GRANO #24 (BOX" +
        # "10PZAS)" es un nombre partido, no una presentacion.
        if (
            ultima
            and not ultima[0].isalpha()
            and presentacion is None
            and all(
                linea.count("(") == linea.count(")")
                for linea in lineas_nombre
            )
        ):
            presentacion = ultima
            lineas_nombre = lineas_nombre[:-1]

    nombre = " ".join(lineas_nombre)
    nombre = " ".join(nombre.split())
    if codigo is None or precio is None or not nombre:
        return None
    return {
        "codigo": _limpiar_codigo_tarjeta_pdf(codigo),
        "nombre": nombre[:255],
        "precio": precio,
        "presentacion": presentacion,
    }


def _fichas_tarjeta_columna_pdf(
    palabras: list[dict[str, Any]], perfil: dict[str, Any]
) -> list[dict[str, Any]]:
    """Lee tarjetas sin recuadro dibujado, agrupandolas por su etiqueta.

    Es el caso de FERSOLUTION: cada tarjeta es texto libre, pero su etiqueta
    (SKU:, Precio:) y su nombre comparten la x de la tarjeta. Cada palabra va a
    la columna de la ultima etiqueta que queda a su izquierda, de modo que un
    nombre ancho no se reparte entre dos tarjetas.
    """
    etiqueta = perfil["precio"] if perfil.get("ancla") == "precio" else perfil["codigo"]
    anclas: list[float] = []
    for palabra in palabras:
        if etiqueta.match(str(palabra["text"])):
            anclas.append(float(palabra["x0"]))
    if not anclas:
        return []
    anclas = _agrupar_valores_pdf(sorted(anclas), 15.0)
    columnas: dict[int, list[dict[str, Any]]] = {}
    for palabra in palabras:
        x0 = float(palabra["x0"])
        banda = 0
        for indice, ancla in enumerate(anclas):
            if x0 + 1.0 >= ancla:
                banda = indice
        columnas.setdefault(banda, []).append(palabra)
    fichas: list[dict[str, Any]] = []
    for banda in sorted(columnas):
        renglones = _renglones_en_caja_pdf(
            columnas[banda], (0.0, -10000.0, 10000.0, 10000.0)
        )
        fichas.extend(_acumular_tarjetas_columna_pdf(renglones, perfil))
    return fichas


def _acumular_tarjetas_columna_pdf(
    renglones: list[list[tuple[float, float, str]]], perfil: dict[str, Any]
) -> list[dict[str, Any]]:
    """Parte una columna en tarjetas, cortando en cada etiqueta de codigo."""
    cortes: list[int] = []
    for indice, renglon in enumerate(renglones):
        if _indice_etiqueta_pdf(renglon, perfil["codigo"]) is not None:
            cortes.append(indice)
    fichas: list[dict[str, Any]] = []
    for posicion, corte in enumerate(cortes):
        if perfil["nombre_arriba"]:
            # El nombre esta arriba del codigo: la tarjeta va desde el cierre de
            # la tarjeta anterior (exclusive) hasta este codigo.
            inicio = cortes[posicion - 1] + 1 if posicion > 0 else 0
            bloque = renglones[inicio : corte + 1]
        else:
            fin = cortes[posicion + 1] if posicion + 1 < len(cortes) else len(renglones)
            bloque = renglones[corte:fin]
        ficha = _ficha_tarjeta_etiquetada_pdf(bloque, perfil)
        if ficha is not None:
            fichas.append(ficha)
    return fichas


def _agrupar_valores_pdf(valores: list[float], tolerancia: float) -> list[float]:
    """Promedia los valores que estan a menos de ``tolerancia`` entre si."""
    if not valores:
        return []
    grupos: list[list[float]] = [[valores[0]]]
    for valor in valores[1:]:
        if valor - grupos[-1][-1] <= tolerancia:
            grupos[-1].append(valor)
        else:
            grupos.append([valor])
    return [sum(grupo) / len(grupo) for grupo in grupos]


def _fichas_tarjetas_etiquetadas_pagina(
    pagina: _PaginaPlana, perfil: dict[str, Any]
) -> list[dict[str, Any]]:
    """Lee las tarjetas etiquetadas de la pagina con el perfil indicado."""
    if not pagina.palabras:
        return []
    cajas = _cajas_tarjetas_pdf(pagina)
    if cajas:
        fichas: list[dict[str, Any]] = []
        for caja in cajas:
            renglones = _renglones_en_caja_pdf(pagina.palabras, caja)
            ficha = _ficha_tarjeta_etiquetada_pdf(renglones, perfil)
            if ficha is not None:
                fichas.append(ficha)
        if fichas:
            return fichas
    return _fichas_tarjeta_columna_pdf(pagina.palabras, perfil)


# --- Filas codigo + nombre + precio (GLOBAL) --------------------------------


def _fichas_filas_codigo_pagina(pagina: _PaginaPlana) -> list[dict[str, Any]]:
    fichas: list[dict[str, Any]] = []
    for linea in (pagina.texto or "").splitlines():
        tokens = linea.split()
        if len(tokens) < 3 or not _es_precio_inferido_pdf(tokens[-1]):
            continue
        precio = tokens[-1]
        resto = tokens[:-1]
        corte = _inicio_nombre_fila_pdf(resto)
        if corte is None or corte == 0:
            continue
        codigo = " ".join(resto[:corte])
        nombre = " ".join(resto[corte:])
        if not _codigo_fila_inferido_verosimil_pdf(codigo):
            continue
        if not _nombre_inferido_verosimil_pdf(nombre):
            continue
        fichas.append({"codigo": codigo, "nombre": nombre, "precio": precio})
    return fichas


def _inicio_nombre_fila_pdf(tokens: list[str]) -> int | None:
    if not any(ch.isdigit() for ch in " ".join(tokens)):
        return None
    unidades = {
        "mm", "cm", "mts", "m", "kg", "kgs", "gr", "grs", "lt", "lts", "l",
        "v", "w", "a", "hp", "pcs", "pza", "rpm", "pul", "gal", "gl",
    }
    for indice, token in enumerate(tokens):
        letras = sum(ch.isalpha() for ch in token)
        if letras >= 3 and token.casefold() not in unidades:
            return indice
    return None


# --- Bloques con "PRECIO = x.xx" (SSRG) -------------------------------------


def _fichas_precio_igual_pagina(pagina: _PaginaPlana) -> list[dict[str, Any]]:
    fichas: list[dict[str, Any]] = []
    for columna in _columnas_de_palabras_pdf(
        pagina.palabras, re.compile(r"^PRECIO$", re.IGNORECASE)
    ):
        actual: dict[str, Any] | None = None
        for texto in _renglones_de_columna_pdf(columna):
            codigo = PATRON_CODIGO_SSRG_PDF.match(texto.strip())
            if codigo:
                if actual:
                    fichas.append(actual)
                actual = {
                    "codigo": f"{codigo.group(1)}-{codigo.group(2)}",
                    "nombre": [],
                    "precio": None,
                }
                continue
            if actual is None:
                continue
            precio = PATRON_PRECIO_IGUAL_PDF.match(texto.strip())
            if precio:
                actual["precio"] = precio.group(1)
                continue
            if actual["precio"] is None and not _es_ruido_inferido_pdf(texto):
                actual["nombre"].append(texto)
        if actual:
            fichas.append(actual)
    resultado: list[dict[str, Any]] = []
    for ficha in fichas:
        nombre = " ".join(ficha["nombre"]).strip()
        if ficha["precio"] and _nombre_inferido_verosimil_pdf(nombre):
            resultado.append(
                {
                    "codigo": ficha["codigo"],
                    "nombre": nombre[:255],
                    "precio": ficha["precio"],
                }
            )
    return resultado


# --- Columnas con "Codigo: 0000-0000" y "$x.xx" (LEFRE) ---------------------


def _fichas_codigo_etiqueta_pagina(pagina: _PaginaPlana) -> list[dict[str, Any]]:
    fichas: list[dict[str, Any]] = []
    for columna in _columnas_por_etiqueta_inferida_pdf(
        pagina.palabras, re.compile(r"^C[oó]digo:?$", re.IGNORECASE)
    ):
        pendientes: list[str] = []
        actual: dict[str, Any] | None = None
        for texto in _renglones_de_columna_pdf(columna):
            encontrado = PATRON_CODIGO_ETIQUETA_PDF.match(texto.strip())
            if encontrado:
                if actual:
                    fichas.append(actual)
                actual = {
                    "codigo": encontrado.group(1),
                    "nombre": " ".join(pendientes).strip(),
                    "precio": None,
                }
                pendientes = []
                continue
            if re.match(
                r"^(?:PQT|PZA|PAR|CJA|RLL|UNID|CAJA)\s*\|", texto, re.IGNORECASE
            ):
                continue
            if re.search(r"Desc\.", texto, re.IGNORECASE):
                continue
            precio = re.search(r"\$\s*([\d.,]+)", texto)
            if precio:
                if actual and actual["precio"] is None:
                    actual["precio"] = precio.group(1)
                continue
            if _es_ruido_inferido_pdf(texto) or _es_titulo_pie_inferido_pdf(texto):
                continue
            if actual is None or actual["precio"] is not None:
                pendientes.append(texto)
            elif not actual["nombre"]:
                actual["nombre"] = texto
        if actual:
            fichas.append(actual)
    resultado: list[dict[str, Any]] = []
    for ficha in fichas:
        nombre = " ".join(ficha["nombre"].split())
        if (
            ficha["precio"]
            and _nombre_inferido_verosimil_pdf(nombre)
            and _codigo_inferido_verosimil_pdf(ficha["codigo"])
        ):
            resultado.append(
                {
                    "codigo": ficha["codigo"],
                    "nombre": nombre[:255],
                    "precio": ficha["precio"],
                }
            )
    return resultado


def _es_titulo_pie_inferido_pdf(texto: str) -> bool:
    k = _clave(texto)
    return k.startswith(("emitidocon", "visitenos", "pagina", "fecha"))


# --- Rejilla de tarjetas con codigo + medida + "0,94$" (MITHA) --------------


def _familias_tarjeta_pagina(
    lineas: list[tuple[float, list[dict[str, Any]]]],
) -> list[tuple[str, str]]:
    """Titulos de familia de una rejilla de tarjetas ("48-WM CONECTOR ...")."""
    familias: list[tuple[str, str]] = []
    for indice, (_top, tokens) in enumerate(lineas):
        primero = str(tokens[0]["text"]) if tokens else ""
        if not PATRON_FAMILIA_TARJETA_PDF.fullmatch(primero):
            continue
        if _codigo_tarjeta_verosimil_pdf(primero) or not any(
            ch.isdigit() for ch in primero
        ):
            continue
        partes = [_texto_linea_inferida_pdf(tokens)]
        for _top2, tokens2 in lineas[indice + 1 :]:
            texto2 = _texto_linea_inferida_pdf(tokens2)
            primero2 = str(tokens2[0]["text"]) if tokens2 else ""
            if (
                PATRON_FAMILIA_TARJETA_PDF.fullmatch(primero2)
                and any(ch.isdigit() for ch in primero2)
                and not _codigo_tarjeta_verosimil_pdf(primero2)
            ):
                break
            if any(
                _codigo_tarjeta_verosimil_pdf(str(t["text"])) for t in tokens2
            ) or any(_es_precio_inferido_pdf(str(t["text"])) for t in tokens2):
                break
            if re.match(r"^MEDIDAS?\s*:?$", texto2, re.IGNORECASE):
                break
            limpio = re.sub(r"\s*MEDIDAS?\s*:?.*$", "", texto2, flags=re.IGNORECASE)
            if limpio:
                partes.append(limpio)
        titulo = " ".join(" ".join(partes).split())
        familias.append((primero.upper(), titulo))
    return familias


def _seccion_tarjeta_pdf(codigo: str, familias: list[tuple[str, str]]) -> str:
    candidatas = [
        (prefijo, titulo)
        for prefijo, titulo in familias
        if codigo.upper().startswith(prefijo)
    ]
    if not candidatas:
        return ""
    return max(candidatas, key=lambda par: len(par[0]))[1]


def _fichas_tarjetas_pagina(pagina: _PaginaPlana) -> list[dict[str, Any]]:
    lineas = _renglones_visuales_inferidos_pdf(pagina)
    if not lineas:
        return []
    familias = _familias_tarjeta_pagina(lineas)
    primer_codigo = next(
        (
            indice
            for indice, (_t, ws) in enumerate(lineas)
            if any(_codigo_tarjeta_verosimil_pdf(str(w["text"])) for w in ws)
        ),
        None,
    )
    seccion_pagina = ""
    if primer_codigo is not None:
        partes = [
            _texto_linea_inferida_pdf(ws)
            for _t, ws in lineas[:primer_codigo]
            if not _es_ruido_inferido_pdf(_texto_linea_inferida_pdf(ws))
        ]
        seccion_pagina = " ".join(partes).strip()

    resultado: list[dict[str, Any]] = []
    columnas = _columnas_de_palabras_pdf(pagina.palabras, PATRON_CODIGO_TARJETA_PDF)
    for columna in columnas:
        actual: dict[str, Any] | None = None
        medidas: list[str] = []
        leyendo_medida = False
        for texto in _renglones_de_columna_pdf(columna):
            codigos = [
                token
                for token in texto.split()
                if _codigo_tarjeta_verosimil_pdf(token)
            ]
            if codigos:
                if actual:
                    resultado.append(_cerrar_tarjeta_pdf(actual))
                actual = {
                    "codigo": codigos[0],
                    "nombre": [],
                    "precio": None,
                    "medidas": [],
                    "seccion": _seccion_tarjeta_pdf(codigos[0], familias)
                    or seccion_pagina,
                }
                medidas = []
                leyendo_medida = False
                continue
            if actual is None:
                continue
            if re.match(r"^MEDIDAS?\s*:?$", texto, re.IGNORECASE):
                leyendo_medida = True
                continue
            if re.match(r"^SIN\s+EXISTENCIA$", texto, re.IGNORECASE):
                continue
            if _es_precio_inferido_pdf(texto) and (
                "$" in texto or re.search(r"\d[.,]\d", texto)
            ):
                actual["precio"] = texto
                leyendo_medida = False
                continue
            if leyendo_medida or _patron_medida_tarjeta_pdf(texto):
                actual["medidas"].append(texto)
                leyendo_medida = False
                continue
            if actual["precio"] is not None and _es_titulo_seccion_inferido_pdf(texto):
                resultado.append(_cerrar_tarjeta_pdf(actual))
                actual = None
                continue
            if not _es_ruido_inferido_pdf(texto):
                actual["nombre"].append(texto)
        if actual:
            resultado.append(_cerrar_tarjeta_pdf(actual))
    return [ficha for ficha in resultado if ficha]


def _patron_medida_tarjeta_pdf(texto: str) -> bool:
    t = texto.strip()
    if not t or not any(ch.isdigit() for ch in t):
        return False
    if re.search(r"[A-Za-zÁÉÍÓÚÑáéíóúñ]{3,}", t):
        return False
    return bool(re.fullmatch(r"[\d.,/\"'\sXx×-]+", t))


def _cerrar_tarjeta_pdf(actual: dict[str, Any] | None) -> dict[str, Any]:
    if not actual:
        return {}
    seccion = " ".join((actual.get("seccion") or "").split())
    palabras_seccion = {token.casefold() for token in seccion.split()}
    partes = [seccion] if seccion else []
    for texto in [*actual["nombre"], *actual.get("medidas", [])]:
        filtrado = " ".join(
            token
            for token in texto.split()
            if token.casefold() not in palabras_seccion
        )
        if filtrado:
            partes.append(filtrado)
    nombre = " ".join(partes)[:255]
    precio = actual.get("precio")
    if not precio or not _codigo_tarjeta_verosimil_pdf(actual["codigo"]):
        return {}
    if not _nombre_inferido_verosimil_pdf(nombre):
        return {}
    return {"codigo": actual["codigo"], "nombre": nombre, "precio": precio}


def _codigo_tarjeta_verosimil_pdf(valor: str) -> bool:
    texto = valor.strip()
    if not PATRON_CODIGO_TARJETA_PDF.fullmatch(texto):
        return False
    if not any(ch.isdigit() for ch in texto):
        return False
    segmentos = re.split(r"[-]", texto)
    if len(segmentos) < 2 or not any(ch.isdigit() for ch in segmentos[-1]):
        return False
    return not re.fullmatch(
        r"\d+(?:[.,]\d+)?\s*(?:V|W|A|HP|PCS|PZA|RPM|MM|CM|M|MTS|KG|KGS|GR|GRS|L|LT|LTS|PUL)",
        texto,
        re.IGNORECASE,
    )


# --- Filas codigo + nombre + cuatro precios (REDEVENCA) ---------------------


def _fichas_redevenca_pagina(pagina: _PaginaPlana) -> list[dict[str, Any]]:
    registros: list[dict[str, Any]] = []
    seccion = ""
    huerfanos: list[str] = []
    for linea in (pagina.texto or "").splitlines():
        texto = " ".join(linea.split())
        if not texto:
            continue
        if re.search(r"\bC[OÓ]DIGO\b", texto) or re.match(
            r"^(?:ESMALTES|FONDOS|LINEA|PINTURA|PRODUCTOS)\b",
            texto,
            re.IGNORECASE,
        ):
            sin_codigo = re.sub(
                r"^C[OÓ]DIGO\s+", "", texto, count=1, flags=re.IGNORECASE
            )
            candidata = re.split(
                r"\b(?:CUARTO|GALON|C4|BCV|PRECIO|DESCUENTO|CODIGO|C[OÓ]DIGO)\b",
                sin_codigo,
                maxsplit=1,
                flags=re.IGNORECASE,
            )[0]
            candidata = " ".join(candidata.split()).strip(" -")
            if candidata:
                seccion = candidata
        codigo = PATRON_CODIGO_REDEVENCA_PDF.match(texto)
        if codigo:
            resto = texto[codigo.end() :].strip()
            nombre, precios = _separar_nombre_precios_pdf(resto)
            if not precios and huerfanos:
                precios = huerfanos
                huerfanos = []
            registros.append(
                {
                    "codigo": codigo.group(1),
                    "nombre": nombre,
                    "precio": precios[0] if precios else None,
                    "seccion": seccion,
                }
            )
            continue
        if not registros:
            continue
        nombre, precios = _separar_nombre_precios_pdf(texto)
        ultimo = registros[-1]
        if precios:
            if ultimo["precio"] is None:
                ultimo["precio"] = precios[0]
            else:
                huerfanos = precios
            if nombre and not ultimo["nombre"]:
                ultimo["nombre"] = nombre
            continue
        if nombre and not _es_ruido_inferido_pdf(nombre):
            if not ultimo["nombre"]:
                ultimo["nombre"] = nombre
            elif not re.search(
                r"\b(?:OBSERVACION|PROMOCION|SI PASADOS)\b", nombre, re.IGNORECASE
            ):
                ultimo["nombre"] = f"{ultimo['nombre']} {nombre}"
    resultado: list[dict[str, Any]] = []
    for registro in registros:
        nombre = registro["nombre"]
        if registro["seccion"] and _clave(registro["seccion"]) not in _clave(nombre):
            nombre = f"{registro['seccion']} {nombre}"
        nombre = " ".join(nombre.split())[:255]
        if registro["precio"] and _nombre_inferido_verosimil_pdf(nombre):
            resultado.append(
                {
                    "codigo": registro["codigo"],
                    "nombre": nombre,
                    "precio": registro["precio"],
                }
            )
    return resultado


def _separar_nombre_precios_pdf(texto: str) -> tuple[str, list[str]]:
    tokens = texto.split()
    precios: list[str] = []
    nombre: list[str] = []
    for token in tokens:
        limpio = token.rstrip("%")
        if re.fullmatch(r"\d+[.,]\d{1,2}", limpio):
            precios.append(limpio)
        elif limpio != token and re.fullmatch(r"\d+", limpio):
            precios.append(limpio)
        else:
            nombre.append(token)
    return " ".join(nombre).strip(), precios


# --- Lectores de catalogos de hierros y perfiles sin codigo -----------------

PATRON_MINIMO_FICHA = re.compile(
    r"\(\s*(?:MINIMOS?|M[IÍ]NIMOS?)\s+[^)]+\)", re.IGNORECASE
)


def _fichas_filas_minimo_pagina(pagina: _PaginaPlana) -> list[dict[str, Any]]:
    fichas: list[dict[str, Any]] = []
    seccion = None
    for l in (pagina.texto or "").splitlines():
        linea = " ".join(l.split())
        if not linea:
            continue
        clave = _clave(linea)
        if clave in {
            "listadeprecioalmayor",
            "precio",
            "producto",
            "unitario",
            "ventasalmayor",
            "productoprecio",
            "productounidadesminimasde",
            "unidadesminimasde",
            "unidadesminimasdeventasalmayor",
        }:
            continue
        if re.match(r"^\d+$", linea) or re.match(r"^\d{1,2}/\d{1,2}/\d{2,4}$", linea):
            continue

        tokens = linea.split()
        if len(tokens) >= 2 and _es_precio_inferido_pdf(tokens[-1]):
            precio = tokens[-1]
            resto = " ".join(tokens[:-1]).strip()
            m_min = PATRON_MINIMO_FICHA.search(resto)
            politica = None
            if m_min:
                politica = m_min.group(0).strip("() ")
                nombre_base = (
                    resto[: m_min.start()] + " " + resto[m_min.end() :]
                ).strip()
                # Doble precio: el ultimo token de la linea es un numero de
                # pagina y el precio real quedo en el penultimo token.
                # Ej: ...( MINIMO 06 UNID) 22,20 3 -> 3=pagina, 22,20=precio
                if len(tokens) >= 3 and _es_precio_inferido_pdf(tokens[-2]):
                    precio = tokens[-2]
                    nombre = nombre_base.rsplit(tokens[-2], 1)[0].rstrip()
                else:
                    nombre = nombre_base
            else:
                # Sin patron MINIMO: el ultimo token podria ser un numero de
                # pagina o un precio real. Solo aceptamos si tiene separador
                # decimal para evitar que encabezados de seccion seguidos de
                # un numero de pagina se tomen como productos.
                if not re.search(r"[,.]\d{1,2}$", tokens[-1]):
                    if len(linea) < 60 and sum(c.isalpha() for c in linea) >= 3:
                        seccion = linea
                    continue
                nombre = resto
            nombre = " ".join(nombre.split())
            if _nombre_inferido_verosimil_pdf(nombre):
                fichas.append(
                    {
                        "codigo": None,
                        "nombre": nombre,
                        "precio": precio,
                        "politica_ventas": politica,
                                "descripcion": f"Categoría: {seccion}" if seccion else None,
                    }
                )
        else:
            if len(linea) < 60 and sum(c.isalpha() for c in linea) >= 3:
                seccion = linea
    return fichas


def _fichas_dos_columnas_caliven_pagina(
    pagina: _PaginaPlana,
) -> list[dict[str, Any]]:
    if not pagina.palabras:
        return []
    fichas: list[dict[str, Any]] = []
    corte_x = 305.0
    for _col_idx, x_filter in [(1, lambda x: x < corte_x), (2, lambda x: x >= corte_x)]:
        words = [w for w in pagina.palabras if x_filter(float(w["x0"]))]
        lines_by_top: dict[float, list[dict[str, Any]]] = {}
        for w in words:
            top_val = float(w["top"])
            matched_top = None
            for t in lines_by_top:
                if abs(t - top_val) < 3.0:
                    matched_top = t
                    break
            if matched_top is None:
                matched_top = top_val
                lines_by_top[matched_top] = []
            lines_by_top[matched_top].append(w)

        seccion = None
        for t in sorted(lines_by_top.keys()):
            lw = sorted(lines_by_top[t], key=lambda x: float(x["x0"]))
            l_str = " ".join(str(w["text"]) for w in lw).strip()
            if not l_str:
                continue
            if re.match(r"^\d+\s+de\s+\d+$", l_str):
                continue
            if re.match(r"^\d{1,2}\s+de\s+\w+\s+de\s+\d{4}$", l_str):
                continue
            if l_str in {
                "LISTA DE PRECIOS",
                "Mejora de precio",
                "Material en promoción",
                "Nuevo inventario",
                "GRAN",
                "MAYOR",
                "GRAN MAYOR",
                "Disponibilidad y precio vigente.",
                "Verifique los costos antes de realizar su pago.",
                "Consulte disponibilidad y caraterísticas del material.",
            }:
                continue

            tokens = l_str.split()
            if not tokens:
                continue
            if len(tokens) >= 2 and _es_precio_inferido_pdf(tokens[-1]):
                precio = tokens[-1]
                nombre = " ".join(tokens[:-1]).strip()
                if _nombre_inferido_verosimil_pdf(nombre):
                    fichas.append(
                        {
                            "codigo": None,
                            "nombre": nombre,
                            "precio": precio,
                            "descripcion": f"Categoría: {seccion}" if seccion else None,
                        }
                    )
            else:
                if len(l_str) < 60 and sum(c.isalpha() for c in l_str) >= 2:
                    seccion = l_str
    return fichas


# --- Deteccion, orquestacion y compuerta ------------------------------------


def _detectar_formatos_inferidos_pdf(texto: str) -> set[str]:
    formatos: set[str] = set()
    perfil_tarjetas = _perfil_tarjetas_etiquetadas_pdf(texto)
    if perfil_tarjetas is not None:
        formatos.add(perfil_tarjetas["formato"])
    if len(re.findall(r"C[oó]digo\s+del\s+art[ií]culo", texto, re.I)) >= 3 and len(
        re.findall(r"Precio\s+sin\s+IVA", texto, re.I)
    ) >= 3:
        formatos.add("bloques_etiquetados")
    if len(re.findall(r"PRECIO\s*=", texto, re.I)) >= 5:
        formatos.add("bloques_precio")
    if len(re.findall(r"Desc\.\s*PP", texto, re.I)) >= 5 and len(
        re.findall(r"C[oó]digo\s*:", texto, re.I)
    ) >= 10:
        formatos.add("bloques_codigo_etiqueta")
    if len(re.findall(r"MEDIDAS?\s*:", texto, re.I)) >= 5 and len(
        re.findall(r"\d[\d.,]*\s*\$", texto)
    ) >= 10:
        formatos.add("tarjetas")
    if (
        len(re.findall(r"\bCUARTO\b", texto, re.I)) >= 3
        and len(re.findall(r"\bGALON\b", texto, re.I)) >= 3
        and len(re.findall(r"\bC[OÓ]DIGO\b", texto)) >= 3
    ):
        formatos.add("filas_redevenca")
    if len(re.findall(r"(?m)^REF\s{2,}", texto)) >= 3 and len(
        re.findall(r"(?m)\s{2,}\d[\d.,]*\s*$", texto)
    ) >= 20:
        formatos.add("filas_codigo")
    if len(re.findall(r"\(\s*MINIMOS?\s+[^)]+\)", texto, re.I)) >= 10:
        formatos.add("filas_minimo")
    if (
        len(re.findall(r"Disponibilidad\s+y\s+precio\s+vigente", texto, re.I)) >= 2
        or (
            len(re.findall(r"Material\s+en\s+promoci[oó]n", texto, re.I)) >= 2
            and len(re.findall(r"Mejora\s+de\s+precio", texto, re.I)) >= 2
        )
    ):
        formatos.add("dos_columnas_caliven")
    for linea in texto.splitlines():
        k = _clave(linea)
        if (
            "precio" in k
            and any(
                x in k
                for x in ("codigo", "articulo", "presentacion", "diametro")
            )
            and "nombre" not in k
            and "producto" not in k
            and len(linea) < 200
        ):
            formatos.add("tabla_inferida")
            break
    return formatos


def _productos_inferidos_pdf(
    paginas: list[_PaginaPlana], texto: str, semilla: str
) -> tuple[list[dict[str, Any]], list[str]]:
    formatos = _detectar_formatos_inferidos_pdf(texto)
    if not formatos:
        return [], []
    crudos: list[dict[str, Any]] = []
    seccion = None
    perfil_tarjetas = _perfil_tarjetas_etiquetadas_pdf(texto)
    for numero_pagina, pagina in enumerate(paginas, start=1):
        nuevas: list[dict[str, Any]] = []
        if perfil_tarjetas is not None:
            for ficha in _fichas_tarjetas_etiquetadas_pagina(pagina, perfil_tarjetas):
                ficha["codigo_rotulado"] = True
                nuevas.append(ficha)
        if "tabla_inferida" in formatos:
            fichas, seccion = _fichas_tabla_inferida_pagina(pagina, seccion)
            nuevas.extend(fichas)
        if "bloques_etiquetados" in formatos:
            nuevas.extend(_fichas_bloques_etiquetados_pagina(pagina))
        if "bloques_precio" in formatos:
            nuevas.extend(_fichas_precio_igual_pagina(pagina))
        if "bloques_codigo_etiqueta" in formatos:
            nuevas.extend(_fichas_codigo_etiqueta_pagina(pagina))
        if "tarjetas" in formatos:
            nuevas.extend(_fichas_tarjetas_pagina(pagina))
        if "filas_redevenca" in formatos:
            nuevas.extend(_fichas_redevenca_pagina(pagina))
        if "filas_codigo" in formatos:
            nuevas.extend(_fichas_filas_codigo_pagina(pagina))
        if "filas_minimo" in formatos:
            nuevas.extend(_fichas_filas_minimo_pagina(pagina))
        if "dos_columnas_caliven" in formatos:
            nuevas.extend(_fichas_dos_columnas_caliven_pagina(pagina))
        # Cada ficha del lector inferido se marca con la pagina donde se leyo.
        for ficha in nuevas:
            ficha["origen_ubicacion"] = {
                "pagina": numero_pagina,
                "texto_ancla": (
                    (ficha.get("codigo") or ficha.get("nombre") or "").strip()[:40]
                    or None
                ),
            }
            crudos.append(ficha)

    productos: list[dict[str, Any]] = []
    vistos: set[str] = set()
    for indice, crudo in enumerate(crudos, start=1):
        codigo = (crudo.get("codigo") or "").strip().upper()
        nombre = (crudo.get("nombre") or "").lstrip(" .-•·").strip()
        if not codigo:
            codigo = _codigo_sintetico_pdf(semilla, nombre, indice)
        if codigo in vistos:
            continue
        try:
            producto = _producto_desde_fila(
                [codigo, nombre, crudo["precio"], crudo.get("presentacion")],
                {"codigo": 0, "nombre": 1, "precio": 2, "presentacion": 3},
                indice,
                origen=crudo.get("origen_ubicacion"),
            )
        except ErrorIngesta:
            continue
        if crudo.get("codigo_rotulado"):
            producto["codigo_rotulado"] = True
        if crudo.get("politica_ventas"):
            producto["politica_ventas"] = crudo["politica_ventas"]
        if crudo.get("descripcion") and not producto.get("descripcion"):
            producto["descripcion"] = crudo["descripcion"]
        vistos.add(codigo)
        productos.append(producto)
    detalles = []
    if productos:
        detalles.append(
            "Se aplico un lector inferido para un formato sin columnas "
            "etiquetadas: " + ", ".join(sorted(formatos))
        )
    return productos, detalles


def _codigo_sintetico_pdf(semilla: str, nombre: str, indice: int) -> str:
    slug = re.sub(
        r"[^A-Z0-9]+", "-", _normalizar_texto(nombre).upper()
    ).strip("-")[:18]
    digest = hashlib.sha1(
        f"{semilla}|{indice}|{nombre}".encode()
    ).hexdigest()[:6].upper()
    return f"SN-{slug}-{digest}"[:50]


def _nombre_estandar_plausible_pdf(valor: str) -> bool:
    """Nombre de una ficha estandar que no es solo una presentacion."""
    texto = " ".join((valor or "").split())
    if not _nombre_inferido_verosimil_pdf(texto):
        return False
    palabras = texto.split()
    if not palabras:
        return False
    primera = _clave(palabras[0])
    if primera in PALABRAS_PRESENTACION_PDF:
        return False
    if len(texto) < 8 and not any(len(p) >= 6 for p in palabras):
        return False
    return True


def _texto_tiene_indicadores_precio_pdf(texto: str) -> bool:
    """El catalogo menciona moneda o una columna de precio en algun lado."""
    return (
        re.search(
            r"\$|\b(?:bs|bsf|precio|pvp|tarifa)\b", texto, re.IGNORECASE
        )
        is not None
    )


def _rechazar_catalogo_sin_precios_pdf(
    productos: list[dict[str, Any]], texto: str
) -> None:
    """Descarta catalogos promocionales que no traen ningun precio.

    Sin una senal de precio, las filas que encontro el lector estandar son
    medidas, modelos o capacidades tomadas como productos. Es preferible
    rechazar el archivo a cargar datos inventados.
    """
    if not productos or _texto_tiene_indicadores_precio_pdf(texto):
        return
    if _calidad_estandar_pdf(productos) >= 0.5:
        return
    raise CabeceraIngestaAusente(
        "El PDF no muestra precios; se descarta para no cargar datos que no "
        "son productos"
    )


def _calidad_estandar_pdf(productos: list[dict[str, Any]]) -> float:
    if not productos:
        return 0.0
    validos = sum(
        1
        for producto in productos
        if _nombre_estandar_plausible_pdf(producto.get("nombre", ""))
        and producto.get("precio") is not None
    )
    return validos / len(productos)


def _calidad_inferida_pdf(productos: list[dict[str, Any]]) -> float:
    if not productos:
        return 0.0
    validos = 0
    for producto in productos:
        codigo = producto.get("codigo", "")
        if not (
            _codigo_inferido_verosimil_pdf(codigo)
            or _codigo_tarjeta_verosimil_pdf(codigo)
            or codigo.upper().startswith("SN-")
        ):
            continue
        if not _nombre_inferido_verosimil_pdf(producto.get("nombre", "")):
            continue
        if producto.get("precio") is None:
            continue
        validos += 1
    return validos / len(productos)


def _aplicar_lector_inferido_pdf(
    contenido: bytes,
    texto: str,
    paginas: list[_PaginaPlana],
    productos: list[dict[str, Any]],
    errores: int,
    detalles: list[str],
) -> tuple[list[dict[str, Any]], int, list[str]]:
    """Sustituye el resultado estandar solo si el lector inferido es creible.

    El lector estandar sigue siendo la via principal. El inferido se usa
    cuando el formato delata columnas sin nombre (o el estandar produjo pocas
    fichas o nombres que en realidad son presentaciones/precios).
    """
    formatos = _detectar_formatos_inferidos_pdf(texto)
    if not formatos:
        _rechazar_catalogo_sin_precios_pdf(productos, texto)
        return productos, errores, detalles
    semilla = hashlib.sha1(contenido).hexdigest()[:8]
    inferidos, detalles_inferidos = _productos_inferidos_pdf(
        paginas, texto, semilla
    )
    if len(inferidos) < 5 or _calidad_inferida_pdf(inferidos) < 0.8:
        _rechazar_catalogo_sin_precios_pdf(productos, texto)
        return productos, errores, detalles
    calidad_estandar = _calidad_estandar_pdf(productos)
    cantidad_estandar = len(productos)
    # Las tarjetas etiquetadas (SKU:, Codigo:/Prc:, Descripcion/Ref.) se leen
    # dentro de su recuadro, asi que su resultado es mas fiable que el lector
    # generico: se prefiere siempre que no traiga menos productos.
    tarjetas_etiquetadas = any(
        formato.startswith("tarjetas_") for formato in formatos
    )
    usar_inferido = (
        not productos
        or len(inferidos) >= cantidad_estandar * 1.2
        or calidad_estandar < 0.5
        or (
            len(inferidos) >= cantidad_estandar * 0.95
            and calidad_estandar < 0.95
        )
        or (tarjetas_etiquetadas and len(inferidos) >= cantidad_estandar)
    )
    if not usar_inferido:
        _rechazar_catalogo_sin_precios_pdf(productos, texto)
        return productos, errores, detalles
    return inferidos, 0, [*detalles, *detalles_inferidos][:MAX_ERRORES_DETALLE]


def _unir_estrategias_pdf(
    resultados: Iterable[tuple[str, list[dict[str, Any]], int, list[str]]],
) -> tuple[list[dict[str, Any]], int, list[str]]:
    """Combina las estrategias de lectura de PDF sin perder paginas.

    Un catalogo puede mezclar tabla, columnas y fichas. Antes se devolvia la
    primera estrategia que encontraba algo, de modo que las paginas con otro
    formato se descartaban en silencio. Aqui se unen por codigo; se exige que
    el codigo tenga digitos para descartar cortes de nombre sin sentido.
    """
    fichas: dict[str, dict[str, Any]] = {}
    errores_maximos = 0
    detalles: list[str] = []
    conflictos: list[str] = []
    for _nombre, productos, errores, detalle in resultados:
        validos = [
            producto
            for producto in productos
            if any(caracter.isdigit() for caracter in producto.get("codigo", ""))
            # Una fila que no trae ni codigo ni nombre creible es ruido del
            # lector (precios o medidas tomados como columnas), no un
            # producto: se descarta antes de competir con las demas.
            and not (
                motivo_codigo_invalido(producto.get("codigo"))
                in {"precio", "formato", "medida"}
                and motivo_nombre_invalido(producto.get("nombre")) is not None
            )
        ]
        if not validos:
            continue
        # Un lector que falla mas filas de las que entiende esta leyendo mal la
        # pagina: se descarta para no sumar ruido ni marcar el archivo como
        # parcial. Otra estrategia cubre ese formato.
        if errores > len(validos):
            continue
        # Si la estrategia no aporta ningun codigo nuevo, es una lectura
        # alternativa de las mismas filas (por ejemplo, la tabla generica sobre
        # un PDF que ya se leyo por coordenadas). Sus errores no deben marcar
        # el archivo como parcial si otra estrategia ya obtuvo esos productos.
        # La excepcion es que traiga un nombre valido donde la otra lectura
        # guardo una presentacion o un precio: ahi si conviene comparar.
        codigos_estrategia = {producto["codigo"] for producto in validos}
        if fichas and not (codigos_estrategia - set(fichas)):
            mejora = any(
                producto["codigo"] in fichas
                and not nombre_valido_producto(
                    fichas[producto["codigo"]].get("nombre")
                )
                and nombre_valido_producto(producto.get("nombre"))
                for producto in validos
            )
            if not mejora:
                continue
        errores_maximos = max(errores_maximos, errores)
        for texto in detalle:
            if texto not in detalles:
                detalles.append(texto)
        for producto in validos:
            previo = fichas.get(producto["codigo"])
            if previo is None:
                fichas[producto["codigo"]] = producto
                continue
            actual = (
                nombre_valido_producto(producto.get("nombre")),
                sum(
                    bool(producto.get(campo))
                    for campo in ("nombre", "marca", "descripcion")
                ),
                len(producto.get("nombre") or ""),
            )
            anterior = (
                nombre_valido_producto(previo.get("nombre")),
                sum(
                    bool(previo.get(campo))
                    for campo in ("nombre", "marca", "descripcion")
                ),
                len(previo.get("nombre") or ""),
            )
            if actual > anterior:
                elegido, complemento = producto, previo
            else:
                elegido, complemento = previo, producto
            for campo in (
                "presentacion",
                "cantidad_disponible_proveedor",
                "politica_ventas",
                "descuento_oferta",
                "iva_oferta",
                "iva_incluido",
                "origen_ubicacion",
            ):
                if elegido.get(campo) is None and complemento.get(campo) is not None:
                    elegido[campo] = complemento[campo]
            fichas[producto["codigo"]] = elegido
            if (previo.get("nombre"), previo.get("precio")) != (
                producto.get("nombre"),
                producto.get("precio"),
            ):
                conflictos.append(producto["codigo"])
    if conflictos:
        detalles.append(
            f"{len(set(conflictos))} codigo(s) se leyeron con dos formatos "
            "distintos; se conservo la ficha mas completa de cada uno"
        )
    return list(fichas.values()), errores_maximos, detalles[:MAX_ERRORES_DETALLE]


def _texto_pdf_pymupdf(contenido: bytes) -> str:
    """Extrae texto plano del PDF con PyMuPDF (fitz), una sola apertura."""
    try:
        doc = pymupdf.open(stream=contenido, filetype="pdf")
    except Exception as exc:
        raise ErrorIngesta("No se pudo leer el PDF") from exc
    if len(doc) > MAX_PAGINAS_PDF:
        doc.close()
        raise ErrorIngesta(
            f"El PDF supera el maximo de {MAX_PAGINAS_PDF} paginas"
        )
    try:
        return "\n".join(
            (pagina.get_text("text") or "") for pagina in doc
        )
    finally:
        doc.close()


def _completar_paginas_pdf(
    productos: list[dict[str, Any]], paginas: list[_PaginaPlana]
) -> None:
    """Completa la pagina de las fichas leidas solo desde texto plano.

    Las estrategias que trabajan sobre el texto concatenado (``tabla`` y
    ``generica``) no conocen la pagina. Si la ficha cita un codigo, se busca su
    primera aparicion en el texto de cada pagina. No inventa datos: si el
    codigo no aparece en ninguna pagina, la ubicacion queda como estaba.
    """
    if not paginas:
        return
    for producto in productos:
        origen = producto.get("origen_ubicacion") or {}
        if origen.get("pagina"):
            continue
        codigo = str(producto.get("codigo") or "").strip()
        if not codigo:
            continue
        for numero, pagina in enumerate(paginas, start=1):
            if codigo in (pagina.texto or ""):
                producto["origen_ubicacion"] = {
                    **origen,
                    "pagina": numero,
                    "texto_ancla": codigo,
                }
                break


PATRON_CODIGO_TOTAL_TOOLS = re.compile(
    r"^(?=[A-Z0-9._/-]*[A-Z])(?=[A-Z0-9._/-]*\d)[A-Z0-9][A-Z0-9._/-]{5,}$",
    re.IGNORECASE,
)


def _es_catalogo_total_tools(texto: str) -> bool:
    """Detecta el formato de tarjetas en columnas de TOTAL TOOLS."""
    if not re.search(r"\bTOTAL\s+TOOLS\b", texto, re.IGNORECASE):
        return False
    cabeceras = sum(
        1
        for linea in texto.splitlines()
        if all(
            etiqueta in _clave(linea)
            for etiqueta in ("unit", "unimin", "unipack", "precio")
        )
    )
    return cabeceras >= 5


def _nombre_total_tools(
    lineas: list[tuple[float, list[dict[str, Any]]]],
    indice_codigo: int,
    x_codigo: float,
) -> str:
    """Obtiene el título más cercano al SKU, separando títulos contiguos."""
    y_codigo = lineas[indice_codigo][0]
    anteriores = [
        (top, palabras)
        for top, palabras in lineas[:indice_codigo]
        if 0 < y_codigo - top <= 35
    ]
    if not anteriores:
        return ""
    _top, palabras = max(anteriores, key=lambda renglon: renglon[0])

    grupos: list[list[dict[str, Any]]] = []
    grupo: list[dict[str, Any]] = []
    for palabra in palabras:
        if (
            grupo
            and float(palabra["x0"]) - float(grupo[-1].get("x1", grupo[-1]["x0"]))
            > 8
        ):
            grupos.append(grupo)
            grupo = []
        grupo.append(palabra)
    if grupo:
        grupos.append(grupo)
    if not grupos:
        return ""

    grupo_elegido = min(
        grupos,
        key=lambda actual: abs(
            (float(actual[0]["x0"]) + float(actual[-1].get("x1", actual[-1]["x0"])))
            / 2
            - x_codigo
        ),
    )
    return " ".join(str(palabra["text"]) for palabra in grupo_elegido).strip()


def _precio_total_tools(
    lineas: list[tuple[float, list[dict[str, Any]]]],
    *,
    y_codigo: float,
    y_siguiente_codigo: float,
    ancla_precio: float,
    x_minimo: float,
    x_maximo: float,
) -> Decimal | None:
    """Lee el importe de la columna de precio del mismo producto."""
    for top, palabras in lineas:
        if not y_codigo < top < y_siguiente_codigo:
            continue
        celda = [
            palabra
            for palabra in palabras
            if x_minimo <= float(palabra["x0"]) < x_maximo
            and abs(float(palabra["x0"]) - ancla_precio) <= 35
        ]
        for indice, palabra in enumerate(celda):
            texto = str(palabra["text"]).strip()
            coincidencia = re.fullmatch(r"\$\s*([\d.,]+)", texto)
            if coincidencia is None and texto == "$" and indice + 1 < len(celda):
                coincidencia = re.fullmatch(
                    r"([\d.,]+)", str(celda[indice + 1]["text"]).strip()
                )
            if coincidencia:
                try:
                    return _leer_precio(coincidencia.group(1))
                except ErrorIngesta:
                    return None
    return None


def _extraer_pdf_total_tools(
    paginas: list[_PaginaPlana],
) -> tuple[list[dict[str, Any]], int, list[str]]:
    """Asocia SKU, título y precio por columna en las tarjetas del catálogo."""
    productos: list[dict[str, Any]] = []
    errores: list[str] = []
    fichas_leidas = 0

    for numero_pagina, pagina in enumerate(paginas, start=1):
        lineas = _renglones_visuales_inferidos_pdf(pagina)
        anclas_precio = _agrupar_anclas_pdf(
            float(palabra["x0"])
            for _top, palabras in lineas
            if {"unit", "unimin", "unipack", "precio"}
            <= {_clave(palabra["text"]) for palabra in palabras}
            for palabra in palabras
            if _clave(palabra["text"]) == "precio"
        )
        if len(anclas_precio) < 2:
            continue

        cortes = [
            (izquierda + derecha) / 2
            for izquierda, derecha in zip(anclas_precio, anclas_precio[1:])
        ]
        candidatos: list[tuple[int, float, str, int, float, float]] = []
        for indice_linea, (top, palabras) in enumerate(lineas):
            for palabra in palabras:
                codigo = str(palabra["text"]).strip()
                if (
                    not PATRON_CODIGO_TOTAL_TOOLS.fullmatch(codigo)
                    or re.search(r"\.{2,}$", codigo)
                ):
                    continue
                x_codigo = float(palabra["x0"])
                columna = sum(x_codigo >= corte for corte in cortes)
                ancla = anclas_precio[columna]
                if abs(x_codigo - ancla) > 65:
                    continue
                x_minimo = float("-inf") if columna == 0 else cortes[columna - 1]
                x_maximo = (
                    float("inf") if columna == len(anclas_precio) - 1
                    else cortes[columna]
                )
                celda = [
                    token
                    for token in palabras
                    if x_minimo <= float(token["x0"]) < x_maximo
                ]
                if any(
                    token is not palabra
                    and _clave(token["text"]) not in {"cod", "codigo", "sku"}
                    for token in celda
                ):
                    continue
                candidatos.append(
                    (indice_linea, top, codigo, columna, ancla, x_codigo)
                )

        por_columna: dict[
            int, list[tuple[int, float, str, int, float, float]]
        ] = {}
        for candidato in candidatos:
            por_columna.setdefault(candidato[3], []).append(candidato)
        for candidatos_columna in por_columna.values():
            candidatos_columna.sort(key=lambda ficha: ficha[1])
            columna = candidatos_columna[0][3]
            x_minimo = float("-inf") if columna == 0 else cortes[columna - 1]
            x_maximo = (
                float("inf")
                if columna == len(anclas_precio) - 1
                else cortes[columna]
            )
            for indice, (
                indice_linea, top, codigo, _, ancla, x_codigo
            ) in enumerate(
                candidatos_columna
            ):
                fichas_leidas += 1
                if fichas_leidas > MAX_FILAS_ARCHIVO:
                    raise ErrorIngesta(
                        f"El archivo supera el maximo de {MAX_FILAS_ARCHIVO} filas"
                    )
                siguiente_top = (
                    candidatos_columna[indice + 1][1]
                    if indice + 1 < len(candidatos_columna)
                    else float("inf")
                )
                nombre = _nombre_total_tools(lineas, indice_linea, x_codigo)
                precio = _precio_total_tools(
                    lineas,
                    y_codigo=top,
                    y_siguiente_codigo=siguiente_top,
                    ancla_precio=ancla,
                    x_minimo=x_minimo,
                    x_maximo=x_maximo,
                )
                if not nombre or precio is None:
                    errores.append(
                        f"Pagina {numero_pagina}: la ficha {codigo} no tiene "
                        + ("nombre" if not nombre else "precio")
                    )
                    continue
                try:
                    productos.append(
                        _producto_desde_fila(
                            [codigo, nombre, precio],
                            {"codigo": 0, "nombre": 1, "precio": 2},
                            fichas_leidas,
                            origen={
                                "pagina": numero_pagina,
                                "texto_ancla": codigo,
                            },
                        )
                    )
                except ErrorIngesta as exc:
                    errores.append(str(exc))

    detalles = [
        "Se aplico el lector por columnas de SKU y precio de TOTAL TOOLS"
    ]
    detalles.extend(errores[:MAX_ERRORES_DETALLE])
    return productos, len(errores), detalles[:MAX_ERRORES_DETALLE]


def _extraer_pdf(contenido: bytes) -> tuple[list[dict[str, Any]], int, list[str]]:
    """Extrae productos de un PDF abriendolo UNA SOLA VEZ con PyMuPDF.

    Todas las estrategias reciben los datos pre-extraidos de cada pagina
    (texto, palabras y dibujos), eliminando las 5-7 aperturas del archivo
    que ocurrian con la implementacion anterior (pdfplumber + pypdf).
    """
    texto_completo, paginas = _cargar_pdf_en_paginas_planas(contenido)
    texto = texto_completo.strip()
    if not texto:
        raise ErrorIngesta("El PDF no contiene texto legible; no se admite OCR")

    if _es_catalogo_total_tools(texto):
        productos_total_tools, errores, detalles = _extraer_pdf_total_tools(paginas)
        if len(productos_total_tools) >= 5:
            _completar_paginas_pdf(productos_total_tools, paginas)
            iva_catalogo = _iva_del_catalogo_pdf(texto)
            if iva_catalogo is not None:
                for producto in productos_total_tools:
                    if producto.get("iva_incluido") is None:
                        producto["iva_incluido"] = iva_catalogo
            return productos_total_tools, errores, detalles

    resultados: list[tuple[str, list[dict[str, Any]], int, list[str]]] = []

    # Estrategias basadas en PdfReader (ahora sobre datos planos)
    try:
        resultados.append(("espacial", *_extraer_pdf_espacial(paginas)))
    except Exception as exc:
        logger.info("La estrategia espacial no aplica a este PDF: %s", exc)
    try:
        resultados.append(("fichas", *_extraer_pdf_fichas(paginas)))
    except Exception as exc:
        logger.info("La estrategia fichas no aplica a este PDF: %s", exc)

    # Estrategia tabla (solo texto, no necesita paginas)
    resultados.append(("tabla", *_extraer_pdf_tabla(texto)))

    # Estrategias condicionales sobre datos planos
    if _es_catalogo_de_cuadros(texto):
        try:
            resultados.append(("cuadros", *_extraer_pdf_cuadros(paginas)))
        except ErrorIngesta:
            raise
        except Exception as exc:
            logger.info("La estrategia cuadros no aplica a este PDF: %s", exc)

    if _es_catalogo_de_columnas(texto):
        try:
            resultados.append(("columnas", *_extraer_pdf_columnas(paginas)))
        except ErrorIngesta:
            raise
        except Exception as exc:
            logger.info("La estrategia columnas no aplica a este PDF: %s", exc)

    if _es_catalogo_de_etiquetas(texto):
        try:
            resultados.append(("etiquetas", *_extraer_pdf_etiquetas(paginas)))
        except ErrorIngesta:
            raise
        except Exception as exc:
            logger.info("La estrategia etiquetas no aplica a este PDF: %s", exc)

    if _es_catalogo_de_tabla_dolar(texto):
        try:
            resultados.append(("tabla_dolar", *_extraer_pdf_tabla_dolar(paginas)))
        except ErrorIngesta:
            raise
        except Exception as exc:
            logger.info("La estrategia tabla_dolar no aplica a este PDF: %s", exc)

    # Estrategia generica (filas de texto)
    filas = _filas_pdf(texto)
    for indice, fila in enumerate(filas):
        if fila and _clave(fila[0]) == "imagen":
            filas[indice] = fila[1:]
    for indice, fila in enumerate(filas):
        columnas = _mapear_cabecera(fila)
        if columnas is None:
            continue
        encabezados = len(fila)
        filas_normalizadas = [fila]
        for datos in filas[indice + 1 :]:
            if len(datos) > encabezados and encabezados == 3 and set(columnas) >= {
                "codigo", "nombre", "precio"
            }:
                datos = [datos[0], " ".join(datos[1:-1]), datos[-1]]
            filas_normalizadas.append(datos)
        try:
            resultados.append(("generica", *_extraer_filas(filas_normalizadas)))
        except (CabeceraIngestaAusente, ArchivoSinFilasValidas):
            pass
        break

    productos, errores, detalles = _unir_estrategias_pdf(resultados)
    productos, errores, detalles = _aplicar_lector_inferido_pdf(
        contenido, texto, paginas, productos, errores, detalles
    )
    _completar_paginas_pdf(productos, paginas)
    # El catalogo puede aclarar el IVA una sola vez para todos sus productos.
    iva_catalogo = _iva_del_catalogo_pdf(texto)
    if iva_catalogo is not None:
        for producto in productos:
            if producto.get("iva_incluido") is None:
                producto["iva_incluido"] = iva_catalogo
    if productos:
        return productos, errores, detalles
    raise CabeceraIngestaAusente(
            "No se encontro una tabla, fichas ni cuadros con codigo, descripcion y precio"
    )


def _extraer_txt(contenido: bytes) -> tuple[list[dict[str, Any]], int, list[str]]:
    try:
        texto = contenido.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ErrorIngesta("El archivo TXT debe estar codificado en UTF-8") from exc
    filas = _filas_delimitadas(texto)
    primera_linea = texto.partition("\n")[0]
    tiene_separador_no_ambiguo = bool(_separador(primera_linea))
    tiene_cabecera = any(_mapear_cabecera(fila) for fila in filas[:100])
    if not tiene_cabecera and not tiene_separador_no_ambiguo and "," in texto:
        raise ErrorIngesta(
            "El TXT posicional debe separar columnas con punto y coma, barra vertical o tabulador"
        )
    return _extraer_filas(filas, permitir_posicional=True)


def _nombre_seguro(nombre: str) -> str:
    nombre = nombre.replace("\\", "/").rsplit("/", 1)[-1]
    nombre = "".join(caracter for caracter in nombre if caracter.isprintable())
    nombre = nombre.strip()
    if not nombre or len(nombre) > 255:
        raise ErrorIngesta("El nombre del archivo esta vacio o supera 255 caracteres")
    return nombre


def nombre_proveedor_desde_archivo(nombre_archivo: str) -> str:
    """Deriva el proveedor del nombre base del archivo, sin su extension."""
    nombre = nombre_archivo.replace("\\", "/").rsplit("/", 1)[-1]
    punto = nombre.rfind(".")
    return nombre[:punto] if punto > 0 else nombre


def _directorio_cargas_seguro() -> Path:
    """Devuelve ``UPLOADS_DIR`` resuelto y fuera del directorio de estaticos."""
    directorio = get_settings().uploads_dir.resolve()
    estaticos = (Path(__file__).resolve().parents[1] / "static").resolve()
    if directorio == estaticos or estaticos in directorio.parents:
        raise RuntimeError("UPLOADS_DIR no puede estar dentro del directorio de estaticos")
    return directorio


def _ruta_json_por_token(token: str) -> Path:
    """Devuelve la ruta del JSON de productos pre-extraidos para un token."""
    directorio = _directorio_cargas_seguro()
    return directorio / f"{token}.productos.json"


def _escribir_productos_json(ruta: Path, productos: list[dict[str, Any]]) -> None:
    """Guarda la lista de productos extraidos en un archivo JSON."""
    directorio = ruta.parent
    directorio.mkdir(parents=True, exist_ok=True)
    try:
        descriptor = os.open(ruta, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as archivo:
            json.dump(productos, archivo, ensure_ascii=False, default=str)
    except OSError:
        ruta.unlink(missing_ok=True)
        raise


def _leer_productos_json(ruta: Path) -> list[dict[str, Any]]:
    """Lee la lista de productos guardada durante la previsualizacion."""
    with open(ruta, "r", encoding="utf-8") as archivo:
        return json.load(archivo)


def _ruta_original(nombre: str) -> tuple[Path, str]:
    directorio = _directorio_cargas_seguro()
    directorio.mkdir(parents=True, exist_ok=True)
    extension = Path(nombre).suffix.lower()
    nombre_archivo = f"{uuid.uuid4().hex}{extension}"
    ruta = directorio / nombre_archivo
    ruta_resuelta = ruta.resolve()
    if ruta_resuelta.parent != directorio:
        raise RuntimeError("La ruta configurada para cargas no es segura")
    return ruta, nombre_archivo


def _escribir_original(ruta: Path, contenido: bytes) -> None:
    try:
        descriptor = os.open(ruta, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "wb") as archivo:
            archivo.write(contenido)
    except OSError:
        ruta.unlink(missing_ok=True)
        raise


def _detalle(errores: list[str]) -> str | None:
    if not errores:
        return None
    detalle = "; ".join(errores[:MAX_ERRORES_DETALLE])
    return detalle[:MAX_DETALLE]


def _aviso_sin_descripcion(productos: Iterable[dict[str, Any]]) -> str | None:
    """Cuenta los productos que el proveedor no describio.

    No es un error de fila: el producto se guarda igual. Es un aviso de
    cobertura para que el operador sepa que esos articulos quedaran indexados
    con codigo, nombre, marca y categoria, y que la busqueda depende solo de
    esos campos.
    """
    total = sum(
        1
        for producto in productos
        if not _texto(producto.get("descripcion")).strip()
    )
    if not total:
        return None
    plural = "producto" if total == 1 else "productos"
    return (
        f"{total} {plural} sin descripcion en el archivo; se indexan con "
        "el nombre y los demas datos disponibles"
    )


def _consolidar_codigos(
    productos: Iterable[dict[str, Any]],
) -> tuple[list[dict[str, Any]], int, int, list[str]]:
    """Consolida SKU repetidos conservando siempre una ficha por codigo.

    Antes, un codigo repetido con datos distintos descartaba *todas* sus
    variantes: el producto desaparecia del catalogo y el asistente no podia
    responder sobre el. Ahora se conserva la ficha mas completa (a igualdad,
    la primera del documento) y el conflicto se informa para que el operador
    lo revise. Un codigo representa un producto: no se duplica en la base.
    """
    grupos: dict[str, list[dict[str, Any]]] = {}
    for producto in productos:
        grupos.setdefault(producto["codigo"], []).append(producto)

    unicos: list[dict[str, Any]] = []
    filas_duplicadas = 0
    filas_error = 0
    detalles: list[str] = []
    for codigo, grupo in grupos.items():
        if len(grupo) == 1:
            unicos.append(grupo[0])
            continue

        filas_duplicadas += len(grupo) - 1
        if all(producto == grupo[0] for producto in grupo[1:]):
            unicos.append(grupo[0])
            detalles.append(
                f"Codigo {codigo} repetido {len(grupo)} veces con los mismos datos; "
                "se guardara una sola ficha"
            )
            continue

        elegido = max(
            grupo,
            key=lambda producto: (
                sum(
                    bool(producto.get(campo))
                    for campo in ("nombre", "marca", "descripcion")
                ),
                len(producto.get("nombre") or ""),
            ),
        )
        # La ubicacion pertenece a la ficha elegida; si esta no la trae, se
        # conserva la de cualquier variante del grupo que si la tenga.
        if elegido.get("origen_ubicacion") is None:
            for producto in grupo:
                if producto.get("origen_ubicacion") is not None:
                    elegido["origen_ubicacion"] = producto["origen_ubicacion"]
                    break
        unicos.append(elegido)
        detalles.append(
            f"Codigo {codigo} aparece {len(grupo)} veces con datos diferentes; "
            f"se conservo \"{elegido['nombre'][:60]}\" y se descartaron "
            f"{len(grupo) - 1} variante(s). Revise el catalogo del proveedor"
        )

    return unicos, filas_duplicadas, filas_error, detalles


def _extraer(
    nombre: str,
    contenido: bytes,
    selecciones_precio: dict[int, int] | None = None,
    paginas_docx: int | None = None,
) -> tuple[list[dict[str, Any]], int, list[str]]:
    extension = Path(nombre).suffix.lower()
    if extension == ".xlsx":
        productos, filas_error, detalles = _extraer_xlsx(
            contenido, selecciones_precio
        )
    elif extension == ".docx":
        productos, filas_error, detalles = _extraer_docx(contenido, paginas_docx)
    else:
        extractores = {
            ".pdf": _extraer_pdf,
            ".txt": _extraer_txt,
        }
        productos, filas_error, detalles = extractores[extension](contenido)
    return _normalizar_nombres_extraidos(productos, filas_error, detalles)


def extraer_productos_con_ubicacion(
    nombre: str, contenido: bytes
) -> list[dict[str, Any]]:
    """Extrae los productos de un catalogo conservando su ubicacion.

    Reutiliza el lector determinista del ETL y no escribe nada. La usa el
    script de mantenimiento que rellena ``origen_ubicacion`` en catalogos
    cargados antes de la migracion 17_0.
    """
    nombre = _nombre_seguro(nombre)
    extension = Path(nombre).suffix.lower()
    if extension not in EXTENSIONES_PERMITIDAS:
        raise ErrorIngesta("Formato no permitido; use PDF, XLSX, DOCX o TXT")
    paginas_docx = None
    if extension == ".docx":
        paginas_docx = _contar_paginas_docx(contenido)
    productos, _filas_error, _detalles = _extraer(
        nombre, contenido, None, paginas_docx
    )
    return productos


def previsualizar_archivo(
    nombre: str,
    contenido: bytes,
    selecciones_precio: dict[int, int] | None = None,
    ruta_json: str | None = None,
) -> dict[str, Any]:
    """Analiza un catalogo sin persistirlo y devuelve una muestra verificable.

    Si ``ruta_json`` se proporciona, la lista completa de productos (ya
    consolidada) se escribe en ese archivo para que la ingesta posterior
    no tenga que re-extraer el catalogo.
    """
    t0 = time.perf_counter()
    try:
        nombre = _nombre_seguro(nombre)
    except ErrorIngesta as exc:
        raise ErrorIngesta(str(exc)) from exc
    extension = Path(nombre).suffix.lower()
    if extension not in EXTENSIONES_PERMITIDAS:
        raise ErrorIngesta("Formato no permitido; use PDF, XLSX, DOCX o TXT")
    if len(contenido) > MAX_ARCHIVO_BYTES:
        raise ErrorIngesta(f"El archivo supera el limite de {MAX_ARCHIVO_MB} MB")
    if not contenido:
        raise ErrorIngesta("El archivo esta vacio")
    paginas_docx = None
    if extension == ".docx":
        _validar_paquete(contenido)
        paginas_docx = _contar_paginas_docx(contenido)
        _validar_paginas_docx(paginas_docx)
    t1 = time.perf_counter()
    try:
        productos, filas_error, detalles = _extraer(
            nombre,
            contenido,
            selecciones_precio,
            paginas_docx,
        )
    except SeleccionPrecioRequerida as exc:
        t2 = time.perf_counter()
        logger.info(
            "FASE0 previsualizar nombre=%s tamano=%d validacion=%.3fs extraccion=%.3fs resultado=seleccion_pendiente",
            nombre, len(contenido), t1 - t0, t2 - t1,
        )
        return {
            "productos_detectados": 0,
            "filas_error": 0,
            "filas_duplicadas": 0,
            "muestra": [],
            "detalle": str(exc),
            "seleccion_pendiente": True,
            "opciones_precio": exc.opciones,
        }
    t2 = time.perf_counter()
    productos, filas_duplicadas, errores_duplicados, detalles_duplicados = (
        _consolidar_codigos(productos)
    )
    t3 = time.perf_counter()
    detalles = detalles_duplicados + detalles
    aviso_descripcion = _aviso_sin_descripcion(productos)
    if aviso_descripcion:
        detalles.append(aviso_descripcion)
    if ruta_json:
        try:
            _escribir_productos_json(Path(ruta_json), productos)
        except OSError as exc:
            logger.warning("No se pudo guardar JSON de previsualizacion %s: %s", ruta_json, exc)
    logger.info(
        "FASE0 previsualizar nombre=%s tamano=%d validacion=%.3fs extraccion=%.3fs consolidacion=%.3fs productos=%d",
        nombre, len(contenido), t1 - t0, t2 - t1, t3 - t2, len(productos),
    )
    return {
        "productos_detectados": len(productos),
        "filas_error": filas_error + errores_duplicados,
        "filas_duplicadas": filas_duplicadas,
        "muestra": productos[:20],
        "detalle": _detalle(detalles),
        "seleccion_pendiente": False,
        "opciones_precio": [],
    }


def extraer_catalogo_en_memoria(
    nombre: str,
    contenido: bytes,
    selecciones_precio: dict[int, int] | None = None,
) -> dict[str, Any]:
    """Extrae los productos de un archivo sin escribir en la base ni en disco.

    Es la verificacion del buscador local: sirve para comprobar que las
    librerias de Python (pypdf, pdfplumber, openpyxl y python-docx) leen bien
    el catalogo del proveedor antes de guardar nada. A diferencia de
    ``procesar_archivo`` no guarda el original en ``UPLOADS_DIR``, no crea el
    registro en ``archivos_subidos`` ni inserta productos u ofertas.

    Tampoco pagina los DOCX con LibreOffice: ese paso existe para rechazar
    documentos enormes antes de persistirlos, y aqui nada se persiste. El
    limite de filas por archivo si se sigue aplicando.
    """
    try:
        nombre = _nombre_seguro(nombre)
    except ErrorIngesta as exc:
        visible = str(nombre).replace("\\", "/").rsplit("/", 1)[-1]
        return _resultado_extraccion(
            visible[:255] or "archivo",
            Path(visible).suffix.lower().lstrip(".") or "desconocido",
            len(contenido),
            "rechazado",
            detalle=str(exc),
        )

    extension = Path(nombre).suffix.lower()
    tipo = extension.lstrip(".") or "desconocido"
    if extension not in EXTENSIONES_PERMITIDAS:
        return _resultado_extraccion(
            nombre,
            tipo,
            len(contenido),
            "rechazado",
            detalle="Formato no permitido; use PDF, XLSX, DOCX o TXT",
        )
    if len(contenido) > MAX_ARCHIVO_BYTES:
        return _resultado_extraccion(
            nombre,
            tipo,
            len(contenido),
            "rechazado",
            detalle=f"El archivo supera el limite de {MAX_ARCHIVO_MB} MB",
        )
    if not contenido:
        return _resultado_extraccion(
            nombre, tipo, 0, "error", detalle="El archivo esta vacio"
        )

    paginas_docx = None
    if extension == ".docx":
        try:
            _validar_paquete(contenido)
        except ErrorIngesta as exc:
            return _resultado_extraccion(
                nombre, tipo, len(contenido), "error", detalle=str(exc)
            )
        paginas_docx = 0

    try:
        productos, filas_error, errores = _extraer(
            nombre,
            contenido,
            selecciones_precio,
            paginas_docx,
        )
    except SeleccionPrecioRequerida as exc:
        return _resultado_extraccion(
            nombre,
            tipo,
            len(contenido),
            "pendiente",
            detalle=str(exc),
            seleccion_pendiente=True,
            opciones_precio=exc.opciones,
        )
    except ArchivoSinFilasValidas as exc:
        return _resultado_extraccion(
            nombre,
            tipo,
            len(contenido),
            "error",
            filas_error=exc.filas_error,
            detalle=str(exc),
            errores=[str(exc)],
        )
    except ErrorIngesta as exc:
        return _resultado_extraccion(
            nombre, tipo, len(contenido), "error", detalle=str(exc)
        )
    except (
        InvalidFileException,
        PackageNotFoundError,
        ParseError,
        PdfReadError,
        zipfile.BadZipFile,
        OSError,
        ValueError,
    ) as exc:
        logger.warning("No se pudo extraer archivo de prueba %s: %s", nombre, exc)
        return _resultado_extraccion(
            nombre,
            tipo,
            len(contenido),
            "error",
            detalle="El archivo esta danado o no tiene un formato valido",
        )

    productos, filas_duplicadas, errores_duplicados, detalles_duplicados = (
        _consolidar_codigos(productos)
    )
    filas_error += errores_duplicados
    errores = detalles_duplicados + errores
    aviso_descripcion = _aviso_sin_descripcion(productos)
    if aviso_descripcion:
        errores.append(aviso_descripcion)

    return _resultado_extraccion(
        nombre,
        tipo,
        len(contenido),
        "ok" if not filas_error else "parcial",
        productos=productos,
        filas_ok=len(productos),
        filas_error=filas_error,
        filas_duplicadas=filas_duplicadas,
        errores=errores,
    )


def _resultado_extraccion(
    nombre: str,
    tipo: str,
    tamano_bytes: int,
    estado: str,
    *,
    productos: Iterable[dict[str, Any]] = (),
    filas_ok: int = 0,
    filas_error: int = 0,
    filas_duplicadas: int = 0,
    detalle: str | None = None,
    errores: Iterable[str] = (),
    seleccion_pendiente: bool = False,
    opciones_precio: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Arma la respuesta de ``extraer_catalogo_en_memoria``.

    Los campos que el archivo no traia se dejan en ``None`` para que el JSON
    conserve siempre la misma forma y se pueda revisar columna por columna.
    """
    lista_errores = list(errores)
    return {
        "nombre": nombre,
        "tipo": tipo,
        "tamano_bytes": tamano_bytes,
        "estado": estado,
        "productos": [
            {campo: producto.get(campo) for campo in CAMPOS_PRODUCTO_EXTRAIBLE}
            for producto in productos
        ],
        "filas_ok": filas_ok,
        "filas_error": filas_error,
        "filas_duplicadas": filas_duplicadas,
        "detalle": _detalle(lista_errores) if lista_errores else detalle,
        "seleccion_pendiente": seleccion_pendiente,
        "opciones_precio": opciones_precio or [],
    }


def procesar_archivo(
    nombre: str,
    contenido: bytes,
    id_usuario: int,
    selecciones_precio: dict[int, int] | None = None,
    metadatos: dict[str, Any] | None = None,
    productos_pre_extraidos: list[dict[str, Any]] | None = None,
    id_archivo_existente: int | None = None,
) -> dict[str, Any]:
    """Procesa un archivo y devuelve un resultado aislado del resto del lote.

    Cuando ``productos_pre_extraidos`` se pasa (desde una previsualizacion
    guardada), se salta toda la fase de extraccion y consolidacion y se
    va directo a la insercion. En ese caso ``id_archivo_existente`` debe
    proporcionarse y ``contenido`` puede ser vacio.
    """
    t0 = time.perf_counter()

    # ── Rama productos pre-extraidos (ingesta diferida) ──────────────
    if productos_pre_extraidos is not None:
        assert id_archivo_existente is not None
        id_archivo = id_archivo_existente
        t_ahora = time.perf_counter()
        productos = productos_pre_extraidos
        filas_error = 0
        errores: list[str] = []
        logger.info(
            "FASE1 procesar_archivo pre-extraido id_archivo=%d productos=%d",
            id_archivo, len(productos),
        )
        return _insertar_y_verificar(
            id_archivo, "(pre-extraido)", productos, filas_error, errores,
            metadatos, t0, t_ahora, t_ahora, t_ahora,
        )

    try:
        nombre = _nombre_seguro(nombre)
    except ErrorIngesta as exc:
        nombre_visible = str(nombre).replace("\\", "/").rsplit("/", 1)[-1]
        return {
            "id_archivo": None,
            "nombre": nombre_visible[:255] or "archivo",
            "tipo": Path(nombre_visible).suffix.lower().lstrip(".") or "desconocido",
            "tamano_bytes": len(contenido),
            "estado": "rechazado",
            "filas_ok": 0,
            "filas_error": 0,
            "detalle": str(exc),
        }

    extension = Path(nombre).suffix.lower()
    tipo = extension.lstrip(".") or "desconocido"
    if extension not in EXTENSIONES_PERMITIDAS:
        return {
            "id_archivo": None,
            "nombre": nombre,
            "tipo": tipo,
            "tamano_bytes": len(contenido),
            "estado": "rechazado",
            "filas_ok": 0,
            "filas_error": 0,
            "detalle": "Formato no permitido; use PDF, XLSX, DOCX o TXT",
        }
    if len(contenido) > MAX_ARCHIVO_BYTES:
        return {
            "id_archivo": None,
            "nombre": nombre,
            "tipo": tipo,
            "tamano_bytes": len(contenido),
            "estado": "rechazado",
            "filas_ok": 0,
            "filas_error": 0,
            "detalle": f"El archivo supera el limite de {MAX_ARCHIVO_MB} MB",
        }

    paginas_docx = None
    error_paginas_docx = None
    if extension == ".docx" and contenido:
        try:
            _validar_paquete(contenido)
            paginas_docx = _contar_paginas_docx(contenido)
            _validar_paginas_docx(paginas_docx)
        except ErrorIngesta as exc:
            error_paginas_docx = exc

    digest = hashlib.sha256(contenido).hexdigest()
    ruta, ruta_relativa = _ruta_original(nombre)
    _escribir_original(ruta, contenido)
    t1 = time.perf_counter()
    try:
        archivo = inventario_model.crear_archivo(
            nombre=nombre,
            tipo=tipo,
            ruta=ruta_relativa,
            hash_sha256=digest,
            tamano_bytes=len(contenido),
            id_usuario=id_usuario,
            metadatos=metadatos,
        )
    except (ErrorPostgres, BaseDeDatosNoDisponible, OSError, ValueError):
        ruta.unlink(missing_ok=True)
        raise

    id_archivo = archivo["id_archivo"]
    if error_paginas_docx:
        resultado = inventario_model.actualizar_estado_archivo(
            id_archivo,
            estado="error",
            filas_error=1,
            detalle=str(error_paginas_docx)[:MAX_DETALLE],
        )
        return dict(resultado)

    inventario_model.actualizar_estado_archivo(id_archivo, estado="procesando")

    if not contenido:
        detalle = "El archivo esta vacio"
        resultado = inventario_model.actualizar_estado_archivo(
            id_archivo, estado="error", filas_error=1, detalle=detalle
        )
        return dict(resultado)

    t2 = time.perf_counter()
    try:
        productos, filas_error, errores = _extraer(
            nombre,
            contenido,
            selecciones_precio,
            paginas_docx,
        )
    except ArchivoSinFilasValidas as exc:
        t3 = time.perf_counter()
        logger.info(
            "FASE0 procesar nombre=%s tamano=%d setup=%.3fs extraccion=%.3fs resultado=sin_filas",
            nombre, len(contenido), t2 - t0, t3 - t2,
        )
        resultado = inventario_model.actualizar_estado_archivo(
            id_archivo,
            estado="error",
            filas_error=exc.filas_error,
            detalle=str(exc)[:MAX_DETALLE],
        )
        return dict(resultado)
    except ErrorIngesta as exc:
        t3 = time.perf_counter()
        logger.info(
            "FASE0 procesar nombre=%s tamano=%d setup=%.3fs extraccion=%.3fs resultado=error_ingesta",
            nombre, len(contenido), t2 - t0, t3 - t2,
        )
        resultado = inventario_model.actualizar_estado_archivo(
            id_archivo,
            estado="error",
            filas_error=1,
            detalle=str(exc)[:MAX_DETALLE],
        )
        return dict(resultado)
    except (
        InvalidFileException,
        PackageNotFoundError,
        ParseError,
        PdfReadError,
        zipfile.BadZipFile,
        OSError,
        ValueError,
    ) as exc:
        logger.warning("No se pudo procesar archivo de ingesta %s: %s", nombre, exc)
        t3 = time.perf_counter()
        logger.info(
            "FASE0 procesar nombre=%s tamano=%d setup=%.3fs extraccion=%.3fs resultado=error_formato",
            nombre, len(contenido), t2 - t0, t3 - t2,
        )
        resultado = inventario_model.actualizar_estado_archivo(
            id_archivo,
            estado="error",
            filas_error=1,
            detalle="El archivo esta danado o no tiene un formato valido",
        )
        return dict(resultado)

    t3 = time.perf_counter()
    if not productos:
        t3 = time.perf_counter()
        logger.info(
            "FASE0 procesar nombre=%s tamano=%d setup=%.3fs extraccion=%.3fs resultado=sin_productos",
            nombre, len(contenido), t2 - t0, t3 - t2,
        )
        resultado = inventario_model.actualizar_estado_archivo(
            id_archivo,
            estado="error",
            filas_error=1,
            detalle=(
                "El archivo no contiene productos verificables; revise las "
                "columnas o use la plantilla estandar"
            )[:MAX_DETALLE],
        )
        return dict(resultado)

    productos, _, errores_duplicados, detalles_duplicados = (
        _consolidar_codigos(productos)
    )
    t4 = time.perf_counter()
    filas_error += errores_duplicados
    errores = detalles_duplicados + errores
    aviso_descripcion = _aviso_sin_descripcion(productos)
    if aviso_descripcion:
        errores.append(aviso_descripcion)

    return _insertar_y_verificar(
        id_archivo, nombre, productos, filas_error, errores, metadatos,
        t0, t2, t3, t4,
    )


def _insertar_y_verificar(
    id_archivo: int,
    nombre: str,
    productos: list[dict[str, Any]],
    filas_error: int,
    errores: list[str],
    metadatos: dict[str, Any] | None,
    t0: float,
    t2: float,
    t3: float,
    t4: float,
) -> dict[str, Any]:
    """Inserta productos en DB, verifica el conteo y actualiza estado.

    Es la etapa comun entre el flujo normal (extraccion + consolidacion) y
    el flujo de ingesta diferida (productos pre-extraidos desde JSON).
    """
    t_nombre = nombre or "(pre-extraido)"
    t5 = time.perf_counter()
    try:
        filas_ok, ofertas_guardadas = inventario_model.insertar_catalogo_completo(
            id_archivo, productos, guardar_ofertas=bool(metadatos)
        )
        if metadatos:
            if ofertas_guardadas != len(productos):
                raise ValueError(
                    "No se guardaron todas las ofertas del catalogo del proveedor"
                )
    except (ErrorPostgres, BaseDeDatosNoDisponible):
        t6 = time.perf_counter()
        logger.info(
            "FASE1 insertar nombre=%s extraccion=%.3fs consolidacion=%.3fs insercion=%.3fs resultado=error_db",
            t_nombre, t3 - t2, t4 - t3, t6 - t5,
        )
        inventario_model.actualizar_estado_archivo(
            id_archivo,
            estado="error",
            filas_error=max(filas_error, 1),
            detalle="No se pudieron guardar los productos y ofertas del archivo",
        )
        raise
    except ValueError as exc:
        t6 = time.perf_counter()
        logger.info(
            "FASE1 insertar nombre=%s extraccion=%.3fs consolidacion=%.3fs insercion=%.3fs resultado=error_ofertas",
            t_nombre, t3 - t2, t4 - t3, t6 - t5,
        )
        inventario_model.actualizar_estado_archivo(
            id_archivo,
            estado="error",
            filas_error=max(filas_error, 1),
            detalle=str(exc)[:MAX_DETALLE],
        )
        raise

    t6 = time.perf_counter()
    guardados = inventario_model.contar_productos_de_archivo(id_archivo)
    t7 = time.perf_counter()
    if guardados != len(productos):
        logger.info(
            "FASE1 insertar nombre=%s extraccion=%.3fs consolidacion=%.3fs insercion=%.3fs verificacion=%.3fs resultado=conteo_erroneo esperados=%d guardados=%d",
            t_nombre, t3 - t2, t4 - t3, t6 - t5, t7 - t6,
            len(productos), guardados,
        )
        detalle = (
            f"Se leyeron {len(productos)} productos pero solo {guardados} "
            "quedaron guardados; el catalogo se marco con error para no "
            "trabajar con datos incompletos"
        )
        return dict(
            inventario_model.actualizar_estado_archivo(
                id_archivo,
                estado="error",
                filas_ok=guardados,
                filas_error=max(filas_error, len(productos) - guardados, 1),
                detalle=detalle[:MAX_DETALLE],
            )
        )

    filas_ok = guardados
    estado = "parcial" if filas_error else "ok"
    resultado = inventario_model.actualizar_estado_archivo(
        id_archivo,
        estado=estado,
        filas_ok=filas_ok,
        filas_error=filas_error,
        detalle=_detalle(errores),
    )
    logger.info(
        "FASE1 insertar nombre=%s tamano=%d extraccion=%.3fs consolidacion=%.3fs insercion=%.3fs verificacion=%.3fs total=%.3fs productos=%d estado=%s",
        t_nombre, len(productos), t3 - t2, t4 - t3, t6 - t5, t7 - t6,
        t7 - t0, len(productos), estado,
    )
    return dict(resultado)


def _eliminar_archivo_original(ruta_relativa: str | None) -> bool:
    """Quita el original del disco; el nombre nunca proviene del cliente.

    La ruta guardada en la base es un nombre generado con UUID. Se resuelve
    y se exige que siga siendo hijo directo de ``UPLOADS_DIR`` antes de
    borrar; cualquier otra ruta se ignora.
    """
    if not ruta_relativa or not ruta_relativa.strip():
        return False

    try:
        directorio = _directorio_cargas_seguro()
    except RuntimeError as exc:
        logger.warning("No se elimina el original: %s", exc)
        return False

    try:
        ruta = (directorio / ruta_relativa).resolve()
    except (OSError, ValueError):
        logger.warning("Ruta de original invalida: %r", ruta_relativa[:255])
        return False
    if ruta.parent != directorio:
        logger.warning(
            "Ruta de original fuera de %s; no se elimina: %r",
            directorio,
            ruta_relativa[:255],
        )
        return False

    try:
        ruta.unlink(missing_ok=True)
    except OSError as exc:
        logger.warning("No se pudo eliminar el original %s: %s", ruta.name, exc)
        return False
    return True


def eliminar_catalogo_completo(id_archivo: int) -> dict[str, Any] | None:
    """Retira un catalogo del sistema, haya sido procesado o no.

    Elimina en una transaccion los productos cargados por ese archivo y su
    registro en ``archivos_subidos``; despues borra el original del disco.
    Devuelve ``None`` cuando el catalogo no existe.
    """
    resultado_base = inventario_model.eliminar_catalogo(id_archivo)
    if resultado_base is None:
        return None

    ruta_original = resultado_base.pop("ruta_original")
    archivo_original_eliminado = _eliminar_archivo_original(ruta_original)
    return {
        "id_archivo": resultado_base["id_archivo"],
        "nombre": resultado_base["nombre"],
        "productos_eliminados": resultado_base["productos_eliminados"],
        "archivo_original_eliminado": archivo_original_eliminado,
    }


def eliminar_catalogos_completos(ids_archivos: list[int]) -> dict[str, Any]:
    """Elimina catalogos existentes del lote y reporta los IDs ausentes."""
    resultado_base = inventario_model.eliminar_catalogos(ids_archivos)
    eliminados = []
    for catalogo in resultado_base["catalogos"]:
        ruta_original = catalogo.pop("ruta_original")
        archivo_original_eliminado = _eliminar_archivo_original(ruta_original)
        eliminados.append(
            {
                **catalogo,
                "archivo_original_eliminado": archivo_original_eliminado,
            }
        )
    return {
        "eliminados": eliminados,
        "ids_no_encontrados": resultado_base["ids_no_encontrados"],
    }
