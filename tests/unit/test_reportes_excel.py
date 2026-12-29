from datetime import date, datetime
from io import BytesIO

import pytest
from openpyxl import load_workbook

from app.services import reportes_excel


def _preparar_dashboard(monkeypatch):
    monkeypatch.setattr(
        reportes_excel.inventario_model,
        "obtener_resumen_dashboard",
        lambda dias: {
            "total_productos_activos": 2,
            "total_proveedores": 1,
            "total_catalogos": 3,
            "cargas_por_dia": [
                {"fecha": date(2026, 12, 1), "total": 2},
                {"fecha": date(2026, 12, 2), "total": 0},
            ],
        },
    )
    monkeypatch.setattr(
        reportes_excel.chat_dbisam,
        "obtener_reporte_dashboard",
        lambda: {
            "resumen": {
                "productos_catalogo": 3,
                "productos_con_existencia": 2,
                "productos_sin_fila_existencia": 1,
                "productos_con_existencia_positiva": 1,
                "productos_agotados": 1,
                "productos_con_existencia_negativa": 0,
                "unidades_registradas": 4.5,
                "unidades_positivas_registradas": 4.5,
                "existencias_por_categoria": [
                    {
                        "nombre": "Ferretería",
                        "unidades": 4.5,
                        "referencias": 2,
                    },
                    {
                        "nombre": "Sin categoría",
                        "unidades": 0.0,
                        "referencias": 1,
                    },
                ],
                "deposito": "01",
                "fuente": "Copia DBISAM · solo lectura",
                "corte": "SinvDep",
            },
            "productos": [
                {
                    "codigo": "A-1",
                    "nombre": "Tornillo",
                    "marca": "Marca",
                    "stock": 4.5,
                    "categoria": "Ferretería",
                },
                {
                    "codigo": "B-2",
                    "nombre": "Arandela",
                    "marca": "Marca",
                    "stock": None,
                    "categoria": "Ferretería",
                },
                {
                    "codigo": "C-3",
                    "nombre": "Tuerca",
                    "marca": "Otra marca",
                    "stock": 0.0,
                    "categoria": "",
                },
            ],
        },
    )


def _abrir(archivo):
    return load_workbook(BytesIO(archivo.contenido), data_only=False)["Datos"]


def test_reporte_dashboard_exporta_indicadores_del_catalogo(monkeypatch):
    _preparar_dashboard(monkeypatch)

    archivo = reportes_excel.generar_excel_dashboard("catalogo")
    hoja = _abrir(archivo)

    assert archivo.filas == 3
    assert list(hoja.values)[4:] == [
        ("Productos activos", 2),
        ("Proveedores registrados", 1),
        ("Catálogos procesados", 3),
    ]


def test_reporte_dashboard_exporta_todos_los_productos_positivos(monkeypatch):
    _preparar_dashboard(monkeypatch)

    archivo = reportes_excel.generar_excel_dashboard("productos")
    hoja = _abrir(archivo)

    assert archivo.filas == 1
    assert list(hoja.values)[4] == (
        1,
        "A-1",
        "Tornillo",
        4.5,
        1,
    )


def test_reporte_dashboard_exporta_indicadores_del_inventario(monkeypatch):
    _preparar_dashboard(monkeypatch)

    archivo = reportes_excel.generar_excel_dashboard("inventario")
    libro = load_workbook(BytesIO(archivo.contenido), data_only=False)
    hoja = libro["Resumen"]

    assert libro.sheetnames == [
        "Resumen",
        "Stock positivo",
        "Agotados",
        "Stock negativo",
    ]
    assert archivo.filas == 9
    assert list(hoja.values)[4:] == [
        ("Con stock positivo", 1),
        ("Agotados", 1),
        ("Stock negativo", 0),
        ("Sin fila de existencia", 1),
        ("Depósito", "01"),
        ("Fuente", "Copia DBISAM · solo lectura"),
        ("Alcance", "SinvDep"),
    ]


def test_reporte_dashboard_conserva_formato_de_la_hoja_resumen(monkeypatch):
    _preparar_dashboard(monkeypatch)

    archivo = reportes_excel.generar_excel_dashboard("inventario")
    libro = load_workbook(BytesIO(archivo.contenido), data_only=False)
    hoja = libro["Resumen"]

    assert hoja["A1"].value == "Indicadores del inventario"
    assert hoja["A2"].value == (
        "Valores del resumen de la copia DBISAM mostrado en el Dashboard."
    )
    assert [hoja.cell(4, columna).value for columna in (1, 2)] == [
        "Indicador",
        "Valor",
    ]
    assert hoja.freeze_panes == "A5"
    assert hoja.auto_filter.ref == "A4:B11"
    assert hoja.column_dimensions["A"].width == 38
    assert hoja.column_dimensions["B"].width == 54


def test_reporte_dashboard_agrega_hojas_de_detalle_por_estado(monkeypatch):
    _preparar_dashboard(monkeypatch)

    archivo = reportes_excel.generar_excel_dashboard("inventario")
    libro = load_workbook(BytesIO(archivo.contenido), data_only=False)
    encabezados = [
        "Código",
        "Producto",
        "Marca",
        "Categoría",
        "Existencia registrada",
    ]

    for nombre in ("Stock positivo", "Agotados", "Stock negativo"):
        hoja = libro[nombre]
        assert list(hoja.values)[3] == tuple(encabezados)

    positivo = libro["Stock positivo"]
    assert positivo.auto_filter.ref == "A4:E5"
    assert list(positivo.values)[4] == (
        "A-1",
        "Tornillo",
        "Marca",
        "Ferretería",
        4.5,
    )
    assert positivo["E5"].number_format == "#,##0.##"

    agotados = libro["Agotados"]
    assert agotados.auto_filter.ref == "A4:E5"
    assert list(agotados.values)[4] == (
        "C-3",
        "Tuerca",
        "Otra marca",
        None,
        0,
    )
    assert agotados["E5"].number_format == "#,##0.##"

    negativo = libro["Stock negativo"]
    assert negativo.auto_filter.ref == "A4:E4"
    assert list(negativo.values)[4:] == []


def test_reporte_dashboard_ordena_detalle_y_excluye_sin_fila(monkeypatch):
    _preparar_dashboard(monkeypatch)
    monkeypatch.setattr(
        reportes_excel.chat_dbisam,
        "obtener_reporte_dashboard",
        lambda: {
            "resumen": {
                "productos_catalogo": 10,
                "productos_con_existencia": 9,
                "productos_sin_fila_existencia": 1,
                "productos_con_existencia_positiva": 4,
                "productos_agotados": 2,
                "productos_con_existencia_negativa": 3,
                "unidades_registradas": 1.0,
                "unidades_positivas_registradas": 11.0,
                "existencias_por_categoria": [],
                "deposito": "01",
                "fuente": "Copia DBISAM · solo lectura",
                "corte": "SinvDep",
            },
            "productos": [
                {
                    "codigo": "P-Z",
                    "nombre": "Zapato",
                    "marca": "M",
                    "stock": 2,
                    "categoria": "C",
                },
                {
                    "codigo": "P-T",
                    "nombre": "Tornillo",
                    "marca": "M",
                    "stock": 2,
                    "categoria": "C",
                },
                {
                    "codigo": "P-A",
                    "nombre": "Alambre",
                    "marca": "M",
                    "stock": 2,
                    "categoria": "C",
                },
                {
                    "codigo": "P-C",
                    "nombre": "Cemento",
                    "marca": "M",
                    "stock": 5,
                    "categoria": "C",
                },
                {
                    "codigo": "N-Z",
                    "nombre": "Zinc",
                    "marca": "M",
                    "stock": -2,
                    "categoria": "C",
                },
                {
                    "codigo": "N-A",
                    "nombre": "Arena",
                    "marca": "M",
                    "stock": -2,
                    "categoria": "C",
                },
                {
                    "codigo": "N-P",
                    "nombre": "Piedra",
                    "marca": "M",
                    "stock": -5,
                    "categoria": "C",
                },
                {
                    "codigo": "Z-Y",
                    "nombre": "Yeso",
                    "marca": "M",
                    "stock": 0,
                    "categoria": "C",
                },
                {
                    "codigo": "Z-A",
                    "nombre": "Acero",
                    "marca": "M",
                    "stock": 0,
                    "categoria": "C",
                },
                {
                    "codigo": "S-1",
                    "nombre": "Sin fila",
                    "marca": "M",
                    "stock": None,
                    "categoria": "C",
                },
            ],
        },
    )

    archivo = reportes_excel.generar_excel_dashboard("inventario")
    libro = load_workbook(BytesIO(archivo.contenido), data_only=False)

    def codigos(nombre):
        return [
            fila[0]
            for fila in list(libro[nombre].values)[4:]
        ]

    assert codigos("Stock positivo") == ["P-C", "P-A", "P-T", "P-Z"]
    assert codigos("Agotados") == ["Z-A", "Z-Y"]
    assert codigos("Stock negativo") == ["N-P", "N-A", "N-Z"]
    assert len(codigos("Stock positivo")) == 4
    assert len(codigos("Agotados")) == 2
    assert len(codigos("Stock negativo")) == 3
    assert archivo.filas == 7 + 4 + 2 + 3


def test_reporte_dashboard_exporta_todas_las_categorias(monkeypatch):
    _preparar_dashboard(monkeypatch)

    archivo = reportes_excel.generar_excel_dashboard("categorias")
    hoja = _abrir(archivo)

    assert archivo.filas == 2
    assert list(hoja.values)[4:] == [
        ("Ferretería", 4.5, 2),
        ("Sin categoría", 0, 1),
    ]


def test_reporte_dashboard_exporta_todos_los_dias_de_actividad(monkeypatch):
    _preparar_dashboard(monkeypatch)

    archivo = reportes_excel.generar_excel_dashboard("actividad")
    hoja = _abrir(archivo)

    assert archivo.filas == 2
    assert list(hoja.values)[4:] == [
        (datetime(2026, 12, 1), 2),
        (datetime(2026, 12, 2), 0),
    ]


def test_reporte_dashboard_rechaza_seccion_desconocida():
    with pytest.raises(ValueError, match="sección de reporte del Dashboard"):
        reportes_excel.generar_excel_dashboard("desconocida")


def _preparar_ventas(monkeypatch):
    def obtener_estadisticas(desde, hasta, *, incluir_productos=False):
        return {
            "desde": desde,
            "hasta": hasta,
            "agrupacion": "dia",
            "resumen": {
                "total_neto": 125.0,
                "ventas_validas": 2,
                "unidades_netas": 3.0,
                "promedio_neto": 62.5,
                "productos_sin_ventas": 1,
            },
            "tendencia": [
                {
                    "periodo": "2026-11-02",
                    "total_neto": 125.0,
                    "unidades_netas": 3.0,
                }
            ],
            "totales_por_dia": [
                {"fecha": date(2026, 11, 2), "total_neto": 125.0}
            ],
            "mas_vendidos": [
                {
                    "codigo": "A-1",
                    "nombre": '=HYPERLINK("https://example.invalid")',
                    "unidades_netas": 3.0,
                }
            ],
            "menos_vendidos": [
                {"codigo": "A-1", "nombre": "Tornillo", "unidades_netas": 3.0}
            ],
            "productos": [
                {"codigo": "A-1", "nombre": "Tornillo", "unidades_netas": 3.0},
                {"codigo": "B-2", "nombre": "Arandela", "unidades_netas": 1.5},
                {"codigo": "C-3", "nombre": "Tuerca", "unidades_netas": 0.0},
            ],
            "fuente": "Copia DBISAM",
            "nota": "Total neto registrado.",
        }

    monkeypatch.setattr(
        reportes_excel.estadisticas_ventas,
        "obtener_estadisticas",
        obtener_estadisticas,
    )
    monkeypatch.setattr(
        reportes_excel.estadisticas_ventas,
        "obtener_ventas_detalladas_periodo",
        lambda _desde, _hasta: [],
    )
    monkeypatch.setattr(
        reportes_excel.tasas_cambio,
        "obtener_tasas",
        lambda *_args, **_kwargs: {
            "bcv": {
                "valor": 52.5,
                "fuente": "DolarAPI (oficial BCV)",
                "actualizada": "2026-11-30T10:35:00-04:00",
                "motivo": None,
            },
            "interna": {
                "valor": None,
                "fuente": "Base de datos (dbisam_tasa)",
                "actualizada": None,
                "motivo": "Sin datos de tasa interna en la base de datos.",
            },
        },
    )
    monkeypatch.setattr(
        reportes_excel.tasas_cambio,
        "_tasa_bcv_aplicable",
        lambda _fecha: {"valor": 50.0},
    )


def test_reporte_ventas_exporta_el_resumen_del_periodo(monkeypatch):
    _preparar_ventas(monkeypatch)
    desde = date(2026, 11, 1)
    hasta = date(2026, 11, 30)

    archivo = reportes_excel.generar_excel_estadisticas(
        desde,
        hasta,
        "resumen",
    )
    hoja = _abrir(archivo)

    assert archivo.filas == 16
    assert list(hoja.values)[4] == (
        "Desde",
        datetime(2026, 11, 1),
        "Período consultado",
    )
    assert list(hoja.values)[7] == (
        "Total neto registrado",
        125.0,
        "No equivale a dinero cobrado",
    )
    assert list(hoja.values)[12] == (
        "Tasa BCV de referencia (Bs/USD)",
        52.5,
        "DolarAPI (oficial BCV) · actualizada el 30/11/2026 10:35 "
        "(referencia de la fecha final; conversión diaria)",
    )
    assert list(hoja.values)[13] == (
        "Total neto en USD (BCV diario)",
        2.5,
        "Suma de cada total neto diario en Bs ÷ tasa BCV aplicable a esa fecha.",
    )
    assert list(hoja.values)[14] == (
        "Tasa interna (Bs/USD)",
        "Sin datos",
        "Sin datos de tasa interna en la base de datos.",
    )
    assert list(hoja.values)[15] == (
        "Total neto en USD (tasa interna)",
        "Sin datos",
        "Total neto registrado ÷ tasa interna",
    )
    assert list(hoja.values)[16] == (
        "Promedio neto por venta en USD (BCV diario)",
        1.25,
        "Total en USD convertido con BCV diaria ÷ ventas válidas",
    )
    assert list(hoja.values)[17] == (
        "Promedio neto por venta en USD (tasa interna)",
        "Sin datos",
        "Promedio neto por venta ÷ tasa interna",
    )


def test_reporte_ventas_exporta_tendencia_con_columnas_numericas(monkeypatch):
    _preparar_ventas(monkeypatch)
    archivo = reportes_excel.generar_excel_estadisticas(
        date(2026, 11, 1),
        date(2026, 11, 30),
        "evolucion",
    )
    hoja = load_workbook(BytesIO(archivo.contenido), data_only=False)[
        "Evolución"
    ]

    assert list(hoja.values)[4] == (
        datetime(2026, 11, 2),
        125.0,
        3.0,
    )


def test_evolucion_exporta_tres_hojas_y_detalle_por_linea(monkeypatch):
    _preparar_ventas(monkeypatch)
    monkeypatch.setattr(
        reportes_excel.estadisticas_ventas,
        "obtener_ventas_detalladas_periodo",
        lambda _desde, _hasta: [
            {
                "fecha_venta": date(2026, 11, 2),
                "documento": "V-1",
                "codigo": "A-1",
                "nombre": "Tornillo",
                "cantidad_vendida": 2.0,
                "precio_sin_descuento_historico": 100.0,
                "precio_final": 80.0,
                "porcentaje_descuento_historico": 20.0,
                "costo_historico": 40.0,
                "recargo_sobre_costo_historico": 150.0,
                "cantidad_actual": 7.0,
            },
            {
                "fecha_venta": date(2026, 11, 2),
                "documento": "V-1",
                "codigo": "B-2",
                "nombre": "Arandela",
                "cantidad_vendida": 1.0,
                "precio_sin_descuento_historico": None,
                "precio_final": 95.0,
                "porcentaje_descuento_historico": None,
                "costo_historico": None,
                "recargo_sobre_costo_historico": None,
                "cantidad_actual": 0.0,
            },
        ],
    )

    archivo = reportes_excel.generar_excel_estadisticas(
        date(2026, 11, 1),
        date(2026, 11, 30),
        "evolucion",
    )
    libro = load_workbook(BytesIO(archivo.contenido), data_only=False)

    assert archivo.filas == 5
    assert libro.sheetnames == [
        "Evolución",
        "Productos vendidos",
        "Detalle de ventas",
    ]
    assert list(libro["Evolución"].values)[4] == (
        datetime(2026, 11, 2),
        125.0,
        3.0,
    )
    productos = list(libro["Productos vendidos"].values)
    assert productos[4:] == [
        ("A-1", "Tornillo", 3.0),
        ("B-2", "Arandela", 1.5),
    ]
    detalle = libro["Detalle de ventas"]
    assert list(detalle.values)[3] == (
        "Fecha",
        "Documento",
        "Código",
        "Producto",
        "Unidades vendidas",
        "Precio antes del descuento (USD)",
        "Precio final unitario (USD)",
        "Descuento histórico (%)",
        "Costo histórico (USD)",
        "Recargo sobre costo histórico (%)",
        "Existencia actual",
    )
    assert list(detalle.values)[4] == (
        datetime(2026, 11, 2),
        "V-1",
        "A-1",
        "Tornillo",
        2.0,
        100.0,
        80.0,
        0.2,
        40.0,
        1.5,
        7.0,
    )
    assert list(detalle.values)[5][5:10] == (None, 95.0, None, None, None)
    assert detalle["H5"].number_format == "0.00%"
    assert detalle["J5"].number_format == "0.00%"


def test_evolucion_divide_detalle_en_hojas_por_limite_excel(monkeypatch):
    _preparar_ventas(monkeypatch)
    monkeypatch.setattr(reportes_excel, "_MAX_FILAS_DATOS_XLSX", 1)
    monkeypatch.setattr(
        reportes_excel.estadisticas_ventas,
        "obtener_ventas_detalladas_periodo",
        lambda _desde, _hasta: [
            {
                "fecha_venta": date(2026, 11, 2),
                "documento": f"V-{indice}",
                "codigo": "A-1",
                "nombre": "Tornillo",
                "cantidad_vendida": 1.0,
                "precio_sin_descuento_historico": None,
                "precio_final": 10.0,
                "porcentaje_descuento_historico": None,
                "costo_historico": None,
                "recargo_sobre_costo_historico": None,
                "cantidad_actual": 7.0,
            }
            for indice in range(2)
        ],
    )

    archivo = reportes_excel.generar_excel_estadisticas(
        date(2026, 11, 1),
        date(2026, 11, 30),
        "evolucion",
    )
    libro = load_workbook(BytesIO(archivo.contenido), data_only=False)

    assert libro.sheetnames == [
        "Evolución",
        "Productos vendidos",
        "Detalle de ventas",
        "Detalle de ventas 2",
    ]
    assert list(libro["Detalle de ventas"].values)[4][1] == "V-0"
    assert list(libro["Detalle de ventas 2"].values)[4][1] == "V-1"
    assert archivo.filas == 5


def test_reporte_ventas_protege_nombres_como_texto_en_el_ranking(monkeypatch):
    _preparar_ventas(monkeypatch)
    archivo = reportes_excel.generar_excel_estadisticas(
        date(2026, 11, 1),
        date(2026, 11, 30),
        "mas_vendidos",
    )
    hoja = _abrir(archivo)

    assert hoja["B5"].value == "A-1"
    assert hoja["C5"].data_type == "s"
    assert hoja["C5"].value.startswith("=HYPERLINK")


def test_reporte_ventas_rechaza_seccion_desconocida(monkeypatch):
    monkeypatch.setattr(
        reportes_excel.estadisticas_ventas,
        "obtener_estadisticas",
        lambda *_args: pytest.fail("No debe consultar una sección inválida"),
    )

    with pytest.raises(ValueError, match="sección de estadísticas de ventas"):
        reportes_excel.generar_excel_estadisticas(
            date(2026, 11, 1),
            date(2026, 11, 30),
            "desconocida",
        )


def test_reporte_reposicion_exporta_todos_los_productos():
    productos = [
        {
            "codigo": f"P-{indice:04d}",
            "nombre": f"Producto {indice:04d}",
            "existencia_actual": 0,
            "unidades_vendidas": 1000 - indice,
            "promedio_diario": 1,
            "objetivo_cobertura": 14,
            "cantidad_sugerida": 14,
            "urgente": False,
        }
        for indice in range(1000)
    ]

    archivo = reportes_excel.generar_excel_reposicion(
        10,
        {
            "desde": "2026-11-01",
            "hasta": "2026-11-30",
            "dias_cobertura": 14,
            "deposito": {"descripcion": "Principal"},
        },
        productos,
    )
    hoja = _abrir(archivo)

    assert archivo.filas == 1000
    assert hoja.max_row == 1004
    assert list(hoja.values)[3] == (
        "Código",
        "Producto",
        "Existencia actual",
        "Unidades vendidas",
        "Promedio diario",
        "Objetivo de cobertura",
        "Cantidad sugerida",
        "Estado",
    )
    assert hoja.cell(row=5, column=1).value == "P-0000"
    assert hoja.cell(row=1004, column=1).value == "P-0999"
