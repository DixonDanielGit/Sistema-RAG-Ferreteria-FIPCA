from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app.services import chat_dbisam


@pytest.fixture(autouse=True)
def fuentes_dbisam_en_unitarias(monkeypatch):
    """Aisla las pruebas unitarias del valor de FUENTE_* en .env."""
    from app.services import estadisticas_ventas

    ajustes = SimpleNamespace(
        fuente_catalogo="dbisam",
        fuente_ventas="dbisam",
    )
    monkeypatch.setattr(chat_dbisam, "get_settings", lambda: ajustes)
    monkeypatch.setattr(estadisticas_ventas, "get_settings", lambda: ajustes)


@pytest.fixture
def datos_chat_dbisam(monkeypatch, tmp_path):
    tablas = {
        "Sinventario.dat": [
            {
                "FI_CODIGO": "A-1",
                "FI_DESCRIPCION": "Martillo",
                "FI_CATEGORIA": "02",
                "FI_MARCA": "FuerzaPro",
            },
            {
                "FI_CODIGO": "B-2",
                "FI_DESCRIPCION": "Taladro",
                "FI_CATEGORIA": "02",
                "FI_MARCA": "FuerzaPro",
            },
            {
                "FI_CODIGO": "C-3",
                "FI_DESCRIPCION": "Cinta",
                "FI_CATEGORIA": "03",
                "FI_MARCA": "OtraMarca",
            },
        ],
        "SinvDep.dat": [
            {
                "FT_CODIGOPRODUCTO": "A-1",
                "FT_CODIGODEPOSITO": "01",
                "FT_EXISTENCIA": 7.0,
            },
            {
                "FT_CODIGOPRODUCTO": "C-3",
                "FT_CODIGODEPOSITO": "01",
                "FT_EXISTENCIA": 0.0,
            },
        ],
        "Scategoria.dat": [
            {"FD_CODIGO": "02", "FD_DESCRIPCION": "Herramientas"},
            {"FD_CODIGO": "03", "FD_DESCRIPCION": "Adhesivos"},
        ],
    }

    def leer_tabla(ruta, _campos):
        return tablas[ruta.name]

    snapshot = SimpleNamespace(
        capturado_en=datetime.now(timezone.utc),
        marcas_archivos={},
    )
    monkeypatch.setattr(chat_dbisam, "RUTA_DBISAM", tmp_path)
    monkeypatch.setattr(chat_dbisam, "leer_tabla_dbisam", leer_tabla)
    monkeypatch.setattr(
        chat_dbisam, "obtener_snapshot_actual", lambda: snapshot
    )
    monkeypatch.setattr(
        chat_dbisam,
        "obtener_metadatos_snapshot",
        lambda: {
            "estado": "disponible",
            "fecha_actualizacion": None,
            "antiguedad_segundos": 0,
        },
    )
    monkeypatch.setattr(
        chat_dbisam,
        "tabla_disponible_snapshot",
        lambda ruta: ruta.name in tablas,
    )
    chat_dbisam._cargar_datos.cache_clear()
    yield chat_dbisam._cargar_datos()
    chat_dbisam._cargar_datos.cache_clear()
