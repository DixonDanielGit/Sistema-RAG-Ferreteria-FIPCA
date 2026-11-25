"""Pruebas de acceso y vista inicial del chat de ventas."""

from starlette.requests import Request

from app.api.v1 import web


def _peticion(ruta: str = "/chat") -> Request:
    return Request(
        {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": ruta,
            "raw_path": ruta.encode("ascii"),
            "query_string": b"",
            "headers": [],
            "server": ("testserver", 80),
            "client": ("testclient", 50000),
        }
    )


def test_chat_sin_sesion_redirige_al_login(monkeypatch):
    monkeypatch.setattr(web, "_sesion", lambda _request: None)

    respuesta = web.chat(_peticion())

    assert respuesta.status_code == 303
    assert respuesta.headers["location"] == "/login"


def test_chat_con_sesion_muestra_interfaz_sin_simular_respuesta(monkeypatch):
    usuario = {
        "id": 1,
        "rol": "admin",
        "nombre": "Ada",
        "apellido": "Lovelace",
        "permisos": [],
        "debe_cambiar_clave": False,
    }
    monkeypatch.setattr(web, "_sesion", lambda _request: usuario)

    respuesta = web.chat(_peticion())
    html = respuesta.body.decode("utf-8")

    assert respuesta.status_code == 200
    assert 'id="compositor-chat"' in html
    assert 'id="chat-mensajes"' in html
    assert 'id="chat-cargando"' in html
    assert 'id="chat-sin-resultados"' in html
    assert 'id="chat-error"' in html
    assert 'id="panel-sesiones"' in html
    assert 'id="boton-nueva-conversacion"' in html
    assert 'data-tour-start="chat"' in html
    assert "Integración pendiente" in html
    assert "Las conversaciones se conservan en esta cuenta." in html
    assert "no se enviará ni se guardará" in html
    assert "/static/js/chat.js" in html
    assert "No se envió la consulta" not in html


def test_chat_redirige_al_perfil_si_el_cambio_de_clave_es_obligatorio(monkeypatch):
    monkeypatch.setattr(
        web,
        "_sesion",
        lambda _request: {"id": 1, "debe_cambiar_clave": True},
    )

    respuesta = web.chat(_peticion())

    assert respuesta.status_code == 303
    assert respuesta.headers["location"] == "/perfil"
