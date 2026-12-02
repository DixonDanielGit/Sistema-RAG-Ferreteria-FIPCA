"""Pruebas del medidor de latencia del chat, sin leer la copia DBISAM.

Comprueban los calculos de percentiles, el formateo del informe y la
normalizacion de la ruta configurada.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from tests import medir_chat_dbisam as medidor


def test_percentil_interpola_entre_valores():
    assert medidor._percentil([10.0, 20.0], 0.50) == 15.0
    assert medidor._percentil([10.0, 20.0], 0.00) == 10.0
    assert medidor._percentil([10.0, 20.0], 1.00) == 20.0


def test_percentil_sin_valores_devuelve_cero():
    assert medidor._percentil([], 0.95) == 0.0


def test_resumen_latencias_incluye_percentiles_y_media():
    resumen = medidor._resumen_latencias([100.0, 200.0, 300.0])

    assert resumen["n"] == 3
    assert resumen["min"] == 100.0
    assert resumen["p50"] == 200.0
    assert resumen["p95"] == 290.0
    assert resumen["max"] == 300.0
    assert resumen["media"] == 200.0


def test_ruta_datos_quita_comillas_y_resuelve_relativas(tmp_path, monkeypatch):
    monkeypatch.setattr(medidor, "RAIZ", tmp_path)
    relativa = tmp_path / "copia" / "Data"
    relativa.mkdir(parents=True)

    assert medidor._ruta_datos('"copia/Data"') == relativa


def test_informe_markdown_incluye_todas_las_secciones():
    resumen = medidor._resumen_latencias([1.0, 2.0, 3.0])
    resultado = {
        "entorno": {"Copia DBISAM": "C:/copia/Data", "Productos": "3"},
        "catalogo_frio_ms": 120.0,
        "chat_inventario": {
            "stock_total": {
                "consulta": "¿Cuánto stock total está registrado?",
                "resumen": resumen,
            }
        },
        "chat_ventas": {
            "ventas_hoy": {
                "consulta": "¿Cuánto se vendió hoy?",
                "resumen": resumen,
            }
        },
        "reporte_ventas": {
            "reporte_ventas": {
                "consulta": "obtener_estadisticas(2026-01-01, 2026-12-31)",
                "resumen": resumen,
            }
        },
        "exportaciones": {
            "exportar_catalogo": {
                "consulta": "Dame una lista de todos los productos",
                "resumen": resumen,
            }
        },
    }

    informe = medidor._informe_markdown(resultado)

    assert "# Medicion de latencia del chat y los reportes DBISAM" in informe
    assert "## Consultas de inventario del chat" in informe
    assert "## Consultas de ventas del chat" in informe
    assert "## Reporte de estadisticas de ventas" in informe
    assert "## Exportaciones XLSX del chat" in informe
    assert "## Metodo" in informe
    assert "## Alcance" in informe
    assert "120.00" in informe
    assert "C:/copia/Data" in informe


def test_entorno_informa_tablas_ausentes_sin_fallar(tmp_path):
    entorno = medidor._entorno(
        tmp_path,
        productos=10,
        desde=date(2026, 1, 1),
        hasta=date(2026, 12, 31),
    )

    assert entorno["Productos"] == "10"
    assert entorno["Anulaciones/SOperacionInv.dat"] == "no encontrada"
    assert entorno["Rango del reporte"] == "2026-01-01 a 2026-12-31"
