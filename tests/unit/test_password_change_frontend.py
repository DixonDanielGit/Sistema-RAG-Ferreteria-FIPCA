"""El cambio de contraseña en Configuración usa AJAX y no recarga la vista."""

from pathlib import Path


RAIZ_PROYECTO = Path(__file__).resolve().parents[2]


def test_cambio_password_usa_api_y_no_navega_tras_el_exito():
    codigo = (
        RAIZ_PROYECTO / "app" / "static" / "js" / "perfil.js"
    ).read_text(encoding="utf-8")
    flujo = codigo.split("/* ------------------------- Cambio de contrasena", 1)[1]

    assert 'document.getElementById("form-password")' in flujo
    assert 'window.Fipca.pedir("/api/v1/auth/me/password"' in flujo
    assert 'metodo: "PATCH"' in flujo
    assert "evento.preventDefault();" in flujo
    assert "await window.Fipca.aviso(" in flujo
    assert "window.location.assign" not in flujo


def test_perfil_no_detiene_seguridad_si_panel_perfil_no_se_renderiza():
    codigo = (
        RAIZ_PROYECTO / "app" / "static" / "js" / "perfil.js"
    ).read_text(encoding="utf-8")

    assert "].filter(Boolean);" in codigo
    assert "var botonAbrirModal = document.getElementById" in codigo
    assert "if (botonAbrirModal)" in codigo
