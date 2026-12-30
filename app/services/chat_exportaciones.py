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
    chat_analisis_ventas,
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
    "Código de factura",
    "Código",
    "Producto",
    "Unidades vendidas",
    "Precio unitario (+16%) (USD)",
    "Precio de venta unitario (USD)",
    "Total (Bs)",
    "Recargo sobre costo %",
    "Costo unitario base (USD)",
)
DESCRIPCION_ANALISIS_ADMIN = (
    "Cada fila es una línea de venta vigente. Código de factura corresponde "
    "al documento de SOperacionInv.FTI_DOCUMENTO. Precio de venta unitario toma "
    "a2InvCostosPrecios.FIC_P01PRECIOTOTALEXT. Precio unitario (+16%) "
    "es el precio de venta unitario incrementado en 16%. Total (Bs) se calcula "
    "como Precio de venta unitario × tasa Paralelo × unidades vendidas; es una "
    "estimación con precios actuales, no el total histórico facturado. Costo "
    "unitario base es el costo de compra actual en moneda extranjera, "
    "a2InvCostosPrecios.FIC_COSTOACTEXTRANJERO. Recargo sobre costo % se "
    "calcula como (Precio de venta unitario − Costo unitario base) / Costo "
    "unitario base. Los valores muestran dos decimales y las fórmulas conservan "
    "su precisión."
)
FORMATO_PRECISION_CALCULO = "#,##0.00"
FORMATO_PORCENTAJE_PRECISION = "0.00%"
NOMBRE_HOJA_DIFERENCIA_VENTA_PRODUCTOS = "Diferencia de venta productos"
COLUMNAS_DIFERENCIA_VENTA_PRODUCTOS = (
    "Código",
    "Producto",
    "Fecha",
    "Código de factura",
    "Cliente",
    "Usuario",
    "Unidades vendidas",
    "Precio de venta (Bs)",
    "Precio que se vendió (Bs)",
    "Diferencia",
)
_AMARILLO_DIFERENCIA = PatternFill(fill_type="solid", fgColor="FFFF00")
_GRIS_PRODUCTO = PatternFill(fill_type="solid", fgColor="D9D9D9")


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
    *,
    indice_hoja: int = 0,
) -> bytes:
    """Escribe el valor cacheado (<v>) junto a cada fórmula (<f>) del XLSX."""
    if not valores_formula:
        return contenido_xlsx
    hoja_objetivo = f"xl/worksheets/sheet{indice_hoja + 1}.xml"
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
            if item.filename == hoja_objetivo:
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
    hoja_valores: str | None = None,
) -> ArchivoExcelChat:
    if proteger_texto:
        for hoja in libro.worksheets:
            _proteger_texto(hoja)
    indice_hoja = (
        libro.sheetnames.index(hoja_valores)
        if hoja_valores in libro.sheetnames
        else 0
    )
    salida = BytesIO()
    libro.save(salida)
    contenido = _inyectar_valores_formulas(
        salida.getvalue(),
        valores_formula or {},
        indice_hoja=indice_hoja,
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
    *,
    linea: dict[str, Any],
    tasa_paralelo: float,
    valores_formula: dict[str, float],
) -> None:
    """Completa la fila con precios DBISAM, conversión a Bs y recargo."""
    cantidad = hoja[f"E{fila}"].value
    precio_bcv_dbisam = linea.get("precio_unidad_bcv_dbisam")
    precio_base = linea.get("precio_base")

    if _es_numero(precio_bcv_dbisam) and precio_bcv_dbisam > 0:
        if not _es_numero(cantidad) or cantidad <= 0:
            raise ValueError(
                "No se puede calcular la conversión total sin una cantidad "
                "vendida positiva."
            )
        total_bs = float(precio_bcv_dbisam) * tasa_paralelo * float(cantidad)
        hoja[f"G{fila}"] = float(precio_bcv_dbisam)
        hoja[f"F{fila}"] = f"=G{fila}*1.16"
        hoja[f"H{fila}"] = f"=E{fila}*G{fila}*$D$3"
        valores_formula[f"F{fila}"] = float(precio_bcv_dbisam) * 1.16
        valores_formula[f"H{fila}"] = total_bs
    else:
        hoja[f"F{fila}"] = "No se encontró registro"
        hoja[f"G{fila}"] = "No se encontró registro"
        hoja[f"H{fila}"] = "No se encontró registro"

    if _es_numero(precio_base) and precio_base > 0:
        hoja[f"J{fila}"] = float(precio_base)
    else:
        hoja[f"J{fila}"] = "No se encontró registro"

    precio_venta_unitario = hoja[f"G{fila}"].value
    costo_base = hoja[f"J{fila}"].value
    if (
        _es_numero(precio_venta_unitario)
        and precio_venta_unitario > 0
        and _es_numero(costo_base)
        and costo_base > 0
    ):
        hoja[f"I{fila}"] = f"=(G{fila}-J{fila})/J{fila}"
        valores_formula[f"I{fila}"] = (
            float(precio_venta_unitario) - float(costo_base)
        ) / float(costo_base)
    else:
        hoja[f"I{fila}"] = "No calculable"


def _generar_excel_analisis_ventas_administrativo(
    pregunta: str,
) -> ArchivoExcelChat:
    resultado = chat_dbisam.obtener_analisis_ventas_administrativo(pregunta)
    if resultado is None:
        raise ValueError("La consulta no contiene un análisis porcentual válido.")
    if not resultado.lineas:
        raise ValueError("No hay ventas que cumplan el filtro solicitado.")

    consulta = resultado.consulta
    es_recargo = consulta.metrica == "recargo_sobre_costo"
    metrica = (
        "recargo_sobre_costo"
        if es_recargo
        else "descuento_historico"
    )
    desde = resultado.desde.isoformat()
    hasta = resultado.hasta.isoformat()
    lineas = sorted(
        resultado.lineas,
        key=lambda linea: (
            linea["fecha_venta"].isoformat(),
            linea["documento"].casefold(),
            linea["nombre"].casefold(),
            linea["codigo"].casefold(),
        ),
    )

    libro = Workbook()
    hoja = libro.active
    hoja.title = "Análisis histórico"
    hoja.append(["Análisis de ventas", metrica.replace("_", " ").title()])
    hoja.append(["Período", desde if desde == hasta else f"{desde} a {hasta}"])
    hoja.append(
        ["Filtro", chat_dbisam.describir_criterio_porcentaje_ventas(consulta)]
    )
    hoja.append(
        [
            "Recargo sobre costo",
            "((precio sin descuento - costo de la línea) / costo de la línea) × 100",
        ]
    )
    hoja.append(
        [
            "Descuento histórico",
            "((precio sin descuento - precio final) / precio sin descuento) × 100",
        ]
    )
    hoja.append(
        [
            "Líneas calculables",
            resultado.cantidad_calculable,
            "Líneas no calculables",
            resultado.cantidad_no_calculable,
        ]
    )
    hoja.append([])
    hoja.append(
        [
            "Fecha",
            "Factura",
            "Código",
            "Producto",
            "Unidades",
            "Precio sin descuento (USD)",
            "Precio final (USD)",
            "Costo de la línea (USD)",
            "Descuento histórico (%)",
            "Recargo sobre costo (%)",
        ]
    )
    encabezado = hoja.max_row

    for linea in lineas:
        descuento = linea.get("porcentaje_descuento_historico")
        recargo = linea.get("recargo_sobre_costo_historico")
        fila = [
            linea["fecha_venta"],
            linea["documento"],
            linea["codigo"],
            linea["nombre"],
            linea["cantidad_vendida"],
            linea.get("precio_sin_descuento_historico"),
            linea["precio_final"],
            linea.get("costo_historico"),
            "No calculable" if descuento is None else descuento / 100,
            "No calculable" if recargo is None else recargo / 100,
        ]
        hoja.append(fila)

    _estilizar_encabezado(hoja, encabezado)
    hoja.freeze_panes = f"A{encabezado + 1}"
    hoja.auto_filter.ref = (
        f"A{encabezado}:J{max(encabezado, hoja.max_row)}"
    )
    for indice in range(encabezado + 1, hoja.max_row + 1):
        hoja.cell(indice, 1).number_format = "dd/mm/yyyy"
        hoja.cell(indice, 5).number_format = "0.##"
        for columna in (6, 7, 8):
            hoja.cell(indice, columna).number_format = FORMATO_PRECISION_CALCULO
        for columna in (9, 10):
            hoja.cell(indice, columna).number_format = (
                "+0.00%;[Red]-0.00%;0.00%"
            )
    for columna, ancho in {
        "A": 15,
        "B": 22,
        "C": 18,
        "D": 44,
        "E": 14,
        "F": 28,
        "G": 25,
        "H": 26,
        "I": 24,
        "J": 24,
    }.items():
        hoja.column_dimensions[columna].width = ancho

    return _guardar_libro(
        libro,
        f"analisis-{metrica}_{desde}_{hasta}.xlsx",
        filas=len(lineas),
        intencion=(
            chat_dbisam.INTENT_RECARGO_ADMINISTRATIVO
            if es_recargo
            else chat_dbisam.INTENT_DESCUENTO_ADMINISTRATIVO
        ),
        desde=resultado.desde,
        hasta=resultado.hasta,
    )


def _factor_referencia_venta(
    linea: dict[str, Any], tasa_interna: float
) -> float:
    factor = linea.get("factor_referencia")
    if _es_numero(factor) and float(factor) > 0:
        return float(factor)
    return float(tasa_interna)


def _precio_venta_producto_bs(
    linea: dict[str, Any], tasa_interna: float
) -> float | None:
    precio_dolar = linea.get("precio_unidad_bcv_dbisam")
    if not (_es_numero(precio_dolar) and float(precio_dolar) > 0):
        precio_dolar = linea.get("precio_venta")
    if not (_es_numero(precio_dolar) and float(precio_dolar) > 0):
        return None
    return float(precio_dolar) * _factor_referencia_venta(
        linea, tasa_interna
    )


def _precio_vendido_producto_bs(
    linea: dict[str, Any], tasa_interna: float
) -> float | None:
    precio_final = linea.get("precio_final")
    if not (_es_numero(precio_final) and float(precio_final) > 0):
        return None
    factor = _factor_referencia_venta(linea, tasa_interna)
    precio_bruto = linea.get("precio_final_bruto")
    if not (_es_numero(precio_bruto) and float(precio_bruto) > 0):
        return float(precio_final) * factor
    if not linea.get("precio_final_es_usd"):
        return float(precio_bruto)
    precio_dolar = linea.get("precio_unidad_bcv_dbisam")
    if not (_es_numero(precio_dolar) and float(precio_dolar) > 0):
        precio_dolar = linea.get("precio_venta")
    if _es_numero(precio_dolar) and float(precio_dolar) > 0:
        esperado_bs = float(precio_dolar) * factor
        if abs(float(precio_bruto) - esperado_bs) < abs(
            float(precio_bruto) - float(precio_dolar)
        ):
            # La factura sin tasa válida guarda el importe ya en bolívares.
            return float(precio_bruto)
    return float(precio_final) * factor


def _hay_diferencia_precio(
    precio_venta: float | None, precio_vendido: float | None
) -> bool:
    if not (_es_numero(precio_venta) and _es_numero(precio_vendido)):
        return False
    return round(float(precio_venta), 2) != round(float(precio_vendido), 2)

def _crear_hoja_diferencia_venta_productos(
    libro: Workbook,
    lineas: list[dict[str, Any]],
    desde: date,
    hasta: date,
    tasa_interna: float,
) -> None:
    hoja = libro.create_sheet(NOMBRE_HOJA_DIFERENCIA_VENTA_PRODUCTOS, 0)
    hoja["A1"] = "Diferencia de venta de productos"
    hoja.merge_cells("A1:J1")
    hoja["A1"].font = Font(bold=True, size=14)
    hoja["A2"] = "Período consultado:"
    hoja["A2"].font = Font(bold=True)
    hoja["B2"] = (
        desde.strftime("%d/%m/%Y")
        if desde == hasta
        else f"{desde.strftime('%d/%m/%Y')} a {hasta.strftime('%d/%m/%Y')}"
    )
    hoja["A3"] = "Tasa Interna:"
    hoja["A3"].font = Font(bold=True)
    hoja["B3"] = float(tasa_interna)
    hoja["B3"].number_format = FORMATO_PRECISION_CALCULO
    hoja["A4"] = "Cómo analizar esta hoja"
    hoja["A4"].font = Font(bold=True)
    hoja.merge_cells("A4:J4")
    hoja["A5"] = (
        "Cada fila es una línea de venta del período. Precio de venta = tasa "
        "interna del sistema (factor de referencia de la factura) × precio en "
        "dólares (FIC_P01PRECIOTOTALEXT). Precio que se vendió = total de la "
        "línea de la factura / unidades vendidas. Se resalta en amarillo toda "
        "la fila cuando el precio que se vendió es mayor o menor al precio de "
        "venta. Valores en bolívares (Bs) sin IVA."
    )
    hoja.merge_cells("A5:J5")
    hoja["A5"].alignment = Alignment(wrap_text=True, vertical="top")
    hoja.row_dimensions[5].height = 60

    fila_encabezado = 6
    for columna, titulo in enumerate(
        COLUMNAS_DIFERENCIA_VENTA_PRODUCTOS, start=1
    ):
        hoja.cell(fila_encabezado, columna, titulo)
    _estilizar_encabezado(hoja, fila_encabezado)

    lineas_ordenadas = sorted(
        lineas,
        key=lambda linea: (
            str(linea.get("nombre") or "").casefold(),
            str(linea.get("codigo") or "").casefold(),
            linea["fecha_venta"].isoformat(),
            linea["documento"].casefold(),
        ),
    )

    fila = fila_encabezado + 1
    for linea in lineas_ordenadas:
        codigo = str(linea.get("codigo") or "")
        nombre = str(linea.get("nombre") or f"Producto {codigo}")
        precio_venta = _precio_venta_producto_bs(linea, tasa_interna)
        precio_vendido = _precio_vendido_producto_bs(linea, tasa_interna)
        tiene_ambos = _es_numero(precio_venta) and _es_numero(precio_vendido)
        hay_dif = _hay_diferencia_precio(precio_venta, precio_vendido)
        estado_diferencia = (
            ("Sí" if hay_dif else "No") if tiene_ambos else "No calculable"
        )
        valores = [
            codigo,
            nombre,
            linea["fecha_venta"],
            linea["documento"],
            str(linea.get("cliente") or "").strip(),
            str(linea.get("usuario") or "").strip(),
            linea["cantidad_vendida"],
            (
                precio_venta
                if _es_numero(precio_venta)
                else "No se encontró registro"
            ),
            (
                precio_vendido
                if _es_numero(precio_vendido)
                else "No se encontró registro"
            ),
            estado_diferencia,
        ]
        for columna, valor in enumerate(valores, start=1):
            hoja.cell(fila, columna, valor)
        hoja.cell(fila, 3).number_format = "dd/mm/yyyy"
        hoja.cell(fila, 7).number_format = "0.##"
        hoja.cell(fila, 8).number_format = FORMATO_PRECISION_CALCULO
        hoja.cell(fila, 9).number_format = FORMATO_PRECISION_CALCULO
        if hay_dif:
            for columna in range(1, 11):
                hoja.cell(fila, columna).fill = _AMARILLO_DIFERENCIA
        fila += 1

    ultima_fila_datos = max(fila_encabezado, fila - 1)
    _proteger_columnas(hoja, (1, 2, 4, 5, 6, 10))
    hoja.freeze_panes = f"A{fila_encabezado + 1}"
    hoja.auto_filter.ref = f"A{fila_encabezado}:J{ultima_fila_datos}"
    for columna, ancho in {
        "A": 18,
        "B": 40,
        "C": 15,
        "D": 22,
        "E": 34,
        "F": 28,
        "G": 18,
        "H": 24,
        "I": 26,
        "J": 14,
    }.items():
        hoja.column_dimensions[columna].width = ancho

        
def _crear_hoja_resumen_productos(
    libro: Workbook,
    lineas: list[dict[str, Any]],
    desde: date,
    hasta: date,
) -> None:
    cantidades_por_producto: dict[tuple[str, str], float] = {}
    for linea in lineas:
        clave = (linea["codigo"], linea["nombre"])
        cantidades_por_producto[clave] = (
            cantidades_por_producto.get(clave, 0.0)
            + linea["cantidad_vendida"]
        )

    hoja = libro.create_sheet("Resumen por producto")
    hoja["A1"] = "Unidades vendidas por producto"
    hoja.merge_cells("A1:C1")
    hoja["A1"].font = Font(bold=True, size=14)
    hoja["A2"] = "Período consultado:"
    hoja["A2"].font = Font(bold=True)
    hoja["B2"] = (
        desde.strftime("%d/%m/%Y")
        if desde == hasta
        else f"{desde.strftime('%d/%m/%Y')} a {hasta.strftime('%d/%m/%Y')}"
    )
    fila_encabezado = 4
    for columna, titulo in enumerate(
        ("Código", "Producto", "Unidades vendidas"), start=1
    ):
        hoja.cell(fila_encabezado, columna, titulo)

    for fila, (codigo, nombre) in enumerate(
        sorted(
            cantidades_por_producto,
            key=lambda clave: (clave[1].casefold(), clave[0].casefold()),
        ),
        start=fila_encabezado + 1,
    ):
        hoja.cell(fila, 1, codigo)
        hoja.cell(fila, 2, nombre)
        hoja.cell(fila, 3, cantidades_por_producto[(codigo, nombre)])
        hoja.cell(fila, 3).number_format = "0.##"

    _proteger_columnas(hoja, (1, 2))
    _estilizar_encabezado(hoja, fila_encabezado)
    hoja.freeze_panes = f"A{fila_encabezado + 1}"
    hoja.auto_filter.ref = (
        f"A{fila_encabezado}:C"
        f"{max(fila_encabezado, fila_encabezado + len(cantidades_por_producto))}"
    )
    for columna, ancho in {"A": 22, "B": 48, "C": 24}.items():
        hoja.column_dimensions[columna].width = ancho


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
        hoja.cell(2, 2).number_format = '#,##0.00;[Red]-#,##0.00'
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
    lineas = estadisticas_ventas.obtener_ventas_detalladas_periodo(desde, hasta)
    if not lineas:
        raise ValueError("No hay ventas en el período para exportar.")
    lineas = sorted(
        lineas,
        key=lambda linea: (
            linea["nombre"].casefold(),
            linea["codigo"].casefold(),
            linea["fecha_venta"].isoformat(),
            linea["documento"].casefold(),
        ),
    )
    tasa_bcv = float(chat_dbisam.auditoria_cambiaria.obtener_tasa_bcv())
    tasa_paralelo = float(
        chat_dbisam.auditoria_cambiaria.obtener_tasa_paralelo(
            chat_dbisam.RUTA_DBISAM
        )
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
    valores_formula: dict[str, float] = {}
    hoja["A3"] = "Tasa BCV:"
    hoja["B3"] = tasa_bcv
    hoja["C3"] = "Tasa Interna:"
    hoja["D3"] = tasa_paralelo
    hoja["E3"] = ""
    hoja["F3"] = ""
    hoja["G3"] = ""
    hoja["H3"] = ""
    for celda in ("A3", "C3", "E3", "G3"):
        hoja[celda].font = Font(bold=True)
    hoja["B3"].number_format = FORMATO_PRECISION_CALCULO
    hoja["D3"].number_format = FORMATO_PRECISION_CALCULO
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
        valores = [
            linea.get("fecha_venta"),
            linea["documento"],
            linea["codigo"],
            linea["nombre"],
            linea["cantidad_vendida"],
            None,
            None,
            None,
            None,
            None,
        ]
        for columna, valor in enumerate(valores, start=1):
            hoja.cell(fila, columna, valor)
        _escribir_formulas_venta(
            hoja,
            fila,
            linea=linea,
            tasa_paralelo=tasa_paralelo,
            valores_formula=valores_formula,
        )
        fila += 1

    _proteger_columnas(hoja, (2, 3, 4, 10))
    _estilizar_encabezado(hoja, fila_encabezado)
    hoja.freeze_panes = f"A{fila_encabezado + 1}"
    hoja.auto_filter.ref = (
        f"A{fila_encabezado}:J{max(fila_encabezado, fila - 1)}"
    )
    for indice in range(fila_encabezado + 1, fila):
        if isinstance(hoja.cell(indice, 1).value, date):
            hoja.cell(indice, 1).number_format = "dd/mm/yyyy"
        hoja.cell(indice, 5).number_format = "0"
        for columna in (6, 7, 8, 10):
            hoja.cell(indice, columna).number_format = (
                FORMATO_PRECISION_CALCULO
            )
        hoja.cell(indice, 9).number_format = FORMATO_PORCENTAJE_PRECISION
    for columna, ancho in {
        "A": 15,
        "B": 22,
        "C": 18,
        "D": 42,
        "E": 18,
        "F": 30,
        "G": 27,
        "H": 27,
        "I": 22,
        "J": 26,
    }.items():
        hoja.column_dimensions[columna].width = ancho
    _crear_hoja_resumen_productos(libro, lineas, desde, hasta)
    _crear_hoja_diferencia_venta_productos(
        libro, lineas, desde, hasta, tasa_paralelo
    )
    libro.active = 0
    sufijo = (
        desde.isoformat()
        if desde == hasta
        else f"{desde.isoformat()}_{hasta.isoformat()}"
    )
    intencion = (
        chat_dbisam.INTENT_EXPORTACION_ADMIN_VENTAS_AYER
        if chat_dbisam._es_pregunta_ventas_ayer_predeterminada(pregunta)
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
        hoja_valores="Detalle de ventas",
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


def _generar_excel_stock_producto_fecha(pregunta: str) -> ArchivoExcelChat:
    from app.services import estadisticas_ventas

    datos = chat_dbisam._cargar_datos()
    deteccion = chat_dbisam.detectar(pregunta, datos["productos"])
    if deteccion is None or deteccion.clave != "stock_producto_fecha":
        raise ValueError("La consulta no corresponde a stock histórico por fecha.")
    desde, hasta, _ = chat_dbisam.obtener_rango_periodo_ventas(deteccion, pregunta)
    productos = list(deteccion.productos)
    if not productos and deteccion.producto is not None:
        productos = [deteccion.producto]
    if not productos:
        raise ValueError("No hay productos coincidentes para exportar.")

    codigos = tuple(p["codigo"] for p in productos)
    estimaciones = estadisticas_ventas.obtener_stock_historico_productos(hasta, codigos)
    encontrados = [p for p in productos if p["codigo"] in estimaciones]
    if not encontrados:
        raise ValueError("No hay registros de existencia para exportar.")
    encontrados.sort(
        key=lambda p: (
            -abs(estimaciones[p["codigo"]]["vendido_posterior"]),
            -estimaciones[p["codigo"]]["stock_fecha"],
            p["nombre"].casefold(),
            p["codigo"],
        )
    )

    libro = Workbook()
    hoja = libro.active
    hoja.title = "Stock histórico"
    hoja.append(["Consulta", pregunta])
    hoja.append(["Fecha consultada", hasta.isoformat()])
    hoja.append(["Fuente", chat_dbisam.ETIQUETA_FUENTE])
    hoja.append([])
    hoja.append(["Código", "Producto", f"Stock estimado ({hasta.isoformat()})"])
    fila_encabezado = hoja.max_row
    for prod in encontrados:
        est = estimaciones[prod["codigo"]]
        hoja.append([prod["codigo"], prod["nombre"], est["stock_fecha"]])

    _estilizar_encabezado(hoja, fila_encabezado)
    hoja.freeze_panes = f"A{fila_encabezado + 1}"
    hoja.auto_filter.ref = f"A{fila_encabezado}:C{max(fila_encabezado, hoja.max_row)}"
    hoja.column_dimensions["A"].width = 20
    hoja.column_dimensions["B"].width = 52
    hoja.column_dimensions["C"].width = 26
    for fila in range(fila_encabezado + 1, hoja.max_row + 1):
        hoja.cell(fila, 3).number_format = "0.##"

    return _guardar_libro(
        libro,
        f"stock-historico-{hasta.isoformat()}.xlsx",
        filas=len(encontrados),
        intencion="stock_producto_fecha",
    )


def _generar_excel_ultima_compra_proveedor(
    pregunta: str,
) -> ArchivoExcelChat:
    datos = chat_dbisam._cargar_datos()
    deteccion = chat_dbisam.detectar(pregunta, datos["productos"])
    if deteccion is None or deteccion.clave != "ultima_compra_proveedor":
        raise ValueError(
            "La consulta no corresponde a la última compra de un proveedor."
        )
    if not deteccion.proveedor_buscado:
        raise ValueError(
            "No se indicó un proveedor para consultar su última compra."
        )
    resultado = estadisticas_ventas.obtener_ultima_compra_proveedor(
        deteccion.proveedor_buscado
    )
    if resultado.get("estado") != "encontrado":
        raise ValueError("No hay un proveedor coincidente para exportar.")
    proveedor = resultado["proveedor"]
    compra = resultado.get("compra")
    lineas = list(resultado.get("lineas") or [])
    if not compra or not lineas:
        raise ValueError(
            "No hay compras registradas del proveedor para exportar."
        )
    fecha = compra.get("fecha")
    fecha_texto = (
        fecha.isoformat()
        if hasattr(fecha, "isoformat")
        else (str(fecha) if fecha else "")
    )
    documento = compra.get("documento") or ""

    libro = Workbook()
    hoja = libro.active
    hoja.title = "Última compra"
    hoja.append(["Proveedor", proveedor["descripcion"]])
    hoja.append(["Código de proveedor", proveedor["codigo"]])
    hoja.append(["Documento", documento])
    hoja.append(["Fecha", fecha_texto])
    hoja.append(["Total neto (USD)", compra.get("total_neto")])
    hoja.append(["Consulta", pregunta])
    hoja.append(["Fuente", chat_dbisam.ETIQUETA_FUENTE])
    hoja.append([])
    hoja.append(
        [
            "Código",
            "Producto",
            "Cantidad",
            "Costo unitario (USD)",
            "Documento",
            "Fecha",
            "Proveedor",
        ]
    )
    fila_encabezado = hoja.max_row
    for linea in lineas:
        hoja.append(
            [
                linea["codigo"],
                linea["descripcion"],
                linea["cantidad"],
                linea.get("costo_unitario"),
                documento,
                fecha_texto,
                proveedor["descripcion"],
            ]
        )
    _estilizar_encabezado(hoja, fila_encabezado)
    hoja.freeze_panes = f"A{fila_encabezado + 1}"
    hoja.auto_filter.ref = (
        f"A{fila_encabezado}:G{max(fila_encabezado, hoja.max_row)}"
    )
    for columna, ancho in (
        ("A", 20),
        ("B", 52),
        ("C", 12),
        ("D", 22),
        ("E", 16),
        ("F", 14),
        ("G", 38),
    ):
        hoja.column_dimensions[columna].width = ancho
    for fila in range(fila_encabezado + 1, hoja.max_row + 1):
        hoja.cell(fila, 3).number_format = "0.##"
        hoja.cell(fila, 4).number_format = "#,##0.00"

    return _guardar_libro(
        libro,
        f"ultima-compra-proveedor-{fecha_texto or 'sin-fecha'}.xlsx",
        filas=len(lineas),
        intencion="ultima_compra_proveedor",
    )


def _generar_excel_proveedor_compra_periodo(
    pregunta: str,
) -> ArchivoExcelChat:
    datos = chat_dbisam._cargar_datos()
    deteccion = chat_dbisam.detectar(pregunta, datos["productos"])
    if deteccion is None or deteccion.clave != "proveedor_compra_periodo":
        raise ValueError(
            "La consulta no corresponde a proveedores de compras por período."
        )
    if deteccion.filtro_producto and not deteccion.productos:
        raise ValueError(
            "No hay productos del catálogo que coincidan con el filtro."
        )
    desde, hasta, _periodo = chat_dbisam.obtener_rango_periodo_ventas(
        deteccion, pregunta
    )
    codigos = tuple(producto["codigo"] for producto in deteccion.productos)
    resultado = estadisticas_ventas.obtener_proveedores_compra_periodo(
        desde, hasta, codigos
    )
    proveedores = list(resultado.get("proveedores") or [])
    lineas = list(resultado.get("lineas") or [])
    if not proveedores or not lineas:
        raise ValueError(
            "No hay compras registradas para exportar en ese período."
        )

    libro = Workbook()
    hoja = libro.active
    hoja.title = "Proveedores"
    hoja.append(["Desde", desde.isoformat()])
    hoja.append(["Hasta", hasta.isoformat()])
    hoja.append(["Producto", deteccion.filtro_producto or "Todos"])
    hoja.append(["Consulta", pregunta])
    hoja.append(["Fuente", chat_dbisam.ETIQUETA_FUENTE])
    hoja.append([])
    hoja.append(
        [
            "Código proveedor",
            "Proveedor",
            "Compras",
            "Líneas",
            "Unidades",
            "Total estimado (USD)",
            "Documentos",
            "Última fecha",
        ]
    )
    fila_encabezado = hoja.max_row
    for proveedor in proveedores:
        ultima_fecha = proveedor.get("ultima_fecha")
        hoja.append(
            [
                proveedor["codigo"],
                proveedor["descripcion"],
                int(proveedor["compras"]),
                int(proveedor["lineas"]),
                proveedor["unidades"],
                proveedor.get("total_estimado"),
                ", ".join(
                    str(doc) for doc in (proveedor.get("documentos") or [])
                ),
                (
                    ultima_fecha.isoformat()
                    if hasattr(ultima_fecha, "isoformat")
                    else ""
                ),
            ]
        )
    _estilizar_encabezado(hoja, fila_encabezado)
    hoja.freeze_panes = f"A{fila_encabezado + 1}"
    hoja.auto_filter.ref = (
        f"A{fila_encabezado}:H{max(fila_encabezado, hoja.max_row)}"
    )
    for columna, ancho in (
        ("A", 20),
        ("B", 42),
        ("C", 11),
        ("D", 11),
        ("E", 13),
        ("F", 22),
        ("G", 28),
        ("H", 14),
    ):
        hoja.column_dimensions[columna].width = ancho
    for fila in range(fila_encabezado + 1, hoja.max_row + 1):
        hoja.cell(fila, 3).number_format = "#,##0"
        hoja.cell(fila, 4).number_format = "#,##0"
        hoja.cell(fila, 5).number_format = "#,##0.##"
        hoja.cell(fila, 6).number_format = "#,##0.00"

    detalle = libro.create_sheet("Detalle")
    detalle.append(
        [
            "Proveedor",
            "Código proveedor",
            "Documento",
            "Fecha",
            "Código",
            "Producto",
            "Cantidad",
            "Costo unitario (USD)",
            "Costo total (USD)",
        ]
    )
    fila_detalle = detalle.max_row
    for linea in lineas:
        fecha = linea.get("fecha")
        detalle.append(
            [
                linea["proveedor"],
                linea["codigo_proveedor"],
                linea["documento"],
                (
                    fecha.isoformat()
                    if hasattr(fecha, "isoformat")
                    else ""
                ),
                linea["codigo"],
                linea["descripcion"],
                linea["cantidad"],
                linea.get("costo_unitario"),
                linea.get("costo_total"),
            ]
        )
    _estilizar_encabezado(detalle, fila_detalle)
    detalle.freeze_panes = f"A{fila_detalle + 1}"
    detalle.auto_filter.ref = (
        f"A{fila_detalle}:I{max(fila_detalle, detalle.max_row)}"
    )
    for columna, ancho in (
        ("A", 38),
        ("B", 18),
        ("C", 14),
        ("D", 12),
        ("E", 14),
        ("F", 44),
        ("G", 12),
        ("H", 22),
        ("I", 18),
    ):
        detalle.column_dimensions[columna].width = ancho
    for fila in range(fila_detalle + 1, detalle.max_row + 1):
        detalle.cell(fila, 7).number_format = "#,##0.##"
        detalle.cell(fila, 8).number_format = "#,##0.00"
        detalle.cell(fila, 9).number_format = "#,##0.00"

    rango_nombre = (
        desde.isoformat()
        if desde == hasta
        else f"{desde.isoformat()}_{hasta.isoformat()}"
    )
    return _guardar_libro(
        libro,
        f"compra-proveedores-{rango_nombre}.xlsx",
        filas=len(lineas),
        intencion="proveedor_compra_periodo",
        desde=desde,
        hasta=hasta,
    )


def _generar_excel_compras_periodo(
    pregunta: str,
) -> ArchivoExcelChat:
    datos = chat_dbisam._cargar_datos()
    deteccion = chat_dbisam.detectar(pregunta, datos["productos"])
    if deteccion is None or deteccion.clave != "compras_periodo":
        raise ValueError(
            "La consulta no corresponde a compras por período."
        )
    desde, hasta, periodo = chat_dbisam.obtener_rango_periodo_ventas(
        deteccion, pregunta
    )
    resumen = estadisticas_ventas.obtener_estadisticas_compras(desde, hasta)
    if not resumen.get("compras_validas"):
        raise ValueError(
            "No hay compras registradas para exportar en ese período."
        )
    detalle = estadisticas_ventas.obtener_compras_detalladas_periodo(
        desde, hasta
    )
    lineas = list(detalle.get("lineas") or [])
    productos = list(detalle.get("productos") or [])
    if not lineas:
        raise ValueError(
            "No hay productos comprados para exportar en ese período."
        )

    libro = Workbook()
    hoja = libro.active
    hoja.title = "Resumen"
    hoja.append(["Compras por período"])
    hoja.append(["Desde", desde.isoformat()])
    hoja.append(["Hasta", hasta.isoformat()])
    hoja.append(["Período consultado", periodo])
    hoja.append(["Compras válidas", int(resumen["compras_validas"])])
    hoja.append(["Total neto (USD)", float(resumen["total_neto"])])
    hoja.append(["Unidades compradas", float(resumen["unidades"])])
    hoja.append(["Productos distintos", len(productos)])
    hoja.append(["Líneas de compra", len(lineas)])
    hoja.append(
        ["Líneas sin costo", int(detalle.get("lineas_sin_costo") or 0)]
    )
    hoja.append(["Consulta", pregunta])
    hoja.append(["Fuente", chat_dbisam.ETIQUETA_FUENTE])
    hoja["A1"].font = Font(bold=True, size=14)
    for fila in range(2, 13):
        hoja.cell(fila, 1).font = Font(bold=True)
    hoja.column_dimensions["A"].width = 24
    hoja.column_dimensions["B"].width = 64
    hoja.cell(6, 2).number_format = "#,##0.00"
    hoja.cell(7, 2).number_format = "#,##0.##"

    hoja_productos = libro.create_sheet("Productos")
    hoja_productos.append(
        [
            "Código",
            "Producto",
            "Cantidad comprada",
            "Costo unitario promedio (USD)",
            "Costo total estimado (USD)",
            "Líneas",
            "Compras",
        ]
    )
    fila_encabezado = hoja_productos.max_row
    for producto in productos:
        hoja_productos.append(
            [
                producto["codigo"],
                producto["descripcion"],
                producto["cantidad"],
                producto.get("costo_unitario_promedio"),
                producto.get("costo_total"),
                int(producto["lineas"]),
                int(producto["compras"]),
            ]
        )
    _estilizar_encabezado(hoja_productos, fila_encabezado)
    hoja_productos.freeze_panes = f"A{fila_encabezado + 1}"
    hoja_productos.auto_filter.ref = (
        f"A{fila_encabezado}:G{max(fila_encabezado, hoja_productos.max_row)}"
    )
    for columna, ancho in (
        ("A", 14),
        ("B", 48),
        ("C", 18),
        ("D", 28),
        ("E", 26),
        ("F", 10),
        ("G", 11),
    ):
        hoja_productos.column_dimensions[columna].width = ancho
    for fila in range(fila_encabezado + 1, hoja_productos.max_row + 1):
        hoja_productos.cell(fila, 3).number_format = "#,##0.##"
        hoja_productos.cell(fila, 4).number_format = "#,##0.0000"
        hoja_productos.cell(fila, 5).number_format = "#,##0.00"
        hoja_productos.cell(fila, 6).number_format = "#,##0"
        hoja_productos.cell(fila, 7).number_format = "#,##0"

    hoja_detalle = libro.create_sheet("Detalle")
    hoja_detalle.append(
        [
            "Fecha",
            "Documento",
            "Proveedor",
            "Código proveedor",
            "Código",
            "Producto",
            "Cantidad",
            "Costo unitario (USD)",
            "Costo total (USD)",
        ]
    )
    fila_encabezado = hoja_detalle.max_row
    for linea in lineas:
        fecha = linea.get("fecha")
        hoja_detalle.append(
            [
                fecha.isoformat() if hasattr(fecha, "isoformat") else "",
                linea["documento"],
                linea["proveedor"],
                linea["codigo_proveedor"],
                linea["codigo"],
                linea["descripcion"],
                linea["cantidad"],
                linea.get("costo_unitario"),
                linea.get("costo_total"),
            ]
        )
    _estilizar_encabezado(hoja_detalle, fila_encabezado)
    hoja_detalle.freeze_panes = f"A{fila_encabezado + 1}"
    hoja_detalle.auto_filter.ref = (
        f"A{fila_encabezado}:I{max(fila_encabezado, hoja_detalle.max_row)}"
    )
    for columna, ancho in (
        ("A", 12),
        ("B", 14),
        ("C", 38),
        ("D", 18),
        ("E", 14),
        ("F", 44),
        ("G", 12),
        ("H", 22),
        ("I", 18),
    ):
        hoja_detalle.column_dimensions[columna].width = ancho
    for fila in range(fila_encabezado + 1, hoja_detalle.max_row + 1):
        hoja_detalle.cell(fila, 7).number_format = "#,##0.##"
        hoja_detalle.cell(fila, 8).number_format = "#,##0.0000"
        hoja_detalle.cell(fila, 9).number_format = "#,##0.00"

    rango_nombre = (
        desde.isoformat()
        if desde == hasta
        else f"{desde.isoformat()}_{hasta.isoformat()}"
    )
    return _guardar_libro(
        libro,
        f"compras-periodo-{rango_nombre}.xlsx",
        filas=len(lineas),
        intencion="compras_periodo",
        desde=desde,
        hasta=hasta,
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
        if (
            chat_analisis_ventas.detectar_consulta(pregunta) is not None
            and not chat_analisis_ventas.es_consulta_utilidad_cero(pregunta)
        ):
            return _generar_excel_analisis_ventas_administrativo(pregunta)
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
    if intencion == "stock_producto_fecha":
        return _generar_excel_stock_producto_fecha(pregunta)
    if intencion == "ultima_compra_proveedor":
        return _generar_excel_ultima_compra_proveedor(pregunta)
    if intencion == "proveedor_compra_periodo":
        return _generar_excel_proveedor_compra_periodo(pregunta)
    if intencion == "compras_periodo":
        return _generar_excel_compras_periodo(pregunta)
    if intencion in chat_dbisam.INTENTS_EXPORTACION_RESPUESTA:
        return _generar_excel_resultado_chat(pregunta, intencion)
    informe = chat_estadisticas.generar_estadisticas(pregunta)
    return _generar_excel_informe(informe)
