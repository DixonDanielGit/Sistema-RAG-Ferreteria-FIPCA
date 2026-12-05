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
    hoja = _abrir(archivo)

    assert archivo.filas == 7
    assert list(hoja.values)[4:] == [
        ("Con stock positivo", 1),
        ("Agotados", 1),
        ("Stock negativo", 0),
        ("Sin fila de existencia", 1),
        ("Depósito", "01"),
        ("Fuente", "Copia DBISAM · solo lectura"),
        ("Alcance", "SinvDep"),
    ]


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
    def obtener_estadisticas(desde, hasta):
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
            "fuente": "Copia DBISAM",
            "nota": "Total neto registrado.",
        }

    monkeypatch.setattr(
        reportes_excel.estadisticas_ventas,
        "obtener_estadisticas",
        obtener_estadisticas,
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

    assert archivo.filas == 10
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


def test_reporte_ventas_exporta_tendencia_con_columnas_numericas(monkeypatch):
    _preparar_ventas(monkeypatch)
    archivo = reportes_excel.generar_excel_estadisticas(
        date(2026, 11, 1),
        date(2026, 11, 30),
        "evolucion",
    )
    hoja = _abrir(archivo)

    assert list(hoja.values)[4] == (
        datetime(2026, 11, 2),
        125.0,
        3.0,
    )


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
