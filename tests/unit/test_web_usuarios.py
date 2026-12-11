from starlette.requests import Request

from app.api.v1 import web


def _peticion() -> Request:
    return Request(
        {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": "/usuarios",
            "raw_path": b"/usuarios",
            "query_string": b"",
            "headers": [],
            "server": ("testserver", 80),
            "client": ("testclient", 50000),
        }
    )


def test_cuenta_admin_ve_el_panel_sin_necesitar_rol_administrador(monkeypatch):
    monkeypatch.setattr(
        web,
        "_sesion",
        lambda _request: {
            "id": 1,
            "usuario": "ADMIN",
            "rol": "ventas",
            "nombre": "Ada",
            "apellido": "Lovelace",
            "permisos": [],
            "debe_cambiar_clave": False,
        },
    )

    respuesta = web.usuarios(_peticion())
    html = respuesta.body.decode("utf-8")

    assert respuesta.status_code == 200
    assert 'id="panel-acceso-administrativo"' in html
    assert 'id="tabla-usuarios"' not in html
    assert 'id="modal-usuario"' not in html
    assert 'data-tour-start="usuarios-administrativa"' in html
    assert 'data-tour-start="usuarios"' not in html


def test_rol_admin_no_ve_ni_administra_el_panel_confidencial(monkeypatch):
    monkeypatch.setattr(
        web,
        "_sesion",
        lambda _request: {
            "id": 2,
            "usuario": "otro",
            "rol": "admin",
            "nombre": "Alan",
            "apellido": "Turing",
            "permisos": ["usuarios:gestionar"],
            "debe_cambiar_clave": False,
        },
    )

    respuesta = web.usuarios(_peticion())
    html = respuesta.body.decode("utf-8")

    assert respuesta.status_code == 200
    assert 'id="tabla-usuarios"' in html
    assert 'id="panel-acceso-administrativo"' not in html
    assert 'data-puede-administrar-acceso="0"' in html


def test_cuenta_admin_con_permiso_ve_las_dos_pestanas(monkeypatch):
    monkeypatch.setattr(
        web,
        "_sesion",
        lambda _request: {
            "id": 1,
            "usuario": "admin",
            "rol": "ventas",
            "nombre": "Ada",
            "apellido": "Lovelace",
            "permisos": ["usuarios:gestionar"],
            "debe_cambiar_clave": False,
        },
    )

    respuesta = web.usuarios(_peticion())
    html = respuesta.body.decode("utf-8")

    assert respuesta.status_code == 200
    assert 'role="tablist"' in html
    assert 'id="tab-cuentas-registradas"' in html
    assert 'id="tab-acceso-administrativo"' in html
    assert 'id="tabla-usuarios"' in html
    assert 'id="tabla-acceso-administrativo"' in html
    assert 'data-panel-view="usuarios"' in html
    assert 'data-panel-view="acceso-administrativo"' in html
