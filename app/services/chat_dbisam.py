"""Consultas de inventario y ventas sobre una copia DBISAM de solo lectura."""

from __future__ import annotations

import math
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from app.services.chat_intents import (
    DeteccionIntent,
    detectar,
    normalizar,
    productos_por_categoria,
)
from app.services.dbisam_lector import leer_tabla_dbisam

RUTA_DBISAM = Path("/dbisam")
ETIQUETA_FUENTE = "Copia DBISAM · solo lectura"
ZONA_HORARIA_VENTAS = ZoneInfo("America/Caracas")
_INTENTS_CON_ESTADISTICAS = frozenset(
    {
        "stock_producto",
        "stock_total",
        "stock_marca",
        "producto_mas_stock",
        "producto_menos_stock",
        "cantidad_productos",
        "resumen_inventario",
    }
)
_INTENTS_VENTAS = frozenset(
    {
        "ventas_hoy",
        "transacciones_hoy",
        "ventas_mes",
        "transacciones_mes",
        "producto_mas_vendido",
        "producto_menos_vendido",
        "productos_mas_vendidos",
        "ventas_producto_hoy",
        "ventas_producto_mes",
    }
)


class FuenteDBISAMNoDisponible(RuntimeError):
    """La copia DBISAM no está montada o no cumple la estructura esperada."""


def _texto(valor: Any) -> str:
    return str(valor or "").strip()


def _cantidad(valor: float | int) -> str:
    numero = float(valor)
    return str(int(numero)) if numero.is_integer() else f"{numero:g}"


def _unidades_texto(valor: float | int) -> str:
    cantidad = _cantidad(valor)
    unidad = "unidad" if abs(float(valor)) == 1 else "unidades"
    return f"{cantidad} {unidad}"


def _unidades_netas_texto(valor: float | int) -> str:
    neta = "neta" if abs(float(valor)) == 1 else "netas"
    return f"{_unidades_texto(valor)} {neta}"


def _nombre_cantidad_productos(cantidad: int) -> str:
    return "producto" if cantidad == 1 else "productos"


def _ventas_validas_texto(cantidad: int) -> str:
    venta = "venta válida" if cantidad == 1 else "ventas válidas"
    return f"{cantidad} {venta}"


def _sin_fila_texto(cantidad: int) -> str:
    verbo = "no tiene" if cantidad == 1 else "no tienen"
    return (
        f"{cantidad} {_nombre_cantidad_productos(cantidad)} del catálogo "
        f"{verbo} fila de existencia y no se presume stock cero."
    )


@lru_cache(maxsize=1)
def _cargar_datos() -> dict[str, Any]:
    if not RUTA_DBISAM.is_dir():
        raise FuenteDBISAMNoDisponible(
            "No está montada la copia DBISAM. Configure DBISAM_DATA_PATH y "
            "arranque con docker-compose.dbisam.yml."
        )

    try:
        filas_catalogo = leer_tabla_dbisam(
            RUTA_DBISAM / "Sinventario.dat",
            ("FI_CODIGO", "FI_DESCRIPCION", "FI_MARCA"),
        )
        filas_existencias = leer_tabla_dbisam(
            RUTA_DBISAM / "SinvDep.dat",
            ("FT_CODIGOPRODUCTO", "FT_CODIGODEPOSITO", "FT_EXISTENCIA"),
        )
    except (OSError, ValueError) as exc:
        raise FuenteDBISAMNoDisponible(
            "No se pudo leer la copia DBISAM requerida por el chat."
        ) from exc

    catalogo_por_codigo: dict[str, dict[str, Any]] = {}
    for fila in filas_catalogo:
        codigo = _texto(fila["FI_CODIGO"])
        if not codigo or codigo in catalogo_por_codigo:
            raise FuenteDBISAMNoDisponible(
                "Sinventario contiene códigos de producto vacíos o duplicados."
            )
        nombre = _texto(fila["FI_DESCRIPCION"])
        catalogo_por_codigo[codigo] = {
            "codigo": codigo,
            "nombre": nombre or f"Producto {codigo}",
            "marca": _texto(fila["FI_MARCA"]),
            "stock": None,
        }

    if not catalogo_por_codigo:
        raise FuenteDBISAMNoDisponible("Sinventario no contiene productos.")

    codigos_existencia: set[str] = set()
    depositos: set[str] = set()
    for fila in filas_existencias:
        codigo = _texto(fila["FT_CODIGOPRODUCTO"])
        deposito = _texto(fila["FT_CODIGODEPOSITO"])
        existencia = fila["FT_EXISTENCIA"]
        if (
            not codigo
            or codigo not in catalogo_por_codigo
            or codigo in codigos_existencia
            or not isinstance(existencia, (int, float))
            or not math.isfinite(float(existencia))
        ):
            raise FuenteDBISAMNoDisponible(
                "SinvDep contiene claves duplicadas, productos sin catálogo "
                "o cantidades inválidas."
            )
        codigos_existencia.add(codigo)
        depositos.add(deposito)
        catalogo_por_codigo[codigo]["stock"] = float(existencia)

    if len(depositos) > 1:
        raise FuenteDBISAMNoDisponible(
            "La copia tiene varios depósitos y el chat aún no agrega existencias "
            "entre depósitos."
        )

    productos = sorted(
        catalogo_por_codigo.values(),
        key=lambda producto: (producto["nombre"].casefold(), producto["codigo"]),
    )
    productos_con_existencia = [
        producto for producto in productos if producto["stock"] is not None
    ]
    return {
        "productos": productos,
        "resumen": {
            "productos_catalogo": len(productos),
            "productos_con_existencia": len(productos_con_existencia),
            "productos_sin_fila_existencia": len(productos) - len(
                productos_con_existencia
            ),
            "unidades_registradas": sum(
                producto["stock"] for producto in productos_con_existencia
            ),
        },
        "deposito": next(iter(depositos), None) or None,
        "corte": "Tabla SinvDep",
    }


def obtener_resumen_dashboard() -> dict[str, Any]:
    datos = _cargar_datos()
    productos_positivos = sorted(
        (
            producto
            for producto in datos["productos"]
            if producto["stock"] is not None and producto["stock"] > 0
        ),
        key=lambda producto: (
            -producto["stock"],
            producto["nombre"].casefold(),
            producto["codigo"],
        ),
    )
    unidades_positivas = sum(
        producto["stock"] for producto in productos_positivos
    )
    productos_grafico = [
        {
            "nombre": producto["nombre"],
            "codigo": producto["codigo"],
            "unidades": producto["stock"],
        }
        for producto in productos_positivos[:5]
    ]
    unidades_otros = sum(
        producto["stock"] for producto in productos_positivos[5:]
    )
    if unidades_otros > 0:
        productos_grafico.append(
            {
                "nombre": "Otros productos",
                "codigo": None,
                "unidades": unidades_otros,
            }
        )

    return {
        **datos["resumen"],
        "unidades_positivas_registradas": unidades_positivas,
        "productos_mayor_existencia": productos_grafico,
        "deposito": datos["deposito"],
        "fuente": ETIQUETA_FUENTE,
        "corte": datos["corte"],
        "fecha_actualizacion": None,
    }


def _productos_con_existencia(productos: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [producto for producto in productos if producto["stock"] is not None]


def _productos_generadores(
    productos: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    return productos_por_categoria("generador", productos)


def _fecha_actual_ventas() -> date:
    return datetime.now(ZONA_HORARIA_VENTAS).date()


def obtener_rango_periodo_ventas(
    deteccion: DeteccionIntent,
    pregunta: str,
) -> tuple[date, date, str]:
    hoy = _fecha_actual_ventas()
    consulta = normalizar(pregunta)
    if deteccion.clave in {
        "ventas_hoy",
        "transacciones_hoy",
        "ventas_producto_hoy",
    } or "hoy" in consulta or "dia de hoy" in consulta:
        return hoy, hoy, "hoy"
    desde = hoy.replace(day=1)
    return desde, hoy, "este mes"


def es_intent_ventas(deteccion: DeteccionIntent | None) -> bool:
    return deteccion is not None and deteccion.clave in _INTENTS_VENTAS


def _formatear_monto(valor: float) -> str:
    entero, decimales = f"{valor:,.2f}".split(".")
    return f"Bs. {entero.replace(',', '.')},{decimales}"


def _responder_ventas(
    deteccion: DeteccionIntent, pregunta: str
) -> tuple[str, str]:
    from app.services import estadisticas_ventas

    clave = deteccion.clave
    desde, hasta, periodo = obtener_rango_periodo_ventas(
        deteccion, pregunta
    )

    datos = estadisticas_ventas.obtener_estadisticas(
        desde, hasta, incluir_productos=True
    )
    resumen = datos["resumen"]
    corte = (
        f"{datos['fuente']} · período {desde.isoformat()} a "
        f"{hasta.isoformat()} (fecha FDI_FECHAOPERACION)"
    )

    if clave in {"ventas_hoy", "ventas_mes"}:
        texto = (
            f"Durante {periodo} se registraron "
            f"{_formatear_monto(resumen['total_neto'])} de total neto facturado "
            f"en {_ventas_validas_texto(resumen['ventas_validas'])} con detalle. "
            "Este importe no equivale al dinero cobrado."
        )
    elif clave in {"transacciones_hoy", "transacciones_mes"}:
        texto = (
            f"Durante {periodo} se registraron "
            f"{_ventas_validas_texto(resumen['ventas_validas'])} con detalle."
        )
    elif clave in {"producto_mas_vendido", "productos_mas_vendidos"}:
        productos = datos["mas_vendidos"]
        if not productos:
            return (
                f"No hay productos con unidades netas positivas para comparar "
                f"durante {periodo}.",
                corte,
            )
        if clave == "producto_mas_vendido":
            producto = productos[0]
            texto = (
                f"El producto más vendido durante {periodo} fue "
                f"{producto['nombre']} ({producto['codigo']}), con "
                f"{_unidades_netas_texto(producto['unidades_netas'])}."
            )
        else:
            lineas = [
                f"{indice}. {producto['nombre']} ({producto['codigo']}): "
                f"{_unidades_texto(producto['unidades_netas'])}"
                for indice, producto in enumerate(productos, start=1)
            ]
            texto = (
                f"Hasta cinco productos con más unidades netas durante "
                f"{periodo}:\n" + "\n".join(lineas)
            )
    elif clave == "producto_menos_vendido":
        productos = datos["menos_vendidos"]
        if not productos:
            return (
                f"No hay productos con unidades netas positivas para comparar "
                f"durante {periodo}.",
                corte,
            )
        producto = productos[0]
        texto = (
            f"Entre los productos con unidades netas positivas, el menos "
            f"vendido durante {periodo} fue {producto['nombre']} "
            f"({producto['codigo']}), con "
            f"{_unidades_texto(producto['unidades_netas'])}."
        )
    else:
        productos = datos.get("productos")
        if productos is None:
            raise FuenteDBISAMNoDisponible(
                "No se pudieron consultar las unidades vendidas por producto."
            )
        if deteccion.producto is None:
            cantidad_productos = sum(
                producto["unidades_netas"] > 0 for producto in productos
            )
            texto = (
                f"Durante {periodo} se registraron "
                f"{_unidades_netas_texto(resumen['unidades_netas'])} en "
                f"{cantidad_productos} "
                f"{_nombre_cantidad_productos(cantidad_productos)} con ventas "
                "netas positivas."
            )
        else:
            codigo = deteccion.producto["codigo"]
            producto = next(
                (
                    fila
                    for fila in productos
                    if fila["codigo"].casefold() == codigo.casefold()
                ),
                None,
            )
            if producto is None:
                raise FuenteDBISAMNoDisponible(
                    "El producto del chat no coincide con el catálogo de ventas."
                )
            unidades = producto["unidades_netas"]
            if unidades == 0:
                texto = (
                    f"No se registran unidades netas de {producto['nombre']} "
                    f"({codigo}) durante {periodo}."
                )
            else:
                texto = (
                    f"{producto['nombre']} ({codigo}) registra "
                    f"{_unidades_netas_texto(unidades)} durante {periodo}."
                )

    return texto, corte


def permite_estadisticas(deteccion: DeteccionIntent | None) -> bool:
    if deteccion is None:
        return False
    if es_intent_ventas(deteccion):
        if deteccion.clave in {"ventas_producto_hoy", "ventas_producto_mes"}:
            return deteccion.producto is not None
        return True
    if deteccion.clave not in _INTENTS_CON_ESTADISTICAS:
        return False
    datos = _cargar_datos()
    if deteccion.clave == "stock_producto":
        return bool(deteccion.producto and deteccion.producto["stock"] is not None)
    if deteccion.clave == "stock_marca":
        return bool(
            deteccion.marca
            and any(
                producto["marca"].casefold() == deteccion.marca.casefold()
                and producto["stock"] is not None
                for producto in datos["productos"]
            )
        )
    if deteccion.clave in {"producto_mas_stock", "producto_menos_stock"}:
        return any(
            producto["stock"] is not None for producto in datos["productos"]
        )
    return True


def estadisticas_disponibles(pregunta: str) -> bool:
    productos = _cargar_datos()["productos"]
    return permite_estadisticas(detectar(pregunta, productos))


def _responder_intent(
    deteccion: DeteccionIntent, datos: dict[str, Any]
) -> str:
    productos = datos["productos"]
    con_existencia = _productos_con_existencia(productos)
    resumen = datos["resumen"]
    clave = deteccion.clave

    if clave == "stock_agotado":
        return (
            "No puedo confirmar qué productos están agotados: una ausencia de "
            "fila en SinvDep no significa stock cero y el estado de agotado aún "
            "no está validado."
        )

    if clave == "stock_bajo":
        return (
            "La consulta de stock bajo todavía no está disponible porque los "
            "mínimos de inventario de esta copia no están completos ni validados."
        )

    if clave == "stock_producto":
        producto = deteccion.producto
        if producto is None:
            return "Indique el nombre o código del producto para consultar existencias."
        if producto["stock"] is None:
            return (
                f"No hay una fila de existencia en SinvDep para {producto['nombre']} "
                f"({producto['codigo']}); esto no confirma que tenga cero unidades."
            )
        return (
            f"{producto['nombre']} ({producto['codigo']}) tiene "
            f"{_cantidad(producto['stock'])} unidades registradas en SinvDep."
        )

    if clave == "stock_total":
        return (
            f"SinvDep registra {_cantidad(resumen['unidades_registradas'])} "
            f"unidades para {resumen['productos_con_existencia']} productos. "
            f"{_sin_fila_texto(resumen['productos_sin_fila_existencia'])}"
        )

    if clave == "stock_categoria":
        if deteccion.categoria is None:
            raise ValueError("El intent de stock por categoría requiere una categoría.")
        seleccion = productos_por_categoria(deteccion.categoria, productos)
        if not seleccion:
            return (
                f"No encontré productos cuya descripción coincida con "
                f"“{deteccion.categoria}” en el catálogo."
            )
        con_existencia_categoria = _productos_con_existencia(seleccion)
        unidades_registradas = sum(
            producto["stock"] for producto in con_existencia_categoria
        )
        respuesta = (
            f"SinvDep registra {_cantidad(unidades_registradas)} unidades para "
            f"{len(con_existencia_categoria)} de {len(seleccion)} productos "
            f"que coinciden con “{deteccion.categoria}”."
        )
        sin_fila = len(seleccion) - len(con_existencia_categoria)
        if sin_fila:
            respuesta += f" {_sin_fila_texto(sin_fila)}"
        return respuesta

    if clave == "stock_marca":
        if deteccion.marca is None:
            marcas = sorted(
                {
                    producto["marca"]
                    for producto in con_existencia
                    if producto["marca"]
                },
                key=str.casefold,
            )
            if not marcas:
                return "No hay marcas con existencias registradas en SinvDep."
            return "Indique una marca con existencias registradas: " + ", ".join(
                marcas
            ) + "."
        seleccion = [
            producto
            for producto in con_existencia
            if producto["marca"].casefold() == deteccion.marca.casefold()
        ]
        if not seleccion:
            return f"No hay existencias registradas para la marca {deteccion.marca}."
        total = sum(producto["stock"] for producto in seleccion)
        return (
            f"La marca {deteccion.marca} tiene {_cantidad(total)} unidades "
            f"registradas entre {len(seleccion)} productos en SinvDep."
        )

    if clave in {"producto_mas_stock", "producto_menos_stock"}:
        if not con_existencia:
            return "SinvDep no tiene filas de existencia para comparar."
        ordenar = max if clave == "producto_mas_stock" else min
        producto = ordenar(con_existencia, key=lambda item: item["stock"])
        direccion = "mayor" if clave == "producto_mas_stock" else "menor"
        return (
            f"{producto['nombre']} ({producto['codigo']}) tiene el {direccion} "
            f"registro de existencia: {_cantidad(producto['stock'])} unidades "
            f"entre {len(con_existencia)} productos con fila en SinvDep."
        )

    if clave == "listar_productos":
        return (
            f"El catálogo contiene {resumen['productos_catalogo']} productos. "
            "Para evitar una lista demasiado extensa, indique el nombre o código "
            "del producto que desea consultar."
        )

    if clave == "cantidad_productos":
        return (
            f"Sinventario contiene {resumen['productos_catalogo']} productos. "
            f"SinvDep tiene filas de existencia para "
            f"{resumen['productos_con_existencia']} de ellos."
        )

    if clave == "cantidad_generadores":
        generadores = _productos_generadores(productos)
        if not generadores:
            return (
                "No encontré productos cuya descripción incluya "
                "“generador” o “generadores” en el catálogo."
            )
        con_existencia_generadores = _productos_con_existencia(generadores)
        unidades_registradas = sum(
            producto["stock"] for producto in con_existencia_generadores
        )
        sin_fila = len(generadores) - len(con_existencia_generadores)
        respuesta = (
            f"El catálogo contiene {len(generadores)} referencias distintas "
            "de generador. "
            f"SinvDep registra {_cantidad(unidades_registradas)} unidades para "
            f"{len(con_existencia_generadores)} de ellas."
        )
        if sin_fila:
            respuesta += f" {_sin_fila_texto(sin_fila)}"
        else:
            respuesta += " Todas tienen fila de existencia en SinvDep."
        return respuesta

    if clave == "resumen_inventario":
        return (
            f"El catálogo tiene {resumen['productos_catalogo']} productos. "
            f"SinvDep registra {_cantidad(resumen['unidades_registradas'])} "
            f"unidades en {resumen['productos_con_existencia']} productos; "
            f"{_sin_fila_texto(resumen['productos_sin_fila_existencia'])}"
        )

    raise ValueError(f"No hay respuesta configurada para el intent: {clave}")


def responder(pregunta: str) -> dict[str, Any]:
    """Clasifica una consulta y responde solo con datos de la copia DBISAM."""
    datos = _cargar_datos()
    deteccion = detectar(pregunta, datos["productos"])
    fuente = ETIQUETA_FUENTE
    if deteccion is None:
        texto = (
            "No reconocí esa consulta. Puedo informar el catálogo, las "
            "existencias registradas en SinvDep y algunas consultas de ventas "
            "del día o del mes. Los mínimos y productos agotados aún no están "
            "disponibles."
        )
        intencion = "no_reconocida"
        corte = datos["corte"]
    elif es_intent_ventas(deteccion):
        texto, corte = _responder_ventas(deteccion, pregunta)
        intencion = deteccion.clave
    else:
        texto = _responder_intent(deteccion, datos)
        intencion = deteccion.clave
        corte = datos["corte"]

    if deteccion and deteccion.terminos_corregidos:
        correcciones = ", ".join(
            f"“{original}” → “{corregida}”"
            for original, corregida in deteccion.terminos_corregidos
        )
        texto = f"Interpreté {correcciones}.\n\n{texto}"

    return {
        "intencion": intencion,
        "respuesta": f"{texto}\n\nCorte: {corte}.",
        "fuente": fuente,
        "estadisticas_disponibles": permite_estadisticas(deteccion),
    }


def preguntas_sugeridas() -> list[dict[str, Any]]:
    """Agrupa sugerencias compatibles con el catálogo y los intents disponibles."""
    productos = _cargar_datos()["productos"]
    con_existencia = _productos_con_existencia(productos)
    con_existencia.sort(key=lambda producto: producto["codigo"])
    producto = con_existencia[0] if con_existencia else productos[0]
    return [
        {
            "nombre": "Inventario",
            "preguntas": [
                "¿Cuántos productos tenemos?",
                "¿Cuántos artículos hay en el catálogo?",
                "Dame un resumen del inventario",
                "¿Cuál es el estado del inventario?",
                "¿Cuánto stock total está registrado?",
                "¿Cuántas unidades hay en inventario?",
            ],
        },
        {
            "nombre": "Ventas",
            "preguntas": [
                "¿Cuánto se vendió hoy?",
                "¿Cuántas ventas hubo hoy?",
                "¿Cuánto se vendió este mes?",
                "¿Cuántas ventas hubo este mes?",
                "¿Cuál fue el producto más vendido hoy?",
                "¿Cuál fue el producto menos vendido este mes?",
            ],
        },
        {
            "nombre": "Por producto",
            "preguntas": [
                f"¿Cuánto stock queda del {producto['codigo']}?",
                f"¿Qué existencias tiene {producto['nombre']}?",
                f"¿Cuántas unidades se vendieron hoy del {producto['codigo']}?",
                f"¿Cuánto vendimos del {producto['codigo']} hoy?",
                f"¿Cuántas unidades se vendieron del {producto['codigo']} este mes?",
                f"¿Cuánto se vendió de {producto['nombre']} este mes?",
            ],
        },
    ]
