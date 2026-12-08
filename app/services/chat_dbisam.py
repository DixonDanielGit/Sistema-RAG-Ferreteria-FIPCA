"""Consultas de inventario y ventas sobre una copia DBISAM de solo lectura."""

from __future__ import annotations

import math
import re
from calendar import monthrange
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from app.services import auditoria_cambiaria
from app.services.chat_intents import (
    DeteccionIntent,
    detectar,
    normalizar,
    productos_por_categoria,
    productos_por_descripcion,
)
from app.services.dbisam_lector import leer_tabla_dbisam

RUTA_DBISAM = Path("/dbisam")
ETIQUETA_FUENTE = "Copia DBISAM · solo lectura"
ZONA_HORARIA_VENTAS = ZoneInfo("America/Caracas")
_INTENTS_CON_ESTADISTICAS = frozenset(
    {
        "stock_producto",
        "stock_total",
        "stock_categoria",
        "stock_marca",
        "producto_mas_stock",
        "producto_menos_stock",
        "cantidad_productos",
        "resumen_inventario",
    }
)
_INTENTS_VENTAS = frozenset(
    {
        "ventas_periodo",
        "transacciones_periodo",
        "ventas_producto_periodo",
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
INTENT_EXPORTACION_VENTAS_STOCK_BAJO = (
    "productos_vendidos_stock_bajo_semana_anterior"
)
INTENT_EXPORTACION_ADMIN_VENTAS_AYER = "ventas_ayer_administrativa"
INTENT_EXPORTACION_ADMIN_VENTAS_PERIODO = "ventas_periodo_administrativa"
INTENT_AUDITORIA_CAMBIARIA = auditoria_cambiaria.INTENT_AUDITORIA_CAMBIARIA
PREGUNTA_ADMINISTRATIVA = "Dame una lista de productos que se vendieron ayer"
INTENTS_EXPORTACION_CATALOGO_FILTRADO = frozenset(
    {
        "stock_agotado",
        "productos_stock_cercano_cero",
        "productos_stock_rango",
        "productos_categoria",
        "productos_marca",
        "productos_generadores",
    }
)
INTENTS_EXPORTACION_VENTAS_LISTA = frozenset(
    {
        "productos_vendidos_periodo",
        "productos_vendidos_stock_periodo",
    }
)

_MESES = {
    "enero": 1,
    "febrero": 2,
    "marzo": 3,
    "abril": 4,
    "mayo": 5,
    "junio": 6,
    "julio": 7,
    "agosto": 8,
    "septiembre": 9,
    "octubre": 10,
    "noviembre": 11,
    "diciembre": 12,
}
_NUMEROS_DIAS = {
    "uno": 1,
    "una": 1,
    "dos": 2,
    "tres": 3,
    "cuatro": 4,
    "cinco": 5,
    "seis": 6,
    "siete": 7,
    "ocho": 8,
    "nueve": 9,
    "diez": 10,
    "quince": 15,
    "veinte": 20,
    "treinta": 30,
    "sesenta": 60,
    "noventa": 90,
}


class ConsultaPeriodoInvalida(ValueError):
    """La frase temporal no se puede convertir en un rango de fechas válido."""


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



def _leer_datos() -> dict[str, Any]:
    if not RUTA_DBISAM.is_dir():
        raise FuenteDBISAMNoDisponible(
            "No está montada la copia DBISAM. Configure DBISAM_DATA_PATH y "
            "arranque con docker-compose.dbisam.yml."
        )

    try:
        filas_catalogo = leer_tabla_dbisam(
            RUTA_DBISAM / "Sinventario.dat",
            (
                "FI_CODIGO",
                "FI_DESCRIPCION",
                "FI_CATEGORIA",
                "FI_MARCA",
            ),
        )
        filas_existencias = leer_tabla_dbisam(
            RUTA_DBISAM / "SinvDep.dat",
            ("FT_CODIGOPRODUCTO", "FT_CODIGODEPOSITO", "FT_EXISTENCIA"),
        )
        filas_categorias = leer_tabla_dbisam(
            RUTA_DBISAM / "Scategoria.dat",
            ("FD_CODIGO", "FD_DESCRIPCION"),
        )
    except (OSError, ValueError) as exc:
        raise FuenteDBISAMNoDisponible(
            "No se pudo leer la copia DBISAM requerida por el chat."
        ) from exc

    categorias_por_codigo: dict[str, str] = {}
    for fila in filas_categorias:
        codigo_categoria = _texto(fila["FD_CODIGO"])
        clave_categoria = codigo_categoria.casefold()
        if not codigo_categoria or clave_categoria in categorias_por_codigo:
            raise FuenteDBISAMNoDisponible(
                "Scategoria contiene códigos vacíos o duplicados."
            )
        categorias_por_codigo[clave_categoria] = _texto(
            fila["FD_DESCRIPCION"]
        )

    catalogo_por_codigo: dict[str, dict[str, Any]] = {}
    for fila in filas_catalogo:
        codigo = _texto(fila["FI_CODIGO"])
        if not codigo or codigo in catalogo_por_codigo:
            raise FuenteDBISAMNoDisponible(
                "Sinventario contiene códigos de producto vacíos o duplicados."
            )
        nombre = _texto(fila["FI_DESCRIPCION"])
        codigo_categoria = _texto(fila["FI_CATEGORIA"])
        categoria = (
            categorias_por_codigo.get(codigo_categoria.casefold(), "")
            if codigo_categoria
            else ""
        )
        if codigo_categoria and not categoria:
            categoria = (
                f"Categoría {codigo_categoria} (sin descripción)"
            )
        catalogo_por_codigo[codigo] = {
            "codigo": codigo,
            "nombre": nombre or f"Producto {codigo}",
            "categoria": categoria,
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


@lru_cache(maxsize=1)
def _cargar_datos() -> dict[str, Any]:
    return _leer_datos()


def obtener_catalogo_actual() -> dict[str, Any]:
    """Lee el catálogo y las existencias actuales de la copia DBISAM."""
    return _leer_datos()


def obtener_productos_catalogo_filtrados(
    deteccion: DeteccionIntent,
) -> list[dict[str, Any]]:
    productos = _cargar_datos()["productos"]
    if deteccion.clave == "productos_categoria":
        if not deteccion.categoria:
            raise ValueError("Indique una categoría para filtrar el catálogo.")
        productos = productos_por_categoria(deteccion.categoria, productos)
    if deteccion.clave == "productos_marca":
        if not deteccion.marca:
            raise ValueError("Indique una marca para filtrar el catálogo.")
        productos = [
            producto
            for producto in productos
            if producto["marca"].casefold() == deteccion.marca.casefold()
        ]
    if deteccion.clave == "productos_generadores":
        productos = _productos_generadores(productos)
        if deteccion.solo_electricos:
            productos = productos_por_descripcion("electrico", productos)
    if deteccion.clave in {
        "stock_agotado",
        "productos_stock_cercano_cero",
        "productos_stock_rango",
    }:
        minimo = deteccion.stock_minimo
        maximo = deteccion.stock_maximo
        if minimo is None or maximo is None:
            raise ValueError("Indique un rango de existencia válido.")
        if minimo > maximo:
            raise ValueError(
                "La existencia mínima no puede superar a la máxima."
            )
        productos = [
            producto
            for producto in productos
            if producto["stock"] is not None
            and minimo <= producto["stock"] <= maximo
        ]
    return productos


def _rango_stock_valido(deteccion: DeteccionIntent) -> bool:
    return (
        deteccion.stock_minimo is not None
        and deteccion.stock_maximo is not None
        and deteccion.stock_minimo <= deteccion.stock_maximo
    )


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

    productos_agotados = sum(
        1 for producto in datos["productos"] if producto["stock"] == 0
    )
    productos_con_existencia_negativa = sum(
        1
        for producto in datos["productos"]
        if producto["stock"] is not None and producto["stock"] < 0
    )
    existencias_por_categoria: dict[str, dict[str, Any]] = {}
    for producto in datos["productos"]:
        if producto["stock"] is None:
            continue
        categoria = _texto(producto.get("categoria")) or "Sin categoría"
        grupo = existencias_por_categoria.setdefault(
            categoria,
            {"nombre": categoria, "unidades": 0.0, "referencias": 0},
        )
        grupo["unidades"] += producto["stock"]
        grupo["referencias"] += 1

    return {
        **datos["resumen"],
        "unidades_positivas_registradas": unidades_positivas,
        "productos_con_existencia_positiva": len(productos_positivos),
        "productos_agotados": productos_agotados,
        "productos_con_existencia_negativa": productos_con_existencia_negativa,
        "productos_mayor_existencia": productos_grafico,
        "existencias_por_categoria": sorted(
            existencias_por_categoria.values(),
            key=lambda grupo: (-grupo["unidades"], grupo["nombre"].casefold()),
        ),
        "deposito": datos["deposito"],
        "fuente": ETIQUETA_FUENTE,
        "corte": datos["corte"],
        "fecha_actualizacion": None,
    }


def obtener_reporte_dashboard() -> dict[str, Any]:
    """Devuelve el resumen y todas las filas de inventario para exportar."""
    datos = _cargar_datos()
    return {
        "resumen": obtener_resumen_dashboard(),
        "productos": datos["productos"],
    }


def _productos_con_existencia(productos: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [producto for producto in productos if producto["stock"] is not None]


def _productos_generadores(
    productos: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    return productos_por_descripcion("generador", productos)


def _fecha_actual_ventas() -> date:
    return datetime.now(ZONA_HORARIA_VENTAS).date()


def rango_semana_completa_anterior(hoy: date | None = None) -> tuple[date, date]:
    """Devuelve el lunes y domingo de la semana calendario anterior."""
    hoy = hoy or _fecha_actual_ventas()
    lunes_actual = hoy - timedelta(days=hoy.weekday())
    hasta = lunes_actual - timedelta(days=1)
    desde = hasta - timedelta(days=6)
    return desde, hasta


def _expandir_anio_corto(anio: str) -> int:
    valor = int(anio)
    if len(anio) == 2:
        return (2000 if valor <= 69 else 1900) + valor
    return valor


def _fecha_desde_partes(
    dia: str,
    mes: str,
    anio: str | None,
    hoy: date,
) -> date:
    numero_mes = _MESES[mes]
    anio_resuelto = _expandir_anio_corto(anio) if anio else hoy.year
    return date(anio_resuelto, numero_mes, int(dia))


def _fechas_explicitas(pregunta: str, hoy: date) -> tuple[date, date] | None:
    coincidencias = list(
        re.finditer(r"(?<!\d)(\d{4})[-/](\d{1,2})[-/](\d{1,2})(?!\d)", pregunta)
    )
    orden = "ymd"
    if not coincidencias:
        coincidencias = list(
            re.finditer(
                r"(?<!\d)(\d{1,2})[-/](\d{1,2})[-/](\d{2}|\d{4})(?!\d)",
                pregunta,
            )
        )
        orden = "dmy"
    if coincidencias:
        try:
            fechas = []
            for coincidencia in coincidencias:
                primero, segundo, tercero = coincidencia.groups()
                partes = (
                    (primero, segundo, tercero)
                    if orden == "ymd"
                    else (tercero, segundo, primero)
                )
                if orden == "dmy":
                    partes = (
                        str(_expandir_anio_corto(partes[0])),
                        partes[1],
                        partes[2],
                    )
                fechas.append(date(*(int(parte) for parte in partes)))
        except ValueError as exc:
            raise ConsultaPeriodoInvalida(
                "La fecha indicada no es válida; use día/mes/año."
            ) from exc
        if len(fechas) == 1:
            return fechas[0], fechas[0]
        return fechas[0], fechas[1]

    consulta = normalizar(pregunta)
    meses = "|".join(_MESES)
    rango = re.search(
        rf"\b(?:del|desde el)?\s*(\d{{1,2}})\s+al\s+(\d{{1,2}})\s+"
        rf"de\s+({meses})(?:\s+de\s+(\d{{2}}|\d{{4}}))?\b",
        consulta,
    )
    if rango:
        try:
            inicio = _fecha_desde_partes(
                rango.group(1), rango.group(3), rango.group(4), hoy
            )
            fin = _fecha_desde_partes(
                rango.group(2), rango.group(3), rango.group(4), hoy
            )
        except ValueError as exc:
            raise ConsultaPeriodoInvalida(
                "El rango indicado contiene una fecha no válida."
            ) from exc
        return inicio, fin

    exactas = list(
        re.finditer(
            rf"\b(?:el\s+)?(\d{{1,2}})\s+de\s+({meses})"
            rf"(?:\s+de\s+(\d{{2}}|\d{{4}}))?\b",
            consulta,
        )
    )
    if exactas:
        try:
            fechas = [
                _fecha_desde_partes(
                    exacta.group(1), exacta.group(2), exacta.group(3), hoy
                )
                for exacta in exactas
            ]
        except ValueError as exc:
            raise ConsultaPeriodoInvalida(
                "La fecha indicada no es válida."
            ) from exc
        if len(fechas) == 1:
            return fechas[0], fechas[0]
        return fechas[0], fechas[1]
    return None


def _limite_dias(pregunta: str) -> int:
    from app.services import estadisticas_ventas

    consulta = normalizar(pregunta)
    coincidencia = re.search(
        r"\bultimos?\s+(\d+|uno|una|dos|tres|cuatro|cinco|seis|"
        r"siete|ocho|nueve|diez|quince|veinte|treinta|sesenta|noventa)"
        r"\s+dias?\b",
        consulta,
    )
    if coincidencia is None:
        raise ConsultaPeriodoInvalida(
            "Indique cuántos días desea consultar, por ejemplo: últimos 7 días."
        )
    texto = coincidencia.group(1)
    cantidad = int(texto) if texto.isdigit() else _NUMEROS_DIAS[texto]
    if not 1 <= cantidad <= estadisticas_ventas.MAX_DIAS_RANGO:
        raise ConsultaPeriodoInvalida(
            "El rango de consulta debe estar entre 1 y "
            f"{estadisticas_ventas.MAX_DIAS_RANGO} días."
        )
    return cantidad


def _limite_meses(pregunta: str) -> int:
    consulta = normalizar(pregunta)
    numeros_en_texto = "|".join(
        sorted(_NUMEROS_DIAS, key=len, reverse=True)
    )
    coincidencia = re.search(
        rf"\bultimos?\s+(\d+|{numeros_en_texto})\s+meses?\b",
        consulta,
    )
    if coincidencia is None:
        raise ConsultaPeriodoInvalida(
            "Indique cuántos meses desea consultar, por ejemplo: últimos 3 meses."
        )
    texto = coincidencia.group(1)
    cantidad = int(texto) if texto.isdigit() else _NUMEROS_DIAS[texto]
    if not 1 <= cantidad <= 120:
        raise ConsultaPeriodoInvalida(
            "El rango de consulta debe estar entre 1 y 120 meses."
        )
    return cantidad


def _limite_anios(pregunta: str) -> int:
    from app.services import estadisticas_ventas

    consulta = normalizar(pregunta)
    numeros_en_texto = "|".join(
        numero for numero, valor in _NUMEROS_DIAS.items() if 1 <= valor <= 10
    )
    coincidencia = re.search(
        rf"\bultimos?\s+(\d+|{numeros_en_texto})\s+anos?\b",
        consulta,
    )
    if coincidencia is None:
        raise ConsultaPeriodoInvalida(
            "Indique cuántos años desea consultar, por ejemplo: últimos 3 años."
        )
    texto = coincidencia.group(1)
    cantidad = int(texto) if texto.isdigit() else _NUMEROS_DIAS[texto]
    if not 1 <= cantidad <= 10:
        raise ConsultaPeriodoInvalida(
            "El rango de consulta debe estar entre 1 y 10 años."
        )
    estadisticas_ventas.validar_rango(
        _restar_anios(_fecha_actual_ventas(), cantidad),
        _fecha_actual_ventas(),
    )
    return cantidad


def _restar_meses(fecha: date, cantidad: int) -> date:
    indice_mes = fecha.year * 12 + fecha.month - 1 - cantidad
    anio, mes_cero_indexado = divmod(indice_mes, 12)
    mes = mes_cero_indexado + 1
    dia = min(fecha.day, monthrange(anio, mes)[1])
    return date(anio, mes, dia)


def _restar_anios(fecha: date, cantidad: int) -> date:
    anio = fecha.year - cantidad
    dia = min(fecha.day, monthrange(anio, fecha.month)[1])
    return date(anio, fecha.month, dia)


def exportacion_disponible(pregunta: str) -> bool:
    return intencion_exportacion_excel(pregunta) is not None


def es_pregunta_administrativa(pregunta: str) -> bool:
    return normalizar(pregunta) == normalizar(PREGUNTA_ADMINISTRATIVA)


def intencion_exportacion_excel(pregunta: str) -> str | None:
    if es_pregunta_administrativa(pregunta):
        return INTENT_EXPORTACION_ADMIN_VENTAS_AYER
    productos = _cargar_datos()["productos"]
    deteccion = detectar(pregunta, productos)
    if deteccion is None:
        return None
    if deteccion.clave in _INTENTS_VENTAS:
        if deteccion.limite is not None and not 1 <= deteccion.limite <= 100:
            return None
        try:
            obtener_rango_periodo_ventas(deteccion, pregunta)
        except ConsultaPeriodoInvalida:
            return None
        if deteccion.clave == "ventas_producto_periodo" and not deteccion.producto:
            return None
        return deteccion.clave
    if deteccion.clave in INTENTS_EXPORTACION_VENTAS_LISTA:
        if (
            deteccion.clave == "productos_vendidos_stock_periodo"
            and not _rango_stock_valido(deteccion)
        ):
            return None
        try:
            obtener_rango_periodo_ventas(deteccion, pregunta)
        except ConsultaPeriodoInvalida:
            return None
        return deteccion.clave
    if (
        deteccion.clave == INTENT_EXPORTACION_VENTAS_STOCK_BAJO
        or deteccion.clave == "listar_productos"
        or (
            deteccion.clave in INTENTS_EXPORTACION_CATALOGO_FILTRADO
            and (
                deteccion.clave != "productos_marca"
                or deteccion.marca is not None
            )
            and (
                deteccion.clave != "productos_categoria"
                or deteccion.categoria is not None
            )
            and (
                deteccion.clave
                not in {
                    "productos_stock_cercano_cero",
                    "productos_stock_rango",
                    "stock_agotado",
                }
                or _rango_stock_valido(deteccion)
            )
        )
        or deteccion.clave in INTENTS_EXPORTACION_VENTAS_LISTA
        or permite_estadisticas(deteccion)
    ):
        return deteccion.clave
    return None


def obtener_productos_vendidos_stock_bajo_semana_anterior(
    hoy: date | None = None,
    stock_minimo: float = 0.0,
    stock_maximo: float = 15.0,
) -> dict[str, Any]:
    """Cruza ventas netas de la semana completa anterior con stock actual."""
    from app.services import estadisticas_ventas

    desde, hasta = rango_semana_completa_anterior(hoy)
    datos_inventario = _leer_datos()
    datos_ventas = estadisticas_ventas.obtener_estadisticas(
        desde, hasta, incluir_productos=True
    )
    unidades_por_codigo = {
        producto["codigo"]: producto["unidades_netas"]
        for producto in datos_ventas["productos"]
        if producto["unidades_netas"] > 0
    }

    productos = []
    for producto in datos_inventario["productos"]:
        existencia = producto["stock"]
        unidades_vendidas = unidades_por_codigo.get(producto["codigo"])
        if (
            existencia is None
            or not stock_minimo <= existencia <= stock_maximo
            or unidades_vendidas is None
        ):
            continue
        productos.append(
            {
                "codigo": producto["codigo"],
                "nombre": producto["nombre"],
                "existencia_actual": existencia,
                "unidades_netas_vendidas": unidades_vendidas,
            }
        )

    productos.sort(
        key=lambda producto: (
            producto["nombre"].casefold(),
            producto["codigo"],
        )
    )
    return {
        "desde": desde,
        "hasta": hasta,
        "deposito": datos_inventario["deposito"],
        "stock_minimo": stock_minimo,
        "stock_maximo": stock_maximo,
        "productos": productos,
    }


def obtener_productos_vendidos_periodo(
    deteccion: DeteccionIntent,
    pregunta: str,
) -> dict[str, Any]:
    from app.services import estadisticas_ventas

    desde, hasta, _periodo = obtener_rango_periodo_ventas(deteccion, pregunta)
    datos_inventario = _leer_datos()
    datos_ventas = estadisticas_ventas.obtener_estadisticas(
        desde, hasta, incluir_productos=True
    )
    unidades_por_codigo = {
        producto["codigo"].casefold(): producto["unidades_netas"]
        for producto in datos_ventas["productos"]
    }
    codigos_seleccionados = {
        producto["codigo"].casefold() for producto in deteccion.productos
    }
    filtrar_por_producto = deteccion.filtro_producto is not None
    filtrar_stock = deteccion.clave == "productos_vendidos_stock_periodo"
    minimo = deteccion.stock_minimo if filtrar_stock else None
    maximo = deteccion.stock_maximo if filtrar_stock else None
    productos = []
    for producto in datos_inventario["productos"]:
        codigo = producto["codigo"].casefold()
        if (
            (codigos_seleccionados or filtrar_por_producto)
            and codigo not in codigos_seleccionados
        ):
            continue
        unidades = unidades_por_codigo.get(codigo)
        existencia = producto["stock"]
        if unidades is None:
            if not codigos_seleccionados:
                continue
            unidades = 0.0
        if filtrar_por_producto and unidades <= 0:
            continue
        if not codigos_seleccionados and unidades <= 0:
            continue
        if filtrar_stock and (
            existencia is None
            or minimo is None
            or maximo is None
            or not minimo <= existencia <= maximo
        ):
            continue
        productos.append(
            {
                "codigo": producto["codigo"],
                "nombre": producto["nombre"],
                "categoria": producto["categoria"],
                "marca": producto["marca"],
                "existencia_actual": existencia,
                "unidades_netas_vendidas": unidades,
            }
        )
    productos.sort(
        key=lambda producto: (
            producto["nombre"].casefold(),
            producto["codigo"],
        )
    )
    return {
        "desde": desde,
        "hasta": hasta,
        "deposito": datos_inventario["deposito"],
        "productos": productos,
    }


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
    } or re.search(r"\b(hoy|dia de hoy)\b", consulta):
        return hoy, hoy, "hoy"
    if "anteayer" in consulta:
        fecha = hoy - timedelta(days=2)
        return fecha, fecha, "anteayer"
    if re.search(r"\b(ayer|dia anterior|dia previo)\b", consulta):
        fecha = hoy - timedelta(days=1)
        periodo = (
            "el día anterior"
            if re.search(r"\b(dia anterior|dia previo)\b", consulta)
            else "ayer"
        )
        return fecha, fecha, periodo
    if re.search(r"\b(este ano|ano actual|ano en curso)\b", consulta):
        return date(hoy.year, 1, 1), hoy, "este año"
    if re.search(r"\b(ano pasado|ano anterior|ano previo)\b", consulta):
        anio = hoy.year - 1
        return date(anio, 1, 1), date(anio, 12, 31), "el año pasado"
    if re.search(r"\bultimos?\s+\d+\s+anos?\b", consulta) or re.search(
        r"\bultimos?\s+(?:uno|una|dos|tres|cuatro|cinco|seis|siete|"
        r"ocho|nueve|diez)\s+anos?\b",
        consulta,
    ):
        cantidad = _limite_anios(pregunta)
        desde = _restar_anios(hoy, cantidad)
        return desde, hoy, f"los últimos {cantidad} años"
    if re.search(r"\b(esta semana|semana actual)\b", consulta):
        desde = hoy - timedelta(days=hoy.weekday())
        return desde, hoy, "esta semana"
    if re.search(r"\b(semana pasada|semana anterior|ultima semana)\b", consulta):
        desde, hasta = rango_semana_completa_anterior(hoy)
        return desde, hasta, "la semana completa anterior"
    if re.search(
        r"\b(mes pasado|mes anterior|mes previo|pasado mes)\b", consulta
    ):
        ultimo_dia = hoy.replace(day=1) - timedelta(days=1)
        desde = ultimo_dia.replace(day=1)
        return desde, ultimo_dia, "el mes pasado"
    if re.search(r"\b(este mes|mes actual|mensual)\b", consulta):
        return hoy.replace(day=1), hoy, "este mes"
    if re.search(r"\bultimos?\s+\d+\s+meses?\b", consulta) or re.search(
        r"\bultimos?\s+(?:uno|una|dos|tres|cuatro|cinco|seis|siete|"
        r"ocho|nueve|diez|quince|veinte|treinta|sesenta|noventa)"
        r"\s+meses?\b",
        consulta,
    ):
        cantidad = _limite_meses(pregunta)
        desde = _restar_meses(hoy, cantidad)
        return desde, hoy, f"los últimos {cantidad} meses"
    if re.search(r"\bultimos?\b", consulta):
        cantidad = _limite_dias(pregunta)
        desde = hoy - timedelta(days=cantidad - 1)
        return desde, hoy, f"los últimos {cantidad} días"

    fechas = _fechas_explicitas(pregunta, hoy)
    if fechas is not None:
        from app.services import estadisticas_ventas

        desde, hasta = fechas
        try:
            estadisticas_ventas.validar_rango(desde, hasta)
        except ValueError as exc:
            raise ConsultaPeriodoInvalida(str(exc)) from exc
        if desde == hasta:
            periodo = f"el {desde.isoformat()}"
        else:
            periodo = f"del {desde.isoformat()} al {hasta.isoformat()}"
        return desde, hasta, periodo

    meses = "|".join(_MESES)
    mes_explicito = re.search(
        rf"\b(?:mes\s+de\s+)?({meses})\s+(?:de\s+)?(\d{{2}}|\d{{4}})\b",
        consulta,
    )
    if mes_explicito is not None:
        try:
            anio = _expandir_anio_corto(mes_explicito.group(2))
            numero_mes = _MESES[mes_explicito.group(1)]
            desde = date(anio, numero_mes, 1)
            hasta = date(
                anio,
                numero_mes,
                monthrange(anio, numero_mes)[1],
            )
            from app.services import estadisticas_ventas

            estadisticas_ventas.validar_rango(desde, hasta)
        except ValueError as exc:
            raise ConsultaPeriodoInvalida(
                "El mes y año indicados no forman un período válido."
            ) from exc
        return desde, hasta, f"{mes_explicito.group(1)} de {anio}"

    mes_sin_anio = re.search(
        rf"\b(?:mes\s+de|en|de|durante)\s+({meses})\b",
        consulta,
    )
    if mes_sin_anio is not None:
        numero_mes = _MESES[mes_sin_anio.group(1)]
        anio = hoy.year if numero_mes <= hoy.month else hoy.year - 1
        desde = date(anio, numero_mes, 1)
        hasta = date(anio, numero_mes, monthrange(anio, numero_mes)[1])
        return desde, hasta, f"{mes_sin_anio.group(1)} de {anio}"

    anio_explicito = re.search(
        r"\b(?:ano\s+(?:de\s+)?)?((?:19|20)\d{2})\b",
        consulta,
    )
    if anio_explicito is not None:
        anio = int(anio_explicito.group(1))
        try:
            desde = date(anio, 1, 1)
            hasta = date(anio, 12, 31)
            from app.services import estadisticas_ventas

            estadisticas_ventas.validar_rango(desde, hasta)
        except ValueError as exc:
            raise ConsultaPeriodoInvalida(
                "El año indicado no forma un período válido."
            ) from exc
        return desde, hasta, f"el año {anio}"

    if re.search(
        r"\b(semana|mes|ano|anos|trimestre|pasado|pasada|anterior|"
        r"desde|hasta|entre|hace)\b",
        consulta,
    ):
        raise ConsultaPeriodoInvalida(
            "No pude interpretar ese período. Indique ayer, una semana o mes "
            "calendario, el año actual, últimos N días o fechas concretas."
        )

    desde = hoy.replace(day=1)
    return desde, hoy, "este mes"


def obtener_rango_ventas_administrativas(
    pregunta: str,
) -> tuple[date, date, str] | None:
    if es_pregunta_administrativa(pregunta):
        fecha_ayer = _fecha_actual_ventas() - timedelta(days=1)
        return fecha_ayer, fecha_ayer, "ayer"

    deteccion = detectar(pregunta, _cargar_datos()["productos"])
    if deteccion is None or deteccion.clave != "productos_vendidos_periodo":
        return None
    return obtener_rango_periodo_ventas(deteccion, pregunta)


def responder_ventas_administrativas(pregunta: str) -> dict[str, Any]:
    try:
        resultado_cambiario = analizar_operacion_cambiaria(pregunta)
    except auditoria_cambiaria.ConsultaCambiariaInvalida as exc:
        return {
            "intencion": f"{INTENT_AUDITORIA_CAMBIARIA}_invalida",
            "respuesta": str(exc),
            "fuente": ETIQUETA_FUENTE,
            "estadisticas_disponibles": False,
            "exportacion_disponible": False,
        }
    if resultado_cambiario is not None:
        return {
            "intencion": INTENT_AUDITORIA_CAMBIARIA,
            "respuesta": auditoria_cambiaria.formatear_respuesta(
                resultado_cambiario
            ),
            "fuente": f"{ETIQUETA_FUENTE}; tasa BCV oficial de DolarAPI",
            "estadisticas_disponibles": False,
            "exportacion_disponible": True,
        }

    try:
        rango = obtener_rango_ventas_administrativas(pregunta)
    except ConsultaPeriodoInvalida as exc:
        return {
            "intencion": "ventas_periodo_administrativa_invalido",
            "respuesta": str(exc),
            "fuente": ETIQUETA_FUENTE,
            "estadisticas_disponibles": False,
            "exportacion_disponible": False,
        }
    if rango is None:
        return {
            "intencion": "ventas_periodo_administrativa_no_reconocido",
            "respuesta": (
                "No pude interpretar el período. Prueba con una fecha "
                "como 30/11/2026, un mes como noviembre 2026, "
                "«últimos 3 meses», «este año», «año pasado» o "
                "«últimos 3 años»."
            ),
            "fuente": ETIQUETA_FUENTE,
            "estadisticas_disponibles": False,
            "exportacion_disponible": False,
        }

    desde, hasta, periodo = rango
    from app.services import estadisticas_ventas

    lineas = estadisticas_ventas.obtener_ventas_detalladas_periodo(desde, hasta)
    fecha_texto = (
        desde.isoformat()
        if desde == hasta
        else f"{desde.isoformat()} a {hasta.isoformat()}"
    )
    intencion = (
        INTENT_EXPORTACION_ADMIN_VENTAS_AYER
        if es_pregunta_administrativa(pregunta)
        else INTENT_EXPORTACION_ADMIN_VENTAS_PERIODO
    )
    if lineas:
        respuesta = (
            f"¡Listo! Los datos de ventas del período {fecha_texto} "
            f"({periodo}) ya están disponibles en el archivo Excel. "
            "Por favor, descárgalo usando el botón «Descargar Excel»."
        )
    else:
        respuesta = (
            f"No se encontraron ventas vigentes en {fecha_texto} ({periodo}). "
            "De igual forma, preparé el archivo Excel por si deseas "
            "descargarlo con el botón «Descargar Excel»."
        )
    return {
        "intencion": intencion,
        "respuesta": respuesta,
        "fuente": ETIQUETA_FUENTE,
        "estadisticas_disponibles": False,
        "exportacion_disponible": True,
    }


def analizar_operacion_cambiaria(
    pregunta: str,
) -> auditoria_cambiaria.ResultadoAuditoria | None:
    operacion = auditoria_cambiaria.parsear_operacion(pregunta)
    if operacion is None:
        return None
    tasa_bcv = auditoria_cambiaria.obtener_tasa_bcv()
    tasa_paralelo = (
        auditoria_cambiaria.obtener_tasa_paralelo(RUTA_DBISAM)
        if operacion.tipo_pago == "bs"
        else None
    )
    return auditoria_cambiaria.calcular(
        operacion,
        tasa_paralelo=tasa_paralelo,
        tasa_bcv=tasa_bcv,
    )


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

    if clave in {"ventas_hoy", "ventas_mes", "ventas_periodo"}:
        texto = (
            f"Durante {periodo} se registraron "
            f"{_formatear_monto(resumen['total_neto'])} de total neto facturado "
            f"en {_ventas_validas_texto(resumen['ventas_validas'])} con detalle. "
            f"Se contabilizaron {_unidades_netas_texto(resumen['unidades_netas'])}. "
            "El importe no equivale al dinero cobrado."
        )
    elif clave in {
        "transacciones_hoy",
        "transacciones_mes",
        "transacciones_periodo",
    }:
        texto = (
            f"Durante {periodo} se registraron "
            f"{_ventas_validas_texto(resumen['ventas_validas'])} con detalle."
        )
    elif clave in {"producto_mas_vendido", "productos_mas_vendidos"}:
        productos = [
            producto
            for producto in datos.get("productos", datos["mas_vendidos"])
            if producto["unidades_netas"] > 0
        ]
        productos.sort(
            key=lambda producto: (
                -producto["unidades_netas"],
                producto["nombre"].casefold(),
                producto["codigo"],
            )
        )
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
            limite = deteccion.limite if deteccion.limite is not None else 5
            if not 1 <= limite <= 100:
                raise ConsultaPeriodoInvalida(
                    "Los rankings del chat admiten un límite entre 1 y 100."
                )
            productos = productos[:limite]
            lineas = [
                f"{indice}. {producto['nombre']} ({producto['codigo']}): "
                f"{_unidades_texto(producto['unidades_netas'])}"
                for indice, producto in enumerate(productos, start=1)
            ]
            texto = (
                f"Los {len(productos)} productos con más unidades netas durante "
                f"{periodo}:\n" + "\n".join(lineas)
            )
    elif clave == "producto_menos_vendido":
        productos = [
            producto
            for producto in datos.get("productos", datos["menos_vendidos"])
            if producto["unidades_netas"] > 0
        ]
        productos.sort(
            key=lambda producto: (
                producto["unidades_netas"],
                producto["nombre"].casefold(),
                producto["codigo"],
            )
        )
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
                "netas positivas. Puedes descargar el detalle en Excel."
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
        if deteccion.clave in {
            "ventas_producto_hoy",
            "ventas_producto_mes",
            "ventas_producto_periodo",
        }:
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
        if deteccion.limite is not None and not 1 <= deteccion.limite <= 100:
            return False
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
                f"No hay existencias registradas para {producto['nombre']} "
                f"({producto['codigo']}); esto no confirma que tenga cero unidades."
            )
        return (
            f"{producto['nombre']} ({producto['codigo']}) tiene "
            f"{_cantidad(producto['stock'])} unidades registradas."
        )

    if clave == "stock_total":
        return (
            f"Las existencias registradas suman "
            f"{_cantidad(resumen['unidades_registradas'])} unidades para "
            f"{resumen['productos_con_existencia']} productos. "
            f"{_sin_fila_texto(resumen['productos_sin_fila_existencia'])}"
        )

    if clave == "stock_categoria":
        if deteccion.categoria is None:
            raise ValueError("El intent de stock por categoría requiere una categoría.")
        seleccion = productos_por_categoria(deteccion.categoria, productos)
        if not seleccion:
            return (
                f"No encontré productos cuya categoría registrada coincida con "
                f"“{deteccion.categoria}” en el catálogo."
            )
        con_existencia_categoria = _productos_con_existencia(seleccion)
        unidades_registradas = sum(
            producto["stock"] for producto in con_existencia_categoria
        )
        respuesta = (
            f"Se registran {_cantidad(unidades_registradas)} unidades para "
            f"{len(con_existencia_categoria)} de {len(seleccion)} productos "
            f"de la categoría “{deteccion.categoria}”."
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
                return "No hay marcas con existencias registradas."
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
            f"registradas entre {len(seleccion)} productos."
        )

    if clave in {"producto_mas_stock", "producto_menos_stock"}:
        if not con_existencia:
            return "No hay existencias registradas para comparar."
        es_mayor = clave == "producto_mas_stock"
        if deteccion.limite is None:
            ordenar = max if es_mayor else min
            producto = ordenar(con_existencia, key=lambda item: item["stock"])
            direccion = "mayor" if es_mayor else "menor"
            return (
                f"{producto['nombre']} ({producto['codigo']}) tiene la "
                f"{direccion} existencia registrada: "
                f"{_cantidad(producto['stock'])} unidades entre "
                f"{len(con_existencia)} productos."
            )
        if not 1 <= deteccion.limite <= 100:
            return "Los listados de existencias admiten un límite entre 1 y 100."
        productos_ordenados = sorted(
            con_existencia,
            key=lambda item: (
                -item["stock"] if es_mayor else item["stock"],
                item["nombre"].casefold(),
                item["codigo"],
            ),
        )[: deteccion.limite]
        comparativo = "más" if es_mayor else "menos"
        if deteccion.limite > 5:
            cantidad = len(productos_ordenados)
            resumen = (
                f"Encontré {cantidad} "
                f"{_nombre_cantidad_productos(cantidad)} con "
                f"{comparativo} existencias registradas"
            )
            if cantidad < deteccion.limite:
                resumen += f"; solicitaste {deteccion.limite}"
            return (
                f"{resumen}. La lista es extensa para mostrarla aquí; "
                "descarga el Excel para ver los resultados."
            )
        if deteccion.limite == 1:
            encabezado = (
                "El producto con la "
                f"{'mayor' if es_mayor else 'menor'} "
                "existencia registrada:"
            )
        elif len(productos_ordenados) < deteccion.limite:
            encabezado = (
                f"Encontré {len(productos_ordenados)} productos con "
                f"{comparativo} existencias registradas; solicitaste "
                f"{deteccion.limite}:"
            )
        else:
            encabezado = (
                f"Los {len(productos_ordenados)} productos con "
                f"{comparativo} existencias registradas:"
            )
        lineas = [
            f"{indice}. {producto['nombre']} ({producto['codigo']}): "
            f"{_cantidad(producto['stock'])} unidades"
            for indice, producto in enumerate(productos_ordenados, start=1)
        ]
        return (
            encabezado
            + "\n"
            + "\n".join(lineas)
            + "\nSolo se consideran productos con existencia registrada."
        )

    if clave == "listar_productos":
        return (
            f"El catálogo contiene {resumen['productos_catalogo']} productos. "
            "Puedes descargar el listado completo en Excel."
        )

    if clave in INTENTS_EXPORTACION_CATALOGO_FILTRADO:
        if clave == "productos_categoria" and not deteccion.categoria:
            return "Indique la categoría que desea consultar."
        if clave == "productos_marca" and not deteccion.marca:
            return "Indique una marca del catálogo para preparar el listado."
        if clave in {
            "productos_stock_cercano_cero",
            "productos_stock_rango",
            "stock_agotado",
        } and not _rango_stock_valido(deteccion):
            return (
                "No pude interpretar el rango de existencia; indique dos "
                "límites válidos."
            )
        seleccion = obtener_productos_catalogo_filtrados(deteccion)
        if clave == "productos_categoria":
            filtro = f"de la categoría “{deteccion.categoria}”"
        elif clave == "productos_marca":
            filtro = f"de la marca “{deteccion.marca}”"
        elif clave == "productos_generadores":
            filtro = (
                "del catálogo de generadores eléctricos"
                if deteccion.solo_electricos
                else "del catálogo de generadores"
            )
        elif deteccion.stock_minimo == deteccion.stock_maximo:
            filtro = f"con existencia registrada de {_cantidad(deteccion.stock_minimo)}"
        else:
            filtro = (
                f"con existencia registrada entre "
                f"{_cantidad(deteccion.stock_minimo)} y "
                f"{_cantidad(deteccion.stock_maximo)} unidades"
            )
        if not seleccion:
            return f"No encontré productos {filtro} en el catálogo."
        respuesta = (
            f"Encontré {len(seleccion)} "
            f"{_nombre_cantidad_productos(len(seleccion))} {filtro}. "
        )
        if clave == "productos_generadores":
            respuesta += (
                "El Excel muestra la existencia actual registrada; una fila "
                "faltante no confirma stock cero. "
            )
        respuesta += "Puedes descargar el listado en Excel."
        if clave in {
            "stock_agotado",
            "productos_stock_cercano_cero",
            "productos_stock_rango",
        }:
            respuesta += (
                " Solo se consideran existencias registradas; una fila ausente "
                "no se toma como cero."
            )
        return respuesta

    if clave == "cantidad_productos":
        return (
            f"El catálogo contiene {resumen['productos_catalogo']} productos. "
            f"Hay existencias registradas para "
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
            f"Las existencias registradas suman "
            f"{_cantidad(unidades_registradas)} unidades para "
            f"{len(con_existencia_generadores)} de ellas."
        )
        if sin_fila:
            respuesta += f" {_sin_fila_texto(sin_fila)}"
        else:
            respuesta += " Todas tienen existencias registradas."
        return respuesta

    if clave == "resumen_inventario":
        return (
            f"El catálogo tiene {resumen['productos_catalogo']} productos. "
            f"Las existencias registradas suman "
            f"{_cantidad(resumen['unidades_registradas'])} "
            f"unidades en {resumen['productos_con_existencia']} productos; "
            f"{_sin_fila_texto(resumen['productos_sin_fila_existencia'])}"
        )

    raise ValueError(f"No hay respuesta configurada para el intent: {clave}")


def _datos_consultados(intencion: str) -> str:
    if intencion == INTENT_EXPORTACION_ADMIN_VENTAS_AYER:
        return "ventas por línea del día anterior y existencias actuales"
    if intencion in _INTENTS_VENTAS or intencion in INTENTS_EXPORTACION_VENTAS_LISTA:
        if intencion == "productos_vendidos_stock_periodo":
            return "ventas del período y existencias actuales"
        return "ventas del período consultado"
    if intencion == INTENT_EXPORTACION_VENTAS_STOCK_BAJO:
        return "ventas del período y existencias actuales"
    return "catálogo de productos y existencias actuales"


def responder(pregunta: str) -> dict[str, Any]:
    """Clasifica una consulta y responde solo con datos de la copia DBISAM."""
    datos = _cargar_datos()
    if es_pregunta_administrativa(pregunta):
        fecha_ayer = _fecha_actual_ventas() - timedelta(days=1)
        return {
            "intencion": INTENT_EXPORTACION_ADMIN_VENTAS_AYER,
            "respuesta": (
                "He preparado la lista de productos vendidos el "
                f"{fecha_ayer.isoformat()}. Descárgala con el botón "
                "«Descargar Excel»."
                f"\n\nDatos consultados: "
                f"{_datos_consultados(INTENT_EXPORTACION_ADMIN_VENTAS_AYER)}."
            ),
            "fuente": ETIQUETA_FUENTE,
            "estadisticas_disponibles": False,
            "exportacion_disponible": True,
        }
    deteccion = detectar(pregunta, datos["productos"])
    fuente = ETIQUETA_FUENTE
    if deteccion is None:
        texto = (
            "No reconocí esa consulta. Puedo consultar catálogo, existencias "
            "registradas y ventas por períodos como ayer, semana, mes, año "
            "actual o fechas concretas; también puedo preparar listados en Excel."
        )
        intencion = "no_reconocida"
        exportacion_disponible = False
    elif es_intent_ventas(deteccion):
        intencion = deteccion.clave
        try:
            texto, _corte = _responder_ventas(deteccion, pregunta)
        except ConsultaPeriodoInvalida as exc:
            texto = str(exc)
            exportacion_disponible = False
        else:
            exportacion_disponible = intencion_exportacion_excel(pregunta) is not None
    elif deteccion.clave in INTENTS_EXPORTACION_VENTAS_LISTA:
        intencion = deteccion.clave
        if (
            deteccion.clave == "productos_vendidos_stock_periodo"
            and not _rango_stock_valido(deteccion)
        ):
            texto = (
                "La copia no tiene un mínimo de stock bajo validado; indique "
                "un rango de existencia para filtrar."
                if re.search(
                    r"\b(poco stock|stock bajo|bajo stock|existencias bajas)\b",
                    normalizar(pregunta),
                )
                else (
                    "No pude interpretar el rango de existencia; indique dos "
                    "límites válidos."
                )
            )
            exportacion_disponible = False
        else:
            try:
                resultado = obtener_productos_vendidos_periodo(
                    deteccion, pregunta
                )
            except ConsultaPeriodoInvalida as exc:
                texto = str(exc)
                exportacion_disponible = False
            else:
                productos = resultado["productos"]
                desde = resultado["desde"]
                hasta = resultado["hasta"]
                periodo = f"{desde.isoformat()} a {hasta.isoformat()}"
                if deteccion.filtro_producto is not None:
                    if not deteccion.productos:
                        texto = (
                            "No encontré productos del catálogo que coincidan "
                            f"con “{deteccion.filtro_producto}”."
                        )
                    elif not productos:
                        texto = (
                            "No se registraron ventas netas positivas de "
                            f"productos que coincidan con "
                            f"“{deteccion.filtro_producto}” del {periodo}."
                        )
                    else:
                        unidades_netas = sum(
                            producto["unidades_netas_vendidas"]
                            for producto in productos
                        )
                        cantidad_mostrada = min(5, len(productos))
                        lineas = []
                        for indice, producto in enumerate(
                            productos[:cantidad_mostrada], start=1
                        ):
                            unidades = _unidades_netas_texto(
                                producto["unidades_netas_vendidas"]
                            )
                            lineas.append(
                                f"{indice}. {producto['nombre']} "
                                f"({producto['codigo']}): {unidades}"
                            )
                        texto = (
                            f"Encontré {len(productos)} referencias de "
                            f"“{deteccion.filtro_producto}” con ventas netas "
                            f"positivas del {periodo}: "
                            f"{_unidades_netas_texto(unidades_netas)} en total.\n"
                            + "\n".join(lineas)
                        )
                        if len(productos) > cantidad_mostrada:
                            texto += (
                                f"\nSe muestran {cantidad_mostrada} de "
                                f"{len(productos)} referencias; puedes descargar "
                                "el listado completo en Excel."
                            )
                        else:
                            texto += " Puedes descargar el listado en Excel."
                elif productos:
                    if deteccion.productos:
                        unidades_netas = sum(
                            producto["unidades_netas_vendidas"]
                            for producto in productos
                        )
                        texto = (
                            f"Los {len(productos)} productos seleccionados "
                            f"registran en conjunto "
                            f"{_unidades_netas_texto(unidades_netas)} del "
                            f"{periodo}."
                        )
                    else:
                        texto = (
                            f"Encontré {len(productos)} "
                            f"{_nombre_cantidad_productos(len(productos))} con ventas netas "
                            f"positivas del {periodo}."
                        )
                    if deteccion.clave == "productos_vendidos_stock_periodo":
                        texto += (
                            f" La existencia actual registrada está entre "
                            f"{_cantidad(deteccion.stock_minimo or 0)} y "
                            f"{_cantidad(deteccion.stock_maximo or 0)} unidades."
                        )
                    texto += " Puedes descargar el listado en Excel."
                else:
                    texto = (
                        f"No encontré productos con ventas netas positivas del "
                        f"{periodo}"
                    )
                    if deteccion.clave == "productos_vendidos_stock_periodo":
                        texto += (
                            " con existencia actual dentro del rango solicitado"
                        )
                    texto += "."
                if deteccion.clave == "productos_vendidos_stock_periodo":
                    texto += (
                        " Se excluyen productos sin fila de existencia; el stock "
                        "es actual."
                    )
                exportacion_disponible = True
    elif deteccion and deteccion.clave == INTENT_EXPORTACION_VENTAS_STOCK_BAJO:
        stock_minimo = (
            deteccion.stock_minimo
            if deteccion.stock_minimo is not None
            else 0.0
        )
        stock_maximo = (
            deteccion.stock_maximo
            if deteccion.stock_maximo is not None
            else 15.0
        )
        datos_lista = obtener_productos_vendidos_stock_bajo_semana_anterior(
            stock_minimo=stock_minimo,
            stock_maximo=stock_maximo,
        )
        cantidad = len(datos_lista["productos"])
        periodo = (
            f"{datos_lista['desde'].isoformat()} al "
            f"{datos_lista['hasta'].isoformat()}"
        )
        if cantidad:
            texto = (
                f"Encontré {cantidad} {_nombre_cantidad_productos(cantidad)} "
                f"vendidos del {periodo} con "
                f"existencia actual entre {_cantidad(stock_minimo)} y "
                f"{_cantidad(stock_maximo)} unidades."
            )
        else:
            texto = (
                f"No encontré productos vendidos del {periodo} con existencia "
                f"actual entre {_cantidad(stock_minimo)} y "
                f"{_cantidad(stock_maximo)} unidades."
            )
        texto += (
            " Se excluyen productos sin fila de existencia; el inventario "
            "corresponde a la copia actual."
        )
        intencion = deteccion.clave
        exportacion_disponible = True
    else:
        texto = _responder_intent(deteccion, datos)
        intencion = deteccion.clave
        exportacion_disponible = intencion_exportacion_excel(pregunta) is not None

    return {
        "intencion": intencion,
        "respuesta": (
            f"{texto}\n\nDatos consultados: {_datos_consultados(intencion)}."
        ),
        "fuente": fuente,
        "estadisticas_disponibles": False,
        "exportacion_disponible": exportacion_disponible,
    }


def preguntas_sugeridas(
    *, incluir_administrativa: bool = False
) -> list[dict[str, Any]]:
    """Agrupa sugerencias compatibles con el catálogo y los intents disponibles."""
    productos = _cargar_datos()["productos"]
    con_existencia = _productos_con_existencia(productos)
    con_existencia.sort(key=lambda producto: producto["codigo"])
    producto = con_existencia[0] if con_existencia else productos[0]
    categorias = [
        {
            "nombre": "Inventario",
            "preguntas": [
                "¿Cuántos productos tenemos?",
                "¿Cuántos artículos hay en el catálogo?",
                "Dame un resumen del inventario",
                "¿Cuál es el estado del inventario?",
                "¿Cuánto stock total está registrado?",
                "¿Qué productos tienen existencia cercana a cero?",
            ],
        },
        {
            "nombre": "Ventas",
            "preguntas": [
                "¿Cuánto se vendió ayer?",
                "¿Cuántas facturas hubo ayer?",
                "¿Cuánto se vendió este mes?",
                "¿Cuántas ventas hubo este mes?",
                "¿Cuánto se vendió el pasado mes?",
                "¿Cuánto se vendió los últimos 3 meses?",
                "Necesito las ventas de tubos laminados del día 25/11/26",
                "Top 10 productos más vendidos en los últimos 7 días",
                "Lista los productos vendidos la semana pasada",
            ],
        },
        {
            "nombre": "Por producto",
            "preguntas": [
                f"¿Cuánto stock queda del {producto['codigo']}?",
                f"¿Qué existencias tiene {producto['nombre']}?",
                f"¿Cuántas unidades se vendieron hoy del {producto['codigo']}?",
                f"¿Cuántas unidades se vendieron del {producto['codigo']} ayer?",
                f"¿Cuántas unidades se vendieron del {producto['codigo']} este mes?",
                f"¿Cuánto se vendió de {producto['nombre']} este mes?",
            ],
        },
    ]
    if incluir_administrativa:
        categorias.append(
            {
                "nombre": "Administrativa",
                "preguntas": [
                    PREGUNTA_ADMINISTRATIVA,
                    "Dame una lista de productos que se vendieron hoy",
                    "Dame una lista de productos que se vendieron esta semana",
                    "Dame una lista de productos que se vendieron este mes",
                    "Dame una lista de productos que se vendieron el mes pasado",
                    "Dame una lista de productos que se vendieron los últimos 3 meses",
                    "Dame una lista de productos que se vendieron el año pasado",
                ],
            }
        )
    return categorias
