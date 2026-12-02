"""Pruebas unitarias de la redireccion de la pagina de inicio de sesion."""

import pytest
from fastapi.responses import HTMLResponse
from starlette.requests import Request

from app.api.v1 import web


def _peticion(ruta: str = "/login", query: str = "") -> Request:
    return Request(
        {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": ruta,
            "raw_path": ruta.encode("ascii"),
            "query_string": query.encode("ascii"),
            "headers": [],
            "server": ("testserver", 80),
            "client": ("testclient", 50000),
        }
    )


def test_sesion_activa_en_login_redirige_al_dashboard(monkeypatch):
    monkeypatch.setattr(web, "_sesion", lambda _request: {"id": 1})

    respuesta = web.login(_peticion())

    assert respuesta.status_code == 303
    assert respuesta.headers["location"] == "/dashboard"


def test_login_redirige_a_seguridad_si_el_cambio_es_obligatorio(monkeypatch):
    monkeypatch.setattr(
        web,
        "_sesion",
        lambda _request: {"id": 1, "debe_cambiar_clave": True},
    )

    respuesta = web.login(_peticion())

    assert respuesta.status_code == 303
    assert respuesta.headers["location"] == "/configuracion?seccion=seguridad"


@pytest.mark.parametrize(
    "funcion",
    [
        web.dashboard,
        web.buscador,
        web.usuarios,
        web.gestion_roles,
        web.bitacora,
        web.configuracion,
    ],
)
def test_pantallas_operativas_redirigen_a_seguridad_con_cambio_pendiente(
    monkeypatch, funcion
):
    monkeypatch.setattr(
        web,
        "_sesion",
        lambda _request: {
            "id": 1,
            "rol": "admin",
            "permisos": ["usuarios:gestionar", "bitacora:consultar"],
            "debe_cambiar_clave": True,
        },
    )

    respuesta = funcion(_peticion())

    assert respuesta.status_code == 303
    assert respuesta.headers["location"] == "/configuracion?seccion=seguridad"


def test_dashboard_sin_sesion_redirige_al_login(monkeypatch):
    monkeypatch.setattr(web, "_sesion", lambda _request: None)

    respuesta = web.dashboard(_peticion("/dashboard"))

    assert respuesta.status_code == 303
    assert respuesta.headers["location"] == "/login"


def test_dashboard_con_sesion_renderiza_la_vista(monkeypatch):
    usuario = {
        "id": 1,
        "rol": "admin",
        "nombre": "Ada",
        "apellido": "Lovelace",
        "permisos": [],
        "debe_cambiar_clave": False,
    }
    monkeypatch.setattr(web, "_sesion", lambda _request: usuario)

    respuesta = web.dashboard(_peticion("/dashboard"))

    assert respuesta.status_code == 200
    html = respuesta.body.decode("utf-8")
    assert "Cargas recientes" not in html
    assert "Productos con mayor existencia" in html
    assert "Inventario del sistema externo" in html
    assert 'data-descarga-seccion="catalogo"' in html
    assert 'data-descarga-seccion="productos"' in html
    assert 'data-tour-start="dashboard"' in html
    assert "/static/vendor/chart.umd.min.js" in html
    assert "/static/js/graficas.js" in html
    assert html.index("/static/vendor/chart.umd.min.js") < html.index(
        "/static/js/graficas.js"
    ) < html.index("/static/js/dashboard.js")


def test_perfil_redirige_a_seguridad_con_cambio_pendiente(monkeypatch):
    monkeypatch.setattr(
        web,
        "_sesion",
        lambda _request: {"id": 1, "debe_cambiar_clave": True},
    )
    respuesta = web.perfil(_peticion("/perfil"))

    assert respuesta.status_code == 303
    assert respuesta.headers["location"] == "/configuracion?seccion=seguridad"


def test_configuracion_permite_seguridad_para_cambio_obligatorio(monkeypatch):
    monkeypatch.setattr(
        web,
        "_sesion",
        lambda _request: {"id": 1, "debe_cambiar_clave": True},
    )
    monkeypatch.setattr(
        web,
        "_html",
        lambda *_args, **_kwargs: HTMLResponse("seguridad"),
    )

    respuesta = web.configuracion(
        _peticion("/configuracion", "seccion=seguridad")
    )

    assert respuesta.status_code == 200
    assert "seguridad" in respuesta.body.decode("utf-8")


def test_configuracion_fuerza_seguridad_si_cambio_es_obligatorio(monkeypatch):
    monkeypatch.setattr(
        web,
        "_sesion",
        lambda _request: {"id": 1, "debe_cambiar_clave": True},
    )

    respuesta = web.configuracion(_peticion("/configuracion"))

    assert respuesta.status_code == 303
    assert respuesta.headers["location"] == "/configuracion?seccion=seguridad"


def test_sin_bandera_no_redirige():
    assert web._debe_cambiar_clave(None) is False
    assert web._debe_cambiar_clave({"id": 1}) is False
    assert web._redirigir_por_cambio_obligatorio({"id": 1}) is None
