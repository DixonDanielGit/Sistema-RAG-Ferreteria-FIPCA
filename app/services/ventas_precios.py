"""Normalizacion de precios USD y utilidades compartidas de estadisticas de ventas."""

from __future__ import annotations

import math
from typing import Any


def numero(valor: Any, campo: str) -> float:
    """Convierte un valor numerico a float finito; lanza FuenteDBISAMNoDisponible si es invalido."""
    if valor is None or isinstance(valor, bool):
        from app.services import chat_dbisam

        raise chat_dbisam.FuenteDBISAMNoDisponible(
            f"El campo {campo} contiene un valor numérico inválido."
        )
    resultado = float(valor)
    if not math.isfinite(resultado):
        from app.services import chat_dbisam

        raise chat_dbisam.FuenteDBISAMNoDisponible(
            f"El campo {campo} contiene un valor numérico inválido."
        )
    return resultado


def numero_opcional(valor: Any, campo: str) -> float | None:
    if valor is None:
        return None
    return numero(valor, campo)


def normalizar_precios_usd(
    precio_final_bruto: float,
    precio_lista_bs_raw: Any,
    precio_lista_ext_raw: Any,
    factor_raw: Any,
) -> tuple[float, float | None, bool]:
    """Normaliza el precio unitario y el P01 a dólares estadounidenses."""
    factor = numero_opcional(factor_raw, "FTI_FACTORREFERENCIA")
    precio_lista_bs = numero_opcional(
        precio_lista_bs_raw, "FIC_P01PRECIOSINIMPUESTO"
    )
    precio_lista_ext = numero_opcional(
        precio_lista_ext_raw, "FIC_P01PRECIOTOTALEXT"
    )

    if precio_lista_ext is not None and precio_lista_ext > 0:
        precio_lista_usd: float | None = precio_lista_ext
    elif precio_lista_bs is not None and precio_lista_bs > 0:
        precio_lista_usd = (
            precio_lista_bs / factor
            if factor is not None and factor > 1
            else precio_lista_bs
        )
    else:
        precio_lista_usd = None

    if precio_final_bruto <= 0:
        return 0.0, precio_lista_usd, False

    if factor is not None and factor > 1:
        if (
            precio_lista_usd is not None
            and precio_final_bruto < precio_lista_usd * math.sqrt(factor)
        ):
            # Precio ingresado directamente en USD dentro del campo en Bs.
            precio_final_usd = precio_final_bruto
            precio_final_es_usd = True
        else:
            precio_final_usd = precio_final_bruto / factor
            precio_final_es_usd = False
    else:
        precio_final_usd = precio_final_bruto
        precio_final_es_usd = True
    return precio_final_usd, precio_lista_usd, precio_final_es_usd


def porcentajes_historicos_venta(
    precio_sin_descuento: float | None,
    precio_con_descuento: float | None,
    costo_actual_ext: float | None,
) -> tuple[float | None, float | None]:
    """Calcula descuento y recargo porcentuales con valores de la línea."""
    descuento = None
    if (
        precio_sin_descuento is not None
        and precio_sin_descuento > 0
        and precio_con_descuento is not None
    ):
        descuento = (
            (precio_sin_descuento - precio_con_descuento)
            / precio_sin_descuento
            * 100
        )

    recargo = None
    if (
        precio_sin_descuento is not None
        and costo_actual_ext is not None
        and costo_actual_ext > 0
    ):
        recargo = (
            (precio_sin_descuento - costo_actual_ext)
            / costo_actual_ext
            * 100
        )
    return descuento, recargo
