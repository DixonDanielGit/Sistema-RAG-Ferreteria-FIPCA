"""Persistencia del historial privado de busquedas por usuario."""

from __future__ import annotations

import unicodedata

from app.db.session import cursor_usuarios

LIMITE_HISTORIAL = 50
LONGITUD_MAXIMA_CONSULTA = 200


def _normalizar_consulta(consulta: str) -> tuple[str, str]:
    limpia = " ".join(consulta.split())
    if not limpia:
        raise ValueError("La busqueda no puede estar vacia")
    if len(limpia) > LONGITUD_MAXIMA_CONSULTA:
        raise ValueError("La busqueda supera el limite permitido")
    clave = unicodedata.normalize("NFC", limpia).casefold()
    return limpia, clave


def registrar(id_usuario: int, consulta: str) -> str:
    """Guarda el termino y conserva solo los 50 mas recientes por usuario."""
    limpia, clave = _normalizar_consulta(consulta)
    if id_usuario < 1:
        raise ValueError("El usuario debe ser valido")

    with cursor_usuarios() as cursor:
        cursor.execute(
            "SELECT pg_advisory_xact_lock(hashtext('historial_busquedas'), %s)",
            (id_usuario,),
        )
        cursor.execute(
            """
            INSERT INTO historial_busquedas
                (id_usuario, consulta, consulta_normalizada, consultada_en)
            VALUES (%s, %s, %s, clock_timestamp())
            ON CONFLICT (id_usuario, consulta_normalizada)
            DO UPDATE SET
                consulta = EXCLUDED.consulta,
                consultada_en = EXCLUDED.consultada_en
            """,
            (id_usuario, limpia, clave),
        )
        cursor.execute(
            """
            DELETE FROM historial_busquedas
             WHERE id_usuario = %s
               AND id_historial IN (
                   SELECT id_historial
                     FROM historial_busquedas
                    WHERE id_usuario = %s
                    ORDER BY consultada_en DESC, id_historial DESC
                    OFFSET %s
               )
            """,
            (id_usuario, id_usuario, LIMITE_HISTORIAL),
        )

    return limpia


def listar(id_usuario: int) -> list[str]:
    if id_usuario < 1:
        raise ValueError("El usuario debe ser valido")
    with cursor_usuarios(commit=False) as cursor:
        cursor.execute(
            """
            SELECT consulta
              FROM historial_busquedas
             WHERE id_usuario = %s
             ORDER BY consultada_en DESC, id_historial DESC
             LIMIT %s
            """,
            (id_usuario, LIMITE_HISTORIAL),
        )
        return [fila["consulta"] for fila in cursor.fetchall()]


def borrar(id_usuario: int) -> int:
    if id_usuario < 1:
        raise ValueError("El usuario debe ser valido")
    with cursor_usuarios() as cursor:
        cursor.execute(
            "SELECT pg_advisory_xact_lock(hashtext('historial_busquedas'), %s)",
            (id_usuario,),
        )
        cursor.execute(
            "DELETE FROM historial_busquedas WHERE id_usuario = %s",
            (id_usuario,),
        )
        return cursor.rowcount
