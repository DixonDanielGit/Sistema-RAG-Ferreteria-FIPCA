"""Pruebas del modelo de datos estadisticos del Dashboard."""

from datetime import date

from app.models import inventario


def test_obtener_resumen_dashboard_compone_totales_y_dias(monkeypatch):
    llamadas = []

    def consultar_uno(sql, parametros=None, *, rag=False):
        llamadas.append(("totales", parametros, rag))
        return {
            "total_productos_activos": 18,
            "total_proveedores": 4,
            "total_catalogos": 6,
        }

    def consultar_todos(sql, parametros=None, *, rag=False):
        llamadas.append(("cargas", parametros, rag))
        return [
            {"fecha": date(2026, 11, 24), "total": 0},
            {"fecha": date(2026, 11, 25), "total": 2},
        ]

    monkeypatch.setattr(inventario, "consultar_uno", consultar_uno)
    monkeypatch.setattr(inventario, "consultar_todos", consultar_todos)

    resumen = inventario.obtener_resumen_dashboard(dias=30)

    assert resumen == {
        "total_productos_activos": 18,
        "total_proveedores": 4,
        "total_catalogos": 6,
        "cargas_por_dia": [
            {"fecha": date(2026, 11, 24), "total": 0},
            {"fecha": date(2026, 11, 25), "total": 2},
        ],
    }
    assert llamadas == [
        ("totales", None, True),
        ("cargas", (30,), True),
    ]
