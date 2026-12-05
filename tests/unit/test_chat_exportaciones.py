from datetime import date
from io import BytesIO

import pytest
from openpyxl import load_workbook

from app.services import chat_dbisam, chat_exportaciones, estadisticas_ventas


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
                "cantidad_vendida": 2.0,
                "cantidad_actual": 7.0,
                "precio_venta": 100.0,
                "precio_final": 80.0,
                "porcentaje_descuento": 0.2,
            },
            {
                "codigo": "A-1",
                "nombre": "Martillo",
                "cantidad_vendida": 1.0,
                "cantidad_actual": 7.0,
                "precio_venta": None,
                "precio_final": 95.0,
                "porcentaje_descuento": None,
            },
        ],
    )

    archivo = chat_exportaciones.generar_excel(
        "Dame una lista de productos que se vendieron ayer"
    )
    hoja = load_workbook(BytesIO(archivo.contenido), data_only=False)[
        "Ventas de ayer"
    ]

    assert archivo.desde == date(2026, 12, 4)
    assert archivo.hasta == date(2026, 12, 4)
    assert archivo.filas == 2
    assert [hoja.cell(1, columna).value for columna in range(1, 8)] == [
        "Código",
        "Nombre",
        "Cantidad vendida",
        "Cantidad actual",
        "Precio de Venta",
        "Precio Final",
        "Porcentaje de descuento",
    ]
    assert [hoja.cell(2, columna).value for columna in range(1, 8)] == [
        "A-1",
        '=HYPERLINK("https://example.invalid")',
        2,
        7,
        100,
        80,
        0.2,
    ]
    assert hoja["B2"].data_type == "s"
    assert hoja["G2"].number_format == "0.00%"
    assert hoja["E3"].value == "N/A"
    assert hoja["G3"].value == "N/A"


def test_genera_excel_administrativo_para_fecha_explicita(monkeypatch):
    desde = date(2026, 11, 30)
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
                "cantidad_vendida": 2.0,
                "cantidad_actual": 7.0,
                "precio_venta": 100.0,
                "precio_final": 80.0,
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
    hoja = load_workbook(BytesIO(archivo.contenido), data_only=False).active

    assert llamada == {"desde": desde, "hasta": desde}
    assert archivo.nombre.endswith("2026-11-30.xlsx")
    assert archivo.desde == desde
    assert archivo.hasta == desde
    assert archivo.intencion == (
        chat_dbisam.INTENT_EXPORTACION_ADMIN_VENTAS_PERIODO
    )
    assert [hoja.cell(1, columna).value for columna in range(1, 8)] == [
        "Código",
        "Nombre",
        "Cantidad vendida",
        "Cantidad actual",
        "Precio de Venta",
        "Precio Final",
        "Porcentaje de descuento",
    ]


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


def test_no_genera_exportacion_para_consultas_no_admitidas(monkeypatch):
    monkeypatch.setattr(
        chat_dbisam, "intencion_exportacion_excel", lambda _pregunta: None
    )

    with pytest.raises(ValueError, match="no tiene una exportación Excel"):
        chat_exportaciones.generar_excel("¿Qué día es hoy?")
