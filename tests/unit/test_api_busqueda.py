"""Pruebas unitarias de la ruta de busqueda directa del catalogo."""

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from app.db.session import BaseDeDatosNoDisponible
from app.api.deps import usuario_actual
from app.api.v1 import inventario


@pytest.fixture(autouse=True)
def historial_disponible(monkeypatch):
    monkeypatch.setattr(
        inventario.historial_busquedas_model,
        "registrar",
        lambda _id_usuario, consulta: consulta,
    )
    monkeypatch.setattr(
        inventario.historial_busquedas_model, "listar", lambda _id_usuario: []
    )
    monkeypatch.setattr(
        inventario.historial_busquedas_model, "borrar", lambda _id_usuario: 0
    )


def _cliente():
    aplicacion = FastAPI()
    aplicacion.include_router(inventario.router, prefix="/api/v1")
    aplicacion.dependency_overrides[usuario_actual] = lambda: {
        "id": 9,
        "rol": "admin",
    }
    return TestClient(aplicacion)


def test_busqueda_acepta_un_caracter_y_consulta_productos_sin_archivos(
    monkeypatch,
):
    llamadas = []
    historial = []

    def buscar(consulta, limite, desplazamiento, ordenar_por, direccion):
        llamadas.append(
            (consulta, limite, desplazamiento, ordenar_por, direccion)
        )
        return [], 0

    monkeypatch.setattr(inventario.inventario_model, "buscar_productos_fulltext", buscar)
    monkeypatch.setattr(
        inventario.historial_busquedas_model,
        "registrar",
        lambda id_usuario, consulta: historial.append((id_usuario, consulta)),
    )
    monkeypatch.setattr(inventario, "registrar_evento", lambda *_args, **_kwargs: None)

    respuesta = _cliente().get(
        "/api/v1/inventario/busqueda",
        params={"consulta": "q"},
    )

    assert respuesta.status_code == 200
    assert respuesta.json() == {
        "consulta": "q",
        "total": 0,
        "pagina": 1,
        "limite": inventario.LIMITE_DEFECTO_BUSQUEDA,
        "productos": [],
        "historial_guardado": True,
    }
    assert llamadas == [
        ("q", inventario.LIMITE_DEFECTO_BUSQUEDA, 0, None, "asc")
    ]
    assert historial == [(9, "q")]


def test_busqueda_pagina_y_orden_se_aplican_en_la_consulta(monkeypatch):
    llamadas = []

    def buscar(consulta, limite, desplazamiento, ordenar_por, direccion):
        llamadas.append(
            (consulta, limite, desplazamiento, ordenar_por, direccion)
        )
        return [], 24

    monkeypatch.setattr(
        inventario.inventario_model, "buscar_productos_fulltext", buscar
    )
    monkeypatch.setattr(inventario, "registrar_evento", lambda *_args, **_kwargs: None)

    respuesta = _cliente().get(
        "/api/v1/inventario/busqueda",
        params={
            "consulta": "tornillo",
            "pagina": 3,
            "limite": 10,
            "ordenar_por": "precio",
            "direccion": "desc",
        },
    )

    assert respuesta.status_code == 200
    assert respuesta.json()["pagina"] == 3
    assert respuesta.json()["limite"] == 10
    assert respuesta.json()["total"] == 24
    assert llamadas == [("tornillo", 10, 20, "precio", "desc")]


@pytest.mark.parametrize(
    ("params", "filtros", "etiqueta"),
    [
        (
            {"producto": "taladro"},
            ("taladro", None),
            "Producto: taladro",
        ),
        (
            {"proveedor": "Ferretería Central"},
            (None, "Ferretería Central"),
            "Proveedor: Ferretería Central",
        ),
        (
            {"producto": "taladro", "proveedor": "Ferretería Central"},
            ("taladro", "Ferretería Central"),
            "Producto: taladro | Proveedor: Ferretería Central",
        ),
    ],
)
def test_busqueda_acepta_filtros_independientes_y_combinados(
    monkeypatch, params, filtros, etiqueta
):
    llamadas = []

    def filtrar(producto, proveedor, limite, desplazamiento, ordenar_por, direccion):
        llamadas.append(
            (producto, proveedor, limite, desplazamiento, ordenar_por, direccion)
        )
        return [], 0

    monkeypatch.setattr(
        inventario.inventario_model, "filtrar_productos_catalogo", filtrar
    )
    monkeypatch.setattr(inventario, "registrar_evento", lambda *_args, **_kwargs: None)
    parametros_solicitud = {**params, "registrar_historial_global": 0}

    respuesta = _cliente().get(
        "/api/v1/inventario/busqueda", params=parametros_solicitud
    )

    assert respuesta.status_code == 200
    assert respuesta.json()["consulta"] == etiqueta
    assert llamadas == [
        (
            *filtros,
            inventario.LIMITE_DEFECTO_BUSQUEDA,
            0,
            None,
            "asc",
        )
    ]


def test_busqueda_requiere_al_menos_un_filtro():
    respuesta = _cliente().get("/api/v1/inventario/busqueda")

    assert respuesta.status_code == 422


def test_busqueda_rechaza_columna_o_direccion_de_orden_no_permitida():
    cliente = _cliente()

    columna = cliente.get(
        "/api/v1/inventario/busqueda",
        params={"consulta": "tornillo", "ordenar_por": "id; DROP TABLE productos"},
    )
    direccion = cliente.get(
        "/api/v1/inventario/busqueda",
        params={"consulta": "tornillo", "direccion": "asc; DROP TABLE productos"},
    )

    assert columna.status_code == 422
    assert direccion.status_code == 422


def test_busqueda_sigue_rechazando_consulta_vacia_o_de_espacios():
    cliente = _cliente()

    vacia = cliente.get("/api/v1/inventario/busqueda", params={"consulta": ""})
    espacios = cliente.get("/api/v1/inventario/busqueda", params={"consulta": " "})

    assert vacia.status_code == 422
    assert espacios.status_code == 422


def test_busqueda_devuelve_resultados_aunque_falle_el_historial(monkeypatch):
    def fallar_historial(_id_usuario, _consulta):
        raise BaseDeDatosNoDisponible("historial no disponible")

    monkeypatch.setattr(
        inventario.historial_busquedas_model, "registrar", fallar_historial
    )
    monkeypatch.setattr(
        inventario.inventario_model,
        "buscar_productos_fulltext",
        lambda *_args: ([], 0),
    )
    monkeypatch.setattr(
        inventario, "registrar_evento", lambda *_args, **_kwargs: None
    )

    respuesta = _cliente().get(
        "/api/v1/inventario/busqueda",
        params={"consulta": "martillo"},
    )

    assert respuesta.status_code == 200
    assert respuesta.json()["productos"] == []
    assert respuesta.json()["historial_guardado"] is False


def test_historial_se_lista_y_borra_solo_para_el_usuario_autenticado(
    monkeypatch,
):
    usuarios_consultados = []
    usuarios_borrados = []
    monkeypatch.setattr(
        inventario.historial_busquedas_model,
        "listar",
        lambda id_usuario: usuarios_consultados.append(id_usuario)
        or ["taladro", "martillo"],
    )
    monkeypatch.setattr(
        inventario.historial_busquedas_model,
        "borrar",
        lambda id_usuario: usuarios_borrados.append(id_usuario) or 2,
    )

    cliente = _cliente()
    listado = cliente.get("/api/v1/inventario/busqueda/historial")
    borrado = cliente.delete("/api/v1/inventario/busqueda/historial")

    assert listado.status_code == 200
    assert listado.json() == ["taladro", "martillo"]
    assert borrado.status_code == 204
    assert usuarios_consultados == [9]
    assert usuarios_borrados == [9]
