"""Consultas de inventario sobre una copia DBISAM local de solo lectura."""

from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.services.chat_intents import (
    DeteccionIntent,
    detectar,
    productos_por_categoria,
)
from app.services.dbisam_lector import leer_tabla_dbisam

RUTA_DBISAM = Path("/dbisam")
ETIQUETA_FUENTE = "Copia DBISAM de pruebas · existencias SinvDep"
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


class FuenteDBISAMNoDisponible(RuntimeError):
    """La copia DBISAM no está montada o no cumple la estructura esperada."""


def _texto(valor: Any) -> str:
    return str(valor or "").strip()


def _cantidad(valor: float | int) -> str:
    numero = float(valor)
    return str(int(numero)) if numero.is_integer() else f"{numero:g}"


def _nombre_cantidad_productos(cantidad: int) -> str:
    return "producto" if cantidad == 1 else "productos"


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
        "corte": "Copia DBISAM de pruebas · tabla SinvDep",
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


def permite_estadisticas(deteccion: DeteccionIntent | None) -> bool:
    if deteccion is None or deteccion.clave not in _INTENTS_CON_ESTADISTICAS:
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

    if clave in {"ventas_hoy", "transacciones_hoy", "ventas_mes",
                 "transacciones_mes", "producto_mas_vendido",
                 "producto_menos_vendido", "productos_mas_vendidos",
                 "ventas_producto_hoy", "ventas_producto_mes"}:
        return (
            "Las consultas de ventas todavía no están disponibles: falta validar "
            "los tipos, estados y anulaciones de las operaciones DBISAM."
        )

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
    if deteccion is None:
        texto = (
            "No reconocí esa consulta. Puedo informar el catálogo y las "
            "existencias registradas en SinvDep; no respondo todavía sobre "
            "ventas, mínimos ni productos agotados."
        )
        intencion = "no_reconocida"
    else:
        texto = _responder_intent(deteccion, datos)
        intencion = deteccion.clave
        if deteccion.terminos_corregidos:
            correcciones = ", ".join(
                f"“{original}” → “{corregida}”"
                for original, corregida in deteccion.terminos_corregidos
            )
            texto = f"Interpreté {correcciones}.\n\n{texto}"

    return {
        "intencion": intencion,
        "respuesta": f"{texto}\n\nCorte: {datos['corte']}.",
        "fuente": ETIQUETA_FUENTE,
        "estadisticas_disponibles": permite_estadisticas(deteccion),
    }


def preguntas_sugeridas() -> list[str]:
    """Construye sugerencias que coinciden con productos presentes en la copia."""
    productos = _cargar_datos()["productos"]
    con_existencia = _productos_con_existencia(productos)
    con_existencia.sort(key=lambda producto: producto["codigo"])
    preguntas = [
        "¿Cuántos productos tenemos?",
        "¿Cuántos artículos hay?",
        "Dame un resumen del inventario",
        "¿Cuál es el estado del inventario?",
        "¿Cuánto stock total está registrado?",
        "¿Cuántas unidades hay en inventario?",
        "¿Qué producto tiene más stock?",
        "¿Qué artículo tiene menos existencias?",
        "Muéstrame el catálogo",
        "¿Qué productos hay?",
    ]
    preguntas.append(
        f"¿Cuánto stock queda del {con_existencia[0]['codigo']}?"
        if con_existencia
        else "¿Cuánto stock queda de un producto?"
    )
    marcas = sorted(
        {
            producto["marca"]
            for producto in con_existencia
            if producto["marca"]
        },
        key=str.casefold,
    )
    preguntas.append(
        f"¿Cuánto stock tiene la marca {marcas[0]}?"
        if marcas
        else "¿Cuánto stock tiene una marca?"
    )
    return preguntas
