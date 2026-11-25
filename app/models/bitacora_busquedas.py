"""Registro y consulta central de las busquedas del catalogo.

La tabla ``bitacora_busquedas`` es independiente del historial privado de 50
terminos por cuenta. Guarda cada busqueda real para que las cuentas con la
capacidad ``consultar_historial_busquedas_global`` puedan auditarlas.

La aplicacion solo inserta y consulta: no actualiza ni borra eventos.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from app.db.session import cursor_usuarios

LONGITUD_MAXIMA_CONSULTA = 200
LIMITE_DEFECTO = 50
LIMITE_MAXIMO = 100


def _normalizar_consulta(consulta: str) -> str:
    limpia = " ".join(consulta.split())
    if not limpia:
        raise ValueError("La busqueda no puede estar vacia")
    if len(limpia) > LONGITUD_MAXIMA_CONSULTA:
        raise ValueError("La busqueda supera el limite permitido")
    return limpia


def registrar(id_usuario: int, consulta: str) -> int:
    """Inserta un evento central y devuelve su identificador."""
    limpia = _normalizar_consulta(consulta)
    if id_usuario < 1:
        raise ValueError("El usuario debe ser valido")

    with cursor_usuarios() as cursor:
        cursor.execute(
            """
            INSERT INTO bitacora_busquedas (id_usuario, consulta)
            VALUES (%s, %s)
            RETURNING id_evento
            """,
            (id_usuario, limpia),
        )
        return int(cursor.fetchone()["id_evento"])


def _filtros(
    *,
    desde: date | None,
    hasta: date | None,
    usuario: str | None,
    rol: str | None,
    texto: str | None,
    buscar: str | None,
) -> tuple[str, list[Any]]:
    """Construye el WHERE con marcadores parametrizados."""
    condiciones: list[str] = []
    parametros: list[Any] = []

    if desde:
        condiciones.append("b.consultada_en >= %s")
        parametros.append(desde)
    if hasta:
        condiciones.append("b.consultada_en < (%s::date + INTERVAL '1 day')")
        parametros.append(hasta)
    if usuario and usuario.strip():
        condiciones.append("u.usuario ILIKE %s")
        parametros.append(f"%{usuario.strip()}%")
    if rol and rol.strip():
        condiciones.append("r.nombre = %s")
        parametros.append(rol.strip())
    if texto and texto.strip():
        condiciones.append("b.consulta ILIKE %s")
        parametros.append(f"%{texto.strip()}%")
    if buscar and buscar.strip():
        coincidencia = f"%{buscar.strip()}%"
        condiciones.append(
            "("
            "b.consulta ILIKE %s OR u.usuario ILIKE %s OR r.nombre ILIKE %s "
            "OR to_char(b.consultada_en, 'DD/MM/YYYY HH24:MI:SS') ILIKE %s "
            "OR b.consultada_en::text ILIKE %s"
            ")"
        )
        parametros.extend([coincidencia] * 5)

    where = f"WHERE {' AND '.join(condiciones)}" if condiciones else ""
    return where, parametros


def listar(
    *,
    desde: date | None = None,
    hasta: date | None = None,
    usuario: str | None = None,
    rol: str | None = None,
    texto: str | None = None,
    buscar: str | None = None,
    ordenar_por: str = "fecha",
    direccion: str = "desc",
    pagina: int = 1,
    limite: int = LIMITE_DEFECTO,
) -> tuple[list[dict[str, Any]], int, list[str]]:
    """Devuelve una pagina de eventos, el total y los roles disponibles.

    El orden usa una columna permitida; el desempate por ``id_evento`` mantiene
    la paginacion estable aunque varios eventos compartan el valor ordenado.
    """
    pagina = max(1, int(pagina))
    limite = max(1, min(int(limite), LIMITE_MAXIMO))
    desplazamiento = (pagina - 1) * limite
    columnas_orden = {
        "fecha": "b.consultada_en",
        "usuario": "u.usuario",
        "rol": "r.nombre",
        "consulta": "b.consulta",
    }
    columna_orden = columnas_orden.get(ordenar_por, columnas_orden["fecha"])
    direccion_sql = "ASC" if direccion == "asc" else "DESC"
    where, parametros = _filtros(
        desde=desde,
        hasta=hasta,
        usuario=usuario,
        rol=rol,
        texto=texto,
        buscar=buscar,
    )

    with cursor_usuarios(commit=False) as cursor:
        cursor.execute(
            f"""
            SELECT COUNT(*) AS total
              FROM bitacora_busquedas b
              JOIN usuarios u ON u.id = b.id_usuario
              JOIN rol r ON r.id_rol = u.id_rol
              {where}
            """,
            parametros,
        )
        total = int(cursor.fetchone()["total"])

        if total == 0 or desplazamiento >= total:
            eventos: list[dict[str, Any]] = []
        else:
            cursor.execute(
                f"""
                SELECT b.id_evento, b.id_usuario, u.usuario,
                       r.nombre AS rol, b.consulta, b.consultada_en
                  FROM bitacora_busquedas b
                  JOIN usuarios u ON u.id = b.id_usuario
                  JOIN rol r ON r.id_rol = u.id_rol
                  {where}
                 ORDER BY {columna_orden} {direccion_sql}, b.id_evento DESC
                 LIMIT %s OFFSET %s
                """,
                [*parametros, limite, desplazamiento],
            )
            eventos = [dict(fila) for fila in cursor.fetchall()]

        cursor.execute(
            """
            SELECT DISTINCT r.nombre
              FROM bitacora_busquedas b
              JOIN usuarios u ON u.id = b.id_usuario
              JOIN rol r ON r.id_rol = u.id_rol
             ORDER BY r.nombre
            """
        )
        roles = [fila["nombre"] for fila in cursor.fetchall()]

    return eventos, total, roles
