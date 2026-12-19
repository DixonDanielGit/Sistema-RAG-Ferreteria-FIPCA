from __future__ import annotations

from datetime import date
from io import BytesIO
from pathlib import Path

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
        "codigo": "CT-3",
        "nombre": "CEMENTO BLANCO SACO 20KG",
        "categoria": "FERRETERIA",
        "marca": "",
        "stock": 50.0,
    },
    {
        "codigo": "CBEST-126",
        "nombre": "CABILLA ESTRIADA 12MMx6M",
        "categoria": "FERRETERIA",
        "marca": "",
        "stock": 30.0,
    },
    {
        "codigo": "RIEL-22",
        "nombre": 'RIEL 2"X2MM',
        "categoria": "FERRETERIA",
        "marca": "",
        "stock": 4.0,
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


def _resultado_periodo() -> dict:
    return {
        "desde": date(2026, 11, 11),
        "hasta": date(2026, 11, 11),
        "codigos_producto": [],
        "proveedores": [
            {
                "codigo": "J297565639",
                "descripcion": "DISTRIBUIDORA LGM CA",
                "compras": 1,
                "documentos": ["11112026"],
                "lineas": 2,
                "unidades": 15.0,
                "total_estimado": 50.0,
                "ultima_fecha": date(2026, 11, 11),
            },
            {
                "codigo": "J400932777",
                "descripcion": "FERREMATERIALES HIERROCA CA",
                "compras": 1,
                "documentos": ["11112026"],
                "lineas": 1,
                "unidades": 100.0,
                "total_estimado": 470.0,
                "ultima_fecha": date(2026, 11, 11),
            },
        ],
        "lineas": [
            {
                "codigo_proveedor": "J297565639",
                "proveedor": "DISTRIBUIDORA LGM CA",
                "id_operacion": 45100,
                "tipo_operacion": 6,
                "documento": "11112026",
                "fecha": date(2026, 11, 11),
                "codigo": "RIEL-22",
                "descripcion": 'RIEL 2"X2MM',
                "cantidad": 10.0,
                "costo_unitario": 5.0,
                "costo_total": 50.0,
            },
            {
                "codigo_proveedor": "J400932777",
                "proveedor": "FERREMATERIALES HIERROCA CA",
                "id_operacion": 45101,
                "tipo_operacion": 6,
                "documento": "11112026",
                "fecha": date(2026, 11, 11),
                "codigo": "TBLM-01",
                "descripcion": "TUBO LAMINADO 1x1 PROMOCION",
                "cantidad": 100.0,
                "costo_unitario": 4.7,
                "costo_total": 470.0,
            },
        ],
        "total_proveedores": 2,
        "total_lineas": 2,
        "total_unidades": 115.0,
        "total_estimado": 520.0,
    }


@pytest.mark.parametrize(
    ("pregunta", "filtro", "codigos_esperados"),
    (
        (
            "¿A quién se le compró el 11/11/26?",
            None,
            (),
        ),
        (
            "a quien le compraron cemento el ultimo mes",
            "cemento",
            ("CT-I", "CT-3"),
        ),
        (
            "a quien se le compro cemento el 11/11/26",
            "cemento",
            ("CT-I", "CT-3"),
        ),
        (
            "a que proveedor le compramos cemento la semana pasada",
            "cemento",
            ("CT-I", "CT-3"),
        ),
        (
            "que proveedor nos vendio cemento ayer",
            "cemento",
            ("CT-I", "CT-3"),
        ),
        (
            "de quien compramos cemento este mes",
            "cemento",
            ("CT-I", "CT-3"),
        ),
        (
            "que empresa nos vendio cemento en noviembre",
            "cemento",
            ("CT-I", "CT-3"),
        ),
        (
            "a quienes les compramos cabilla este mes",
            "cabilla",
            ("CBEST-126",),
        ),
    ),
)
def test_detecta_proveedor_compra_periodo(
    pregunta, filtro, codigos_esperados
):
    deteccion = chat_intents.detectar(pregunta, _PRODUCTOS)

    assert deteccion is not None
    assert deteccion.clave == "proveedor_compra_periodo"
    assert deteccion.filtro_producto == filtro
    assert {p["codigo"] for p in deteccion.productos} == set(
        codigos_esperados
    )


def test_detecta_filtro_con_cantidad_y_saco_de_cemento():
    deteccion = chat_intents.detectar(
        "a quien le compraron 100 sacos de cemento el ultimo mes",
        _PRODUCTOS,
    )

    assert deteccion is not None
    assert deteccion.clave == "proveedor_compra_periodo"
    assert deteccion.filtro_producto == "sacos cemento"
    assert {p["codigo"] for p in deteccion.productos} == {"CT-I", "CT-3"}


@pytest.mark.parametrize(
    ("pregunta", "clave"),
    (
        ("¿Quién nos vende Cemento gris?", "proveedor_producto"),
        ("¿Quién es el proveedor del RIEL-22?", "proveedor_producto"),
        ("¿Cuánto compramos este mes?", "compras_periodo"),
        ("¿Cuántas compras hubo este mes?", "compras_periodo"),
        (
            "CUAL FUE EL ULTIMO PRODUCTO QUE COMPRE A "
            "HIERRO Y MATERIALES DE ABREU",
            "ultima_compra_proveedor",
        ),
        (
            "que productos le compramos a HIERRO Y MATERIALES DE ABREU",
            "ultima_compra_proveedor",
        ),
    ),
)
def test_no_regresiona_intents_de_proveedores_existentes(pregunta, clave):
    deteccion = chat_intents.detectar(pregunta, _PRODUCTOS)

    assert deteccion is not None
    assert deteccion.clave == clave


def test_obtener_proveedores_compra_periodo_agrupa_y_ordena(monkeypatch):
    capturado = {}

    def fake_todos(sql, params=None, **_kwargs):
        capturado["sql"] = sql
        capturado["params"] = params
        return [
            {
                "codigo_proveedor": "P2",
                "proveedor": "PROVEEDOR DOS",
                "id_operacion": 2,
                "tipo_operacion": 6,
                "documento": "D-002",
                "fecha": date(2026, 12, 2),
                "codigo": "CT-I",
                "descripcion": "CEMENTO GRIS SACO 42,5KG",
                "cantidad": 10.0,
                "costo_actual_ext": 5.0,
                "precio_con_descuento": 99.0,
            },
            {
                "codigo_proveedor": "P1",
                "proveedor": "PROVEEDOR UNO",
                "id_operacion": 1,
                "tipo_operacion": 6,
                "documento": "D-001",
                "fecha": date(2026, 12, 1),
                "codigo": "CT-3",
                "descripcion": "CEMENTO BLANCO SACO 20KG",
                "cantidad": 20.0,
                "costo_actual_ext": None,
                "precio_con_descuento": 2.5,
            },
            {
                "codigo_proveedor": "P2",
                "proveedor": "PROVEEDOR DOS",
                "id_operacion": 2,
                "tipo_operacion": 6,
                "documento": "D-002",
                "fecha": date(2026, 12, 2),
                "codigo": "CT-I",
                "descripcion": "CEMENTO GRIS SACO 42,5KG",
                "cantidad": 5.0,
                "costo_actual_ext": 4.0,
                "precio_con_descuento": None,
            },
            {
                "codigo_proveedor": "P2",
                "proveedor": "PROVEEDOR DOS",
                "id_operacion": 3,
                "tipo_operacion": 6,
                "documento": "D-003",
                "fecha": date(2026, 12, 3),
                "codigo": "CT-I",
                "descripcion": "CEMENTO GRIS SACO 42,5KG",
                "cantidad": 1.0,
                "costo_actual_ext": 6.0,
                "precio_con_descuento": None,
            },
        ]

    monkeypatch.setattr(ventas_postgres, "consultar_todos", fake_todos)

    resultado = ventas_postgres.obtener_proveedores_compra_periodo(
        date(2026, 12, 1),
        date(2026, 12, 31),
        ("CT-I",),
    )

    assert "c.codigo IN (%s)" in capturado["sql"]
    assert capturado["params"] == (
        date(2026, 12, 1),
        date(2026, 12, 31),
        "CT-I",
    )
    assert resultado["total_proveedores"] == 2
    assert resultado["total_lineas"] == 4
    assert resultado["total_unidades"] == 36.0
    assert resultado["total_estimado"] == 126.0
    primero, segundo = resultado["proveedores"]
    assert primero["codigo"] == "P2"
    assert primero["compras"] == 2
    assert primero["documentos"] == ["D-002", "D-003"]
    assert primero["lineas"] == 3
    assert primero["unidades"] == 16.0
    assert primero["total_estimado"] == 76.0
    assert primero["ultima_fecha"] == date(2026, 12, 3)
    assert segundo["codigo"] == "P1"
    assert segundo["total_estimado"] == 50.0
    assert resultado["lineas"][1]["costo_unitario"] == 2.5
    assert resultado["lineas"][0]["costo_total"] == 50.0


def test_obtener_proveedores_compra_periodo_sin_codigo(monkeypatch):
    monkeypatch.setattr(
        ventas_postgres,
        "consultar_todos",
        lambda *_args, **_kwargs: [
            {
                "codigo_proveedor": "",
                "proveedor": "",
                "id_operacion": 53400,
                "tipo_operacion": 6,
                "documento": "16122026",
                "fecha": date(2026, 12, 16),
                "codigo": "CT-I",
                "descripcion": "CEMENTO GRIS SACO 42,5KG",
                "cantidad": 720.0,
                "costo_actual_ext": 8.45,
                "precio_con_descuento": None,
            }
        ],
    )

    resultado = ventas_postgres.obtener_proveedores_compra_periodo(
        date(2026, 12, 1), date(2026, 12, 31)
    )

    proveedor = resultado["proveedores"][0]
    assert proveedor["codigo"] == "N/D"
    assert proveedor["descripcion"] == "Proveedor no identificado"
    assert resultado["lineas"][0]["codigo_proveedor"] == "N/D"


def test_responder_proveedor_compra_periodo_y_habilita_excel(monkeypatch):
    capturado = {}

    def fake_obtener(desde, hasta, codigos=()):
        capturado["desde"] = desde
        capturado["hasta"] = hasta
        capturado["codigos"] = codigos
        return _resultado_periodo()

    monkeypatch.setattr(chat_dbisam, "_cargar_datos", _datos_catalogo)
    monkeypatch.setattr(
        chat_dbisam, "_fecha_actual_ventas", lambda: date(2026, 12, 19)
    )
    monkeypatch.setattr(
        estadisticas_ventas,
        "obtener_proveedores_compra_periodo",
        fake_obtener,
    )

    respuesta = chat_dbisam.responder(
        "¿A quién se le compró el 11/11/26?"
    )

    assert respuesta["intencion"] == "proveedor_compra_periodo"
    assert respuesta["exportacion_disponible"] is True
    assert capturado["desde"] == date(2026, 11, 11)
    assert capturado["hasta"] == date(2026, 11, 11)
    assert capturado["codigos"] == ()
    assert "DISTRIBUIDORA LGM CA" in respuesta["respuesta"]
    assert "FERREMATERIALES HIERROCA CA" in respuesta["respuesta"]
    assert "documento(s) 11112026" in respuesta["respuesta"]
    assert "Puedes descargar este resultado en Excel." in respuesta["respuesta"]
    assert (
        "Datos consultados: compras vigentes del espejo PostgreSQL."
        in respuesta["respuesta"]
    )


def test_responder_proveedor_compra_periodo_filtra_por_producto(monkeypatch):
    capturado = {}

    def fake_obtener(desde, hasta, codigos=()):
        capturado["desde"] = desde
        capturado["hasta"] = hasta
        capturado["codigos"] = codigos
        return _resultado_periodo()

    monkeypatch.setattr(chat_dbisam, "_cargar_datos", _datos_catalogo)
    monkeypatch.setattr(
        chat_dbisam, "_fecha_actual_ventas", lambda: date(2026, 12, 19)
    )
    monkeypatch.setattr(
        estadisticas_ventas,
        "obtener_proveedores_compra_periodo",
        fake_obtener,
    )

    respuesta = chat_dbisam.responder(
        "¿A quién le compraron cemento el último mes?"
    )

    assert respuesta["intencion"] == "proveedor_compra_periodo"
    assert respuesta["exportacion_disponible"] is True
    assert capturado["desde"] == date(2026, 11, 19)
    assert capturado["hasta"] == date(2026, 12, 19)
    assert set(capturado["codigos"]) == {"CT-I", "CT-3"}
    assert "compras vigentes de “cemento”" in respuesta["respuesta"]


def test_responder_proveedor_compra_periodo_sin_datos(monkeypatch):
    monkeypatch.setattr(chat_dbisam, "_cargar_datos", _datos_catalogo)
    monkeypatch.setattr(
        chat_dbisam, "_fecha_actual_ventas", lambda: date(2026, 12, 19)
    )
    monkeypatch.setattr(
        estadisticas_ventas,
        "obtener_proveedores_compra_periodo",
        lambda *_args, **_kwargs: {
            "proveedores": [],
            "lineas": [],
            "total_proveedores": 0,
            "total_lineas": 0,
            "total_unidades": 0.0,
            "total_estimado": 0.0,
        },
    )

    respuesta = chat_dbisam.responder(
        "¿A quién le compraron cemento el último mes?"
    )

    assert respuesta["intencion"] == "proveedor_compra_periodo"
    assert respuesta["exportacion_disponible"] is False
    assert "No hay compras vigentes registradas" in respuesta["respuesta"]


def test_responder_proveedor_compra_periodo_producto_desconocido(
    monkeypatch,
):
    monkeypatch.setattr(chat_dbisam, "_cargar_datos", _datos_catalogo)
    monkeypatch.setattr(
        chat_dbisam, "_fecha_actual_ventas", lambda: date(2026, 12, 19)
    )
    llamado = {"veces": 0}

    def fake_obtener(*_args, **_kwargs):
        llamado["veces"] += 1
        raise AssertionError("No debe consultar si el producto no existe")

    monkeypatch.setattr(
        estadisticas_ventas,
        "obtener_proveedores_compra_periodo",
        fake_obtener,
    )

    respuesta = chat_dbisam.responder(
        "a quien le compraron inodoro el ultimo mes"
    )

    assert respuesta["intencion"] == "proveedor_compra_periodo"
    assert respuesta["exportacion_disponible"] is False
    assert "No encontré productos en el catálogo" in respuesta["respuesta"]
    assert llamado["veces"] == 0
    assert (
        chat_dbisam.intencion_exportacion_excel(
            "a quien le compraron inodoro el ultimo mes"
        )
        is None
    )


def test_responder_proveedor_compra_periodo_rango_invalido(monkeypatch):
    monkeypatch.setattr(chat_dbisam, "_cargar_datos", _datos_catalogo)
    monkeypatch.setattr(
        chat_dbisam, "_fecha_actual_ventas", lambda: date(2026, 12, 19)
    )
    monkeypatch.setattr(
        estadisticas_ventas,
        "obtener_proveedores_compra_periodo",
        lambda *_args, **_kwargs: _resultado_periodo(),
    )

    pregunta = "a quien le compraron cemento hace 9999 dias"
    respuesta = chat_dbisam.responder(pregunta)

    assert respuesta["intencion"] == "proveedor_compra_periodo"
    assert respuesta["exportacion_disponible"] is False
    assert "Solo puedo consultar hasta" in respuesta["respuesta"]
    assert chat_dbisam.intencion_exportacion_excel(pregunta) is None


def test_exportar_proveedores_compra_periodo_a_excel(monkeypatch):
    monkeypatch.setattr(chat_dbisam, "_cargar_datos", _datos_catalogo)
    monkeypatch.setattr(
        chat_dbisam, "_fecha_actual_ventas", lambda: date(2026, 12, 19)
    )
    monkeypatch.setattr(
        estadisticas_ventas,
        "obtener_proveedores_compra_periodo",
        lambda *_args, **_kwargs: _resultado_periodo(),
    )
    pregunta = "¿A quién se le compró el 11/11/26?"

    assert (
        chat_dbisam.intencion_exportacion_excel(pregunta)
        == "proveedor_compra_periodo"
    )
    archivo = chat_exportaciones.generar_excel(pregunta)
    libro = load_workbook(BytesIO(archivo.contenido), data_only=False)

    assert archivo.intencion == "proveedor_compra_periodo"
    assert archivo.filas == 2
    assert archivo.nombre == "compra-proveedores-2026-11-11.xlsx"
    assert libro.sheetnames == ["Proveedores", "Detalle"]
    resumen = libro["Proveedores"]
    assert resumen["A1"].value == "Desde"
    assert resumen["B1"].value == "2026-11-11"
    assert resumen["A3"].value == "Producto"
    assert resumen["B3"].value == "Todos"
    assert resumen["A7"].value == "Código proveedor"
    assert resumen["A8"].value == "J297565639"
    assert resumen["B8"].value == "DISTRIBUIDORA LGM CA"
    assert resumen["C8"].value == 1
    assert resumen["D8"].value == 2
    assert resumen["E8"].value == 15
    assert resumen["F8"].value == 50
    assert resumen["G8"].value == "11112026"
    assert resumen["H8"].value == "2026-11-11"
    detalle = libro["Detalle"]
    assert detalle["A1"].value == "Proveedor"
    assert detalle["C2"].value == "11112026"
    assert detalle["E2"].value == "RIEL-22"
    assert detalle["F2"].value == 'RIEL 2"X2MM'
    assert detalle["G2"].value == 10
    assert detalle["H2"].value == 5
    assert detalle["I2"].value == 50


def test_preguntas_sugeridas_incluyen_compra_proveedor_y_autocompletado(
    monkeypatch,
):
    monkeypatch.setattr(chat_dbisam, "_cargar_datos", _datos_catalogo)
    monkeypatch.setattr(
        chat_dbisam, "_fecha_actual_ventas", lambda: date(2026, 12, 19)
    )
    categorias = chat_dbisam.preguntas_sugeridas()
    compras = next(
        categoria
        for categoria in categorias
        if categoria["nombre"] == "Compras"
    )
    nuevas = {
        "¿A quién se le compró el 11/11/26?",
        "¿A quién le compraron cemento el último mes?",
        "¿Qué proveedor nos vendió cemento el último mes?",
        "¿A quién le compraron cabilla el mes pasado?",
    }

    assert nuevas <= set(compras["preguntas"])
    for pregunta in nuevas:
        deteccion = chat_intents.detectar(pregunta, _PRODUCTOS)
        assert deteccion is not None
        assert deteccion.clave == "proveedor_compra_periodo"
        assert (
            chat_dbisam.intencion_exportacion_excel(pregunta)
            == "proveedor_compra_periodo"
        )
    assert chat_dbisam._clave_termino_sugerencia("compraron") == "compra"
    raiz = Path(__file__).resolve().parents[2]
    script = (raiz / "app" / "static" / "js" / "chat.js").read_text(
        encoding="utf-8"
    )
    assert 'if (/^compr/.test(termino)) return "compra";' in script
