"""Consultas y cambios de estado para las bandejas de notificaciones."""

from __future__ import annotations

from typing import Any, Literal

from app.db.session import cursor_usuarios

OrigenNotificacion = Literal["seguridad", "reposicion"]
VistaNotificaciones = Literal["bandeja", "pospuestas", "completadas"]
AccionNotificacion = Literal["leer", "completar", "posponer", "bandeja"]

_TABLAS: dict[str, tuple[str, str]] = {
    "seguridad": ("notificaciones_seguridad", "tipo"),
    "reposicion": ("notificaciones_reposicion", "'reposicion'"),
}
_CONDICIONES_VISTA = {
    "bandeja": (
        "completada_en IS NULL "
        "AND (pospuesta_hasta IS NULL OR pospuesta_hasta <= CURRENT_TIMESTAMP)"
    ),
    "pospuestas": (
        "completada_en IS NULL AND pospuesta_hasta > CURRENT_TIMESTAMP"
    ),
    "completadas": "completada_en IS NOT NULL",
}
_CAMBIOS = {
    "leer": (
        "leida_en = COALESCE(leida_en, CURRENT_TIMESTAMP)",
        "TRUE",
    ),
    "completar": (
        "completada_en = COALESCE(completada_en, CURRENT_TIMESTAMP), "
        "pospuesta_hasta = NULL",
        "completada_en IS NULL",
    ),
    "posponer": (
        "pospuesta_hasta = ("
        "((CURRENT_TIMESTAMP AT TIME ZONE 'America/Caracas')::date + 1)::timestamp "
        "AT TIME ZONE 'America/Caracas')",
        "completada_en IS NULL",
    ),
    "bandeja": (
        "completada_en = NULL, pospuesta_hasta = NULL",
        "TRUE",
    ),
}


def listar(
    id_destinatario: int,
    origen: OrigenNotificacion,
    vista: VistaNotificaciones,
    *,
    solo_no_leidas: bool,
    limite: int,
) -> list[dict[str, Any]]:
    tabla, expresion_tipo = _TABLAS[origen]
    expresion_detalle = (
        "detalle - 'productos_exportacion'"
        if origen == "reposicion"
        else "detalle"
    )
    condiciones = ["id_destinatario = %s", _CONDICIONES_VISTA[vista]]
    parametros: list[object] = [id_destinatario]
    if solo_no_leidas:
        condiciones.append("leida_en IS NULL")
    if origen == "seguridad":
        condiciones.append(
            "creada_en >= CURRENT_TIMESTAMP - INTERVAL '180 days'"
        )
    parametros.append(limite)
    sql = f"""
        SELECT '{origen}' AS origen, {expresion_tipo} AS tipo,
               id_notificacion, titulo, resumen,
               {expresion_detalle} AS detalle, creada_en, leida_en,
               completada_en, pospuesta_hasta
          FROM {tabla}
         WHERE {" AND ".join(condiciones)}
         ORDER BY creada_en DESC, id_notificacion DESC
         LIMIT %s
    """
    with cursor_usuarios(commit=False) as cur:
        cur.execute(sql, tuple(parametros))
        return [dict(fila) for fila in cur.fetchall()]


def contar(id_destinatario: int, origen: OrigenNotificacion) -> dict[str, int]:
    tabla, _ = _TABLAS[origen]
    condicion_antiguedad = (
        "AND creada_en >= CURRENT_TIMESTAMP - INTERVAL '180 days'"
        if origen == "seguridad"
        else ""
    )
    sql = f"""
        SELECT COUNT(*) FILTER (
                   WHERE completada_en IS NULL
                     AND (pospuesta_hasta IS NULL
                          OR pospuesta_hasta <= CURRENT_TIMESTAMP)
               ) AS bandeja,
               COUNT(*) FILTER (
                   WHERE completada_en IS NULL
                     AND pospuesta_hasta > CURRENT_TIMESTAMP
               ) AS pospuestas,
               COUNT(*) FILTER (
                   WHERE completada_en IS NOT NULL
               ) AS completadas
          FROM {tabla}
         WHERE id_destinatario = %s
           {condicion_antiguedad}
    """
    with cursor_usuarios(commit=False) as cur:
        cur.execute(sql, (id_destinatario,))
        fila = cur.fetchone()
    return {clave: int(fila[clave]) for clave in _CONDICIONES_VISTA}


def actualizar(
    id_destinatario: int,
    origen: OrigenNotificacion,
    ids: list[int],
    accion: AccionNotificacion,
) -> int:
    if not ids:
        return 0
    tabla, _ = _TABLAS[origen]
    asignacion, condicion = _CAMBIOS[accion]
    condicion_antiguedad = (
        "AND creada_en >= CURRENT_TIMESTAMP - INTERVAL '180 days'"
        if origen == "seguridad"
        else ""
    )
    sql = f"""
        UPDATE {tabla}
           SET {asignacion}
         WHERE id_destinatario = %s
           AND id_notificacion = ANY(%s)
           AND {condicion}
           {condicion_antiguedad}
    """
    with cursor_usuarios() as cur:
        cur.execute(sql, (id_destinatario, ids))
        return cur.rowcount
