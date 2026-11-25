from app.models import chat


class _CursorFalso:
    def __init__(self):
        self.filas = []
        self.consultas = []
        self.siguiente_id = 100

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, consulta, parametros):
        self.consultas.append((consulta, parametros))
        if "SELECT titulo" in consulta:
            self.filas.append({"titulo": "Nueva conversacion"})
        elif "INSERT INTO chat_mensajes" in consulta:
            id_mensaje = self.siguiente_id
            self.siguiente_id += 1
            self.filas.append(
                {
                    "id_mensaje": id_mensaje,
                    "rol": parametros[1],
                    "contenido": parametros[2],
                    "creado_en": "2026-11-25T00:00:00+00:00",
                }
            )

    def fetchone(self):
        return self.filas.pop(0)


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
        lambda: chat.eliminar_varias(0, [1]),
    ):
        try:
            accion()
        except ValueError:
            continue
        raise AssertionError("Se aceptó un usuario invalido")


def test_guarda_interaccion_completa_y_actualiza_solo_conversacion_propietaria(
    monkeypatch,
):
    cursor = _CursorFalso()
    monkeypatch.setattr(chat, "cursor_usuarios", lambda: cursor)

    mensajes = chat.guardar_interaccion(
        12,
        45,
        "  ¿Cuánto   se vendió hoy? ",
        " Venta ficticia: $387.50 ",
    )

    assert [mensaje["rol"] for mensaje in mensajes] == ["usuario", "asistente"]
    assert [mensaje["contenido"] for mensaje in mensajes] == [
        "¿Cuánto se vendió hoy?",
        "Venta ficticia: $387.50",
    ]
    assert cursor.consultas[0][1] == (12, 45)
    assert cursor.consultas[-2][1] == (
        "¿Cuánto se vendió hoy?",
        45,
        12,
    )


def test_eliminar_varias_no_elimina_si_falta_alguna_conversacion(monkeypatch):
    class CursorDeEliminacion:
        def __init__(self):
            self.consultas = []

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, consulta, parametros):
            self.consultas.append((consulta, parametros))

        def fetchall(self):
            return [{"id_conversacion": 8}]

    cursor = CursorDeEliminacion()
    monkeypatch.setattr(chat, "cursor_usuarios", lambda: cursor)

    eliminadas = chat.eliminar_varias(17, [8, 9])

    assert eliminadas is None
    assert len(cursor.consultas) == 1
    assert cursor.consultas[0][1] == (17, [8, 9])


def test_eliminar_varias_borra_todas_las_conversaciones_propias(monkeypatch):
    class CursorDeEliminacion:
        def __init__(self):
            self.consultas = []
            self.filas = []

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, consulta, parametros):
            self.consultas.append((consulta, parametros))
            self.filas = [
                {"id_conversacion": 8},
                {"id_conversacion": 9},
            ]

        def fetchall(self):
            return self.filas

    cursor = CursorDeEliminacion()
    monkeypatch.setattr(chat, "cursor_usuarios", lambda: cursor)

    eliminadas = chat.eliminar_varias(17, [9, 8])

    assert eliminadas == [8, 9]
    assert len(cursor.consultas) == 2
    assert all(consulta[1] == (17, [8, 9]) for consulta in cursor.consultas)
    assert all("id_usuario = %s" in consulta[0] for consulta in cursor.consultas)


def test_eliminar_varias_rechaza_ids_repetidos():
    try:
        chat.eliminar_varias(17, [8, 8])
    except ValueError:
        pass
    else:
        raise AssertionError("Se aceptaron identificadores repetidos")
