"""Pruebas de integracion de la interfaz web (Adenda 1).

Verifican el contrato que el navegador necesita: HTML con formularios, cookie
de sesion ``HttpOnly``, redirecciones cuando no hay sesion y escape de HTML en
las plantillas.
"""

from __future__ import annotations

import pytest

from app.config import get_settings


@pytest.fixture
def navegador(cliente):
    """Cliente sin cookies heredadas de otras pruebas."""
    cliente.cookies.clear()
    yield cliente
    cliente.cookies.clear()


def _entrar(navegador, cuenta) -> None:
    respuesta = navegador.post(
        "/api/v1/auth/login",
        json={"identificador": cuenta["usuario"], "password": cuenta["password"]},
    )
    assert respuesta.status_code == 200, respuesta.text


class TestPaginaDeLogin:
    def test_responde_html_con_el_formulario(self, navegador):
        respuesta = navegador.get("/login")

        assert respuesta.status_code == 200
        assert "text/html" in respuesta.headers["content-type"]
        assert 'id="form-login"' in respuesta.text
        assert 'name="identificador"' in respuesta.text
        assert 'name="password"' in respuesta.text

    def test_muestra_la_vigencia_real_de_la_sesion(self, navegador):
        respuesta = navegador.get("/login")
        config = get_settings()

        if config.jwt_expiracion_minutos > 0:
            assert (
                f"La sesión expira automáticamente a las "
                f"{config.vigencia_sesion_texto}"
            ) in respuesta.text
        else:
            assert "La sesión expira al cerrar el navegador" in respuesta.text

    def test_publica_la_cookie_csrf(self, navegador):
        respuesta = navegador.get("/login")
        csrf = respuesta.cookies.get("csrf_token")

        assert csrf is not None
        assert len(csrf) >= 40
        assert csrf in respuesta.text

    def test_carga_los_estilos_y_scripts_propios(self, navegador):
        respuesta = navegador.get("/login")
        assert "/static/css/estilos.css" in respuesta.text
        assert "/static/css/tour-custom.css" in respuesta.text
        assert "/static/vendor/driver.css" in respuesta.text
        assert "/static/vendor/driver.js.iife.js" in respuesta.text
        assert "/static/js/tour-steps.js" in respuesta.text
        assert "/static/js/tour-manager.js" in respuesta.text
        assert "/static/js/login.js" in respuesta.text
        assert "/static/vendor/sweetalert2.min.css" in respuesta.text
        assert "/static/vendor/sweetalert2.all.min.js" in respuesta.text
        assert 'data-tour-start="login"' in respuesta.text
        assert 'data-tour="login-usuario"' in respuesta.text

    def test_incluye_el_loader_global_en_las_vistas_publicas(self, navegador):
        respuesta = navegador.get("/login")

        assert respuesta.status_code == 200
        assert 'id="loader-vista"' in respuesta.text
        assert 'role="status"' in respuesta.text
        assert 'aria-busy="true"' in respuesta.text
        assert 'aria-atomic="true" hidden' not in respuesta.text

    def test_no_hay_vistas_de_recuperacion_por_correo(self, navegador):
        assert navegador.get("/recuperar").status_code == 404
        assert navegador.get("/restablecer").status_code == 404

    def test_no_expone_ningun_token_de_sesion(self, navegador):
        respuesta = navegador.get("/login")
        assert "access_token" not in respuesta.text
        assert "Bearer" not in respuesta.text

    def test_el_tema_se_aplica_antes_de_pintar(self, navegador):
        respuesta = navegador.get("/login")
        # El script debe estar en el <head>, antes de la hoja de estilos.
        posicion_script = respuesta.text.find("fipca-tema")
        posicion_css = respuesta.text.find("estilos.css")
        assert -1 < posicion_script < posicion_css

    def test_ofrece_modo_claro_y_oscuro(self, navegador):
        respuesta = navegador.get("/login")
        assert "data-tema-toggle" in respuesta.text
        assert "fipca-tema__luna" in respuesta.text


class TestSesionWeb:
    def test_el_login_deja_una_cookie_httponly(self, navegador, crear_cuenta):
        cuenta = crear_cuenta()

        respuesta = navegador.post(
            "/api/v1/auth/login",
            json={"identificador": cuenta["usuario"], "password": cuenta["password"]},
        )

        assert respuesta.status_code == 200
        galletas = " ".join(respuesta.headers.get_list("set-cookie")).lower()
        assert "access_token=" in galletas
        assert "httponly" in galletas
        assert "samesite=lax" in galletas
        assert "path=/" in galletas
        assert navegador.cookies.get("access_token")

    def test_la_cookie_no_se_marca_secure_en_desarrollo(self, navegador, crear_cuenta):
        cuenta = crear_cuenta()
        respuesta = navegador.post(
            "/api/v1/auth/login",
            json={"identificador": cuenta["usuario"], "password": cuenta["password"]},
        )
        galletas = " ".join(respuesta.headers.get_list("set-cookie")).lower()
        assert "secure" not in galletas

    def test_el_panel_redirige_sin_sesion(self, navegador):
        respuesta = navegador.get("/dashboard", follow_redirects=False)

        assert respuesta.status_code == 303
        assert respuesta.headers["location"] == "/login"

    def test_centro_notificaciones_es_solo_para_administradores(
        self, navegador, crear_cuenta
    ):
        sin_sesion = navegador.get("/notificaciones", follow_redirects=False)
        admin = crear_cuenta(usuario="admin.web.notificaciones")
        _entrar(navegador, admin)
        pagina = navegador.get("/notificaciones")
        navegador.cookies.clear()
        vendedor = crear_cuenta(
            usuario="ventas.web.notificaciones", rol="ventas"
        )
        _entrar(navegador, vendedor)
        sin_permiso = navegador.get("/notificaciones", follow_redirects=False)

        assert sin_sesion.status_code == 303
        assert sin_sesion.headers["location"] == "/login"
        assert pagina.status_code == 200
        assert "Notificaciones" in pagina.text
        assert 'data-tour-start="notificaciones"' in pagina.text
        assert "/static/js/notificaciones-pagina.js" in pagina.text
        assert sin_permiso.status_code == 303
        assert sin_permiso.headers["location"] == "/dashboard"

    def test_el_panel_muestra_el_nombre_con_sesion(self, navegador, crear_cuenta):
        cuenta = crear_cuenta(nombre="Ana")
        _entrar(navegador, cuenta)

        respuesta = navegador.get("/dashboard")

        assert respuesta.status_code == 200
        assert 'id="loader-vista"' in respuesta.text
        assert "Ana" in respuesta.text

    def test_con_sesion_el_login_lleva_al_buscador(self, navegador, crear_cuenta):
        _entrar(navegador, crear_cuenta())
        respuesta = navegador.get("/login", follow_redirects=False)

        assert respuesta.status_code == 303
        assert respuesta.headers["location"] == "/search"

    def test_login_navega_al_buscador_tras_autenticarse(self, navegador):
        javascript = navegador.get("/static/js/login.js").text

        assert 'Fipca.navegar("/search", true);' in javascript

    def test_chartjs_se_sirve_desde_el_bundle_local(self, navegador):
        respuesta = navegador.get("/static/vendor/chart.umd.min.js")

        assert respuesta.status_code == 200
        assert "javascript" in respuesta.headers["content-type"]
        assert len(respuesta.content) > 100_000

    def test_el_logout_borra_las_cookies(self, navegador, crear_cuenta):
        _entrar(navegador, crear_cuenta())
        csrf = navegador.cookies.get("csrf_token")

        respuesta = navegador.post(
            "/api/v1/auth/logout",
            json={},
            headers={"X-CSRF-Token": csrf},
        )

        assert respuesta.status_code == 200
        assert navegador.cookies.get("access_token") is None

    def test_la_raiz_lleva_al_login_en_un_navegador(self, navegador):
        respuesta = navegador.get("/", headers={"Accept": "text/html"}, follow_redirects=False)
        assert respuesta.status_code == 303
        assert respuesta.headers["location"] == "/login"

    def test_la_raiz_sigue_siendo_json_para_la_api(self, navegador):
        respuesta = navegador.get("/")
        assert respuesta.status_code == 200
        assert respuesta.json()["sistema"]


class TestEscapeDeHtml:
    def test_el_nombre_de_la_cuenta_no_se_interpreta_como_html(self, navegador, crear_cuenta):
        cuenta = crear_cuenta(nombre="<script>alert(1)</script>")
        _entrar(navegador, cuenta)

        html = navegador.get("/dashboard").text

        assert "<script>alert(1)</script>" not in html
        assert "&lt;script&gt;" in html

