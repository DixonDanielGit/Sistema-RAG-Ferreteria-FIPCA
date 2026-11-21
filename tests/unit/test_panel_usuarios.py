"""Regresion del panel de usuarios (Fase 0).

El atributo ``data-puede-asignar-admin`` vive en el ``<select>`` del rol, no en
el formulario. La version anterior lo leia desde ``formulario.dataset`` y, como
el formulario no lo tenia, ocultaba el rol Administrador incluso para un admin.
"""

from __future__ import annotations

from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]


def test_el_select_de_rol_declara_si_se_puede_asignar_admin() -> None:
    plantilla = (RAIZ / "templates" / "usuarios.html").read_text(encoding="utf-8")

    assert 'data-puede-asignar-admin="{{ \'1\' if usuario.rol == \'admin\' else \'0\' }}"' in plantilla


def test_el_js_lee_el_atributo_desde_el_select() -> None:
    guion = (RAIZ / "app" / "static" / "js" / "usuarios.js").read_text(
        encoding="utf-8"
    )

    assert "selector.dataset.puedeAsignarAdmin" in guion
    assert "formulario.dataset.puedeAsignarAdmin" not in guion
