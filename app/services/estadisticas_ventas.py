"""Estadísticas de ventas calculadas desde la copia DBISAM de solo lectura."""

from __future__ import annotations

import math
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Literal

from app.config import get_settings
from app.services import chat_dbisam
from app.services.dbisam_snapshot import (
    leer_tabla_dbisam,
    obtener_metadatos as obtener_metadatos_snapshot,
)
from app.services.ventas_precios import (
    normalizar_precios_usd as _normalizar_precios_usd_compartido,
    numero_opcional as _numero_opcional_compartido,
    porcentajes_historicos_venta,
)


def _usar_postgres_ventas() -> bool:
    return get_settings().fuente_ventas == "postgres"

RUTA_DBISAM = get_settings().dbisam_data_path
TIPO_OPERACION_VENTA = 11
TIPO_OPERACION_COMPRA = 6
ESTADO_VIGENTE = 1
FECHA_DBISAM_SIN_VALOR = date(1899, 12, 30)
MAX_DIAS_RANGO = 3660
Agrupacion = Literal["dia", "semana", "mes"]


def _texto(valor: Any) -> str:
    return str(valor or "").strip()


def _numero(valor: Any, campo: str) -> float:
    if (
        isinstance(valor, bool)
        or not isinstance(valor, (int, float))
        or not math.isfinite(float(valor))
    ):
        raise chat_dbisam.FuenteDBISAMNoDisponible(
            f"Hay valores inválidos en el campo DBISAM {campo}."
        )
    return float(valor)


def _leer_fuentes() -> tuple[list[dict[str, Any]], ...]:
    if not RUTA_DBISAM.is_dir():
        raise chat_dbisam.FuenteDBISAMNoDisponible(
            "No está montada la copia DBISAM para consultar ventas."
        )

    try:
        operaciones = leer_tabla_dbisam(
            RUTA_DBISAM / "SOperacionInv.dat",
            (
                "FTI_AUTOINCREMENT",
                "FTI_DOCUMENTO",
                "FTI_TIPO",
                "FTI_STATUS",
                "FTI_VISIBLE",
                "FTI_TOTALNETO",
            ),
        )
        detalles = leer_tabla_dbisam(
            RUTA_DBISAM / "SDetalleVenta.dat",
            (
                "FDI_OPERACION_AUTOINCREMENT",
                "FDI_DOCUMENTO",
                "FDI_TIPOOPERACION",
                "FDI_STATUS",
                "FDI_CODIGO",
                "FDI_CANTIDAD",
                "FDI_FECHAOPERACION",
            ),
        )
        anulaciones = leer_tabla_dbisam(
            RUTA_DBISAM / "Anulaciones" / "SOperacionInv.dat",
            ("FTI_AUTOINCREMENT", "FTI_TIPO"),
        )
        catalogo = leer_tabla_dbisam(
            RUTA_DBISAM / "Sinventario.dat",
            ("FI_CODIGO", "FI_DESCRIPCION"),
        )
    except (OSError, ValueError) as exc:
        raise chat_dbisam.FuenteDBISAMNoDisponible(
            "No se pudieron leer las tablas necesarias para las estadísticas "
            "de ventas."
        ) from exc

    return operaciones, detalles, anulaciones, catalogo


def _agrupar_por(fecha: date, agrupacion: Agrupacion) -> date:
    if agrupacion == "dia":
        return fecha
    if agrupacion == "semana":
        return fecha - timedelta(days=fecha.weekday())
    return fecha.replace(day=1)


def _siguiente_periodo(fecha: date, agrupacion: Agrupacion) -> date:
    if agrupacion == "dia":
        return fecha + timedelta(days=1)
    if agrupacion == "semana":
        return fecha + timedelta(days=7)
    if fecha.month == 12:
        return date(fecha.year + 1, 1, 1)
    return date(fecha.year, fecha.month + 1, 1)


def _seleccionar_agrupacion(desde: date, hasta: date) -> Agrupacion:
    dias = (hasta - desde).days + 1
    if dias <= 31:
        return "dia"
    if dias <= 180:
        return "semana"
    return "mes"


def validar_rango(desde: date, hasta: date) -> None:
    if desde > hasta:
        raise ValueError("La fecha inicial no puede ser posterior a la fecha final.")
    if (hasta - desde).days > MAX_DIAS_RANGO:
        raise ValueError("El rango de fechas no puede superar los 10 años.")


def obtener_estadisticas(
    desde: date,
    hasta: date,
    *,
    incluir_productos: bool = False,
) -> dict[str, Any]:
    """Calcula totales y rankings de ventas en fechas inclusivas."""
    validar_rango(desde, hasta)
    if _usar_postgres_ventas():
        from app.services import ventas_postgres

        return ventas_postgres.obtener_estadisticas(
            desde, hasta, incluir_productos=incluir_productos
        )

    operaciones, detalles, anulaciones, filas_catalogo = _leer_fuentes()
    agrupacion = _seleccionar_agrupacion(desde, hasta)

    nombres_por_codigo: dict[str, str] = {}
    for fila in filas_catalogo:
        codigo = _texto(fila["FI_CODIGO"])
        if not codigo or codigo in nombres_por_codigo:
            raise chat_dbisam.FuenteDBISAMNoDisponible(
                "Sinventario contiene códigos de producto vacíos o duplicados."
            )
        nombres_por_codigo[codigo] = (
            _texto(fila["FI_DESCRIPCION"]) or f"Producto {codigo}"
        )

    operaciones_por_clave: dict[tuple[int, int], dict[str, Any]] = {}
    for fila in operaciones:
        if fila["FTI_TIPO"] != TIPO_OPERACION_VENTA:
            continue
        id_operacion = fila["FTI_AUTOINCREMENT"]
        if id_operacion is None:
            raise chat_dbisam.FuenteDBISAMNoDisponible(
                "SOperacionInv contiene una venta sin identificador."
            )
        clave = (int(id_operacion), TIPO_OPERACION_VENTA)
        if clave in operaciones_por_clave:
            raise chat_dbisam.FuenteDBISAMNoDisponible(
                "SOperacionInv contiene identificadores de venta duplicados."
            )
        operaciones_por_clave[clave] = fila

    anuladas: set[tuple[int, int]] = set()
    for fila in anulaciones:
        if fila["FTI_TIPO"] != TIPO_OPERACION_VENTA:
            continue
        id_operacion = fila["FTI_AUTOINCREMENT"]
        if id_operacion is None:
            raise chat_dbisam.FuenteDBISAMNoDisponible(
                "Anulaciones contiene una operación sin identificador."
            )
        anuladas.add((int(id_operacion), TIPO_OPERACION_VENTA))

    unidades_por_codigo: defaultdict[str, float] = defaultdict(float)
    operaciones_periodo: dict[tuple[int, int], float] = {}
    ventas_por_periodo: defaultdict[date, float] = defaultdict(float)
    ventas_por_dia: defaultdict[date, float] = defaultdict(float)
    unidades_por_periodo: defaultdict[date, float] = defaultdict(float)
    lineas_por_operacion: defaultdict[
        tuple[int, int], list[dict[str, Any]]
    ] = defaultdict(list)
    fechas_por_operacion: dict[tuple[int, int], date] = {}

    for fila in detalles:
        if (
            fila["FDI_TIPOOPERACION"] != TIPO_OPERACION_VENTA
            or fila["FDI_STATUS"] != ESTADO_VIGENTE
        ):
            continue

        id_operacion = fila["FDI_OPERACION_AUTOINCREMENT"]
        if id_operacion is None:
            raise chat_dbisam.FuenteDBISAMNoDisponible(
                "SDetalleVenta contiene una línea sin identificador de operación."
            )
        clave = (int(id_operacion), TIPO_OPERACION_VENTA)
        if clave in anuladas:
            continue
        operacion = operaciones_por_clave.get(clave)
        if operacion is None:
            raise chat_dbisam.FuenteDBISAMNoDisponible(
                "SDetalleVenta contiene una línea sin cabecera de venta coincidente."
            )
        if _texto(fila["FDI_DOCUMENTO"]) != _texto(operacion["FTI_DOCUMENTO"]):
            raise chat_dbisam.FuenteDBISAMNoDisponible(
                "El documento de una línea de venta no coincide con su cabecera."
            )
        if (
            operacion["FTI_STATUS"] != ESTADO_VIGENTE
            or operacion["FTI_VISIBLE"] is not True
        ):
            continue

        fecha_operacion = fila["FDI_FECHAOPERACION"]
        if (
            not isinstance(fecha_operacion, date)
            or fecha_operacion == FECHA_DBISAM_SIN_VALOR
        ):
            raise chat_dbisam.FuenteDBISAMNoDisponible(
                "Una línea de venta vigente no tiene fecha de operación válida."
            )
        fecha_registrada = fechas_por_operacion.setdefault(
            clave, fecha_operacion
        )
        if fecha_registrada != fecha_operacion:
            raise chat_dbisam.FuenteDBISAMNoDisponible(
                "Las líneas de una venta tienen fechas de operación distintas."
            )
        lineas_por_operacion[clave].append(fila)

    for clave, lineas in lineas_por_operacion.items():
        fecha_operacion = fechas_por_operacion[clave]
        if not desde <= fecha_operacion <= hasta:
            continue

        operacion = operaciones_por_clave[clave]
        total_neto = _numero(operacion["FTI_TOTALNETO"], "FTI_TOTALNETO")
        operaciones_periodo[clave] = total_neto
        periodo = _agrupar_por(fecha_operacion, agrupacion)
        ventas_por_periodo[periodo] += total_neto
        ventas_por_dia[fecha_operacion] += total_neto

        for fila in lineas:
            codigo = _texto(fila["FDI_CODIGO"])
            if not codigo:
                raise chat_dbisam.FuenteDBISAMNoDisponible(
                    "SDetalleVenta contiene una línea sin código de producto."
                )
            cantidad = _numero(fila["FDI_CANTIDAD"], "FDI_CANTIDAD")
            unidades_por_codigo[codigo] += cantidad
            unidades_por_periodo[periodo] += cantidad

    total_neto = sum(operaciones_periodo.values())
    unidades_netas = sum(unidades_por_codigo.values())
    productos_vendidos = [
        {
            "codigo": codigo,
            "nombre": nombres_por_codigo.get(
                codigo, f"Producto sin catálogo ({codigo})"
            ),
            "unidades_netas": round(unidades, 2),
        }
        for codigo, unidades in unidades_por_codigo.items()
        if unidades > 0
    ]
    ordenar_nombre = lambda producto: (
        producto["nombre"].casefold(),
        producto["codigo"],
    )
    mas_vendidos = sorted(
        productos_vendidos,
        key=lambda producto: (
            -producto["unidades_netas"],
            *ordenar_nombre(producto),
        ),
    )[:5]
    menos_vendidos = sorted(
        productos_vendidos,
        key=lambda producto: (
            producto["unidades_netas"],
            *ordenar_nombre(producto),
        ),
    )[:5]

    periodos: list[dict[str, Any]] = []
    periodo = _agrupar_por(desde, agrupacion)
    ultimo_periodo = _agrupar_por(hasta, agrupacion)
    while periodo <= ultimo_periodo:
        periodos.append(
            {
                "periodo": periodo.isoformat(),
                "total_neto": round(ventas_por_periodo[periodo], 2),
                "unidades_netas": round(unidades_por_periodo[periodo], 2),
            }
        )
        periodo = _siguiente_periodo(periodo, agrupacion)

    resultado = {
        "desde": desde,
        "hasta": hasta,
        "agrupacion": agrupacion,
        "resumen": {
            "total_neto": round(total_neto, 2),
            "ventas_validas": len(operaciones_periodo),
            "unidades_netas": round(unidades_netas, 2),
            "promedio_neto": round(
                total_neto / len(operaciones_periodo)
                if operaciones_periodo
                else 0,
                2,
            ),
            "productos_sin_ventas": sum(
                1
                for codigo in nombres_por_codigo
                if unidades_por_codigo[codigo] <= 0
            ),
        },
        "tendencia": periodos,
        "totales_por_dia": [
            {"fecha": fecha, "total_neto": total}
            for fecha, total in sorted(ventas_por_dia.items())
        ],
        "mas_vendidos": mas_vendidos,
        "menos_vendidos": menos_vendidos,
        "fuente": "Copia DBISAM · SOperacionInv y SDetalleVenta",
        "snapshot": obtener_metadatos_snapshot(),
        "nota": (
            "La fecha proviene de FDI_FECHAOPERACION y el total neto de "
            "FTI_TOTALNETO; este no equivale al dinero cobrado. Se excluyen "
            "operaciones tipo 11 registradas en Anulaciones; los rankings "
            "incluyen productos con unidades netas positivas."
        ),
    }
    if incluir_productos:
        resultado["productos"] = [
            {
                "codigo": codigo,
                "nombre": nombre,
                "unidades_netas": round(unidades_por_codigo[codigo], 2),
            }
            for codigo, nombre in sorted(
                nombres_por_codigo.items(),
                key=lambda elemento: (elemento[1].casefold(), elemento[0]),
            )
        ]
    return resultado


def _numero_opcional(valor: Any, campo: str) -> float | None:
    return _numero_opcional_compartido(valor, campo)


def _normalizar_precios_usd(
    precio_final_bruto: float,
    precio_lista_bs_raw: Any,
    precio_lista_ext_raw: Any,
    factor_raw: Any,
) -> tuple[float, float | None, bool]:
    """Normaliza el precio unitario y el P01 a dólares estadounidenses."""
    return _normalizar_precios_usd_compartido(
        precio_final_bruto, precio_lista_bs_raw, precio_lista_ext_raw, factor_raw
    )


def obtener_ventas_detalladas_periodo(
    desde: date,
    hasta: date,
) -> list[dict[str, Any]]:
    """Devuelve líneas vigentes del rango y el stock actual del catálogo."""
    validar_rango(desde, hasta)
    if _usar_postgres_ventas():
        from app.services import ventas_postgres

        return ventas_postgres.obtener_ventas_detalladas_periodo(desde, hasta)
    if not RUTA_DBISAM.is_dir():
        raise chat_dbisam.FuenteDBISAMNoDisponible(
            "No está montada la copia DBISAM para consultar ventas."
        )

    try:
        operaciones = leer_tabla_dbisam(
            RUTA_DBISAM / "SOperacionInv.dat",
            (
                "FTI_AUTOINCREMENT",
                "FTI_DOCUMENTO",
                "FTI_TIPO",
                "FTI_STATUS",
                "FTI_VISIBLE",
                "FTI_FACTORREFERENCIA",
            ),
        )
        detalles = leer_tabla_dbisam(
            RUTA_DBISAM / "SDetalleVenta.dat",
            (
                "FDI_OPERACION_AUTOINCREMENT",
                "FDI_DOCUMENTO",
                "FDI_TIPOOPERACION",
                "FDI_STATUS",
                "FDI_CODIGO",
                "FDI_CANTIDAD",
                "FDI_FECHAOPERACION",
                "FDI_PRECIOCONDESCUENTO",
                "FDI_PRECIOSINDESCUENTO",
                "FDI_COSTOACTUALEXT",
            ),
        )
        precios_lista = leer_tabla_dbisam(
            RUTA_DBISAM / "a2InvCostosPrecios.dat",
            (
                "FIC_CODEITEM",
                "FIC_COSTOACTEXTRANJERO",
                "FIC_P01PRECIOSINIMPUESTO",
                "FIC_P01PRECIOTOTALEXT",
            ),
        )
        anulaciones = leer_tabla_dbisam(
            RUTA_DBISAM / "Anulaciones" / "SOperacionInv.dat",
            ("FTI_AUTOINCREMENT", "FTI_TIPO"),
        )
        inventario = chat_dbisam.obtener_catalogo_actual()["productos"]
    except (OSError, ValueError) as exc:
        raise chat_dbisam.FuenteDBISAMNoDisponible(
            "No se pudieron leer las tablas necesarias para el reporte "
            "administrativo de ventas."
        ) from exc

    productos = {producto["codigo"]: producto for producto in inventario}
    precios_por_codigo: dict[str, tuple[Any, Any, Any]] = {}
    for fila in precios_lista:
        codigo = _texto(fila["FIC_CODEITEM"])
        if not codigo:
            continue
        if codigo in precios_por_codigo:
            raise chat_dbisam.FuenteDBISAMNoDisponible(
                "a2InvCostosPrecios contiene códigos de producto duplicados."
            )
        precios_por_codigo[codigo] = (
            fila.get("FIC_COSTOACTEXTRANJERO"),
            fila["FIC_P01PRECIOSINIMPUESTO"],
            fila.get("FIC_P01PRECIOTOTALEXT"),
        )

    ventas_por_clave: dict[tuple[int, int], dict[str, Any]] = {}
    for operacion in operaciones:
        if operacion["FTI_TIPO"] != TIPO_OPERACION_VENTA:
            continue
        identificador = operacion["FTI_AUTOINCREMENT"]
        if identificador is None:
            raise chat_dbisam.FuenteDBISAMNoDisponible(
                "SOperacionInv contiene una venta sin identificador."
            )
        clave = (int(identificador), TIPO_OPERACION_VENTA)
        if clave in ventas_por_clave:
            raise chat_dbisam.FuenteDBISAMNoDisponible(
                "SOperacionInv contiene identificadores de venta duplicados."
            )
        ventas_por_clave[clave] = operacion

    anuladas: set[tuple[int, int]] = set()
    for anulacion in anulaciones:
        if anulacion["FTI_TIPO"] != TIPO_OPERACION_VENTA:
            continue
        identificador = anulacion["FTI_AUTOINCREMENT"]
        if identificador is None:
            raise chat_dbisam.FuenteDBISAMNoDisponible(
                "Anulaciones contiene una operación sin identificador."
            )
        anuladas.add((int(identificador), TIPO_OPERACION_VENTA))

    resultado: list[dict[str, Any]] = []
    fechas_por_venta: dict[tuple[int, int], date] = {}
    for detalle in detalles:
        if (
            detalle["FDI_TIPOOPERACION"] != TIPO_OPERACION_VENTA
            or detalle["FDI_STATUS"] != ESTADO_VIGENTE
        ):
            continue

        identificador = detalle["FDI_OPERACION_AUTOINCREMENT"]
        if identificador is None:
            raise chat_dbisam.FuenteDBISAMNoDisponible(
                "SDetalleVenta contiene una línea sin identificador de operación."
            )
        clave = (int(identificador), TIPO_OPERACION_VENTA)
        if clave in anuladas:
            continue
        operacion = ventas_por_clave.get(clave)
        if operacion is None:
            raise chat_dbisam.FuenteDBISAMNoDisponible(
                "SDetalleVenta contiene una línea sin cabecera de venta coincidente."
            )
        if _texto(detalle["FDI_DOCUMENTO"]) != _texto(
            operacion["FTI_DOCUMENTO"]
        ):
            raise chat_dbisam.FuenteDBISAMNoDisponible(
                "El documento de una línea de venta no coincide con su cabecera."
            )
        if (
            operacion["FTI_STATUS"] != ESTADO_VIGENTE
            or operacion["FTI_VISIBLE"] is not True
        ):
            continue

        fecha_operacion = detalle["FDI_FECHAOPERACION"]
        if (
            not isinstance(fecha_operacion, date)
            or fecha_operacion == FECHA_DBISAM_SIN_VALOR
        ):
            raise chat_dbisam.FuenteDBISAMNoDisponible(
                "Una línea de venta vigente no tiene fecha de operación válida."
            )
        fecha_previa = fechas_por_venta.setdefault(clave, fecha_operacion)
        if fecha_previa != fecha_operacion:
            raise chat_dbisam.FuenteDBISAMNoDisponible(
                "Las líneas de una venta tienen fechas de operación distintas."
            )
        if not desde <= fecha_operacion <= hasta:
            continue

        cantidad = _numero(detalle["FDI_CANTIDAD"], "FDI_CANTIDAD")
        if cantidad <= 0:
            continue
        codigo = _texto(detalle["FDI_CODIGO"])
        producto = productos.get(codigo)
        if not codigo or producto is None:
            raise chat_dbisam.FuenteDBISAMNoDisponible(
                "Una línea de venta no coincide con un producto del catálogo."
            )

        costo_ext_raw, precio_lista_bs_raw, precio_lista_ext_raw = (
            precios_por_codigo.get(codigo, (None, None, None))
        )
        precio_final_bruto = _numero(
            detalle["FDI_PRECIOCONDESCUENTO"],
            "FDI_PRECIOCONDESCUENTO",
        )
        factor_referencia = _numero_opcional(
            operacion.get("FTI_FACTORREFERENCIA"),
            "FTI_FACTORREFERENCIA",
        )
        precio_final, precio_lista, precio_final_es_usd = _normalizar_precios_usd(
            precio_final_bruto,
            precio_lista_bs_raw,
            precio_lista_ext_raw,
            factor_referencia,
        )
        precio_sin_descuento_bruto = _numero_opcional(
            detalle.get("FDI_PRECIOSINDESCUENTO"),
            "FDI_PRECIOSINDESCUENTO",
        )
        precio_sin_descuento_historico = None
        if (
            precio_sin_descuento_bruto is not None
            and precio_sin_descuento_bruto > 0
        ):
            precio_sin_descuento_historico, _, _ = _normalizar_precios_usd(
                precio_sin_descuento_bruto,
                precio_lista_bs_raw,
                precio_lista_ext_raw,
                factor_referencia,
            )
        costo_historico = _numero_opcional(
            detalle.get("FDI_COSTOACTUALEXT"),
            "FDI_COSTOACTUALEXT",
        )
        if costo_historico is not None and costo_historico <= 0:
            costo_historico = None
        (
            porcentaje_descuento_historico,
            recargo_sobre_costo_historico,
        ) = porcentajes_historicos_venta(
            precio_sin_descuento_historico,
            precio_final,
            costo_historico,
        )
        costo_actual_ext = _numero_opcional(
            costo_ext_raw, "FIC_COSTOACTEXTRANJERO"
        )
        precio_unidad_bcv_dbisam = _numero_opcional(
            precio_lista_ext_raw, "FIC_P01PRECIOTOTALEXT"
        )
        if (
            precio_unidad_bcv_dbisam is not None
            and precio_unidad_bcv_dbisam <= 0
        ):
            precio_unidad_bcv_dbisam = None
        if costo_actual_ext is not None and costo_actual_ext <= 0:
            costo_actual_ext = None
        if precio_final <= 0:
            continue
        # Compara ambos precios normalizados a USD; P01 es actual, no histórico.
        descuento = (
            0.0
            if precio_lista is None
            else (precio_lista - precio_final) / precio_lista
        )
        resultado.append(
            {
                "fecha_venta": fecha_operacion,
                "documento": _texto(operacion["FTI_DOCUMENTO"]),
                "codigo": codigo,
                "nombre": producto["nombre"],
                "cantidad_vendida": cantidad,
                "cantidad_actual": producto["stock"],
                "precio_venta": precio_lista,
                "precio_final": precio_final,
                "precio_sin_descuento_historico": (
                    precio_sin_descuento_historico
                ),
                "costo_historico": costo_historico,
                "porcentaje_descuento_historico": (
                    porcentaje_descuento_historico
                ),
                "recargo_sobre_costo_historico": (
                    recargo_sobre_costo_historico
                ),
                "precio_final_bruto": precio_final_bruto,
                "precio_final_es_usd": precio_final_es_usd,
                "precio_unidad_bcv_dbisam": precio_unidad_bcv_dbisam,
                "precio_base": costo_actual_ext,
                "porcentaje_descuento": descuento,
            }
        )
    return resultado


def obtener_ventas_detalladas_fecha(fecha: date) -> list[dict[str, Any]]:
    """Devuelve las líneas vigentes de una fecha y mantiene compatibilidad."""
    return obtener_ventas_detalladas_periodo(fecha, fecha)


def _agrupar_operaciones_vigentes(
    operaciones: list[dict[str, Any]],
    detalles: list[dict[str, Any]],
    anuladas: set[tuple[int, int]],
    tipo_operacion: int,
    nombre_detalle: str,
) -> tuple[
    dict[tuple[int, int], dict[str, Any]],
    dict[tuple[int, int], date],
    dict[tuple[int, int], list[dict[str, Any]]],
]:
    """Valida y agrupa operaciones vigentes con líneas por tipo de operación."""
    operaciones_por_clave: dict[tuple[int, int], dict[str, Any]] = {}
    for fila in operaciones:
        if fila["FTI_TIPO"] != tipo_operacion:
            continue
        id_operacion = fila["FTI_AUTOINCREMENT"]
        if id_operacion is None:
            raise chat_dbisam.FuenteDBISAMNoDisponible(
                "SOperacionInv contiene una operación sin identificador."
            )
        clave = (int(id_operacion), tipo_operacion)
        if clave in operaciones_por_clave:
            raise chat_dbisam.FuenteDBISAMNoDisponible(
                "SOperacionInv contiene identificadores duplicados."
            )
        operaciones_por_clave[clave] = fila

    lineas_por_operacion: defaultdict[
        tuple[int, int], list[dict[str, Any]]
    ] = defaultdict(list)
    fechas_por_operacion: dict[tuple[int, int], date] = {}
    for fila in detalles:
        if (
            fila["FDI_TIPOOPERACION"] != tipo_operacion
            or fila["FDI_STATUS"] != ESTADO_VIGENTE
        ):
            continue
        id_operacion = fila["FDI_OPERACION_AUTOINCREMENT"]
        if id_operacion is None:
            raise chat_dbisam.FuenteDBISAMNoDisponible(
                f"{nombre_detalle} contiene una línea sin identificador."
            )
        clave = (int(id_operacion), tipo_operacion)
        if clave in anuladas:
            continue
        operacion = operaciones_por_clave.get(clave)
        if operacion is None:
            raise chat_dbisam.FuenteDBISAMNoDisponible(
                f"{nombre_detalle} contiene una línea sin cabecera coincidente."
            )
        if _texto(fila["FDI_DOCUMENTO"]) != _texto(operacion["FTI_DOCUMENTO"]):
            raise chat_dbisam.FuenteDBISAMNoDisponible(
                f"El documento de una línea de {nombre_detalle} "
                "no coincide con su cabecera."
            )
        if (
            operacion["FTI_STATUS"] != ESTADO_VIGENTE
            or operacion["FTI_VISIBLE"] is not True
        ):
            continue
        fecha_operacion = fila["FDI_FECHAOPERACION"]
        if (
            not isinstance(fecha_operacion, date)
            or fecha_operacion == FECHA_DBISAM_SIN_VALOR
        ):
            raise chat_dbisam.FuenteDBISAMNoDisponible(
                f"Una línea vigente de {nombre_detalle} no tiene fecha válida."
            )
        fecha_registrada = fechas_por_operacion.setdefault(
            clave, fecha_operacion
        )
        if fecha_registrada != fecha_operacion:
            raise chat_dbisam.FuenteDBISAMNoDisponible(
                f"Las líneas de una operación de {nombre_detalle} "
                "tienen fechas distintas."
            )
        lineas_por_operacion[clave].append(fila)
    return operaciones_por_clave, fechas_por_operacion, lineas_por_operacion


def obtener_resumen_ventas_avanzado(
    desde: date,
    hasta: date,
) -> dict[str, Any]:
    """Calcula extremos, ticket promedio, promedio diario y última venta."""
    validar_rango(desde, hasta)
    if _usar_postgres_ventas():
        from app.services import ventas_postgres

        return ventas_postgres.obtener_resumen_ventas_avanzado(desde, hasta)
    operaciones, detalles, anulaciones, _catalogo = _leer_fuentes()
    anuladas = {
        (int(fila["FTI_AUTOINCREMENT"]), TIPO_OPERACION_VENTA)
        for fila in anulaciones
        if fila["FTI_TIPO"] == TIPO_OPERACION_VENTA
        and fila["FTI_AUTOINCREMENT"] is not None
    }
    operaciones_por_clave, fechas_por_operacion, lineas_por_operacion = (
        _agrupar_operaciones_vigentes(
            operaciones,
            detalles,
            anuladas,
            TIPO_OPERACION_VENTA,
            "SDetalleVenta",
        )
    )
    ultima_fecha_copia = max(fechas_por_operacion.values(), default=None)
    ultima_venta_global: dict[str, Any] | None = None
    if ultima_fecha_copia is not None:
        clave_ultima = max(
            (
                clave
                for clave, fecha in fechas_por_operacion.items()
                if fecha == ultima_fecha_copia
            ),
            key=lambda clave: clave[0],
        )
        op_ultima = operaciones_por_clave[clave_ultima]
        ultima_venta_global = {
            "documento": _texto(op_ultima["FTI_DOCUMENTO"]),
            "fecha": ultima_fecha_copia,
            "total_neto": round(
                _numero(op_ultima["FTI_TOTALNETO"], "FTI_TOTALNETO"), 2
            ),
        }

    ventas_rango: list[dict[str, Any]] = []
    dias_con_ventas: set[date] = set()
    for clave in lineas_por_operacion:
        fecha_op = fechas_por_operacion[clave]
        if not desde <= fecha_op <= hasta:
            continue
        op = operaciones_por_clave[clave]
        total_neto = _numero(op["FTI_TOTALNETO"], "FTI_TOTALNETO")
        dias_con_ventas.add(fecha_op)
        ventas_rango.append(
            {
                "id": clave[0],
                "documento": _texto(op["FTI_DOCUMENTO"]),
                "fecha": fecha_op,
                "total_neto": round(total_neto, 2),
            }
        )

    total_periodo = round(sum(v["total_neto"] for v in ventas_rango), 2)
    cantidad_ventas = len(ventas_rango)
    dias_rango = (hasta - desde).days + 1
    venta_mas_alta = (
        max(ventas_rango, key=lambda v: (v["total_neto"], v["fecha"], v["id"]))
        if ventas_rango
        else None
    )
    venta_mas_baja = (
        min(ventas_rango, key=lambda v: (v["total_neto"], v["fecha"], v["id"]))
        if ventas_rango
        else None
    )
    return {
        "desde": desde,
        "hasta": hasta,
        "ventas_validas": cantidad_ventas,
        "total_neto": total_periodo,
        "ticket_promedio": round(
            total_periodo / cantidad_ventas if cantidad_ventas else 0.0, 2
        ),
        "promedio_diario_calendario": round(
            total_periodo / dias_rango if dias_rango else 0.0, 2
        ),
        "promedio_diario_activo": round(
            total_periodo / len(dias_con_ventas) if dias_con_ventas else 0.0, 2
        ),
        "dias_con_ventas": len(dias_con_ventas),
        "dias_rango": dias_rango,
        "venta_mas_alta": venta_mas_alta,
        "venta_mas_baja": venta_mas_baja,
        "ultima_venta": ultima_venta_global,
        "ultima_fecha_copia": ultima_fecha_copia,
    }


def obtener_stock_historico_productos(
    fecha_objetivo: date,
    codigos: tuple[str, ...],
) -> dict[str, dict[str, float]]:
    """Estima el stock de los códigos indicados al cierre de ``fecha_objetivo``."""
    from app.services import ventas_postgres

    return ventas_postgres.obtener_stock_historico_productos(fecha_objetivo, codigos)


def contar_facturas_filtradas(
    desde: date,
    hasta: date,
    codigos: tuple[str, ...],
) -> dict[str, Any]:
    """Cuenta facturas vigentes en el rango que incluyen alguno de los códigos."""
    validar_rango(desde, hasta)
    from app.services import ventas_postgres

    return ventas_postgres.contar_facturas_filtradas(desde, hasta, codigos)


def obtener_ultima_compra_producto(codigos: tuple[str, ...]) -> dict[str, Any]:
    """Consulta la última compra registrada para un conjunto de códigos en PostgreSQL."""
    from app.services import ventas_postgres

    return ventas_postgres.obtener_ultima_compra_producto(codigos)


def obtener_ultima_compra_proveedor(nombre_proveedor: str) -> dict[str, Any]:
    """Resuelve un proveedor y consulta su última compra en PostgreSQL."""
    from app.services import ventas_postgres

    return ventas_postgres.obtener_ultima_compra_proveedor(nombre_proveedor)


def obtener_proveedores_compra_periodo(
    desde: date,
    hasta: date,
    codigos: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Agrupa las compras vigentes del período por proveedor en PostgreSQL."""
    validar_rango(desde, hasta)
    from app.services import ventas_postgres

    return ventas_postgres.obtener_proveedores_compra_periodo(
        desde, hasta, codigos
    )


def obtener_compras_detalladas_periodo(
    desde: date,
    hasta: date,
    codigos: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Devuelve líneas y resumen por producto de las compras del período."""
    validar_rango(desde, hasta)
    from app.services import ventas_postgres

    return ventas_postgres.obtener_compras_detalladas_periodo(
        desde, hasta, codigos
    )


def obtener_estadisticas_compras(
    desde: date,
    hasta: date,
) -> dict[str, Any]:
    """Calcula totales y última compra desde SOperacionInv y SDetalleCompra."""
    validar_rango(desde, hasta)
    if _usar_postgres_ventas():
        from app.services import ventas_postgres

        return ventas_postgres.obtener_estadisticas_compras(desde, hasta)
    if not RUTA_DBISAM.is_dir():
        raise chat_dbisam.FuenteDBISAMNoDisponible(
            "No está montada la copia DBISAM para consultar compras."
        )
    try:
        operaciones = leer_tabla_dbisam(
            RUTA_DBISAM / "SOperacionInv.dat",
            (
                "FTI_AUTOINCREMENT",
                "FTI_DOCUMENTO",
                "FTI_TIPO",
                "FTI_STATUS",
                "FTI_VISIBLE",
                "FTI_TOTALNETO",
            ),
        )
        detalles = leer_tabla_dbisam(
            RUTA_DBISAM / "SDetalleCompra.dat",
            (
                "FDI_OPERACION_AUTOINCREMENT",
                "FDI_DOCUMENTO",
                "FDI_TIPOOPERACION",
                "FDI_STATUS",
                "FDI_CODIGO",
                "FDI_CANTIDAD",
                "FDI_FECHAOPERACION",
            ),
        )
    except (OSError, ValueError) as exc:
        raise chat_dbisam.FuenteDBISAMNoDisponible(
            "No se pudieron leer las tablas de compras de la copia DBISAM."
        ) from exc

    operaciones_por_clave, fechas_por_operacion, lineas_por_operacion = (
        _agrupar_operaciones_vigentes(
            operaciones,
            detalles,
            set(),
            TIPO_OPERACION_COMPRA,
            "SDetalleCompra",
        )
    )
    ultima_fecha_compra = max(fechas_por_operacion.values(), default=None)
    ultima_compra: dict[str, Any] | None = None
    if ultima_fecha_compra is not None:
        clave_ultima = max(
            (
                clave
                for clave, fecha in fechas_por_operacion.items()
                if fecha == ultima_fecha_compra
            ),
            key=lambda clave: clave[0],
        )
        op_ultima = operaciones_por_clave[clave_ultima]
        ultima_compra = {
            "documento": _texto(op_ultima["FTI_DOCUMENTO"]),
            "fecha": ultima_fecha_compra,
            "total_neto": round(
                _numero(op_ultima["FTI_TOTALNETO"], "FTI_TOTALNETO"), 2
            ),
        }

    total_neto = 0.0
    unidades = 0.0
    compras_validas = 0
    for clave, lineas in lineas_por_operacion.items():
        fecha_op = fechas_por_operacion[clave]
        if not desde <= fecha_op <= hasta:
            continue
        compras_validas += 1
        total_neto += _numero(
            operaciones_por_clave[clave]["FTI_TOTALNETO"], "FTI_TOTALNETO"
        )
        for fila in lineas:
            unidades += _numero(fila["FDI_CANTIDAD"], "FDI_CANTIDAD")

    return {
        "desde": desde,
        "hasta": hasta,
        "compras_validas": compras_validas,
        "total_neto": round(total_neto, 2),
        "unidades": round(unidades, 2),
        "ultima_compra": ultima_compra,
        "ultima_fecha_compra": ultima_fecha_compra,
    }
