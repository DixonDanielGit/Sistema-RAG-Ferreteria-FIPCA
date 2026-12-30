"""Funciones puras de ventana temporal y marca de agua para el ETL DBISAM."""

from __future__ import annotations

import datetime as dt
from typing import Any, Iterable, Mapping


def calcular_ventana(
    marca_agua: dt.datetime | None,
    solape_dias: int,
    recuperacion_dias: int,
    ahora_local: dt.datetime,
) -> tuple[dt.datetime | None, dt.datetime | None]:
    """Calcula el rango ``(desde, hasta)`` para la carga incremental de ventas."""
    if marca_agua is None:
        return None, None
    dias = solape_dias
    if ahora_local - marca_agua > dt.timedelta(hours=24):
        dias = max(solape_dias, recuperacion_dias)
    return marca_agua - dt.timedelta(days=dias), None


def esta_atrasada(
    marca_agua: dt.datetime | None,
    ahora_local: dt.datetime,
    horas: int = 24,
) -> bool:
    """Indica si la marca de agua supera el umbral de atraso respecto a ``ahora_local``."""
    if marca_agua is None:
        return True
    return (ahora_local - marca_agua) > dt.timedelta(hours=horas)


def requiere_reconciliacion(
    ultima_reconciliacion: dt.datetime | None,
    ahora_utc: dt.datetime,
    horas_intervalo: int,
) -> bool:
    """Determina si corresponde ejecutar una reconciliacion completa."""
    if ultima_reconciliacion is None:
        return True
    return (ahora_utc - ultima_reconciliacion) >= dt.timedelta(hours=horas_intervalo)


def calcular_marca_agua(
    cabeceras: Iterable[Mapping[str, Any]],
    lineas: Iterable[Mapping[str, Any]],
) -> dt.datetime | None:
    """Calcula ``max(max(emitida_en), max(fecha_operacion))`` de las filas leidas."""
    marca: dt.datetime | None = None
    for cab in cabeceras:
        emitida_en = cab.get("emitida_en")
        if isinstance(emitida_en, dt.datetime):
            candidato = emitida_en
        else:
            fecha_emision = cab.get("fecha_emision")
            if isinstance(fecha_emision, dt.date):
                candidato = dt.datetime.combine(fecha_emision, dt.time.min)
            else:
                continue
        if marca is None or candidato > marca:
            marca = candidato

    for lin in lineas:
        fecha_op = lin.get("fecha_operacion")
        if isinstance(fecha_op, dt.datetime):
            candidato = fecha_op
        elif isinstance(fecha_op, dt.date):
            candidato = dt.datetime.combine(fecha_op, dt.time.min)
        else:
            continue
        if marca is None or candidato > marca:
            marca = candidato

    return marca


def _fecha_en_rango(
    valor: dt.datetime | dt.date | None,
    desde: dt.datetime | None,
    hasta: dt.datetime | None,
) -> bool:
    if valor is None:
        return False
    ts = valor if isinstance(valor, dt.datetime) else dt.datetime.combine(valor, dt.time.min)
    if desde is not None and ts < desde:
        return False
    if hasta is not None and ts > hasta:
        return False
    return True


def seleccionar_operaciones_ventana(
    cabeceras: list[dict[str, Any]],
    lineas: list[dict[str, Any]],
    desde: dt.datetime | None,
    hasta: dt.datetime | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Selecciona cabeceras y todas sus lineas cuando entran en la ventana."""
    if desde is None and hasta is None:
        return cabeceras, lineas

    ids_por_emision: set[tuple[int, int]] = set()
    for cab in cabeceras:
        ref = cab.get("emitida_en")
        if ref is None and cab.get("fecha_emision") is not None:
            ref = dt.datetime.combine(cab["fecha_emision"], dt.time.min)
        if _fecha_en_rango(ref, desde, hasta):
            ids_por_emision.add((cab["id_operacion"], cab["tipo"]))

    ids_por_fecha: set[tuple[int, int]] = set()
    for lin in lineas:
        if _fecha_en_rango(lin.get("fecha_operacion"), desde, hasta):
            ids_por_fecha.add((lin["id_operacion"], lin["tipo_operacion"]))

    ids = ids_por_emision | ids_por_fecha
    cabs_sel = [c for c in cabeceras if (c["id_operacion"], c["tipo"]) in ids]
    lins_sel = [l for l in lineas if (l["id_operacion"], l["tipo_operacion"]) in ids]
    return cabs_sel, lins_sel
