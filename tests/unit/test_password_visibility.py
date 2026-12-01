"""Cada campo de contraseña debe ofrecer el control de mostrar/ocultar."""

from pathlib import Path

import pytest


RAIZ_PROYECTO = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    "plantilla",
    ("configuracion.html", "login.html", "perfil.html", "usuarios.html"),
)
def test_todos_los_campos_password_tienen_control_de_visibilidad(plantilla):
    contenido = (
        RAIZ_PROYECTO / "templates" / plantilla
    ).read_text(encoding="utf-8")

    assert contenido.count('type="password"') == contenido.count(
        "data-ver-password"
    )
