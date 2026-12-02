"""Pruebas estaticas de la migracion 5.0 de usuarios.

La migracion 23.0 elimina la columna ``correo``. La 5.0 debe poder
reaplicarse sobre una base ya migrada, porque ``tests/conftest.py`` clona la
base actual y vuelve a ejecutar las migraciones de usuarios.
"""

from __future__ import annotations

from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]


def test_migracion_5_0_condiciona_el_indice_de_correo_a_la_columna():
    sql = (RAIZ / "scripts" / "migracion_5_0.sql").read_text(encoding="utf-8")

    assert sql.count("CREATE UNIQUE INDEX IF NOT EXISTS uq_usuarios_correo_lower") == 1
    bloque = sql[
        sql.index("DO $$") : sql.index(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_usuarios_cedula_lower"
        )
    ]
    assert "information_schema.columns" in bloque
    assert "column_name = 'correo'" in bloque
    assert "CREATE UNIQUE INDEX IF NOT EXISTS uq_usuarios_correo_lower" in bloque
