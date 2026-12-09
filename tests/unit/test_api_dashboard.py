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


def test_reporte_dashboard_descarga_excel_y_registra_la_exportacion(monkeypatch):
    archivo = inventario.reportes_excel.ArchivoExcelReporte(
        contenido=b"excel",
        nombre="reporte-dashboard.xlsx",
        filas=12,
    )
    eventos = []
    monkeypatch.setattr(
        inventario.reportes_excel,
        "generar_excel_dashboard",
        lambda seccion: archivo,
    )
    monkeypatch.setattr(
        inventario,
        "registrar_evento",
        lambda *args, **kwargs: eventos.append((args, kwargs)),
    )

    respuesta = _cliente().get(
        "/api/v1/inventario/dashboard/xlsx",
        params={"seccion": "productos"},
    )

    assert respuesta.status_code == 200
    assert respuesta.content == b"excel"
    assert respuesta.headers["content-type"] == inventario.reportes_excel.TIPO_XLSX
    assert respuesta.headers["content-disposition"] == (
        'attachment; filename="reporte-dashboard.xlsx"'
    )
    assert eventos[0][1]["detalle"] == {
        "seccion": "productos",
        "filas": 12,
    }


def test_descarga_reporte_dashboard_requiere_sesion():
    respuesta = _cliente(autenticado=False).get(
        "/api/v1/inventario/dashboard/xlsx",
        params={"seccion": "productos"},
    )

    assert respuesta.status_code == 401


def test_dashboard_devuelve_resumen_de_la_copia_dbisam(monkeypatch):
    resumen = {
        "productos_catalogo": 3,
        "productos_con_existencia": 2,
        "productos_sin_fila_existencia": 1,
        "productos_con_existencia_positiva": 1,
        "productos_agotados": 1,
        "productos_con_existencia_negativa": 0,
        "unidades_registradas": 7.0,
        "unidades_positivas_registradas": 7.0,
        "productos_mayor_existencia": [
            {"nombre": "Martillo", "codigo": "A-1", "unidades": 7.0}
        ],
        "existencias_por_categoria": [
            {"nombre": "Herramientas", "unidades": 7.0, "referencias": 1},
            {"nombre": "Adhesivos", "unidades": 0.0, "referencias": 1},
        ],
        "deposito": "01",
        "fuente": "Copia DBISAM · solo lectura",
        "corte": "Tabla SinvDep",
        "fecha_actualizacion": None,
        "estado_snapshot": "disponible",
        "antiguedad_snapshot_segundos": 0,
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
