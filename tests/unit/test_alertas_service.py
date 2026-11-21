"""Pruebas unitarias de las notificaciones de seguridad."""

from __future__ import annotations

from app.db.session import BaseDeDatosNoDisponible
from app.services import alertas_service, notificaciones_service


def test_notificar_persiste_alerta_sin_correo(monkeypatch):
    capturado: list[tuple[str, dict]] = []

    def falso(accion, **datos):
        capturado.append((accion, datos))
        return 1

    monkeypatch.setattr(
        alertas_service.notificaciones_service, "crear_para_admins", falso
    )

    alertas_service.notificar(
        "cambio de rol de una cuenta",
        actor={"usuario": "admin"},
        objetivo={"usuario": "ventas"},
        ip="10.0.0.5",
    )

    assert capturado == [
        (
            "cambio de rol de una cuenta",
            {
                "actor": {"usuario": "admin"},
                "objetivo": {"usuario": "ventas"},
                "ip": "10.0.0.5",
            },
        )
    ]


def test_notificacion_solo_guarda_detalles_permitidos_y_publica_ids(monkeypatch):
    insertados: list[dict] = []
    publicados: list[tuple[int, int]] = []
    monkeypatch.setattr(
        notificaciones_service.notificaciones_model,
        "ids_admins_activos",
        lambda: [7, 8],
    )

    def crear(destinatarios, **datos):
        insertados.append({"destinatarios": destinatarios, **datos})
        return [
            {"id_destinatario": 7, "id_notificacion": 101},
            {"id_destinatario": 8, "id_notificacion": 102},
        ]

    monkeypatch.setattr(
        notificaciones_service.notificaciones_model,
        "crear_para_destinatarios",
        crear,
    )
    monkeypatch.setattr(
        notificaciones_service.gestor_notificaciones,
        "publicar",
        lambda usuario, notificacion: publicados.append((usuario, notificacion)),
    )

    cantidad = notificaciones_service.crear_para_admins(
        "cambio de rol de una cuenta",
        actor={"usuario": "admin", "rol": "admin", "correo": "privado@example.test"},
        objetivo={"usuario": "ventas", "password": "no almacenar"},
        ip="10.0.0.5",
    )

    assert cantidad == 2
    assert insertados[0]["titulo"] == "Cambio de rol de una cuenta"
    assert insertados[0]["detalle"] == {
        "actor": {"usuario": "admin", "rol": "admin"},
        "cuenta_afectada": {"usuario": "ventas"},
        "ip": "10.0.0.5",
    }
    assert publicados == [(7, 101), (8, 102)]


def test_fallo_de_base_queda_registrado_sin_romper_la_operacion(
    monkeypatch, caplog
):
    def fallar(*args, **kwargs):
        raise BaseDeDatosNoDisponible("sin conexion")

    monkeypatch.setattr(
        alertas_service.notificaciones_service, "crear_para_admins", fallar
    )

    alertas_service.notificar("cambio de rol de una cuenta")

    assert "No se pudo guardar la alerta de seguridad" in caplog.text
