"""Confirmacion con contraseña actual para la sincronizacion DBISAM."""

from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import deps
from app.api.v1 import auth, sincronizacion


def _cliente():
    aplicacion = FastAPI()
    aplicacion.include_router(sincronizacion.router, prefix="/api/v1")
    aplicacion.dependency_overrides[deps.usuario_actual] = lambda: {
        "id": 1,
        "id_usuario": 1,
        "usuario": "admin",
        "rol": "admin",
    }
    return TestClient(aplicacion)


def test_sincronizacion_rechaza_password_ausente_o_incorrecta(monkeypatch):
    cliente = _cliente()
    monkeypatch.setattr(
        auth.usuario_model, "buscar_hash_password", lambda _id_usuario: "hash"
    )
    monkeypatch.setattr(auth, "verify_password", lambda *_args: False)
    monkeypatch.setattr(auth, "registrar_evento", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        sincronizacion, "consultar_uno", lambda *args, **kwargs: None
    )

    assert cliente.post("/api/v1/sincronizacion/dbisam").status_code == 403
    respuesta = cliente.post(
        "/api/v1/sincronizacion/dbisam",
        json={"password_confirmacion": "ClaveIncorrecta123"},
    )
    assert respuesta.status_code == 403


def test_sincronizacion_acepta_password_actual_correcta(monkeypatch):
    cliente = _cliente()
    monkeypatch.setattr(
        auth.usuario_model, "buscar_hash_password", lambda _id_usuario: "hash"
    )
    monkeypatch.setattr(
        auth,
        "verify_password",
        lambda password, _hash: password == "ClaveSegura123",
    )
    monkeypatch.setattr(auth, "registrar_evento", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        sincronizacion, "consultar_uno", lambda *args, **kwargs: {"id_ejecucion": 99}
    )
    monkeypatch.setattr(
        sincronizacion, "registrar_evento", lambda *args, **kwargs: None
    )

    respuesta = cliente.post(
        "/api/v1/sincronizacion/dbisam",
        json={"password_confirmacion": "ClaveSegura123"},
    )

    assert respuesta.status_code == 409


def test_sincronizacion_registra_el_usuario_en_la_bitacora(monkeypatch, tmp_path):
    cliente = _cliente()
    monkeypatch.setattr(
        sincronizacion, "_confirmar_identidad", lambda *args, **kwargs: None
    )
    monkeypatch.setattr(
        sincronizacion, "consultar_uno", lambda *args, **kwargs: None
    )
    monkeypatch.setattr(
        sincronizacion,
        "get_settings",
        lambda: SimpleNamespace(dbisam_data_path=tmp_path / "ruta-inexistente"),
    )
    eventos = []
    monkeypatch.setattr(
        sincronizacion,
        "registrar_evento",
        lambda request, accion, **kwargs: eventos.append((accion, kwargs)),
    )

    respuesta = cliente.post("/api/v1/sincronizacion/dbisam")

    assert respuesta.status_code == 503
    assert eventos[0][0] == (
        "sincronizacion DBISAM rechazada: ruta de datos no disponible"
    )
    assert eventos[0][1]["id_usuario"] == 1
