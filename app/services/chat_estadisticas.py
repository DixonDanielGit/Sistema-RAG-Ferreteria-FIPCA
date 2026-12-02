"""Estadísticas y reportes PDF sobre existencias verificadas de DBISAM."""

from __future__ import annotations

import math
from io import BytesIO
from typing import Any

import fitz

from app.services import chat_dbisam, estadisticas_ventas
from app.services.chat_intents import DeteccionIntent, detectar


def _dinero(valor: float) -> str:
    return f"${valor:,.2f}"


def _porcentaje(parte: float, total: float) -> str:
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


def _grafico(
    tipo: str,
    titulo: str,
    descripcion: str,
    valores: list[dict[str, Any]],
) -> dict[str, Any] | None:
    if not valores:
        return None
    return {
        "tipo": tipo,
        "titulo": titulo,
        "descripcion": descripcion,
        "valores": valores,
    }


def _puntos_grafico(
    productos: list[dict[str, Any]],
    campo: str,
    *,
    campo_secundario: str | None = None,
) -> list[dict[str, Any]]:
    puntos = []
    for producto in productos:
        valor = producto[campo]
        secundario = (
            producto[campo_secundario] if campo_secundario else None
        )
        if valor <= 0 and (secundario is None or secundario <= 0):
            continue
        punto = {
            "etiqueta": producto["nombre"],
            "valor": valor,
        }
        if secundario is not None:
            punto["valor_secundario"] = secundario
        puntos.append(punto)
    return puntos


def _grafico_pareto(
    productos: list[dict[str, Any]], campo: str
) -> list[dict[str, Any]]:
    ordenados = sorted(
        (producto for producto in productos if producto[campo] > 0),
        key=lambda producto: producto[campo],
        reverse=True,
    )
    total = sum(producto[campo] for producto in ordenados)
    acumulado = 0
    puntos = []
    for producto in ordenados:
        acumulado += producto[campo]
        puntos.append(
            {
                "etiqueta": producto["nombre"],
                "valor": producto[campo],
                "acumulado": acumulado / total if total else 0,
            }
        )
    return puntos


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
    grafico: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "pregunta": pregunta,
        "intencion": deteccion.clave,
        "titulo": titulo,
        "descripcion": descripcion,
        "lectura": lectura,
        "corte": datos["corte"],
        "fuente": chat_dbisam.ETIQUETA_FUENTE,
        "indicadores": indicadores,
        "detalle_titulo": detalle_titulo,
        "detalles": detalles,
        "grafico": grafico,
    }


def _dinero_ventas(valor: float) -> str:
    entero, decimales = f"{valor:,.2f}".split(".")
    return f"Bs. {entero.replace(',', '.')},{decimales}"


def _reporte_ventas_dbisam(
    pregunta: str,
    deteccion: DeteccionIntent,
) -> dict[str, Any]:
    desde, hasta, periodo = chat_dbisam.obtener_rango_periodo_ventas(
        deteccion, pregunta
    )
    datos_ventas = estadisticas_ventas.obtener_estadisticas(
        desde, hasta, incluir_productos=True
    )
    productos = datos_ventas["productos"]
    resumen = datos_ventas["resumen"]
    unidades_positivas = sum(
        max(producto["unidades_netas"], 0) for producto in productos
    )
    datos = {
        "corte": (
            f"{datos_ventas['fuente']} · período {desde.isoformat()} a "
            f"{hasta.isoformat()} (fecha FDI_FECHAOPERACION)"
        )
    }
    clave = deteccion.clave
    chart_productos = [
        producto for producto in productos if producto["unidades_netas"] > 0
    ]

    if clave in {
        "ventas_hoy",
        "ventas_mes",
        "ventas_periodo",
        "transacciones_hoy",
        "transacciones_mes",
        "transacciones_periodo",
    }:
        promedio = resumen["promedio_neto"]
        detalles = [
            _detalle(
                punto["periodo"],
                _dinero_ventas(punto["total_neto"]),
                f"{punto['unidades_netas']:g} unidades netas en ese período.",
            )
            for punto in datos_ventas["tendencia"]
            if punto["total_neto"] or punto["unidades_netas"]
        ]
        if not detalles:
            detalles = [
                _detalle(
                    "Sin ventas registradas",
                    _dinero_ventas(0),
                    f"No se encontraron operaciones válidas para {periodo}.",
                )
            ]
        indicadores = [
            _indicador(
                "Total neto facturado",
                _dinero_ventas(resumen["total_neto"]),
                "Suma de operaciones válidas con detalle; no equivale al dinero cobrado.",
            ),
            _indicador(
                "Ventas válidas",
                str(resumen["ventas_validas"]),
                "Operaciones vigentes con detalle, excluyendo las anuladas.",
            ),
            _indicador(
                "Promedio neto por venta",
                _dinero_ventas(promedio),
                "Total neto facturado dividido entre ventas válidas.",
            ),
            _indicador(
                "Unidades netas",
                f"{resumen['unidades_netas']:g}",
                "Suma de cantidades del detalle de venta.",
            ),
        ]
        es_conteo = clave in {
            "transacciones_hoy",
            "transacciones_mes",
            "transacciones_periodo",
        }
        titulo = (
            f"Ventas válidas {periodo}"
            if es_conteo
            else f"Resumen de ventas {periodo}"
        )
        lectura = (
            f"Se registraron {resumen['ventas_validas']} ventas válidas "
            f"durante {periodo}, con {_dinero_ventas(resumen['total_neto'])} "
            "de total neto facturado. No representa necesariamente dinero cobrado."
        )
        grafico = _grafico(
            "circular",
            f"Unidades netas por producto {periodo}",
            "Distribución por unidades del detalle de venta; no representa "
            "ingresos ni dinero cobrado.",
            _puntos_grafico(chart_productos, "unidades_netas"),
        )
        return _reporte(
            pregunta,
            deteccion,
            datos,
            titulo=titulo,
            descripcion=(
                f"Estadísticas de ventas {periodo} calculadas con operaciones "
                "vigentes que tienen detalle. Se excluyen operaciones anuladas; "
                "el total neto facturado no equivale al dinero cobrado."
            ),
            lectura=lectura,
            indicadores=indicadores,
            detalle_titulo=f"Totales por fecha de operación {periodo}",
            detalles=detalles,
            grafico=grafico,
        )

    if clave in {
        "producto_mas_vendido",
        "producto_menos_vendido",
        "productos_mas_vendidos",
    }:
        productos_con_ventas = [
            producto
            for producto in productos
            if producto["unidades_netas"] > 0
        ]
        productos_ranking = sorted(
            productos_con_ventas,
            key=lambda producto: (
                producto["unidades_netas"]
                if clave == "producto_menos_vendido"
                else -producto["unidades_netas"],
                producto["nombre"].casefold(),
                producto["codigo"],
            ),
        )
        maximo = clave != "producto_menos_vendido"
        if clave == "producto_mas_vendido":
            productos_ranking = productos_ranking[:1]
        elif clave == "productos_mas_vendidos":
            limite = (
                deteccion.limite
                if deteccion.limite is not None
                else 5
            )
            if not 1 <= limite <= 100:
                raise ValueError(
                    "Los rankings del chat admiten un límite entre 1 y 100."
                )
            productos_ranking = productos_ranking[:limite]
        else:
            productos_ranking = productos_ranking[:1]
        encabezado = "más" if maximo else "menos"
        if not productos_ranking:
            return _reporte(
                pregunta,
                deteccion,
                datos,
                titulo=f"Productos {encabezado} vendidos {periodo}",
                descripcion=(
                    "No hay productos con unidades netas positivas para ordenar "
                    "en este período."
                ),
                lectura=f"No se registran productos vendidos {periodo}.",
                indicadores=[
                    _indicador(
                        "Unidades netas",
                        f"{resumen['unidades_netas']:g}",
                        "Suma de cantidades del detalle de venta.",
                    ),
                    _indicador(
                        "Productos con venta positiva",
                        "0",
                        "No hay productos con unidades netas positivas.",
                    ),
                ],
                detalle_titulo="Productos considerados",
                detalles=[
                    _detalle(
                        "Sin productos vendidos",
                        "0 unidades",
                        f"No hay productos con venta positiva {periodo}.",
                    )
                ],
            )
        if clave == "producto_mas_vendido":
            productos_ranking = productos_ranking[:1]
        elif clave == "producto_menos_vendido":
            productos_ranking = productos_ranking[:1]
        producto_destacado = productos_ranking[0]
        total_disponible_ranking = sum(
            producto["unidades_netas"] for producto in productos_ranking
        )
        indicadores = [
            _indicador(
                "Producto destacado",
                producto_destacado["nombre"],
                f"Código {producto_destacado['codigo']}.",
            ),
            _indicador(
                "Unidades netas",
                f"{producto_destacado['unidades_netas']:g}",
                f"Unidades registradas {periodo}.",
            ),
            _indicador(
                "Productos comparados",
                str(len(productos_ranking)),
                (
                    "Productos con unidades netas positivas considerados en "
                    "el ranking."
                    if clave == "productos_mas_vendidos"
                    else "Productos con unidades netas positivas considerados."
                ),
            ),
            _indicador(
                "Unidades del ranking",
                f"{total_disponible_ranking:g}",
                (
                    f"Suma de los productos incluidos en el ranking {periodo}."
                    if clave == "productos_mas_vendidos"
                    else f"Suma de las unidades netas de la selección {periodo}."
                ),
            ),
        ]
        titulo = (
            f"Producto {encabezado} vendido {periodo}"
            if clave != "productos_mas_vendidos"
            else f"Productos más vendidos {periodo}"
        )
        return _reporte(
            pregunta,
            deteccion,
            datos,
            titulo=titulo,
            descripcion=(
                f"Orden por unidades netas en el detalle de ventas {periodo}; "
                "no representa ingresos por producto."
            ),
            lectura=(
                f"{producto_destacado['nombre']} ({producto_destacado['codigo']}) "
                f"registra {producto_destacado['unidades_netas']:g} unidades "
                f"netas {periodo}."
            ),
            indicadores=indicadores,
            detalle_titulo="Productos considerados",
            detalles=[
                _detalle(
                    producto["nombre"],
                    f"{producto['unidades_netas']:g} unidades netas",
                    f"Código: {producto['codigo']}",
                )
                for producto in productos_ranking
            ],
            grafico=_grafico(
                "barras",
                f"Unidades netas de los productos {encabezado} vendidos",
                "Compara cantidades del detalle; no representa ingresos.",
                _puntos_grafico(productos_ranking, "unidades_netas"),
            ),
        )

    producto_consultado = deteccion.producto
    productos_seleccionados = productos
    if producto_consultado is not None:
        productos_seleccionados = [
            producto
            for producto in productos
            if producto["codigo"].casefold()
            == producto_consultado["codigo"].casefold()
        ]
        if not productos_seleccionados:
            raise ValueError(
                "El producto no aparece en el catálogo de ventas de DBISAM."
            )
    elif clave not in {
        "ventas_producto_hoy",
        "ventas_producto_mes",
        "ventas_producto_periodo",
    }:
        raise ValueError("No hay estadísticas disponibles para esta pregunta.")

    productos_seleccionados = sorted(
        productos_seleccionados,
        key=lambda producto: producto["unidades_netas"],
        reverse=True,
    )
    if producto_consultado is None:
        productos_seleccionados = productos_seleccionados[:5]
    unidades_seleccionadas = sum(
        producto["unidades_netas"] for producto in productos_seleccionados
    )
    producto_destacado = (
        productos_seleccionados[0] if productos_seleccionados else None
    )
    titulo = (
        f"Unidades vendidas {periodo}"
        if producto_consultado is None
        else f"Ventas de {producto_destacado['nombre']} {periodo}"
    )
    detalles = [
        _detalle(
            producto["nombre"],
            f"{producto['unidades_netas']:g} unidades netas",
            f"Código: {producto['codigo']}",
        )
        for producto in productos_seleccionados
    ] or [
        _detalle(
            producto_consultado["nombre"],
            "0 unidades netas",
            "No se registraron unidades netas para este producto en el período.",
        )
    ]
    indicadores = [
        _indicador(
            "Unidades netas",
            f"{unidades_seleccionadas:g}",
            f"Cantidad neta registrada {periodo}.",
        ),
        _indicador(
            "Productos considerados",
            str(len(productos_seleccionados)),
            "Referencias del catálogo de ventas DBISAM.",
        ),
        _indicador(
            "Unidades netas positivas",
            f"{unidades_positivas:g}",
            "Suma de productos con ventas netas positivas del período.",
        ),
    ]
    if producto_destacado is not None:
        indicadores[1] = _indicador(
            "Producto consultado",
            producto_destacado["nombre"],
            f"Código {producto_destacado['codigo']}.",
        )
        indicadores.append(
            _indicador(
                "Participación en unidades positivas",
                _porcentaje(
                    max(producto_destacado["unidades_netas"], 0),
                    unidades_positivas,
                ),
                "Parte de las unidades netas positivas del período.",
            )
        )
    lectura = (
        f"Se registran {unidades_seleccionadas:g} unidades netas {periodo}"
        if producto_consultado is None
        else (
            f"{producto_destacado['nombre']} registra "
            f"{unidades_seleccionadas:g} unidades netas {periodo}."
            if producto_destacado
            else f"No se registran unidades netas {periodo} para "
            f"{producto_consultado['nombre']}."
        )
    )
    return _reporte(
        pregunta,
        deteccion,
        datos,
        titulo=titulo,
        descripcion=(
            f"Unidades netas calculadas con el detalle de ventas {periodo}; "
            "no representan ingresos por producto."
        ),
        lectura=lectura,
        indicadores=indicadores,
        detalle_titulo="Unidades por producto",
        detalles=detalles,
        grafico=_grafico(
            "barras",
            f"Unidades netas {periodo}",
            "Unidades agregadas por producto a partir del detalle de venta.",
            _puntos_grafico(productos_seleccionados, "unidades_netas"),
        ),
    )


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
                _indicador("Ventas del mes", f"{producto['unidades_vendidas_mes']} unidades", "Unidades vendidas en el periodo mensual."),
            ],
            detalle_titulo="Datos del producto",
            detalles=[
                _detalle(
                    producto["nombre"],
                    f"{producto['stock']} unidades",
                    f"Código: {producto['codigo']} · Marca: {producto['marca']}",
                )
            ],
            grafico=_grafico(
                "barras",
                "Existencias frente al mínimo",
                "Compara las unidades disponibles con el nivel mínimo configurado.",
                [
                    {"etiqueta": "Stock actual", "valor": producto["stock"]},
                    {
                        "etiqueta": "Stock mínimo",
                        "valor": producto["stock_minimo"],
                    },
                ],
            ),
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
                _indicador("Ventas del mes", str(vendidos), "Unidades vendidas durante el mes."),
            ],
            detalle_titulo="Productos de la marca",
            detalles=_detalle_inventario(seleccion),
            grafico=_grafico(
                "barras",
                "Existencias por producto",
                "Unidades disponibles para cada producto de la marca.",
                _puntos_grafico(seleccion, "stock"),
            ),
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
                _indicador("Productos analizados", str(len(productos)), "Tamaño del catálogo consultado."),
            ],
            detalle_titulo="Orden por existencias",
            detalles=_detalle_inventario(ordenados),
            grafico=_grafico(
                "barras",
                "Existencias por producto",
                "Compara las unidades disponibles en el catálogo.",
                _puntos_grafico(ordenados, "stock"),
            ),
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
            _indicador("Productos analizados", str(len(productos)), "Tamaño del catálogo consultado."),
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
            grafico=None,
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
            grafico=_grafico(
                "barras_apiladas",
                "Stock actual y faltante para el mínimo",
                "Cada barra suma las existencias actuales y las unidades que faltan para alcanzar el mínimo configurado.",
                _puntos_grafico(
                    [
                        {
                            **producto,
                            "faltante": max(
                                producto["stock_minimo"] - producto["stock"],
                                0,
                            ),
                        }
                        for producto in ordenados
                    ],
                    "stock",
                    campo_secundario="faltante",
                ),
            ),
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
            _indicador("Productos", str(len(productos)), "Artículos incluidos en el catálogo consultado."),
            _indicador("Unidades en stock", str(total_stock), "Suma de existencias actuales."),
            _indicador("En o bajo el mínimo", str(len(bajo_minimo)), "Productos que requieren revisar su nivel de reposición."),
            _indicador("Agotados", str(len(agotados)), "Productos con stock igual a cero."),
        ],
        detalle_titulo="Existencias por producto",
        detalles=_detalle_inventario(productos),
        grafico=_grafico(
            "circular",
            "Distribución de existencias",
            "Participación de cada producto en las unidades totales disponibles.",
            _puntos_grafico(productos, "stock"),
        ),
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
                _indicador("Ventas registradas", _dinero(ventas), f"Suma de ventas {periodo} en el conjunto consultado."),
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
            grafico=(
                _grafico(
                    "circular",
                    f"Unidades vendidas por producto {periodo}",
                    "Porcentaje de unidades vendidas que aporta cada producto; no representa ingresos.",
                    _puntos_grafico(productos, campo_unidades),
                )
                if clave in {"ventas_hoy", "ventas_mes"}
                and len(_puntos_grafico(productos, campo_unidades)) > 1
                else None
            ),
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
                "en el conjunto consultado; no representa ingresos por producto."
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
            grafico=_grafico(
                "pareto" if clave == "productos_mas_vendidos" else "barras",
                (
                    "Contribución acumulada a las ventas del mes"
                    if clave == "productos_mas_vendidos"
                    else titulo
                ),
                (
                    "Barras: unidades vendidas. Línea: porcentaje acumulado del total mensual."
                    if clave == "productos_mas_vendidos"
                    else "Compara las unidades vendidas este mes por producto."
                ),
                (
                    _grafico_pareto(productos, "unidades_vendidas_mes")
                    if clave == "productos_mas_vendidos"
                    else _puntos_grafico(
                        ordenados, "unidades_vendidas_mes"
                    )
                ),
            ),
        )

    campo = (
        "unidades_vendidas_hoy"
        if clave == "ventas_producto_hoy"
        else "unidades_vendidas_mes"
    )
    if clave == "ventas_producto_hoy":
        periodo = "hoy"
    else:
        periodo = chat_dbisam.obtener_rango_periodo_ventas(
            deteccion, pregunta
        )[2]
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
            _indicador("Stock actual", str(producto["stock"]), "Existencias disponibles al corte del conjunto consultado."),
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
        grafico=(
            None
            if producto is not None
            else _grafico(
                "barras",
                f"Unidades vendidas {periodo} por producto",
                "Compara unidades por producto; no representa ingresos.",
                _puntos_grafico(productos, campo),
            )
        ),
    )


def _reporte_dbisam(
    pregunta: str,
    deteccion: DeteccionIntent,
    datos: dict[str, Any],
) -> dict[str, Any]:
    productos = datos["productos"]
    con_existencia = [
        producto for producto in productos if producto["stock"] is not None
    ]
    resumen = datos["resumen"]
    clave = deteccion.clave
    productos_detalle: list[dict[str, Any]] = []
    detalle_titulo = "Productos considerados"
    detalles_resumen: list[dict[str, str]] | None = None

    if clave == "stock_producto":
        producto = deteccion.producto
        if producto is None or producto["stock"] is None:
            raise ValueError(
                "No hay una fila de existencia para generar estadísticas."
            )
        titulo = f"Existencias: {producto['nombre']}"
        lectura = (
            f"SinvDep registra {producto['stock']:g} unidades para "
            f"{producto['nombre']} ({producto['codigo']})."
        )
        productos_detalle = [producto]
        indicadores = [
            _indicador(
                "Existencia registrada",
                f"{producto['stock']:g} unidades",
                "Cantidad leída de SinvDep en la copia de pruebas.",
            ),
            _indicador(
                "Código",
                producto["codigo"],
                "Código de producto en Sinventario.",
            ),
            _indicador(
                "Marca",
                producto["marca"] or "Sin marca registrada",
                "Marca indicada en Sinventario.",
            ),
        ]
    elif clave == "stock_marca":
        if deteccion.marca is None:
            raise ValueError("Indique una marca para generar sus estadísticas.")
        productos_detalle = [
            producto
            for producto in con_existencia
            if producto["marca"].casefold() == deteccion.marca.casefold()
        ]
        if not productos_detalle:
            raise ValueError("No hay existencias registradas para esa marca.")
        unidades = sum(producto["stock"] for producto in productos_detalle)
        titulo = f"Existencias registradas: {deteccion.marca}"
        lectura = (
            f"SinvDep registra {unidades:g} unidades en "
            f"{len(productos_detalle)} productos de {deteccion.marca}."
        )
        indicadores = [
            _indicador(
                "Productos con registro",
                str(len(productos_detalle)),
                "Productos de esta marca presentes en SinvDep.",
            ),
            _indicador(
                "Unidades registradas",
                f"{unidades:g}",
                "Suma de la existencia registrada para la marca.",
            ),
        ]
    elif clave in {"producto_mas_stock", "producto_menos_stock"}:
        if not con_existencia:
            raise ValueError("SinvDep no contiene existencias para comparar.")
        ascendente = clave == "producto_menos_stock"
        ordenados = sorted(
            con_existencia,
            key=lambda item: (
                item["stock"] if ascendente else -item["stock"],
                item["nombre"].casefold(),
                item["codigo"],
            ),
        )
        if deteccion.limite is not None:
            if not 1 <= deteccion.limite <= 100:
                raise ValueError(
                    "Los listados de existencias admiten un límite entre 1 y 100."
                )
            productos_detalle = ordenados[: deteccion.limite]
            titulo = (
                "Productos con menos existencias"
                if ascendente
                else "Productos con más existencias"
            )
            lectura = (
                f"Se incluyen {len(productos_detalle)} productos ordenados "
                f"de {'menor a mayor' if ascendente else 'mayor a menor'} "
                "existencia registrada."
            )
            indicadores = [
                _indicador(
                    "Productos incluidos",
                    str(len(productos_detalle)),
                    "Resultados del límite solicitado.",
                ),
                _indicador(
                    "Productos comparados",
                    str(len(con_existencia)),
                    "Productos con existencia registrada considerados.",
                ),
            ]
        else:
            producto = ordenados[0]
            productos_detalle = [producto]
            titulo = (
                "Mayor existencia registrada"
                if not ascendente
                else "Menor existencia registrada"
            )
            lectura = (
                f"{producto['nombre']} ({producto['codigo']}) tiene "
                f"{producto['stock']:g} unidades registradas, entre "
                f"{len(con_existencia)} productos con fila en SinvDep."
            )
            indicadores = [
                _indicador(
                    "Producto",
                    producto["nombre"],
                    f"Código {producto['codigo']}.",
                ),
                _indicador(
                    "Existencia registrada",
                    f"{producto['stock']:g} unidades",
                    "Cantidad leída de SinvDep.",
                ),
            ]
    elif clave == "stock_total":
        total = resumen["unidades_registradas"]
        productos_detalle = sorted(
            con_existencia,
            key=lambda item: item["stock"],
            reverse=True,
        )[:10]
        titulo = "Existencias registradas en SinvDep"
        lectura = (
            f"SinvDep registra {total:g} unidades para "
            f"{resumen['productos_con_existencia']} productos. "
            f"{resumen['productos_sin_fila_existencia']} productos del catálogo "
            "no tienen fila de existencia y no se consideran stock cero."
        )
        indicadores = [
            _indicador(
                "Unidades registradas",
                f"{total:g}",
                "Suma de las filas de existencia de SinvDep.",
            ),
            _indicador(
                "Productos con existencia",
                str(resumen["productos_con_existencia"]),
                "Productos con una fila de existencia en SinvDep.",
            ),
            _indicador(
                "Sin fila de existencia",
                str(resumen["productos_sin_fila_existencia"]),
                "No se interpreta como cero unidades.",
            ),
        ]
    elif clave in {"cantidad_productos", "resumen_inventario"}:
        detalle_titulo = "Cobertura del catálogo"
        titulo = (
            "Resumen del catálogo"
            if clave == "resumen_inventario"
            else "Cantidad de productos"
        )
        lectura = (
            f"Sinventario contiene {resumen['productos_catalogo']} productos; "
            f"{resumen['productos_con_existencia']} tienen fila en SinvDep y "
            f"{resumen['productos_sin_fila_existencia']} no."
        )
        indicadores = [
            _indicador(
                "Productos en catálogo",
                str(resumen["productos_catalogo"]),
                "Registros leídos de Sinventario.",
            ),
            _indicador(
                "Con existencia registrada",
                str(resumen["productos_con_existencia"]),
                "Productos con fila en SinvDep.",
            ),
            _indicador(
                "Sin fila de existencia",
                str(resumen["productos_sin_fila_existencia"]),
                "No se interpreta como cero unidades.",
            ),
        ]
        detalles_resumen = [
            _detalle(
                "Productos en catálogo",
                str(resumen["productos_catalogo"]),
                "Registros leídos de Sinventario.",
            ),
            _detalle(
                "Con existencia registrada",
                str(resumen["productos_con_existencia"]),
                "Productos con fila en SinvDep.",
            ),
            _detalle(
                "Sin fila de existencia",
                str(resumen["productos_sin_fila_existencia"]),
                "No se interpreta como cero unidades.",
            ),
        ]
    else:
        raise ValueError("No hay estadísticas disponibles para esta pregunta.")

    puntos_grafico = (
        [
            {"etiqueta": producto["nombre"], "valor": producto["stock"]}
            for producto in productos_detalle
        ]
        if clave in {"producto_mas_stock", "producto_menos_stock"}
        else _puntos_grafico(productos_detalle, "stock")
    )
    grafico = _grafico(
        "barras",
        "Existencias registradas por producto",
        "Compara las existencias registradas de los productos incluidos.",
        puntos_grafico,
    )
    return _reporte(
        pregunta,
        deteccion,
        datos,
        titulo=titulo,
        descripcion=(
            "Estadísticas calculadas con el catálogo Sinventario y las "
            "existencias registradas en SinvDep. Una fila faltante no se "
            "interpreta como existencia cero."
        ),
        lectura=lectura,
        indicadores=indicadores,
        detalle_titulo=detalle_titulo,
        detalles=(
            detalles_resumen
            if detalles_resumen is not None
            else [
                _detalle(
                    producto["nombre"],
                    f"{producto['stock']:g} unidades",
                    f"Código: {producto['codigo']} · "
                    f"Marca: {producto['marca'] or 'Sin marca registrada'}",
                )
                for producto in productos_detalle
            ]
        ),
        grafico=grafico,
    )


def generar_estadisticas(pregunta: str) -> dict[str, Any]:
    datos = chat_dbisam._cargar_datos()
    deteccion = detectar(pregunta, datos["productos"])
    if not chat_dbisam.permite_estadisticas(deteccion) or deteccion is None:
        raise ValueError("No hay estadísticas disponibles para esta pregunta")
    if chat_dbisam.es_intent_ventas(deteccion):
        return _reporte_ventas_dbisam(pregunta, deteccion)
    return _reporte_dbisam(pregunta, deteccion, datos)


def _lineas_texto_pdf(
    texto: str,
    ancho: float,
    fuente: str,
    tamano: float,
) -> list[str]:
    lineas: list[str] = []
    linea = ""
    for palabra in str(texto).split():
        fragmentos: list[str] = []
        fragmento = ""
        for caracter in palabra:
            candidato = fragmento + caracter
            if fragmento and fitz.get_text_length(
                candidato, fontname=fuente, fontsize=tamano
            ) > ancho:
                fragmentos.append(fragmento)
                fragmento = caracter
            else:
                fragmento = candidato
        if fragmento:
            fragmentos.append(fragmento)

        for parte in fragmentos:
            candidato = f"{linea} {parte}".strip()
            if linea and fitz.get_text_length(
                candidato, fontname=fuente, fontsize=tamano
            ) > ancho:
                lineas.append(linea)
                linea = parte
            else:
                linea = candidato

    if linea or not lineas:
        lineas.append(linea)
    return lineas


def _insertar_texto_ajustado_pdf(
    pagina: fitz.Page,
    rectangulo: fitz.Rect,
    texto: str,
    fuente: str,
    tamano_maximo: float,
    color: tuple[float, float, float],
) -> None:
    for paso in range(int(tamano_maximo * 2), 11, -1):
        tamano = paso / 2
        lineas = _lineas_texto_pdf(
            texto,
            rectangulo.width,
            fuente,
            tamano,
        )
        restante = pagina.insert_textbox(
            rectangulo,
            "\n".join(lineas),
            fontname=fuente,
            fontsize=tamano,
            color=color,
        )
        if restante >= 0:
            return
    raise ValueError("No se pudo ajustar el texto en el informe PDF.")


def _dibujar_pie_pdf(
    pagina: fitz.Page,
    informe: dict[str, Any],
) -> None:
    pagina.insert_textbox(
        fitz.Rect(48, 795, 547, 823),
        f"Fuente: {informe['fuente']}  |  Corte: {informe['corte']}",
        fontname="helv",
        fontsize=7.5,
        color=(0.35, 0.38, 0.45),
    )


def generar_pdf(informe: dict[str, Any]) -> bytes:
    documento = fitz.open()
    pagina = documento.new_page(width=595, height=842)
    tinta = (0.11, 0.14, 0.31)
    azul = (0.17, 0.24, 0.46)
    suave = (0.95, 0.96, 0.98)
    borde = (0.83, 0.86, 0.91)
    colores = [
        (0.145, 0.388, 0.922),
        (0.173, 0.714, 0.784),
        (0.420, 0.275, 0.757),
        (0.706, 0.325, 0.035),
        (0.184, 0.420, 0.310),
        (0.851, 0.275, 0.937),
        (0.882, 0.114, 0.282),
        (0.031, 0.569, 0.698),
        (0.396, 0.639, 0.051),
        (0.918, 0.345, 0.047),
    ]

    pagina.draw_rect(fitz.Rect(0, 0, 595, 9), color=None, fill=azul)
    pagina.insert_text(
        (48, 42),
        "FIPCA FERRETERIA  |  REPORTE DE ESTADISTICAS",
        fontname="hebo",
        fontsize=9,
        color=azul,
    )
    _insertar_texto_ajustado_pdf(
        pagina,
        fitz.Rect(48, 54, 547, 88),
        informe["titulo"],
        "hebo",
        19,
        tinta,
    )
    _insertar_texto_ajustado_pdf(
        pagina,
        fitz.Rect(48, 92, 547, 127),
        "Consulta: " + informe["pregunta"],
        "helv",
        8.5,
        (0.31, 0.35, 0.42),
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
            fitz.Rect(x + 11, y + 24, x + tarjeta_ancho - 10, y + 50),
            indicador["valor"],
            fontname="hebo",
            fontsize=14,
            color=tinta,
        )
        pagina.insert_textbox(
            fitz.Rect(x + 11, y + 52, x + tarjeta_ancho - 10, y + 74),
            indicador["descripcion"],
            fontname="helv",
            fontsize=7.5,
            color=(0.31, 0.35, 0.42),
        )

    y_contenido = inicio_y + (
        (len(indicadores) + 1) // 2
    ) * (tarjeta_alto + 9) + 16
    grafico = informe.get("grafico")
    if grafico:
        nombre_tipo = {
            "barras": "Gráfico de barras",
            "circular": "Gráfico circular",
            "barras_apiladas": "Gráfico de barras apiladas",
            "pareto": "Gráfico de Pareto",
        }.get(grafico["tipo"], "Gráfico")
        valores_grafico = grafico["valores"]
        grafico_limitado = len(valores_grafico) > 10
        if grafico_limitado:
            grafico = {
                **grafico,
                "valores": sorted(
                    valores_grafico,
                    key=lambda punto: punto["valor"],
                    reverse=True,
                )[:10],
            }
        pagina.insert_text(
            (48, y_contenido),
            f"{nombre_tipo}"
            f"{' (10 mayores)' if grafico_limitado else ''}: "
            f"{grafico['titulo']}",
            fontname="hebo",
            fontsize=10,
            color=tinta,
        )
        descripcion_grafico = grafico["descripcion"]
        if grafico["tipo"] == "barras":
            descripcion_grafico += (
                " Cada color representa el producto identificado en la leyenda."
            )
        pagina.insert_textbox(
            fitz.Rect(48, y_contenido + 4, 547, y_contenido + 25),
            descripcion_grafico,
            fontname="helv",
            fontsize=7.5,
            color=(0.31, 0.35, 0.42),
        )
        _dibujar_grafico_pdf(
            pagina,
            grafico,
            fitz.Rect(48, y_contenido + 27, 547, y_contenido + 150),
            colores,
            tinta,
            borde,
        )
        y_contenido += 163
        y_contenido = _dibujar_leyenda_grafico_pdf(
            pagina,
            grafico,
            y_contenido,
            colores,
            tinta,
        )

    pagina.insert_text(
        (48, y_contenido),
        "Lectura rápida",
        fontname="hebo",
        fontsize=10,
        color=tinta,
    )
    pagina.insert_textbox(
        fitz.Rect(48, y_contenido + 7, 547, y_contenido + 51),
        informe["lectura"],
        fontname="helv",
        fontsize=9,
        color=tinta,
    )
    y_contenido += 60

    for pagina in documento:
        _dibujar_pie_pdf(pagina, informe)

    salida = BytesIO()
    documento.save(salida, deflate=True)
    documento.close()
    return salida.getvalue()


def _dibujar_leyenda_grafico_pdf(
    pagina: fitz.Page,
    grafico: dict[str, Any],
    y: int,
    colores: list[tuple[float, float, float]],
    tinta: tuple[float, float, float],
) -> int:
    tipo = grafico["tipo"]
    valores = grafico["valores"]
    elementos: list[tuple[tuple[float, float, float], str]] = []
    if tipo == "barras":
        elementos = [
            (
                colores[indice % len(colores)],
                f"{punto['etiqueta']}: {punto['valor']:g} unidades",
            )
            for indice, punto in enumerate(valores)
        ]
    elif tipo == "circular":
        total = sum(punto["valor"] for punto in valores)
        elementos = [
            (
                colores[indice % len(colores)],
                f"{punto['etiqueta']}: {punto['valor']:g} "
                f"({_porcentaje(punto['valor'], total)})",
            )
            for indice, punto in enumerate(valores)
        ]
    elif tipo == "barras_apiladas":
        elementos = [
            (colores[0], "Stock actual"),
            (colores[3], "Faltante para el mínimo"),
        ]
    elif tipo == "pareto":
        elementos = [
            (
                colores[indice % len(colores)],
                f"{punto['etiqueta']}: {punto['valor']:g} unidades, "
                f"{punto['acumulado'] * 100:.1f}% acumulado",
            )
            for indice, punto in enumerate(valores)
        ]
        elementos.append((tinta, "Línea: porcentaje acumulado"))
    if not elementos:
        return y

    lineas_elementos = [
        _lineas_texto_pdf(texto, 234, "helv", 6.5)
        for _, texto in elementos
    ]
    pagina.insert_text(
        (48, y + 8),
        "Leyenda del gráfico",
        fontname="hebo",
        fontsize=7.5,
        color=tinta,
    )
    filas = (len(elementos) + 1) // 2
    alturas_filas = []
    for fila in range(filas):
        indices = [fila, fila + filas]
        cantidad_lineas = max(
            (
                len(lineas_elementos[indice])
                for indice in indices
                if indice < len(elementos)
            ),
            default=1,
        )
        alturas_filas.append(max(18, cantidad_lineas * 8 + 2))
    desplazamientos = [sum(alturas_filas[:fila]) for fila in range(filas)]
    for indice, (color, texto) in enumerate(elementos):
        columna = indice // filas
        fila = indice % filas
        x = 48 + columna * 250
        y_fila = y + 13 + desplazamientos[fila]
        pagina.draw_rect(
            fitz.Rect(x, y_fila + 2, x + 8, y_fila + 10),
            color=None,
            fill=color,
        )
        pagina.insert_textbox(
            fitz.Rect(
                x + 12,
                y_fila,
                x + 246,
                y_fila + alturas_filas[fila] - 1,
            ),
            "\n".join(lineas_elementos[indice]),
            fontname="helv",
            fontsize=6.5,
            color=tinta,
        )
    y_nueva = y + 14 + sum(alturas_filas)
    pagina.insert_textbox(
        fitz.Rect(48, y_nueva, 547, y_nueva + 10),
        "Cada color representa el producto identificado en la leyenda.",
        fontname="helv",
        fontsize=6.5,
        color=tinta,
    )
    return y_nueva + 12


def _dibujar_grafico_pdf(
    pagina: fitz.Page,
    grafico: dict[str, Any],
    area: fitz.Rect,
    colores: list[tuple[float, float, float]],
    tinta: tuple[float, float, float],
    borde: tuple[float, float, float],
) -> None:
    valores = grafico["valores"]
    if not valores:
        return

    tipo = grafico["tipo"]
    if tipo == "circular":
        centro = fitz.Point(area.x0 + 85, area.y0 + area.height / 2)
        radio = min(53, area.height / 2 - 4)
        total = sum(punto["valor"] for punto in valores)
        angulo = -90.0
        for indice, punto in enumerate(valores):
            proporcion = punto["valor"] / total if total else 0
            siguiente = angulo + proporcion * 360
            pasos = max(3, int(proporcion * 48))
            puntos = [centro]
            for paso in range(pasos + 1):
                theta = math.radians(
                    angulo + (siguiente - angulo) * paso / pasos
                )
                puntos.append(
                    fitz.Point(
                        centro.x + radio * math.cos(theta),
                        centro.y + radio * math.sin(theta),
                    )
                )
            pagina.draw_polyline(
                puntos,
                color=(1, 1, 1),
                fill=colores[indice % len(colores)],
                width=0.6,
                closePath=True,
            )
            angulo = siguiente
        return

    if tipo == "pareto":
        izquierda = area.x0 + 22
        derecha = area.x1 - 20
        arriba = area.y0 + 8
        abajo = area.y1 - 24
        ancho = derecha - izquierda
        alto = abajo - arriba
        maximo = max(punto["valor"] for punto in valores) or 1
        paso = ancho / len(valores)
        puntos_linea = []
        for marca in range(5):
            fraccion = marca / 4
            y = abajo - fraccion * alto
            pagina.draw_line(
                fitz.Point(izquierda, y),
                fitz.Point(derecha, y),
                color=borde,
                width=0.4,
            )
            pagina.insert_text(
                (area.x0, y + 2),
                str(round(fraccion * maximo)),
                fontname="helv",
                fontsize=6,
                color=tinta,
            )
            pagina.insert_text(
                (derecha + 4, y + 2),
                f"{int(fraccion * 100)}%",
                fontname="helv",
                fontsize=6,
                color=tinta,
            )
        for indice, punto in enumerate(valores):
            centro_x = izquierda + paso * (indice + 0.5)
            alto_barra = (punto["valor"] / maximo) * alto
            pagina.draw_rect(
                fitz.Rect(
                    centro_x - paso * 0.24,
                    abajo - alto_barra,
                    centro_x + paso * 0.24,
                    abajo,
                ),
                color=None,
                fill=colores[indice % len(colores)],
            )
            puntos_linea.append(
                fitz.Point(
                    centro_x,
                    abajo - punto["acumulado"] * alto,
                )
            )
            pagina.insert_textbox(
                fitz.Rect(
                    centro_x - paso / 2 + 1,
                    abajo + 3,
                    centro_x + paso / 2 - 1,
                    area.y1,
                ),
                punto["etiqueta"][:15],
                fontname="helv",
                fontsize=5.5,
                color=tinta,
                align=1,
            )
        if len(puntos_linea) > 1:
            pagina.draw_polyline(
                puntos_linea,
                color=tinta,
                width=1.5,
            )
        for punto in puntos_linea:
            pagina.draw_circle(
                punto,
                2.2,
                color=tinta,
                fill=tinta,
            )
        return

    izquierda = area.x0 + 155
    derecha = area.x1 - 30
    arriba = area.y0 + 4
    alto_fila = min(21, (area.height - 8) / len(valores))
    maximo = max(
        punto["valor"] + punto.get("valor_secundario", 0)
        for punto in valores
    ) or 1
    ancho = derecha - izquierda
    for indice, punto in enumerate(valores):
        y = arriba + indice * alto_fila
        color_barra = (
            colores[indice % len(colores)]
            if tipo == "barras"
            else colores[0]
        )
        if tipo == "barras":
            etiqueta = punto["etiqueta"]
            if len(etiqueta) > 36:
                etiqueta = etiqueta[:35] + "…"
            pagina.draw_rect(
                fitz.Rect(area.x0 + 1, y + 2, area.x0 + 9, y + 10),
                color=None,
                fill=color_barra,
            )
            pagina.insert_textbox(
                fitz.Rect(area.x0 + 13, y, izquierda - 8, y + alto_fila - 1),
                etiqueta,
                fontname="helv",
                fontsize=6.5,
                color=tinta,
                align=2,
            )
        else:
            pagina.insert_textbox(
                fitz.Rect(area.x0, y, izquierda - 8, y + alto_fila - 1),
                punto["etiqueta"],
                fontname="helv",
                fontsize=6.5,
                color=tinta,
                align=2,
            )
        ancho_primario = punto["valor"] / maximo * ancho
        pagina.draw_rect(
            fitz.Rect(
                izquierda,
                y + 3,
                izquierda + ancho_primario,
                y + alto_fila - 3,
            ),
            color=None,
            fill=color_barra,
        )
        if tipo == "barras_apiladas":
            ancho_secundario = (
                punto.get("valor_secundario", 0) / maximo * ancho
            )
            pagina.draw_rect(
                fitz.Rect(
                    izquierda + ancho_primario,
                    y + 3,
                    izquierda + ancho_primario + ancho_secundario,
                    y + alto_fila - 3,
                ),
                color=None,
                fill=colores[3],
            )
            etiqueta_valor = (
                f"{punto['valor']} actual + "
                f"{punto.get('valor_secundario', 0)} faltantes"
            )
        else:
            etiqueta_valor = str(punto["valor"])
        pagina.insert_text(
            (
                min(
                    izquierda
                    + ancho_primario
                    + (ancho_secundario if tipo == "barras_apiladas" else 0)
                    + 4,
                    derecha - 24,
                ),
                y + alto_fila - 5,
            ),
            etiqueta_valor,
            fontname="helv",
            fontsize=6,
            color=tinta,
        )
def _dibujar_grafico_pdf_legado(
    pagina: fitz.Page,
    grafico: dict[str, Any],
    area: fitz.Rect,
    colores: list[tuple[float, float, float]],
    tinta: tuple[float, float, float],
    borde: tuple[float, float, float],
) -> None:
    valores = grafico["valores"]
    if not valores:
        return

    tipo = grafico["tipo"]
    if tipo == "circular":
        centro = fitz.Point(area.x0 + 85, area.y0 + area.height / 2)
        radio = min(53, area.height / 2 - 4)
        total = sum(punto["valor"] for punto in valores)
        angulo = -90.0
        for indice, punto in enumerate(valores):
            proporcion = punto["valor"] / total if total else 0
            siguiente = angulo + proporcion * 360
            pasos = max(3, int(proporcion * 48))
            puntos = [centro]
            for paso in range(pasos + 1):
                theta = math.radians(
                    angulo + (siguiente - angulo) * paso / pasos
                )
                puntos.append(
                    fitz.Point(
                        centro.x + radio * math.cos(theta),
                        centro.y + radio * math.sin(theta),
                    )
                )
            pagina.draw_polyline(
                puntos,
                color=(1, 1, 1),
                fill=colores[indice % len(colores)],
                width=0.6,
                closePath=True,
            )
            angulo = siguiente

        x_leyenda = area.x0 + 165
        y_leyenda = area.y0 + 11
        for indice, punto in enumerate(valores):
            color = colores[indice % len(colores)]
            pagina.draw_rect(
                fitz.Rect(x_leyenda, y_leyenda, x_leyenda + 8, y_leyenda + 8),
                color=None,
                fill=color,
            )
            total = sum(item["valor"] for item in valores)
            pagina.insert_textbox(
                fitz.Rect(
                    x_leyenda + 14,
                    y_leyenda - 2,
                    area.x1 - 4,
                    y_leyenda + 14,
                ),
                f"{punto['etiqueta']}: {punto['valor']} "
                f"({_porcentaje(punto['valor'], total)})",
                fontname="helv",
                fontsize=7,
                color=tinta,
            )
            y_leyenda += 20
        return

    if tipo == "pareto":
        izquierda = area.x0 + 22
        derecha = area.x1 - 20
        arriba = area.y0 + 8
        abajo = area.y1 - 24
        ancho = derecha - izquierda
        alto = abajo - arriba
        maximo = max(punto["valor"] for punto in valores) or 1
        paso = ancho / len(valores)
        centros = []
        for marca in range(5):
            fraccion = marca / 4
            y = abajo - fraccion * alto
            pagina.draw_line(
                fitz.Point(izquierda, y),
                fitz.Point(derecha, y),
                color=borde,
                width=0.4,
            )
            pagina.insert_text(
                (area.x0, y + 2),
                str(round(fraccion * maximo)),
                fontname="helv",
                fontsize=6,
                color=tinta,
            )
            pagina.insert_text(
                (derecha + 4, y + 2),
                f"{int(fraccion * 100)}%",
                fontname="helv",
                fontsize=6,
                color=tinta,
            )
        puntos_linea = []
        for indice, punto in enumerate(valores):
            centro_x = izquierda + paso * (indice + 0.5)
            centros.append(centro_x)
            alto_barra = (punto["valor"] / maximo) * alto
            pagina.draw_rect(
                fitz.Rect(
                    centro_x - paso * 0.24,
                    abajo - alto_barra,
                    centro_x + paso * 0.24,
                    abajo,
                ),
                color=None,
                fill=colores[0],
            )
            puntos_linea.append(
                fitz.Point(
                    centro_x,
                    abajo - punto["acumulado"] * alto,
                )
            )
            pagina.insert_textbox(
                fitz.Rect(
                    centro_x - paso / 2 + 1,
                    abajo + 3,
                    centro_x + paso / 2 - 1,
                    area.y1,
                ),
                punto["etiqueta"][:15],
                fontname="helv",
                fontsize=5.5,
                color=tinta,
                align=1,
            )
        if len(puntos_linea) > 1:
            pagina.draw_polyline(
                puntos_linea,
                color=colores[2],
                width=1.5,
            )
        for punto in puntos_linea:
            pagina.draw_circle(
                punto,
                2.2,
                color=colores[2],
                fill=colores[2],
            )
        return

    izquierda = area.x0 + 155
    derecha = area.x1 - 30
    arriba = area.y0 + 4
    alto_fila = min(21, (area.height - 8) / len(valores))
    maximo = max(
        punto["valor"] + punto.get("valor_secundario", 0)
        for punto in valores
    ) or 1
    ancho = derecha - izquierda
    for indice, punto in enumerate(valores):
        y = arriba + indice * alto_fila
        color_barra = (
            colores[indice % len(colores)]
            if tipo == "barras"
            else colores[0]
        )
        if tipo == "barras":
            etiqueta = punto["etiqueta"]
            if len(etiqueta) > 36:
                etiqueta = etiqueta[:35] + "…"
            pagina.draw_rect(
                fitz.Rect(area.x0 + 1, y + 2, area.x0 + 9, y + 10),
                color=None,
                fill=color_barra,
            )
            pagina.insert_textbox(
                fitz.Rect(area.x0 + 13, y, izquierda - 8, y + alto_fila - 1),
                etiqueta,
                fontname="helv",
                fontsize=6.5,
                color=tinta,
                align=2,
            )
        else:
            pagina.insert_textbox(
                fitz.Rect(area.x0, y, izquierda - 8, y + alto_fila - 1),
                punto["etiqueta"],
                fontname="helv",
                fontsize=6.5,
                color=tinta,
                align=2,
            )
        ancho_primario = punto["valor"] / maximo * ancho
        pagina.draw_rect(
            fitz.Rect(
                izquierda,
                y + 3,
                izquierda + ancho_primario,
                y + alto_fila - 3,
            ),
            color=None,
            fill=color_barra,
        )
        if tipo == "barras_apiladas":
            ancho_secundario = (
                punto.get("valor_secundario", 0) / maximo * ancho
            )
            pagina.draw_rect(
                fitz.Rect(
                    izquierda + ancho_primario,
                    y + 3,
                    izquierda + ancho_primario + ancho_secundario,
                    y + alto_fila - 3,
                ),
                color=None,
                fill=colores[3],
            )
            etiqueta_valor = (
                f"{punto['valor']} actual + "
                f"{punto.get('valor_secundario', 0)} faltantes"
            )
        else:
            etiqueta_valor = str(punto["valor"])
        pagina.insert_text(
            (
                min(
                    izquierda
                    + ancho_primario
                    + (ancho_secundario if tipo == "barras_apiladas" else 0)
                    + 4,
                    derecha - 24,
                ),
                y + alto_fila - 5,
            ),
            etiqueta_valor,
            fontname="helv",
            fontsize=6,
            color=tinta,
        )


def _dibujar_leyenda_barras_pdf(
    pagina: fitz.Page,
    valores: list[dict[str, Any]],
    y: int,
    colores: list[tuple[float, float, float]],
    tinta: tuple[float, float, float],
) -> int:
    if not valores:
        return y

    pagina.insert_text(
        (48, y + 8),
        "Leyenda por producto",
        fontname="hebo",
        fontsize=7.5,
        color=tinta,
    )
    filas = (len(valores) + 1) // 2
    for indice, punto in enumerate(valores):
        columna = indice // filas
        fila = indice % filas
        x = 48 + columna * 250
        y_fila = y + 13 + fila * 18
        pagina.draw_rect(
            fitz.Rect(x, y_fila + 2, x + 8, y_fila + 10),
            color=None,
            fill=colores[indice % len(colores)],
        )
        pagina.insert_textbox(
            fitz.Rect(x + 12, y_fila, x + 246, y_fila + 17),
            f"{punto['etiqueta']}: {punto['valor']} unidades",
            fontname="helv",
            fontsize=6.5,
            color=tinta,
        )
    return y + 14 + filas * 18
