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
                    "exportacion_disponible": parametros[3],
                    "modo_administrativo": parametros[4],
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
        lambda: chat.eliminar_mensaje(0, 1, 1),
        lambda: chat.eliminar_mensajes_seleccionados(0, 1, [1]),
        lambda: chat.vaciar_mensajes(0, 1),
        lambda: chat.eliminar(0, 1),
        lambda: chat.eliminar_varias(0, [1]),
    ):
        try:
            accion()
        except ValueError:
            continue
        raise AssertionError("Se aceptó un usuario invalido")


def test_eliminar_mensaje_se_limita_a_conversacion_propietaria(monkeypatch):
    class CursorDeEliminacion:
        def __init__(self):
            self.consultas = []

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, consulta, parametros):
            self.consultas.append((consulta, parametros))

        def fetchone(self):
            if len(self.consultas) == 1:
                return {
                    "id_mensaje": 42,
                    "rol": "asistente",
                    "contenido": "Respuesta",
                }
            return None

    cursor = CursorDeEliminacion()
    monkeypatch.setattr(chat, "cursor_usuarios", lambda: cursor)

    eliminado = chat.eliminar_mensaje(17, 8, 42)

    assert eliminado == {"id_mensaje": 42, "rol": "asistente"}
    assert len(cursor.consultas) == 1
    consulta, parametros = cursor.consultas[0]
    assert "c.id_usuario = %s" in consulta
    assert "c.id_conversacion = %s" in consulta
    assert "m.id_mensaje = %s" in consulta
    assert "m.rol IN ('usuario', 'asistente')" in consulta
    assert parametros == (17, 8, 42)


def test_eliminar_mensaje_no_encuentra_mensajes_ajenos(monkeypatch):
    class CursorDeEliminacion:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, _consulta, _parametros):
            pass

        def fetchone(self):
            return None

    monkeypatch.setattr(chat, "cursor_usuarios", lambda: CursorDeEliminacion())

    assert chat.eliminar_mensaje(17, 8, 42) is None


def test_eliminar_mensaje_rechaza_identificadores_no_positivos(monkeypatch):
    consultas = []

    def abrir_cursor():
        consultas.append(True)
        raise AssertionError("No debe consultar la BD")

    monkeypatch.setattr(chat, "cursor_usuarios", abrir_cursor)
    for id_conversacion, id_mensaje in ((0, 1), (1, 0)):
        try:
            chat.eliminar_mensaje(17, id_conversacion, id_mensaje)
        except ValueError:
            continue
        raise AssertionError("Se acepto un identificador no positivo")
    assert consultas == []


def test_eliminar_mensajes_seleccionados_borra_todos_y_actualiza_titulo(monkeypatch):
    class CursorDeEliminacion:
        def __init__(self):
            self.consultas = []
            self.consulta_actual = ""

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, consulta, parametros):
            self.consulta_actual = consulta
            self.consultas.append((consulta, parametros))

        def fetchone(self):
            if "SELECT id_conversacion" in self.consulta_actual:
                return {"id_conversacion": 8}
            if "SELECT titulo" in self.consulta_actual:
                return {"titulo": "Pregunta inicial"}
            if "SELECT contenido" in self.consulta_actual:
                return {"contenido": "Pregunta restante"}
            return None

        def fetchall(self):
            if "SELECT id_mensaje, rol, contenido" in self.consulta_actual:
                return [
                    {
                        "id_mensaje": 42,
                        "rol": "usuario",
                        "contenido": "Pregunta inicial",
                    },
                    {
                        "id_mensaje": 43,
                        "rol": "asistente",
                        "contenido": "Respuesta",
                    },
                ]
            if "DELETE FROM chat_mensajes" in self.consulta_actual:
                return [{"id_mensaje": 43}, {"id_mensaje": 42}]
            return []

    cursor = CursorDeEliminacion()
    monkeypatch.setattr(chat, "cursor_usuarios", lambda: cursor)

    eliminados = chat.eliminar_mensajes_seleccionados(17, 8, [42, 43])

    assert eliminados == [42, 43]
    assert len(cursor.consultas) == 6
    consulta_bloqueo, parametros_bloqueo = cursor.consultas[0]
    assert "id_usuario = %s" in consulta_bloqueo
    assert "FOR UPDATE" in consulta_bloqueo
    assert parametros_bloqueo == (17, 8)
    consulta_seleccion, parametros_seleccion = cursor.consultas[1]
    assert "id_mensaje = ANY(%s)" in consulta_seleccion
    assert "rol IN ('usuario', 'asistente')" in consulta_seleccion
    assert "FOR UPDATE" in consulta_seleccion
    assert parametros_seleccion == (8, [42, 43])
    consulta_borrado, parametros_borrado = cursor.consultas[2]
    assert "DELETE FROM chat_mensajes" in consulta_borrado
    assert parametros_borrado == (8, [42, 43])
    assert cursor.consultas[5][1] == (
        "Pregunta restante",
        8,
        17,
    )


def test_eliminar_mensajes_seleccionados_no_borra_parcialmente(monkeypatch):
    class CursorDeEliminacion:
        def __init__(self):
            self.consultas = []
            self.consulta_actual = ""

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, consulta, parametros):
            self.consulta_actual = consulta
            self.consultas.append((consulta, parametros))

        def fetchone(self):
            return {"id_conversacion": 8}

        def fetchall(self):
            return [{"id_mensaje": 42, "rol": "usuario", "contenido": "Pregunta"}]

    cursor = CursorDeEliminacion()
    monkeypatch.setattr(chat, "cursor_usuarios", lambda: cursor)

    assert chat.eliminar_mensajes_seleccionados(17, 8, [42, 43]) is None
    assert len(cursor.consultas) == 2
    assert all(
        "DELETE FROM chat_mensajes" not in consulta
        for consulta, _ in cursor.consultas
    )


def test_eliminar_mensajes_seleccionados_rechaza_ids_repetidos():
    try:
        chat.eliminar_mensajes_seleccionados(17, 8, [42, 42])
    except ValueError:
        pass
    else:
        raise AssertionError("Se aceptaron identificadores repetidos")


def test_vaciar_mensajes_se_limita_a_conversacion_propietaria(monkeypatch):
    class CursorDeVaciado:
        def __init__(self):
            self.consultas = []

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, consulta, parametros):
            self.consultas.append((consulta, parametros))

        def fetchone(self):
            return {"id_conversacion": 8}

        def fetchall(self):
            return [{"id_mensaje": 42}, {"id_mensaje": 43}]

    cursor = CursorDeVaciado()
    monkeypatch.setattr(chat, "cursor_usuarios", lambda: cursor)

    cantidad = chat.vaciar_mensajes(17, 8)

    assert cantidad == 2
    assert len(cursor.consultas) == 3
    consulta_bloqueo, parametros_bloqueo = cursor.consultas[0]
    assert "id_usuario = %s" in consulta_bloqueo
    assert "FOR UPDATE" in consulta_bloqueo
    assert parametros_bloqueo == (17, 8)
    consulta_borrado, parametros_borrado = cursor.consultas[1]
    assert "DELETE FROM chat_mensajes" in consulta_borrado
    assert "rol" not in consulta_borrado
    assert parametros_borrado == (8,)
    consulta_actualizacion, parametros_actualizacion = cursor.consultas[2]
    assert "SET titulo = %s" in consulta_actualizacion
    assert "actualizada_en = clock_timestamp()" in consulta_actualizacion
    assert parametros_actualizacion == ("Nueva conversacion", 8, 17)


def test_vaciar_mensajes_no_encuentra_conversaciones_ajenas(monkeypatch):
    class CursorDeVaciado:
        def __init__(self):
            self.consultas = []

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, consulta, parametros):
            self.consultas.append((consulta, parametros))

        def fetchone(self):
            return None

    cursor = CursorDeVaciado()
    monkeypatch.setattr(chat, "cursor_usuarios", lambda: cursor)

    assert chat.vaciar_mensajes(17, 8) is None
    assert len(cursor.consultas) == 1


def test_vaciar_mensajes_rechaza_id_no_positivo(monkeypatch):
    consultas = []

    def abrir_cursor():
        consultas.append(True)
        raise AssertionError("No debe consultar la BD")

    monkeypatch.setattr(chat, "cursor_usuarios", abrir_cursor)
    try:
        chat.vaciar_mensajes(17, 0)
    except ValueError:
        pass
    else:
        raise AssertionError("Se acepto un identificador no positivo")
    assert consultas == []


def test_eliminar_pregunta_actualiza_el_titulo_si_era_el_titulo(monkeypatch):
    class CursorDeEliminacion:
        def __init__(self):
            self.consultas = []

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, consulta, parametros):
            self.consultas.append((consulta, parametros))

        def fetchone(self):
            if len(self.consultas) == 1:
                return {
                    "id_mensaje": 42,
                    "rol": "usuario",
                    "contenido": "Pregunta inicial",
                }
            if len(self.consultas) == 2:
                return {"titulo": "Pregunta inicial"}
            if len(self.consultas) == 3:
                return {"contenido": "Otra pregunta"}
            return None

    cursor = CursorDeEliminacion()
    monkeypatch.setattr(chat, "cursor_usuarios", lambda: cursor)

    chat.eliminar_mensaje(17, 8, 42)

    assert len(cursor.consultas) == 4
    assert cursor.consultas[2][1] == (8,)
    assert cursor.consultas[3][1] == ("Otra pregunta", 8, 17)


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
        exportacion_disponible=True,
        modo_administrativo=True,
    )

    assert [mensaje["rol"] for mensaje in mensajes] == ["usuario", "asistente"]
    assert [mensaje["contenido"] for mensaje in mensajes] == [
        "¿Cuánto se vendió hoy?",
        "Venta ficticia: $387.50",
    ]
    assert [mensaje["exportacion_disponible"] for mensaje in mensajes] == [
        False,
        True,
    ]
    assert [mensaje["modo_administrativo"] for mensaje in mensajes] == [
        True,
        True,
    ]
    assert cursor.consultas[0][1] == (12, 45)
    assert cursor.consultas[-2][1] == (
        "¿Cuánto se vendió hoy?",
        45,
        12,
    )


def test_guarda_interaccion_conserva_saltos_y_tabuladores(monkeypatch):
    cursor = _CursorFalso()
    monkeypatch.setattr(chat, "cursor_usuarios", lambda: cursor)
    respuesta = "Resumen\n\n\tA\tB\nFila final"

    mensajes = chat.guardar_interaccion(12, 45, "  Pregunta  ", respuesta)

    assert [mensaje["contenido"] for mensaje in mensajes] == [
        "Pregunta",
        respuesta,
    ]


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
