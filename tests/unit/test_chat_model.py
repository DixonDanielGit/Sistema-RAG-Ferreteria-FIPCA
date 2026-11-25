from app.models import chat


def test_literales_de_retencion():
    assert chat.MAXIMO_CONVERSACIONES == 50
    assert chat.MAXIMO_MENSAJES == 500


def test_rechaza_usuario_invalido():
    for accion in (
        lambda: chat.listar(0),
        lambda: chat.crear(0, "Ventas"),
        lambda: chat.obtener(0, 1),
        lambda: chat.agregar_mensaje(0, 1, "usuario", "Hola"),
        lambda: chat.eliminar(0, 1),
    ):
        try:
            accion()
        except ValueError:
            continue
        raise AssertionError("Se aceptó un usuario invalido")
