"""Alertas de seguridad por correo a las cuentas administradoras.

La bitacora ya registra los eventos; estas alertas hacen que alguien se entere
sin tener que revisar la pantalla de auditoria. Se envian a todos los admin
activos o a los correos configurados en ``ALERTAS_DESTINATARIOS``.

El envio real ocurre en un hilo aparte para no sumar la latencia del SMTP a la
peticion que origino el evento. Si no hay SMTP configurado, el contenido queda
en el log del proceso (modo consola).
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone
from typing import Any

from app.config import Settings, get_settings
from app.models import usuario as usuario_model
from app.services import email_service

logger = logging.getLogger("ferreteria.alertas")


def _describir_cuenta(cuenta: dict[str, Any] | str | None) -> str:
    if cuenta is None:
        return "no identificada"
    if isinstance(cuenta, str):
        return cuenta
    usuario = cuenta.get("usuario") or cuenta.get("id") or "cuenta"
    rol = cuenta.get("rol")
    return f"{usuario} ({rol})" if rol else str(usuario)


def construir_cuerpo(
    accion: str,
    *,
    actor: dict[str, Any] | str | None = None,
    objetivo: dict[str, Any] | str | None = None,
    ip: str | None = None,
) -> str:
    """Texto plano de la alerta, sin contrasenas, hashes ni tokens."""
    momento = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    return (
        "Se registro un evento sensible en el Sistema de Inventario de "
        "FERRE-INVERSIONES PEREZ C.A.\n\n"
        f"Evento: {accion}\n"
        f"Cuenta que actuo: {_describir_cuenta(actor)}\n"
        f"Cuenta afectada: {_describir_cuenta(objetivo)}\n"
        f"IP de origen: {ip or 'desconocida'}\n"
        f"Fecha: {momento}\n\n"
        "Revise la bitacora de auditoria para ver el detalle. Si usted no "
        "reconoce esta operacion, cambie su contrasena y cierre todas las "
        "sesiones de inmediato.\n\n"
        "Este es un mensaje automatico; no responda a este correo.\n"
    )


def _destinatarios(config: Settings) -> list[str]:
    if config.alertas_destinatarios:
        return list(dict.fromkeys(config.alertas_destinatarios))
    try:
        return usuario_model.correos_admins_activos()
    except Exception as exc:  # noqa: BLE001 - una alerta no debe romper la API
        logger.warning("No se pudieron obtener los correos de administradores: %s", exc)
        return []


def _enviar(
    destinatarios: list[str],
    asunto: str,
    cuerpo: str,
    config: Settings,
) -> None:
    try:
        email_service.enviar_alerta_seguridad(
            destinatarios=destinatarios,
            asunto=asunto,
            cuerpo=cuerpo,
            settings=config,
        )
    except Exception as exc:  # noqa: BLE001 - el hilo no debe propagar errores
        logger.error("Fallo al enviar alerta de seguridad: %s", exc)


def notificar(
    accion: str,
    *,
    actor: dict[str, Any] | str | None = None,
    objetivo: dict[str, Any] | str | None = None,
    ip: str | None = None,
    settings: Settings | None = None,
    sincrono: bool = False,
) -> None:
    """Envia una alerta a los administradores. Nunca lanza excepciones."""
    config = settings or get_settings()
    if not config.alertas_seguridad:
        return

    destinatarios = _destinatarios(config)
    if not destinatarios:
        logger.info("Alerta de seguridad sin destinatarios: %s", accion)
        return

    asunto = f"[{config.empresa}] Alerta de seguridad: {accion}"
    cuerpo = construir_cuerpo(accion, actor=actor, objetivo=objetivo, ip=ip)

    if sincrono:
        _enviar(destinatarios, asunto, cuerpo, config)
        return

    hilo = threading.Thread(
        target=_enviar,
        args=(destinatarios, asunto, cuerpo, config),
        name="alerta-seguridad",
        daemon=True,
    )
    hilo.start()
