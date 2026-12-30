from datetime import date
from decimal import Decimal
from io import BytesIO

import pytest
from openpyxl import Workbook, load_workbook

from app.services import (
    chat_analisis_ventas,
    chat_dbisam,
    chat_exportaciones,
    estadisticas_ventas,
)


def _parchear_tasas_actuales(monkeypatch, *, bcv="936", paralelo="1100"):
    monkeypatch.setattr(
        chat_dbisam.auditoria_cambiaria,
        "obtener_tasa_bcv",
        lambda: Decimal(bcv),
    )
    monkeypatch.setattr(
        chat_dbisam.auditoria_cambiaria,
        "obtener_tasa_paralelo",
        lambda _ruta: Decimal(paralelo),
    )


def test_genera_xlsx_con_todo_el_catalogo_y_distingue_fila_faltante(
    monkeypatch,
):
    monkeypatch.setattr(
        chat_dbisam,
        "intencion_exportacion_excel",
        lambda _pregunta: "listar_productos",
    )
    monkeypatch.setattr(
        chat_dbisam,
        "obtener_catalogo_actual",
        lambda: {
            "productos": [
                {
                    "codigo": "P-1",
                    "nombre": '=HYPERLINK("https://example.invalid")',
                    "categoria": "Herramientas",
                    "marca": "Marca",
                    "stock": 0.0,
                },
                {
                    "codigo": "P-2",
                    "nombre": "Producto sin fila",
                    "categoria": "Otra categoría",
                    "marca": "",
                    "stock": None,
                },
            ]
        },
    )

    archivo = chat_exportaciones.generar_excel(
        "Dame una lista de todos los productos del inventario"
    )
    libro = load_workbook(BytesIO(archivo.contenido), data_only=False)
    hoja = libro["Catálogo"]

    assert archivo.nombre.startswith("catalogo-inventario_")
    assert archivo.filas == 2
    assert archivo.intencion == "listar_productos"
    assert hoja["B1"].value == "2 productos"
    assert hoja["A4"].value == "Código"
    assert hoja["A5"].value == "P-1"
    assert hoja["B5"].data_type == "s"
    assert hoja["D5"].value == 0
    assert hoja["E5"].value == "Registrada"
    assert hoja["F5"].value == "Herramientas"
    assert hoja["D6"].value is None
    assert hoja["E6"].value == "Sin fila"
    assert hoja.freeze_panes == "A5"
    assert hoja.auto_filter.ref == "A4:F6"


def test_genera_xlsx_de_auditoria_cambiaria_con_una_fila(monkeypatch):
    resultado = chat_dbisam.auditoria_cambiaria.calcular(
        chat_dbisam.auditoria_cambiaria.Operacion(
            tipo_pago="bs",
            monto_usd=Decimal("100"),
            descuento_comercial_porcentaje=Decimal("5"),
        ),
        tasa_paralelo=Decimal("1100"),
        tasa_bcv=Decimal("880"),
    )
    monkeypatch.setattr(
        chat_dbisam,
        "analizar_operacion_cambiaria",
        lambda _pregunta: resultado,
    )

    archivo = chat_exportaciones.generar_excel(
        "Venta en Bs; Monto Sistema USD: 100; descuento comercial: 5%",
        modo_administrativo=True,
    )
    hoja = load_workbook(BytesIO(archivo.contenido), data_only=True).active

    assert archivo.intencion == chat_dbisam.INTENT_AUDITORIA_CAMBIARIA
    assert archivo.filas == 1
    assert hoja.max_row == 2
    assert [celda.value for celda in hoja[1]] == [
        "Monto Sistema ($)",
        "Tasa BCV",
        "Factura Bs (BCV)",
        "Forma de pago",
        "Bs cobrados",
        "Tasa Paralelo",
        "Valor real recibido (USD/USDT)",
        "Variación conversión (%)",
        "Descuento comercial (%)",
        "Descuento Total (%)",
        "Estado",
    ]
    assert hoja["A2"].value == 100
    assert hoja["B2"].value == 880
    assert hoja["A2"].number_format == '#,##0.00;[Red]-#,##0.00'
    assert hoja["B2"].number_format == '#,##0.00;[Red]-#,##0.00'
    assert hoja["C2"].value == 88000
    assert hoja["D2"].value == "Bolívares"
    assert hoja["E2"].value == 88000
    assert hoja["F2"].value == 1100
    assert hoja["G2"].value == 80
    assert hoja["H2"].value == pytest.approx(-0.2)
    assert hoja["J2"].value == pytest.approx(0.25)
    assert hoja["K2"].value == "🚨 DATO MALO (Pérdida de margen - Supera el 20%)"


def test_genera_xlsx_de_auditoria_usd_con_conversion_a_usdt(
    monkeypatch,
):
    resultado = chat_dbisam.auditoria_cambiaria.calcular(
        chat_dbisam.auditoria_cambiaria.Operacion(
            tipo_pago="usd",
            monto_usd=Decimal("100"),
            descuento_comercial_porcentaje=Decimal("0"),
            usdt_neto_recibido=Decimal("101"),
        ),
        tasa_paralelo=None,
        tasa_bcv=Decimal("880"),
    )
    monkeypatch.setattr(
        chat_dbisam,
        "analizar_operacion_cambiaria",
        lambda _pregunta: resultado,
    )

    archivo = chat_exportaciones.generar_excel(
        "Venta en efectivo USD; Monto Sistema USD: 100; "
        "USDT netos recibidos: 101",
        modo_administrativo=True,
    )
    hoja = load_workbook(BytesIO(archivo.contenido), data_only=True).active

    assert hoja["D2"].value == "Efectivo USD"
    assert hoja["E2"].value == "No aplica"
    assert hoja["F2"].value == "No aplica"
    assert hoja["G2"].value == 101
    assert hoja["H2"].value == pytest.approx(0.01)
    assert hoja["K2"].value == "✅ DATO BUENO (Rentable)"


def test_exporta_generadores_electricos_solo_del_catalogo(monkeypatch):
    productos = [
        {
            "codigo": "GE-1",
            "nombre": "Generador eléctrico 5 kW",
            "categoria": "Equipos",
            "marca": "FuerzaPro",
            "stock": 2.0,
        },
        {
            "codigo": "GE-2",
            "nombre": "Generador eléctrico portátil",
            "categoria": "Equipos",
            "marca": "OtraMarca",
            "stock": None,
        },
        {
            "codigo": "GG-1",
            "nombre": "Generador a gasolina",
            "categoria": "Equipos",
            "marca": "OtraMarca",
            "stock": 1.0,
        },
        {
            "codigo": "ME-1",
            "nombre": "Motor eléctrico",
            "categoria": "Equipos",
            "marca": "OtraMarca",
            "stock": 3.0,
        },
    ]
    monkeypatch.setattr(
        chat_dbisam,
        "_cargar_datos",
        lambda: {"productos": productos},
    )
    pregunta = (
        "NECESITO LOS GENERADORES ELECTRICOS QUE ESTAN DISPONIBLESEN "
        "LOS CATALOGOSCARGADOS Y MELOSEXPORTES A EXCEL"
    )

    archivo = chat_exportaciones.generar_excel(pregunta)
    libro = load_workbook(BytesIO(archivo.contenido), data_only=False)
    hoja = libro["Catálogo filtrado"]
    codigos = [
        hoja.cell(fila, 1).value
        for fila in range(5, hoja.max_row + 1)
    ]

    assert archivo.intencion == "productos_generadores"
    assert archivo.filas == 2
    assert codigos == ["GE-1", "GE-2"]
    assert hoja["F6"].value == "Sin fila"


def test_genera_xlsx_filtrado_por_stock_y_excluye_filas_ausentes(
    datos_chat_dbisam,
):
    archivo = chat_exportaciones.generar_excel(
        "¿Qué productos tienen existencia cercana a cero?"
    )
    libro = load_workbook(BytesIO(archivo.contenido), data_only=False)
    hoja = libro["Catálogo filtrado"]
    codigos = {
        hoja.cell(fila, 1).value
        for fila in range(5, hoja.max_row + 1)
    }

    assert archivo.intencion == "productos_stock_cercano_cero"
    assert archivo.filas == 2
    assert codigos == {"A-1", "C-3"}
    assert hoja["F6"].value == "Registrada"


def test_genera_xlsx_con_todos_los_productos_del_ranking_solicitado(
    datos_chat_dbisam,
):
    datos_chat_dbisam["productos"] = [
        {
            "codigo": f"P-{indice:02}",
            "nombre": f"Producto {indice:02}",
            "marca": "",
            "stock": float(indice),
        }
        for indice in range(12)
    ] + [
        {
            "codigo": "P-SIN-FILA",
            "nombre": "Producto sin fila",
            "marca": "",
            "stock": None,
        }
    ]

    archivo = chat_exportaciones.generar_excel(
        "Lista los 10 produtos con menos stock"
    )
    libro = load_workbook(BytesIO(archivo.contenido), data_only=False)
    hoja = libro["Menos existencias"]
    nombres = [
        hoja.cell(fila, 3).value
        for fila in range(2, hoja.max_row + 1)
    ]

    assert archivo.intencion == "producto_menos_stock"
    assert archivo.filas == 10
    assert hoja.max_row == 11
    assert hoja["A1"].value == "Posición"
    assert hoja["F1"].value == "Cantidad (unidades)"
    assert len(nombres) == 10
    assert nombres[0] == "Producto 00"
    assert nombres[-1] == "Producto 09"
    assert [
        hoja.cell(fila, 6).value
        for fila in range(2, hoja.max_row + 1)
    ] == [float(indice) for indice in range(10)]
    assert hoja["F2"].number_format == "0.##########"


def test_genera_solo_filas_reales_si_hay_menos_productos_que_el_limite(
    datos_chat_dbisam,
):
    datos_chat_dbisam["productos"] = [
        {
            "codigo": "P-1",
            "nombre": "Producto 1",
            "marca": "",
            "stock": 0.0,
        },
        {
            "codigo": "P-2",
            "nombre": "Producto 2",
            "marca": "",
            "stock": 3.0,
        },
        {
            "codigo": "P-SIN-FILA",
            "nombre": "Producto sin fila",
            "marca": "",
            "stock": None,
        },
    ]

    archivo = chat_exportaciones.generar_excel(
        "Lista los 10 produtos con menos stock"
    )
    libro = load_workbook(BytesIO(archivo.contenido), data_only=False)
    hoja = libro["Menos existencias"]
    nombres = [hoja.cell(fila, 3).value for fila in range(2, hoja.max_row + 1)]

    assert archivo.filas == 2
    assert hoja.max_row == 3
    assert nombres == ["Producto 1", "Producto 2"]


def test_genera_xlsx_de_productos_vendidos_en_periodo(
    monkeypatch, datos_chat_dbisam
):
    monkeypatch.setattr(
        chat_dbisam,
        "_fecha_actual_ventas",
        lambda: date(2026, 4, 10),
    )
    monkeypatch.setattr(
        estadisticas_ventas,
        "obtener_estadisticas",
        lambda *_args, **_kwargs: {
            "productos": [
                {"codigo": "A-1", "unidades_netas": 3.0},
                {"codigo": "B-2", "unidades_netas": 0.0},
                {"codigo": "C-3", "unidades_netas": 2.0},
            ]
        },
    )

    archivo = chat_exportaciones.generar_excel(
        "Lista los productos vendidos ayer"
    )
    libro = load_workbook(BytesIO(archivo.contenido), data_only=False)
    hoja = libro["Productos vendidos"]

    assert archivo.intencion == "productos_vendidos_periodo"
    assert archivo.desde == date(2026, 4, 9)
    assert archivo.hasta == date(2026, 4, 9)
    assert archivo.filas == 2
    assert hoja["A1"].value == "Período de ventas"
    assert hoja["A5"].value == "Código"
    assert {hoja.cell(fila, 1).value for fila in range(6, hoja.max_row + 1)} == {
        "A-1",
        "C-3",
    }


def test_genera_excel_administrativo_con_columnas_exactas_y_filas_por_linea(
    monkeypatch,
):
    _parchear_tasas_actuales(monkeypatch)
    monkeypatch.setattr(
        chat_dbisam,
        "_fecha_actual_ventas",
        lambda: date(2026, 12, 5),
    )
    monkeypatch.setattr(
        estadisticas_ventas,
        "obtener_ventas_detalladas_periodo",
        lambda desde, hasta: [
            {
                "codigo": "A-1",
                "nombre": '=HYPERLINK("https://example.invalid")',
                "documento": "F-1",
                "fecha_venta": date(2026, 12, 4),
                "cantidad_vendida": 2.0,
                "cantidad_actual": 7.0,
                "precio_venta": 100.0,
                "precio_final": 80.0,
                "precio_unidad_bcv_dbisam": 90.0,
                "precio_base": 75.0,
                "porcentaje_descuento": 0.2,
            },
            {
                "codigo": "A-1",
                "nombre": "Martillo",
                "documento": "F-2",
                "fecha_venta": date(2026, 12, 4),
                "cantidad_vendida": 1.0,
                "cantidad_actual": 7.0,
                "precio_venta": None,
                "precio_final": 95.0,
                "precio_unidad_bcv_dbisam": None,
                "precio_base": None,
                "porcentaje_descuento": 0.0,
            },
            {
                "codigo": "RMAL-53213",
                "nombre": "REMACHE ALUM 5/32x13MM",
                "documento": "F-3",
                "fecha_venta": date(2026, 12, 4),
                "cantidad_vendida": 6.0,
                "cantidad_actual": 0.0,
                "precio_venta": 0.07,
                "precio_final": 0.03644545454545455,
                "precio_final_bruto": 40.09,
                "precio_final_es_usd": False,
                "precio_unidad_bcv_dbisam": 0.05,
                "precio_base": 0.04,
                "porcentaje_descuento": 0.4793506493506493,
            },
        ],
    )

    archivo = chat_exportaciones.generar_excel(
        "Dame una lista de productos que se vendieron ayer"
    )
    libro = load_workbook(BytesIO(archivo.contenido), data_only=False)
    hoja = libro["Detalle de ventas"]

    assert libro.sheetnames == [
        "Diferencia de venta productos",
        "Detalle de ventas",
        "Resumen por producto",
    ]
    assert archivo.desde == date(2026, 12, 4)
    assert archivo.hasta == date(2026, 12, 4)
    assert archivo.filas == 3
    assert hoja["A1"].value == "Detalle de ventas administrativas"
    assert hoja["A2"].value == "Período consultado:"
    assert hoja["B2"].value == "04/12/2026"
    assert hoja["A3"].value == "Tasa BCV:"
    assert hoja["B3"].value == 936
    assert hoja["C3"].value == "Tasa Interna:"
    assert hoja["D3"].value == 1100
    assert hoja["E3"].value == ""
    assert hoja["F3"].value == ""
    assert hoja["H3"].value == ""
    assert hoja["A4"].value == "Cómo analizar este Excel"
    assert hoja["A5"].value == chat_exportaciones.DESCRIPCION_ANALISIS_ADMIN
    assert "FIC_P01PRECIOTOTALEXT" in hoja["A5"].value
    assert "FIC_COSTOACTEXTRANJERO" in hoja["A5"].value
    encabezados_esperados = [
        "Fecha de venta",
        "Código de factura",
        "Código",
        "Producto",
        "Unidades vendidas",
        "Precio unitario (+16%) (USD)",
        "Precio de venta unitario (USD)",
        "Total (Bs)",
        "Recargo sobre costo %",
        "Costo unitario base (USD)",
    ]
    assert chat_exportaciones.COLUMNAS_DETALLE_ADMIN == tuple(
        encabezados_esperados
    )
    assert [hoja.cell(7, columna).value for columna in range(1, 11)] == (
        encabezados_esperados
    )
    assert hoja["B8"].value == "F-1"
    assert hoja["C8"].value == "A-1"
    assert hoja["D8"].value == '=HYPERLINK("https://example.invalid")'
    assert hoja["E8"].value == 2
    assert hoja["F8"].value == "=G8*1.16"
    assert hoja["G8"].value == 90
    assert hoja["H8"].value == "=E8*G8*$D$3"
    assert hoja["I8"].value == "=(G8-J8)/J8"
    assert hoja["J8"].value == 75


def test_excel_administrativo_agrega_primero_hoja_diferencia_venta_productos(
    monkeypatch,
):
    desde = date(2026, 12, 4)
    _parchear_tasas_actuales(monkeypatch)
    monkeypatch.setattr(
        chat_dbisam,
        "obtener_rango_ventas_administrativas",
        lambda _pregunta: (desde, desde, "el 2026-12-04"),
    )
    monkeypatch.setattr(
        estadisticas_ventas,
        "obtener_ventas_detalladas_periodo",
        lambda *_args: [
            {
                "fecha_venta": desde,
                "documento": "F-1",
                "codigo": "A-1",
                "nombre": "Martillo",
                "cantidad_vendida": 2.0,
                "precio_venta": 100.0,
                "precio_final": 80.0,
                "precio_final_bruto": 88000.0,
                "precio_final_es_usd": False,
                "precio_unidad_bcv_dbisam": 90.0,
                "precio_base": 75.0,
                "factor_referencia": 1100.0,
            },
            {
                "fecha_venta": desde,
                "documento": "F-2",
                "codigo": "B-2",
                "nombre": "Taladro",
                "cantidad_vendida": 1.0,
                "precio_final": 55.0,
                "precio_unidad_bcv_dbisam": 50.0,
            },
            {
                "fecha_venta": desde,
                "documento": "F-3",
                "codigo": "C-3",
                "nombre": "Destornillador",
                "cantidad_vendida": 3.0,
                "precio_final": 7.5,
                "precio_final_bruto": 8250.0,
                "precio_final_es_usd": False,
                "precio_unidad_bcv_dbisam": 7.5,
                "factor_referencia": 1100.0,
            },
            {
                "fecha_venta": desde,
                "documento": "F-4",
                "codigo": "D-4",
                "nombre": "Cinta",
                "cantidad_vendida": 1.0,
                "precio_final": 2.0,
                "precio_unidad_bcv_dbisam": None,
            },
        ],
    )

    archivo = chat_exportaciones.generar_excel(
        "Dame una lista de productos que se vendieron el 04/12/2026",
        modo_administrativo=True,
    )
    libro = load_workbook(BytesIO(archivo.contenido), data_only=False)

    assert libro.sheetnames == [
        "Diferencia de venta productos",
        "Detalle de ventas",
        "Resumen por producto",
    ]
    assert libro.active.title == "Diferencia de venta productos"
    hoja = libro["Diferencia de venta productos"]
    assert hoja["A1"].value == "Diferencia de venta de productos"
    assert hoja["A2"].value == "Período consultado:"
    assert hoja["B2"].value == "04/12/2026"
    assert hoja["A3"].value == "Tasa Interna:"
    assert hoja["B3"].value == 1100
    assert [
        hoja.cell(6, columna).value for columna in range(1, 6)
    ] == list(
        chat_exportaciones.COLUMNAS_DIFERENCIA_VENTA_PRODUCTOS
    )
    assert [
        hoja.cell(6, columna).value for columna in range(1, 6)
    ] == [
        "Fecha",
        "Código de factura",
        "Unidades vendidas",
        "Precio de venta (Bs)",
        "Precio que se vendió (Bs)",
    ]

    # Grupos ordenados por nombre: Cinta, Destornillador, Martillo, Taladro.
    assert hoja["A7"].value == "Código: D-4  ·  Producto: Cinta"
    assert hoja["A9"].value == "Código: C-3  ·  Producto: Destornillador"
    assert hoja["A11"].value == "Código: A-1  ·  Producto: Martillo"
    assert hoja["A13"].value == "Código: B-2  ·  Producto: Taladro"
    assert any(
        str(rango) == "A7:E7" for rango in hoja.merged_cells.ranges
    )

    # Fila sin precio de referencia: no se puede comparar.
    assert hoja["B8"].value == "F-4"
    assert hoja["C8"].value == 1
    assert hoja["D8"].value == "No se encontró registro"
    assert hoja["E8"].value == pytest.approx(2200.0)

    # Fila con precio vendido igual al precio de venta: sin resaltado.
    assert hoja["B10"].value == "F-3"
    assert hoja["C10"].value == 3
    assert hoja["D10"].value == pytest.approx(8250.0)
    assert hoja["E10"].value == pytest.approx(8250.0)

    # Vendido por debajo del precio de venta: resaltado amarillo.
    assert hoja["B12"].value == "F-1"
    assert hoja["D12"].value == pytest.approx(99000.0)
    assert hoja["E12"].value == pytest.approx(88000.0)

    # Vendido por encima del precio de venta: resaltado amarillo.
    assert hoja["B14"].value == "F-2"
    assert hoja["D14"].value == pytest.approx(55000.0)
    assert hoja["E14"].value == pytest.approx(60500.0)

    for fila in (8, 10):
        for columna in range(1, 6):
            assert hoja.cell(fila, columna).fill.fill_type is None
    for fila in (12, 14):
        for columna in range(1, 6):
            relleno = hoja.cell(fila, columna).fill
            assert relleno.fill_type == "solid"
            assert relleno.fgColor.rgb[-6:] == "FFFF00"
    assert hoja["B12"].data_type == "s"
    assert hoja["A12"].number_format == "dd/mm/yyyy"
    assert hoja["D12"].number_format == (
        chat_exportaciones.FORMATO_PRECISION_CALCULO
    )

    # Las fórmulas de "Detalle de ventas" conservan valores cacheados aunque
    # ya no sea la primera hoja del libro.
    libro_valores = load_workbook(BytesIO(archivo.contenido), data_only=True)
    detalle_valores = libro_valores["Detalle de ventas"]
    assert detalle_valores["F10"].value == pytest.approx(90 * 1.16)
    assert detalle_valores["H10"].value == pytest.approx(2 * 90 * 1100)
    assert detalle_valores["I10"].value == pytest.approx((90 - 75) / 75)


def test_diferencia_venta_usa_factor_de_factura_y_precio_en_dolares():
    linea = {
        "precio_unidad_bcv_dbisam": 10.0,
        "precio_final": 10.0,
        "precio_final_es_usd": True,
        "factor_referencia": 1200.0,
    }

    assert chat_exportaciones._precio_venta_producto_bs(
        linea, 1100.0
    ) == pytest.approx(12000.0)
    assert chat_exportaciones._precio_vendido_producto_bs(
        linea, 1100.0
    ) == pytest.approx(12000.0)
    assert not chat_exportaciones._hay_diferencia_precio(12000.0, 12000.0)
    assert chat_exportaciones._hay_diferencia_precio(12000.0, 12000.01)
    assert not chat_exportaciones._hay_diferencia_precio(None, 12000.0)

    # Factura sin tasa válida: el precio capturado ya está en bolívares.
    sin_tasa = {
        "precio_unidad_bcv_dbisam": 17.37,
        "precio_final": 19107.0,
        "precio_final_bruto": 19107.0,
        "precio_final_es_usd": True,
        "factor_referencia": 0.0,
    }
    assert chat_exportaciones._precio_vendido_producto_bs(
        sin_tasa, 1100.0
    ) == pytest.approx(19107.0)
    assert chat_exportaciones._precio_venta_producto_bs(
        sin_tasa, 1100.0
    ) == pytest.approx(19107.0)


def test_hoja_diferencia_venta_incluye_usuario_despues_de_cliente():
    libro = Workbook()
    chat_exportaciones._crear_hoja_diferencia_venta_productos(
        libro,
        [
            {
                "fecha_venta": date(2026, 12, 7),
                "documento": "F-1",
                "cliente": "Cliente de prueba",
                "usuario": "usuario_prueba",
                "codigo": "P-1",
                "nombre": "Producto de prueba",
                "cantidad_vendida": 2,
                "precio_venta": 10,
                "precio_final": 9,
            }
        ],
        date(2026, 12, 7),
        date(2026, 12, 7),
        1100,
    )

    hoja = libro[chat_exportaciones.NOMBRE_HOJA_DIFERENCIA_VENTA_PRODUCTOS]

    assert hoja["E6"].value == "Cliente"
    assert hoja["F6"].value == "Usuario"
    assert hoja["E7"].value == "Cliente de prueba"
    assert hoja["F7"].value == "usuario_prueba"
    assert hoja["G7"].value == 2
    assert hoja.auto_filter.ref == "A6:J7"
    assert "A1:J1" in {str(rango) for rango in hoja.merged_cells.ranges}


def test_diferencia_venta_factura_00009915_separa_productos_y_precios():
    lineas = [
        {
            "fecha_venta": date(2026, 12, 7),
            "documento": "00009915",
            "codigo": "1T5-050",
            "nombre": "TUERCA HEX G5-UNC 5/16-18H",
            "cantidad_vendida": 10.0,
            "precio_final": 74.14 / 1100,
            "precio_final_bruto": 74.14,
            "precio_final_es_usd": False,
            "factor_referencia": 1100.0,
            "precio_unidad_bcv_dbisam": 0.05,
        },
        {
            "fecha_venta": date(2026, 12, 7),
            "documento": "00009915",
            "codigo": "0T9-05308",
            "nombre": "TORNILLO CARRUAJE 5/16-18X3-1/2",
            "cantidad_vendida": 10.0,
            "precio_final": 167.24 / 1100,
            "precio_final_bruto": 167.24,
            "precio_final_es_usd": False,
            "factor_referencia": 1100.0,
            "precio_unidad_bcv_dbisam": 0.18,
        },
    ]
    libro = Workbook()

    chat_exportaciones._crear_hoja_diferencia_venta_productos(
        libro, lineas, date(2026, 12, 7), date(2026, 12, 7), 1100.0
    )

    hoja = libro[chat_exportaciones.NOMBRE_HOJA_DIFERENCIA_VENTA_PRODUCTOS]
    assert hoja["A7"].value == (
        "Código: 0T9-05308  ·  Producto: TORNILLO CARRUAJE 5/16-18X3-1/2"
    )
    assert hoja["B8"].value == "00009915"
    assert hoja["C8"].value == 10
    assert hoja["D8"].value == pytest.approx(198.0)
    assert hoja["E8"].value == pytest.approx(167.24)
    assert hoja["A9"].value == (
        "Código: 1T5-050  ·  Producto: TUERCA HEX G5-UNC 5/16-18H"
    )
    assert hoja["B10"].value == "00009915"
    assert hoja["C10"].value == 10
    assert hoja["D10"].value == pytest.approx(55.0)
    assert hoja["E10"].value == pytest.approx(74.14)
    for fila in (8, 10):
        assert hoja.cell(fila, 1).fill.fgColor.rgb[-6:] == "FFFF00"


def test_genera_excel_porcentual_con_campos_historicos_y_filtro_aplicado(
    monkeypatch,
):
    pregunta = "Lista las ventas con recargo sobre costo negativo ayer"
    consulta = chat_analisis_ventas.detectar_consulta(pregunta)
    assert consulta is not None
    linea = {
        "fecha_venta": date(2026, 12, 4),
        "documento": "F-31",
        "codigo": "A-1",
        "nombre": "Martillo",
        "cantidad_vendida": 2.0,
        "precio_sin_descuento_historico": 100.0,
        "precio_final": 110.0,
        "costo_historico": 125.0,
        "porcentaje_descuento_historico": -10.0,
        "recargo_sobre_costo_historico": -20.0,
    }
    resultado = chat_analisis_ventas.analizar_lineas(
        consulta,
        [linea],
        date(2026, 12, 4),
        date(2026, 12, 4),
        "ayer",
    )
    monkeypatch.setattr(
        chat_dbisam,
        "obtener_analisis_ventas_administrativo",
        lambda _pregunta: resultado,
    )

    archivo = chat_exportaciones.generar_excel(
        pregunta,
        modo_administrativo=True,
    )
    libro = load_workbook(BytesIO(archivo.contenido), data_only=True)
    hoja = libro["Análisis histórico"]
    encabezado = next(
        fila
        for fila in range(1, hoja.max_row + 1)
        if hoja.cell(fila, 1).value == "Fecha"
    )

    assert archivo.filas == 1
    assert archivo.intencion == chat_dbisam.INTENT_RECARGO_ADMINISTRATIVO
    assert hoja.cell(encabezado + 1, 6).value == 100
    assert hoja.cell(encabezado + 1, 7).value == 110
    assert hoja.cell(encabezado + 1, 8).value == 125
    assert hoja.cell(encabezado + 1, 9).value == pytest.approx(-0.1)
    assert hoja.cell(encabezado + 1, 10).value == pytest.approx(-0.2)
    assert hoja["F9"].value == "No se encontró registro"
    assert hoja["G9"].value == "No se encontró registro"
    assert hoja["H9"].value == "No se encontró registro"
    assert hoja["I9"].value == "No calculable"
    assert hoja["J9"].value == "No se encontró registro"
    assert hoja["D8"].data_type == "s"
    assert hoja["F10"].value == "=G10*1.16"
    assert hoja["G10"].value == 0.05
    assert hoja["H10"].value == "=E10*G10*$D$3"
    assert hoja["I10"].value == "=(G10-J10)/J10"
    assert hoja["J10"].value == 0.04
    assert hoja["E8"].number_format == "0"
    assert hoja["E9"].number_format == "0"
    assert hoja["E10"].number_format == "0"
    for celda in ("B3", "D3", "F10", "G10", "H10", "J10"):
        assert hoja[celda].number_format == "#,##0.00"
    assert chat_exportaciones.FORMATO_PRECISION_CALCULO == "#,##0.00"
    assert chat_exportaciones.FORMATO_PORCENTAJE_PRECISION == "0.00%"
    assert hoja["I10"].number_format == "0.00%"
    libro_valores = load_workbook(BytesIO(archivo.contenido), data_only=True)
    hoja_valores = libro_valores["Detalle de ventas"]
    assert hoja_valores["F10"].value == pytest.approx(0.05 * 1.16)
    assert hoja_valores["G10"].value == pytest.approx(0.05)
    assert hoja_valores["H10"].value == pytest.approx(6 * 0.05 * 1100)
    assert hoja_valores["I10"].value == pytest.approx(
        (0.05 - 0.04) / 0.04
    )
    assert hoja_valores["J10"].value == pytest.approx(0.04)

    resumen = libro["Resumen por producto"]
    assert [resumen.cell(4, columna).value for columna in range(1, 4)] == [
        "Código",
        "Producto",
        "Unidades vendidas",
    ]
    assert [
        [resumen.cell(fila, columna).value for columna in range(1, 4)]
        for fila in range(5, 8)
    ] == [
        ["A-1", '=HYPERLINK("https://example.invalid")', 2],
        ["A-1", "Martillo", 1],
        ["RMAL-53213", "REMACHE ALUM 5/32x13MM", 6],
    ]


def test_utilidad_cero_genera_el_mismo_excel_administrativo_general(
    monkeypatch,
):
    desde = date(2026, 12, 1)
    hasta = date(2026, 12, 29)
    pregunta_utilidad = (
        "Dame una lista de productos vendidos entre "
        "01/12/2026 y 29/12/2026 con utilidad 0"
    )
    pregunta_general = (
        "Dame una lista de productos vendidos entre "
        "01/12/2026 y 29/12/2026"
    )
    lineas = [
        {
            "fecha_venta": desde,
            "documento": "F-31",
            "codigo": "A-1",
            "nombre": "Martillo sin margen",
            "cantidad_vendida": 2.0,
            "cantidad_actual": 7.0,
            "precio_venta": 100.0,
            "precio_final": 80.0,
            "precio_unidad_bcv_dbisam": 90.0,
            "precio_base": 75.0,
            "porcentaje_descuento": 0.2,
        },
        {
            "fecha_venta": hasta,
            "documento": "F-32",
            "codigo": "B-2",
            "nombre": "Taladro con margen",
            "cantidad_vendida": 3.0,
            "cantidad_actual": 2.0,
            "precio_venta": 200.0,
            "precio_final": 180.0,
            "precio_unidad_bcv_dbisam": 190.0,
            "precio_base": 150.0,
            "porcentaje_descuento": 0.1,
        },
    ]
    _parchear_tasas_actuales(monkeypatch)
    monkeypatch.setattr(
        chat_dbisam,
        "obtener_rango_ventas_administrativas",
        lambda _pregunta: (desde, hasta, "el período de prueba"),
    )
    monkeypatch.setattr(
        estadisticas_ventas,
        "obtener_ventas_detalladas_periodo",
        lambda *_args: lineas,
    )

    archivo_utilidad = chat_exportaciones.generar_excel(
        pregunta_utilidad,
        modo_administrativo=True,
    )
    archivo_general = chat_exportaciones.generar_excel(
        pregunta_general,
        modo_administrativo=True,
    )

    def contenido(archivo):
        libro = load_workbook(BytesIO(archivo.contenido), data_only=False)
        return [
            (
                hoja.title,
                tuple(
                    tuple(celda.value for celda in fila)
                    for fila in hoja.iter_rows()
                ),
            )
            for hoja in libro.worksheets
        ]

    assert archivo_utilidad.filas == archivo_general.filas == 2
    assert archivo_utilidad.nombre == archivo_general.nombre
    assert archivo_utilidad.desde == archivo_general.desde == desde
    assert archivo_utilidad.hasta == archivo_general.hasta == hasta
    assert archivo_utilidad.intencion == archivo_general.intencion == (
        chat_dbisam.INTENT_EXPORTACION_ADMIN_VENTAS_PERIODO
    )
    assert contenido(archivo_utilidad) == contenido(archivo_general)
    assert [nombre for nombre, _ in contenido(archivo_utilidad)] == [
        "Diferencia de venta productos",
        "Detalle de ventas",
        "Resumen por producto",
    ]


def test_genera_excel_administrativo_para_fecha_explicita(monkeypatch):
    desde = date(2026, 11, 30)
    _parchear_tasas_actuales(monkeypatch)
    monkeypatch.setattr(
        chat_dbisam,
        "obtener_rango_ventas_administrativas",
        lambda _pregunta: (desde, desde, "el 2026-11-30"),
    )
    llamada = {}

    def obtener_ventas(rango_desde, rango_hasta):
        llamada.update(desde=rango_desde, hasta=rango_hasta)
        return [
            {
                "codigo": "A-1",
                "nombre": "Martillo",
                "documento": "F-31",
                "fecha_venta": desde,
                "cantidad_vendida": 2.0,
                "cantidad_actual": 7.0,
                "precio_venta": 100.0,
                "precio_final": 80.0,
                "precio_unidad_bcv_dbisam": 90.0,
                "precio_base": 75.0,
                "porcentaje_descuento": 0.2,
            }
        ]

    monkeypatch.setattr(
        estadisticas_ventas,
        "obtener_ventas_detalladas_periodo",
        obtener_ventas,
    )
    pregunta = "Dame una lista de productos que se vendieron el 30/11/26"

    archivo = chat_exportaciones.generar_excel(
        pregunta,
        modo_administrativo=True,
    )
    libro = load_workbook(BytesIO(archivo.contenido), data_only=False)
    hoja = libro["Detalle de ventas"]

    assert llamada == {"desde": desde, "hasta": desde}
    assert archivo.nombre.endswith("2026-11-30.xlsx")
    assert archivo.desde == desde
    assert archivo.hasta == desde
    assert archivo.intencion == (
        chat_dbisam.INTENT_EXPORTACION_ADMIN_VENTAS_PERIODO
    )
    assert hoja["B2"].value == "30/11/2026"
    assert hoja["D3"].value == 1100
    assert hoja["B8"].value == "F-31"
    assert hoja["C8"].value == "A-1"
    assert hoja["F8"].value == "=G8*1.16"
    assert hoja["G8"].value == 90
    assert hoja["I8"].value == "=(G8-J8)/J8"
    assert hoja["J8"].value == 75
    assert hoja["I8"].number_format == (
        chat_exportaciones.FORMATO_PORCENTAJE_PRECISION
    )


def test_excel_administrativo_ordena_por_producto_y_resume_unidades(
    monkeypatch,
):
    desde = date(2026, 11, 29)
    hasta = date(2026, 11, 30)
    _parchear_tasas_actuales(monkeypatch)
    monkeypatch.setattr(
        chat_dbisam,
        "obtener_rango_ventas_administrativas",
        lambda _pregunta: (desde, hasta, "período de prueba"),
    )
    monkeypatch.setattr(
        estadisticas_ventas,
        "obtener_ventas_detalladas_periodo",
        lambda *_args: [
            {
                "fecha_venta": hasta,
                "documento": "F-13",
                "codigo": "B-2",
                "nombre": "Zeta",
                "cantidad_vendida": 2.0,
                "precio_unidad_bcv_dbisam": None,
                "precio_base": None,
            },
            {
                "fecha_venta": hasta,
                "documento": "F-12",
                "codigo": "A-1",
                "nombre": "Martillo",
                "cantidad_vendida": 3.0,
                "precio_unidad_bcv_dbisam": None,
                "precio_base": None,
            },
            {
                "fecha_venta": desde,
                "documento": "F-11",
                "codigo": "A-1",
                "nombre": "Martillo",
                "cantidad_vendida": 4.0,
                "precio_unidad_bcv_dbisam": None,
                "precio_base": None,
            },
        ],
    )

    archivo = chat_exportaciones.generar_excel(
        "Lista administrativa de ventas del período",
        modo_administrativo=True,
    )
    libro = load_workbook(BytesIO(archivo.contenido), data_only=True)
    detalle = libro["Detalle de ventas"]
    resumen = libro["Resumen por producto"]

    assert [detalle[f"B{fila}"].value for fila in (8, 9, 10)] == [
        "F-11",
        "F-12",
        "F-13",
    ]
    assert [detalle[f"D{fila}"].value for fila in (8, 9, 10)] == [
        "Martillo",
        "Martillo",
        "Zeta",
    ]
    assert [
        [resumen.cell(fila, columna).value for columna in range(1, 4)]
        for fila in (5, 6)
    ] == [["A-1", "Martillo", 7], ["B-2", "Zeta", 2]]


def test_recargo_sobre_costo_varia_por_producto(monkeypatch):
    desde = date(2026, 11, 30)
    _parchear_tasas_actuales(monkeypatch)
    monkeypatch.setattr(
        chat_dbisam,
        "obtener_rango_ventas_administrativas",
        lambda _pregunta: (desde, desde, "el 2026-11-30"),
    )
    monkeypatch.setattr(
        estadisticas_ventas,
        "obtener_ventas_detalladas_periodo",
        lambda *_args: [
            {
                "codigo": "A-1",
                "nombre": "Martillo",
                "cantidad_vendida": 1.0,
                "precio_venta": 100.0,
                "precio_final": 80.0,
                "precio_unidad_bcv_dbisam": 90.0,
                "precio_base": 75.0,
                "fecha_venta": desde,
                "documento": "F-1",
            },
            {
                "codigo": "B-2",
                "nombre": "Taladro",
                "cantidad_vendida": 1.0,
                "precio_venta": 50.0,
                "precio_final": 47.5,
                "precio_unidad_bcv_dbisam": 40.0,
                "precio_base": 30.0,
                "fecha_venta": desde,
                "documento": "F-2",
            },
        ],
    )

    archivo = chat_exportaciones.generar_excel(
        "Dame una lista de productos que se vendieron el 30/11/26",
        modo_administrativo=True,
    )
    libro = load_workbook(BytesIO(archivo.contenido), data_only=False)
    hoja = libro["Detalle de ventas"]

    assert (hoja["G8"].value, hoja["J8"].value) == (90, 75)
    assert (hoja["G9"].value, hoja["J9"].value) == (40, 30)
    assert hoja["I8"].value == "=(G8-J8)/J8"
    assert hoja["I9"].value == "=(G9-J9)/J9"


def test_excel_administrativo_guarda_valores_cacheados_junto_a_formulas(
    monkeypatch,
):
    desde = date(2026, 12, 1)
    _parchear_tasas_actuales(monkeypatch)
    monkeypatch.setattr(
        chat_dbisam,
        "obtener_rango_ventas_administrativas",
        lambda _pregunta: (desde, desde, "el 2026-12-01"),
    )
    monkeypatch.setattr(
        estadisticas_ventas,
        "obtener_ventas_detalladas_periodo",
        lambda *_args: [
            {
                "fecha_venta": desde,
                "documento": "F-10",
                "codigo": "A-1",
                "nombre": "Martillo",
                "cantidad_vendida": 3.0,
                "precio_venta": 100.0,
                "precio_final": 80.0,
                "precio_unidad_bcv_dbisam": 90.0,
                "precio_base": 75.0,
            },
            {
                "fecha_venta": desde,
                "documento": "F-11",
                "codigo": "B-2",
                "nombre": "Taladro",
                "cantidad_vendida": 2.0,
                "precio_venta": None,
                "precio_final": 50.0,
                "precio_unidad_bcv_dbisam": None,
                "precio_base": None,
            },
        ],
    )

    archivo = chat_exportaciones.generar_excel(
        "Dame una lista de productos que se vendieron el 01/12/2026",
        modo_administrativo=True,
    )
    hoja_formulas = load_workbook(
        BytesIO(archivo.contenido), data_only=False
    )["Detalle de ventas"]
    hoja_valores = load_workbook(
        BytesIO(archivo.contenido), data_only=True
    )["Detalle de ventas"]

    assert hoja_formulas["C3"].value == "Tasa Interna:"
    assert hoja_formulas["E3"].value == ""
    assert hoja_formulas["H3"].value == ""
    assert hoja_formulas["F8"].value == "=G8*1.16"
    assert hoja_formulas["G8"].value == 90
    assert hoja_formulas["H8"].value == "=E8*G8*$D$3"
    assert hoja_formulas["I8"].value == "=(G8-J8)/J8"
    assert hoja_formulas["J8"].value == 75

    assert hoja_valores["F8"].value == pytest.approx(90 * 1.16)
    assert hoja_valores["G8"].value == pytest.approx(90)
    assert hoja_valores["H8"].value == pytest.approx(3 * 90 * 1100)
    assert hoja_valores["I8"].value == pytest.approx(
        (90 - 75) / 75
    )
    assert hoja_valores["J8"].value == pytest.approx(75.0)
    assert hoja_valores["F9"].value == "No se encontró registro"
    assert hoja_valores["G9"].value == "No se encontró registro"
    assert hoja_valores["H9"].value == "No se encontró registro"
    assert hoja_valores["I9"].value == "No calculable"
    assert hoja_valores["J9"].value == "No se encontró registro"


def test_genera_xlsx_solo_con_productos_solicitados_y_unidades_cero(
    monkeypatch, datos_chat_dbisam
):
    monkeypatch.setattr(
        chat_dbisam,
        "_fecha_actual_ventas",
        lambda: date(2026, 4, 10),
    )
    monkeypatch.setattr(
        estadisticas_ventas,
        "obtener_estadisticas",
        lambda *_args, **_kwargs: {
            "productos": [
                {"codigo": "A-1", "unidades_netas": 3.0},
                {"codigo": "B-2", "unidades_netas": 0.0},
                {"codigo": "C-3", "unidades_netas": 2.0},
            ]
        },
    )

    archivo = chat_exportaciones.generar_excel(
        "¿Cuántas unidades se vendieron de estos productos A-1, B-2 este año?"
    )
    libro = load_workbook(BytesIO(archivo.contenido), data_only=False)
    hoja = libro["Productos vendidos"]

    assert archivo.intencion == "productos_vendidos_periodo"
    assert archivo.desde == date(2026, 1, 1)
    assert archivo.hasta == date(2026, 4, 10)
    assert archivo.filas == 2
    filas = {
        hoja.cell(fila, 1).value: hoja.cell(fila, 5).value
        for fila in range(6, hoja.max_row + 1)
    }
    assert filas == {"A-1": 3, "B-2": 0}


def test_no_genera_excel_de_ventas_estandar_sin_productos_vendidos(
    monkeypatch, datos_chat_dbisam
):
    monkeypatch.setattr(
        estadisticas_ventas,
        "obtener_estadisticas",
        lambda *_args, **_kwargs: {"productos": []},
    )

    with pytest.raises(ValueError, match="No hay productos vendidos"):
        chat_exportaciones.generar_excel("Lista los productos vendidos ayer")


def test_no_genera_excel_administrativo_sin_ventas(monkeypatch):
    desde = date(2026, 12, 1)
    monkeypatch.setattr(
        chat_dbisam,
        "obtener_rango_ventas_administrativas",
        lambda _pregunta: (desde, desde, "el 2026-12-01"),
    )
    monkeypatch.setattr(
        estadisticas_ventas,
        "obtener_ventas_detalladas_periodo",
        lambda *_args: [],
    )
    monkeypatch.setattr(
        chat_dbisam.auditoria_cambiaria,
        "obtener_tasa_bcv",
        lambda: pytest.fail("No debe consultar tasas si no hay ventas"),
    )
    monkeypatch.setattr(
        chat_dbisam.auditoria_cambiaria,
        "obtener_tasa_paralelo",
        lambda *_args: pytest.fail("No debe consultar tasas si no hay ventas"),
    )

    with pytest.raises(ValueError, match="No hay ventas en el período"):
        chat_exportaciones.generar_excel(
            "Dame una lista de productos que se vendieron el 01/12/2026",
            modo_administrativo=True,
        )


def test_genera_xlsx_con_productos_vendidos_y_stock_bajo(monkeypatch):
    monkeypatch.setattr(
        chat_dbisam,
        "intencion_exportacion_excel",
        lambda _pregunta: chat_dbisam.INTENT_EXPORTACION_VENTAS_STOCK_BAJO,
    )
    monkeypatch.setattr(
        chat_dbisam,
        "obtener_productos_vendidos_stock_bajo_semana_anterior",
        lambda **_kwargs: {
            "desde": date(2026, 4, 6),
            "hasta": date(2026, 4, 12),
            "stock_minimo": -15.0,
            "stock_maximo": 15.0,
            "productos": [
                {
                    "codigo": "P-1",
                    "nombre": '=HYPERLINK("https://example.invalid")',
                    "existencia_actual": -1.0,
                    "unidades_netas_vendidas": 3.0,
                }
            ],
        },
    )
    monkeypatch.setattr(
        chat_dbisam,
        "detectar",
        lambda *_args: chat_dbisam.DeteccionIntent(
            clave=chat_dbisam.INTENT_EXPORTACION_VENTAS_STOCK_BAJO,
            stock_minimo=-15.0,
            stock_maximo=15.0,
        ),
    )

    archivo = chat_exportaciones.generar_excel(
        "Lista los productos vendidos la semana pasada con existencia cercana a cero"
    )
    libro = load_workbook(BytesIO(archivo.contenido), data_only=False)
    hoja = libro["Ventas y stock bajo"]

    assert archivo.nombre.endswith("2026-04-06_2026-04-12.xlsx")
    assert archivo.filas == 1
    assert archivo.intencion == chat_dbisam.INTENT_EXPORTACION_VENTAS_STOCK_BAJO
    assert hoja["B1"].value == "2026-04-06 a 2026-04-12"
    assert hoja["A4"].value == "Código"
    assert hoja["A5"].value == "P-1"
    assert hoja["B5"].value.startswith("=HYPERLINK")
    assert hoja["B5"].data_type == "s"
    assert hoja["C4"].value == "Existencia actual (-15–15)"
    assert hoja["C5"].value == -1
    assert hoja["D5"].value == 3
    assert hoja.freeze_panes == "A5"
    assert hoja.auto_filter.ref == "A4:D5"


def test_genera_xlsx_con_resumen_y_datos_para_intent_agregado(monkeypatch):
    informe = {
        "pregunta": "=1+1",
        "intencion": "stock_total",
        "titulo": "Existencias registradas",
        "descripcion": "Resumen de inventario.",
        "lectura": "Se registran 12 unidades.",
        "fuente": "Copia DBISAM",
        "corte": "SinvDep",
        "indicadores": [
            {
                "etiqueta": "Unidades registradas",
                "valor": "12",
                "descripcion": "Suma de existencias.",
            }
        ],
        "detalle_titulo": "Productos considerados",
        "detalles": [
            {
                "nombre": "=HYPERLINK",
                "valor": "12 unidades",
                "descripcion": "Código P-1.",
            }
        ],
        "grafico": {
            "titulo": "Existencias por producto",
            "descripcion": "Cantidad registrada.",
            "valores": [
                {
                    "etiqueta": "=HYPERLINK",
                    "valor": 12.0,
                    "valor_secundario": None,
                    "acumulado": 1.0,
                }
            ],
        },
    }
    monkeypatch.setattr(
        chat_dbisam,
        "intencion_exportacion_excel",
        lambda _pregunta: "stock_total",
    )
    monkeypatch.setattr(
        chat_exportaciones.chat_estadisticas,
        "generar_estadisticas",
        lambda _pregunta: informe,
    )

    archivo = chat_exportaciones.generar_excel("¿Cuánto stock total hay?")
    libro = load_workbook(BytesIO(archivo.contenido), data_only=False)

    assert archivo.intencion == "stock_total"
    assert archivo.filas == 1
    assert {"Resumen", "Detalle", "Datos"} <= set(libro.sheetnames)
    assert libro["Resumen"]["B2"].value == "=1+1"
    assert libro["Resumen"]["B2"].data_type == "s"
    assert libro["Detalle"]["A3"].data_type == "s"
    assert libro["Datos"]["A5"].data_type == "s"
    assert libro["Datos"]["B5"].value == 12


def test_genera_xlsx_para_resultados_listados_no_agregados(monkeypatch):
    monkeypatch.setattr(
        chat_dbisam,
        "intencion_exportacion_excel",
        lambda _pregunta: "proveedores_lista",
    )
    monkeypatch.setattr(
        chat_dbisam,
        "responder",
        lambda _pregunta: {
            "intencion": "proveedores_lista",
            "respuesta": (
                "Proveedores registrados:\n"
                "1. Proveedor A\n"
                '=HYPERLINK("https://example.invalid")'
            ),
            "exportacion_disponible": True,
        },
    )

    archivo = chat_exportaciones.generar_excel(
        "¿Cuáles son los proveedores registrados?"
    )
    hoja = load_workbook(BytesIO(archivo.contenido), data_only=False)["Resultado"]

    assert archivo.intencion == "proveedores_lista"
    assert archivo.filas == 3
    assert hoja["A1"].value == "Consulta"
    assert hoja["A5"].value == "Proveedores registrados:"
    assert hoja["A6"].value == "1. Proveedor A"
    assert hoja["A7"].data_type == "s"


def test_no_genera_exportacion_para_consultas_no_admitidas(monkeypatch):
    monkeypatch.setattr(
        chat_dbisam, "intencion_exportacion_excel", lambda _pregunta: None
    )

    with pytest.raises(ValueError, match="no tiene una exportación Excel"):
        chat_exportaciones.generar_excel("¿Qué día es hoy?")
