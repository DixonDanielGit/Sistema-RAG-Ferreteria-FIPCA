"""Generación de reportes XLSX por estadística del Dashboard y ventas."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from io import BytesIO
from typing import Any, Literal

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from app.models import inventario as inventario_model
from app.services import chat_dbisam, estadisticas_ventas

TIPO_XLSX = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)
TipoReporteDashboard = Literal[
    "catalogo",
    "inventario",
    "productos",
    "categorias",
    "actividad",
]
TipoReporteVentas = Literal[
    "resumen",
    "evolucion",
    "mas_vendidos",
    "menos_vendidos",
]


@dataclass(frozen=True)
class ArchivoExcelReporte:
    contenido: bytes
    nombre: str
    filas: int


def _crear_excel(
    nombre: str,
    titulo: str,
    subtitulo: str,
    encabezados: list[str],
    filas: list[list[Any]],
    anchos: list[int],
    formatos: dict[int, str] | None = None,
) -> ArchivoExcelReporte:
    libro = Workbook()
    hoja = libro.active
    hoja.title = "Datos"
    hoja.sheet_view.showGridLines = False
    hoja.merge_cells(
        start_row=1,
        start_column=1,
        end_row=1,
        end_column=len(encabezados),
    )
    hoja["A1"] = titulo
    hoja["A1"].font = Font(bold=True, size=14, color="1B2450")
    hoja.merge_cells(
        start_row=2,
        start_column=1,
        end_row=2,
        end_column=len(encabezados),
    )
    hoja["A2"] = subtitulo
    hoja["A2"].alignment = Alignment(wrap_text=True, vertical="top")
    hoja.row_dimensions[2].height = 30
    hoja.append([None] * len(encabezados))
    hoja.append(encabezados)
    fila_encabezado = 4
    for celda in hoja[fila_encabezado]:
        celda.font = Font(bold=True, color="FFFFFF")
        celda.fill = PatternFill(fill_type="solid", fgColor="1B2450")
        celda.alignment = Alignment(wrap_text=True, vertical="center")
    hoja.row_dimensions[fila_encabezado].height = 30

    for fila in filas:
        hoja.append(fila)
    hoja.freeze_panes = f"A{fila_encabezado + 1}"
    hoja.auto_filter.ref = (
        f"A{fila_encabezado}:"
        f"{hoja.cell(fila_encabezado, len(encabezados)).column_letter}"
        f"{max(fila_encabezado, hoja.max_row)}"
    )
    for indice, ancho in enumerate(anchos, start=1):
        letra = hoja.cell(fila_encabezado, indice).column_letter
        hoja.column_dimensions[letra].width = ancho
    for columna, formato in (formatos or {}).items():
        for fila in range(fila_encabezado + 1, hoja.max_row + 1):
            hoja.cell(fila, columna).number_format = formato
    for fila in hoja.iter_rows():
        for celda in fila:
            if isinstance(celda.value, str):
                celda.data_type = "s"

    salida = BytesIO()
    libro.save(salida)
    return ArchivoExcelReporte(
        contenido=salida.getvalue(),
        nombre=nombre,
        filas=len(filas),
    )


def _fecha_excel(valor: date | datetime | str) -> date:
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    if isinstance(valor, str):
        return date.fromisoformat(valor[:10])
    raise ValueError("El reporte contiene una fecha inválida.")


def generar_excel_dashboard(
    seccion: TipoReporteDashboard,
) -> ArchivoExcelReporte:
    if seccion not in (
        "catalogo",
        "inventario",
        "productos",
        "categorias",
        "actividad",
    ):
        raise ValueError("La sección de reporte del Dashboard no es válida.")

    hoy = datetime.now(chat_dbisam.ZONA_HORARIA_VENTAS).date()
    nombre_archivo = f"reporte-dashboard-{seccion}_{hoy.isoformat()}.xlsx"

    if seccion == "catalogo":
        resumen = inventario_model.obtener_resumen_dashboard(dias=30)
        filas = [
            ["Productos activos", resumen["total_productos_activos"]],
            ["Proveedores registrados", resumen["total_proveedores"]],
            ["Catálogos procesados", resumen["total_catalogos"]],
        ]
        return _crear_excel(
            nombre_archivo,
            "Indicadores del catálogo",
            "Valores del resumen comercial mostrado en el Dashboard.",
            ["Indicador", "Valor"],
            filas,
            [38, 22],
        )

    if seccion == "actividad":
        resumen = inventario_model.obtener_resumen_dashboard(dias=30)
        filas = [
            [_fecha_excel(carga["fecha"]), carga["total"]]
            for carga in resumen["cargas_por_dia"]
        ]
        return _crear_excel(
            nombre_archivo,
            "Actividad de cargas",
            "Cantidad de catálogos procesados por día durante los últimos 30 días.",
            ["Fecha", "Cargas"],
            filas,
            [20, 18],
            {1: "dd/mm/yyyy"},
        )

    reporte = chat_dbisam.obtener_reporte_dashboard()
    resumen_dbisam = reporte["resumen"]
    if seccion == "inventario":
        filas = [
            [
                "Con stock positivo",
                resumen_dbisam["productos_con_existencia_positiva"],
            ],
            ["Agotados", resumen_dbisam["productos_agotados"]],
            [
                "Stock negativo",
                resumen_dbisam["productos_con_existencia_negativa"],
            ],
            [
                "Sin fila de existencia",
                resumen_dbisam["productos_sin_fila_existencia"],
            ],
            ["Depósito", resumen_dbisam["deposito"] or "No identificado"],
            ["Fuente", resumen_dbisam["fuente"]],
            ["Alcance", resumen_dbisam["corte"]],
        ]
        return _crear_excel(
            nombre_archivo,
            "Indicadores del inventario",
            "Valores del resumen de la copia DBISAM mostrado en el Dashboard.",
            ["Indicador", "Valor"],
            filas,
            [38, 54],
        )

    if seccion == "productos":
        productos = sorted(
            (
                producto
                for producto in reporte["productos"]
                if producto["stock"] is not None and producto["stock"] > 0
            ),
            key=lambda producto: (
                -producto["stock"],
                producto["nombre"].casefold(),
                producto["codigo"],
            ),
        )
        total = sum(producto["stock"] for producto in productos)
        filas = [
            [
                indice,
                producto["codigo"],
                producto["nombre"],
                producto["stock"],
                producto["stock"] / total if total else 0,
            ]
            for indice, producto in enumerate(productos, start=1)
        ]
        return _crear_excel(
            nombre_archivo,
            "Productos con mayor existencia",
            "Incluye todas las referencias con unidades positivas; no se limita a las cinco barras visibles.",
            [
                "Posición",
                "Código",
                "Producto",
                "Existencia registrada",
                "Proporción de unidades positivas",
            ],
            filas,
            [14, 22, 48, 24, 34],
            {4: "#,##0.##", 5: "0.0%"},
        )

    if seccion == "categorias":
        categorias = resumen_dbisam["existencias_por_categoria"]
        filas = [
            [
                categoria["nombre"],
                categoria["unidades"],
                categoria["referencias"],
            ]
            for categoria in categorias
        ]
        return _crear_excel(
            nombre_archivo,
            "Existencias por categoría",
            "Incluye todas las categorías con fila de existencia, no solo las mostradas en la gráfica.",
            ["Categoría", "Unidades registradas", "Referencias con existencia"],
            filas,
            [42, 26, 30],
            {2: "#,##0.##"},
        )


def generar_excel_estadisticas(
    desde: date,
    hasta: date,
    seccion: TipoReporteVentas,
) -> ArchivoExcelReporte:
    if seccion not in (
        "resumen",
        "evolucion",
        "mas_vendidos",
        "menos_vendidos",
    ):
        raise ValueError("La sección de estadísticas de ventas no es válida.")

    datos = estadisticas_ventas.obtener_estadisticas(desde, hasta)
    nombre_archivo = (
        f"reporte-ventas-{seccion}_{desde.isoformat()}_{hasta.isoformat()}.xlsx"
    )
    subtitulo_periodo = (
        f"Período inclusivo: {datos['desde'].isoformat()} a "
        f"{datos['hasta'].isoformat()}."
    )

    if seccion == "resumen":
        resumen = datos["resumen"]
        filas = [
            ["Desde", datos["desde"], "Período consultado"],
            ["Hasta", datos["hasta"], "Período consultado"],
            ["Agrupación", datos["agrupacion"], "Según duración del período"],
            ["Total neto registrado", resumen["total_neto"], "No equivale a dinero cobrado"],
            ["Ventas válidas", resumen["ventas_validas"], "Operaciones vigentes con detalle"],
            ["Unidades netas", resumen["unidades_netas"], "Suma de cantidades de líneas válidas"],
            ["Promedio neto por venta", resumen["promedio_neto"], "Total neto / ventas válidas"],
            [
                "Productos sin unidades netas positivas",
                resumen["productos_sin_ventas"],
                "Incluye referencias con cero o menos unidades",
            ],
            ["Fuente", datos["fuente"], "Copia de solo lectura"],
            ["Nota", datos["nota"], "Alcance de los datos"],
        ]
        return _crear_excel(
            nombre_archivo,
            "Resumen de ventas",
            subtitulo_periodo,
            ["Indicador", "Valor", "Descripción"],
            filas,
            [42, 42, 54],
        )

    if seccion == "evolucion":
        filas = [
            [
                _fecha_excel(punto["periodo"]),
                punto["total_neto"],
                punto["unidades_netas"],
            ]
            for punto in datos["tendencia"]
        ]
        return _crear_excel(
            nombre_archivo,
            "Evolución de ventas",
            f"{subtitulo_periodo} Agrupación: {datos['agrupacion']}.",
            ["Período", "Total neto registrado", "Unidades netas"],
            filas,
            [22, 28, 24],
            {1: "dd/mm/yyyy", 2: "#,##0.00", 3: "#,##0.##"},
        )

    productos = datos[seccion]
    nombre_hoja = (
        "Cinco más vendidos"
        if seccion == "mas_vendidos"
        else "Cinco menos vendidos"
    )
    filas = [
        [
            indice,
            producto["codigo"],
            producto["nombre"],
            producto["unidades_netas"],
        ]
        for indice, producto in enumerate(productos, start=1)
    ]
    return _crear_excel(
        nombre_archivo,
        nombre_hoja,
        subtitulo_periodo,
        ["Posición", "Código", "Producto", "Unidades netas"],
        filas,
        [14, 22, 48, 22],
        {4: "#,##0.##"},
    )


def generar_excel_reposicion(
    id_notificacion: int,
    detalle: dict[str, Any],
    productos: list[dict[str, Any]],
) -> ArchivoExcelReporte:
    deposito = detalle.get("deposito") or {}
    descripcion_deposito = deposito.get("descripcion") or "Depósito"
    desde = str(detalle["desde"])
    hasta = str(detalle["hasta"])
    dias_cobertura = int(detalle["dias_cobertura"])
    nota_recalculo = (
        " Aviso anterior: las existencias se recalcularon al descargar."
        if detalle.get("exportacion_recalculada")
        else ""
    )
    filas = []
    for producto in productos:
        estado = (
            "Existencia negativa"
            if producto["urgente"]
            else "Sin existencias"
            if float(producto["existencia_actual"]) <= 0
            else "Bajo cobertura"
        )
        filas.append(
            [
                str(producto["codigo"]),
                str(producto["nombre"]),
                producto["existencia_actual"],
                producto["unidades_vendidas"],
                producto["promedio_diario"],
                producto["objetivo_cobertura"],
                producto["cantidad_sugerida"],
                estado,
            ]
        )

    return _crear_excel(
        f"sugerencias-reposicion-{id_notificacion}.xlsx",
        "Sugerencias de reposición",
        (
            f"Período: {desde} a {hasta}. "
            f"Depósito: {descripcion_deposito}. "
            f"Cobertura: {dias_cobertura} días. "
            f"Productos incluidos: {len(filas)}.{nota_recalculo}"
        ),
        [
            "Código",
            "Producto",
            "Existencia actual",
            "Unidades vendidas",
            "Promedio diario",
            "Objetivo de cobertura",
            "Cantidad sugerida",
            "Estado",
        ],
        filas,
        [20, 42, 20, 20, 18, 24, 20, 22],
        {
            3: "#,##0.##",
            4: "#,##0.##",
            5: "#,##0.####",
            6: "#,##0.##",
            7: "#,##0.##",
        },
    )
