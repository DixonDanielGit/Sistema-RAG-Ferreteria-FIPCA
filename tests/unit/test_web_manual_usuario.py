"""Acceso autenticado a la descarga del manual de usuario."""

import pytest
from fastapi import HTTPException
from fastapi.responses import FileResponse
from starlette.requests import Request

from app.api.v1 import web


def _peticion(ruta: str = "/ayuda/manual") -> Request:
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


def test_descarga_manual_redirige_a_login_sin_sesion(monkeypatch):
    monkeypatch.setattr(web, "_sesion", lambda _request: None)

    respuesta = web.descargar_manual_usuario(_peticion())

    assert respuesta.status_code == 303
    assert respuesta.headers["location"] == "/login"


def test_descarga_manual_entrega_pdf_como_adjunto(monkeypatch, tmp_path):
    manual = tmp_path / "manual.pdf"
    manual.write_bytes(b"%PDF-1.4")
    usuario = {"id": 1, "debe_cambiar_clave": False}
    monkeypatch.setattr(web, "_sesion", lambda _request: usuario)
    monkeypatch.setattr(web, "RUTA_MANUAL_USUARIO", manual)

    respuesta = web.descargar_manual_usuario(_peticion())

    assert isinstance(respuesta, FileResponse)
    assert respuesta.media_type == "application/pdf"
    assert respuesta.headers["content-disposition"].startswith("attachment;")
    assert respuesta.headers["cache-control"] == "private, no-store"


def test_descarga_manual_informa_si_el_archivo_no_esta_disponible(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(
        web,
        "_sesion",
        lambda _request: {"id": 1, "debe_cambiar_clave": False},
    )
    monkeypatch.setattr(
        web, "RUTA_MANUAL_USUARIO", tmp_path / "manual-inexistente.pdf"
    )

    with pytest.raises(HTTPException) as error:
        web.descargar_manual_usuario(_peticion())

    assert error.value.status_code == 404
