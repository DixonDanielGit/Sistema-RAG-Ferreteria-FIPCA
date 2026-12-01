"""Comportamiento inicial de los grupos del menu de navegacion."""

from html.parser import HTMLParser

from jinja2 import Environment, FileSystemLoader

from app.config import RAIZ_PROYECTO


class _DetallesNav(HTMLParser):
    def __init__(self):
        super().__init__()
        self.abiertos = {}

    def handle_starttag(self, tag, attrs):
        if tag != "details":
            return
        atributos = dict(attrs)
        self.abiertos[atributos["id"]] = "open" in atributos


def test_submenus_se_muestran_cerrados_en_sus_vistas_activas():
    usuario = {
        "nombre": "Admin",
        "apellido": "Prueba",
        "rol": "admin",
        "permisos": [
            "usuarios:gestionar",
            "bitacora:consultar",
            "consultar_historial_busquedas_global",
        ],
    }
    plantilla = Environment(
        loader=FileSystemLoader(RAIZ_PROYECTO / "templates")
    ).get_template("_navbar.html")

    for vista, submenu_activo in (
        ("configuracion", "submenu-cuenta"),
        ("usuarios", "submenu-roles-usuarios"),
        ("bitacora", "submenu-actividad"),
    ):
        contenido = plantilla.render(usuario=usuario, activo=vista)
        parser = _DetallesNav()
        parser.feed(contenido)

        assert parser.abiertos
        assert all(not abierto for abierto in parser.abiertos.values())
        assert submenu_activo in parser.abiertos
        assert 'class="fipca-nav__grupo fipca-nav__grupo--activo"' in contenido
