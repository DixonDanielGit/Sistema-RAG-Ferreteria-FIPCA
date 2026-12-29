"""Migracion 42.0: control de pid y resultado cancelada."""

from pathlib import Path

from scripts.aplicar_migracion import MIGRACIONES


RAIZ_PROYECTO = Path(__file__).resolve().parents[2]


def test_migracion_42_0_registrada_y_cierra_la_ejecucion_cancelada():
    assert "42_0" in MIGRACIONES
    assert MIGRACIONES["42_0"] == ("database_url_rag", "ferreteria_rag")

    sql = (RAIZ_PROYECTO / "scripts" / "migracion_42_0.sql").read_text(encoding="utf-8")
    assert "ADD COLUMN IF NOT EXISTS pid INTEGER" in sql
    assert "ADD COLUMN IF NOT EXISTS backend_pid INTEGER" in sql
    assert "'cancelada'" in sql
