import asyncio
import logging
import threading

from starlette.requests import Request
from starlette.responses import Response

from app.core.logging import AuditoriaMiddleware


def test_escritura_de_auditoria_no_bloquea_el_event_loop(monkeypatch):
    hilos = {}

    async def responder(_request):
        hilos["event_loop"] = threading.get_ident()
        _request.state.auditoria = {
            "accion": "lectura",
            "id_usuario": 1,
            "detalle": None,
        }
        return Response(status_code=200)

    def escribir(*_args, **_kwargs):
        hilos["auditoria"] = threading.get_ident()

    monkeypatch.setattr(AuditoriaMiddleware, "_escribir", staticmethod(escribir))

    request = Request(
        {
            "type": "http",
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": "/api/v1/chat/conversaciones",
            "raw_path": b"/api/v1/chat/conversaciones",
            "query_string": b"",
            "headers": [],
            "client": ("127.0.0.1", 1234),
            "server": ("testserver", 80),
        }
    )
    asyncio.run(
        AuditoriaMiddleware(None).dispatch(request, responder)
    )

    assert hilos["auditoria"] != hilos["event_loop"]


def test_registra_la_ruta_y_duracion_de_peticiones_lentas(caplog, monkeypatch):
    async def responder(_request):
        return Response(status_code=200)

    monkeypatch.setattr(
        "app.core.logging.UMBRAL_PETICION_LENTA_SEGUNDOS", 0
    )
    request = Request(
        {
            "type": "http",
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": "/dashboard",
            "raw_path": b"/dashboard",
            "query_string": b"",
            "headers": [],
            "client": ("127.0.0.1", 1234),
            "server": ("testserver", 80),
        }
    )

    with caplog.at_level(logging.WARNING, logger="ferreteria.auditoria"):
        asyncio.run(AuditoriaMiddleware(None).dispatch(request, responder))

    assert any(
        "Peticion lenta: metodo=GET ruta=/dashboard estado=200" in registro.message
        for registro in caplog.records
    )
