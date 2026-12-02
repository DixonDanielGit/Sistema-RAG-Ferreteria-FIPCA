"""Persistencia del estado del tour global de bienvenida por cuenta."""

from __future__ import annotations

from typing import Any

from app.db.session import cursor_usuarios

# Subir esta version vuelve a mostrar el tour a todas las cuentas, incluso a
# quienes ya lo habian completado. El contenido vive en tour-steps.js.
TOUR_GLOBAL_VERSION = 1


def _validar_usuario(id_usuario: int) -> None:
    if isinstance(id_usuario, bool) or not isinstance(id_usuario, int) or id_usuario < 1:
        raise ValueError("El usuario debe ser válido.")


def _validar_version(version: int) -> None:
    if isinstance(version, bool) or not isinstance(version, int) or version < 0:
        raise ValueError("La versión del tour debe ser válida.")


def obtener(id_usuario: int) -> dict[str, Any]:
    """Devuelve el estado guardado o el estado inicial si no existe fila."""
    _validar_usuario(id_usuario)
    with cursor_usuarios(commit=False) as cursor:
        cursor.execute(
            """
            SELECT tour_global_visto_en AS visto_en,
                   tour_global_version AS version
              FROM preferencias_tour
             WHERE id_usuario = %s
            """,
            (id_usuario,),
        )
        estado = cursor.fetchone()

    if estado is None:
        return {"visto_en": None, "version": 0}
    return dict(estado)


def esta_pendiente(
    id_usuario: int,
    version: int = TOUR_GLOBAL_VERSION,
) -> bool:
    """True si la cuenta nunca lo completo o el contenido cambio de version."""
    _validar_version(version)
    estado = obtener(id_usuario)
    return estado["visto_en"] is None or int(estado["version"] or 0) < version


def marcar_visto(
    id_usuario: int,
    version: int = TOUR_GLOBAL_VERSION,
) -> dict[str, Any]:
    """Marca el tour como completado para la version indicada."""
    _validar_usuario(id_usuario)
    _validar_version(version)
    with cursor_usuarios() as cursor:
        cursor.execute(
            """
            INSERT INTO preferencias_tour
                (id_usuario, tour_global_visto_en, tour_global_version)
            VALUES (%s, CURRENT_TIMESTAMP, %s)
            ON CONFLICT (id_usuario) DO UPDATE SET
                tour_global_visto_en = CURRENT_TIMESTAMP,
                tour_global_version = EXCLUDED.tour_global_version,
                actualizado_en = CURRENT_TIMESTAMP
            RETURNING tour_global_visto_en AS visto_en,
                      tour_global_version AS version
            """,
            (id_usuario, version),
        )
        estado = cursor.fetchone()
    return dict(estado)


def reiniciar(id_usuario: int) -> dict[str, Any]:
    """Borra la marca para que el tour vuelva a mostrarse en el proximo inicio."""
    _validar_usuario(id_usuario)
    with cursor_usuarios() as cursor:
        cursor.execute(
            """
            INSERT INTO preferencias_tour
                (id_usuario, tour_global_visto_en, tour_global_version)
            VALUES (%s, NULL, 0)
            ON CONFLICT (id_usuario) DO UPDATE SET
                tour_global_visto_en = NULL,
                tour_global_version = 0,
                actualizado_en = CURRENT_TIMESTAMP
            RETURNING tour_global_visto_en AS visto_en,
                      tour_global_version AS version
            """,
            (id_usuario,),
        )
        estado = cursor.fetchone()
    return dict(estado)
