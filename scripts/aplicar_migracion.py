"""Aplica las migraciones incrementales sin borrar datos.

``init.sql`` solo corre al crear el volumen. Este comando actualiza una base
existente sin borrar sus datos y puede repetirse de forma segura.

Uso:
    ./venv/Scripts/python.exe scripts/aplicar_migracion.py 2_5
    ./venv/Scripts/python.exe scripts/aplicar_migracion.py 3_0
    ./venv/Scripts/python.exe scripts/aplicar_migracion.py 4_0
    ./venv/Scripts/python.exe scripts/aplicar_migracion.py 5_0
    ./venv/Scripts/python.exe scripts/aplicar_migracion.py 6_0
    ./venv/Scripts/python.exe scripts/aplicar_migracion.py 7_0
    ./venv/Scripts/python.exe scripts/aplicar_migracion.py 8_0
    ./venv/Scripts/python.exe scripts/aplicar_migracion.py 9_0
    ./venv/Scripts/python.exe scripts/aplicar_migracion.py 10_0
    ./venv/Scripts/python.exe scripts/aplicar_migracion.py 11_0
    ./venv/Scripts/python.exe scripts/aplicar_migracion.py 12_0
    ./venv/Scripts/python.exe scripts/aplicar_migracion.py 13_0
    ./venv/Scripts/python.exe scripts/aplicar_migracion.py 14_0
    ./venv/Scripts/python.exe scripts/aplicar_migracion.py 15_0
    ./venv/Scripts/python.exe scripts/aplicar_migracion.py 16_0
    ./venv/Scripts/python.exe scripts/aplicar_migracion.py 17_0
    ./venv/Scripts/python.exe scripts/aplicar_migracion.py 18_0
    ./venv/Scripts/python.exe scripts/aplicar_migracion.py 19_0
    ./venv/Scripts/python.exe scripts/aplicar_migracion.py 20_0
    ./venv/Scripts/python.exe scripts/aplicar_migracion.py 21_0
    ./venv/Scripts/python.exe scripts/aplicar_migracion.py 22_0
    ./venv/Scripts/python.exe scripts/aplicar_migracion.py 23_0
    ./venv/Scripts/python.exe scripts/aplicar_migracion.py 24_0
    ./venv/Scripts/python.exe scripts/aplicar_migracion.py 25_0
    ./venv/Scripts/python.exe scripts/aplicar_migracion.py 26_0
    ./venv/Scripts/python.exe scripts/aplicar_migracion.py 27_0
    ./venv/Scripts/python.exe scripts/aplicar_migracion.py 28_0
    ./venv/Scripts/python.exe scripts/aplicar_migracion.py 29_0
    ./venv/Scripts/python.exe scripts/aplicar_migracion.py 30_0
    ./venv/Scripts/python.exe scripts/aplicar_migracion.py 31_0
    ./venv/Scripts/python.exe scripts/aplicar_migracion.py 32_0
    ./venv/Scripts/python.exe scripts/aplicar_migracion.py 33_0
    ./venv/Scripts/python.exe scripts/aplicar_migracion.py 34_0
    ./venv/Scripts/python.exe scripts/aplicar_migracion.py 35_0
    ./venv/Scripts/python.exe scripts/aplicar_migracion.py 36_0
    ./venv/Scripts/python.exe scripts/aplicar_migracion.py 37_0
    ./venv/Scripts/python.exe scripts/aplicar_migracion.py 38_0
    ./venv/Scripts/python.exe scripts/aplicar_migracion.py 39_0
    ./venv/Scripts/python.exe scripts/aplicar_migracion.py 40_0
    ./venv/Scripts/python.exe scripts/aplicar_migracion.py 41_0
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import psycopg2
from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from app.config import get_settings  # noqa: E402  (tras ajustar sys.path)

MIGRACIONES = {
    "2_5": ("database_url_usuarios", "ferreteria_usuarios"),
    "3_0": ("database_url_rag", "ferreteria_rag"),
    "4_0": ("database_url_rag", "ferreteria_rag"),
    "5_0": ("database_url_usuarios", "ferreteria_usuarios"),
    "6_0": ("database_url_usuarios", "ferreteria_usuarios"),
    "7_0": ("database_url_rag", "ferreteria_rag"),
    "8_0": ("database_url_rag", "ferreteria_rag"),
    "9_0": ("database_url_rag", "ferreteria_rag"),
    "10_0": ("database_url_rag", "ferreteria_rag"),
    "11_0": ("database_url_rag", "ferreteria_rag"),
    "12_0": ("database_url_rag", "ferreteria_rag"),
    "13_0": ("database_url_rag", "ferreteria_rag"),
    "14_0": ("database_url_rag", "ferreteria_rag"),
    "15_0": ("database_url_usuarios", "ferreteria_usuarios"),
    "16_0": ("database_url_usuarios", "ferreteria_usuarios"),
    "17_0": ("database_url_rag", "ferreteria_rag"),
    "18_0": ("database_url_usuarios", "ferreteria_usuarios"),
    "19_0": ("database_url_usuarios", "ferreteria_usuarios"),
    "20_0": ("database_url_usuarios", "ferreteria_usuarios"),
    "21_0": ("database_url_usuarios", "ferreteria_usuarios"),
    "22_0": ("database_url_usuarios", "ferreteria_usuarios"),
    "23_0": ("database_url_usuarios", "ferreteria_usuarios"),
    "24_0": ("database_url_usuarios", "ferreteria_usuarios"),
    "25_0": ("database_url_usuarios", "ferreteria_usuarios"),
    "26_0": ("database_url_usuarios", "ferreteria_usuarios"),
    "27_0": ("database_url_usuarios", "ferreteria_usuarios"),
    "28_0": ("database_url_usuarios", "ferreteria_usuarios"),
    "29_0": ("database_url_usuarios", "ferreteria_usuarios"),
    "30_0": ("database_url_usuarios", "ferreteria_usuarios"),
    "31_0": ("database_url_usuarios", "ferreteria_usuarios"),
    "32_0": ("database_url_rag", "ferreteria_rag"),
    "33_0": ("database_url_rag", "ferreteria_rag"),
    "34_0": ("database_url_rag", "ferreteria_rag"),
    "35_0": ("database_url_rag", "ferreteria_rag"),
    "36_0": ("database_url_rag", "ferreteria_rag"),
    "37_0": ("database_url_usuarios", "ferreteria_usuarios"),
    "38_0": ("database_url_usuarios", "ferreteria_usuarios"),
    "39_0": ("database_url_rag", "ferreteria_rag"),
    "40_0": ("database_url_rag", "ferreteria_rag"),
    "41_0": ("database_url_rag", "ferreteria_rag"),
    "42_0": ("database_url_rag", "ferreteria_rag"),
}


def con_base_admin(dsn_admin: str, dsn_objetivo: str) -> str:
    """Cadena de administracion apuntando a la base de ``dsn_objetivo``.

    ``ADMIN_DATABASE_URL`` apunta a la base de mantenimiento (ferreteria); las
    tablas de usuarios viven en ferreteria_usuarios.
    """
    base = urlsplit(dsn_objetivo).path.lstrip("/")
    partes = urlsplit(dsn_admin)
    return urlunsplit((partes.scheme, partes.netloc, f"/{base}", partes.query, partes.fragment))


def main() -> int:
    argumentos = argparse.ArgumentParser(description=__doc__)
    argumentos.add_argument(
        "version",
        nargs="?",
        choices=tuple(MIGRACIONES),
        default="2_5",
        help="version de migracion (por defecto: 2_5)",
    )
    argumentos.add_argument(
        "--baja",
        action="store_true",
        help="elimina la migracion en lugar de aplicarla",
    )
    argumentos.add_argument(
        "--confirmar",
        action="store_true",
        help="confirma que la baja eliminara datos",
    )
    opciones = argumentos.parse_args()
    if opciones.baja and not opciones.confirmar:
        print(
            "La baja elimina las tablas dbisam_* y sus datos. "
            "Repita con --confirmar si hizo un respaldo.",
            file=sys.stderr,
        )
        return 2

    load_dotenv(RAIZ / ".env")
    config = get_settings()

    if not config.admin_database_url.strip():
        print("Falta ADMIN_DATABASE_URL en .env", file=sys.stderr)
        return 1

    atributo_dsn, nombre_base = MIGRACIONES[opciones.version]
    dsn_objetivo = getattr(config, atributo_dsn)
    if not dsn_objetivo.strip():
        print(f"Falta la URL de conexion para {nombre_base}", file=sys.stderr)
        return 1

    nombre_sql = (
        f"eliminar_migracion_{opciones.version}.sql"
        if opciones.baja
        else f"migracion_{opciones.version}.sql"
    )
    sql = RAIZ / "scripts" / nombre_sql
    if not sql.is_file():
        print(f"No existe {sql}", file=sys.stderr)
        return 1

    dsn = con_base_admin(config.admin_database_url, dsn_objetivo)
    sentencias = sql.read_text(encoding="utf-8")

    try:
        with psycopg2.connect(dsn, connect_timeout=5) as conexion:
            conexion.autocommit = True
            with conexion.cursor() as cursor:
                cursor.execute(sentencias)
    except psycopg2.Error as exc:
        print(f"Error aplicando la migracion: {exc}", file=sys.stderr)
        return 1

    base = urlsplit(dsn).path.lstrip("/")
    accion = "eliminada" if opciones.baja else "aplicada"
    print(f"Migracion {opciones.version} {accion} sobre {base} (idempotente).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
