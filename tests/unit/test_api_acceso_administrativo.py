from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.deps import usuario_actual
from app.api.v1 import auth as auth_api
from app.api import deps


def _cliente(usuario):
    aplicacion = FastAPI()
    aplicacion.include_router(auth_api.router, prefix="/api/v1")
    aplicacion.dependency_overrides[usuario_actual] = lambda: usuario
    return TestClient(aplicacion)


def test_solo_username_admin_lista_los_accesos(monkeypatch):
    filas = [
        {
            "id": 8,
            "usuario": "vendedor",
            "nombre": "Ada",
            "apellido": "Lovelace",
            "activo": True,
            "acceso": True,
        }
    ]
    monkeypatch.setattr(
        auth_api.usuario_model, "listar_accesos_administrativos", lambda: filas
    )

    respuesta = _cliente(
        {"id": 1, "usuario": "ADMIN", "rol": "ventas"}
    ).get("/api/v1/auth/usuarios/acceso-administrativo")

    assert respuesta.status_code == 200
    assert respuesta.json() == filas


def test_rol_admin_no_concede_acceso_por_si_solo(monkeypatch):
    def no_debe_listar():
        raise AssertionError("El rol no debe autorizar esta consulta")

    monkeypatch.setattr(
        auth_api.usuario_model,
        "listar_accesos_administrativos",
        no_debe_listar,
    )

    respuesta = _cliente(
        {"id": 2, "usuario": "otro", "rol": "admin"}
    ).get("/api/v1/auth/usuarios/acceso-administrativo")

    assert respuesta.status_code == 403
    assert respuesta.json()["detail"] == (
        "Solo la cuenta admin puede administrar este acceso"
    )


def test_username_admin_puede_conceder_acceso_sin_rol_admin(monkeypatch):
    llamada = {}
    evento = {}

    def actualizar(id_usuario, acceso, *, id_actor):
        llamada.update(
            id_usuario=id_usuario,
            acceso=acceso,
            id_actor=id_actor,
        )
        return {
            "estado": "actualizado",
            "usuario": "vendedor",
            "nombre": "Ada",
            "apellido": "Lovelace",
            "activo": True,
            "acceso_anterior": False,
            "acceso": True,
        }

    def registrar(_request, accion, *, id_usuario, detalle):
        evento.update(
            accion=accion,
            id_usuario=id_usuario,
            detalle=detalle,
        )

    monkeypatch.setattr(
        auth_api.usuario_model, "actualizar_acceso_administrativo", actualizar
    )
    monkeypatch.setattr(auth_api, "registrar_evento", registrar)

    respuesta = _cliente(
        {"id": 1, "usuario": "admin", "rol": "ventas"}
    ).put(
        "/api/v1/auth/usuarios/8/acceso-administrativo",
        json={"acceso": True},
    )

    assert respuesta.status_code == 200
    assert respuesta.json()["acceso"] is True
    assert respuesta.json()["nombre"] == "Ada"
    assert llamada == {"id_usuario": 8, "acceso": True, "id_actor": 1}
    assert evento["id_usuario"] == 1
    assert evento["detalle"]["id_usuario_objetivo"] == 8


def test_permiso_de_categoria_no_se_hereda_del_rol(monkeypatch):
    consultas = []

    def tiene_acceso(id_usuario):
        consultas.append(id_usuario)
        return False

    monkeypatch.setattr(
        deps.usuario_model, "tiene_acceso_administrativo", tiene_acceso
    )

    assert deps.puede_acceder_administrativa(
        {"id": 1, "usuario": "ADMIN", "rol": "ventas"}
    )
    assert not deps.puede_acceder_administrativa(
        {"id": 2, "usuario": "otro", "rol": "admin"}
    )
    assert consultas == [2]


def test_concesion_individual_habilita_una_cuenta_sin_rol_admin(monkeypatch):
    monkeypatch.setattr(
        deps.usuario_model,
        "tiene_acceso_administrativo",
        lambda id_usuario: id_usuario == 8,
    )

    assert deps.puede_acceder_administrativa(
        {"id": 8, "usuario": "vendedor", "rol": "ventas"}
    )
