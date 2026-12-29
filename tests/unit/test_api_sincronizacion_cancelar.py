"""Cancelacion, preflight con timeout y supervision desde la API."""

import subprocess
from datetime import datetime, timezone
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import deps
from app.api.v1 import auth, sincronizacion


def _no_popen(*_args, **_kwargs):
    raise AssertionError("No debe lanzarse el ETL si la fuente no responde")


def _cliente(usuario=None):
    aplicacion = FastAPI()
    aplicacion.include_router(sincronizacion.router, prefix="/api/v1")
    aplicacion.dependency_overrides[deps.usuario_actual] = lambda: usuario or {
        "id": 1,
        "id_usuario": 1,
        "usuario": "admin",
        "rol": "admin",
    }
    return TestClient(aplicacion)


def test_ultima_sincronizacion_disponible_para_usuario_autenticado(monkeypatch):
    momento = datetime(2026, 12, 29, 13, 30, tzinfo=timezone.utc)
    consultas = []

    def consultar(sql, *, rag=False):
        consultas.append((sql, rag))
        return {"fin": momento, "resultado": "parcial"}

    monkeypatch.setattr(sincronizacion, "consultar_uno", consultar)
    cliente = _cliente(
        {
            "id": 2,
            "id_usuario": 2,
            "usuario": "vendedor",
            "rol": "ventas",
        }
    )

    respuesta = cliente.get("/api/v1/sincronizacion/dbisam/ultima")

    assert respuesta.status_code == 200
    assert respuesta.json() == {
        "ultima_sincronizacion": momento.isoformat(),
        "resultado": "parcial",
    }
    assert consultas and consultas[0][1] is True
    assert "resultado IN ('ok', 'parcial')" in consultas[0][0]


def test_ultima_sincronizacion_sin_ejecuciones_completadas(monkeypatch):
    monkeypatch.setattr(
        sincronizacion, "consultar_uno", lambda *_args, **_kwargs: None
    )

    respuesta = _cliente().get("/api/v1/sincronizacion/dbisam/ultima")

    assert respuesta.status_code == 200
    assert respuesta.json() == {
        "ultima_sincronizacion": None,
        "resultado": None,
    }


def test_cancelar_exige_password_actual(monkeypatch):
    cliente = _cliente()
    monkeypatch.setattr(
        auth.usuario_model, "buscar_hash_password", lambda _id_usuario: "hash"
    )
    monkeypatch.setattr(auth, "verify_password", lambda *_args: False)
    monkeypatch.setattr(auth, "registrar_evento", lambda *args, **kwargs: None)

    assert cliente.post("/api/v1/sincronizacion/dbisam/cancelar").status_code == 403
    respuesta = cliente.post(
        "/api/v1/sincronizacion/dbisam/cancelar",
        json={"password_confirmacion": "Incorrecta"},
    )
    assert respuesta.status_code == 403


def test_cancelar_detiene_la_ejecucion_activa(monkeypatch):
    cliente = _cliente()
    monkeypatch.setattr(
        sincronizacion, "_confirmar_identidad", lambda *args, **kwargs: None
    )
    monkeypatch.setattr(
        sincronizacion,
        "cancelar_ejecucion_actual",
        lambda: {"cancelada": True, "id_ejecucion": 42},
    )
    eventos = []
    monkeypatch.setattr(
        sincronizacion,
        "registrar_evento",
        lambda request, accion, **kwargs: eventos.append(accion),
    )

    respuesta = cliente.post("/api/v1/sincronizacion/dbisam/cancelar")

    assert respuesta.status_code == 200
    assert respuesta.json()["estado"] == "cancelada"
    assert respuesta.json()["id_ejecucion"] == 42
    assert eventos == ["cancelacion de sincronizacion DBISAM solicitada"]


def test_cancelar_sin_ejecucion_es_inofensivo(monkeypatch):
    cliente = _cliente()
    monkeypatch.setattr(
        sincronizacion, "_confirmar_identidad", lambda *args, **kwargs: None
    )
    monkeypatch.setattr(
        sincronizacion,
        "cancelar_ejecucion_actual",
        lambda: {"cancelada": False, "id_ejecucion": None},
    )
    monkeypatch.setattr(sincronizacion, "registrar_evento", lambda *a, **k: None)

    respuesta = cliente.post("/api/v1/sincronizacion/dbisam/cancelar")

    assert respuesta.status_code == 200
    assert respuesta.json()["cancelada"] is False


def test_iniciar_falla_rapido_si_el_preflight_expira(monkeypatch):
    cliente = _cliente()
    monkeypatch.setattr(
        sincronizacion, "_confirmar_identidad", lambda *args, **kwargs: None
    )
    monkeypatch.setattr(sincronizacion, "consultar_uno", lambda *a, **k: None)
    monkeypatch.setattr(
        sincronizacion,
        "get_settings",
        lambda: SimpleNamespace(
            dbisam_sync_preflight_segundos=3,
            dbisam_sync_timeout_segundos=900,
        ),
    )
    monkeypatch.setattr(
        sincronizacion,
        "_comprobar_fuente_con_timeout",
        lambda *_args: (False, "La fuente DBISAM no respondió a tiempo."),
    )
    monkeypatch.setattr(sincronizacion, "registrar_evento", lambda *a, **k: None)
    monkeypatch.setattr(sincronizacion.subprocess, "Popen", _no_popen)

    respuesta = cliente.post("/api/v1/sincronizacion/dbisam")

    assert respuesta.status_code == 503
    assert "no respondió a tiempo" in respuesta.json()["detail"]


def test_estado_expone_control_de_cancelacion(monkeypatch):
    cliente = _cliente()
    from datetime import datetime, timezone

    fila = {
        "id_ejecucion": 7,
        "modo": "auto",
        "inicio": datetime(2026, 12, 29, 10, 0, tzinfo=timezone.utc),
        "pid": 555,
        "backend_pid": 999,
    }
    monkeypatch.setattr(
        sincronizacion,
        "consultar_uno",
        lambda sql, *a, **k: fila if "en_curso" in sql else None,
    )
    monkeypatch.setattr(sincronizacion, "consultar_todos", lambda *a, **k: [])
    monkeypatch.setattr(
        sincronizacion,
        "get_settings",
        lambda: SimpleNamespace(
            dbisam_sync_habilitado=False,
            dbisam_sync_intervalo_minutos=15,
            dbisam_sync_timeout_segundos=900,
            fuente_ventas="postgres",
            fuente_catalogo="postgres",
        ),
    )

    respuesta = cliente.get("/api/v1/sincronizacion/dbisam/estado")

    assert respuesta.status_code == 200
    datos = respuesta.json()
    assert datos["en_curso"] is True
    assert datos["puede_cancelar"] is True
    assert datos["timeout_segundos"] == 900
    assert datos["ejecucion_en_curso"]["pid"] == 555
    assert datos["ejecucion_en_curso"]["backend_pid"] == 999


def test_supervisor_mata_y_cierra_ejecucion_por_timeout(monkeypatch):
    proceso = SimpleNamespace(pid=321, stdout=None)
    proceso.wait = lambda timeout=None: (_ for _ in ()).throw(
        subprocess.TimeoutExpired(cmd="sync", timeout=timeout)
    )
    interrumpidas = []
    monkeypatch.setattr(proceso, "kill", lambda: interrumpidas.append("kill"))
    monkeypatch.setattr(
        sincronizacion,
        "interrumpir_por_pid",
        lambda pid, resultado, mensaje: interrumpidas.append((pid, resultado, mensaje)),
    )

    sincronizacion._registrar_salida_sincronizacion(proceso, 900)

    assert interrumpidas[0] == "kill"
    assert interrumpidas[1][0] == 321
    assert interrumpidas[1][1] == "error"
    assert "900 s" in interrumpidas[1][2]
