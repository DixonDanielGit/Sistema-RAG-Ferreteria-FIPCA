"""Creacion y distribucion de notificaciones de seguridad."""

from __future__ import annotations

from typing import Any

from app.models import notificaciones as notificaciones_model
from app.services.notificaciones_realtime import gestor_notificaciones

_TITULOS = (
    ("bloqueo de login", "Intentos de acceso bloqueados"),
    ("alta de una cuenta administradora", "Nueva cuenta administradora"),
    ("cambio de contrasena", "Cambio de contraseña"),
    ("cambio de correo", "Cambio de correo de una cuenta"),
    ("cambio de rol", "Cambio de rol de una cuenta"),
    ("desactivacion de una cuenta", "Cuenta desactivada"),
    ("restablecimiento de contrasena", "Restablecimiento de contraseña"),
    ("cierre de todas las sesiones", "Cierre de sesiones"),
)


def _resumir_cuenta(cuenta: dict[str, Any] | str | None) -> dict[str, str] | None:
    if cuenta is None:
        return None
    if isinstance(cuenta, str):
        return {"usuario": cuenta[:80]}

    usuario = str(cuenta.get("usuario") or cuenta.get("id") or "cuenta")[:80]
    resumen = {"usuario": usuario}
    rol = cuenta.get("rol")
    if rol:
        resumen["rol"] = str(rol)[:50]
    return resumen


def _tipo(accion: str) -> str:
    accion = accion.lower()
    if "login" in accion:
        return "acceso"
    if "contrasena" in accion:
        return "credenciales"
    if "sesiones" in accion:
        return "sesiones"
    return "cuenta"


def crear_para_admins(
    accion: str,
    *,
    actor: dict[str, Any] | str | None = None,
    objetivo: dict[str, Any] | str | None = None,
    ip: str | None = None,
) -> int:
    """Guarda el evento para admins activos y publica sus IDs conectados."""
    titulo = next(
        (titulo for clave, titulo in _TITULOS if clave in accion.lower()),
        "Alerta de seguridad",
    )
    detalle = {
        "actor": _resumir_cuenta(actor),
        "cuenta_afectada": _resumir_cuenta(objetivo),
        "ip": ip[:45] if ip else None,
    }
    filas = notificaciones_model.crear_para_destinatarios(
        notificaciones_model.ids_admins_activos(),
        tipo=_tipo(accion),
        titulo=titulo,
        resumen=accion[:500],
        detalle=detalle,
    )
    for fila in filas:
        gestor_notificaciones.publicar(
            int(fila["id_destinatario"]), int(fila["id_notificacion"])
        )
    return len(filas)
