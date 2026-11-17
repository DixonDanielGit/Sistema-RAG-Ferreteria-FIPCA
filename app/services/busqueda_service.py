"""Expansión local de sinónimos del Buscador Comercial.

El catálogo de la ferretería usa nombres técnicos ("bombillo", "destornillador",
"cable") mientras el personal pide los productos con términos coloquiales
("foco", "desarmador", "alambre eléctrico"). Este módulo mantiene un mapa
explícito y pequeño de equivalencias y devuelve variantes de la consulta.

No participa ningún modelo de lenguaje ni servicio externo: es una tabla de
texto revisada por el equipo. Cada variante se envía a PostgreSQL como
parámetro, nunca se concatena en la sentencia SQL.
"""

from __future__ import annotations

import re
import unicodedata

# Término coloquial -> palabras que aparecen en los catálogos.
SINONIMOS: dict[str, tuple[str, ...]] = {
    "foco": ("bombillo", "lampara"),
    "bombillo": ("foco", "lampara"),
    "lampara": ("bombillo", "foco"),
    "desarmador": ("destornillador",),
    "destornillador": ("desarmador",),
    "alambre electrico": ("cable",),
    "tuberia": ("tubo", "tuberias"),
    "llave de paso": ("valvula", "llave"),
    "plomeria": ("tuberia", "tubo"),
    "tomacorriente": ("enchufe",),
}

# Una consulta con muchas variantes puede ampliar demasiado el resultado.
MAXIMO_VARIANTES = 4


def _sin_acentos(texto: str) -> str:
    """Pasa a minúsculas y quita las tildes para comparar términos."""
    descompuesto = unicodedata.normalize("NFD", texto)
    return "".join(
        caracter
        for caracter in descompuesto
        if unicodedata.category(caracter) != "Mn"
    ).lower()


def _patron_termino(termino: str) -> re.Pattern[str]:
    """Coincide con la palabra completa, sin confundirla con un fragmento."""
    return re.compile(rf"(?<!\w){re.escape(termino)}(?!\w)")


def expandir_consulta(
    consulta: str, maximo: int = MAXIMO_VARIANTES
) -> tuple[str, ...]:
    """Devuelve la consulta original y sus equivalencias locales.

    La primera variante es siempre el texto tal como lo escribió la persona.
    Las siguientes están normalizadas (sin tildes ni mayúsculas) porque el
    diccionario español de PostgreSQL también las normaliza.
    """
    original = " ".join(consulta.split())
    if not original or maximo <= 1:
        return (original,)

    base = _sin_acentos(original)
    variantes: list[str] = [original]
    for termino, equivalentes in SINONIMOS.items():
        if not _patron_termino(termino).search(base):
            continue
        for equivalente in equivalentes:
            variante = _patron_termino(termino).sub(equivalente, base, count=1)
            variante = " ".join(variante.split())
            if variante and variante not in variantes:
                variantes.append(variante)
            if len(variantes) >= maximo:
                return tuple(variantes)
    return tuple(variantes)
