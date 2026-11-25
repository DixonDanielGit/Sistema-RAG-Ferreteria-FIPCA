"""Estadisticas y reportes PDF sobre el conjunto ficticio del chat."""

from __future__ import annotations

from io import BytesIO
from typing import Any

import fitz

from app.services import chat_demo
from app.services.chat_intents import DeteccionIntent, detectar


def _dinero(valor: float) -> str:
    return f"${valor:,.2f}"


def _porcentaje(parte: int, total: int) -> str:
    return f"{parte / total:.1%}" if total else "0%"


def _indicador(etiqueta: str, valor: str, descripcion: str) -> dict[str, str]:
    return {
        "etiqueta": etiqueta,
        "valor": valor,
        "descripcion": descripcion,
    }


def _detalle(
    nombre: str, valor: str, descripcion: str = ""
) -> dict[str, str]:
    return {
        "nombre": nombre,
        "valor": valor,
        "descripcion": descripcion,
    }


def _reporte(
    pregunta: str,
    deteccion: DeteccionIntent,
    datos: dict[str, Any],
    *,
    titulo: str,
    descripcion: str,
    lectura: str,
    indicadores: list[dict[str, str]],
    detalle_titulo: str,
    detalles: list[dict[str, str]],
) -> dict[str, Any]:
    return {
        "pregunta": pregunta,
        "intencion": deteccion.clave,
        "titulo": titulo,
        "descripcion": descripcion,
        "lectura": lectura,
        "corte": datos["corte"],
        "fuente": chat_demo.ETIQUETA_FUENTE,
        "indicadores": indicadores,
        "detalle_titulo": detalle_titulo,
        "detalles": detalles,
    }


def _stock_general(productos: list[dict[str, Any]]) -> tuple[int, list[dict[str, Any]]]:
    total_stock = sum(producto["stock"] for producto in productos)
    bajo_minimo = [
        producto
        for producto in productos
        if producto["stock"] <= producto["stock_minimo"]
    ]
    return total_stock, bajo_minimo


def _detalle_inventario(productos: list[dict[str, Any]]) -> list[dict[str, str]]:
    return [
        _detalle(
            producto["nombre"],
            f"{producto['stock']} unidades",
            f"Mínimo: {producto['stock_minimo']} · Vendidas este mes: "
            f"{producto['unidades_vendidas_mes']}",
        )
        for producto in productos
    ]


def _reporte_inventario(
    pregunta: str,
    deteccion: DeteccionIntent,
    datos: dict[str, Any],
) -> dict[str, Any]:
    productos = datos["productos"]
    total_stock, bajo_minimo = _stock_general(productos)
    agotados = [producto for producto in productos if producto["stock"] == 0]
    deficit = sum(
        max(producto["stock_minimo"] - producto["stock"], 0)
        for producto in bajo_minimo
    )
    clave = deteccion.clave

    if clave == "stock_producto":
        producto = deteccion.producto
        if producto is None:
            raise ValueError("Indique un producto para generar sus estadísticas")
        faltantes = max(producto["stock_minimo"] - producto["stock"], 0)
        lectura = (
            f"Faltan {faltantes} unidades para alcanzar el mínimo configurado."
            if faltantes
            else "El producto alcanza o supera el mínimo configurado."
        )
        return _reporte(
            pregunta,
            deteccion,
            datos,
            titulo=f"Existencias: {producto['nombre']}",
            descripcion=(
                "Compara las existencias actuales del producto con su mínimo "
                "configurado y muestra sus ventas registradas."
            ),
            lectura=lectura,
            indicadores=[
                _indicador("Stock actual", f"{producto['stock']} unidades", "Unidades disponibles en el inventario."),
                _indicador("Stock mínimo", f"{producto['stock_minimo']} unidades", "Nivel mínimo configurado para este producto."),
                _indicador("Faltan para el mínimo", f"{faltantes} unidades", "Diferencia entre el stock actual y el mínimo."),
                _indicador("Ventas del mes", f"{producto['unidades_vendidas_mes']} unidades", "Unidades vendidas en el periodo mensual de demostración."),
            ],
            detalle_titulo="Datos del producto",
            detalles=[
                _detalle(
                    producto["nombre"],
                    f"{producto['stock']} unidades",
                    f"Código: {producto['codigo']} · Marca: {producto['marca']}",
                )
            ],
        )

    if clave == "stock_marca":
        if deteccion.marca is None:
            raise ValueError("Indique una marca para generar sus estadísticas")
        seleccion = [
            producto
            for producto in productos
            if producto["marca"] == deteccion.marca
        ]
        unidades = sum(producto["stock"] for producto in seleccion)
        bajo_marca = [
            producto
            for producto in seleccion
            if producto["stock"] <= producto["stock_minimo"]
        ]
        vendidos = sum(
            producto["unidades_vendidas_mes"] for producto in seleccion
        )
        return _reporte(
            pregunta,
            deteccion,
            datos,
            titulo=f"Inventario de {deteccion.marca}",
            descripcion=(
                "Resume cuántos productos de esta marca hay, sus unidades "
                "disponibles y las ventas mensuales registradas."
            ),
            lectura=(
                f"{deteccion.marca} tiene {unidades} unidades entre "
                f"{len(seleccion)} productos; {len(bajo_marca)} están en o "
                "bajo su mínimo."
            ),
            indicadores=[
                _indicador("Productos", str(len(seleccion)), "Artículos de esta marca incluidos en los datos."),
                _indicador("Unidades en stock", str(unidades), "Suma de existencias actuales de la marca."),
                _indicador("En o bajo el mínimo", str(len(bajo_marca)), "Productos que requieren revisión de reposición."),
                _indicador("Ventas del mes", str(vendidos), "Unidades vendidas durante el mes de demostración."),
            ],
            detalle_titulo="Productos de la marca",
            detalles=_detalle_inventario(seleccion),
        )

    if clave in {"producto_mas_stock", "producto_menos_stock"}:
        ascendente = clave == "producto_menos_stock"
        ordenados = sorted(
            productos,
            key=lambda producto: producto["stock"],
            reverse=not ascendente,
        )
        destacado = ordenados[0]
        titulo = (
            "Productos con menos existencias"
            if ascendente
            else "Productos con más existencias"
        )
        return _reporte(
            pregunta,
            deteccion,
            datos,
            titulo=titulo,
            descripcion=(
                "Ordena los productos por unidades disponibles en el inventario."
            ),
            lectura=(
                f"{destacado['nombre']} encabeza este orden con "
                f"{destacado['stock']} unidades."
            ),
            indicadores=[
                _indicador("Producto destacado", destacado["nombre"], "Primer resultado del orden solicitado."),
                _indicador("Existencias", f"{destacado['stock']} unidades", "Stock registrado para el producto destacado."),
                _indicador("Productos analizados", str(len(productos)), "Tamaño del catálogo incluido en la demostración."),
            ],
            detalle_titulo="Orden por existencias",
            detalles=_detalle_inventario(ordenados),
        )

    if clave == "stock_agotado":
        titulo = "Productos agotados"
        seleccion = sorted(
            (producto for producto in productos if producto["stock"] == 0),
            key=lambda producto: producto["nombre"],
        )
        lectura = (
            f"{len(seleccion)} de {len(productos)} productos no tienen unidades."
            if seleccion
            else "No hay productos agotados en estos datos."
        )
        indicadores = [
            _indicador("Productos agotados", str(len(seleccion)), "Productos cuyo stock actual es cero."),
            _indicador("Porcentaje del catálogo", _porcentaje(len(seleccion), len(productos)), "Proporción de productos agotados respecto al catálogo."),
            _indicador("Productos analizados", str(len(productos)), "Tamaño del catálogo de demostración."),
        ]
        detalle_titulo = "Productos sin existencias"
        detalles = [
            _detalle(
                producto["nombre"],
                "0 unidades",
                f"Mínimo configurado: {producto['stock_minimo']}",
            )
            for producto in seleccion
        ]
        return _reporte(
            pregunta,
            deteccion,
            datos,
            titulo=titulo,
            descripcion="Muestra los productos cuyo stock actual es cero.",
            lectura=lectura,
            indicadores=indicadores,
            detalle_titulo=detalle_titulo,
            detalles=detalles,
        )

    if clave == "stock_bajo":
        ordenados = sorted(
            bajo_minimo,
            key=lambda producto: (
                producto["stock"] - producto["stock_minimo"],
                producto["nombre"],
            ),
        )
        return _reporte(
            pregunta,
            deteccion,
            datos,
            titulo="Productos en o bajo el mínimo",
            descripcion=(
                "Compara las existencias con el mínimo configurado. "
                "El faltante suma las unidades necesarias para llegar a esos mínimos."
            ),
            lectura=(
                f"{len(bajo_minimo)} de {len(productos)} productos están en o "
                f"bajo el mínimo; hacen falta {deficit} unidades para alcanzarlo."
            ),
            indicadores=[
                _indicador("Productos en o bajo mínimo", str(len(bajo_minimo)), "Incluye productos exactamente en su nivel mínimo."),
                _indicador("Porcentaje del catálogo", _porcentaje(len(bajo_minimo), len(productos)), "Proporción del catálogo que requiere revisión."),
                _indicador("Unidades para llegar al mínimo", str(deficit), "Suma de las diferencias positivas frente a cada mínimo."),
                _indicador("Productos agotados", str(len(agotados)), "Productos con cero unidades disponibles."),
            ],
            detalle_titulo="Existencias frente al mínimo",
            detalles=[
                _detalle(
                    producto["nombre"],
                    f"{producto['stock']} / {producto['stock_minimo']} unidades",
                    f"Faltan {max(producto['stock_minimo'] - producto['stock'], 0)} para llegar al mínimo.",
                )
                for producto in ordenados
            ],
        )

    if clave == "stock_total":
        lectura = (
            f"El catálogo suma {total_stock} unidades; {len(bajo_minimo)} "
            "productos están en o bajo su mínimo."
        )
        titulo = "Existencias totales"
    elif clave == "cantidad_productos":
        promedio = total_stock / len(productos) if productos else 0
        lectura = (
            f"El catálogo incluye {len(productos)} productos y un promedio "
            f"de {promedio:.1f} unidades por producto."
        )
        titulo = "Tamaño del catálogo"
    elif clave == "resumen_inventario":
        lectura = (
            f"Hay {len(productos)} productos, {total_stock} unidades y "
            f"{len(bajo_minimo)} productos en o bajo el mínimo."
        )
        titulo = "Resumen del inventario"
    else:
        lectura = (
            f"Se analizaron {len(productos)} productos con {total_stock} "
            f"unidades en total."
        )
        titulo = "Catálogo de productos"

    return _reporte(
        pregunta,
        deteccion,
        datos,
        titulo=titulo,
        descripcion=(
            "Resume el tamaño del catálogo y la distribución de existencias "
            "sin asignar precios ni valores monetarios."
        ),
        lectura=lectura,
        indicadores=[
            _indicador("Productos", str(len(productos)), "Artículos incluidos en el catálogo de demostración."),
            _indicador("Unidades en stock", str(total_stock), "Suma de existencias actuales."),
            _indicador("En o bajo el mínimo", str(len(bajo_minimo)), "Productos que requieren revisar su nivel de reposición."),
            _indicador("Agotados", str(len(agotados)), "Productos con stock igual a cero."),
        ],
        detalle_titulo="Existencias por producto",
        detalles=_detalle_inventario(productos),
    )


def _reporte_ventas(
    pregunta: str,
    deteccion: DeteccionIntent,
    datos: dict[str, Any],
) -> dict[str, Any]:
    productos = datos["productos"]
    resumen = datos["resumen"]
    clave = deteccion.clave

    if clave in {
        "ventas_hoy",
        "transacciones_hoy",
        "ventas_mes",
        "transacciones_mes",
    }:
        es_hoy = clave in {"ventas_hoy", "transacciones_hoy"}
        periodo = "hoy" if es_hoy else "este mes"
        campo_ventas = "ventas_hoy" if es_hoy else "ventas_mes"
        campo_transacciones = (
            "transacciones_hoy" if es_hoy else "transacciones_mes"
        )
        campo_unidades = (
            "unidades_vendidas_hoy"
            if es_hoy
            else "unidades_vendidas_mes"
        )
        ventas = resumen[campo_ventas]
        transacciones = resumen[campo_transacciones]
        promedio = ventas / transacciones if transacciones else 0
        ordenados = sorted(
            productos,
            key=lambda producto: producto[campo_unidades],
            reverse=True,
        )
        detalle_periodo = "del día" if es_hoy else "del mes"
        return _reporte(
            pregunta,
            deteccion,
            datos,
            titulo=f"Ventas {periodo}",
            descripcion=(
                f"Resume la recaudación, el número de transacciones y las "
                f"unidades vendidas {periodo}."
            ),
            lectura=(
                f"Se registraron {_dinero(ventas)} en {transacciones} "
                f"transacciones; el promedio fue {_dinero(promedio)} por transacción."
            ),
            indicadores=[
                _indicador("Ventas registradas", _dinero(ventas), f"Suma de ventas {periodo} en el conjunto de demostración."),
                _indicador("Transacciones", str(transacciones), f"Operaciones registradas {periodo}."),
                _indicador("Promedio por transacción", _dinero(promedio), "Ventas totales divididas por transacciones."),
                _indicador("Unidades vendidas", str(sum(p[campo_unidades] for p in productos)), f"Unidades de productos vendidas {periodo}."),
            ],
            detalle_titulo=f"Productos vendidos {detalle_periodo}",
            detalles=[
                _detalle(
                    producto["nombre"],
                    f"{producto[campo_unidades]} unidades",
                    f"Stock actual: {producto['stock']}",
                )
                for producto in ordenados
            ],
        )

    if clave in {
        "producto_mas_vendido",
        "producto_menos_vendido",
        "productos_mas_vendidos",
    }:
        ordenados = sorted(
            productos,
            key=lambda producto: producto["unidades_vendidas_mes"],
            reverse=clave != "producto_menos_vendido",
        )
        if clave == "producto_menos_vendido":
            seleccion = [ordenados[0]]
            titulo = "Producto menos vendido"
            lectura = (
                f"{ordenados[0]['nombre']} registra "
                f"{ordenados[0]['unidades_vendidas_mes']} unidades vendidas este mes."
            )
        elif clave == "producto_mas_vendido":
            seleccion = [ordenados[0]]
            titulo = "Producto más vendido"
            lectura = (
                f"{ordenados[0]['nombre']} lidera las ventas del mes con "
                f"{ordenados[0]['unidades_vendidas_mes']} unidades."
            )
        else:
            seleccion = ordenados[:3]
            titulo = "Productos más vendidos"
            unidades_top = sum(
                producto["unidades_vendidas_mes"] for producto in seleccion
            )
            total_unidades = sum(
                producto["unidades_vendidas_mes"] for producto in productos
            )
            lectura = (
                f"Los tres primeros suman {unidades_top} de "
                f"{total_unidades} unidades vendidas este mes "
                f"({_porcentaje(unidades_top, total_unidades)})."
            )
        total_unidades = sum(
            producto["unidades_vendidas_mes"] for producto in productos
        )
        destacado = seleccion[0]
        return _reporte(
            pregunta,
            deteccion,
            datos,
            titulo=titulo,
            descripcion=(
                "Ordena los productos por unidades vendidas durante el mes "
                "de demostración; no representa ingresos por producto."
            ),
            lectura=lectura,
            indicadores=[
                _indicador("Producto destacado", destacado["nombre"], "Primer resultado del orden solicitado."),
                _indicador("Unidades vendidas", str(destacado["unidades_vendidas_mes"]), "Unidades registradas para ese producto este mes."),
                _indicador("Participación", _porcentaje(destacado["unidades_vendidas_mes"], total_unidades), "Parte de las unidades mensuales que corresponde al producto destacado."),
                _indicador("Unidades del catálogo", str(total_unidades), "Suma de unidades vendidas de todos los productos incluidos."),
            ],
            detalle_titulo="Unidades vendidas por producto",
            detalles=[
                _detalle(
                    producto["nombre"],
                    f"{producto['unidades_vendidas_mes']} unidades",
                    f"Stock actual: {producto['stock']}",
                )
                for producto in seleccion
            ],
        )

    campo = (
        "unidades_vendidas_hoy"
        if clave == "ventas_producto_hoy"
        else "unidades_vendidas_mes"
    )
    periodo = "hoy" if clave == "ventas_producto_hoy" else "este mes"
    total_unidades = sum(producto[campo] for producto in productos)
    producto = deteccion.producto
    if producto is not None:
        unidades = producto[campo]
        lectura = (
            f"{producto['nombre']} registra {unidades} unidades vendidas "
            f"{periodo}, {_porcentaje(unidades, total_unidades)} del total."
        )
        indicadores = [
            _indicador("Unidades vendidas", str(unidades), f"Unidades de este producto vendidas {periodo}."),
            _indicador("Participación", _porcentaje(unidades, total_unidades), f"Proporción del total de unidades vendidas {periodo}."),
            _indicador("Stock actual", str(producto["stock"]), "Existencias disponibles al corte del conjunto de demostración."),
        ]
        detalles = [
            _detalle(
                producto["nombre"],
                f"{unidades} unidades",
                f"Código: {producto['codigo']} · Marca: {producto['marca']}",
            )
        ]
        titulo = f"Ventas de {producto['nombre']}"
    else:
        con_ventas = [producto for producto in productos if producto[campo] > 0]
        ordenados = sorted(
            productos,
            key=lambda producto: producto[campo],
            reverse=True,
        )
        lectura = (
            f"Se registran {total_unidades} unidades vendidas {periodo} "
            f"en {len(con_ventas)} productos."
        )
        indicadores = [
            _indicador("Unidades vendidas", str(total_unidades), f"Suma de unidades vendidas {periodo}."),
            _indicador("Productos con ventas", str(len(con_ventas)), f"Productos con al menos una unidad vendida {periodo}."),
            _indicador("Producto líder", ordenados[0]["nombre"], f"Mayor cantidad de unidades vendidas {periodo}."),
        ]
        detalles = [
            _detalle(
                item["nombre"],
                f"{item[campo]} unidades",
                f"Stock actual: {item['stock']}",
            )
            for item in ordenados
        ]
        titulo = f"Unidades vendidas {periodo}"

    return _reporte(
        pregunta,
        deteccion,
        datos,
        titulo=titulo,
        descripcion=(
            f"Muestra las unidades vendidas {periodo} y su relación con "
            "las existencias actuales."
        ),
        lectura=lectura,
        indicadores=indicadores,
        detalle_titulo=f"Detalle de ventas {periodo}",
        detalles=detalles,
    )


def generar_estadisticas(pregunta: str) -> dict[str, Any]:
    datos = chat_demo._cargar_datos()
    deteccion = detectar(pregunta, datos["productos"])
    if not chat_demo.permite_estadisticas(deteccion) or deteccion is None:
        raise ValueError("No hay estadísticas disponibles para esta pregunta")

    if deteccion.clave.startswith("stock_") or deteccion.clave in {
        "producto_mas_stock",
        "producto_menos_stock",
        "listar_productos",
        "cantidad_productos",
        "resumen_inventario",
    }:
        return _reporte_inventario(pregunta, deteccion, datos)
    return _reporte_ventas(pregunta, deteccion, datos)


def generar_pdf(informe: dict[str, Any]) -> bytes:
    documento = fitz.open()
    pagina = documento.new_page(width=595, height=842)
    tinta = (0.11, 0.14, 0.31)
    azul = (0.17, 0.24, 0.46)
    suave = (0.95, 0.96, 0.98)
    borde = (0.83, 0.86, 0.91)

    pagina.draw_rect(fitz.Rect(0, 0, 595, 9), color=None, fill=azul)
    pagina.insert_text(
        (48, 42),
        "FIPCA FERRETERIA  |  REPORTE DE ESTADISTICAS",
        fontname="hebo",
        fontsize=9,
        color=azul,
    )
    pagina.insert_textbox(
        fitz.Rect(48, 54, 547, 88),
        informe["titulo"],
        fontname="hebo",
        fontsize=19,
        color=tinta,
    )
    pagina.insert_textbox(
        fitz.Rect(48, 92, 547, 127),
        "Consulta: " + informe["pregunta"],
        fontname="helv",
        fontsize=8.5,
        color=(0.31, 0.35, 0.42),
    )
    pagina.insert_textbox(
        fitz.Rect(48, 132, 547, 168),
        informe["descripcion"],
        fontname="helv",
        fontsize=9.5,
        color=tinta,
    )

    indicadores = informe["indicadores"]
    tarjeta_ancho = 244
    tarjeta_alto = 78
    inicio_y = 180
    separacion = 12
    for indice, indicador in enumerate(indicadores):
        x = 48 + (indice % 2) * (tarjeta_ancho + separacion)
        y = inicio_y + (indice // 2) * (tarjeta_alto + 9)
        rectangulo = fitz.Rect(x, y, x + tarjeta_ancho, y + tarjeta_alto)
        pagina.draw_rect(
            rectangulo,
            color=borde,
            fill=suave,
            width=0.7,
        )
        pagina.insert_textbox(
            fitz.Rect(x + 11, y + 8, x + tarjeta_ancho - 10, y + 24),
            indicador["etiqueta"],
            fontname="helv",
            fontsize=8.5,
            color=(0.31, 0.35, 0.42),
        )
        pagina.insert_textbox(
            fitz.Rect(x + 11, y + 26, x + tarjeta_ancho - 10, y + 48),
            indicador["valor"],
            fontname="hebo",
            fontsize=14,
            color=tinta,
        )
        pagina.insert_textbox(
            fitz.Rect(x + 11, y + 50, x + tarjeta_ancho - 10, y + 72),
            indicador["descripcion"],
            fontname="helv",
            fontsize=7.5,
            color=(0.31, 0.35, 0.42),
        )

    filas = informe["detalles"][:8]
    inicio_detalle = inicio_y + (
        (len(indicadores) + 1) // 2
    ) * (tarjeta_alto + 9) + 16
    pagina.insert_text(
        (48, inicio_detalle),
        informe["detalle_titulo"],
        fontname="hebo",
        fontsize=10,
        color=tinta,
    )
    y = inicio_detalle + 12
    alto_fila = 25
    for fila in filas:
        pagina.draw_line(
            fitz.Point(48, y + alto_fila),
            fitz.Point(547, y + alto_fila),
            color=borde,
            width=0.5,
        )
        pagina.insert_textbox(
            fitz.Rect(50, y + 3, 303, y + alto_fila - 2),
            fila["nombre"],
            fontname="helv",
            fontsize=8,
            color=tinta,
        )
        pagina.insert_textbox(
            fitz.Rect(310, y + 3, 405, y + alto_fila - 2),
            fila["valor"],
            fontname="hebo",
            fontsize=8,
            color=tinta,
        )
        pagina.insert_textbox(
            fitz.Rect(410, y + 3, 545, y + alto_fila - 2),
            fila["descripcion"],
            fontname="helv",
            fontsize=7,
            color=(0.31, 0.35, 0.42),
        )
        y += alto_fila

    y += 14
    pagina.insert_text(
        (48, y),
        "Lectura rápida",
        fontname="hebo",
        fontsize=10,
        color=tinta,
    )
    pagina.insert_textbox(
        fitz.Rect(48, y + 7, 547, y + 47),
        informe["lectura"],
        fontname="helv",
        fontsize=9,
        color=tinta,
    )
    pagina.insert_textbox(
        fitz.Rect(48, 795, 547, 823),
        f"Fuente: {informe['fuente']}  |  Corte: {informe['corte']}  |  "
        "Valores ilustrativos, no son datos reales de la ferretería.",
        fontname="helv",
        fontsize=7.5,
        color=(0.35, 0.38, 0.45),
    )

    salida = BytesIO()
    documento.save(salida, deflate=True)
    documento.close()
    return salida.getvalue()
