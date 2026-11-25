"""Consultas deterministas sobre el inventario ficticio de demostracion."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.services.chat_intents import DeteccionIntent, detectar, normalizar

RUTA_DATOS_DEMO = (
    Path(__file__).resolve().parents[1] / "data" / "chat_inventario_demo.json"
)
ETIQUETA_FUENTE = "Datos ficticios de demostracion"


@lru_cache(maxsize=1)
def _cargar_datos() -> dict[str, Any]:
    try:
        datos = json.loads(RUTA_DATOS_DEMO.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(
            "No se pudieron cargar los datos de demostracion del chat"
        ) from exc

    if (
        not isinstance(datos, dict)
        or not isinstance(datos.get("resumen"), dict)
        or not isinstance(datos.get("productos"), list)
        or not datos["productos"]
    ):
        raise RuntimeError(
            "El archivo de datos de demostracion del chat no tiene un formato valido"
        )
    return datos


def _producto_mas(
    productos: list[dict[str, Any]], campo: str, *, mayor: bool = True
) -> dict[str, Any]:
    return max(productos, key=lambda item: item[campo]) if mayor else min(
        productos, key=lambda item: item[campo]
    )


def permite_estadisticas(deteccion: DeteccionIntent | None) -> bool:
    if deteccion is None:
        return False
    if deteccion.clave == "stock_producto" and deteccion.producto is None:
        return False
    if deteccion.clave == "stock_marca" and deteccion.marca is None:
        return False
    return True


def estadisticas_disponibles(pregunta: str) -> bool:
    productos = _cargar_datos()["productos"]
    return permite_estadisticas(detectar(pregunta, productos))


def _responder_intent(
    deteccion: DeteccionIntent,
    productos: list[dict[str, Any]],
    resumen: dict[str, Any],
) -> str:
    clave = deteccion.clave
    producto = deteccion.producto

    if clave == "stock_agotado":
        agotados = [item for item in productos if item["stock"] <= 0]
        detalle = "\n".join(f"- {item['nombre']} ({item['codigo']})" for item in agotados)
        return (
            f"Hay {len(agotados)} productos agotados:\n{detalle}"
            if agotados
            else "No hay productos agotados en estos datos."
        )

    if clave == "stock_bajo":
        bajos = [
            item for item in productos if item["stock"] <= item["stock_minimo"]
        ]
        detalle = "\n".join(
            f"- {item['nombre']}: {item['stock']} (minimo {item['stock_minimo']})"
            for item in bajos
        )
        return (
            f"Hay {len(bajos)} productos en o bajo su stock minimo:\n{detalle}"
            if bajos
            else "No hay productos bajo su stock minimo en estos datos."
        )

    if clave == "stock_producto":
        if producto is None:
            return "Indique el nombre o codigo del producto para consultar su stock."
        return (
            f"{producto['nombre']} ({producto['codigo']}) tiene {producto['stock']} "
            f"unidades en stock. El minimo configurado es {producto['stock_minimo']}."
        )

    if clave == "stock_total":
        total = sum(item["stock"] for item in productos)
        return f"El inventario de demostracion suma {total} unidades."

    if clave == "stock_marca":
        if deteccion.marca is None:
            marcas = ", ".join(sorted({item["marca"] for item in productos}))
            return f"Indique una marca del catalogo de prueba: {marcas}."
        seleccion = [
            item for item in productos if item["marca"] == deteccion.marca
        ]
        total = sum(item["stock"] for item in seleccion)
        return (
            f"La marca {deteccion.marca} tiene {total} unidades en stock "
            f"entre {len(seleccion)} productos."
        )

    if clave == "producto_mas_stock":
        item = _producto_mas(productos, "stock")
        return f"{item['nombre']} tiene el mayor stock: {item['stock']} unidades."

    if clave == "producto_menos_stock":
        item = _producto_mas(productos, "stock", mayor=False)
        return f"{item['nombre']} tiene el menor stock: {item['stock']} unidades."

    if clave == "listar_productos":
        detalle = "\n".join(
            f"- {item['nombre']} ({item['codigo']}): {item['stock']} unidades"
            for item in productos
        )
        return f"El catalogo de demostracion contiene:\n{detalle}"

    if clave == "cantidad_productos":
        return f"El catalogo de demostracion contiene {len(productos)} productos."

    if clave == "ventas_hoy":
        return (
            f"Las ventas de hoy suman ${resumen['ventas_hoy']:.2f} "
            f"en {resumen['transacciones_hoy']} transacciones."
        )

    if clave == "transacciones_hoy":
        return f"Hoy se registran {resumen['transacciones_hoy']} transacciones."

    if clave == "ventas_mes":
        return (
            f"Las ventas del mes suman ${resumen['ventas_mes']:.2f} "
            f"en {resumen['transacciones_mes']} transacciones."
        )

    if clave == "transacciones_mes":
        return f"Este mes se registran {resumen['transacciones_mes']} transacciones."

    if clave in {"producto_mas_vendido", "producto_menos_vendido"}:
        item = _producto_mas(
            productos,
            "unidades_vendidas_mes",
            mayor=clave == "producto_mas_vendido",
        )
        posicion = "mas" if clave == "producto_mas_vendido" else "menos"
        return (
            f"El producto {posicion} vendido del mes es {item['nombre']} "
            f"({item['codigo']}), con {item['unidades_vendidas_mes']} unidades."
        )

    if clave in {"ventas_producto_hoy", "ventas_producto_mes"}:
        campo = (
            "unidades_vendidas_hoy"
            if clave == "ventas_producto_hoy"
            else "unidades_vendidas_mes"
        )
        periodo = "hoy" if clave == "ventas_producto_hoy" else "este mes"
        if producto is not None:
            return (
                f"{producto['nombre']} registra {producto[campo]} unidades vendidas "
                f"{periodo} en los datos de demostracion."
            )
        total = sum(item[campo] for item in productos)
        return (
            f"Se registran {total} unidades vendidas {periodo} "
            "en los datos de demostracion."
        )

    if clave == "productos_mas_vendidos":
        top = sorted(
            productos,
            key=lambda item: item["unidades_vendidas_mes"],
            reverse=True,
        )[:3]
        detalle = "\n".join(
            f"- {item['nombre']}: {item['unidades_vendidas_mes']} unidades"
            for item in top
        )
        return f"Los productos mas vendidos del mes son:\n{detalle}"

    if clave == "resumen_inventario":
        total_stock = sum(item["stock"] for item in productos)
        bajos = sum(
            item["stock"] <= item["stock_minimo"] for item in productos
        )
        return (
            f"Resumen de demostracion: {len(productos)} productos, {total_stock} "
            f"unidades en stock y {bajos} productos en o bajo el minimo."
        )

    raise ValueError(f"No hay respuesta configurada para el intent: {clave}")


def responder(pregunta: str) -> dict[str, Any]:
    """Clasifica una pregunta y responde con datos locales, sin consultar SQL."""
    datos = _cargar_datos()
    productos = datos["productos"]
    deteccion = detectar(pregunta, productos)

    if deteccion is None:
        nombres = ", ".join(item["nombre"] for item in productos)
        texto = (
            "No reconoci esa pregunta en la demostracion. Pruebe ventas de hoy, "
            "productos con poco stock, stock de una marca o productos mas vendidos. "
            f"Productos disponibles en los datos de prueba: {nombres}."
        )
        intencion = "no_reconocida"
    else:
        texto = _responder_intent(
            deteccion,
            productos,
            datos["resumen"],
        )
        intencion = deteccion.clave
        if deteccion.terminos_corregidos:
            correcciones = ", ".join(
                f"“{original}” → “{corregida}”"
                for original, corregida in deteccion.terminos_corregidos
            )
            texto = f"Interpreté {correcciones}.\n\n{texto}"

    return {
        "intencion": intencion,
        "respuesta": f"{texto}\n\nCorte de demostracion: {datos['corte']}.",
        "fuente": ETIQUETA_FUENTE,
        "estadisticas_disponibles": permite_estadisticas(deteccion),
    }
