import datetime as dt
import os
from pathlib import Path

from app.config import Settings
from app.services import estadisticas_ventas, ventas_postgres
from app.services.dbisam_sync import sincronizar
from tests.conftest import RAG_PRUEBA, con_base
from tests.integration.test_dbisam_sync_idempotente import _crear_copia_sintetica
from tests.integration.test_dbisam_sync_ventas import _escribir_ventas


def test_ventas_postgres_equivalencia_resumen_y_avanzado(bases_de_prueba, tmp_path: Path, monkeypatch):
    dsn_rag = con_base(os.environ["DATABASE_URL_RAG"], RAG_PRUEBA)
    carpeta = tmp_path / "Data"
    _crear_copia_sintetica(carpeta)
    _escribir_ventas(
        carpeta,
        cabeceras=[
            (1, 11, "0001", 1, True, 100.0, 1000.0, dt.datetime(2026, 12, 10, 0, 0)),
            (2, 11, "0002", 1, True, 50.0, 1000.0, dt.datetime(2026, 12, 10, 0, 0)),
        ],
        lineas=[
            (101, 1, 11, "0001", 1, "P1", 2.0, dt.date(2026, 12, 9), 50.0),
            (102, 2, 11, "0002", 1, "P2", 1.0, dt.date(2026, 12, 9), 50.0),
        ],
    )
    res = sincronizar(modo="auto", ruta_datos=carpeta, dsn_rag=dsn_rag)
    assert res.resultado == "ok"

    desde = dt.date(2026, 12, 1)
    hasta = dt.date(2026, 12, 10)
    monkeypatch.setattr(estadisticas_ventas, "RUTA_DBISAM", carpeta)

    est_db = estadisticas_ventas.obtener_estadisticas(desde, hasta, incluir_productos=True)
    est_pg = ventas_postgres.obtener_estadisticas(desde, hasta, incluir_productos=True)

    assert est_pg["resumen"] == est_db["resumen"]
    assert est_pg["mas_vendidos"] == est_db["mas_vendidos"]
    assert est_pg["menos_vendidos"] == est_db["menos_vendidos"]
    assert est_pg["tendencia"] == est_db["tendencia"]
    assert est_pg["totales_por_dia"] == est_db["totales_por_dia"]

    av_db = estadisticas_ventas.obtener_resumen_ventas_avanzado(desde, hasta)
    av_pg = ventas_postgres.obtener_resumen_ventas_avanzado(desde, hasta)
    assert av_pg == av_db

    # Verificar despacho por FUENTE_VENTAS=postgres
    monkeypatch.setattr(
        estadisticas_ventas,
        "get_settings",
        lambda: Settings(
            database_url_rag=dsn_rag,
            database_url_usuarios=os.environ["DATABASE_URL_USUARIOS"],
            jwt_secret="x" * 40,
            fuente_ventas="postgres",
        ),
    )
    est_despacho = estadisticas_ventas.obtener_estadisticas(desde, hasta)
    assert est_despacho["fuente"] == "PostgreSQL · espejo DBISAM"
