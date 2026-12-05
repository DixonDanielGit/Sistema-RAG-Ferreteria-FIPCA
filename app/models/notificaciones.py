"""Acceso a las notificaciones de seguridad por destinatario."""

from __future__ import annotations

from typing import Any

from psycopg2.extras import Json

from app.db.session import consultar_todos, consultar_uno, cursor_usuarios, ejecutar


def ids_admins_activos() -> list[int]:
    filas = consultar_todos(
        """
        SELECT u.id
          FROM usuarios u
          JOIN rol r ON r.id_rol = u.id_rol
         WHERE u.activo
           AND LOWER(r.nombre) = 'admin'
         ORDER BY u.id
        """
    )
    return [int(fila["id"]) for fila in filas]


def crear_para_destinatarios(
    destinatarios: list[int],
    *,
    tipo: str,
    titulo: str,
    resumen: str,
    detalle: dict[str, Any],
) -> list[dict[str, Any]]:
    if not destinatarios:
        return []

    filas: list[dict[str, Any]] = []
    with cursor_usuarios() as cur:
        for id_destinatario in destinatarios:
            cur.execute(
                """
                INSERT INTO notificaciones_seguridad
                    (id_destinatario, tipo, titulo, resumen, detalle)
                SELECT u.id, %s, %s, %s, %s
                  FROM usuarios u
                  JOIN rol r ON r.id_rol = u.id_rol
                 WHERE u.id = %s
                   AND u.activo
                   AND LOWER(r.nombre) = 'admin'
                RETURNING id_notificacion, id_destinatario, creada_en
                """,
                (tipo, titulo, resumen, Json(detalle), id_destinatario),
            )
            fila = cur.fetchone()
            if fila:
                filas.append(dict(fila))
    return filas


def listar(
    id_destinatario: int,
    *,
    limite: int = 10,
    solo_activas: bool = True,
) -> dict[str, Any]:
    limite = max(1, min(int(limite), 50))
    condicion_activa = (
        "AND completada_en IS NULL "
        "AND (pospuesta_hasta IS NULL OR pospuesta_hasta <= CURRENT_TIMESTAMP)"
        if solo_activas
        else ""
    )
    ejecutar(
        """
        DELETE FROM notificaciones_seguridad
         WHERE creada_en < CURRENT_TIMESTAMP - INTERVAL '180 days'
        """
    )
    notificaciones = consultar_todos(
        f"""
        SELECT id_notificacion, tipo, titulo, resumen, creada_en, leida_en
          FROM notificaciones_seguridad
         WHERE id_destinatario = %s
           AND creada_en >= CURRENT_TIMESTAMP - INTERVAL '180 days'
           {condicion_activa}
         ORDER BY creada_en DESC, id_notificacion DESC
         LIMIT %s
        """,
        (id_destinatario, limite),
    )
    conteo = consultar_uno(
        f"""
        SELECT COUNT(*) AS pendientes
          FROM notificaciones_seguridad
         WHERE id_destinatario = %s
           AND leida_en IS NULL
           AND creada_en >= CURRENT_TIMESTAMP - INTERVAL '180 days'
           {condicion_activa}
        """,
        (id_destinatario,),
    )
    return {
        "notificaciones": notificaciones,
        "pendientes": int(conteo["pendientes"]) if conteo else 0,
    }


def detalle(id_destinatario: int, id_notificacion: int) -> dict[str, Any] | None:
    return consultar_uno(
        """
        SELECT id_notificacion, tipo, titulo, resumen, detalle, creada_en, leida_en
          FROM notificaciones_seguridad
         WHERE id_notificacion = %s
           AND id_destinatario = %s
           AND creada_en >= CURRENT_TIMESTAMP - INTERVAL '180 days'
        """,
        (id_notificacion, id_destinatario),
    )


def marcar_leida(id_destinatario: int, id_notificacion: int) -> bool:
    fila = ejecutar(
        """
        UPDATE notificaciones_seguridad
           SET leida_en = COALESCE(leida_en, CURRENT_TIMESTAMP)
         WHERE id_notificacion = %s
           AND id_destinatario = %s
           AND creada_en >= CURRENT_TIMESTAMP - INTERVAL '180 days'
        RETURNING id_notificacion
        """,
        (id_notificacion, id_destinatario),
    )
    return fila is not None


def marcar_todas_leidas(
    id_destinatario: int,
    *,
    solo_activas: bool = False,
) -> int:
    condicion_activa = (
        "AND completada_en IS NULL "
        "AND (pospuesta_hasta IS NULL OR pospuesta_hasta <= CURRENT_TIMESTAMP)"
        if solo_activas
        else ""
    )
    with cursor_usuarios() as cur:
        cur.execute(
            f"""
            UPDATE notificaciones_seguridad
               SET leida_en = CURRENT_TIMESTAMP
             WHERE id_destinatario = %s
               AND leida_en IS NULL
               AND creada_en >= CURRENT_TIMESTAMP - INTERVAL '180 days'
               {condicion_activa}
            """,
            (id_destinatario,),
        )
        return cur.rowcount
