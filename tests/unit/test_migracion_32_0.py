import re
import subprocess
import sys
from pathlib import Path

from scripts.aplicar_migracion import MIGRACIONES

RAIZ = Path(__file__).resolve().parents[2]


def test_migracion_32_0_registrada_y_archivos_existen():
    assert "32_0" in MIGRACIONES
    assert MIGRACIONES["32_0"] == ("database_url_rag", "ferreteria_rag")

    subida = RAIZ / "scripts" / "migracion_32_0.sql"
    baja = RAIZ / "scripts" / "eliminar_migracion_32_0.sql"
    assert subida.is_file()
    assert baja.is_file()


def test_baja_sin_confirmar_devuelve_codigo_2():
    res = subprocess.run(
        [sys.executable, str(RAIZ / "scripts" / "aplicar_migracion.py"), "32_0", "--baja"],
        capture_output=True,
        text=True,
        cwd=str(RAIZ),
    )
    assert res.returncode == 2
    assert "--confirmar" in res.stderr


def test_tablas_anexo_a_en_init_sql_grant_y_anexo_b():
    subida_sql = (RAIZ / "scripts" / "migracion_32_0.sql").read_text(encoding="utf-8")
    baja_sql = (RAIZ / "scripts" / "eliminar_migracion_32_0.sql").read_text(encoding="utf-8")
    init_sql = (RAIZ / "init.sql").read_text(encoding="utf-8")

    tablas = re.findall(r"CREATE TABLE IF NOT EXISTS (dbisam_\w+)", subida_sql)
    assert len(tablas) == 15

    for tabla in tablas:
        assert f"CREATE TABLE IF NOT EXISTS {tabla}" in init_sql, f"Falta {tabla} en init.sql"
        assert f"DROP TABLE IF EXISTS {tabla};" in baja_sql, f"Falta DROP {tabla} en baja"
        assert tabla in subida_sql.split("GRANT SELECT, INSERT, UPDATE, DELETE ON", 1)[1]
        assert tabla in init_sql.split("GRANT SELECT, INSERT, UPDATE, DELETE", 1)[1]

    assert "CASCADE" not in baja_sql.upper()
