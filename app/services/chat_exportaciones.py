"""Exportaciones XLSX de consultas respondidas en el chat."""

from __future__ import annotations

import math
import zipfile
from dataclasses import dataclass
from datetime import date, datetime
from io import BytesIO
from typing import Any
from xml.etree import ElementTree as ET

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.worksheet import Worksheet

from app.services import (
    chat_dbisam,
    chat_estadisticas,
    estadisticas_ventas,
)

TIPO_XLSX = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)
_NS_OOXML = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_NS_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
COLUMNAS_DETALLE_ADMIN = (
    "Fecha de venta",
    "Codigo",
    "Nombre",
    "Cantidad vendida",
    "Precio por unidad ($)",
    "Precio total ($)",
    "Conversion Paralelo",
    "Conversion de $ a BCV",
    "Descuento (%)",
    "Precio base",
)
DESCRIPCION_ANALISIS_ADMIN = (
    "Cada fila es una línea de venta vigente. «Precio por unidad ($)» es el "
    "precio final cobrado por unidad y «Precio total ($)» multiplica la "
    "cantidad vendida por ese precio. «Conversion Paralelo» lleva el precio "
    "unitario a Bs con la tasa Paralelo y «Conversion de $ a BCV» lo convierte "
    "a dólares con la tasa BCV; «Brecha cambiaria» muestra la diferencia "
    "porcentual entre ambas tasas. «Descuento (%)» compara el Precio base "
    "actual con el precio vendido: si es bajo (cercano a 0 % o negativo), "
    "gana la ferretería porque conserva o mejora su margen; si es alto "
    "(especialmente sobre 20 %), gana el cliente al pagar menos y la "
    "ferretería cede margen. Los importes y porcentajes muestran hasta tres "
    "decimales; las fórmulas conservan su precisión completa."
)
FORMATO_PRECISION_CALCULO = "#,##0.###"
FORMATO_PORCENTAJE_PRECISION = "0.###%"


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


def _proteger_columnas(
    hoja: Worksheet, columnas: tuple[int, ...]
) -> None:
    """Marca como texto solo las columnas con datos no confiables."""
    for fila in hoja.iter_rows():
        for celda in fila:
            if celda.column in columnas and isinstance(celda.value, str):
                celda.data_type = "s"


def _inyectar_valores_formulas(
    contenido_xlsx: bytes,
    valores_formula: dict[str, float],
) -> bytes:
    """Escribe el valor cacheado (<v>) junto a cada fórmula (<f>) del XLSX."""
    if not valores_formula:
        return contenido_xlsx
    ET.register_namespace("", _NS_OOXML)
    ET.register_namespace("r", _NS_REL)
    entrada = BytesIO(contenido_xlsx)
    salida = BytesIO()
    etiqueta_celda = f"{{{_NS_OOXML}}}c"
    etiqueta_valor = f"{{{_NS_OOXML}}}v"
    with (
        zipfile.ZipFile(entrada, "r") as zin,
        zipfile.ZipFile(salida, "w", zipfile.ZIP_DEFLATED) as zout,
    ):
        for item in zin.infolist():
            datos = zin.read(item.filename)
            if item.filename == "xl/worksheets/sheet1.xml":
                raiz = ET.fromstring(datos)
                for celda in raiz.iter(etiqueta_celda):
                    referencia = celda.attrib.get("r")
                    if referencia not in valores_formula:
                        continue
                    valor = float(valores_formula[referencia])
                    if not math.isfinite(valor):
                        continue
                    nodo_valor = celda.find(etiqueta_valor)
                    if nodo_valor is None:
                        nodo_valor = ET.SubElement(celda, etiqueta_valor)
                    nodo_valor.text = repr(valor)
                datos = ET.tostring(
                    raiz, encoding="utf-8", xml_declaration=True
                )
            zout.writestr(item, datos)
    return salida.getvalue()


def _guardar_libro(
    libro: Workbook,
    nombre: str,
    *,
    filas: int,
    intencion: str,
    desde: date | None = None,
    hasta: date | None = None,
    proteger_texto: bool = True,
    valores_formula: dict[str, float] | None = None,
) -> ArchivoExcelChat:
    if proteger_texto:
        for hoja in libro.worksheets:
            _proteger_texto(hoja)
    salida = BytesIO()
    libro.save(salida)
    contenido = _inyectar_valores_formulas(
        salida.getvalue(),
        valores_formula or {},
    )
    return ArchivoExcelChat(
        contenido=contenido,
        nombre=nombre,
        desde=desde,
        hasta=hasta,
        filas=filas,
        intencion=intencion,
    )


def _generar_excel_catalogo() -> ArchivoExcelChat:
    resultado = chat_dbisam.obtener_catalogo_actual()
    productos = resultado["productos"]
    if not productos:
        raise ValueError("No hay productos en el catálogo para exportar.")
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
    if not productos:
        raise ValueError("No hay productos que coincidan con el filtro.")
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
    if not resultado["productos"]:
        raise ValueError("No hay productos con ventas y stock en el rango.")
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
    if not resultado["productos"]:
        raise ValueError("No hay productos vendidos para exportar.")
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


def _es_numero(valor: Any) -> bool:
    return (
        isinstance(valor, (int, float))
        and not isinstance(valor, bool)
        and math.isfinite(float(valor))
    )


def _escribir_formulas_venta(
    hoja: Worksheet,
    fila: int,
    referencia_paralelo: str,
    referencia_bcv: str,
    *,
    tasa_paralelo: float,
    tasa_bcv: float,
    valores_formula: dict[str, float],
) -> None:
    """Completa la fila con total, conversiones y descuento comercial."""
    cantidad = hoja[f"D{fila}"].value
    precio = hoja[f"E{fila}"].value
    lista = hoja[f"J{fila}"].value

    hoja[f"F{fila}"] = f"=D{fila}*E{fila}"
    hoja[f"G{fila}"] = f"=PRODUCT(E{fila},{referencia_paralelo})"
    hoja[f"H{fila}"] = f"=G{fila}/{referencia_bcv}"
    if _es_numero(cantidad) and _es_numero(precio):
        valores_formula[f"F{fila}"] = float(cantidad) * float(precio)
    if _es_numero(precio):
        conversion_paralelo = float(precio) * tasa_paralelo
        valores_formula[f"G{fila}"] = conversion_paralelo
        if tasa_bcv > 0:
            valores_formula[f"H{fila}"] = conversion_paralelo / tasa_bcv
    if (
        _es_numero(precio)
        and precio >= 0
        and _es_numero(lista)
        and lista > 0
    ):
        hoja[f"I{fila}"] = f"=(J{fila}-E{fila})/J{fila}"
        valores_formula[f"I{fila}"] = (
            float(lista) - float(precio)
        ) / float(lista)
    else:
        hoja[f"I{fila}"] = 0


def _generar_excel_ventas_administrativa(pregunta: str) -> ArchivoExcelChat:
    resultado_cambiario = chat_dbisam.analizar_operacion_cambiaria(pregunta)
    if resultado_cambiario is not None:
        libro = Workbook()
        hoja = libro.active
        hoja.title = "Auditoría cambiaria"
        hoja.append(list(chat_dbisam.auditoria_cambiaria.COLUMNAS_AUDITORIA))
        datos = resultado_cambiario.a_dict()
        hoja.append(
            [
                datos["monto_sistema_usd"],
                (
                    datos["tasa_bcv"]
                    if datos["tasa_bcv"] is not None
                    else "No aplica"
                ),
                datos["total_bs_factura"],
                (
                    "Bolívares"
                    if resultado_cambiario.tipo_pago == "bs"
                    else "Efectivo USD"
                ),
                (
                    datos["total_bs"]
                    if datos["total_bs"] is not None
                    else "No aplica"
                ),
                (
                    datos["tasa_paralelo"]
                    if datos["tasa_paralelo"] is not None
                    else "No aplica"
                ),
                datos["valor_real_recibido"],
                datos["variacion_conversion_porcentaje"] / 100,
                datos["descuento_comercial_porcentaje"] / 100,
                datos["descuento_total"],
                datos["veredicto"],
            ]
        )
        _estilizar_encabezado(hoja, 1)
        for columna in (1, 3, 7):
            hoja.cell(2, columna).number_format = '#,##0.00;[Red]-#,##0.00'
        hoja.cell(2, 2).number_format = '#,##0.###;[Red]-#,##0.###'
        if resultado_cambiario.total_bs is not None:
            hoja.cell(2, 5).number_format = '#,##0.00;[Red]-#,##0.00'
        if resultado_cambiario.tasa_paralelo is not None:
            hoja.cell(2, 6).number_format = '#,##0.00;[Red]-#,##0.00'
        for columna in (8, 9, 10):
            hoja.cell(2, columna).number_format = (
                "+0.00%;[Red]-0.00%;0.00%"
                if columna == 8
                else "0.00%;[Red]-0.00%"
            )
        hoja.freeze_panes = "A2"
        hoja.auto_filter.ref = "A1:K2"
        for columna, ancho in {
            "A": 22,
            "B": 16,
            "C": 21,
            "D": 19,
            "E": 18,
            "F": 18,
            "G": 28,
            "H": 24,
            "I": 23,
            "J": 21,
            "K": 54,
        }.items():
            hoja.column_dimensions[columna].width = ancho
        return _guardar_libro(
            libro,
            "auditoria-cambiaria.xlsx",
            filas=1,
            intencion=chat_dbisam.INTENT_AUDITORIA_CAMBIARIA,
        )

    rango = chat_dbisam.obtener_rango_ventas_administrativas(pregunta)
    if rango is None:
        raise ValueError(
            "La consulta no contiene un período de ventas administrativo válido."
        )
    desde, hasta, _periodo = rango
    lineas = estadisticas_ventas.obtener_ventas_detalladas_periodo(
        desde, hasta
    )
    if not lineas:
        raise ValueError("No hay ventas en el período para exportar.")
    tasa_bcv = chat_dbisam.auditoria_cambiaria.obtener_tasa_bcv()
    tasa_paralelo = chat_dbisam.auditoria_cambiaria.obtener_tasa_paralelo(
        chat_dbisam.RUTA_DBISAM
    )
    libro = Workbook()
    hoja = libro.active
    hoja.title = "Detalle de ventas"
    fila_encabezado = 7
    hoja["A1"] = "Detalle de ventas administrativas"
    hoja.merge_cells("A1:J1")
    hoja["A1"].font = Font(bold=True, size=14)
    hoja["A2"] = "Período consultado:"
    hoja["A2"].font = Font(bold=True)
    hoja["B2"] = (
        desde.strftime("%d/%m/%Y")
        if desde == hasta
        else f"{desde.strftime('%d/%m/%Y')} a {hasta.strftime('%d/%m/%Y')}"
    )
    valor_bcv = float(tasa_bcv)
    valor_paralelo = float(tasa_paralelo)
    valores_formula: dict[str, float] = {
        "F3": valor_paralelo / valor_bcv - 1,
    }
    hoja["A3"] = "BCV:"
    hoja["B3"] = valor_bcv
    hoja["C3"] = "Paralelo:"
    hoja["D3"] = valor_paralelo
    hoja["E3"] = "Brecha cambiaria:"
    hoja["F3"] = "=(D3/B3-1)"
    for celda in ("A3", "C3", "E3"):
        hoja[celda].font = Font(bold=True)
    for celda in ("B3", "D3"):
        hoja[celda].number_format = FORMATO_PRECISION_CALCULO
    hoja["F3"].number_format = FORMATO_PORCENTAJE_PRECISION
    hoja["A4"] = "Cómo analizar este Excel"
    hoja["A4"].font = Font(bold=True)
    hoja.merge_cells("A4:J4")
    hoja["A5"] = DESCRIPCION_ANALISIS_ADMIN
    hoja.merge_cells("A5:J5")
    hoja["A5"].alignment = Alignment(wrap_text=True, vertical="top")
    hoja.row_dimensions[5].height = 85
    for columna, titulo in enumerate(COLUMNAS_DETALLE_ADMIN, start=1):
        hoja.cell(fila_encabezado, columna, titulo)
    fila = fila_encabezado + 1
    for linea in lineas:
        precio_lista = linea["precio_venta"]
        lista_valida = _es_numero(precio_lista) and precio_lista > 0
        valores = [
            linea.get("fecha_venta"),
            linea["codigo"],
            linea["nombre"],
            linea["cantidad_vendida"],
            linea["precio_final"],
            None,
            None,
            None,
            None,
            (precio_lista if lista_valida else "No se encontró registro"),
        ]
        for columna, valor in enumerate(valores, start=1):
            hoja.cell(fila, columna, valor)
        _escribir_formulas_venta(
            hoja,
            fila,
            "$D$3",
            "$B$3",
            tasa_paralelo=valor_paralelo,
            tasa_bcv=valor_bcv,
            valores_formula=valores_formula,
        )
        fila += 1

    _proteger_columnas(hoja, (2, 3, 10))
    _estilizar_encabezado(hoja, fila_encabezado)
    hoja.freeze_panes = f"A{fila_encabezado + 1}"
    hoja.auto_filter.ref = (
        f"A{fila_encabezado}:J{max(fila_encabezado, fila - 1)}"
    )
    for indice in range(fila_encabezado + 1, fila):
        if isinstance(hoja.cell(indice, 1).value, date):
            hoja.cell(indice, 1).number_format = "dd/mm/yyyy"
        hoja.cell(indice, 4).number_format = "0.##"
        for columna in (5, 6, 7, 8, 10):
            hoja.cell(indice, columna).number_format = (
                FORMATO_PRECISION_CALCULO
            )
        hoja.cell(indice, 9).number_format = FORMATO_PORCENTAJE_PRECISION
    for columna, ancho in {
        "A": 15,
        "B": 18,
        "C": 42,
        "D": 18,
        "E": 26,
        "F": 26,
        "G": 26,
        "H": 26,
        "I": 22,
        "J": 26,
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
        proteger_texto=False,
        valores_formula=valores_formula,
    )


def _generar_excel_informe(informe: dict[str, Any]) -> ArchivoExcelChat:
    grafico = informe.get("grafico")
    valores_grafico = grafico.get("valores", []) if grafico else []
    filas = max(len(informe["detalles"]), len(valores_grafico))
    if filas == 0:
        raise ValueError("No hay datos para generar el informe Excel.")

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

    fecha = datetime.now(chat_dbisam.ZONA_HORARIA_VENTAS).date().isoformat()
    return _guardar_libro(
        libro,
        f"reporte-chat-{informe['intencion']}-{fecha}.xlsx",
        filas=filas,
        intencion=informe["intencion"],
    )


def _generar_excel_resultado_chat(
    pregunta: str, intencion: str
) -> ArchivoExcelChat:
    resultado = chat_dbisam.responder(pregunta)
    if resultado["intencion"] != intencion:
        raise ValueError(
            "La consulta ya no produce el mismo resultado; vuelva a ejecutarla."
        )
    if not resultado.get("exportacion_disponible", False):
        raise ValueError("No hay datos para generar el Excel de esta consulta.")
    lineas = [
        linea.strip()
        for linea in resultado["respuesta"].splitlines()
        if linea.strip()
    ]
    libro = Workbook()
    hoja = libro.active
    hoja.title = "Resultado"
    hoja.append(["Consulta", pregunta])
    hoja.append(["Intención", intencion])
    hoja.append([])
    hoja.append(["Resultado"])
    fila_encabezado = hoja.max_row
    for linea in lineas:
        hoja.append([linea])
    _estilizar_encabezado(hoja, fila_encabezado)
    hoja.freeze_panes = f"A{fila_encabezado + 1}"
    hoja.auto_filter.ref = (
        f"A{fila_encabezado}:A{max(fila_encabezado, hoja.max_row)}"
    )
    hoja.column_dimensions["A"].width = 110
    hoja.column_dimensions["B"].width = 80
    fecha = datetime.now(chat_dbisam.ZONA_HORARIA_VENTAS).date().isoformat()
    return _guardar_libro(
        libro,
        f"resultado-chat-{intencion}-{fecha}.xlsx",
        filas=len(lineas),
        intencion=intencion,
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
    if intencion in chat_dbisam.INTENTS_EXPORTACION_RESPUESTA:
        return _generar_excel_resultado_chat(pregunta, intencion)
    informe = chat_estadisticas.generar_estadisticas(pregunta)
    return _generar_excel_informe(informe)
