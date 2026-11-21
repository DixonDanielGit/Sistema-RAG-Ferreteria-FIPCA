"""Pruebas de cambio voluntario y restablecimiento administrativo de claves."""

from __future__ import annotations

import pytest

from app.models import recuperacion as recuperacion_modelo


def _cabecera(cuenta, token_de):
    return {"Authorization": f"Bearer {token_de(cuenta)}"}


def _cambio(actual: str, nueva: str, confirmacion: str | None = None) -> dict:
    return {
        "password_actual": actual,
        "password_nueva": nueva,
        "password_confirmacion": nueva if confirmacion is None else confirmacion,
    }


def _login(cliente, cuenta, password: str | None = None):
    return cliente.post(
        "/api/v1/auth/login",
        json={
            "identificador": cuenta["usuario"],
            "password": cuenta["password"] if password is None else password,
        },
    )


@pytest.fixture
def otorgar_permiso(conexion_limpieza):
    """Concede una capacidad durante la prueba y la retira al terminar."""
    otorgados: list[tuple[str, str]] = []

    def _otorgar(rol: str, clave: str) -> None:
        with conexion_limpieza.cursor() as cur:
            cur.execute(
                """
                INSERT INTO rol_permiso (id_rol, id_permiso)
                SELECT r.id_rol, p.id_permiso
                  FROM rol r
                  CROSS JOIN permiso p
                 WHERE LOWER(r.nombre) = LOWER(%s)
                   AND p.clave = %s
                ON CONFLICT (id_rol, id_permiso) DO NOTHING
                """,
                (rol, clave),
            )
        otorgados.append((rol, clave))

    yield _otorgar

    with conexion_limpieza.cursor() as cur:
        for rol, clave in otorgados:
            cur.execute(
                """
                DELETE FROM rol_permiso rp
                 USING rol r, permiso p
                 WHERE rp.id_rol = r.id_rol
                   AND rp.id_permiso = p.id_permiso
                   AND LOWER(r.nombre) = LOWER(%s)
                   AND p.clave = %s
                """,
                (rol, clave),
            )


class TestCambioVoluntario:
    def test_cambia_la_clave_y_limpia_el_cambio_obligatorio(
        self, cliente, crear_cuenta, token_de, conexion_limpieza
    ):
        cuenta = crear_cuenta(
            usuario="temporal",
            password="ClaveActual123",
            debe_cambiar_clave=True,
        )
        headers = _cabecera(cuenta, token_de)

        respuesta = cliente.patch(
            "/api/v1/auth/me/password",
            json=_cambio("ClaveActual123", "ClaveNueva2026"),
            headers=headers,
        )

        assert respuesta.status_code == 200
        # El cambio de clave revoca los tokens anteriores: se usa el nuevo.
        nuevo_token = respuesta.json()["access_token"]
        headers = {"Authorization": f"Bearer {nuevo_token}"}
        estado = cliente.get("/api/v1/auth/me", headers=headers)
        assert estado.status_code == 200
        assert estado.json()["debe_cambiar_clave"] is False
        assert _login(cliente, cuenta, "ClaveNueva2026").status_code == 200
        assert _login(cliente, cuenta, "ClaveActual123").status_code == 401

        with conexion_limpieza.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) FROM bitacora WHERE accion LIKE 'contrasena actualizada%'"
            )
            assert cur.fetchone()[0] >= 1

    def test_rechaza_clave_actual_incorrecta(self, cliente, crear_cuenta, token_de):
        cuenta = crear_cuenta(password="ClaveActual123")

        respuesta = cliente.patch(
            "/api/v1/auth/me/password",
            json=_cambio("NoEsLaClave1", "ClaveNueva2026"),
            headers=_cabecera(cuenta, token_de),
        )

        assert respuesta.status_code == 400

    def test_rechaza_confirmacion_distinta(self, cliente, crear_cuenta, token_de):
        cuenta = crear_cuenta(password="ClaveActual123")

        respuesta = cliente.patch(
            "/api/v1/auth/me/password",
            json=_cambio("ClaveActual123", "ClaveNueva2026", "OtraClave2026"),
            headers=_cabecera(cuenta, token_de),
        )

        assert respuesta.status_code == 400

    def test_rechaza_repetir_la_clave_actual(self, cliente, crear_cuenta, token_de):
        cuenta = crear_cuenta(password="ClaveActual123")

        respuesta = cliente.patch(
            "/api/v1/auth/me/password",
            json=_cambio("ClaveActual123", "ClaveActual123"),
            headers=_cabecera(cuenta, token_de),
        )

        assert respuesta.status_code == 400

    def test_rechaza_clave_nueva_debil(self, cliente, crear_cuenta, token_de):
        cuenta = crear_cuenta(password="ClaveActual123")

        respuesta = cliente.patch(
            "/api/v1/auth/me/password",
            json=_cambio("ClaveActual123", "sololetras"),
            headers=_cabecera(cuenta, token_de),
        )

        assert respuesta.status_code == 422


class TestRestablecimientoAdmin:
    def test_genera_una_clave_temporal_y_obliga_al_cambio(
        self, cliente, crear_cuenta, token_de
    ):
        admin = crear_cuenta(usuario="admin.clave")
        objetivo = crear_cuenta(usuario="vendedor.clave", rol="ventas")

        respuesta = cliente.post(
            f"/api/v1/auth/usuarios/{objetivo['id']}/restablecer-password",
            json={},
            headers=_cabecera(admin, token_de),
        )

        assert respuesta.status_code == 200
        datos = respuesta.json()
        assert datos["debe_cambiar_clave"] is True
        assert len(datos["password_temporal"]) >= 8
        assert datos["usuario"]["debe_cambiar_clave"] is True
        assert _login(cliente, objetivo, objetivo["password"]).status_code == 401

        ingreso = _login(cliente, objetivo, datos["password_temporal"])
        assert ingreso.status_code == 200
        assert ingreso.json()["usuario"]["debe_cambiar_clave"] is True

    def test_acepta_una_clave_temporal_personalizada(
        self, cliente, crear_cuenta, token_de
    ):
        admin = crear_cuenta(usuario="admin.clave")
        objetivo = crear_cuenta(usuario="vendedor.clave", rol="ventas")

        respuesta = cliente.post(
            f"/api/v1/auth/usuarios/{objetivo['id']}/restablecer-password",
            json={"password_temporal": "Temporal2026"},
            headers=_cabecera(admin, token_de),
        )

        assert respuesta.status_code == 200
        assert respuesta.json()["password_temporal"] == "Temporal2026"
        assert _login(cliente, objetivo, "Temporal2026").status_code == 200

    def test_sin_permiso_no_puede_restablecer_una_cuenta(
        self, cliente, crear_cuenta, token_de
    ):
        objetivo = crear_cuenta(usuario="objetivo.clave", rol="ventas")
        vendedor = crear_cuenta(usuario="vendedor.clave", rol="ventas")

        respuesta = cliente.post(
            f"/api/v1/auth/usuarios/{objetivo['id']}/restablecer-password",
            json={},
            headers=_cabecera(vendedor, token_de),
        )

        assert respuesta.status_code == 403
        # La clave original sigue vigente: el rechazo no modifico la cuenta.
        assert _login(cliente, objetivo).status_code == 200

    def test_registra_el_restablecimiento_sin_exponer_la_clave(
        self, cliente, crear_cuenta, token_de, conexion_limpieza
    ):
        admin = crear_cuenta(usuario="admin.clave")
        objetivo = crear_cuenta(usuario="vendedor.clave", rol="ventas")

        respuesta = cliente.post(
            f"/api/v1/auth/usuarios/{objetivo['id']}/restablecer-password",
            json={},
            headers=_cabecera(admin, token_de),
        )
        assert respuesta.status_code == 200
        temporal = respuesta.json()["password_temporal"]

        with conexion_limpieza.cursor() as cur:
            cur.execute(
                """
                SELECT COUNT(*)
                  FROM bitacora
                 WHERE accion LIKE 'contrasena temporal asignada%'
                """
            )
            assert cur.fetchone()[0] >= 1
            # La clave temporal jamas debe quedar registrada en la auditoria.
            cur.execute(
                "SELECT COUNT(*) FROM bitacora WHERE accion LIKE %s",
                (f"%{temporal}%",),
            )
            assert cur.fetchone()[0] == 0

    def test_usuario_no_admin_no_puede_restablecer_una_cuenta_admin(
        self, cliente, crear_cuenta, token_de, otorgar_permiso
    ):
        otorgar_permiso("ventas", "usuarios:gestionar")
        admin = crear_cuenta(usuario="admin.clave")
        gestor = crear_cuenta(usuario="gestor.clave", rol="ventas")

        respuesta = cliente.post(
            f"/api/v1/auth/usuarios/{admin['id']}/restablecer-password",
            json={},
            headers=_cabecera(gestor, token_de),
        )

        assert respuesta.status_code == 403
        assert _login(cliente, admin).status_code == 200

    def test_invalida_los_enlaces_de_recuperacion_pendientes(
        self, cliente, crear_cuenta, token_de
    ):
        admin = crear_cuenta(usuario="admin.clave")
        objetivo = crear_cuenta(usuario="vendedor.clave", rol="ventas")
        recuperacion_modelo.crear(objetivo["id"], "a" * 64, 30)

        respuesta = cliente.post(
            f"/api/v1/auth/usuarios/{objetivo['id']}/restablecer-password",
            json={},
            headers=_cabecera(admin, token_de),
        )
        assert respuesta.status_code == 200

        pendientes = recuperacion_modelo.consultar_uno(
            """
            SELECT COUNT(*) AS total
              FROM tokens_recuperacion
             WHERE id_usuario = %s
               AND usado_en IS NULL
            """,
            (objetivo["id"],),
        )
        assert pendientes["total"] == 0


class TestNavegacionYCsrf:
    def test_login_expone_la_bandera_y_bloquea_pantallas_operativas(
        self, cliente, crear_cuenta
    ):
        cuenta = crear_cuenta(
            usuario="admin.temporal",
            debe_cambiar_clave=True,
        )

        ingreso = _login(cliente, cuenta)
        assert ingreso.status_code == 200
        assert ingreso.json()["usuario"]["debe_cambiar_clave"] is True

        for ruta in (
            "/dashboard",
            "/search",
            "/usuarios",
            "/roles",
            "/bitacora",
            "/configuracion",
        ):
            respuesta = cliente.get(ruta, follow_redirects=False)
            assert respuesta.status_code == 303
            assert respuesta.headers["location"] == "/perfil"

        assert cliente.get("/perfil").status_code == 200

    def test_al_cambiar_la_clave_se_desbloquean_las_pantallas(
        self, cliente, crear_cuenta, token_de
    ):
        cuenta = crear_cuenta(
            usuario="admin.temporal",
            password="ClaveActual123",
            debe_cambiar_clave=True,
        )
        headers = _cabecera(cuenta, token_de)
        assert cliente.get("/dashboard", follow_redirects=False).status_code == 303

        cambio = cliente.patch(
            "/api/v1/auth/me/password",
            json=_cambio("ClaveActual123", "ClaveNueva2026"),
            headers=headers,
        )
        assert cambio.status_code == 200

        assert cliente.get("/dashboard", follow_redirects=False).status_code == 200

    def test_el_cambio_con_cookie_exige_csrf(self, cliente, crear_cuenta):
        cuenta = crear_cuenta(
            usuario="admin.temporal",
            password="ClaveActual123",
        )
        assert _login(cliente, cuenta).status_code == 200

        respuesta = cliente.patch(
            "/api/v1/auth/me/password",
            json=_cambio("ClaveActual123", "ClaveNueva2026"),
        )

        assert respuesta.status_code == 403
