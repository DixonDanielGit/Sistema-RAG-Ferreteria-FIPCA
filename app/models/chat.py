from __future__ import annotations

from app.db.session import cursor_usuarios

MAXIMO_CONVERSACIONES = 50
MAXIMO_MENSAJES = 500


def _validar_usuario(id_usuario: int) -> None:
    if id_usuario < 1:
        raise ValueError("El usuario debe ser valido")


def listar(id_usuario: int) -> list[dict]:
    _validar_usuario(id_usuario)
    with cursor_usuarios(commit=False) as cursor:
        cursor.execute(
            """
            SELECT id_conversacion, titulo, creada_en, actualizada_en
              FROM chat_conversaciones
             WHERE id_usuario = %s
             ORDER BY actualizada_en DESC, id_conversacion DESC
             LIMIT %s
            """,
            (id_usuario, MAXIMO_CONVERSACIONES),
        )
        return cursor.fetchall()


def crear(id_usuario: int, titulo: str) -> dict:
    _validar_usuario(id_usuario)
    titulo = " ".join(titulo.split())
    if not titulo or len(titulo) > 120:
        raise ValueError("El titulo debe tener entre 1 y 120 caracteres")

    with cursor_usuarios() as cursor:
        cursor.execute(
            "SELECT pg_advisory_xact_lock(hashtext('chat_conversaciones'), %s)",
            (id_usuario,),
        )
        cursor.execute(
            """
            INSERT INTO chat_conversaciones (id_usuario, titulo)
            VALUES (%s, %s)
            RETURNING id_conversacion, titulo, creada_en, actualizada_en
            """,
            (id_usuario, titulo),
        )
        creada = cursor.fetchone()
        cursor.execute(
            """
            DELETE FROM chat_conversaciones
             WHERE id_usuario = %s
               AND id_conversacion IN (
                   SELECT id_conversacion
                     FROM chat_conversaciones
                    WHERE id_usuario = %s
                    ORDER BY actualizada_en DESC, id_conversacion DESC
                    OFFSET %s
               )
            """,
            (id_usuario, id_usuario, MAXIMO_CONVERSACIONES),
        )
    return creada


def obtener(id_usuario: int, id_conversacion: int) -> dict | None:
    _validar_usuario(id_usuario)
    if id_conversacion < 1:
        return None
    with cursor_usuarios(commit=False) as cursor:
        cursor.execute(
            """
            SELECT c.id_conversacion, c.titulo, c.creada_en, c.actualizada_en
              FROM chat_conversaciones c
             WHERE c.id_usuario = %s
               AND c.id_conversacion = %s
            """,
            (id_usuario, id_conversacion),
        )
        conversacion = cursor.fetchone()
        if conversacion is None:
            return None
        cursor.execute(
            """
            SELECT id_mensaje, rol, contenido, creado_en,
                   exportacion_disponible, modo_administrativo
              FROM chat_mensajes
             WHERE id_conversacion = %s
             ORDER BY creado_en ASC, id_mensaje ASC
             LIMIT %s
            """,
            (id_conversacion, MAXIMO_MENSAJES),
        )
        conversacion["mensajes"] = cursor.fetchall()
    return conversacion


def agregar_mensaje(
    id_usuario: int, id_conversacion: int, rol: str, contenido: str
) -> dict | None:
    _validar_usuario(id_usuario)
    contenido = " ".join(contenido.split())
    if rol not in {"usuario", "asistente", "sistema"}:
        raise ValueError("El rol no es valido")
    if not contenido or len(contenido) > 5000:
        raise ValueError("El mensaje debe tener entre 1 y 5000 caracteres")

    with cursor_usuarios() as cursor:
        cursor.execute(
            """
            SELECT id_conversacion
              FROM chat_conversaciones
             WHERE id_usuario = %s
               AND id_conversacion = %s
            """,
            (id_usuario, id_conversacion),
        )
        if cursor.fetchone() is None:
            return None
        cursor.execute(
            """
            INSERT INTO chat_mensajes (id_conversacion, rol, contenido)
            VALUES (%s, %s, %s)
            RETURNING id_mensaje, rol, contenido, creado_en
            """,
            (id_conversacion, rol, contenido),
        )
        mensaje = cursor.fetchone()
        cursor.execute(
            """
            UPDATE chat_conversaciones
               SET actualizada_en = clock_timestamp()
             WHERE id_conversacion = %s
               AND id_usuario = %s
            """,
            (id_conversacion, id_usuario),
        )
        cursor.execute(
            """
            DELETE FROM chat_mensajes
             WHERE id_conversacion = %s
               AND id_mensaje IN (
                   SELECT id_mensaje
                     FROM chat_mensajes
                    WHERE id_conversacion = %s
                    ORDER BY creado_en DESC, id_mensaje DESC
                    OFFSET %s
               )
            """,
            (id_conversacion, id_conversacion, MAXIMO_MENSAJES),
        )
    return mensaje


def eliminar_mensaje(
    id_usuario: int, id_conversacion: int, id_mensaje: int
) -> dict | None:
    _validar_usuario(id_usuario)
    if id_conversacion < 1 or id_mensaje < 1:
        raise ValueError("Los identificadores deben ser positivos")

    with cursor_usuarios() as cursor:
        cursor.execute(
            """
            DELETE FROM chat_mensajes AS m
             USING chat_conversaciones AS c
             WHERE m.id_conversacion = c.id_conversacion
               AND c.id_usuario = %s
               AND c.id_conversacion = %s
               AND m.id_mensaje = %s
               AND m.rol IN ('usuario', 'asistente')
            RETURNING m.id_mensaje, m.rol, m.contenido
            """,
            (id_usuario, id_conversacion, id_mensaje),
        )
        eliminado = cursor.fetchone()
        if eliminado is None:
            return None

        if eliminado["rol"] == "usuario":
            _actualizar_titulo_si_pregunta_eliminada(
                cursor,
                id_usuario,
                id_conversacion,
                [eliminado["contenido"]],
            )

        return {
            "id_mensaje": eliminado["id_mensaje"],
            "rol": eliminado["rol"],
        }


def _actualizar_titulo_si_pregunta_eliminada(
    cursor, id_usuario: int, id_conversacion: int, preguntas_eliminadas: list[str]
) -> None:
    if not preguntas_eliminadas:
        return

    cursor.execute(
        """
        SELECT titulo
          FROM chat_conversaciones
         WHERE id_conversacion = %s
           AND id_usuario = %s
        """,
        (id_conversacion, id_usuario),
    )
    conversacion = cursor.fetchone()
    if not conversacion or not any(
        pregunta[:120] == conversacion["titulo"] for pregunta in preguntas_eliminadas
    ):
        return

    cursor.execute(
        """
        SELECT contenido
          FROM chat_mensajes
         WHERE id_conversacion = %s
           AND rol = 'usuario'
         ORDER BY creado_en ASC, id_mensaje ASC
         LIMIT 1
        """,
        (id_conversacion,),
    )
    siguiente_pregunta = cursor.fetchone()
    nuevo_titulo = (
        siguiente_pregunta["contenido"][:120]
        if siguiente_pregunta
        else "Nueva conversacion"
    )
    cursor.execute(
        """
        UPDATE chat_conversaciones
           SET titulo = %s
         WHERE id_conversacion = %s
           AND id_usuario = %s
        """,
        (nuevo_titulo, id_conversacion, id_usuario),
    )


def eliminar_mensajes_seleccionados(
    id_usuario: int, id_conversacion: int, ids_mensajes: list[int]
) -> list[int] | None:
    _validar_usuario(id_usuario)
    if id_conversacion < 1:
        raise ValueError("El identificador de la conversacion debe ser positivo")
    if (
        not ids_mensajes
        or len(ids_mensajes) > MAXIMO_MENSAJES
        or any(id_mensaje < 1 for id_mensaje in ids_mensajes)
        or len(set(ids_mensajes)) != len(ids_mensajes)
    ):
        raise ValueError("La seleccion de mensajes no es valida")

    ids_solicitados = set(ids_mensajes)
    with cursor_usuarios() as cursor:
        cursor.execute(
            """
            SELECT id_conversacion
              FROM chat_conversaciones
             WHERE id_usuario = %s
               AND id_conversacion = %s
             FOR UPDATE
            """,
            (id_usuario, id_conversacion),
        )
        if cursor.fetchone() is None:
            return None

        cursor.execute(
            """
            SELECT id_mensaje, rol, contenido
              FROM chat_mensajes
             WHERE id_conversacion = %s
               AND id_mensaje = ANY(%s)
               AND rol IN ('usuario', 'asistente')
             ORDER BY id_mensaje
             FOR UPDATE
            """,
            (id_conversacion, ids_mensajes),
        )
        mensajes_seleccionados = cursor.fetchall()
        if {mensaje["id_mensaje"] for mensaje in mensajes_seleccionados} != ids_solicitados:
            return None

        cursor.execute(
            """
            DELETE FROM chat_mensajes
             WHERE id_conversacion = %s
               AND id_mensaje = ANY(%s)
               AND rol IN ('usuario', 'asistente')
            RETURNING id_mensaje
            """,
            (id_conversacion, ids_mensajes),
        )
        mensajes_eliminados = cursor.fetchall()
        _actualizar_titulo_si_pregunta_eliminada(
            cursor,
            id_usuario,
            id_conversacion,
            [
                mensaje["contenido"]
                for mensaje in mensajes_seleccionados
                if mensaje["rol"] == "usuario"
            ],
        )

    return sorted(mensaje["id_mensaje"] for mensaje in mensajes_eliminados)


def vaciar_mensajes(id_usuario: int, id_conversacion: int) -> int | None:
    _validar_usuario(id_usuario)
    if id_conversacion < 1:
        raise ValueError("El identificador de la conversacion debe ser positivo")

    with cursor_usuarios() as cursor:
        cursor.execute(
            """
            SELECT id_conversacion
              FROM chat_conversaciones
             WHERE id_usuario = %s
               AND id_conversacion = %s
             FOR UPDATE
            """,
            (id_usuario, id_conversacion),
        )
        if cursor.fetchone() is None:
            return None

        cursor.execute(
            """
            DELETE FROM chat_mensajes
             WHERE id_conversacion = %s
            RETURNING id_mensaje
            """,
            (id_conversacion,),
        )
        mensajes_eliminados = cursor.fetchall()
        cursor.execute(
            """
            UPDATE chat_conversaciones
               SET titulo = %s,
                   actualizada_en = clock_timestamp()
             WHERE id_conversacion = %s
               AND id_usuario = %s
            """,
            ("Nueva conversacion", id_conversacion, id_usuario),
        )
        return len(mensajes_eliminados)


def guardar_interaccion(
    id_usuario: int,
    id_conversacion: int,
    pregunta: str,
    respuesta: str,
    *,
    exportacion_disponible: bool = False,
    modo_administrativo: bool = False,
) -> list[dict] | None:
    """Guarda pregunta y respuesta de forma atomica en una conversacion propia."""
    _validar_usuario(id_usuario)
    pregunta = " ".join(pregunta.split())
    respuesta = "\n".join(
        linea.strip(" ")
        for linea in respuesta.replace("\r\n", "\n")
        .replace("\r", "\n")
        .split("\n")
    ).strip()
    if not pregunta or len(pregunta) > 500:
        raise ValueError("La pregunta debe tener entre 1 y 500 caracteres")
    if not respuesta or len(respuesta) > 5000:
        raise ValueError("La respuesta debe tener entre 1 y 5000 caracteres")

    with cursor_usuarios() as cursor:
        cursor.execute(
            """
            SELECT titulo
              FROM chat_conversaciones
             WHERE id_usuario = %s
               AND id_conversacion = %s
             FOR UPDATE
            """,
            (id_usuario, id_conversacion),
        )
        conversacion = cursor.fetchone()
        if conversacion is None:
            return None

        mensajes = []
        for rol, contenido, exportable in (
            ("usuario", pregunta, False),
            ("asistente", respuesta, exportacion_disponible),
        ):
            cursor.execute(
                """
                INSERT INTO chat_mensajes (
                    id_conversacion,
                    rol,
                    contenido,
                    exportacion_disponible,
                    modo_administrativo
                )
                VALUES (%s, %s, %s, %s, %s)
                RETURNING id_mensaje, rol, contenido, creado_en,
                          exportacion_disponible, modo_administrativo
                """,
                (
                    id_conversacion,
                    rol,
                    contenido,
                    exportable,
                    modo_administrativo,
                ),
            )
            mensajes.append(cursor.fetchone())

        titulo = conversacion["titulo"]
        if titulo == "Nueva conversacion":
            titulo = pregunta[:120]
        cursor.execute(
            """
            UPDATE chat_conversaciones
               SET titulo = %s,
                   actualizada_en = clock_timestamp()
             WHERE id_conversacion = %s
               AND id_usuario = %s
            """,
            (titulo, id_conversacion, id_usuario),
        )
        cursor.execute(
            """
            DELETE FROM chat_mensajes
             WHERE id_conversacion = %s
               AND id_mensaje IN (
                   SELECT id_mensaje
                     FROM chat_mensajes
                    WHERE id_conversacion = %s
                    ORDER BY creado_en DESC, id_mensaje DESC
                    OFFSET %s
               )
            """,
            (id_conversacion, id_conversacion, MAXIMO_MENSAJES),
        )
    return mensajes


def eliminar(id_usuario: int, id_conversacion: int) -> bool:
    _validar_usuario(id_usuario)
    with cursor_usuarios() as cursor:
        cursor.execute(
            """
            DELETE FROM chat_conversaciones
             WHERE id_usuario = %s
               AND id_conversacion = %s
            """,
            (id_usuario, id_conversacion),
        )
        return cursor.rowcount == 1


def eliminar_varias(id_usuario: int, ids_conversaciones: list[int]) -> list[int] | None:
    _validar_usuario(id_usuario)
    if (
        not ids_conversaciones
        or len(ids_conversaciones) > MAXIMO_CONVERSACIONES
        or any(id_conversacion < 1 for id_conversacion in ids_conversaciones)
        or len(set(ids_conversaciones)) != len(ids_conversaciones)
    ):
        raise ValueError("La seleccion de conversaciones no es valida")

    ids_ordenados = sorted(ids_conversaciones)
    with cursor_usuarios() as cursor:
        cursor.execute(
            """
            SELECT id_conversacion
              FROM chat_conversaciones
             WHERE id_usuario = %s
               AND id_conversacion = ANY(%s)
             ORDER BY id_conversacion
             FOR UPDATE
            """,
            (id_usuario, ids_ordenados),
        )
        existentes = {
            fila["id_conversacion"] for fila in cursor.fetchall()
        }
        if existentes != set(ids_ordenados):
            return None

        cursor.execute(
            """
            DELETE FROM chat_conversaciones
             WHERE id_usuario = %s
               AND id_conversacion = ANY(%s)
            RETURNING id_conversacion
            """,
            (id_usuario, ids_ordenados),
        )
        eliminadas = [fila["id_conversacion"] for fila in cursor.fetchall()]
    return eliminadas
