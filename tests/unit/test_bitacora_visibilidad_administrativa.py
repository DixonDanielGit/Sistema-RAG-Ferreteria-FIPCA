from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.deps import usuario_actual
from app.api.v1 import bitacora as bitacora_api
from app.models import bitacora as bitacora_model


def _cliente(usuario):
    aplicacion = FastAPI()
    aplicacion.include_router(bitacora_api.router, prefix="/api/v1")
    aplicacion.dependency_overrides[usuario_actual] = lambda: usuario
    return TestClient(aplicacion)


def test_identidad_admin_puede_incluir_eventos_administrativos(monkeypatch):
    llamada = {}
    monkeypatch.setattr(
        bitacora_api.bitacora_model,
        "listar",
        lambda **kwargs: llamada.update(kwargs) or [],
    )
    monkeypatch.setattr(
        bitacora_api.bitacora_model,
        "modulos",
        lambda **kwargs: llamada.update(kwargs) or [],
    )
    cliente = _cliente(
        {
            "id": 1,
            "usuario": "ADMIN",
            "rol": "ventas",
            "permisos": ["bitacora:consultar"],
        }
    )

    eventos = cliente.get("/api/v1/bitacora")
    modulos = cliente.get("/api/v1/bitacora/modulos")

    assert eventos.status_code == 200
    assert modulos.status_code == 200
    assert llamada["incluir_eventos_administrativos"] is True


def test_rol_admin_no_puede_incluir_eventos_administrativos(monkeypatch):
    llamada = {}
    monkeypatch.setattr(
        bitacora_api.bitacora_model,
        "listar",
        lambda **kwargs: llamada.update(kwargs) or [],
    )

    respuesta = _cliente(
        {
            "id": 2,
            "usuario": "otro",
            "rol": "admin",
            "permisos": ["bitacora:consultar"],
        }
    ).get("/api/v1/bitacora")

    assert respuesta.status_code == 200
    assert llamada["incluir_eventos_administrativos"] is False


def test_consulta_modelo_excluye_eventos_admin_por_defecto(monkeypatch):
    consulta = {}

    def capturar(sql, parametros):
        consulta.update(sql=sql, parametros=parametros)
        return []

    monkeypatch.setattr(bitacora_model, "consultar_todos", capturar)

    bitacora_model.listar(solo_eventos_visibles=True)
    sql_publico = consulta["sql"]
    assert "modo_administrativo" in sql_publico
    assert "ventas_ayer_administrativa" in sql_publico

    bitacora_model.listar(
        solo_eventos_visibles=True,
        incluir_eventos_administrativos=True,
    )
    assert "modo_administrativo" not in consulta["sql"]
    assert "ventas_ayer_administrativa" not in consulta["sql"]


def test_consulta_modelo_incluye_eventos_de_sincronizacion(monkeypatch):
    consulta = {}

    def capturar(sql, parametros):
        consulta.update(sql=sql, parametros=parametros)
        return []

    monkeypatch.setattr(bitacora_model, "consultar_todos", capturar)

    bitacora_model.listar(solo_eventos_visibles=True)

    assert "sincronizacion DBISAM" in consulta["sql"]


def test_modulos_respeta_la_misma_visibilidad(monkeypatch):
    consultas = []
    monkeypatch.setattr(
        bitacora_model,
        "consultar_todos",
        lambda sql: consultas.append(sql) or [],
    )

    bitacora_model.modulos()
    bitacora_model.modulos(incluir_eventos_administrativos=True)

    assert "modo_administrativo" in consultas[0]
    assert "modo_administrativo" not in consultas[1]
