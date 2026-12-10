import datetime as dt
import os
from pathlib import Path

from app.config import Settings
from app.services import catalogo_postgres, chat_dbisam
from app.services.dbisam_sync import sincronizar
from tests.conftest import RAG_PRUEBA, con_base
from tests.integration.test_dbisam_sync_idempotente import _crear_copia_sintetica
from tests.integration.test_dbisam_sync_ventas import _escribir_ventas


def test_catalogo_postgres_forma_exacta_y_despacho(bases_de_prueba, tmp_path: Path, monkeypatch):
    dsn_rag = con_base(os.environ["DATABASE_URL_RAG"], RAG_PRUEBA)
    carpeta = tmp_path / "Data"
    _crear_copia_sintetica(carpeta)
    _escribir_ventas(
        carpeta,
        cabeceras=[(1, 11, "0001", 1, True, 100.0, 1000.0, dt.datetime(2026, 12, 10, 0, 0))],
        lineas=[(101, 1, 11, "0001", 1, "P1", 2.0, dt.date(2026, 12, 9), 50.0)],
    )
    res = sincronizar(modo="auto", ruta_datos=carpeta, dsn_rag=dsn_rag)
    assert res.resultado == "ok"

    catalogo_postgres.obtener_datos_chat.cache_clear()
    datos = catalogo_postgres.obtener_datos_chat()
    assert datos["resumen"]["productos_catalogo"] == 2
    assert datos["resumen"]["productos_con_existencia"] == 1
    assert datos["resumen"]["productos_sin_fila_existencia"] == 1
    assert datos["deposito"] == "1"
    assert datos["ultima_fecha_venta"] == dt.date(2026, 12, 9)

    p2 = next(p for p in datos["productos"] if p["codigo"] == "P2")
    assert p2["stock"] is None

    monkeypatch.setattr(
        chat_dbisam,
        "get_settings",
        lambda: Settings(
            database_url_rag=dsn_rag,
            database_url_usuarios=os.environ["DATABASE_URL_USUARIOS"],
            jwt_secret="x" * 40,
            fuente_catalogo="postgres",
        ),
    )
    resumen = chat_dbisam.obtener_resumen_dashboard()
    assert resumen["productos_catalogo"] == 2
    nota = chat_dbisam.obtener_nota_corte_datos()
    assert "Última sincronización PostgreSQL" in nota
