"""Pruebas unitarias de las alertas de seguridad (Fase 1)."""

from __future__ import annotations

from app.config import Settings
from app.services import alertas_service, email_service


def _config(**cambios) -> Settings:
    base = {
        "jwt_secret": "clave-de-prueba-con-mas-de-32-caracteres-1234",
        "database_url_rag": "postgresql://x/y",
        "database_url_usuarios": "postgresql://x/z",
        "alertas_seguridad": True,
        "alertas_destinatarios": ("seguridad@ferreteria.test",),
    }
    base.update(cambios)
    return Settings(**base)


def test_el_cuerpo_no_expone_secretos_y_describe_el_evento():
    cuerpo = alertas_service.construir_cuerpo(
        "cambio de rol de una cuenta",
        actor={"usuario": "admin", "rol": "admin"},
        objetivo={"usuario": "vendedor", "rol": "ventas"},
        ip="10.0.0.5",
    )

    assert "cambio de rol de una cuenta" in cuerpo
    assert "admin (admin)" in cuerpo
    assert "vendedor (ventas)" in cuerpo
    assert "10.0.0.5" in cuerpo
    assert "password" not in cuerpo.lower()
    assert "hash" not in cuerpo.lower()


def test_notificar_envia_a_los_destinatarios_configurados(monkeypatch):
    capturado: list[dict] = []

    def falso(**datos):
        capturado.append(datos)
        return email_service.ResultadoEnvio(enviado=True, modo="consola")

    monkeypatch.setattr(email_service, "enviar_alerta_seguridad", falso)

    alertas_service.notificar(
        "alta de una cuenta administradora",
        actor="sistema",
        objetivo="nueva.admin",
        ip="127.0.0.1",
        settings=_config(),
        sincrono=True,
    )

    assert len(capturado) == 1
    assert capturado[0]["destinatarios"] == ["seguridad@ferreteria.test"]
    assert "alta de una cuenta administradora" in capturado[0]["asunto"]


def test_notificar_se_puede_apagar(monkeypatch):
    capturado: list[dict] = []
    monkeypatch.setattr(
        email_service,
        "enviar_alerta_seguridad",
        lambda **datos: capturado.append(datos),
    )

    alertas_service.notificar(
        "cambio de contrasena",
        settings=_config(alertas_seguridad=False),
        sincrono=True,
    )

    assert capturado == []


def test_sin_destinatarios_configurados_usa_los_admins(monkeypatch):
    monkeypatch.setattr(
        alertas_service.usuario_model,
        "correos_admins_activos",
        lambda: ["admin1@ferreteria.test", "admin2@ferreteria.test"],
    )
    capturado: list[dict] = []

    def falso(**datos):
        capturado.append(datos)
        return email_service.ResultadoEnvio(enviado=True, modo="consola")

    monkeypatch.setattr(email_service, "enviar_alerta_seguridad", falso)

    alertas_service.notificar(
        "bloqueo de login",
        settings=_config(alertas_destinatarios=()),
        sincrono=True,
    )

    assert capturado[0]["destinatarios"] == [
        "admin1@ferreteria.test",
        "admin2@ferreteria.test",
    ]
