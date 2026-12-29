from datetime import date

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.deps import usuario_actual
from app.api.v1 import estadisticas_ventas as api_estadisticas_ventas
from app.services import chat_dbisam

PERMISO = api_estadisticas_ventas.PERMISO_ESTADISTICAS_VENTAS


def _cliente(permisos=None, autenticado=True):
    aplicacion = FastAPI()
    aplicacion.include_router(api_estadisticas_ventas.router, prefix="/api/v1")
    if autenticado:
        aplicacion.dependency_overrides[usuario_actual] = lambda: {
            "id": 9,
            "rol": "admin",
            "permisos": list(permisos or []),
        }
    return TestClient(aplicacion)


def test_estadisticas_ventas_exigen_permiso():
    respuesta = _cliente(permisos=[]).get(
        "/api/v1/estadisticas-ventas",
        params={"desde": "2026-04-01", "hasta": "2026-04-30"},
    )

    assert respuesta.status_code == 403


def test_estadisticas_ventas_exigen_sesion():
    respuesta = _cliente(autenticado=False).get(
        "/api/v1/estadisticas-ventas",
        params={"desde": "2026-04-01", "hasta": "2026-04-30"},
    )

    assert respuesta.status_code == 401


def test_excel_estadisticas_ventas_exige_permiso():
    respuesta = _cliente(permisos=[]).get(
        "/api/v1/estadisticas-ventas/xlsx",
        params={
            "desde": "2026-04-01",
            "hasta": "2026-04-30",
            "seccion": "mas_vendidos",
        },
    )

    assert respuesta.status_code == 403


def test_excel_estadisticas_descarga_archivo_y_registra_rango(monkeypatch):
    archivo = api_estadisticas_ventas.reportes_excel.ArchivoExcelReporte(
        contenido=b"excel",
        nombre="reporte-ventas_2026-04-01_2026-04-30.xlsx",
        filas=18,
    )
    eventos = []
    monkeypatch.setattr(
        api_estadisticas_ventas.reportes_excel,
        "generar_excel_estadisticas",
        lambda desde, hasta, seccion: archivo,
    )
    monkeypatch.setattr(
        api_estadisticas_ventas,
        "registrar_evento",
        lambda *args, **kwargs: eventos.append((args, kwargs)),
    )

    respuesta = _cliente(permisos=[PERMISO]).get(
        "/api/v1/estadisticas-ventas/xlsx",
        params={
            "desde": "2026-04-01",
            "hasta": "2026-04-30",
            "seccion": "mas_vendidos",
        },
    )

    assert respuesta.status_code == 200
    assert respuesta.content == b"excel"
    assert respuesta.headers["content-type"] == (
        api_estadisticas_ventas.reportes_excel.TIPO_XLSX
    )
    assert eventos[0][1]["detalle"] == {
        "desde": "2026-04-01",
        "hasta": "2026-04-30",
        "seccion": "mas_vendidos",
        "filas": 18,
    }


def test_preferencia_inicial_exige_permiso():
    respuesta = _cliente(permisos=[]).get(
        "/api/v1/estadisticas-ventas/preferencia"
    )

    assert respuesta.status_code == 403


def test_preferencia_inicial_por_defecto_es_mes_actual(monkeypatch):
    recibido = []
    monkeypatch.setattr(
        api_estadisticas_ventas.preferencia_estadisticas_ventas,
        "obtener",
        lambda id_usuario: recibido.append(id_usuario)
        or {"periodo": "mes_actual", "desde": None, "hasta": None},
    )

    respuesta = _cliente(permisos=[PERMISO]).get(
        "/api/v1/estadisticas-ventas/preferencia"
    )

    assert respuesta.status_code == 200
    assert respuesta.json() == {
        "periodo": "mes_actual",
        "desde": None,
        "hasta": None,
    }
    assert recibido == [9]


def test_guardar_preferencia_personalizada(monkeypatch):
    recibidos = []

    def guardar(id_usuario, periodo, desde, hasta):
        preferencia = {
            "periodo": periodo,
            "desde": desde,
            "hasta": hasta,
        }
        recibidos.append((id_usuario, preferencia))
        return preferencia

    monkeypatch.setattr(
        api_estadisticas_ventas.preferencia_estadisticas_ventas,
        "guardar",
        guardar,
    )

    respuesta = _cliente(permisos=[PERMISO]).put(
        "/api/v1/estadisticas-ventas/preferencia",
        json={
            "periodo": "personalizado",
            "desde": "2024-01-01",
            "hasta": "2024-12-31",
        },
    )

    assert respuesta.status_code == 200
    assert respuesta.json() == {
        "periodo": "personalizado",
        "desde": "2024-01-01",
        "hasta": "2024-12-31",
    }
    assert recibidos == [
        (9, {
            "periodo": "personalizado",
            "desde": date(2024, 1, 1),
            "hasta": date(2024, 12, 31),
        })
    ]


def test_preferencia_personalizada_rechaza_rango_invalido(monkeypatch):
    monkeypatch.setattr(
        api_estadisticas_ventas.preferencia_estadisticas_ventas,
        "guardar",
        lambda *_args: pytest.fail("No debe guardar un rango inválido"),
    )

    respuesta = _cliente(permisos=[PERMISO]).put(
        "/api/v1/estadisticas-ventas/preferencia",
        json={
            "periodo": "personalizado",
            "desde": "2010-01-01",
            "hasta": "2026-01-01",
        },
    )

    assert respuesta.status_code == 422


def test_estadisticas_ventas_devuelven_datos_del_servicio(monkeypatch):
    esperado = {
        "desde": date(2026, 4, 1),
        "hasta": date(2026, 4, 30),
        "agrupacion": "dia",
        "resumen": {
            "total_neto": 100.0,
            "ventas_validas": 1,
            "unidades_netas": 2.0,
            "promedio_neto": 100.0,
            "productos_sin_ventas": 3,
        },
        "tendencia": [
            {
                "periodo": "2026-04-10",
                "total_neto": 100.0,
                "unidades_netas": 2.0,
            }
        ],
        "totales_por_dia": [
            {"fecha": date(2026, 4, 10), "total_neto": 100.0}
        ],
        "mas_vendidos": [
            {"codigo": "A-1", "nombre": "Martillo", "unidades_netas": 2.0}
        ],
        "menos_vendidos": [
            {"codigo": "A-1", "nombre": "Martillo", "unidades_netas": 2.0}
        ],
        "fuente": "Copia DBISAM",
        "snapshot": {
            "estado": "disponible",
            "fecha_actualizacion": "2026-04-30T12:00:00+00:00",
            "antiguedad_segundos": 60,
        },
        "nota": "Total neto, no cobrado.",
    }
    tasas = {
        "bcv": {
            "valor": 52.5,
            "fuente": "DolarAPI (oficial BCV)",
            "actualizada": "2026-04-30T12:00:00-04:00",
            "motivo": None,
        },
        "interna": {
            "valor": None,
            "fuente": "Base de datos (dbisam_tasa)",
            "actualizada": None,
            "motivo": "Sin datos de tasa interna en la base de datos.",
        },
    }
    monkeypatch.setattr(
        api_estadisticas_ventas.estadisticas_ventas,
        "obtener_estadisticas",
        lambda desde, hasta: esperado,
    )
    monkeypatch.setattr(
        api_estadisticas_ventas.tasas_cambio,
        "obtener_tasas",
        lambda *_args, **_kwargs: tasas,
    )
    monkeypatch.setattr(
        api_estadisticas_ventas.tasas_cambio,
        "_tasa_bcv_aplicable",
        lambda _fecha: {"valor": 52.5},
    )

    respuesta = _cliente(permisos=[PERMISO]).get(
        "/api/v1/estadisticas-ventas",
        params={"desde": "2026-04-01", "hasta": "2026-04-30"},
    )

    assert respuesta.status_code == 200
    assert respuesta.json()["resumen"]["ventas_validas"] == 1
    assert respuesta.json()["mas_vendidos"][0]["codigo"] == "A-1"
    assert respuesta.json()["tasas"] == tasas
    assert respuesta.json()["conversion_bcv"] == {
        "metodo": "diaria",
        "fechas_sin_tasa": [],
    }
    # 100 Bs ÷ 52.5 Bs/USD = 1.90 USD; sin tasa interna no se convierte.
    assert respuesta.json()["resumen"]["total_neto_usd_bcv"] == 1.9
    assert respuesta.json()["resumen"]["total_neto_usd_interna"] is None
    assert respuesta.json()["resumen"]["promedio_neto_usd_bcv"] == 1.9
    assert respuesta.json()["resumen"]["promedio_neto_usd_interna"] is None


def test_api_conversion_bcv_usa_tasa_distinta_por_dia(monkeypatch):
    respuesta_base = {
        "desde": date(2026, 4, 4),
        "hasta": date(2026, 4, 5),
        "agrupacion": "dia",
        "resumen": {
            "total_neto": 300.0,
            "ventas_validas": 2,
            "unidades_netas": 2.0,
            "promedio_neto": 150.0,
            "productos_sin_ventas": 0,
        },
        "totales_por_dia": [
            {"fecha": date(2026, 4, 4), "total_neto": 100.0},
            {"fecha": date(2026, 4, 5), "total_neto": 200.0},
        ],
        "tendencia": [],
        "mas_vendidos": [],
        "menos_vendidos": [],
        "fuente": "PostgreSQL · espejo DBISAM",
        "snapshot": {
            "estado": "disponible",
            "fecha_actualizacion": "2026-04-05T12:00:00+00:00",
            "antiguedad_segundos": 60,
        },
        "nota": "Total neto, no cobrado.",
    }
    tasas = {
        "bcv": {
            "valor": 100.0,
            "fuente": "DolarAPI (oficial BCV)",
            "actualizada": "2026-04-05",
            "motivo": None,
        },
        "interna": {
            "valor": None,
            "fuente": "Base de datos (dbisam_tasa)",
            "actualizada": None,
            "motivo": "Sin datos de tasa interna en la base de datos.",
        },
    }
    monkeypatch.setattr(
        api_estadisticas_ventas.estadisticas_ventas,
        "obtener_estadisticas",
        lambda *_args, **_kwargs: respuesta_base,
    )
    monkeypatch.setattr(
        api_estadisticas_ventas.tasas_cambio,
        "obtener_tasas",
        lambda *_args, **_kwargs: tasas,
    )
    monkeypatch.setattr(
        api_estadisticas_ventas.tasas_cambio,
        "_tasa_bcv_aplicable",
        lambda fecha: {"valor": 50.0 if fecha.day == 4 else 100.0},
    )

    respuesta = _cliente(permisos=[PERMISO]).get(
        "/api/v1/estadisticas-ventas",
        params={"desde": "2026-04-04", "hasta": "2026-04-05"},
    )

    assert respuesta.status_code == 200
    assert respuesta.json()["resumen"]["total_neto_usd_bcv"] == 4.0
    assert respuesta.json()["resumen"]["promedio_neto_usd_bcv"] == 2.0


def test_estadisticas_ventas_muestran_error_de_fuente(monkeypatch):
    def sin_fuente(_desde, _hasta):
        raise chat_dbisam.FuenteDBISAMNoDisponible("Faltan tablas DBISAM.")

    monkeypatch.setattr(
        api_estadisticas_ventas.estadisticas_ventas,
        "obtener_estadisticas",
        sin_fuente,
    )

    respuesta = _cliente(permisos=[PERMISO]).get(
        "/api/v1/estadisticas-ventas",
        params={"desde": "2026-04-01", "hasta": "2026-04-30"},
    )

    assert respuesta.status_code == 503
    assert respuesta.json()["detail"] == "Faltan tablas DBISAM."
