"""Estructuras de datos planas compartidas por los lectores PDF."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class PaginaPlana:
    texto: str = ""
    palabras: list[dict[str, Any]] = field(default_factory=list)
    rects: list[dict[str, Any]] = field(default_factory=list)
    lines: list[dict[str, Any]] = field(default_factory=list)
    dibujos: list[dict[str, Any]] = field(default_factory=list)
