"""Pruebas unitarias del endpoint de diagnostico tecnico."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
from jinja2 import Environment, FileSystemLoader

from app.api import deps
from app.api.v1 import auth


def _cliente(monkeypatch):
    aplicacion = FastAPI()
    aplicacion.include_router(auth.router, prefix="/api/v1")
    # `requiere_permiso` es una fabrica: se resuelve la capacidad sobre la
    # cuenta que entrega `usuario_actual`, que es la dependencia real.
    aplicacion.dependency_overrides[deps.usuario_actual] = lambda: {
        "id": 1,
        "rol": "admin",
        "permisos": ["configuracion:diagnostico"],
    }
    monkeypatch.setattr(auth, "consultar_uno", lambda *_a, **_k: {"ok": 1})
    return TestClient(aplicacion)


def test_diagnostico_informa_las_bases_sin_servicios_de_ia(monkeypatch):
    datos = _cliente(monkeypatch).get(
        "/api/v1/auth/configuracion/admin"
    ).json()

    assert datos["bases"] == {
        "ferreteria_rag": "operativa",
        "ferreteria_usuarios": "operativa",
    }
    assert "openrouter" not in datos
    assert "llm" not in datos


def test_diagnostico_lista_los_formatos_locales_del_etl(monkeypatch):
    from app.services import etl_service

    datos = _cliente(monkeypatch).get(
        "/api/v1/auth/configuracion/admin"
    ).json()

    assert datos["ingesta"]["formatos"] == sorted(
        etl_service.EXTENSIONES_PERMITIDAS
    )
    assert ".md" not in datos["ingesta"]["formatos"]
    assert datos["ingesta"]["max_filas_archivo"] == etl_service.MAX_FILAS_ARCHIVO
    assert (
        datos["ingesta"]["max_lineas_texto_archivo"]
        == etl_service.MAX_LINEAS_TEXTO_ARCHIVO
    )
    assert datos["ingesta"]["max_paginas_pdf"] == etl_service.MAX_PAGINAS_PDF
    assert datos["ingesta"]["max_paginas_docx"] == etl_service.MAX_PAGINAS_DOCX


def test_configuracion_renderiza_panel_lateral_y_navegacion_responsive():
    plantilla = (
        Path(__file__).resolve().parents[2]
        / "templates"
        / "configuracion.html"
    ).read_text(encoding="utf-8")

    assert 'class="configuracion-panel"' in plantilla
    assert 'aria-label="Secciones de configuración"' in plantilla
    assert 'data-panel-view="general"' in plantilla
    assert 'data-panel-view="diagnostico"' in plantilla
    assert 'data-panel-view="respaldos"' in plantilla
    assert 'data-panel-view="desarrollador"' in plantilla
    assert 'data-panel="perfil"' in plantilla
    assert 'data-panel="seguridad"' in plantilla
    assert 'id="form-password"' in plantilla
    assert 'id="form-perfil"' in plantilla
    assert "/static/js/configuracion-panel.js" in plantilla


def test_plantilla_configuracion_compila_como_jinja():
    directorio_plantillas = Path(__file__).resolve().parents[2] / "templates"
    entorno = Environment(loader=FileSystemLoader(directorio_plantillas))

    entorno.get_template("configuracion.html")


def test_configuracion_activa_usa_tokens_con_contraste_por_tema():
    estilos = (
        Path(__file__).resolve().parents[2]
        / "app"
        / "static"
        / "css"
        / "estilos.css"
    ).read_text(encoding="utf-8")

    bloque = estilos.split(
        ".configuracion-panel__tab.is-active {",
        1,
    )[1].split("}", 1)[0]

    assert "background: var(--accion-suave);" in bloque
    assert "color: var(--accion-texto-suave);" in bloque
    assert "--accion-superficie-suave" not in bloque
