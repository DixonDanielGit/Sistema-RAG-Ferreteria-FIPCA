"""Combina los avisos persistidos de seguridad y reposición."""

from __future__ import annotations

from typing import Any

from app.models import centro_notificaciones as notificaciones_model
from app.models.centro_notificaciones import (
    AccionNotificacion,
    OrigenNotificacion,
    VistaNotificaciones,
)
from app.schemas.centro_notificaciones_schema import ReferenciaNotificacion


def listar(
    id_destinatario: int,
    vista: VistaNotificaciones,
    *,
    motivo: OrigenNotificacion | None,
    solo_no_leidas: bool,
    limite: int,
    desplazamiento: int,
) -> dict[str, Any]:
    origenes: tuple[OrigenNotificacion, ...] = (
        (motivo,) if motivo else ("seguridad", "reposicion")
    )
    cantidad_necesaria = desplazamiento + limite + 1
    filas: list[dict[str, Any]] = []
    for origen in origenes:
        filas.extend(
            notificaciones_model.listar(
                id_destinatario,
                origen,
                vista,
                solo_no_leidas=solo_no_leidas,
                limite=cantidad_necesaria,
            )
        )

    filas.sort(
        key=lambda fila: (
            fila["creada_en"],
            fila["origen"],
            fila["id_notificacion"],
        ),
        reverse=True,
    )
    pagina = filas[desplazamiento : desplazamiento + limite]
    hay_mas = len(filas) > desplazamiento + limite
    totales_por_origen = {
        origen: notificaciones_model.contar(id_destinatario, origen)
        for origen in ("seguridad", "reposicion")
    }
    totales = {
        estado: sum(conteos[estado] for conteos in totales_por_origen.values())
        for estado in ("bandeja", "pospuestas", "completadas")
    }
    siguiente = desplazamiento + len(pagina)
    return {
        "notificaciones": pagina,
        "totales": totales,
        "siguiente_desplazamiento": (
            siguiente if hay_mas and siguiente <= 5000 else None
        ),
    }


def actualizar(
    id_destinatario: int,
    referencias: list[ReferenciaNotificacion],
    accion: AccionNotificacion,
) -> int:
    agrupadas: dict[OrigenNotificacion, list[int]] = {
        "seguridad": [],
        "reposicion": [],
    }
    for referencia in referencias:
        agrupadas[referencia.origen].append(referencia.id_notificacion)
    return sum(
        notificaciones_model.actualizar(
            id_destinatario, origen, ids, accion
        )
        for origen, ids in agrupadas.items()
    )
