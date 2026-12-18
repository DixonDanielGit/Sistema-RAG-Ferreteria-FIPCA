"""Acceso a datos de la bitacora de auditoria (RF-05).

La tabla es inmutable por diseno: este modulo solo inserta y consulta.
Cualquier intento de modificar o borrar un registro falla en la base.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from psycopg2.extras import Json

from app.db.session import consultar_todos, ejecutar

_FILTRO_EVENTOS_VISIBLES = """
(
    b.accion ILIKE 'alta de %%'
    OR b.accion ILIKE 'crear rol%%'
    OR b.accion ILIKE 'rol %% creado %%'
    OR b.accion ILIKE 'rol %% actualizado %%'
    OR b.accion ILIKE 'rol %% eliminado%%'
    OR b.accion ILIKE 'actualizacion de %%'
    OR b.accion ILIKE 'eliminacion de %%'
    OR b.accion ILIKE 'ingesta de catalogo:%%'
    OR b.accion ILIKE 'ingesta diferida de catalogo:%%'
    OR b.accion ILIKE 'datos y rol de usuario %% actualizados%%'
    OR b.accion ILIKE 'contrasena actualizada%%'
    OR b.accion ILIKE 'contrasena restablecida%%'
    OR b.accion ILIKE 'contrasena temporal asignada%%'
    OR b.accion ILIKE 'imagen de usuario %% actualizada%%'
    OR b.accion ILIKE 'imagen de usuario %% eliminada%%'
    OR b.accion ILIKE 'imagen de perfil actualizada%%'
    OR b.accion ILIKE 'imagen de perfil eliminada%%'
    OR b.accion ILIKE 'perfil actualizado%%'
    OR b.accion ILIKE 'usuario %% activado'
    OR b.accion ILIKE 'usuario %% desactivado'
    OR b.accion ILIKE 'Se le preguntó al chatbot %%'
    OR b.accion ILIKE '%%sincronizacion DBISAM%%'
    OR b.accion ILIKE 'login exitoso%%'
    OR b.accion ILIKE 'cierre de todas las sesiones%%'
)
"""

_FILTRO_OCULTAR_EVENTOS_ADMINISTRATIVOS = """
(
    COALESCE(b.detalle ->> 'modo_administrativo', 'false') <> 'true'
    AND COALESCE(b.detalle ->> 'intencion', '')
        <> 'ventas_ayer_administrativa'
)
"""


def registrar(
    *,
    id_usuario: int | None,
    accion: str,
    ip: str | None = None,
    modulo: str | None = None,
    detalle: dict[str, Any] | None = None,
) -> None:
    """Anade un evento a la bitacora.

    ``id_usuario`` admite None para auditar intentos de login fallidos con
    usuarios inexistentes (ver init.sql). ``detalle`` se guarda como JSONB y
    debe llegar ya saneado por :mod:`app.core.logging`.
    """
    accion_limpia = (accion or "").strip()
    if not accion_limpia:
        raise ValueError("La accion auditada no puede estar vacia")

    ejecutar(
        """
        INSERT INTO bitacora (id_usuario, accion, ip, modulo, detalle)
        VALUES (%s, %s, %s, %s, %s)
        """,
        (
            id_usuario,
            accion_limpia[:1000],
            ip[:45] if ip else None,
            modulo[:50] if modulo else None,
            Json(detalle) if detalle is not None else None,
        ),
    )


def listar(
    *,
    desde: date | None = None,
    hasta: date | None = None,
    usuario: str | None = None,
    id_usuario: int | None = None,
    modulo: str | None = None,
    ip: str | None = None,
    limite: int = 100,
    solo_eventos_visibles: bool = False,
    incluir_eventos_administrativos: bool = False,
) -> list[dict[str, Any]]:
    """Consulta la bitacora con los filtros del visor de auditoria (RF-05.2)."""
    condiciones: list[str] = []
    parametros: list[Any] = []

    if not incluir_eventos_administrativos:
        condiciones.append(_FILTRO_OCULTAR_EVENTOS_ADMINISTRATIVOS)
    if solo_eventos_visibles:
        condiciones.append(_FILTRO_EVENTOS_VISIBLES)
    if desde:
        condiciones.append("b.fecha >= %s")
        parametros.append(desde)
    if hasta:
        condiciones.append("b.fecha <= %s")
        parametros.append(hasta)
    if usuario and usuario.strip():
        condiciones.append("u.usuario ILIKE %s")
        parametros.append(f"%{usuario.strip()}%")
    if id_usuario:
        condiciones.append("b.id_usuario = %s")
        parametros.append(id_usuario)
    if modulo:
        condiciones.append("b.modulo = %s")
        parametros.append(modulo)
    if ip:
        condiciones.append("b.ip = %s")
        parametros.append(ip)

    where = f"WHERE {' AND '.join(condiciones)}" if condiciones else ""
    limite = max(1, min(int(limite), 500))
    parametros.append(limite)

    return consultar_todos(
        f"""
        SELECT b.id_bitacora, b.id_usuario, b.fecha, b.hora,
               b.accion, b.ip, b.modulo, b.detalle,
               u.usuario AS nombre_usuario
        FROM bitacora b
        LEFT JOIN usuarios u ON u.id = b.id_usuario
        {where}
        ORDER BY b.id_bitacora DESC
        LIMIT %s
        """,
        parametros,
    )


def modulos(*, incluir_eventos_administrativos: bool = False) -> list[str]:
    """Modulos con eventos visibles, para el filtro del visor."""
    filtros = [_FILTRO_EVENTOS_VISIBLES]
    if not incluir_eventos_administrativos:
        filtros.append(_FILTRO_OCULTAR_EVENTOS_ADMINISTRATIVOS)
    filas = consultar_todos(
        f"""
        SELECT DISTINCT modulo
          FROM bitacora b
         WHERE modulo IS NOT NULL
           AND {' AND '.join(filtros)}
         ORDER BY modulo
        """
    )
    return [fila["modulo"] for fila in filas]


def ultimos(limite: int = 20) -> list[dict[str, Any]]:
    return listar(limite=limite)
