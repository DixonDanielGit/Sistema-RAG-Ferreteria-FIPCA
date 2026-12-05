"""Exportaciones XLSX de consultas respondidas en el chat."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from io import BytesIO
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.worksheet import Worksheet

from app.services import chat_dbisam, chat_estadisticas, estadisticas_ventas

TIPO_XLSX = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)


@dataclass(frozen=True)
class ArchivoExcelChat:
    contenido: bytes
    nombre: str
    desde: date | None
    hasta: date | None
    filas: int
    intencion: str = ""


def _estilizar_encabezado(hoja: Worksheet, fila: int) -> None:
    for celda in hoja[fila]:
        if celda.value is not None:
            celda.font = Font(bold=True, color="FFFFFF")
            celda.fill = PatternFill(fill_type="solid", fgColor="1B2450")


def _proteger_texto(hoja: Worksheet) -> None:
    for fila in hoja.iter_rows():
        for celda in fila:
            if isinstance(celda.value, str):
                celda.data_type = "s"


def _guardar_libro(
    libro: Workbook,
    nombre: str,
    *,
    filas: int,
    intencion: str,
    desde: date | None = None,
    hasta: date | None = None,
) -> ArchivoExcelChat:
    for hoja in libro.worksheets:
        _proteger_texto(hoja)
    salida = BytesIO()
    libro.save(salida)
    return ArchivoExcelChat(
        contenido=salida.getvalue(),
        nombre=nombre,
        desde=desde,
        hasta=hasta,
        filas=filas,
        intencion=intencion,
    )


def _generar_excel_catalogo() -> ArchivoExcelChat:
    resultado = chat_dbisam.obtener_catalogo_actual()
    productos = resultado["productos"]
    libro = Workbook()
    hoja = libro.active
    hoja.title = "Catálogo"
    hoja.append(["Catálogo completo", f"{len(productos)} productos"])
    hoja.append(
        [
            "Existencias",
            "Una fila faltante en SinvDep no se interpreta como cero.",
        ]
    )
    hoja.append([])
    hoja.append(
        [
            "Código",
            "Producto",
            "Marca",
            "Existencia registrada",
            "Registro en SinvDep",
            "Categoría",
        ]
    )
    fila_encabezado = hoja.max_row
    for producto in productos:
        existencia = producto["stock"]
        hoja.append(
            [
                producto["codigo"],
                producto["nombre"],
                producto["marca"],
                existencia,
                "Registrada" if existencia is not None else "Sin fila",
                producto.get("categoria", ""),
            ]
        )

    _estilizar_encabezado(hoja, fila_encabezado)
    for indice in range(fila_encabezado + 1, hoja.max_row + 1):
        hoja.cell(indice, 4).number_format = "0.##"
    hoja.freeze_panes = f"A{fila_encabezado + 1}"
    hoja.auto_filter.ref = (
        f"A{fila_encabezado}:F{max(fila_encabezado, hoja.max_row)}"
    )
    for columna, ancho in {
        "A": 22,
        "B": 48,
        "C": 30,
        "D": 24,
        "E": 22,
        "F": 30,
    }.items():
        hoja.column_dimensions[columna].width = ancho

    fecha = datetime.now(chat_dbisam.ZONA_HORARIA_VENTAS).date().isoformat()
    return _guardar_libro(
        libro,
        f"catalogo-inventario_{fecha}.xlsx",
        filas=len(productos),
        intencion="listar_productos",
    )


def _generar_excel_catalogo_filtrado(pregunta: str) -> ArchivoExcelChat:
    productos_catalogo = chat_dbisam._cargar_datos()["productos"]
    deteccion = chat_dbisam.detectar(pregunta, productos_catalogo)
    if deteccion is None:
        raise ValueError("No se pudo resolver el filtro del catálogo.")
    productos = chat_dbisam.obtener_productos_catalogo_filtrados(deteccion)
    libro = Workbook()
    hoja = libro.active
    hoja.title = "Catálogo filtrado"
    hoja.append(["Productos filtrados", f"{len(productos)} productos"])
    hoja.append(["Fuente", "Copia DBISAM; existencias actuales de SinvDep"])
    hoja.append([])
    hoja.append(
        [
            "Código",
            "Producto",
            "Categoría",
            "Marca",
            "Existencia registrada",
            "Registro en SinvDep",
        ]
    )
    fila_encabezado = hoja.max_row
    for producto in productos:
        existencia = producto["stock"]
        hoja.append(
            [
                producto["codigo"],
                producto["nombre"],
                producto.get("categoria", ""),
                producto["marca"],
                existencia,
                "Registrada" if existencia is not None else "Sin fila",
            ]
        )
    _estilizar_encabezado(hoja, fila_encabezado)
    for indice in range(fila_encabezado + 1, hoja.max_row + 1):
        hoja.cell(indice, 5).number_format = "0.##"
    hoja.freeze_panes = f"A{fila_encabezado + 1}"
    hoja.auto_filter.ref = (
        f"A{fila_encabezado}:F{max(fila_encabezado, hoja.max_row)}"
    )
    for columna, ancho in {
        "A": 22,
        "B": 48,
        "C": 30,
        "D": 30,
        "E": 24,
        "F": 22,
    }.items():
        hoja.column_dimensions[columna].width = ancho
    fecha = datetime.now(chat_dbisam.ZONA_HORARIA_VENTAS).date().isoformat()
    return _guardar_libro(
        libro,
        f"catalogo-filtrado_{deteccion.clave}_{fecha}.xlsx",
        filas=len(productos),
        intencion=deteccion.clave,
    )


def _generar_excel_ranking_existencias(
    pregunta: str, intencion: str
) -> ArchivoExcelChat:
    productos_catalogo = chat_dbisam._cargar_datos()["productos"]
    deteccion = chat_dbisam.detectar(pregunta, productos_catalogo)
    if deteccion is None or deteccion.clave != intencion:
        raise ValueError("No se pudo resolver el ranking de existencias.")

    limite = deteccion.limite if deteccion.limite is not None else 1
    if not 1 <= limite <= 100:
        raise ValueError("Los listados de existencias admiten un límite entre 1 y 100.")

    es_menor = intencion == "producto_menos_stock"
    productos = sorted(
        (
            producto
            for producto in productos_catalogo
            if producto["stock"] is not None
        ),
        key=lambda producto: (
            producto["stock"] if es_menor else -producto["stock"],
            producto["nombre"].casefold(),
            producto["codigo"],
        ),
    )[:limite]
    if not productos:
        raise ValueError("No hay existencias registradas para exportar.")

    libro = Workbook()
    hoja = libro.active
    hoja.title = "Menos existencias" if es_menor else "Más existencias"
    hoja.append(
        [
            "Posición",
            "Código",
            "Producto",
            "Marca",
            "Categoría",
            "Cantidad (unidades)",
        ]
    )
    for posicion, producto in enumerate(productos, start=1):
        hoja.append(
            [
                posicion,
                producto["codigo"],
                producto["nombre"],
                producto["marca"],
                producto.get("categoria", ""),
                producto["stock"],
            ]
        )

    _estilizar_encabezado(hoja, 1)
    for fila in range(2, hoja.max_row + 1):
        hoja.cell(fila, 6).number_format = "0.##########"
    hoja.freeze_panes = "A2"
    hoja.auto_filter.ref = f"A1:F{hoja.max_row}"
    for columna, ancho in {
        "A": 12,
        "B": 22,
        "C": 48,
        "D": 28,
        "E": 30,
        "F": 24,
    }.items():
        hoja.column_dimensions[columna].width = ancho

    fecha = datetime.now(chat_dbisam.ZONA_HORARIA_VENTAS).date().isoformat()
    tipo = "menor" if es_menor else "mayor"
    return _guardar_libro(
        libro,
        f"ranking-{tipo}-existencia_{fecha}.xlsx",
        filas=len(productos),
        intencion=intencion,
    )


def _generar_excel_productos_vendidos_stock_bajo(
    pregunta: str,
) -> ArchivoExcelChat:
    deteccion = chat_dbisam.detectar(pregunta, [])
    if (
        deteccion is None
        or deteccion.clave != chat_dbisam.INTENT_EXPORTACION_VENTAS_STOCK_BAJO
        or deteccion.stock_minimo is None
        or deteccion.stock_maximo is None
    ):
        raise ValueError("No se pudo resolver el rango de existencia del reporte.")
    resultado = (
        chat_dbisam.obtener_productos_vendidos_stock_bajo_semana_anterior(
            stock_minimo=deteccion.stock_minimo,
            stock_maximo=deteccion.stock_maximo,
        )
    )
    libro = Workbook()
    hoja = libro.active
    hoja.title = "Ventas y stock bajo"
    hoja.append(
        [
            "Período de ventas",
            f"{resultado['desde'].isoformat()} a {resultado['hasta'].isoformat()}",
        ]
    )
    hoja.append(["Inventario", "Existencias actuales de la copia DBISAM"])
    hoja.append([])
    hoja.append(
        [
            "Código",
            "Producto",
            (
                "Existencia actual "
                f"({resultado['stock_minimo']:g}–{resultado['stock_maximo']:g})"
            ),
            "Unidades netas vendidas",
        ]
    )
    fila_encabezado = hoja.max_row
    for producto in resultado["productos"]:
        hoja.append(
            [
                producto["codigo"],
                producto["nombre"],
                producto["existencia_actual"],
                producto["unidades_netas_vendidas"],
            ]
        )

    _estilizar_encabezado(hoja, fila_encabezado)
    for indice in range(fila_encabezado + 1, hoja.max_row + 1):
        hoja.cell(indice, 3).number_format = "0.##"
        hoja.cell(indice, 4).number_format = "0.##"
    hoja.freeze_panes = f"A{fila_encabezado + 1}"
    hoja.auto_filter.ref = (
        f"A{fila_encabezado}:D{max(fila_encabezado, hoja.max_row)}"
    )
    for columna, ancho in {"A": 18, "B": 42, "C": 24, "D": 28}.items():
        hoja.column_dimensions[columna].width = ancho

    return _guardar_libro(
        libro,
        (
            "productos-vendidos-stock-bajo_"
            f"{resultado['desde'].isoformat()}_"
            f"{resultado['hasta'].isoformat()}.xlsx"
        ),
        filas=len(resultado["productos"]),
        intencion=chat_dbisam.INTENT_EXPORTACION_VENTAS_STOCK_BAJO,
        desde=resultado["desde"],
        hasta=resultado["hasta"],
    )


def _generar_excel_productos_vendidos_periodo(
    pregunta: str,
) -> ArchivoExcelChat:
    productos_catalogo = chat_dbisam._cargar_datos()["productos"]
    deteccion = chat_dbisam.detectar(pregunta, productos_catalogo)
    if deteccion is None:
        raise ValueError("No se pudo resolver la consulta de ventas.")
    resultado = chat_dbisam.obtener_productos_vendidos_periodo(
        deteccion, pregunta
    )
    libro = Workbook()
    hoja = libro.active
    hoja.title = "Productos vendidos"
    hoja.append(
        [
            "Período de ventas",
            f"{resultado['desde'].isoformat()} a {resultado['hasta'].isoformat()}",
        ]
    )
    hoja.append(["Fuente", "Ventas DBISAM; fecha FDI_FECHAOPERACION"])
    hoja.append(["Existencias", "Copia actual de SinvDep; no es histórica"])
    hoja.append([])
    hoja.append(
        [
            "Código",
            "Producto",
            "Categoría",
            "Marca",
            "Unidades netas vendidas",
            "Existencia actual",
            "Registro en SinvDep",
        ]
    )
    fila_encabezado = hoja.max_row
    for producto in resultado["productos"]:
        existencia = producto["existencia_actual"]
        hoja.append(
            [
                producto["codigo"],
                producto["nombre"],
                producto.get("categoria", ""),
                producto["marca"],
                producto["unidades_netas_vendidas"],
                existencia,
                "Registrada" if existencia is not None else "Sin fila",
            ]
        )
    _estilizar_encabezado(hoja, fila_encabezado)
    for indice in range(fila_encabezado + 1, hoja.max_row + 1):
        hoja.cell(indice, 5).number_format = "0.##"
        hoja.cell(indice, 6).number_format = "0.##"
    hoja.freeze_panes = f"A{fila_encabezado + 1}"
    hoja.auto_filter.ref = (
        f"A{fila_encabezado}:G{max(fila_encabezado, hoja.max_row)}"
    )
    for columna, ancho in {
        "A": 22,
        "B": 44,
        "C": 30,
        "D": 30,
        "E": 25,
        "F": 22,
        "G": 22,
    }.items():
        hoja.column_dimensions[columna].width = ancho
    return _guardar_libro(
        libro,
        (
            f"productos-vendidos_{resultado['desde'].isoformat()}_"
            f"{resultado['hasta'].isoformat()}.xlsx"
        ),
        filas=len(resultado["productos"]),
        intencion=deteccion.clave,
        desde=resultado["desde"],
        hasta=resultado["hasta"],
    )


def _generar_excel_ventas_administrativa(pregunta: str) -> ArchivoExcelChat:
    rango = chat_dbisam.obtener_rango_ventas_administrativas(pregunta)
    if rango is None:
        raise ValueError(
            "La consulta no contiene un período de ventas administrativo válido."
        )
    desde, hasta, periodo = rango
    lineas = estadisticas_ventas.obtener_ventas_detalladas_periodo(
        desde, hasta
    )
    libro = Workbook()
    hoja = libro.active
    hoja.title = (
        "Ventas de ayer"
        if desde == hasta and periodo == "ayer"
        else "Ventas del período"
    )
    hoja.append(
        [
            "Código",
            "Nombre",
            "Cantidad vendida",
            "Cantidad actual",
            "Precio de Venta",
            "Precio Final",
            "Porcentaje de descuento",
        ]
    )
    for linea in lineas:
        hoja.append(
            [
                linea["codigo"],
                linea["nombre"],
                linea["cantidad_vendida"],
                (
                    linea["cantidad_actual"]
                    if linea["cantidad_actual"] is not None
                    else "Sin registro"
                ),
                (
                    linea["precio_venta"]
                    if linea["precio_venta"] is not None
                    else "N/A"
                ),
                linea["precio_final"],
                (
                    linea["porcentaje_descuento"]
                    if linea["porcentaje_descuento"] is not None
                    else "N/A"
                ),
            ]
        )
    _estilizar_encabezado(hoja, 1)
    for indice in range(2, hoja.max_row + 1):
        hoja.cell(indice, 3).number_format = "0.##"
        hoja.cell(indice, 4).number_format = "0.##"
        hoja.cell(indice, 5).number_format = "#,##0.00;[Red]-#,##0.00"
        hoja.cell(indice, 6).number_format = "#,##0.00;[Red]-#,##0.00"
        if isinstance(hoja.cell(indice, 7).value, (int, float)):
            hoja.cell(indice, 7).number_format = "0.00%"
    hoja.freeze_panes = "A2"
    hoja.auto_filter.ref = f"A1:G{max(1, hoja.max_row)}"
    for columna, ancho in {
        "A": 22,
        "B": 42,
        "C": 20,
        "D": 18,
        "E": 20,
        "F": 20,
        "G": 26,
    }.items():
        hoja.column_dimensions[columna].width = ancho
    sufijo = (
        desde.isoformat()
        if desde == hasta
        else f"{desde.isoformat()}_{hasta.isoformat()}"
    )
    intencion = (
        chat_dbisam.INTENT_EXPORTACION_ADMIN_VENTAS_AYER
        if chat_dbisam.es_pregunta_administrativa(pregunta)
        else chat_dbisam.INTENT_EXPORTACION_ADMIN_VENTAS_PERIODO
    )
    return _guardar_libro(
        libro,
        f"ventas-administrativas_{sufijo}.xlsx",
        filas=len(lineas),
        intencion=intencion,
        desde=desde,
        hasta=hasta,
    )


def _generar_excel_informe(informe: dict[str, Any]) -> ArchivoExcelChat:
    libro = Workbook()
    resumen = libro.active
    resumen.title = "Resumen"
    resumen.append(["Reporte", informe["titulo"]])
    resumen.append(["Consulta", informe["pregunta"]])
    resumen.append(["Descripción", informe["descripcion"]])
    resumen.append(["Lectura", informe["lectura"]])
    resumen.append(["Fuente", informe["fuente"]])
    resumen.append(["Corte", informe["corte"]])
    resumen.append([])
    resumen.append(["Indicador", "Valor", "Descripción"])
    for indicador in informe["indicadores"]:
        resumen.append(
            [
                indicador["etiqueta"],
                indicador["valor"],
                indicador["descripcion"],
            ]
        )
    _estilizar_encabezado(resumen, 8)
    resumen.freeze_panes = "A9"
    resumen.auto_filter.ref = f"A8:C{max(8, resumen.max_row)}"
    for columna, ancho in {"A": 32, "B": 52, "C": 72}.items():
        resumen.column_dimensions[columna].width = ancho

    detalle = libro.create_sheet("Detalle")
    detalle.append([informe["detalle_titulo"]])
    detalle.append(["Nombre", "Valor", "Descripción"])
    for elemento in informe["detalles"]:
        detalle.append(
            [
                elemento["nombre"],
                elemento["valor"],
                elemento["descripcion"],
            ]
        )
    _estilizar_encabezado(detalle, 2)
    detalle.freeze_panes = "A3"
    detalle.auto_filter.ref = f"A2:C{max(2, detalle.max_row)}"
    for columna, ancho in {"A": 42, "B": 32, "C": 72}.items():
        detalle.column_dimensions[columna].width = ancho

    grafico = informe.get("grafico")
    valores_grafico = grafico.get("valores", []) if grafico else []
    if valores_grafico:
        datos = libro.create_sheet("Datos")
        datos.append([grafico["titulo"]])
        datos.append([grafico["descripcion"]])
        datos.append([])
        datos.append(
            ["Etiqueta", "Valor", "Valor secundario", "Acumulado"]
        )
        for punto in valores_grafico:
            datos.append(
                [
                    punto["etiqueta"],
                    punto["valor"],
                    punto.get("valor_secundario"),
                    punto.get("acumulado"),
                ]
            )
        _estilizar_encabezado(datos, 4)
        datos.freeze_panes = "A5"
        datos.auto_filter.ref = f"A4:D{max(4, datos.max_row)}"
        for columna, ancho in {"A": 42, "B": 20, "C": 24, "D": 18}.items():
            datos.column_dimensions[columna].width = ancho
        for fila in range(5, datos.max_row + 1):
            datos.cell(fila, 2).number_format = "0.##"
            datos.cell(fila, 3).number_format = "0.##"
            datos.cell(fila, 4).number_format = "0.0%"

    filas = max(len(informe["detalles"]), len(valores_grafico))
    fecha = datetime.now(chat_dbisam.ZONA_HORARIA_VENTAS).date().isoformat()
    return _guardar_libro(
        libro,
        f"reporte-chat-{informe['intencion']}-{fecha}.xlsx",
        filas=filas,
        intencion=informe["intencion"],
    )


def generar_excel(
    pregunta: str,
    *,
    modo_administrativo: bool = False,
) -> ArchivoExcelChat:
    if modo_administrativo:
        return _generar_excel_ventas_administrativa(pregunta)
    intencion = chat_dbisam.intencion_exportacion_excel(pregunta)
    if intencion is None:
        raise ValueError("La consulta no tiene una exportación Excel disponible.")
    if intencion == chat_dbisam.INTENT_EXPORTACION_ADMIN_VENTAS_AYER:
        return _generar_excel_ventas_administrativa(pregunta)
    if intencion == "listar_productos":
        return _generar_excel_catalogo()
    if intencion == chat_dbisam.INTENT_EXPORTACION_VENTAS_STOCK_BAJO:
        return _generar_excel_productos_vendidos_stock_bajo(pregunta)
    if intencion in chat_dbisam.INTENTS_EXPORTACION_CATALOGO_FILTRADO:
        return _generar_excel_catalogo_filtrado(pregunta)
    if intencion in {"producto_mas_stock", "producto_menos_stock"}:
        return _generar_excel_ranking_existencias(pregunta, intencion)
    if intencion in chat_dbisam.INTENTS_EXPORTACION_VENTAS_LISTA:
        return _generar_excel_productos_vendidos_periodo(pregunta)
    informe = chat_estadisticas.generar_estadisticas(pregunta)
    return _generar_excel_informe(informe)
