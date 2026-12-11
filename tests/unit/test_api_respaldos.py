"""Autorizacion y respuestas del control de respaldos."""

from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import deps
from app.api.v1 import auth, respaldos


def _cliente(usuario):
    aplicacion = FastAPI()
    aplicacion.include_router(respaldos.router, prefix="/api/v1")
    aplicacion.dependency_overrides[deps.usuario_actual] = lambda: usuario
    return TestClient(aplicacion)


def _preparar_password_valido(monkeypatch):
    monkeypatch.setattr(
        auth.usuario_model, "buscar_hash_password", lambda _id_usuario: "hash"
    )
    monkeypatch.setattr(
        auth,
        "verify_password",
        lambda password, _hash: password == "ClaveSegura123",
    )
    monkeypatch.setattr(auth, "registrar_evento", lambda *args, **kwargs: None)


def test_control_de_respaldos_exige_administrador():
    cliente = _cliente({"id": 2, "rol": "ventas", "permisos": []})

    assert cliente.get("/api/v1/respaldos").status_code == 403
    assert cliente.post("/api/v1/respaldos").status_code == 403
    assert cliente.post("/api/v1/respaldos/restaurar").status_code == 403


def test_respaldo_manual_y_restauracion_exigen_password_actual(monkeypatch):
    cliente = _cliente({"id": 1, "rol": "admin", "permisos": []})
    monkeypatch.setattr(
        auth.usuario_model, "buscar_hash_password", lambda _id_usuario: "hash"
    )
    monkeypatch.setattr(auth, "verify_password", lambda *_args: False)
    monkeypatch.setattr(auth, "registrar_evento", lambda *args, **kwargs: None)

    for ruta in ("/api/v1/respaldos", "/api/v1/respaldos/restaurar"):
        assert cliente.post(ruta).status_code == 403
        respuesta = cliente.post(
            ruta,
            json={"password_confirmacion": "ClaveIncorrecta123"},
        )
        assert respuesta.status_code == 403


def test_estado_indica_cuando_no_hay_carpeta_montada(monkeypatch):
    monkeypatch.setattr(
        respaldos,
        "get_settings",
        lambda: SimpleNamespace(backup_dir=None),
    )
    cliente = _cliente({"id": 1, "rol": "admin", "permisos": []})

    respuesta = cliente.get("/api/v1/respaldos")

    assert respuesta.status_code == 200
    assert respuesta.json()["configurado"] is False
    assert "BACKUP_HOST_PATH" in respuesta.json()["mensaje"]


def test_respaldo_manual_requiere_worker_disponible(monkeypatch):
    _preparar_password_valido(monkeypatch)
    cliente = _cliente({"id": 1, "rol": "admin", "permisos": []})
    monkeypatch.setattr(
        respaldos.respaldo_service,
        "estado_general",
        lambda: {"worker_disponible": False},
    )

    respuesta = cliente.post(
        "/api/v1/respaldos",
        json={"password_confirmacion": "ClaveSegura123"},
    )

    assert respuesta.status_code == 503
    assert "no esta disponible" in respuesta.json()["detail"]


def test_administrador_puede_encolar_respaldo_manual(monkeypatch):
    _preparar_password_valido(monkeypatch)
    cliente = _cliente({"id": 1, "rol": "admin", "permisos": []})
    trabajo = {"id": "a" * 32, "estado": "pendiente"}
    monkeypatch.setattr(
        respaldos.respaldo_service,
        "estado_general",
        lambda: {"worker_disponible": True},
    )
    monkeypatch.setattr(
        respaldos.respaldo_service,
        "crear_trabajo_manual",
        lambda usuario_id: trabajo,
    )
    monkeypatch.setattr(respaldos, "registrar_evento", lambda *args, **kwargs: None)

    respuesta = cliente.post(
        "/api/v1/respaldos",
        json={"password_confirmacion": "ClaveSegura123"},
    )

    assert respuesta.status_code == 202
    assert respuesta.json()["trabajo"] == trabajo


def test_restauracion_requiere_un_respaldo_y_worker_disponibles(monkeypatch):
    _preparar_password_valido(monkeypatch)
    cliente = _cliente({"id": 1, "rol": "admin", "permisos": []})
    monkeypatch.setattr(
        respaldos.respaldo_service,
        "estado_general",
        lambda: {"worker_disponible": False, "ultimo_archivo": None},
    )

    respuesta = cliente.post(
        "/api/v1/respaldos/restaurar",
        json={"password_confirmacion": "ClaveSegura123"},
    )

    assert respuesta.status_code == 503


def test_restauracion_informa_si_no_hay_archivo_disponible(monkeypatch):
    _preparar_password_valido(monkeypatch)
    cliente = _cliente({"id": 1, "rol": "admin", "permisos": []})
    monkeypatch.setattr(
        respaldos.respaldo_service,
        "estado_general",
        lambda: {"worker_disponible": True, "ultimo_archivo": None},
    )

    respuesta = cliente.post(
        "/api/v1/respaldos/restaurar",
        json={"password_confirmacion": "ClaveSegura123"},
    )

    assert respuesta.status_code == 409
    assert "no hay un respaldo disponible" in respuesta.json()["detail"]


def test_administrador_puede_encolar_restauracion_del_ultimo_respaldo(monkeypatch):
    _preparar_password_valido(monkeypatch)
    cliente = _cliente({"id": 1, "rol": "admin", "permisos": []})
    nombre = "ferreteria-respaldo-20261125-135616-aaaaaaaa.tar.gz"
    trabajo = {"id": "b" * 32, "tipo": "restauracion", "archivo": nombre}
    monkeypatch.setattr(
        respaldos.respaldo_service,
        "estado_general",
        lambda: {
            "worker_disponible": True,
            "ultimo_archivo": {"nombre": nombre},
        },
    )
    monkeypatch.setattr(respaldos.respaldo_service, "listar_trabajos", lambda: [])
    monkeypatch.setattr(
        respaldos.respaldo_service,
        "crear_trabajo_restauracion",
        lambda usuario_id, archivo: trabajo,
    )
    monkeypatch.setattr(respaldos, "registrar_evento", lambda *args, **kwargs: None)

    respuesta = cliente.post(
        "/api/v1/respaldos/restaurar",
        json={"password_confirmacion": "ClaveSegura123"},
    )

    assert respuesta.status_code == 202
    assert respuesta.json()["trabajo"] == trabajo


def test_restauracion_rechaza_si_hay_otro_trabajo_activo(monkeypatch):
    _preparar_password_valido(monkeypatch)
    cliente = _cliente({"id": 1, "rol": "admin", "permisos": []})
    monkeypatch.setattr(
        respaldos.respaldo_service,
        "estado_general",
        lambda: {
            "worker_disponible": True,
            "ultimo_archivo": {"nombre": "ferreteria-respaldo-20261125-135616-aaaaaaaa.tar.gz"},
        },
    )
    monkeypatch.setattr(
        respaldos.respaldo_service,
        "listar_trabajos",
        lambda: [{"estado": "ejecutando"}],
    )

    respuesta = cliente.post(
        "/api/v1/respaldos/restaurar",
        json={"password_confirmacion": "ClaveSegura123"},
    )

    assert respuesta.status_code == 409


def test_admin_guarda_programacion_semanal(monkeypatch):
    cliente = _cliente({"id": 1, "rol": "admin", "permisos": []})
    monkeypatch.setattr(
        respaldos.respaldo_service,
        "guardar_programacion",
        lambda programacion: {
            **programacion.model_dump(),
            "vigente_desde": "2026-01-04T12:00:00-04:00",
        },
    )
    monkeypatch.setattr(respaldos, "registrar_evento", lambda *args, **kwargs: None)

    respuesta = cliente.put(
        "/api/v1/respaldos/programacion",
        json={
            "automaticos_activos": True,
            "dia_semana": 0,
            "hora": "02:00",
        },
    )

    assert respuesta.status_code == 200
    assert respuesta.json()["programacion"]["dia_semana"] == 0
    assert respuesta.json()["programacion"]["hora"] == "02:00"


def test_programacion_rechaza_hora_y_campos_desconocidos():
    cliente = _cliente({"id": 1, "rol": "admin", "permisos": []})

    respuesta = cliente.put(
        "/api/v1/respaldos/programacion",
        json={
            "automaticos_activos": True,
            "dia_semana": 0,
            "hora": "25:90",
            "otro": "valor",
        },
    )

    assert respuesta.status_code == 422
