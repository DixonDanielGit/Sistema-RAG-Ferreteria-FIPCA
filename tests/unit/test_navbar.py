"""Comportamiento inicial de los grupos y accesos del menu de navegacion."""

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


def test_configuracion_es_acceso_directo_y_otros_submenus_siguen_cerrados():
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

    for vista in ("configuracion", "usuarios", "bitacora"):
        contenido = plantilla.render(usuario=usuario, activo=vista)
        parser = _DetallesNav()
        parser.feed(contenido)

        assert parser.abiertos
        assert all(not abierto for abierto in parser.abiertos.values())

    contenido = plantilla.render(usuario=usuario, activo="configuracion")
    assert "submenu-cuenta" not in contenido
    contenido_normalizado = " ".join(contenido.split())
    assert (
        'href="/configuracion" data-tour="nav-configuracion" aria-current="page"'
        in contenido_normalizado
    )

    for vista, submenu_activo in (
        ("usuarios", "submenu-roles-usuarios"),
        ("bitacora", "submenu-actividad"),
    ):
        contenido = plantilla.render(usuario=usuario, activo=vista)
        parser = _DetallesNav()
        parser.feed(contenido)

        assert parser.abiertos
        assert all(not abierto for abierto in parser.abiertos.values())
        assert submenu_activo in parser.abiertos
