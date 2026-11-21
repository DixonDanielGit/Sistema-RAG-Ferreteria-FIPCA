"""Normalizacion y validacion de valores de catalogo."""

from __future__ import annotations

import re
import unicodedata
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

from app.services.etl.errors import ErrorIngesta


TABLA_TILDES = str.maketrans(
    "áéíóúüñÁÉÍÓÚÜÑ",
    "aeiouunAEIOUUN",
)


def texto(valor: Any) -> str:
    if valor is None:
        return ""
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    return str(valor).strip()


def normalizar_texto(valor: Any) -> str:
    valor_texto = texto(valor)
    if any(
        ord(caracter) < 32 and caracter not in "\t\r\n"
        for caracter in valor_texto
    ):
        raise ErrorIngesta("El texto contiene caracteres de control")
    return " ".join(valor_texto.split())


def sin_tildes(valor: str) -> str:
    return valor.translate(TABLA_TILDES)


def clave(valor: Any) -> str:
    texto_normalizado = unicodedata.normalize(
        "NFKD",
        texto(valor).casefold(),
    )
    sin_tildes = "".join(
        caracter
        for caracter in texto_normalizado
        if not unicodedata.combining(caracter)
    )
    return re.sub(r"[^a-z0-9]+", "", sin_tildes)


def leer_precio(valor: Any, *, campo: str = "precio") -> Decimal:
    if isinstance(valor, bool):
        raise ErrorIngesta(f"{campo.capitalize()} invalido")
    if isinstance(valor, (int, float, Decimal)):
        valor_texto = str(valor)
    else:
        valor_texto = texto(valor)
    if "(" in valor_texto or ")" in valor_texto:
        raise ErrorIngesta(
            f"{campo.capitalize()} no puede usar notacion negativa"
        )
    valor_texto = re.sub(
        r"(?i)(?:US\$|USD|VES|BS(?:\.F)?\.?)",
        "",
        valor_texto,
    )
    valor_texto = valor_texto.replace("$", "").replace(" ", "").replace(
        "\u00a0",
        "",
    )
    if re.search(r"[^0-9,.\-]", valor_texto):
        raise ErrorIngesta(f"{campo.capitalize()} invalido")
    valor_texto = re.sub(r"[^0-9,.\-]", "", valor_texto)
    if not valor_texto or valor_texto.startswith("-") or "-" in valor_texto:
        raise ErrorIngesta(f"{campo.capitalize()} vacio o negativo")

    coma = valor_texto.rfind(",")
    punto = valor_texto.rfind(".")
    if coma >= 0 and punto >= 0:
        decimal_sep = "," if coma > punto else "."
        millares = "." if decimal_sep == "," else ","
        valor_texto = (
            valor_texto.replace(millares, "").replace(decimal_sep, ".")
        )
    elif coma >= 0 or punto >= 0:
        separador = "," if coma >= 0 else "."
        partes = valor_texto.split(separador)
        if len(partes) > 2:
            if all(len(parte) == 3 for parte in partes[1:]):
                valor_texto = "".join(partes)
            else:
                raise ErrorIngesta(
                    f"{campo.capitalize()} tiene separadores invalidos"
                )
        elif len(partes) == 2 and len(partes[1]) == 3 and partes[0]:
            valor_texto = "".join(partes)
        else:
            valor_texto = ".".join(partes)

    try:
        numero = Decimal(valor_texto).quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP,
        )
    except (InvalidOperation, ValueError) as exc:
        raise ErrorIngesta(f"{campo.capitalize()} invalido") from exc
    if (
        not numero.is_finite()
        or numero < 0
        or numero > Decimal("99999999.99")
    ):
        raise ErrorIngesta(
            f"{campo.capitalize()} fuera del rango permitido"
        )
    return numero
