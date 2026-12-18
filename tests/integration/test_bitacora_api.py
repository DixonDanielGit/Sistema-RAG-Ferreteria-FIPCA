"""Pruebas del visor de bitacora (RF-05.2)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.models import bitacora

pytestmark = pytest.mark.usefixtures("usuarios_limpios")

RUTA = "/api/v1/bitacora"
LOGIN = "/api/v1/auth/login"


def _cabecera(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _login_web(cliente, cuenta: dict) -> None:
    respuesta = cliente.post(
        LOGIN,
        json={"identificador": cuenta["usuario"], "password": cuenta["password"]},
    )
    assert respuesta.status_code == 200, respuesta.text


def _registrar_eventos(cuenta: dict) -> None:
    bitacora.registrar(
        id_usuario=cuenta["id"],
        accion="alta de producto de prueba",
        ip="10.0.0.1",
        modulo="inventario",
    )
    bitacora.registrar(
        id_usuario=cuenta["id"],
        accion="consulta de permisos del sistema",
        ip="10.0.0.2",
        modulo="auth",
    )


class TestPermisos:
    def test_admin_puede_consultar(self, cliente, crear_cuenta, token_de):
        cuenta = crear_cuenta(rol="admin")
        _registrar_eventos(cuenta)
        respuesta = cliente.get(RUTA, headers=_cabecera(token_de(cuenta)))

        assert respuesta.status_code == 200
        eventos = respuesta.json()
        assert isinstance(eventos, list)
        acciones = [evento["accion"] for evento in eventos]
        assert "alta de producto de prueba" in acciones
        assert all("consulta de permisos del sistema" not in a for a in acciones)
        assert {"id_bitacora", "fecha", "hora", "accion"} <= set(eventos[0])

    def test_rol_sin_capacidad_recibe_403(self, cliente, crear_cuenta, token_de):
        cuenta = crear_cuenta(rol="ventas")
        respuesta = cliente.get(RUTA, headers=_cabecera(token_de(cuenta)))

        assert respuesta.status_code == 403
        eventos = bitacora.listar(limite=10)
        assert any(
            evento["modulo"] == "bitacora" and "403" in evento["accion"]
            for evento in eventos
        )

    def test_sin_sesion_recibe_401(self, cliente):
        respuesta = cliente.get(RUTA)

        assert respuesta.status_code == 401

    def test_capacidad_disponible_para_asignar_en_roles(
        self, cliente, crear_cuenta, token_de
    ):
        cuenta = crear_cuenta(rol="admin")
        respuesta = cliente.get(
            "/api/v1/auth/roles/permisos", headers=_cabecera(token_de(cuenta))
        )

        assert respuesta.status_code == 200
        assert "bitacora:consultar" in [
            permiso["clave"] for permiso in respuesta.json()
        ]


class TestFiltros:
    def test_filtra_por_modulo(self, cliente, crear_cuenta, token_de):
        cuenta = crear_cuenta(rol="admin")
        token = token_de(cuenta)
        _registrar_eventos(cuenta)

        respuesta = cliente.get(
            RUTA, params={"modulo": "inventario"}, headers=_cabecera(token)
        )

        assert respuesta.status_code == 200
        assert [evento["accion"] for evento in respuesta.json()] == [
            "alta de producto de prueba"
        ]

    def test_filtra_por_usuario(self, cliente, crear_cuenta, token_de):
        cuenta = crear_cuenta(rol="admin")
        token = token_de(cuenta)
        _registrar_eventos(cuenta)

        respuesta = cliente.get(
            RUTA, params={"usuario": "super"}, headers=_cabecera(token)
        )

        assert respuesta.status_code == 200
        assert len(respuesta.json()) == 1

    def test_filtra_por_ip(self, cliente, crear_cuenta, token_de):
        cuenta = crear_cuenta(rol="admin")
        token = token_de(cuenta)
        _registrar_eventos(cuenta)

        respuesta = cliente.get(
            RUTA, params={"ip": "10.0.0.2"}, headers=_cabecera(token)
        )

        assert respuesta.status_code == 200
        assert respuesta.json() == []
        assert any(
            evento["accion"] == "consulta de permisos del sistema"
            for evento in bitacora.listar(limite=10)
        )

    def test_apertura_de_catalogo_se_guarda_pero_no_se_muestra(
        self, cliente, crear_cuenta, token_de
    ):
        cuenta = crear_cuenta(rol="admin")
        token = token_de(cuenta)
        accion = "apertura de catalogo original: PANAMERICANA.pdf"
        bitacora.registrar(
            id_usuario=cuenta["id"],
            accion=accion,
            modulo="inventario",
        )

        respuesta = cliente.get(RUTA, headers=_cabecera(token))

        assert respuesta.status_code == 200
        assert all(evento["accion"] != accion for evento in respuesta.json())
        assert any(
            evento["accion"] == accion for evento in bitacora.listar(limite=10)
        )

    def test_pregunta_al_chat_se_muestra_en_la_bitacora(
        self, cliente, crear_cuenta, token_de
    ):
        cuenta = crear_cuenta(rol="admin")
        token = token_de(cuenta)
        accion = 'Se le preguntó al chatbot "¿Cuánto stock hay?"'
        bitacora.registrar(
            id_usuario=cuenta["id"],
            accion=accion,
            modulo="chat",
        )

        respuesta = cliente.get(RUTA, headers=_cabecera(token))

        assert respuesta.status_code == 200
        assert accion in [evento["accion"] for evento in respuesta.json()]

    def test_pregunta_administrativa_se_guarda_pero_se_oculta_a_roles_admin(
        self, cliente, crear_cuenta, token_de
    ):
        cuenta = crear_cuenta(rol="admin")
        token = token_de(cuenta)
        accion = (
            'Se le preguntó al chatbot "Dame una lista de productos '
            'que se vendieron ayer"'
        )
        bitacora.registrar(
            id_usuario=cuenta["id"],
            accion=accion,
            modulo="chat",
            detalle={
                "intencion": "ventas_ayer_administrativa",
                "modo_administrativo": True,
            },
        )
        accion_historica = (
            'Se le preguntó al chatbot "Dame una lista de productos '
            'que se vendieron ayer"'
        )
        bitacora.registrar(
            id_usuario=cuenta["id"],
            accion=accion_historica,
            modulo="chat",
            detalle={"intencion": "ventas_ayer_administrativa"},
        )

        respuesta = cliente.get(RUTA, headers=_cabecera(token))

        assert respuesta.status_code == 200
        visibles = [evento["accion"] for evento in respuesta.json()]
        assert accion not in visibles
        assert accion_historica not in visibles
        almacenadas = {
            evento["accion"]
            for evento in bitacora.listar(
                limite=500,
                incluir_eventos_administrativos=True,
            )
        }
        assert {accion, accion_historica} <= almacenadas

    def test_filtra_por_fechas(self, cliente, crear_cuenta, token_de):
        cuenta = crear_cuenta(rol="admin")
        token = token_de(cuenta)
        _registrar_eventos(cuenta)
        hoy = date.today()

        respuesta = cliente.get(
            RUTA,
            params={
                "desde": (hoy - timedelta(days=1)).isoformat(),
                "hasta": (hoy + timedelta(days=1)).isoformat(),
            },
            headers=_cabecera(token),
        )
        assert respuesta.status_code == 200
        assert respuesta.json()

        vacia = cliente.get(
            RUTA, params={"hasta": "2000-01-01"}, headers=_cabecera(token)
        )
        assert vacia.status_code == 200
        assert vacia.json() == []

    def test_orden_descendente(self, cliente, crear_cuenta, token_de):
        cuenta = crear_cuenta(rol="admin")
        token = token_de(cuenta)
        _registrar_eventos(cuenta)

        respuesta = cliente.get(
            RUTA, params={"limite": 10}, headers=_cabecera(token)
        )

        assert respuesta.status_code == 200
        eventos = respuesta.json()
        assert eventos[0]["accion"] == "alta de producto de prueba"

    def test_limite_predeterminado_de_diez_solo_muestra_modificaciones(
        self, cliente, crear_cuenta, token_de
    ):
        cuenta = crear_cuenta(rol="admin")
        token = token_de(cuenta)
        for indice in range(15):
            bitacora.registrar(
                id_usuario=cuenta["id"],
                accion=f"alta de producto {indice}",
                modulo="inventario",
            )

        respuesta = cliente.get(RUTA, headers=_cabecera(token))

        assert respuesta.status_code == 200
        eventos = respuesta.json()
        assert len(eventos) == 10
        assert all(evento["accion"].startswith("alta de producto") for evento in eventos)

    def test_lista_modulos(self, cliente, crear_cuenta, token_de):
        cuenta = crear_cuenta(rol="admin")
        token = token_de(cuenta)
        _registrar_eventos(cuenta)

        respuesta = cliente.get(RUTA + "/modulos", headers=_cabecera(token))

        assert respuesta.status_code == 200
        modulos = respuesta.json()
        assert "inventario" in modulos
        assert "auth" not in modulos


class TestValidacion:
    def test_fechas_invertidas(self, cliente, crear_cuenta, token_de):
        cuenta = crear_cuenta(rol="admin")
        token = token_de(cuenta)

        respuesta = cliente.get(
            RUTA,
            params={"desde": "2026-11-05", "hasta": "2026-11-01"},
            headers=_cabecera(token),
        )

        assert respuesta.status_code == 400

    @pytest.mark.parametrize("limite", [0, -1, 501])
    def test_limite_fuera_de_rango(
        self, cliente, crear_cuenta, token_de, limite
    ):
        cuenta = crear_cuenta(rol="admin")
        token = token_de(cuenta)

        respuesta = cliente.get(
            RUTA, params={"limite": limite}, headers=_cabecera(token)
        )

        assert respuesta.status_code == 422

    def test_no_permite_escritura(self, cliente, crear_cuenta, token_de):
        cuenta = crear_cuenta(rol="admin")
        token = token_de(cuenta)

        assert (
            cliente.post(RUTA, headers=_cabecera(token), json={}).status_code
            == 405
        )
        assert cliente.delete(RUTA, headers=_cabecera(token)).status_code == 405


class TestVistaWeb:
    def test_admin_ve_la_pagina(self, cliente, crear_cuenta):
        cuenta = crear_cuenta(rol="admin")
        _login_web(cliente, cuenta)

        respuesta = cliente.get("/bitacora")

        assert respuesta.status_code == 200
        assert "Bitácora" in respuesta.text
        assert 'id="submenu-actividad"' in respuesta.text
        assert 'href="/bitacora"' in respuesta.text
        assert 'href="/historial-busquedas"' in respuesta.text
        assert "Detalle" not in respuesta.text

    def test_rol_sin_capacidad_redirige_al_panel(self, cliente, crear_cuenta):
        cuenta = crear_cuenta(rol="ventas")
        _login_web(cliente, cuenta)

        respuesta = cliente.get("/bitacora", follow_redirects=False)

        assert respuesta.status_code == 303
        assert respuesta.headers["location"] == "/dashboard"

    def test_sin_sesion_redirige_al_login(self, cliente):
        respuesta = cliente.get("/bitacora", follow_redirects=False)

        assert respuesta.status_code == 303
        assert respuesta.headers["location"] == "/login"
