from pathlib import Path
import re

from starlette.requests import Request

from app.api.v1 import web

PERMISO = "estadisticas:ventas:consultar"
PASOS_TOUR = (
    Path(__file__).parents[2]
    / "app"
    / "static"
    / "js"
    / "tour-steps.js"
)
GESTOR_TOUR = PASOS_TOUR.with_name("tour-manager.js")


def _peticion(ruta="/estadisticas-ventas"):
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


def _usuario(permisos):
    return {
        "id": 1,
        "rol": "admin",
        "nombre": "Ada",
        "apellido": "Lovelace",
        "permisos": permisos,
        "debe_cambiar_clave": False,
    }


def test_modulo_estadisticas_ventas_requiere_sesion(monkeypatch):
    monkeypatch.setattr(web, "_sesion", lambda _request: None)

    respuesta = web.estadisticas_ventas(_peticion())

    assert respuesta.status_code == 303
    assert respuesta.headers["location"] == "/login"


def test_modulo_estadisticas_ventas_requiere_permiso(monkeypatch):
    monkeypatch.setattr(web, "_sesion", lambda _request: _usuario([]))

    respuesta = web.estadisticas_ventas(_peticion())

    assert respuesta.status_code == 303
    assert respuesta.headers["location"] == "/dashboard"


def test_modulo_muestra_filtros_y_navegacion_con_permiso(monkeypatch):
    monkeypatch.setattr(
        web,
        "_sesion",
        lambda _request: _usuario([PERMISO]),
    )

    respuesta = web.estadisticas_ventas(_peticion())
    html = respuesta.body.decode("utf-8")

    assert respuesta.status_code == 200
    assert 'data-tour-start="estadisticas-ventas"' in html
    assert 'id="ventas-periodo"' in html
    assert 'id="ventas-desde"' in html
    assert 'id="ventas-hasta"' in html
    assert 'id="ventas-preferencia-form"' in html
    assert 'id="ventas-preferencia-periodo"' in html
    assert 'data-descarga-seccion="resumen"' in html
    assert 'data-descarga-seccion="evolucion"' in html
    assert 'data-tour="estadisticas-ventas-configuracion"' in html
    assert 'href="/estadisticas-ventas"' in html
    assert 'id="ventas-mas-grafica"' in html
    assert 'id="ventas-menos-grafica"' in html
    assert 'id="ventas-mas-leyenda"' in html
    assert 'id="ventas-menos-leyenda"' in html
    assert "ventas__tabla" not in html
    assert "El total neto es el importe facturado" in html
    assert 'id="ventas-tasa-bcv"' in html
    assert 'id="ventas-tasa-interna"' in html
    assert 'id="ventas-total-usd-bcv"' in html
    assert 'id="ventas-total-usd-interna"' in html
    assert 'id="ventas-promedio-usd"' in html
    assert 'id="ventas-promedio-usd-bcv"' in html
    assert 'id="ventas-promedio-usd-interna"' in html
    assert 'id="ventas-tasas-nota"' in html
    assert "La conversión BCV suma, para cada fecha de operación" in html


def test_tour_estadisticas_ancla_periodo_inicial_a_la_izquierda():
    contenido = PASOS_TOUR.read_text(encoding="utf-8")
    paso = re.search(
        r"""element: '\[data-tour="estadisticas-ventas-configuracion"\]',\s*popover:\s*\{([^}]+)\}""",
        contenido,
    )

    assert paso is not None
    assert 'side: "left"' in paso.group(1)


def test_tour_cierra_preferencia_al_cambiar_a_otro_elemento():
    contenido = GESTOR_TOUR.read_text(encoding="utf-8")

    assert re.search(
        r"detallesPreferencia\.open &&\s*\(!elemento \|\| !detallesPreferencia\.contains\(elemento\)\)",
        contenido,
    )


def test_tour_bloquea_controles_del_paso_y_los_restaura():
    contenido = GESTOR_TOUR.read_text(encoding="utf-8")

    assert re.search(r"disableActiveInteraction:\s*true", contenido)
    assert "boton.disabled = true;" in contenido
    assert "estado.control.disabled = estado.deshabilitado;" in contenido
    assert "restaurarControlesDelPaso();" in contenido
    assert "elementoTourActivo.contains(origen)" in contenido
    assert """!evento.isTrusted && origen.closest('[role="tab"]')""" in contenido
    assert "evento.preventDefault();" in contenido
    assert "evento.stopImmediatePropagation();" in contenido


def test_tour_dashboard_bloquea_toda_la_navegacion_del_encabezado():
    contenido = GESTOR_TOUR.read_text(encoding="utf-8")

    assert 'tourActivo === "dashboard"' in contenido
    assert """origen.closest('[data-tour="nav-header"]')""" in contenido


def test_tour_dashboard_incluye_ayuda_para_sincronizar_datos():
    contenido = PASOS_TOUR.read_text(encoding="utf-8")
    paso = re.search(
        r"""element: '\[data-tour="nav-sync"\]',\s*popover:\s*\{([^}]+)\}""",
        contenido,
    )

    assert paso is not None
    assert 'title: "Sincronizar datos"' in paso.group(1)


def test_nav_oculta_estadisticas_a_cuentas_sin_permiso(monkeypatch):
    monkeypatch.setattr(web, "_sesion", lambda _request: _usuario([]))

    respuesta = web.dashboard(_peticion("/dashboard"))

    assert respuesta.status_code == 200
    assert 'href="/estadisticas-ventas"' not in respuesta.body.decode("utf-8")
