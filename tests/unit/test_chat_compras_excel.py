from __future__ import annotations

from datetime import date
from io import BytesIO

import pytest
from openpyxl import load_workbook

from app.services import (
    chat_dbisam,
    chat_exportaciones,
    chat_intents,
    estadisticas_ventas,
    ventas_postgres,
)

_PRODUCTOS = [
    {
        "codigo": "CT-I",
        "nombre": "CEMENTO GRIS SACO 42,5KG",
        "categoria": "FERRETERIA",
        "marca": "",
        "stock": 100.0,
    },
    {
        "codigo": "C-3",
        "nombre": "CINTA AISLANTE",
        "categoria": "ADHESIVOS",
        "marca": "",
        "stock": 50.0,
    },
]


def _datos_catalogo() -> dict:
    return {
        "productos": _PRODUCTOS,
        "resumen": {},
        "deposito": "01",
        "fecha_archivo_copia": None,
        "ultima_fecha_venta": None,
    }


def _resultado_estadisticas() -> dict:
    return {
        "desde": date(2026, 12, 1),
        "hasta": date(2026, 12, 19),
        "compras_validas": 2,
        "total_neto": 123.45,
        "unidades": 35.0,
        "ultima_compra": {
            "documento": "D-002",
            "fecha": date(2026, 12, 5),
            "total_neto": 50.0,
        },
        "ultima_fecha_compra": date(2026, 12, 5),
    }


def _resultado_detalle() -> dict:
    return {
        "desde": date(2026, 12, 1),
        "hasta": date(2026, 12, 19),
        "codigos_producto": [],
        "lineas": [
            {
                "codigo_proveedor": "P1",
                "proveedor": "PROVEEDOR UNO",
                "id_operacion": 1,
                "tipo_operacion": 6,
                "documento": "D-001",
                "fecha": date(2026, 12, 2),
                "codigo": "CT-I",
                "descripcion": "CEMENTO GRIS SACO 42,5KG",
                "cantidad": 10.0,
                "costo_unitario": 5.0,
                "costo_total": 50.0,
            },
            {
                "codigo_proveedor": "P2",
                "proveedor": "PROVEEDOR DOS",
                "id_operacion": 2,
                "tipo_operacion": 6,
                "documento": "D-002",
                "fecha": date(2026, 12, 5),
                "codigo": "CT-I",
                "descripcion": "CEMENTO GRIS SACO 42,5KG",
                "cantidad": 20.0,
                "costo_unitario": 2.5,
                "costo_total": 50.0,
            },
            {
                "codigo_proveedor": "N/D",
                "proveedor": "Proveedor no identificado",
                "id_operacion": 3,
                "tipo_operacion": 6,
                "documento": "D-003",
                "fecha": date(2026, 12, 6),
                "codigo": "C-3",
                "descripcion": "CINTA AISLANTE",
                "cantidad": 5.0,
                "costo_unitario": None,
                "costo_total": None,
            },
        ],
        "productos": [
            {
                "codigo": "CT-I",
                "descripcion": "CEMENTO GRIS SACO 42,5KG",
                "cantidad": 30.0,
                "lineas": 2,
                "compras": 2,
                "costo_unitario_promedio": 3.3333,
                "costo_total": 100.0,
            },
            {
                "codigo": "C-3",
                "descripcion": "CINTA AISLANTE",
                "cantidad": 5.0,
                "lineas": 1,
                "compras": 1,
                "costo_unitario_promedio": None,
                "costo_total": None,
            },
        ],
        "total_lineas": 3,
        "total_productos": 2,
        "total_unidades": 35.0,
        "total_estimado": 100.0,
        "lineas_sin_costo": 1,
    }


@pytest.mark.parametrize(
    "pregunta",
    (
        "¿Cuántas compras hubo este mes?",
        "¿Cuánto compramos este mes?",
        "¿Cuál fue la última compra registrada?",
    ),
)
def test_compras_periodo_siguen_exportando(monkeypatch, pregunta):
    monkeypatch.setattr(chat_dbisam, "_cargar_datos", _datos_catalogo)
    monkeypatch.setattr(
        chat_dbisam, "_fecha_actual_ventas", lambda: date(2026, 12, 19)
    )
    deteccion = chat_intents.detectar(pregunta, _PRODUCTOS)

    assert deteccion is not None
    assert deteccion.clave == "compras_periodo"
    assert (
        chat_dbisam.intencion_exportacion_excel(pregunta)
        == "compras_periodo"
    )


def test_obtener_compras_detalladas_periodo_agrupa_productos_y_costos(
    monkeypatch,
):
    capturado = {}

    def fake_todos(sql, params=None, **kwargs):
        capturado["sql"] = sql
        capturado["params"] = params
        capturado["kwargs"] = kwargs
        return [
            {
                "codigo_proveedor": "P1",
                "proveedor": "PROVEEDOR UNO",
                "id_operacion": 1,
                "tipo_operacion": 6,
                "documento": "D-001",
                "fecha": date(2026, 12, 2),
                "codigo": "CT-I",
                "descripcion": "CEMENTO GRIS SACO 42,5KG",
                "cantidad": 10.0,
                "costo_actual_ext": 5.0,
                "precio_con_descuento": 99.0,
            },
            {
                "codigo_proveedor": "P2",
                "proveedor": "PROVEEDOR DOS",
                "id_operacion": 2,
                "tipo_operacion": 6,
                "documento": "D-002",
                "fecha": date(2026, 12, 5),
                "codigo": "CT-I",
                "descripcion": "CEMENTO GRIS SACO 42,5KG",
                "cantidad": 20.0,
                "costo_actual_ext": None,
                "precio_con_descuento": 2.5,
            },
            {
                "codigo_proveedor": "",
                "proveedor": "",
                "id_operacion": 3,
                "tipo_operacion": 6,
                "documento": "D-003",
                "fecha": date(2026, 12, 6),
                "codigo": "C-3",
                "descripcion": "CINTA AISLANTE",
                "cantidad": 5.0,
                "costo_actual_ext": 0.0,
                "precio_con_descuento": None,
            },
        ]

    monkeypatch.setattr(ventas_postgres, "consultar_todos", fake_todos)

    resultado = ventas_postgres.obtener_compras_detalladas_periodo(
        date(2026, 12, 1),
        date(2026, 12, 19),
    )

    assert "BETWEEN %s AND %s" in capturado["sql"]
    assert capturado["params"] == (
        date(2026, 12, 1),
        date(2026, 12, 19),
    )
    assert capturado["kwargs"] == {"rag": True}
    assert resultado["total_lineas"] == 3
    assert resultado["total_productos"] == 2
    assert resultado["total_unidades"] == 35.0
    assert resultado["total_estimado"] == 100.0
    assert resultado["lineas_sin_costo"] == 1
    primero, segundo = resultado["productos"]
    assert primero["codigo"] == "CT-I"
    assert primero["cantidad"] == 30.0
    assert primero["lineas"] == 2
    assert primero["compras"] == 2
    assert primero["costo_unitario_promedio"] == 3.3333
    assert primero["costo_total"] == 100.0
    assert segundo["codigo"] == "C-3"
    assert segundo["costo_unitario_promedio"] is None
    assert segundo["costo_total"] is None
    assert resultado["lineas"][0]["proveedor"] == "PROVEEDOR UNO"
    assert resultado["lineas"][0]["costo_unitario"] == 5.0
    assert resultado["lineas"][2]["codigo_proveedor"] == "N/D"
    assert resultado["lineas"][2]["proveedor"] == (
        "Proveedor no identificado"
    )


def test_exportar_compras_periodo_incluye_productos_cantidad_y_precio(
    monkeypatch,
):
    monkeypatch.setattr(chat_dbisam, "_cargar_datos", _datos_catalogo)
    monkeypatch.setattr(
        chat_dbisam, "_fecha_actual_ventas", lambda: date(2026, 12, 19)
    )
    monkeypatch.setattr(
        estadisticas_ventas,
        "obtener_estadisticas_compras",
        lambda *_args, **_kwargs: _resultado_estadisticas(),
    )
    capturado = {}

    def fake_detalle(desde, hasta, codigos=()):
        capturado["desde"] = desde
        capturado["hasta"] = hasta
        capturado["codigos"] = codigos
        return _resultado_detalle()

    monkeypatch.setattr(
        estadisticas_ventas,
        "obtener_compras_detalladas_periodo",
        fake_detalle,
    )

    archivo = chat_exportaciones.generar_excel(
        "¿Cuántas compras hubo este mes?"
    )
    libro = load_workbook(BytesIO(archivo.contenido), data_only=False)

    assert archivo.intencion == "compras_periodo"
    assert archivo.nombre == "compras-periodo-2026-12-01_2026-12-19.xlsx"
    assert archivo.filas == 3
    assert archivo.desde == date(2026, 12, 1)
    assert archivo.hasta == date(2026, 12, 19)
    assert capturado == {
        "desde": date(2026, 12, 1),
        "hasta": date(2026, 12, 19),
        "codigos": (),
    }
    assert libro.sheetnames == ["Resumen", "Productos", "Detalle"]

    resumen = libro["Resumen"]
    assert resumen["A1"].value == "Compras por período"
    assert resumen["B1"].value is None
    assert resumen["B2"].value == "2026-12-01"
    assert resumen["B3"].value == "2026-12-19"
    assert resumen["B4"].value == "este mes"
    assert resumen["B5"].value == 2
    assert resumen["B6"].value == 123.45
    assert resumen["B7"].value == 35
    assert resumen["B8"].value == 2
    assert resumen["B9"].value == 3
    assert resumen["B10"].value == 1
    assert resumen["B11"].value == "¿Cuántas compras hubo este mes?"

    productos = libro["Productos"]
    assert productos["A1"].value == "Código"
    assert productos["B1"].value == "Producto"
    assert productos["C1"].value == "Cantidad comprada"
    assert productos["D1"].value == "Costo unitario promedio (USD)"
    assert productos["E1"].value == "Costo total estimado (USD)"
    assert productos["A2"].value == "CT-I"
    assert productos["B2"].value == "CEMENTO GRIS SACO 42,5KG"
    assert productos["C2"].value == 30
    assert productos["D2"].value == 3.3333
    assert productos["E2"].value == 100
    assert productos["F2"].value == 2
    assert productos["G2"].value == 2
    assert productos["A3"].value == "C-3"
    assert productos["C3"].value == 5
    assert productos["D3"].value is None
    assert productos["E3"].value is None

    detalle = libro["Detalle"]
    assert detalle["A1"].value == "Fecha"
    assert detalle["B1"].value == "Documento"
    assert detalle["C1"].value == "Proveedor"
    assert detalle["F1"].value == "Producto"
    assert detalle["G1"].value == "Cantidad"
    assert detalle["H1"].value == "Costo unitario (USD)"
    assert detalle["I1"].value == "Costo total (USD)"
    assert detalle["A2"].value == "2026-12-02"
    assert detalle["B2"].value == "D-001"
    assert detalle["C2"].value == "PROVEEDOR UNO"
    assert detalle["E2"].value == "CT-I"
    assert detalle["F2"].value == "CEMENTO GRIS SACO 42,5KG"
    assert detalle["G2"].value == 10
    assert detalle["H2"].value == 5
    assert detalle["I2"].value == 50
    assert detalle["B4"].value == "D-003"
    assert detalle["H4"].value is None
    assert detalle["I4"].value is None


def test_exportar_compras_periodo_sin_datos_lanza_error(monkeypatch):
    monkeypatch.setattr(chat_dbisam, "_cargar_datos", _datos_catalogo)
    monkeypatch.setattr(
        chat_dbisam, "_fecha_actual_ventas", lambda: date(2026, 12, 19)
    )
    monkeypatch.setattr(
        estadisticas_ventas,
        "obtener_estadisticas_compras",
        lambda *_args, **_kwargs: {
            "desde": date(2026, 12, 1),
            "hasta": date(2026, 12, 19),
            "compras_validas": 0,
            "total_neto": 0.0,
            "unidades": 0.0,
            "ultima_compra": None,
            "ultima_fecha_compra": None,
        },
    )

    with pytest.raises(
        ValueError,
        match="No hay compras registradas para exportar",
    ):
        chat_exportaciones.generar_excel(
            "¿Cuántas compras hubo este mes?"
        )
