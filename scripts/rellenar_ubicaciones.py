"""Rellena productos.origen_ubicacion releyendo los catalogos ya cargados.

Los catalogos cargados antes de la migracion 17_0 no tienen la ubicacion de
cada producto. Este script vuelve a leer el original de cada catalogo con el
mismo lector determinista del ETL y guarda la pagina (PDF) o la hoja/fila
(XLSX) de cada codigo.

No inventa datos: solo escribe cuando reconoce el codigo en el archivo y el
producto sigue apuntando a ese catalogo. Por defecto NO escribe; informa lo
que haria. Se puede limitar a un catalogo y repetir de forma segura.

Uso:
    venv\\Scripts\\python.exe scripts\\rellenar_ubicaciones.py
    venv\\Scripts\\python.exe scripts\\rellenar_ubicaciones.py --aplicar
    venv\\Scripts\\python.exe scripts\\rellenar_ubicaciones.py --aplicar --id-archivo 12
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from urllib.parse import urlsplit

import psycopg2
from dotenv import load_dotenv
from psycopg2.extras import Json, RealDictCursor

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from app.config import get_settings  # noqa: E402  (tras ajustar sys.path)
from app.services import etl_service, visor_service  # noqa: E402


def _conexion(dsn_admin: str, dsn_rag: str):
    """Conexion de administracion apuntando a la base del catalogo."""
    base = urlsplit(dsn_rag).path.lstrip("/")
    partes = urlsplit(dsn_admin)
    dsn = partes._replace(path=f"/{base}").geturl()
    return psycopg2.connect(dsn, connect_timeout=5)


def _catalogos(cursor, id_archivo: int | None):
    if id_archivo is not None:
        cursor.execute(
            """
            SELECT id_archivo, nombre, tipo, ruta, estado
              FROM archivos_subidos
             WHERE id_archivo = %s
               AND estado IN ('ok', 'parcial')
               AND ruta IS NOT NULL
            """,
            (id_archivo,),
        )
    else:
        cursor.execute(
            """
            SELECT a.id_archivo, a.nombre, a.tipo, a.ruta, a.estado
              FROM archivos_subidos AS a
             WHERE a.estado IN ('ok', 'parcial')
               AND a.ruta IS NOT NULL
               AND EXISTS (
                   SELECT 1 FROM productos AS p
                    WHERE p.id_archivo = a.id_archivo
                      AND p.origen_ubicacion IS NULL
               )
             ORDER BY a.id_archivo
            """
        )
    return cursor.fetchall()


def _codigos_sin_ubicacion(cursor, id_archivo: int) -> set[str]:
    cursor.execute(
        """
        SELECT codigo
          FROM productos
         WHERE id_archivo = %s
           AND origen_ubicacion IS NULL
           AND codigo IS NOT NULL
        """,
        (id_archivo,),
    )
    return {fila["codigo"] for fila in cursor.fetchall()}


def main() -> int:
    argumentos = argparse.ArgumentParser(description=__doc__)
    argumentos.add_argument(
        "--aplicar",
        action="store_true",
        help="escribe los cambios (sin esta opcion solo informa)",
    )
    argumentos.add_argument(
        "--id-archivo",
        type=int,
        default=None,
        help="procesa un solo catalogo",
    )
    opciones = argumentos.parse_args()

    load_dotenv(RAIZ / ".env")
    config = get_settings()

    if not config.admin_database_url.strip():
        print("Falta ADMIN_DATABASE_URL en .env", file=sys.stderr)
        return 1
    if not config.database_url_rag.strip():
        print("Falta DATABASE_URL_RAG en .env", file=sys.stderr)
        return 1

    try:
        conexion = _conexion(config.admin_database_url, config.database_url_rag)
    except psycopg2.Error as exc:
        print(f"No se pudo conectar a la base del catalogo: {exc}", file=sys.stderr)
        return 1

    total_actualizados = 0
    total_sin_cambio = 0
    try:
        with conexion.cursor(cursor_factory=RealDictCursor) as cursor:
            for catalogo in _catalogos(cursor, opciones.id_archivo):
                id_archivo = catalogo["id_archivo"]
                pendientes = _codigos_sin_ubicacion(cursor, id_archivo)
                if not pendientes:
                    continue
                try:
                    ruta = visor_service.resolver_original(catalogo["ruta"])
                    contenido = ruta.read_bytes()
                    productos = etl_service.extraer_productos_con_ubicacion(
                        catalogo["nombre"], contenido
                    )
                except (OSError, etl_service.ErrorIngesta, visor_service.ErrorVisor) as exc:
                    print(
                        f"[{id_archivo}] {catalogo['nombre']}: no se pudo releer ({exc})",
                        file=sys.stderr,
                    )
                    continue

                ubicaciones = {
                    producto["codigo"]: producto.get("origen_ubicacion")
                    for producto in productos
                    if producto.get("codigo") and producto.get("origen_ubicacion")
                }
                actualizados = 0
                for codigo in pendientes:
                    origen = ubicaciones.get(codigo)
                    if not origen:
                        continue
                    if opciones.aplicar:
                        cursor.execute(
                            """
                            UPDATE productos
                               SET origen_ubicacion = %s
                             WHERE codigo = %s
                               AND id_archivo = %s
                               AND origen_ubicacion IS NULL
                            """,
                            (Json(origen), codigo, id_archivo),
                        )
                    actualizados += 1
                total_actualizados += actualizados
                total_sin_cambio += len(pendientes) - actualizados
                accion = "actualizados" if opciones.aplicar else "actualizables"
                print(
                    f"[{id_archivo}] {catalogo['nombre']}: "
                    f"{actualizados} {accion} de {len(pendientes)} pendientes"
                )
            if opciones.aplicar:
                conexion.commit()
    except psycopg2.Error as exc:
        if opciones.aplicar:
            conexion.rollback()
        print(f"Error de base de datos: {exc}", file=sys.stderr)
        return 1
    finally:
        conexion.close()

    modo = "aplicados" if opciones.aplicar else "detectados (sin escribir)"
    print(f"Total {modo}: {total_actualizados}; sin ubicacion reconocible: {total_sin_cambio}")
    if not opciones.aplicar:
        print("Vuelva a ejecutar con --aplicar para guardar los cambios.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
