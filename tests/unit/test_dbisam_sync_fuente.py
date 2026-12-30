"""Comprobacion previa de la fuente DBISAM en solo lectura."""

from pathlib import Path

import pytest

from app.config import Settings
from app.services import dbisam_sync as sync


def test_comprobar_fuente_valida_carpeta_y_lee_solo_cabeceras(tmp_path):
    (tmp_path / "SOperacionInv.dat").write_bytes(b"DBISAM" + b"\x00" * 600)
    (tmp_path / "SDetalleVenta.dat").write_bytes(b"DBISAM" + b"\x00" * 600)
    (tmp_path / "Sinventario.dat").write_bytes(b"DBISAM" + b"\x00" * 600)
    anulaciones = tmp_path / "Anulaciones"
    anulaciones.mkdir()
    (anulaciones / "SOperacionInv.dat").write_bytes(b"DBISAM" + b"\x00" * 600)

    disponible, mensaje = sync.comprobar_fuente(tmp_path)

    assert disponible is True
    assert "solo lectura" in mensaje


def test_comprobar_fuente_rechaza_ruta_ausente(tmp_path):
    disponible, mensaje = sync.comprobar_fuente(tmp_path / "inexistente")

    assert disponible is False
    assert "no esta disponible" in mensaje


def test_comprobar_fuente_solo_abre_archivos_en_lectura(tmp_path, monkeypatch):
    archivos = [
        tmp_path / "SOperacionInv.dat",
        tmp_path / "SDetalleVenta.dat",
        tmp_path / "Sinventario.dat",
    ]
    anulaciones = tmp_path / "Anulaciones"
    anulaciones.mkdir()
    archivos.append(anulaciones / "SOperacionInv.dat")
    for archivo in archivos:
        archivo.write_bytes(b"DBISAM" + b"\x00" * 600)
    contenido_antes = {archivo: archivo.read_bytes() for archivo in archivos}
    modos = []
    abrir_original = Path.open

    def abrir_espia(self, mode="r", *args, **kwargs):
        modos.append(mode)
        return abrir_original(self, mode, *args, **kwargs)

    monkeypatch.setattr(Path, "open", abrir_espia)

    disponible, _ = sync.comprobar_fuente(tmp_path)

    assert disponible is True
    assert modos == ["rb"] * len(archivos)
    assert all(archivo.read_bytes() == contenido_antes[archivo] for archivo in archivos)


def test_detecta_cambio_de_archivo_opcional_sin_releer_archivo_igual(tmp_path):
    ruta = tmp_path / "SDetalleCompra.dat"
    ruta.write_bytes(b"compras")
    marca = sync._marca_fuente(ruta)
    assert marca is not None

    assert (
        sync._fuente_cambio(
            ruta, "SDetalleCompra.dat", {"SDetalleCompra.dat": marca}
        )
        is False
    )
    assert sync._fuente_cambio(ruta, "SDetalleCompra.dat", {}) is True
    assert sync._fuente_cambio(None, "SDetalleCompra.dat", {}) is False

    ruta.write_bytes(b"compras actualizadas")
    assert (
        sync._fuente_cambio(
            ruta, "SDetalleCompra.dat", {"SDetalleCompra.dat": marca}
        )
        is True
    )


def test_configuracion_valida_timeout_y_preflight(monkeypatch):
    monkeypatch.setenv("FUENTE_VENTAS", "postgres")
    monkeypatch.setenv("FUENTE_CATALOGO", "postgres")
    monkeypatch.setenv("DBISAM_SYNC_TIMEOUT_SEGUNDOS", "15")
    config = Settings()

    with pytest.raises(ValueError, match="DBISAM_SYNC_TIMEOUT_SEGUNDOS"):
        config.validar()

    monkeypatch.setenv("DBISAM_SYNC_TIMEOUT_SEGUNDOS", "900")
    monkeypatch.setenv("DBISAM_SYNC_PREFLIGHT_SEGUNDOS", "10")
    config = Settings()
    config.validar()
    assert config.dbisam_sync_timeout_segundos == 900
