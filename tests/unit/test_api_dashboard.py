"""Pruebas del resumen estadistico del Dashboard."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.deps import usuario_actual
from app.api.v1 import inventario


def _cliente(autenticado=True):
    aplicacion = FastAPI()
    aplicacion.include_router(inventario.router, prefix="/api/v1")
    if autenticado:
        aplicacion.dependency_overrides[usuario_actual] = lambda: {
            "id": 9,
            "rol": "admin",
        }
    return TestClient(aplicacion)


def test_resumen_dashboard_devuelve_indicadores_actividad_y_cargas(monkeypatch):
    llamadas = []

    def obtener_resumen(dias):
        llamadas.append(("resumen", dias))
        return {
            "total_productos_activos": 12,
            "total_proveedores": 3,
            "total_catalogos": 7,
            "cargas_por_dia": [{"fecha": "2026-11-25", "total": 2}],
        }

    def listar_archivos(limite):
        llamadas.append(("archivos", limite))
        return [
            {
                "id_archivo": 10,
                "nombre": "catalogo.pdf",
                "tipo": "pdf",
                "fecha_de_subida": "2026-11-25T09:30:00",
                "estado": "ok",
                "filas_ok": 7,
                "filas_error": 1,
                "proveedor": "Proveedor de prueba",
            }
        ]

    monkeypatch.setattr(
        inventario.inventario_model,
        "obtener_resumen_dashboard",
        obtener_resumen,
    )
    monkeypatch.setattr(
        inventario.inventario_model,
        "listar_archivos",
        listar_archivos,
    )

    respuesta = _cliente().get("/api/v1/inventario/dashboard/resumen")

    assert respuesta.status_code == 200
    assert respuesta.json()["total_productos_activos"] == 12
    assert respuesta.json()["total_proveedores"] == 3
    assert respuesta.json()["total_catalogos"] == 7
    assert respuesta.json()["cargas_por_dia"] == [
        {"fecha": "2026-11-25", "total": 2}
    ]
    assert respuesta.json()["cargas_recientes"][0]["nombre"] == "catalogo.pdf"
    assert llamadas == [("resumen", 30), ("archivos", 5)]


def test_resumen_dashboard_requiere_sesion():
    respuesta = _cliente(autenticado=False).get(
        "/api/v1/inventario/dashboard/resumen"
    )

    assert respuesta.status_code == 401


def test_dashboard_devuelve_resumen_de_la_copia_dbisam(monkeypatch):
    resumen = {
        "productos_catalogo": 3,
        "productos_con_existencia": 2,
        "productos_sin_fila_existencia": 1,
        "unidades_registradas": 7.0,
        "unidades_positivas_registradas": 7.0,
        "productos_mayor_existencia": [
            {"nombre": "Martillo", "codigo": "A-1", "unidades": 7.0}
        ],
        "deposito": "01",
        "fuente": "Copia DBISAM de pruebas · existencias SinvDep",
        "corte": "Copia DBISAM de pruebas · tabla SinvDep",
        "fecha_actualizacion": None,
    }
    monkeypatch.setattr(
        inventario.chat_dbisam,
        "obtener_resumen_dashboard",
        lambda: resumen,
    )

    respuesta = _cliente().get("/api/v1/inventario/dashboard/dbisam")

    assert respuesta.status_code == 200
    assert respuesta.json() == resumen


def test_dashboard_informa_si_la_copia_dbisam_no_esta_disponible(monkeypatch):
    def sin_copia():
        raise inventario.chat_dbisam.FuenteDBISAMNoDisponible(
            "La copia DBISAM no está montada."
        )

    monkeypatch.setattr(
        inventario.chat_dbisam,
        "obtener_resumen_dashboard",
        sin_copia,
    )

    respuesta = _cliente().get("/api/v1/inventario/dashboard/dbisam")

    assert respuesta.status_code == 503
    assert respuesta.json()["detail"] == "La copia DBISAM no está montada."


def test_dashboard_dbisam_requiere_sesion():
    respuesta = _cliente(autenticado=False).get(
        "/api/v1/inventario/dashboard/dbisam"
    )

    assert respuesta.status_code == 401
