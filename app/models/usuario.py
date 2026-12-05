"""Acceso a datos de usuarios y roles (base ferreteria_usuarios).

Todas las consultas usan parametros ligados (``%s``); ninguna concatena texto
del usuario en el SQL. Esto, sumado a los permisos del rol de aplicacion, es la
defensa principal contra inyeccion SQL (RNF-02.2).
"""

from __future__ import annotations

from typing import Any

import psycopg2

from app.db.session import consultar_todos, consultar_uno, cursor_usuarios, ejecutar

COLUMNAS_USUARIO = """
    u.id,
    u.id_rol,
    u.cedula,
    u.nombre,
    u.apellido,
    u.usuario,
    u.activo,
    u.debe_cambiar_clave,
    u.token_version,
    (u.imagen_perfil IS NOT NULL) AS tiene_imagen,
    r.nombre AS rol,
    r.descripcion AS rol_descripcion,
    ARRAY(
        SELECT p.clave
          FROM rol_permiso rp
          JOIN permiso p ON p.id_permiso = rp.id_permiso
         WHERE rp.id_rol = r.id_rol
         ORDER BY p.orden, p.clave
    ) AS permisos
"""


def buscar_por_identificador(identificador: str) -> dict[str, Any] | None:
    """Busca una cuenta por nombre de usuario (sin distinguir mayusculas)."""
    return consultar_uno(
        f"""
        SELECT {COLUMNAS_USUARIO}, u.password
        FROM usuarios u
        JOIN rol r ON r.id_rol = u.id_rol
        WHERE LOWER(u.usuario) = LOWER(%s)
        LIMIT 1
        """,
        (identificador,),
    )


def buscar_por_id(id_usuario: int) -> dict[str, Any] | None:
    """Datos publicos de una cuenta (sin el hash de la contrasena)."""
    return consultar_uno(
        f"""
        SELECT {COLUMNAS_USUARIO}
        FROM usuarios u
        JOIN rol r ON r.id_rol = u.id_rol
        WHERE u.id = %s
        """,
        (id_usuario,),
    )


def contar() -> int:
    fila = consultar_uno("SELECT COUNT(*) AS total FROM usuarios")
    return int(fila["total"]) if fila else 0


def conflictos(
    usuario: str, cedula: str, *, id_excluir: int | None = None
) -> list[str]:
    """Devuelve los campos que ya estan registrados en otra cuenta."""
    fila = consultar_uno(
        """
        SELECT
            EXISTS (
                SELECT 1 FROM usuarios
                 WHERE LOWER(usuario) = LOWER(%s)
                   AND (%s::integer IS NULL OR id <> %s)
            ) AS usuario,
            EXISTS (
                SELECT 1 FROM usuarios
                 WHERE LOWER(cedula) = LOWER(%s)
                   AND (%s::integer IS NULL OR id <> %s)
            ) AS cedula
        """,
        (
            usuario, id_excluir, id_excluir,
            cedula, id_excluir, id_excluir,
        ),
    )
    if not fila:
        return []
    return [campo for campo in ("usuario", "cedula") if fila[campo]]


def crear(
    *,
    id_rol: int,
    cedula: str,
    nombre: str,
    apellido: str,
    usuario: str,
    password_hash: str,
    debe_cambiar_clave: bool = False,
) -> dict[str, Any]:
    """Inserta una cuenta y devuelve sus datos publicos."""
    fila = ejecutar(
        """
        INSERT INTO usuarios
            (id_rol, cedula, nombre, apellido, usuario, password,
             debe_cambiar_clave)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        RETURNING id
        """,
        (
            id_rol,
            cedula,
            nombre,
            apellido,
            usuario,
            password_hash,
            debe_cambiar_clave,
        ),
    )
    return buscar_por_id(int(fila["id"]))  # type: ignore[index]


def buscar_hash_password(id_usuario: int) -> str | None:
    """Devuelve solo el hash de la contrasena, para verificarla."""
    fila = consultar_uno(
        "SELECT password FROM usuarios WHERE id = %s",
        (id_usuario,),
    )
    return str(fila["password"]) if fila else None


def actualizar_password(
    id_usuario: int,
    password_hash: str,
    *,
    debe_cambiar_clave: bool | None = None,
    revocar_sesiones: bool = False,
) -> bool:
    """Guarda un hash nuevo.

    ``debe_cambiar_clave`` solo se modifica cuando se indica de forma
    explicita; asi los usos previos (rehash del login) conservan la bandera de
    la cuenta. Con ``revocar_sesiones`` sube ``token_version`` en la misma
    sentencia: todos los JWT anteriores dejan de servir.
    """
    asignaciones = ["password = %s"]
    parametros: list[Any] = [password_hash]

    if debe_cambiar_clave is not None:
        asignaciones.append("debe_cambiar_clave = %s")
        parametros.append(debe_cambiar_clave)
    if revocar_sesiones:
        asignaciones.append("token_version = token_version + 1")

    parametros.append(id_usuario)
    fila = ejecutar(
        f"UPDATE usuarios SET {', '.join(asignaciones)} WHERE id = %s RETURNING id",
        parametros,
    )
    return fila is not None


def incrementar_token_version(id_usuario: int) -> int | None:
    """Sube la version de sesion y devuelve la nueva.

    Es la revocacion global de una cuenta: cualquier JWT emitido antes lleva
    una version menor y ``usuario_de_token`` lo rechaza.
    """
    fila = ejecutar(
        """
        UPDATE usuarios
           SET token_version = token_version + 1
         WHERE id = %s
        RETURNING token_version
        """,
        (id_usuario,),
    )
    return int(fila["token_version"]) if fila else None


def restablecer_password_admin(
    id_usuario: int,
    password_hash: str,
    *,
    permitir_admin: bool,
) -> str:
    """Asigna una contrasena temporal y obliga al cambio en el proximo acceso.

    La cuenta se bloquea con ``FOR UPDATE`` para que la comprobacion del rol y
    la actualizacion sean atomicas. En la misma transaccion se invalidan los
    version de sesion para invalidar los JWT existentes.
    """
    with cursor_usuarios() as cur:
        cur.execute(
            """
            SELECT u.activo, LOWER(r.nombre) AS rol
              FROM usuarios u
              JOIN rol r ON r.id_rol = u.id_rol
             WHERE u.id = %s
             FOR UPDATE OF u
            """,
            (id_usuario,),
        )
        actual = cur.fetchone()
        if actual is None:
            return "no_encontrado"

        if actual["rol"] == "admin" and not permitir_admin:
            return "admin_protegido"

        cur.execute(
            """
            UPDATE usuarios
               SET password = %s,
                   debe_cambiar_clave = TRUE,
                   token_version = token_version + 1
             WHERE id = %s
            """,
            (password_hash, id_usuario),
        )
    return "actualizado"


def cambiar_estado(id_usuario: int, activo: bool) -> bool:
    """Activa o desactiva una cuenta (no se elimina: conserva la auditoria)."""
    fila = ejecutar(
        "UPDATE usuarios SET activo = %s WHERE id = %s RETURNING id",
        (activo, id_usuario),
    )
    return fila is not None


def listar_usuarios() -> list[dict[str, Any]]:
    """Lista cuentas sin incluir hashes ni contenido de imagen."""
    return consultar_todos(
        f"""
        SELECT {COLUMNAS_USUARIO}
          FROM usuarios u
          JOIN rol r ON r.id_rol = u.id_rol
         ORDER BY LOWER(u.apellido), LOWER(u.nombre), u.id
        """
    )


def tiene_acceso_administrativo(id_usuario: int) -> bool:
    fila = consultar_uno(
        """
        SELECT EXISTS (
            SELECT 1
              FROM acceso_administrativo_usuario a
              JOIN usuarios u ON u.id = a.id_usuario
             WHERE a.id_usuario = %s
               AND u.activo
        ) AS permitido
        """,
        (id_usuario,),
    )
    return bool(fila and fila["permitido"])


def listar_accesos_administrativos() -> list[dict[str, Any]]:
    return consultar_todos(
        """
        SELECT u.id, u.usuario, u.nombre, u.apellido, u.activo,
               (LOWER(u.usuario) = 'admin'
                    OR a.id_usuario IS NOT NULL) AS acceso
          FROM usuarios u
          LEFT JOIN acceso_administrativo_usuario a ON a.id_usuario = u.id
         ORDER BY LOWER(u.apellido), LOWER(u.nombre), u.id
        """
    )


def actualizar_acceso_administrativo(
    id_usuario: int,
    acceso: bool,
    *,
    id_actor: int,
) -> dict[str, Any]:
    """Crea o revoca una concesion individual sin modificar el rol."""
    with cursor_usuarios() as cur:
        cur.execute(
            """
            SELECT u.usuario, u.nombre, u.apellido, u.activo,
                   (LOWER(u.usuario) = 'admin'
                        OR a.id_usuario IS NOT NULL) AS acceso
              FROM usuarios u
              LEFT JOIN acceso_administrativo_usuario a
                     ON a.id_usuario = u.id
             WHERE u.id = %s
             FOR UPDATE OF u
            """,
            (id_usuario,),
        )
        actual = cur.fetchone()
        if actual is None:
            return {"estado": "no_encontrado"}
        if str(actual["usuario"]).casefold() == "admin":
            return {
                "estado": "admin_protegido",
                "usuario": actual["usuario"],
                "acceso": True,
            }

        acceso_anterior = bool(actual["acceso"])
        if acceso_anterior == acceso:
            return {
                "estado": "sin_cambios",
                "usuario": actual["usuario"],
                "nombre": actual["nombre"],
                "apellido": actual["apellido"],
                "activo": actual["activo"],
                "acceso_anterior": acceso_anterior,
                "acceso": acceso,
            }

        if acceso:
            cur.execute(
                """
                INSERT INTO acceso_administrativo_usuario
                    (id_usuario, concedido_por)
                VALUES (%s, %s)
                ON CONFLICT (id_usuario) DO NOTHING
                """,
                (id_usuario, id_actor),
            )
        else:
            cur.execute(
                """
                DELETE FROM acceso_administrativo_usuario
                 WHERE id_usuario = %s
                """,
                (id_usuario,),
            )
        return {
            "estado": "actualizado",
            "usuario": actual["usuario"],
            "nombre": actual["nombre"],
            "apellido": actual["apellido"],
            "activo": actual["activo"],
            "acceso_anterior": acceso_anterior,
            "acceso": acceso,
        }


def actualizar_perfil(
    id_usuario: int,
    *,
    cedula: str,
    nombre: str,
    apellido: str,
    usuario: str,
) -> dict[str, Any] | None:
    fila = ejecutar(
        """
        UPDATE usuarios
           SET cedula = %s, nombre = %s, apellido = %s, usuario = %s
         WHERE id = %s
        RETURNING id
        """,
        (cedula, nombre, apellido, usuario, id_usuario),
    )
    return buscar_por_id(int(fila["id"])) if fila else None


def actualizar_usuario_admin(
    id_usuario: int,
    *,
    cedula: str,
    nombre: str,
    apellido: str,
    usuario: str,
    rol: str,
    id_actor: int | None = None,
    actor_admin: bool = True,
) -> str:
    """Actualiza datos de cuenta y rol de forma atomica.

    Protege tres reglas dentro de la misma transaccion: una cuenta admin solo
    puede ser modificada por otro admin, nadie cambia su propio rol y el ultimo
    administrador activo conserva su rol.
    """
    with cursor_usuarios() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(917, 5)")
        cur.execute(
            """
            SELECT u.activo, LOWER(r.nombre) AS rol
              FROM usuarios u
              JOIN rol r ON r.id_rol = u.id_rol
             WHERE u.id = %s
             FOR UPDATE OF u
            """,
            (id_usuario,),
        )
        actual = cur.fetchone()
        if actual is None:
            return "no_encontrado"

        if actual["rol"] == "admin" and not actor_admin:
            return "admin_protegido"
        if id_actor is not None and id_actor == id_usuario and rol != actual["rol"]:
            return "auto_protegido"

        cur.execute("SELECT id_rol FROM rol WHERE LOWER(nombre) = LOWER(%s)", (rol,))
        destino = cur.fetchone()
        if destino is None:
            return "rol_invalido"

        if actual["rol"] == "admin" and actual["activo"] and rol != "admin":
            cur.execute(
                """
                SELECT COUNT(*) AS total
                  FROM usuarios u
                  JOIN rol r ON r.id_rol = u.id_rol
                 WHERE u.activo AND LOWER(r.nombre) = 'admin'
                """
            )
            if cur.fetchone()["total"] <= 1:
                return "ultimo_admin"

        cur.execute(
            """
            UPDATE usuarios
               SET id_rol = %s, cedula = %s, nombre = %s, apellido = %s,
                   usuario = %s
             WHERE id = %s
            """,
            (destino["id_rol"], cedula, nombre, apellido, usuario, id_usuario),
        )
    return "actualizado"


def guardar_imagen(id_usuario: int, imagen: bytes) -> bool:
    fila = ejecutar(
        "UPDATE usuarios SET imagen_perfil = %s WHERE id = %s RETURNING id",
        (psycopg2.Binary(imagen), id_usuario),
    )
    return fila is not None


def obtener_imagen(id_usuario: int) -> bytes | None:
    fila = consultar_uno(
        "SELECT imagen_perfil FROM usuarios WHERE id = %s",
        (id_usuario,),
    )
    return bytes(fila["imagen_perfil"]) if fila and fila["imagen_perfil"] else None


def eliminar_imagen(id_usuario: int) -> bool:
    fila = ejecutar(
        "UPDATE usuarios SET imagen_perfil = NULL WHERE id = %s RETURNING id",
        (id_usuario,),
    )
    return fila is not None


def actualizar_rol_admin(
    id_usuario: int,
    rol: str,
    *,
    id_actor: int | None = None,
    actor_admin: bool = True,
) -> str:
    """Cambia el rol sin permitir retirar el ultimo administrador activo.

    Un actor sin rol admin no puede tocar cuentas admin y ninguna cuenta puede
    cambiar su propio rol, aunque sea administradora.
    """
    with cursor_usuarios() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(917, 5)")
        cur.execute(
            """
            SELECT u.id_rol, u.activo, LOWER(r.nombre) AS rol
              FROM usuarios u
              JOIN rol r ON r.id_rol = u.id_rol
             WHERE u.id = %s
             FOR UPDATE OF u
            """,
            (id_usuario,),
        )
        actual = cur.fetchone()
        if actual is None:
            return "no_encontrado"

        if actual["rol"] == "admin" and not actor_admin:
            return "admin_protegido"
        if id_actor is not None and id_actor == id_usuario and rol != actual["rol"]:
            return "auto_protegido"

        cur.execute("SELECT id_rol FROM rol WHERE LOWER(nombre) = LOWER(%s)", (rol,))
        destino = cur.fetchone()
        if destino is None:
            return "rol_invalido"

        if actual["rol"] == "admin" and actual["activo"] and rol != "admin":
            cur.execute(
                """
                SELECT COUNT(*) AS total
                  FROM usuarios u
                  JOIN rol r ON r.id_rol = u.id_rol
                 WHERE u.activo AND LOWER(r.nombre) = 'admin'
                """
            )
            if cur.fetchone()["total"] <= 1:
                return "ultimo_admin"

        cur.execute(
            "UPDATE usuarios SET id_rol = %s WHERE id = %s",
            (destino["id_rol"], id_usuario),
        )
    return "actualizado"


def actualizar_estado_admin(
    id_usuario: int,
    activo: bool,
    *,
    id_actor: int | None = None,
    actor_admin: bool = True,
) -> str:
    """Activa/desactiva una cuenta y protege al ultimo administrador activo.

    Un actor sin rol admin no puede cambiar el estado de una cuenta admin y
    nadie puede desactivar su propia cuenta.
    """
    with cursor_usuarios() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(917, 5)")
        cur.execute(
            """
            SELECT u.activo, LOWER(r.nombre) AS rol
              FROM usuarios u
              JOIN rol r ON r.id_rol = u.id_rol
             WHERE u.id = %s
             FOR UPDATE OF u
            """,
            (id_usuario,),
        )
        actual = cur.fetchone()
        if actual is None:
            return "no_encontrado"

        if actual["rol"] == "admin" and not actor_admin:
            return "admin_protegido"
        if id_actor is not None and id_actor == id_usuario and not activo:
            return "auto_protegido"

        if not activo and actual["activo"] and actual["rol"] == "admin":
            cur.execute(
                """
                SELECT COUNT(*) AS total
                  FROM usuarios u
                  JOIN rol r ON r.id_rol = u.id_rol
                 WHERE u.activo AND LOWER(r.nombre) = 'admin'
                """
            )
            if cur.fetchone()["total"] <= 1:
                return "ultimo_admin"

        cur.execute("UPDATE usuarios SET activo = %s WHERE id = %s", (activo, id_usuario))
    return "actualizado"


def listar_roles() -> list[dict[str, Any]]:
    return consultar_todos(
        """
        SELECT r.id_rol, r.nombre, r.descripcion, r.protegido,
               COUNT(u.id)::integer AS usuarios_asignados,
               ARRAY(
                   SELECT p.clave
                     FROM rol_permiso rp
                     JOIN permiso p ON p.id_permiso = rp.id_permiso
                    WHERE rp.id_rol = r.id_rol
                    ORDER BY p.orden, p.clave
               ) AS permisos
          FROM rol r
          LEFT JOIN usuarios u ON u.id_rol = r.id_rol
         GROUP BY r.id_rol
         ORDER BY LOWER(r.nombre), r.id_rol
        """
    )


def listar_permisos() -> list[dict[str, Any]]:
    return consultar_todos(
        "SELECT clave, nombre, descripcion, orden FROM permiso ORDER BY orden, clave"
    )


def crear_rol(nombre: str, descripcion: str, permisos: list[str]) -> int:
    """Crea un rol y sus capacidades de forma atomica."""
    with cursor_usuarios() as cur:
        cur.execute(
            """
            INSERT INTO rol (nombre, descripcion)
            VALUES (%s, %s)
            RETURNING id_rol
            """,
            (nombre, descripcion or None),
        )
        id_rol = int(cur.fetchone()["id_rol"])
        for clave in permisos:
            cur.execute(
                """
                INSERT INTO rol_permiso (id_rol, id_permiso)
                SELECT %s, id_permiso FROM permiso WHERE clave = %s
                """,
                (id_rol, clave),
            )
    return id_rol


def actualizar_rol(
    id_rol: int, nombre: str, descripcion: str, permisos: list[str]
) -> str:
    """Actualiza un rol editable y su conjunto de capacidades en una transaccion."""
    with cursor_usuarios() as cur:
        cur.execute("SELECT protegido FROM rol WHERE id_rol = %s FOR UPDATE", (id_rol,))
        actual = cur.fetchone()
        if actual is None:
            return "no_encontrado"
        if actual["protegido"]:
            return "protegido"

        cur.execute(
            "UPDATE rol SET nombre = %s, descripcion = %s WHERE id_rol = %s",
            (nombre, descripcion or None, id_rol),
        )
        cur.execute("DELETE FROM rol_permiso WHERE id_rol = %s", (id_rol,))
        for clave in permisos:
            cur.execute(
                """
                INSERT INTO rol_permiso (id_rol, id_permiso)
                SELECT %s, id_permiso FROM permiso WHERE clave = %s
                """,
                (id_rol, clave),
            )
    return "actualizado"


def eliminar_rol(id_rol: int) -> str:
    """Elimina un rol no protegido y sin cuentas asignadas."""
    with cursor_usuarios() as cur:
        cur.execute("SELECT protegido FROM rol WHERE id_rol = %s FOR UPDATE", (id_rol,))
        actual = cur.fetchone()
        if actual is None:
            return "no_encontrado"
        if actual["protegido"]:
            return "protegido"

        cur.execute("SELECT EXISTS (SELECT 1 FROM usuarios WHERE id_rol = %s)", (id_rol,))
        if cur.fetchone()["exists"]:
            return "asignado"

        cur.execute("DELETE FROM rol WHERE id_rol = %s", (id_rol,))
    return "eliminado"


def id_de_rol(nombre: str) -> int | None:
    fila = consultar_uno("SELECT id_rol FROM rol WHERE LOWER(nombre) = LOWER(%s)", (nombre,))
    return int(fila["id_rol"]) if fila else None


def permisos_de_rol(nombre: str) -> list[str]:
    """Capacidades vigentes de un rol; lista vacia si el rol no existe."""
    filas = consultar_todos(
        """
        SELECT p.clave
          FROM rol r
          JOIN rol_permiso rp ON rp.id_rol = r.id_rol
          JOIN permiso p ON p.id_permiso = rp.id_permiso
         WHERE LOWER(r.nombre) = LOWER(%s)
         ORDER BY p.orden, p.clave
        """,
        (nombre,),
    )
    return [str(fila["clave"]) for fila in filas]


def obtener_rol(id_rol: int) -> dict[str, Any] | None:
    """Datos completos de un rol para mostrarlo o auditarlo."""
    return consultar_uno(
        """
        SELECT r.id_rol, r.nombre, r.descripcion, r.protegido,
               COUNT(u.id)::integer AS usuarios_asignados,
               ARRAY(
                   SELECT p.clave
                     FROM rol_permiso rp
                     JOIN permiso p ON p.id_permiso = rp.id_permiso
                    WHERE rp.id_rol = r.id_rol
                    ORDER BY p.orden, p.clave
               ) AS permisos
          FROM rol r
          LEFT JOIN usuarios u ON u.id_rol = r.id_rol
         WHERE r.id_rol = %s
         GROUP BY r.id_rol
        """,
        (id_rol,),
    )
