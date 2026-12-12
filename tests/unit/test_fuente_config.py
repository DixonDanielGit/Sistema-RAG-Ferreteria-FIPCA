import pytest

from app.config import Settings


def _settings_base(**overrides) -> Settings:
    datos = {
        "database_url_rag": "postgresql://app:pass@localhost:5432/rag",
        "database_url_usuarios": "postgresql://app:pass@localhost:5432/usr",
        "jwt_secret": "x" * 40,
    }
    datos.update(overrides)
    return Settings(**datos)


def test_config_fuente_y_sync_valores_validos():
    cfg = _settings_base(fuente_ventas="postgres", fuente_catalogo="postgres")
    cfg.validar()


def test_backup_host_path_se_usa_si_backup_dir_no_esta_definido(
    monkeypatch, tmp_path
):
    ruta_respaldos = tmp_path / "Respaldos"
    monkeypatch.delenv("BACKUP_DIR", raising=False)
    monkeypatch.setenv("BACKUP_HOST_PATH", str(ruta_respaldos))

    assert Settings().backup_dir == ruta_respaldos


def test_backup_dir_tiene_precedencia_sobre_backup_host_path(
    monkeypatch, tmp_path
):
    ruta_contenedor = tmp_path / "montaje"
    monkeypatch.setenv("BACKUP_DIR", str(ruta_contenedor))
    monkeypatch.setenv("BACKUP_HOST_PATH", "../Respaldos")

    assert Settings().backup_dir == ruta_contenedor


@pytest.mark.parametrize(
    "campo,valor,mensaje",
    [
        ("fuente_ventas", "mysql", "FUENTE_VENTAS"),
        ("fuente_ventas", "dbisam", "FUENTE_VENTAS"),
        ("fuente_catalogo", "sqlite", "FUENTE_CATALOGO"),
        ("fuente_catalogo", "dbisam", "FUENTE_CATALOGO"),
        ("dbisam_sync_intervalo_minutos", 0, "DBISAM_SYNC_INTERVALO_MINUTOS"),
        ("dbisam_sync_solape_dias", 1, "DBISAM_SYNC_SOLAPE_DIAS"),
        ("dbisam_sync_recuperacion_dias", 5, "DBISAM_SYNC_RECUPERACION_DIAS"),
        ("dbisam_sync_reconciliacion_horas", 0, "DBISAM_SYNC_RECONCILIACION_HORAS"),
    ],
)
def test_config_fuente_y_sync_rechaza_valores_invalidos(campo, valor, mensaje):
    cfg = _settings_base(**{campo: valor})
    with pytest.raises(ValueError, match=mensaje):
        cfg.validar()
