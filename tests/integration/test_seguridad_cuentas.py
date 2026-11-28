"""Pruebas de las defensas de cuenta y sesion de las fases de seguridad.

Cubren el freno de fuerza bruta, la revocacion de sesiones y las alertas.
"""

from __future__ import annotations

import pytest

def _cabecera(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _login(cliente, cuenta, password: str | None = None):
    return cliente.post(
        "/api/v1/auth/login",
        json={
            "identificador": cuenta["usuario"],
            "password": cuenta["password"] if password is None else password,
        },
    )


def _perfil(cuenta, **cambios) -> dict:
    datos = {
        "cedula": cuenta.get("cedula", "V-12345678"),
        "nombre": "Ana",
        "apellido": "Perez",
        "usuario": cuenta["usuario"],
    }
    datos.update(cambios)
    return datos


class TestFuerzaBruta:
    def test_bloquea_tras_cinco_intentos_fallidos(self, cliente, crear_cuenta):
        cuenta = crear_cuenta()

        for _ in range(5):
            assert _login(cliente, cuenta, "ClaveIncorrecta999").status_code == 401

        bloqueado = _login(cliente, cuenta, "ClaveIncorrecta999")

        assert bloqueado.status_code == 429
        assert bloqueado.headers["retry-after"] == "60"

    def test_un_acceso_correcto_limpia_los_fallos(self, cliente, crear_cuenta):
        cuenta = crear_cuenta()

        for _ in range(4):
            assert _login(cliente, cuenta, "ClaveIncorrecta999").status_code == 401

        assert _login(cliente, cuenta).status_code == 200

        for _ in range(4):
            assert _login(cliente, cuenta, "ClaveIncorrecta999").status_code == 401


class TestRevocacionDeSesiones:
    def test_logout_normal_revoca_todas_las_sesiones_y_permite_nuevo_login(
        self, cliente, crear_cuenta, token_de
    ):
        cuenta = crear_cuenta(password="ClaveActual123")
        token_portatil = token_de(cuenta)
        token_telefono = token_de(cuenta)

        cierre = cliente.post(
            "/api/v1/auth/logout",
            headers=_cabecera(token_portatil),
        )

        assert cierre.status_code == 200
        assert cliente.get(
            "/api/v1/auth/me", headers=_cabecera(token_portatil)
        ).status_code == 401
        assert cliente.get(
            "/api/v1/auth/me", headers=_cabecera(token_telefono)
        ).status_code == 401

        ingreso = _login(cliente, cuenta)
        assert ingreso.status_code == 200
        token_nuevo = ingreso.json()["access_token"]
        assert token_nuevo
        assert cliente.get(
            "/api/v1/auth/me", headers=_cabecera(token_nuevo)
        ).status_code == 200

    def test_el_cambio_de_clave_invalida_los_tokens_anteriores(
        self, cliente, crear_cuenta, token_de
    ):
        cuenta = crear_cuenta(password="ClaveActual123")
        token_viejo = token_de(cuenta)

        cambio = cliente.patch(
            "/api/v1/auth/me/password",
            json={
                "password_actual": "ClaveActual123",
                "password_nueva": "ClaveNueva2026",
                "password_confirmacion": "ClaveNueva2026",
            },
            headers=_cabecera(token_viejo),
        )

        assert cambio.status_code == 200
        token_nuevo = cambio.json()["access_token"]
        assert token_nuevo and token_nuevo != token_viejo

        assert cliente.get("/api/v1/auth/me", headers=_cabecera(token_viejo)).status_code == 401
        assert cliente.get("/api/v1/auth/me", headers=_cabecera(token_nuevo)).status_code == 200

    def test_cerrar_todas_las_sesiones_invalida_todos_los_tokens(
        self, cliente, crear_cuenta, token_de
    ):
        cuenta = crear_cuenta()
        primero = token_de(cuenta)
        segundo = token_de(cuenta)

        cierre = cliente.post(
            "/api/v1/auth/logout-todos", headers=_cabecera(primero)
        )

        assert cierre.status_code == 200
        assert cliente.get("/api/v1/auth/me", headers=_cabecera(primero)).status_code == 401
        assert cliente.get("/api/v1/auth/me", headers=_cabecera(segundo)).status_code == 401

class TestCambioDeDatosPersonales:
    def test_actualizar_datos_de_perfil_no_exige_otra_clave(
        self, cliente, crear_cuenta, token_de
    ):
        cuenta = crear_cuenta()
        token = token_de(cuenta)

        respuesta = cliente.put(
            "/api/v1/auth/me",
            json=_perfil(cuenta, nombre="Anabel"),
            headers=_cabecera(token),
        )

        assert respuesta.status_code == 200
        assert respuesta.json()["nombre"] == "Anabel"


class TestAlertas:
    def test_el_alta_de_un_admin_avisa_a_seguridad(
        self, cliente, crear_cuenta, token_de, monkeypatch
    ):
        admin = crear_cuenta(usuario="admin.alertas")
        token = token_de(admin)
        eventos: list[tuple[str, object]] = []

        def falso(accion, **datos):
            eventos.append((accion, datos.get("objetivo")))

        monkeypatch.setattr("app.api.v1.auth.alertas_service.notificar", falso)

        respuesta = cliente.post(
            "/api/v1/auth/register",
            json={
                "cedula": "V-22334455",
                "nombre": "Nueva",
                "apellido": "Admin",
                "usuario": "nueva.admin",
                "password": "ClaveSegura123",
                "rol": "admin",
                "password_confirmacion": admin["password"],
            },
            headers=_cabecera(token),
        )

        assert respuesta.status_code == 201
        assert any("administradora" in accion for accion, _ in eventos)

    def test_un_bloqueo_de_login_genera_alerta(
        self, cliente, crear_cuenta, monkeypatch
    ):
        cuenta = crear_cuenta()
        eventos: list[str] = []
        monkeypatch.setattr(
            "app.api.v1.auth.alertas_service.notificar",
            lambda accion, **datos: eventos.append(accion),
        )

        for _ in range(5):
            _login(cliente, cuenta, "ClaveIncorrecta999")
        bloqueado = _login(cliente, cuenta, "ClaveIncorrecta999")
        repetido = _login(cliente, cuenta, "ClaveIncorrecta999")

        assert bloqueado.status_code == 429
        assert repetido.status_code == 429
        assert any("bloqueo de login" in evento for evento in eventos)
        assert len(eventos) == 1
