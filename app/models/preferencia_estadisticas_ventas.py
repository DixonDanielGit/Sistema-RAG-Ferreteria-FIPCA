"""Persistencia de preferencias del período inicial por cuenta."""

from __future__ import annotations

from datetime import date
from typing import Any

from app.db.session import cursor_usuarios


def _validar_usuario(id_usuario: int) -> None:
    if isinstance(id_usuario, bool) or not isinstance(id_usuario, int) or id_usuario < 1:
        raise ValueError("El usuario debe ser válido.")


def obtener(id_usuario: int) -> dict[str, Any]:
    _validar_usuario(id_usuario)
    with cursor_usuarios(commit=False) as cursor:
        cursor.execute(
            """
            SELECT periodo, fecha_desde AS desde, fecha_hasta AS hasta
              FROM preferencias_estadisticas_ventas
             WHERE id_usuario = %s
            """,
            (id_usuario,),
        )
        preferencia = cursor.fetchone()

    if preferencia is None:
        return {"periodo": "mes_actual", "desde": None, "hasta": None}
    return dict(preferencia)


def guardar(
    id_usuario: int,
    periodo: str,
    desde: date | None,
    hasta: date | None,
) -> dict[str, Any]:
    _validar_usuario(id_usuario)
    with cursor_usuarios() as cursor:
        cursor.execute(
            """
            INSERT INTO preferencias_estadisticas_ventas
                (id_usuario, periodo, fecha_desde, fecha_hasta)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (id_usuario) DO UPDATE SET
                periodo = EXCLUDED.periodo,
                fecha_desde = EXCLUDED.fecha_desde,
                fecha_hasta = EXCLUDED.fecha_hasta,
                actualizado_en = CURRENT_TIMESTAMP
            RETURNING periodo, fecha_desde AS desde, fecha_hasta AS hasta
            """,
            (id_usuario, periodo, desde, hasta),
        )
        preferencia = cursor.fetchone()
    return dict(preferencia)
