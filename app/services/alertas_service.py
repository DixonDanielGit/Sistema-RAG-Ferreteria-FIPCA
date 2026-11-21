"""Registro de alertas de seguridad en la bandeja dentro de la aplicacion."""

from __future__ import annotations

import logging
from typing import Any

import psycopg2

from app.db.session import BaseDeDatosNoDisponible
from app.services import notificaciones_service

logger = logging.getLogger("ferreteria.alertas")


def notificar(
    accion: str,
    *,
    actor: dict[str, Any] | str | None = None,
    objetivo: dict[str, Any] | str | None = None,
    ip: str | None = None,
) -> None:
    """Persiste el evento para admins; los fallos quedan visibles en el log."""
    try:
        notificaciones_service.crear_para_admins(
            accion,
            actor=actor,
            objetivo=objetivo,
            ip=ip,
        )
    except (BaseDeDatosNoDisponible, psycopg2.Error):
        logger.exception("No se pudo guardar la alerta de seguridad: %s", accion)
