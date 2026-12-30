"""Consultas de inventario y ventas sobre una copia DBISAM de solo lectura."""

from __future__ import annotations

import logging
import math
import re
from calendar import monthrange
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import psycopg2

from app.config import get_settings
from app.services import auditoria_cambiaria, chat_analisis_ventas
from app.services.chat_intents import (
    DeteccionIntent,
    buscar_productos_confiables,
    detectar,
    es_consulta_sin_ventas,
    extraer_terminos_producto,
    normalizar,
    productos_por_categoria,
    productos_por_descripcion,
)
from app.services.dbisam_snapshot import (
    leer_tabla_dbisam,
    obtener_metadatos as obtener_metadatos_snapshot,
    obtener_snapshot_actual,
    tabla_disponible as tabla_disponible_snapshot,
)

RUTA_DBISAM = get_settings().dbisam_data_path
logger = logging.getLogger(__name__)
ETIQUETA_FUENTE = "Espejo PostgreSQL · datos sincronizados desde A2"
ZONA_HORARIA_VENTAS = ZoneInfo("America/Caracas")
MAX_DIAS_CONSULTA_CHAT = 365
MAX_HORAS_ANTIGUEDAD_COPIA = 24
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
        "producto_segundo_mas_vendido",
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
INTENT_TASAS_ADMINISTRATIVAS = "tasas_administrativas"
INTENT_RECARGO_ADMINISTRATIVO = "recargo_sobre_costo_administrativo"
INTENT_DESCUENTO_ADMINISTRATIVO = "descuento_ventas_administrativo"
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
    if get_settings().fuente_catalogo == "postgres":
        from app.services import catalogo_postgres

        return catalogo_postgres.obtener_datos_chat()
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
    precios_disponibles = _enriquecer_precios_y_tasa(catalogo_por_codigo)
    tasa_paralelo = _leer_tasa_paralelo_opcional()
    (
        proveedores,
        proveedores_por_producto,
        proveedores_disponibles,
    ) = _leer_proveedores_dbisam_opcional()
    fecha_archivo_copia = _leer_fecha_archivo_copia()
    ultima_fecha_venta, ultima_fecha_venta_disponible = (
        _leer_ultima_fecha_venta_opcional()
    )
    categorias = sorted(
        {
            producto["categoria"]
            for producto in productos
            if producto.get("categoria")
        },
        key=str.casefold,
    )
    productos_con_existencia = [
        producto for producto in productos if producto["stock"] is not None
    ]
    return {
        "productos": productos,
        "categorias": categorias,
        "tasa_paralelo": tasa_paralelo,
        "precios_disponibles": precios_disponibles,
        "proveedores": proveedores,
        "proveedores_por_producto": proveedores_por_producto,
        "proveedores_disponibles": proveedores_disponibles,
        "fecha_archivo_copia": fecha_archivo_copia,
        "ultima_fecha_venta": ultima_fecha_venta,
        "ultima_fecha_venta_disponible": ultima_fecha_venta_disponible,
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


def _leer_tasa_paralelo_opcional() -> float | None:
    ruta_moneda = RUTA_DBISAM / "Smoneda.dat"
    if not tabla_disponible_snapshot(ruta_moneda):
        return None
    try:
        return float(auditoria_cambiaria.obtener_tasa_paralelo(RUTA_DBISAM))
    except (auditoria_cambiaria.TasaCambioNoDisponible, OSError, ValueError) as exc:
        logger.warning("No se pudo consultar la tasa de referencia: %s", exc)
        return None


def _enriquecer_precios_y_tasa(
    catalogo_por_codigo: dict[str, dict[str, Any]],
) -> bool:
    ruta_precios = RUTA_DBISAM / "a2InvCostosPrecios.dat"
    if not tabla_disponible_snapshot(ruta_precios):
        return False
    try:
        filas = leer_tabla_dbisam(
            ruta_precios,
            (
                "FIC_CODEITEM",
                "FIC_P01PRECIOSINIMPUESTO",
                "FIC_P01IPRECIOTOTAL",
                "FIC_P01PRECIOTOTALEXT",
                "FIC_IMP01ACTIVO",
                "FIC_IMP01EXENTO",
                "FIC_IMP01MONTO",
            ),
        )
    except (OSError, ValueError) as exc:
        logger.warning("No se pudo leer la lista de precios P01: %s", exc)
        return False
    for fila in filas:
        codigo = _texto(fila["FIC_CODEITEM"])
        producto = catalogo_por_codigo.get(codigo)
        if producto is None:
            continue
        precio_usd = fila.get("FIC_P01PRECIOTOTALEXT")
        precio_bs = fila.get("FIC_P01PRECIOSINIMPUESTO")
        precio_bs_iva = fila.get("FIC_P01IPRECIOTOTAL")
        exento = bool(fila.get("FIC_IMP01EXENTO"))
        iva_monto = fila.get("FIC_IMP01MONTO")
        iva_pct = (
            0.0
            if exento
            else (
                float(iva_monto)
                if isinstance(iva_monto, (int, float))
                and math.isfinite(float(iva_monto))
                and float(iva_monto) > 0
                else 16.0
            )
        )
        producto["precio_usd"] = (
            float(precio_usd)
            if isinstance(precio_usd, (int, float))
            and math.isfinite(float(precio_usd))
            and float(precio_usd) > 0
            else None
        )
        producto["precio_bs"] = (
            float(precio_bs)
            if isinstance(precio_bs, (int, float))
            and math.isfinite(float(precio_bs))
            and float(precio_bs) > 0
            else None
        )
        producto["precio_bs_con_iva"] = (
            float(precio_bs_iva)
            if isinstance(precio_bs_iva, (int, float))
            and math.isfinite(float(precio_bs_iva))
            and float(precio_bs_iva) > 0
            else None
        )
        producto["exento_iva"] = exento
        producto["iva_porcentaje"] = iva_pct
    return True


def _leer_proveedores_dbisam_opcional() -> tuple[
    dict[str, dict[str, str]], dict[str, list[str]], bool
]:
    ruta_prov = RUTA_DBISAM / "Sproveedor.dat"
    ruta_rel = RUTA_DBISAM / "Sprovinvent.dat"
    if not (
        tabla_disponible_snapshot(ruta_prov)
        and tabla_disponible_snapshot(ruta_rel)
    ):
        return {}, {}, False
    try:
        filas_prov = leer_tabla_dbisam(
            ruta_prov,
            (
                "FP_CODIGO",
                "FP_DESCRIPCION",
                "FP_TELEFONO",
                "FP_EMAIL",
                "FP_CONTACTO",
                "FP_RIF",
            ),
        )
        filas_rel = leer_tabla_dbisam(
            ruta_rel,
            ("FTP_CODEPRODUCTO", "FTP_CODPROVEEDOR"),
        )
    except (OSError, ValueError) as exc:
        logger.warning("No se pudieron leer los proveedores DBISAM: %s", exc)
        return {}, {}, False
    proveedores: dict[str, dict[str, str]] = {}
    for fila in filas_prov:
        codigo = _texto(fila["FP_CODIGO"])
        if not codigo:
            continue
        proveedores[codigo] = {
            "codigo": codigo,
            "nombre": _texto(fila["FP_DESCRIPCION"]) or codigo,
            "telefono": _texto(fila["FP_TELEFONO"]),
            "correo": _texto(fila["FP_EMAIL"]),
            "contacto": _texto(fila["FP_CONTACTO"]),
            "rif": _texto(fila["FP_RIF"]),
        }
    por_producto: dict[str, list[str]] = {}
    for fila in filas_rel:
        cod_prod = _texto(fila["FTP_CODEPRODUCTO"]).casefold()
        cod_prov = _texto(fila["FTP_CODPROVEEDOR"])
        if not cod_prod or not cod_prov or cod_prov not in proveedores:
            continue
        lista = por_producto.setdefault(cod_prod, [])
        if cod_prov not in lista:
            lista.append(cod_prov)
    return proveedores, por_producto, True


def _leer_fecha_archivo_copia() -> datetime | None:
    nombres = (
        "SDetalleVenta.dat",
        "SinvDep.dat",
        "Sinventario.dat",
        "a2InvCostosPrecios.dat",
    )
    snapshot = obtener_snapshot_actual()
    if snapshot is None:
        return None
    marcas = [
        snapshot.marcas_archivos[nombre][3] / 1_000_000_000
        for nombre in nombres
        if nombre in snapshot.marcas_archivos
        and snapshot.marcas_archivos[nombre] is not None
    ]
    if not marcas:
        return None
    return datetime.fromtimestamp(min(marcas), tz=ZONA_HORARIA_VENTAS)


def _leer_ultima_fecha_venta_opcional() -> tuple[date | None, bool]:
    ruta_detalles = RUTA_DBISAM / "SDetalleVenta.dat"
    if not tabla_disponible_snapshot(ruta_detalles):
        return None, False
    try:
        filas = leer_tabla_dbisam(
            ruta_detalles,
            ("FDI_TIPOOPERACION", "FDI_STATUS", "FDI_FECHAOPERACION"),
        )
    except (OSError, ValueError) as exc:
        logger.warning("No se pudo leer la fecha de última venta: %s", exc)
        return None, False
    fechas = [
        fila["FDI_FECHAOPERACION"]
        for fila in filas
        if fila["FDI_TIPOOPERACION"] == 11
        and fila["FDI_STATUS"] == 1
        and isinstance(fila["FDI_FECHAOPERACION"], date)
        and fila["FDI_FECHAOPERACION"] != date(1899, 12, 30)
    ]
    return max(fechas, default=None), True


@lru_cache(maxsize=1)
def _cargar_datos_cache(_capturado_en: datetime) -> dict[str, Any]:
    return _leer_datos()


def _cargar_datos() -> dict[str, Any]:
    if get_settings().fuente_catalogo == "postgres":
        from app.services import catalogo_postgres

        return catalogo_postgres.obtener_datos_chat()
    snapshot = obtener_snapshot_actual()
    if snapshot is None:
        raise FuenteDBISAMNoDisponible(
            "La copia DBISAM todavía no tiene una captura validada."
        )
    return _cargar_datos_cache(snapshot.capturado_en)


_cargar_datos.cache_clear = _cargar_datos_cache.cache_clear


def _obtener_metadatos() -> dict[str, Any]:
    if get_settings().fuente_catalogo == "postgres":
        from app.services import catalogo_postgres

        return catalogo_postgres.obtener_metadatos()
    return obtener_metadatos_snapshot()


def obtener_catalogo_actual() -> dict[str, Any]:
    """Lee el catálogo y las existencias actuales de la copia DBISAM."""
    if get_settings().fuente_catalogo == "postgres":
        from app.services import catalogo_postgres

        return catalogo_postgres.obtener_datos_chat()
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

    metadatos_snapshot = _obtener_metadatos()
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
        "fecha_actualizacion": metadatos_snapshot["fecha_actualizacion"],
        "estado_snapshot": metadatos_snapshot["estado"],
        "antiguedad_snapshot_segundos": metadatos_snapshot[
            "antiguedad_segundos"
        ],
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
    rango_dias_mes = re.search(
        r"\b(?:desde\s+(?:el\s+)?)?(\d{1,2})\s*-\s*"
        r"(\d{1,2})/(\d{1,2})/(\d{4})\b",
        pregunta,
        re.IGNORECASE,
    )
    if rango_dias_mes is not None:
        try:
            anio, mes = int(rango_dias_mes.group(4)), int(
                rango_dias_mes.group(3)
            )
            inicio = date(anio, mes, int(rango_dias_mes.group(1)))
            fin = date(anio, mes, int(rango_dias_mes.group(2)))
        except ValueError as exc:
            raise ConsultaPeriodoInvalida(
                "El rango indicado contiene una fecha no válida."
            ) from exc
        return inicio, fin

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

    consulta = re.sub(
        r"\bdicienbre\b",
        "diciembre",
        normalizar(pregunta),
    )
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
    consulta = normalizar(pregunta)
    coincidencia = re.search(
        r"\b(?:ultimos?|en(?:\s+los)?|durante(?:\s+los)?)\s+"
        r"(\d+|uno|una|dos|tres|cuatro|cinco|seis|"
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
    if not 1 <= cantidad <= MAX_DIAS_CONSULTA_CHAT:
        raise ConsultaPeriodoInvalida(
            f"Las consultas por días admiten entre 1 y {MAX_DIAS_CONSULTA_CHAT} días; "
            "para rangos mayores use meses o años (por ejemplo, «últimos 18 meses»)."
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
    if normalizar(pregunta) == normalizar(PREGUNTA_ADMINISTRATIVA):
        return True
    consulta = normalizar(pregunta)

    def coincide(*patrones: str) -> bool:
        return any(re.search(patron, consulta) for patron in patrones)

    if chat_analisis_ventas.detectar_consulta(pregunta) is not None:
        return True
    if coincide(r"\b(recarg\w*|descuent\w*)\b"):
        return True
    if _es_consulta_tasas(consulta) or re.search(
        r"\b(monto del sistema|monto sistema|venta en bs|"
        r"venta en efectivo usd)\b",
        consulta,
    ):
        return True
    if coincide(r"\b(stock|existencias?|inventario)\b"):
        return False
    if es_consulta_sin_ventas(pregunta):
        return False
    if coincide(r"\b(mas|menos|top|ranking)\b"):
        return False
    pide_detalle = coincide(
        r"\b(lista|listado|dame|muestrame|exporta|descarga|detalle)\b",
        r"\b(que|cuales)\b.*\b(productos?|articulos?)\b.*"
        r"\b(vend\w*|ventas?)\b",
    )
    return pide_detalle and coincide(
        r"\b(productos?|articulos?|lineas?)\b",
    ) and coincide(r"\b(vend\w*|ventas?|factur\w*)\b")


def _es_pregunta_ventas_ayer_predeterminada(pregunta: str) -> bool:
    return normalizar(pregunta) == normalizar(PREGUNTA_ADMINISTRATIVA)


def intencion_exportacion_excel(pregunta: str) -> str | None:
    if es_pregunta_administrativa(pregunta):
        return (
            INTENT_EXPORTACION_ADMIN_VENTAS_AYER
            if _es_pregunta_ventas_ayer_predeterminada(pregunta)
            else INTENT_EXPORTACION_ADMIN_VENTAS_PERIODO
        )
    datos = _cargar_datos()
    productos = datos["productos"]
    deteccion = detectar(pregunta, productos)
    if deteccion is None:
        return None
    if deteccion.clave in INTENTS_EXPORTACION_RESPUESTA:
        if (
            deteccion.clave
            in {
                "precio_producto",
                "producto_mas_caro",
                "producto_mas_barato",
                "productos_rango_precio",
            }
            and datos.get("precios_disponibles") is False
        ):
            return None
        if deteccion.clave in {
            "consultar_producto",
            "consulta_multiple_producto",
            "precio_producto",
            "stock_producto_fecha",
        } and not (deteccion.producto or deteccion.productos):
            return None
        if deteccion.clave == "proveedor_producto" and not (
            deteccion.producto
            or deteccion.productos
            or deteccion.filtro_producto
        ):
            return None
        if deteccion.clave == "ultima_compra_proveedor" and not (
            deteccion.proveedor_buscado
        ):
            return None
        if deteccion.clave == "proveedor_compra_periodo" and (
            deteccion.filtro_producto and not deteccion.productos
        ):
            return None
        if deteccion.clave in _INTENTS_EXPORTACION_PERIODO:
            try:
                obtener_rango_periodo_ventas(deteccion, pregunta)
            except ConsultaPeriodoInvalida:
                return None
        return deteccion.clave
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
    rango_relativo = re.search(
        r"\b(?:entre|desde|de)\s+(?:el\s+)?"
        r"(anteayer|ayer|hoy)\s+(?:y|hasta|a)\s+(?:el\s+)?"
        r"(anteayer|ayer|hoy)\b",
        consulta,
    )
    if rango_relativo is not None:
        dias_relativos = {"hoy": 0, "ayer": 1, "anteayer": 2}
        desde = hoy - timedelta(days=dias_relativos[rango_relativo.group(1)])
        hasta = hoy - timedelta(days=dias_relativos[rango_relativo.group(2)])
        if desde > hasta:
            raise ConsultaPeriodoInvalida(
                "La fecha inicial no puede ser posterior a la fecha final."
            )
        from app.services import estadisticas_ventas

        try:
            estadisticas_ventas.validar_rango(desde, hasta)
        except ValueError as exc:
            raise ConsultaPeriodoInvalida(str(exc)) from exc
        return (
            desde,
            hasta,
            f"entre {rango_relativo.group(1)} y {rango_relativo.group(2)}",
        )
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
            periodo = (
                f"el período del {desde.isoformat()} al {hasta.isoformat()}"
            )
        return desde, hasta, periodo
    if re.search(r"\b(anoche|ayer por la noche)\b", consulta):
        fecha = hoy - timedelta(days=1)
        return fecha, fecha, "anoche (ayer)"
    if re.search(r"\b(esta manana|hoy en la manana)\b", consulta):
        return hoy, hoy, "hoy"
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
    if re.search(r"\b(?:el\s+)?ultimo ano\b", consulta):
        desde = _restar_anios(hoy, 1)
        return desde, hoy, "el último año (12 meses hasta hoy)"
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
    if re.search(r"\b(?:el\s+)?ultimo\s+mes\b", consulta):
        desde = _restar_meses(hoy, 1)
        return desde, hoy, "el último mes"
    meses = "|".join(_MESES)
    if re.search(
        rf"\b(este mes|mes actual|mensual)\b|\bdel mes\b(?!\s+de\s+(?:{meses}))"
        rf"|\ben el mes\b(?!\s+de\s+(?:{meses}))",
        consulta,
    ):
        return hoy.replace(day=1), hoy, "este mes"
    if re.search(r"\b(ultimo|ultima)\s+trimestre\b", consulta) or re.search(
        r"\btrimestre\s+(pasado|anterior|previo)\b", consulta
    ) or re.search(r"\b(pasado|anterior|previo)\s+trimestre\b", consulta):
        trimestre_actual = (hoy.month - 1) // 3
        if trimestre_actual == 0:
            desde = date(hoy.year - 1, 10, 1)
            hasta = date(hoy.year - 1, 12, 31)
        else:
            mes_inicio = (trimestre_actual - 1) * 3 + 1
            mes_fin = mes_inicio + 2
            desde = date(hoy.year, mes_inicio, 1)
            hasta = date(hoy.year, mes_fin, monthrange(hoy.year, mes_fin)[1])
        etiqueta = (
            "el trimestre pasado"
            if re.search(r"\btrimestre\s+(pasado|anterior|previo)\b", consulta)
            or re.search(r"\b(pasado|anterior|previo)\s+trimestre\b", consulta)
            else "el último trimestre"
        )
        return desde, hasta, etiqueta
    if re.search(r"\b(este|actual)\s+trimestre\b|\btrimestre\s+actual\b", consulta):
        mes_inicio = ((hoy.month - 1) // 3) * 3 + 1
        return date(hoy.year, mes_inicio, 1), hoy, "este trimestre"
    if re.search(r"\b(ultimo|ultima|pasado|anterior)\s+semestre\b|\bsemestre\s+(pasado|anterior)\b", consulta):
        etiqueta = (
            "el semestre pasado"
            if re.search(r"\bsemestre\s+(pasado|anterior)\b", consulta)
            else "el último semestre"
        )
        if hoy.month <= 6:
            return date(hoy.year - 1, 7, 1), date(hoy.year - 1, 12, 31), etiqueta
        return date(hoy.year, 1, 1), date(hoy.year, 6, 30), etiqueta
    if re.search(r"\b(este|actual)\s+semestre\b|\bsemestre\s+actual\b", consulta):
        mes_inicio = 1 if hoy.month <= 6 else 7
        return date(hoy.year, mes_inicio, 1), hoy, "este semestre"
    if re.search(r"\bultimos?\s+\d+\s+meses?\b", consulta) or re.search(
        r"\bultimos?\s+(?:uno|una|dos|tres|cuatro|cinco|seis|siete|"
        r"ocho|nueve|diez|quince|veinte|treinta|sesenta|noventa)"
        r"\s+meses?\b",
        consulta,
    ):
        cantidad = _limite_meses(pregunta)
        desde = _restar_meses(hoy, cantidad)
        return desde, hoy, f"los últimos {cantidad} meses"
    hace_dias = re.search(
        r"\bhace\s+(\d+|uno|una|dos|tres|cuatro|cinco|seis|siete|ocho|"
        r"nueve|diez|quince|veinte|treinta)\s+dias?\b",
        consulta,
    )
    if hace_dias is not None:
        texto = hace_dias.group(1)
        cantidad = int(texto) if texto.isdigit() else _NUMEROS_DIAS[texto]
        if not 1 <= cantidad <= MAX_DIAS_CONSULTA_CHAT:
            raise ConsultaPeriodoInvalida(
                f"Solo puedo consultar hasta {MAX_DIAS_CONSULTA_CHAT} días "
                "hacia atrás."
            )
        fecha = hoy - timedelta(days=cantidad)
        return fecha, fecha, f"el {fecha.isoformat()} (hace {cantidad} días)"

    if re.search(r"\bultimos?\b", consulta) or re.search(
        r"\b(?:en(?:\s+los)?|durante(?:\s+los)?)\s+\d+\s+dias?\b",
        consulta,
    ):
        cantidad = _limite_dias(pregunta)
        desde = hoy - timedelta(days=cantidad - 1)
        return desde, hoy, f"los últimos {cantidad} días"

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
    if _es_pregunta_ventas_ayer_predeterminada(pregunta):
        fecha_ayer = _fecha_actual_ventas() - timedelta(days=1)
        return fecha_ayer, fecha_ayer, "ayer"

    deteccion = (
        DeteccionIntent("ventas_periodo")
        if chat_analisis_ventas.es_consulta_utilidad_cero(pregunta)
        else detectar(pregunta, _cargar_datos()["productos"])
    )
    if deteccion is None or deteccion.clave not in {
        "productos_vendidos_periodo",
        "ventas_periodo",
        "ventas_hoy",
        "ventas_mes",
        "transacciones_periodo",
        "transacciones_hoy",
        "transacciones_mes",
    }:
        return None
    consulta = normalizar(pregunta)
    if not re.search(
        r"\b(hoy|ayer|anteayer|manana|semana|mes|ultimos?|dias?|"
        r"anterior|previo|pasado|pasada|actual|trimestre|semestre|"
        r"ano|anos|enero|febrero|marzo|abril|mayo|junio|julio|agosto|"
        r"septiembre|octubre|noviembre|diciembre|desde|hasta|entre|hace)\b|"
        r"\b\d{1,2}\s+\d{1,2}\s+(?:\d{2}|\d{4})\b|"
        r"\b\d{4}\s+\d{1,2}\s+\d{1,2}\b|"
        r"\b(?:19|20)\d{2}\b",
        consulta,
    ):
        return None
    return obtener_rango_periodo_ventas(deteccion, pregunta)


def obtener_analisis_ventas_administrativo(
    pregunta: str,
) -> chat_analisis_ventas.ResultadoPorcentajeVentas | None:
    consulta = chat_analisis_ventas.detectar_consulta(pregunta)
    if consulta is None:
        return None
    if consulta.error is not None:
        raise ValueError(consulta.error)
    desde, hasta, periodo = obtener_rango_periodo_ventas(
        DeteccionIntent("ventas_periodo"),
        pregunta,
    )
    from app.services import estadisticas_ventas

    lineas = estadisticas_ventas.obtener_ventas_detalladas_periodo(
        desde, hasta
    )
    return chat_analisis_ventas.analizar_lineas(
        consulta,
        lineas,
        desde,
        hasta,
        periodo,
    )


def _formatear_porcentaje_ventas_administrativas(
    porcentaje: float | None,
) -> str:
    if porcentaje is None:
        return "no calculable"
    return f"{porcentaje:+.2f} %".replace(".", ",")


def describir_criterio_porcentaje_ventas(
    consulta: chat_analisis_ventas.ConsultaPorcentajeVentas,
) -> str:
    if consulta.operador == "negativo":
        return "negativos (< 0 %)"
    if consulta.operador == "positivo":
        return "positivos (> 0 %)"
    if consulta.operador == "cero":
        return "iguales a cero"
    if consulta.operador == "entre":
        minimo = consulta.valor or 0
        maximo = consulta.valor_maximo or 0
        return (
            f"entre {minimo:g} % y {maximo:g} %"
        ).replace(".", ",")
    etiquetas = {
        "mayor": "mayor que",
        "mayor_igual": "mayor o igual que",
        "menor": "menor que",
        "menor_igual": "menor o igual que",
        "igual": "igual a",
    }
    if consulta.operador is not None and consulta.valor is not None:
        numero = f"{consulta.valor:g}".replace(".", ",")
        return f"{etiquetas[consulta.operador]} {numero} %"
    return "todos los valores calculables"


def _responder_analisis_ventas_administrativo(
    resultado: chat_analisis_ventas.ResultadoPorcentajeVentas,
) -> dict[str, Any]:
    consulta = resultado.consulta
    es_recargo = consulta.metrica == "recargo_sobre_costo"
    metrica = (
        "recargo sobre costo"
        if es_recargo
        else "descuento histórico"
    )
    definicion = (
        "((precio sin descuento - costo capturado en la venta) / costo "
        "capturado en la venta) × 100"
        if es_recargo
        else "((precio sin descuento - precio final de venta) / precio sin "
        "descuento) × 100"
    )
    fecha_texto = (
        resultado.desde.isoformat()
        if resultado.desde == resultado.hasta
        else (
            f"{resultado.desde.isoformat()} a "
            f"{resultado.hasta.isoformat()}"
        )
    )
    intencion = (
        INTENT_RECARGO_ADMINISTRATIVO
        if es_recargo
        else INTENT_DESCUENTO_ADMINISTRATIVO
    )
    respuesta = (
        f"Análisis de {metrica} para {fecha_texto} ({resultado.periodo}). "
        f"Fórmula: {definicion}. "
        f"Hay {resultado.cantidad_calculable} líneas calculables y "
        f"{resultado.cantidad_no_calculable} no calculables por falta de una "
        "base positiva. Distribución: "
        f"{resultado.negativos} negativas, {resultado.ceros} en cero y "
        f"{resultado.positivos} positivas; promedio "
        f"{_formatear_porcentaje_ventas_administrativas(resultado.promedio)}. "
        f"Filtro: {describir_criterio_porcentaje_ventas(consulta)}."
    )
    if resultado.lineas:
        respuesta += (
            f" Coinciden {len(resultado.lineas)} líneas; "
            "el Excel contiene el detalle completo."
        )
        ejemplos = []
        for linea in resultado.lineas[:10]:
            porcentaje = chat_analisis_ventas.porcentaje_linea(
                linea, consulta.metrica
            )
            fecha = linea["fecha_venta"].isoformat()
            ejemplos.append(
                f"{fecha}: {linea['nombre']} ({linea['codigo']}), "
                f"{_formatear_porcentaje_ventas_administrativas(porcentaje)}"
            )
        respuesta += " Primeras líneas: " + "; ".join(ejemplos) + "."
    else:
        respuesta += " No se encontraron líneas que cumplan el filtro."
    return {
        "intencion": intencion,
        "respuesta": respuesta,
        "fuente": ETIQUETA_FUENTE,
        "estadisticas_disponibles": False,
        "exportacion_disponible": bool(resultado.lineas),
    }


def respuesta_modo_administrativo_requerido() -> dict[str, Any]:
    return {
        "intencion": "administrativo_requiere_modo",
        "respuesta": (
            "Esta consulta pertenece al Modo Administrativo. Actívalo para "
            "consultar ventas detalladas, descuentos, recargos sobre costo y "
            "auditorías. El modo estándar conserva las consultas de inventario "
            "y los conteos o rankings operativos de productos vendidos."
        ),
        "fuente": ETIQUETA_FUENTE,
        "estadisticas_disponibles": False,
        "exportacion_disponible": False,
    }


def _es_consulta_tasas(consulta: str) -> bool:
    if not re.search(
        r"\b(tasas?|bcv|paralelo|brecha cambiaria|tipo de cambio|cotizacion)\b",
        consulta,
    ):
        return False
    return re.search(r"\bmonto\b", consulta) is None


def _responder_tasas_actuales() -> str:
    tasa_bcv = auditoria_cambiaria.obtener_tasa_bcv()
    tasa_paralelo = auditoria_cambiaria.obtener_tasa_paralelo(RUTA_DBISAM)
    diferencia = (tasa_paralelo - tasa_bcv) / tasa_bcv * 100
    return (
        "Tasas vigentes: "
        f"BCV {auditoria_cambiaria._formato_es(tasa_bcv, 4)} Bs/USD · "
        f"Paralelo {auditoria_cambiaria._formato_es(tasa_paralelo, 2)} Bs/USD. "
        "Diferencia Paralelo vs BCV: "
        f"{auditoria_cambiaria._formato_es(diferencia, 2)} %. "
        "Para auditar una venta concreta, indica el monto del sistema en USD "
        "y la forma de pago (Bs o efectivo USD)."
    )


def _respuesta_fuera_de_periodo(consulta: str) -> str:
    if re.search(
        r"\b(producto|articulo)\s+(mas|menos)\s+vendid[oa]s?\b", consulta
    ):
        return (
            "El Modo Administrativo exporta el detalle de ventas por "
            "período; los rankings de productos se consultan en el modo "
            "estándar. Desactiva el Modo Administrativo o indica un período "
            "(ayer, este mes, noviembre 2026) si quieres el detalle exportado."
        )
    if re.search(
        r"\b(stock|existencias?|inventario|proveedor(?:es)?|precio(?:s)?|"
        r"agotad\w*|categoria(?:s)?|marca(?:s)?|unidades)\b",
        consulta,
    ):
        return (
            "El Modo Administrativo responde con exportación de ventas por "
            "período y auditoría cambiaria. Para consultas de inventario, "
            "precios, stock o proveedores, desactiva el Modo Administrativo. "
            "Si quieres ventas, indica un período: una fecha (30/11/2026), "
            "un mes (noviembre 2026), «ayer», «este mes», «año pasado» o "
            "«últimos 3 meses»."
        )
    return (
        "No indicaste un período para las ventas. En Modo Administrativo "
        "puedo exportar el detalle por fecha, mes o año. Prueba con una "
        "fecha como 30/11/2026, un mes como noviembre 2026, «ayer», "
        "«este mes», «año pasado», «últimos 3 meses» o «últimos 3 años»."
    )


def _resumir_productos_ventas_administrativa(
    lineas: list[dict[str, Any]],
) -> str:
    productos_por_codigo: dict[str, dict[str, Any]] = {}
    for linea in lineas:
        codigo = " ".join(_texto(linea["codigo"]).split())
        nombre = " ".join(_texto(linea["nombre"]).split())
        if not codigo or not nombre:
            raise FuenteDBISAMNoDisponible(
                "Una línea de venta no incluye el código y nombre del producto."
            )
        try:
            cantidad = float(linea["cantidad_vendida"])
        except (TypeError, ValueError) as exc:
            raise FuenteDBISAMNoDisponible(
                "Una línea de venta contiene una cantidad inválida."
            ) from exc
        if not math.isfinite(cantidad) or cantidad <= 0:
            raise FuenteDBISAMNoDisponible(
                "Una línea de venta contiene una cantidad no positiva."
            )
        clave = codigo.casefold()
        producto = productos_por_codigo.setdefault(
            clave,
            {"codigo": codigo, "nombre": nombre, "unidades": 0.0},
        )
        producto["unidades"] += cantidad

    cantidad_productos = len(productos_por_codigo)
    etiqueta_producto = (
        "producto distinto"
        if cantidad_productos == 1
        else "productos distintos"
    )
    unidades_totales = sum(
        producto["unidades"] for producto in productos_por_codigo.values()
    )
    etiqueta_unidades = (
        "unidad vendida" if unidades_totales == 1 else "unidades vendidas"
    )
    return (
        f"Se registraron {cantidad_productos} {etiqueta_producto} y "
        f"{_cantidad(unidades_totales)} {etiqueta_unidades} en total."
    )


def responder_ventas_administrativas(pregunta: str) -> dict[str, Any]:
    consulta = normalizar(pregunta)
    if _es_consulta_tasas(consulta):
        return {
            "intencion": INTENT_TASAS_ADMINISTRATIVAS,
            "respuesta": _responder_tasas_actuales(),
            "fuente": f"{ETIQUETA_FUENTE}; tasa BCV oficial de DolarAPI",
            "estadisticas_disponibles": False,
            "exportacion_disponible": False,
        }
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

    consulta_porcentaje = chat_analisis_ventas.detectar_consulta(pregunta)
    if consulta_porcentaje is not None and consulta_porcentaje.error is not None:
        return {
            "intencion": "analisis_porcentaje_administrativo_invalido",
            "respuesta": consulta_porcentaje.error,
            "fuente": ETIQUETA_FUENTE,
            "estadisticas_disponibles": False,
            "exportacion_disponible": False,
        }
    if (
        consulta_porcentaje is not None
        and not chat_analisis_ventas.es_consulta_utilidad_cero(pregunta)
    ):
        try:
            resultado_porcentaje = obtener_analisis_ventas_administrativo(
                pregunta
            )
        except ConsultaPeriodoInvalida as exc:
            return {
                "intencion": "ventas_periodo_administrativa_invalido",
                "respuesta": str(exc),
                "fuente": ETIQUETA_FUENTE,
                "estadisticas_disponibles": False,
                "exportacion_disponible": False,
            }
        if resultado_porcentaje is not None:
            return _responder_analisis_ventas_administrativo(
                resultado_porcentaje
            )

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
        respuesta = _respuesta_fuera_de_periodo(consulta)
        respuesta = _anexar_preguntas_cercanas(
            respuesta,
            pregunta,
            incluir_administrativa=True,
        )
        return {
            "intencion": "ventas_periodo_administrativa_no_reconocido",
            "respuesta": respuesta,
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
        if _es_pregunta_ventas_ayer_predeterminada(pregunta)
        else INTENT_EXPORTACION_ADMIN_VENTAS_PERIODO
    )
    if lineas:
        resumen = _resumir_productos_ventas_administrativa(lineas)
        respuesta = (
            f"¡Claro! Revisé las ventas correspondientes a {periodo} "
            f"({fecha_texto}). {resumen} Si deseas consultar o guardar la "
            "lista completa, descarga el Excel con el botón "
            "«Descargar Excel»."
        )
    else:
        respuesta = (
            f"No se encontraron ventas vigentes en {fecha_texto} ({periodo})."
        )
    return {
        "intencion": intencion,
        "respuesta": respuesta,
        "fuente": ETIQUETA_FUENTE,
        "estadisticas_disponibles": False,
        "exportacion_disponible": bool(lineas),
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


def _nota_corte_datos(
    datos_catalogo: dict[str, Any],
    *,
    hasta: date | None = None,
    ventas_validas: int | None = None,
) -> str:
    fecha_archivo = datos_catalogo.get("fecha_archivo_copia")
    ultima_venta = datos_catalogo.get("ultima_fecha_venta")
    if fecha_archivo is None and ultima_venta is None:
        return "\nCorte de la copia DBISAM: no fue posible determinarlo."

    if fecha_archivo is not None and fecha_archivo.tzinfo is not None:
        fecha_archivo = fecha_archivo.astimezone(ZONA_HORARIA_VENTAS)

    nota = "\nCorte de la copia DBISAM:"
    if fecha_archivo is not None:
        descripcion_fecha_corte = datos_catalogo.get(
            "descripcion_fecha_corte", "archivo fuente más antiguo"
        )
        nota += (
            " "
            + fecha_archivo.strftime("%Y-%m-%d %H:%M")
            + f" ({descripcion_fecha_corte})"
        )
    if ultima_venta is not None:
        nota += f" · última venta vigente {ultima_venta.isoformat()}"
    elif datos_catalogo.get("ultima_fecha_venta_disponible") is False:
        nota += " · última fecha de venta no disponible"
    nota += "."

    if fecha_archivo is not None:
        ahora = datetime.now(ZONA_HORARIA_VENTAS)
        if fecha_archivo.tzinfo is None:
            fecha_archivo = fecha_archivo.replace(tzinfo=ZONA_HORARIA_VENTAS)
        edad_segundos = max(
            0,
            (ahora - fecha_archivo).total_seconds(),
        )
        if edad_segundos > MAX_HORAS_ANTIGUEDAD_COPIA * 3600:
            edad_horas = math.ceil(edad_segundos / 3600)
            nota += (
                f" Advertencia: la copia tiene {edad_horas} horas; "
                "los datos pueden estar desactualizados."
            )
        if (
            hasta is not None
            and hasta >= fecha_archivo.date()
            and ventas_validas == 0
        ):
            nota += (
                " Un resultado de cero para fechas posteriores al corte no "
                "confirma que no hubo actividad en la operación en vivo."
            )
    return nota


def _consultar_universo_buscador() -> tuple[int | None, list[dict[str, Any]], bool]:
    """Consulta opcional al catálogo y proveedores cargados en PostgreSQL."""
    try:
        from app.db.session import consultar_todos, consultar_uno

        fila_total = consultar_uno(
            "SELECT COUNT(*) AS total FROM productos WHERE activo",
            rag=True,
        )
        proveedores = consultar_todos(
            """
            SELECT nombre, rif, telefono, correo,
                   vendedor, telefono_vendedor, correo_vendedor
            FROM proveedores
            WHERE activo
            ORDER BY nombre ASC
            """,
            rag=True,
        )
        total = int(fila_total["total"]) if fila_total else None
        return total, list(proveedores), True
    except psycopg2.Error as exc:
        logger.warning("No se pudo consultar el catálogo PostgreSQL: %s", exc)
        return None, [], False


def _formatear_usd(valor: float) -> str:
    entero, decimales = f"{valor:,.2f}".split(".")
    return f"USD {entero.replace(',', '.')},{decimales}"


def _formatear_detalle_precio(
    producto: dict[str, Any], tasa_paralelo: float | None
) -> str:
    precio_usd = producto.get("precio_usd")
    precio_bs = producto.get("precio_bs")
    precio_bs_iva = producto.get("precio_bs_con_iva")
    exento = bool(producto.get("exento_iva"))
    iva_pct = producto.get("iva_porcentaje", 16.0)
    etiqueta_iva = "Exento de IVA" if exento else f"IVA {_cantidad(iva_pct)} %"

    partes: list[str] = []
    if precio_usd is not None:
        if not exento and iva_pct > 0:
            con_iva_usd = precio_usd * (1 + iva_pct / 100.0)
            partes.append(
                f"{_formatear_usd(precio_usd)} base ({_formatear_usd(con_iva_usd)} con IVA)"
            )
        else:
            partes.append(f"{_formatear_usd(precio_usd)}")
        if tasa_paralelo:
            equiv_bs = precio_usd * tasa_paralelo
            partes.append(
                f"ref. {_formatear_monto(equiv_bs)} a tasa {_cantidad(tasa_paralelo)}"
            )
    elif precio_bs is not None:
        texto_bs = _formatear_monto(precio_bs)
        if precio_bs_iva is not None and not exento:
            texto_bs += f" ({_formatear_monto(precio_bs_iva)} con IVA)"
        partes.append(texto_bs)
        if tasa_paralelo:
            partes.append(
                f"ref. {_formatear_usd(precio_bs / tasa_paralelo)} "
                f"a tasa {_cantidad(tasa_paralelo)}"
            )
    if not partes:
        return (
            f"{producto['nombre']} ({producto['codigo']}): sin precio P01 "
            "positivo registrado en la copia DBISAM."
        )
    return (
        f"{producto['nombre']} ({producto['codigo']}): "
        + " · ".join(partes)
        + f" · {etiqueta_iva} (lista P01 vigente en la copia)."
    )


def _responder_ventas(
    deteccion: DeteccionIntent, pregunta: str
) -> tuple[str, str, bool]:
    from app.services import estadisticas_ventas

    if deteccion.codigo_buscado:
        return (
            f"No encontré el código {deteccion.codigo_buscado} en el catálogo "
            "DBISAM.",
            ETIQUETA_FUENTE,
            False,
        )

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
    datos_catalogo = _cargar_datos()
    nota_corte = _nota_corte_datos(
        datos_catalogo,
        hasta=hasta,
        ventas_validas=resumen["ventas_validas"],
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
        if (
            deteccion.filtro_producto is not None
            or deteccion.categoria is not None
            or deteccion.productos
        ):
            from app.services import estadisticas_ventas

            codigos_filtro = tuple(
                p["codigo"] for p in deteccion.productos
            )
            conteo_filtrado = estadisticas_ventas.contar_facturas_filtradas(
                desde, hasta, codigos_filtro
            )
            etiqueta_filtro = (
                f"departamento de {deteccion.categoria}"
                if deteccion.categoria
                else (deteccion.filtro_producto or "los productos indicados")
            )
            texto = (
                f"Durante {periodo} se registraron "
                f"{_ventas_validas_texto(conteo_filtrado['facturas'])} "
                f"con productos de “{etiqueta_filtro}” "
                f"({_unidades_netas_texto(conteo_filtrado['unidades_netas'])})."
            )
            if nota_corte:
                texto += nota_corte
            return texto, corte, conteo_filtrado["facturas"] > 0
        texto = (
            f"Durante {periodo} se registraron "
            f"{_ventas_validas_texto(resumen['ventas_validas'])} con detalle."
        )
    elif clave in {
        "producto_mas_vendido",
        "producto_segundo_mas_vendido",
        "productos_mas_vendidos",
    }:
        productos = datos.get("productos")
        if productos is None:
            productos = datos["mas_vendidos"]
        productos = [
            producto
            for producto in productos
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
                False,
            )
        if clave == "producto_mas_vendido":
            producto = productos[0]
            texto = (
                f"El producto más vendido durante {periodo} fue "
                f"{producto['nombre']} ({producto['codigo']}), con "
                f"{_unidades_netas_texto(producto['unidades_netas'])}."
            )
        elif clave == "producto_segundo_mas_vendido":
            if len(productos) < 2:
                return (
                    f"No hay un segundo producto con unidades netas positivas "
                    f"durante {periodo}.",
                    corte,
                    False,
                )
            producto = productos[1]
            texto = (
                f"El segundo producto más vendido durante {periodo} fue "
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
        productos = datos.get("productos")
        if productos is None:
            productos = datos["menos_vendidos"]
        productos = [
            producto
            for producto in productos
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
                False,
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
            if cantidad_productos:
                texto += " Puedes descargar el detalle en Excel."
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

    if nota_corte:
        texto += nota_corte
    hay_datos = resumen["ventas_validas"] > 0
    if clave in {
        "ventas_producto_hoy",
        "ventas_producto_mes",
        "ventas_producto_periodo",
    } and deteccion.producto is not None:
        hay_datos = any(
            producto["codigo"].casefold()
            == deteccion.producto["codigo"].casefold()
            and producto["unidades_netas"] > 0
            for producto in datos.get("productos", [])
        )
    return texto, corte, hay_datos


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

    if clave == "cantidad_tipos_producto":
        cantidad = len(deteccion.productos)
        if not cantidad:
            return (
                "No encontré productos en el catálogo que coincidan con "
                f"“{deteccion.filtro_producto or 'ese término'}”."
            )
        etiqueta = "tipo" if cantidad == 1 else "tipos"
        lineas = [
            f"{indice}. {producto['nombre']} ({producto['codigo']})"
            for indice, producto in enumerate(deteccion.productos[:8], start=1)
        ]
        respuesta = (
            f"Encontré {cantidad} {etiqueta} de producto para "
            f"“{deteccion.filtro_producto}” en el catálogo:\n"
            + "\n".join(lineas)
        )
        if cantidad > len(lineas):
            respuesta += f"\nSe muestran {len(lineas)} de {cantidad} referencias."
        return respuesta

    if clave == "stock_bajo":
        return (
            "La consulta de stock bajo todavía no está disponible porque los "
            "mínimos de inventario de esta copia no están completos ni validados."
        )

    if clave == "stock_producto":
        if deteccion.codigo_buscado:
            return (
                f"No encontré ningún producto con el código "
                f"{deteccion.codigo_buscado} en la copia DBISAM."
            )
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
            categorias_disponibles = datos.get("categorias") or sorted(
                {
                    p["categoria"]
                    for p in productos
                    if p.get("categoria")
                },
                key=str.casefold,
            )
            aviso_cats = (
                " Categorías disponibles: "
                + ", ".join(categorias_disponibles[:15])
                + ("..." if len(categorias_disponibles) > 15 else ".")
                if categorias_disponibles
                else ""
            )
            return (
                f"No encontré productos cuya categoría registrada coincida con "
                f"“{deteccion.categoria}” en el catálogo.{aviso_cats}"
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

    if clave == "listar_categorias":
        categorias = datos.get("categorias") or sorted(
            {p["categoria"] for p in productos if p.get("categoria")},
            key=str.casefold,
        )
        if not categorias:
            return "No hay categorías registradas en la copia DBISAM."
        return (
            f"Hay {len(categorias)} categorías registradas en el inventario "
            f"DBISAM: {', '.join(categorias)}."
        )

    if clave == "listar_marcas":
        marcas = sorted(
            {p["marca"] for p in productos if p.get("marca")},
            key=str.casefold,
        )
        if not marcas:
            return "No hay marcas registradas en la copia DBISAM."
        patron_ubicacion = re.compile(
            r"\b(pasill[oa]|estante|anaquel|rack|ubicacion|fondo|lado)\b",
            re.IGNORECASE,
        )
        ubicaciones = [m for m in marcas if patron_ubicacion.search(m)]
        if len(ubicaciones) == len(marcas):
            return (
                "No hay marcas comerciales registradas en el espejo PostgreSQL: "
                "el campo de marca del catálogo (FI_MARCA en a2 / dbisam_producto.marca) "
                "se utiliza para ubicaciones físicas de estantes y pasillos "
                f"({len(ubicaciones)} ubicaciones registradas, por ejemplo: "
                f"{', '.join(ubicaciones[:5])})."
            )
        marcas_reales = [m for m in marcas if not patron_ubicacion.search(m)]
        return (
            f"Hay {len(marcas_reales)} marcas registradas en el inventario "
            f"DBISAM: {', '.join(marcas_reales)}."
        )

    if clave == "categoria_producto":
        producto = deteccion.producto
        if producto is None:
            return "Indique el producto para consultar su categoría."
        categoria = producto.get("categoria") or "sin categoría registrada"
        return (
            f"{producto['nombre']} ({producto['codigo']}) pertenece a la "
            f"categoría “{categoria}”."
        )

    if clave == "marca_producto":
        producto = deteccion.producto
        if producto is None:
            return "Indique el producto para consultar su marca."
        marca = producto.get("marca") or "sin marca registrada"
        return (
            f"{producto['nombre']} ({producto['codigo']}) es de la marca "
            f"“{marca}”."
        )

    if clave == "productos_iva":
        if not any("iva_porcentaje" in p for p in productos):
            return (
                "La copia DBISAM no incluye la lista de precios e impuestos; "
                "no puedo confirmar qué productos tienen IVA."
            )
        con_iva = [p for p in productos if not p.get("exento_iva")]
        exentos = [p for p in productos if p.get("exento_iva")]
        if not con_iva:
            return "Todos los productos del catálogo están exentos de IVA."
        porcentajes = sorted(
            {p.get("iva_porcentaje", 16.0) for p in con_iva}
        )
        etiqueta = " / ".join(f"{_cantidad(p)} %" for p in porcentajes)
        total = f"{len(productos)} producto" + (
            "" if len(productos) == 1 else "s"
        )
        verbo = "tiene" if len(con_iva) == 1 else "tienen"
        respuesta = (
            f"De {total} del catálogo, {len(con_iva)} {verbo} IVA "
            f"({etiqueta})."
        )
        if exentos:
            estado = (
                "está exento" if len(exentos) == 1 else "están exentos"
            )
            respuesta += f" {len(exentos)} {estado} de IVA."
        return respuesta

    if clave == "stock_marca":
        if deteccion.marca is None:
            if deteccion.filtro_producto:
                coinciden_nombre = productos_por_descripcion(
                    deteccion.filtro_producto, productos
                )
                if coinciden_nombre:
                    unidades_nombre = sum(
                        p["stock"]
                        for p in coinciden_nombre
                        if p.get("stock") is not None
                    )
                    return (
                        f"No hay una marca registrada como “{deteccion.filtro_producto}”, "
                        f"pero encontré {len(coinciden_nombre)} productos cuyo nombre "
                        f"lo menciona ({_cantidad(unidades_nombre)} unidades en total)."
                    )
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
                marcas[:15]
            ) + ("..." if len(marcas) > 15 else ".")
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
        if not productos:
            return "El catálogo DBISAM no contiene productos para listar."
        total_pg, _provs, buscador_disponible = _consultar_universo_buscador()
        respuesta = (
            f"El catálogo contiene {resumen['productos_catalogo']} productos "
            "(inventario DBISAM)."
        )
        if total_pg is not None:
            respuesta += (
                f" Además, el catálogo cargado del Buscador tiene {total_pg} "
                "productos."
            )
        elif not buscador_disponible:
            respuesta += (
                " No se pudo consultar PostgreSQL; esta cifra solo corresponde "
                "al inventario DBISAM."
            )
        return respuesta + " Puedes descargar el listado completo en Excel."

    if clave in INTENTS_EXPORTACION_CATALOGO_FILTRADO:
        if clave == "productos_categoria" and not deteccion.categoria:
            return "Indique la categoría que desea consultar."
        if clave == "productos_marca" and not deteccion.marca:
            if deteccion.filtro_producto:
                coinciden_nombre = productos_por_descripcion(
                    deteccion.filtro_producto, productos
                )
                if coinciden_nombre:
                    muestra = [
                        f"{indice}. {p['nombre']} ({p['codigo']}): "
                        + (
                            f"{_cantidad(p['stock'])} unidades"
                            if p.get("stock") is not None
                            else "sin registro de stock"
                        )
                        for indice, p in enumerate(coinciden_nombre[:5], start=1)
                    ]
                    return (
                        f"No hay una marca registrada como “{deteccion.filtro_producto}”, "
                        f"pero encontré {len(coinciden_nombre)} productos que lo "
                        "mencionan en el nombre:\n" + "\n".join(muestra)
                    )
                return (
                    f"No encontré la marca “{deteccion.filtro_producto}” ni "
                    "productos con ese nombre en la copia DBISAM."
                )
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
        total_pg, _provs, buscador_disponible = _consultar_universo_buscador()
        respuesta = (
            f"El catálogo contiene {resumen['productos_catalogo']} productos "
            f"(inventario DBISAM). Hay existencias registradas para "
            f"{resumen['productos_con_existencia']} de ellos."
        )
        if total_pg is not None:
            respuesta += (
                f" En paralelo, el catálogo cargado del Buscador cuenta con "
                f"{total_pg} productos."
            )
        elif not buscador_disponible:
            respuesta += (
                " No se pudo consultar PostgreSQL; esta cifra solo corresponde "
                "al inventario DBISAM."
            )
        return respuesta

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

    if clave == "saludo_ayuda":
        return _responder_saludo_ayuda()

    if clave == "corte_datos":
        return _responder_corte_datos(datos)

    if clave == "criterio_no_disponible":
        return _responder_criterio_no_disponible(
            deteccion.criterio_no_soportado or ""
        )

    if clave in {
        "precio_producto",
        "producto_mas_caro",
        "producto_mas_barato",
        "productos_rango_precio",
    }:
        return _responder_precios(deteccion, datos)

    if clave == "consultar_producto":
        return _responder_consultar_producto(deteccion, datos)

    if clave in {"proveedores_lista", "proveedor_producto"}:
        return _responder_proveedores(deteccion, datos)[0]

    return (
        "No pude resolver esa consulta con los datos disponibles. "
        "Reformúlala indicando un producto, un código o un período."
    )


def _responder_saludo_ayuda() -> str:
    return (
        "¡Hola! Soy el asistente de consultas de la ferretería sobre la copia "
        "DBISAM (solo lectura).\n"
        "Puedo ayudarte con:\n"
        "• Stock y disponibilidad: «¿Tienen taladros?», «¿Cuánto stock queda de "
        "cemento gris?», «¿Qué productos están agotados?»\n"
        "• Precios e IVA: «¿Cuánto cuesta el cemento gris?», «¿Cuál es el "
        "producto más caro?», «¿Qué productos cuestan entre 10 y 50 dólares?»\n"
        "• Ventas y compras: «¿Cuánto se vendió ayer?», «Top 5 más vendidos del "
        "mes», «Ticket promedio del mes», «¿Cuánto compramos este mes?» "
        "(también por trimestre o semestre)\n"
        "• Proveedores y corte: «¿Cuáles son los proveedores registrados?», "
        "«¿Quién es el proveedor del cemento?», «¿Cuál es el corte de los datos?»"
    )


def _responder_corte_datos(datos: dict[str, Any]) -> str:
    fecha_archivo = datos.get("fecha_archivo_copia")
    ultima_venta = datos.get("ultima_fecha_venta")
    return _nota_corte_datos(
        {
            "fecha_archivo_copia": fecha_archivo,
            "ultima_fecha_venta": ultima_venta,
            "ultima_fecha_venta_disponible": datos.get(
                "ultima_fecha_venta_disponible"
            ),
        }
    ).strip()


def obtener_nota_corte_datos() -> str:
    """Devuelve la vigencia de la copia cargada por el chat."""
    nota = _nota_corte_datos(_cargar_datos()).strip()
    metadatos = _obtener_metadatos()
    es_postgres = get_settings().fuente_catalogo == "postgres"
    if metadatos["fecha_actualizacion"] is not None:
        capturado = datetime.fromisoformat(metadatos["fecha_actualizacion"])
        fecha = capturado.astimezone(ZONA_HORARIA_VENTAS).strftime(
            "%Y-%m-%d %H:%M"
        )
        etiqueta = (
            "Última sincronización PostgreSQL"
            if es_postgres
            else "Snapshot DBISAM publicado"
        )
        nota += f"\n{etiqueta}: {fecha} (hora de Caracas)."
    if metadatos["estado"] == "desactualizada":
        nota += (
            "\nAdvertencia: falló el último refresco; se conserva la última "
            "captura válida."
        )
    elif (
        es_postgres
        and metadatos.get("antiguedad_segundos") is not None
        and metadatos["antiguedad_segundos"] > 86_400
    ):
        nota += "\nAdvertencia: la última sincronización tiene más de 24 horas."
    return nota


def _responder_criterio_no_disponible(criterio: str) -> str:
    mensajes = {
        "exceso_stock": (
            "No tengo un criterio ni límite máximo validado para definir "
            "«exceso de stock». Puedes consultar «¿Cuál es el producto con más "
            "stock?» o «Dame un resumen del inventario»."
        ),
        "precio_desactualizado": (
            "La copia DBISAM no registra la fecha de última actualización de "
            "cada precio individual, por lo que no puedo detectar precios "
            "desactualizados."
        ),
        "rotacion_inventario": (
            "El cálculo de rotación de inventario no está habilitado todavía; "
            "puedes consultar ventas por período y existencias actuales por separado."
        ),
        "margen_utilidad": (
            "El modo estándar no expone márgenes ni utilidades por producto; "
            "consulta precios vigentes y ventas por período."
        ),
        "valor_inventario": (
            "El cálculo del valor total monetizado del inventario no está "
            "disponible en el modo estándar."
        ),
        "clientes_ventas": (
            "La copia consultada en el chat no incluye un ranking de clientes "
            "por compras."
        ),
        "cobros_formas_pago": (
            "La copia DBISAM no discrimina de forma confiable el dinero "
            "cobrado ni las formas de pago por factura; el chat solo informa "
            "el total neto facturado."
        ),
    }
    return mensajes.get(
        criterio,
        "Ese criterio de análisis no está disponible sobre la copia DBISAM actual.",
    )


def _productos_con_precio(
    productos: list[dict[str, Any]],
    tasa_paralelo: float | None,
) -> tuple[list[tuple[dict[str, Any], float]], str, int]:
    tiene_usd = any(
        isinstance(producto.get("precio_usd"), (int, float))
        and producto["precio_usd"] > 0
        for producto in productos
    )
    moneda = "USD" if tiene_usd else "Bs."
    resultado: list[tuple[dict[str, Any], float]] = []
    for producto in productos:
        precio_usd = producto.get("precio_usd")
        precio_bs = producto.get("precio_bs")
        if isinstance(precio_usd, (int, float)) and precio_usd > 0:
            resultado.append((producto, float(precio_usd)))
        elif (
            tiene_usd
            and tasa_paralelo
            and isinstance(precio_bs, (int, float))
            and precio_bs > 0
        ):
            resultado.append((producto, float(precio_bs) / tasa_paralelo))
        elif (
            not tiene_usd
            and isinstance(precio_bs, (int, float))
            and precio_bs > 0
        ):
            resultado.append((producto, float(precio_bs)))
    productos_con_precio = sum(
        1
        for producto in productos
        if (
            isinstance(producto.get("precio_usd"), (int, float))
            and producto["precio_usd"] > 0
        )
        or (
            isinstance(producto.get("precio_bs"), (int, float))
            and producto["precio_bs"] > 0
        )
    )
    return resultado, moneda, productos_con_precio - len(resultado)


def _hay_resultados_precio(
    deteccion: DeteccionIntent, datos: dict[str, Any]
) -> bool:
    productos = datos["productos"]
    if deteccion.clave in {"producto_mas_caro", "producto_mas_barato"}:
        return bool(
            _productos_con_precio(productos, datos.get("tasa_paralelo"))[0]
        )
    if deteccion.clave == "productos_rango_precio":
        minimo = deteccion.precio_minimo
        maximo = deteccion.precio_maximo
        return (
            minimo is not None
            and maximo is not None
            and minimo <= maximo
            and any(
                isinstance(producto.get("precio_usd"), (int, float))
                and minimo <= float(producto["precio_usd"]) <= maximo
                for producto in productos
            )
        )
    coincidencias = list(deteccion.productos)
    if not coincidencias and deteccion.producto is not None:
        coincidencias = [deteccion.producto]
    return bool(
        coincidencias
        and _productos_con_precio(
            coincidencias, datos.get("tasa_paralelo")
        )[0]
    )


def _responder_precios(
    deteccion: DeteccionIntent, datos: dict[str, Any]
) -> str:
    if datos.get("precios_disponibles") is False:
        return (
            "No se pudo consultar la lista de precios P01 de la copia DBISAM; "
            "no puedo confirmar ni estimar un precio."
        )
    productos = datos["productos"]
    tasa = datos.get("tasa_paralelo")
    clave = deteccion.clave

    if clave in {"producto_mas_caro", "producto_mas_barato"}:
        con_precio, moneda, precios_incomparables = _productos_con_precio(
            productos, tasa
        )
        if not con_precio:
            return (
                "No hay precios P01 positivos cargados en la copia DBISAM "
                "para comparar."
            )
        es_caro = clave == "producto_mas_caro"
        ordenados = sorted(
            con_precio,
            key=lambda item: (
                -item[1] if es_caro else item[1],
                item[0]["nombre"].casefold(),
                item[0]["codigo"],
            ),
        )[:5]
        etiqueta = "más caros" if es_caro else "más baratos"
        lineas = [
            f"{indice}. {_formatear_detalle_precio(prod, tasa)}"
            for indice, (prod, _p) in enumerate(ordenados, start=1)
        ]
        respuesta = (
            f"Productos {etiqueta} (lista P01 vigente; comparación en {moneda}):\n"
            + "\n".join(lineas)
        )
        if precios_incomparables:
            respuesta += (
                f"\nSe excluyen {precios_incomparables} precios sin una "
                "moneda comparable."
            )
        return respuesta

    if clave == "productos_rango_precio":
        pmin = deteccion.precio_minimo
        pmax = deteccion.precio_maximo
        if pmin is None or pmax is None or pmin > pmax:
            return (
                "No pude interpretar el rango de precios; indique dos montos "
                "válidos en USD, por ejemplo: entre 10 y 50 dólares."
            )
        en_rango = [
            (producto, float(producto["precio_usd"]))
            for producto in productos
            if isinstance(producto.get("precio_usd"), (int, float))
            and pmin <= float(producto["precio_usd"]) <= pmax
        ]
        if not en_rango:
            return (
                f"No encontré productos con precio P01 entre "
                f"{_formatear_usd(pmin)} y {_formatear_usd(pmax)}."
            )
        en_rango.sort(
            key=lambda item: (item[1], item[0]["nombre"].casefold(), item[0]["codigo"])
        )
        lineas = [
            f"{indice}. {_formatear_detalle_precio(prod, tasa)}"
            for indice, (prod, _p) in enumerate(en_rango[:5], start=1)
        ]
        respuesta = (
            f"Encontré {len(en_rango)} productos con precio base entre "
            f"{_formatear_usd(pmin)} y {_formatear_usd(pmax)}:\n"
            + "\n".join(lineas)
        )
        if len(en_rango) > 5:
            respuesta += f"\nSe muestran los primeros 5 de {len(en_rango)}."
        return respuesta

    if deteccion.codigo_buscado:
        return (
            f"No encontré ningún producto con el código "
            f"{deteccion.codigo_buscado} en la copia DBISAM."
        )
    coincidencias = list(deteccion.productos)
    if not coincidencias and deteccion.producto is not None:
        coincidencias = [deteccion.producto]
    if not coincidencias:
        termino = deteccion.filtro_producto or "esa búsqueda"
        return (
            f"No encontré productos que coincidan con “{termino}” en la "
            "copia DBISAM."
        )
    if len(coincidencias) == 1:
        return _formatear_detalle_precio(coincidencias[0], tasa)
    lineas = [
        f"{indice}. {_formatear_detalle_precio(prod, tasa)}"
        for indice, prod in enumerate(coincidencias[:5], start=1)
    ]
    respuesta = (
        f"Encontré {len(coincidencias)} productos coincidentes:\n"
        + "\n".join(lineas)
    )
    if len(coincidencias) > 5:
        respuesta += f"\nSe muestran 5 de {len(coincidencias)} referencias."
    return respuesta


def _formatear_resumen_producto(
    producto: dict[str, Any], tasa_paralelo: float | None
) -> str:
    stock = producto.get("stock")
    stock_txt = (
        f"{_cantidad(stock)} unidades"
        if stock is not None
        else "sin registro de existencia"
    )
    precio_usd = producto.get("precio_usd")
    precio_bs = producto.get("precio_bs")
    precio_txt = ""
    if precio_usd is not None:
        precio_txt = f" · {_formatear_usd(precio_usd)}"
        if tasa_paralelo:
            precio_txt += f" (ref. {_formatear_monto(precio_usd * tasa_paralelo)})"
    elif precio_bs is not None:
        precio_txt = f" · {_formatear_monto(precio_bs)}"
    return f"{producto['nombre']} ({producto['codigo']}): {stock_txt}{precio_txt}"


def _responder_consultar_producto(
    deteccion: DeteccionIntent, datos: dict[str, Any]
) -> str:
    productos = datos["productos"]
    tasa = datos.get("tasa_paralelo")
    coincidencias = list(deteccion.productos)
    if not coincidencias and deteccion.producto is not None:
        coincidencias = [deteccion.producto]
    if not coincidencias and deteccion.filtro_producto:
        coincidencias = productos_por_categoria(
            deteccion.filtro_producto, productos
        )
    if not coincidencias:
        termino = deteccion.filtro_producto or "esa consulta"
        return (
            f"No encontré productos que coincidan con “{termino}” en la "
            "copia DBISAM."
        )
    if len(coincidencias) == 1:
        return _formatear_resumen_producto(coincidencias[0], tasa) + "."
    lineas = [
        f"{indice}. {_formatear_resumen_producto(prod, tasa)}"
        for indice, prod in enumerate(coincidencias[:5], start=1)
    ]
    respuesta = (
        f"Encontré {len(coincidencias)} productos coincidentes:\n"
        + "\n".join(lineas)
    )
    if len(coincidencias) > 5:
        respuesta += f"\nSe muestran 5 de {len(coincidencias)} referencias."
    return respuesta


def _formatear_contacto_proveedor(prov: dict[str, Any]) -> str:
    detalles: list[str] = []
    if prov.get("rif"):
        detalles.append(f"RIF {prov['rif']}")
    if prov.get("telefono"):
        detalles.append(f"tel. {prov['telefono']}")
    if prov.get("correo"):
        detalles.append(f"correo {prov['correo']}")
    if prov.get("contacto"):
        detalles.append(f"contacto {prov['contacto']}")
    if prov.get("vendedor"):
        vendedor = prov["vendedor"]
        if prov.get("telefono_vendedor"):
            vendedor += f" ({prov['telefono_vendedor']})"
        detalles.append(f"vendedor {vendedor}")
    sufijo = " · " + ", ".join(detalles) if detalles else ""
    return f"{prov['nombre']}{sufijo}"


def _responder_proveedores(
    deteccion: DeteccionIntent, datos: dict[str, Any]
) -> tuple[str, bool]:
    proveedores_dbisam: dict[str, dict[str, str]] = datos.get("proveedores") or {}
    por_producto: dict[str, list[str]] = (
        datos.get("proveedores_por_producto") or {}
    )

    if deteccion.clave == "proveedores_lista":
        _total_pg, proveedores_pg, buscador_disponible = (
            _consultar_universo_buscador()
        )
        if proveedores_pg:
            lineas = [
                f"{indice}. {_formatear_contacto_proveedor(prov)}"
                for indice, prov in enumerate(proveedores_pg[:10], start=1)
            ]
            respuesta = (
                f"Hay {len(proveedores_pg)} proveedores activos en el catálogo "
                "cargado"
            )
            if proveedores_dbisam:
                respuesta += f" y {len(proveedores_dbisam)} en la copia DBISAM"
            respuesta += ":\n" + "\n".join(lineas)
            if len(proveedores_pg) > 10:
                respuesta += f"\nSe muestran 10 de {len(proveedores_pg)}."
            if not buscador_disponible:
                respuesta += (
                    "\nNo se pudo verificar el universo PostgreSQL."
                )
            return respuesta, True
        if proveedores_dbisam:
            lista = sorted(
                proveedores_dbisam.values(),
                key=lambda item: item["nombre"].casefold(),
            )
            lineas = [
                f"{indice}. {_formatear_contacto_proveedor(prov)}"
                for indice, prov in enumerate(lista[:10], start=1)
            ]
            return (
                f"Hay {len(lista)} proveedores registrados en la copia "
                "DBISAM:\n"
                + "\n".join(lineas)
                + (
                    "\nNo se pudo consultar el catálogo PostgreSQL."
                    if not buscador_disponible
                    else ""
                ),
                True,
            )
        if datos.get("proveedores_disponibles") is False:
            return (
                "No se pudo consultar la lista de proveedores: faltan las "
                "tablas necesarias en la copia DBISAM.",
                False,
            )
        if not buscador_disponible:
            return (
                "No se pudo consultar PostgreSQL y no hay proveedores "
                "disponibles en la copia DBISAM.",
                False,
            )
        return "No hay proveedores registrados disponibles para consultar.", False

    # proveedor_producto: buscar proveedor por producto o por nombre de proveedor.
    coincidencias = list(deteccion.productos)
    if not coincidencias and deteccion.producto is not None:
        coincidencias = [deteccion.producto]
    producto_consultado = bool(coincidencias)
    if coincidencias:
        encontrados: list[str] = []
        for prod in coincidencias[:5]:
            cod_provs = por_producto.get(prod["codigo"].casefold(), [])
            if cod_provs:
                nombres = [
                    _formatear_contacto_proveedor(proveedores_dbisam[c])
                    for c in cod_provs
                    if c in proveedores_dbisam
                ]
                if nombres:
                    encontrados.append(
                        f"- {prod['nombre']} ({prod['codigo']}): "
                        + " | ".join(nombres)
                    )
        if encontrados:
            return (
                "Proveedores registrados en la copia DBISAM:\n"
                + "\n".join(encontrados),
                True,
            )
        if producto_consultado and datos.get("proveedores_disponibles") is False:
            return (
                "No se pudo verificar el proveedor del producto porque faltan "
                "las tablas de relación de proveedores en la copia DBISAM.",
                False,
            )
    termino = deteccion.filtro_producto
    if termino:
        _total_pg, proveedores_pg, buscador_disponible = (
            _consultar_universo_buscador()
        )
        termino_norm = normalizar(termino)
        provs_match = [
            prov
            for prov in (
                proveedores_pg
                or list(proveedores_dbisam.values())
            )
            if termino_norm in normalizar(prov["nombre"])
        ]
        if provs_match:
            lineas = [
                f"{indice}. {_formatear_contacto_proveedor(prov)}"
                for indice, prov in enumerate(provs_match[:5], start=1)
            ]
            return "Proveedores coincidentes:\n" + "\n".join(lineas), True
        return (
            f"No encontré un proveedor vinculado a “{termino}” en la copia "
            "DBISAM"
            + (
                " ni en los proveedores cargados."
                if buscador_disponible
                else "; no se pudo consultar el catálogo PostgreSQL."
            ),
            False,
        )
    return "Indique el producto o proveedor que desea consultar.", False


def _responder_stock_producto_fecha(
    deteccion: DeteccionIntent,
    pregunta: str,
    datos_catalogo: dict[str, Any],
) -> tuple[str, bool]:
    from app.services import estadisticas_ventas

    desde, hasta, etiqueta_periodo = obtener_rango_periodo_ventas(
        deteccion, pregunta
    )
    productos = list(deteccion.productos)
    if not productos and deteccion.producto is not None:
        productos = [deteccion.producto]
    if not productos:
        termino = deteccion.filtro_producto or "esa consulta"
        return (
            f"No encontré productos que coincidan con “{termino}” en el espejo PostgreSQL.",
            False,
        )

    codigos = tuple(p["codigo"] for p in productos)
    estimaciones = estadisticas_ventas.obtener_stock_historico_productos(
        hasta, codigos
    )
    encontrados = [p for p in productos if p["codigo"] in estimaciones]
    if not encontrados:
        termino = deteccion.filtro_producto or codigos[0]
        return (
            f"Los productos de “{termino}” no tienen registro de existencia en dbisam_existencia.",
            False,
        )

    encontrados.sort(
        key=lambda p: (
            -abs(estimaciones[p["codigo"]]["vendido_posterior"]),
            -estimaciones[p["codigo"]]["stock_fecha"],
            p["nombre"].casefold(),
            p["codigo"],
        )
    )

    def _formatear_linea(prod: dict[str, Any]) -> str:
        est = estimaciones[prod["codigo"]]
        return f"{prod['nombre']} ({prod['codigo']}): {_cantidad(est['stock_fecha'])} unidades estimadas al cierre del {hasta.isoformat()}"

    if len(encontrados) == 1:
        texto = _formatear_linea(encontrados[0]) + "."
    else:
        lineas = [
            f"{i}. {_formatear_linea(prod)}"
            for i, prod in enumerate(encontrados[:5], start=1)
        ]
        texto = (
            f"Stock estimado al cierre del {hasta.isoformat()} ({etiqueta_periodo}):\n"
            + "\n".join(lineas)
        )
        if len(encontrados) > 5:
            texto += f"\nSe muestran 5 de {len(encontrados)} referencias."

    return texto, True


def _responder_ultima_compra_producto(
    deteccion: DeteccionIntent,
    datos_catalogo: dict[str, Any],
) -> tuple[str, bool]:
    from app.services import estadisticas_ventas

    codigos = tuple(p["codigo"] for p in deteccion.productos)
    if not codigos:
        termino = deteccion.filtro_producto or "ese producto"
        return (
            f"No encontré productos en el catálogo que coincidan con “{termino}”.",
            False,
        )
    resultado = estadisticas_ventas.obtener_ultima_compra_producto(codigos)
    reg = resultado.get("registro")
    if reg is None:
        termino = deteccion.filtro_producto or codigos[0]
        if resultado.get("lineas_totales", 0) == 0:
            cabeceras = resultado.get("cabeceras_compra", 0)
            return (
                f"Encontré {len(codigos)} referencia(s) para “{termino}” en el catálogo, "
                f"pero el espejo PostgreSQL no tiene renglones de detalle de compras "
                f"cargados en dbisam_compra_linea (hay {cabeceras} cabeceras de compra "
                "sin detalle de productos sincronizado).",
                False,
            )
        return (
            f"No hay compras registradas en el espejo PostgreSQL para “{termino}”.",
            False,
        )

    partes = [
        f"La última compra registrada de {reg['descripcion']} ({reg['codigo']}) "
        f"fue el {reg['fecha'].isoformat() if reg['fecha'] else 'sin fecha'} "
        f"(documento {reg['documento'] or 'N/D'}): "
        f"{_unidades_texto(reg['cantidad'])}"
    ]
    if reg.get("proveedor"):
        partes.append(f"proveedor {reg['proveedor']}")
    if reg.get("costo_ext") is not None and reg["costo_ext"] > 0:
        partes.append(f"costo unitario {_formatear_usd(reg['costo_ext'])}")
    elif reg.get("precio_con_descuento") is not None and reg["precio_con_descuento"] > 0:
        partes.append(f"costo unitario {_formatear_usd(reg['precio_con_descuento'])}")
    texto = (
        ", ".join(partes)
        + ".\nSi desea consultar una compra específica, indique la fecha "
        "o el período para filtrar."
    )
    nota = _nota_corte_datos(datos_catalogo)
    return texto + nota, True


def _responder_ultima_compra_proveedor(
    deteccion: DeteccionIntent,
    datos_catalogo: dict[str, Any],
) -> tuple[str, bool]:
    from app.services import estadisticas_ventas

    buscado = (deteccion.proveedor_buscado or "").strip()
    resultado = estadisticas_ventas.obtener_ultima_compra_proveedor(buscado)
    estado = resultado.get("estado")
    sugerencias = [
        str(nombre).strip()
        for nombre in (resultado.get("sugerencias") or [])
        if str(nombre).strip()
    ]
    if estado != "encontrado":
        if estado == "ambiguo" and sugerencias:
            texto = (
                f"El proveedor “{buscado}” coincide con varios registros: "
                + "; ".join(sugerencias)
                + ". Indica el nombre completo, por favor."
            )
        elif sugerencias:
            texto = (
                f"No encontré un proveedor que coincida con “{buscado}”. "
                f"¿Quisiste decir {sugerencias[0]}?"
            )
            if len(sugerencias) > 1:
                texto += (
                    " Otras opciones: " + "; ".join(sugerencias[1:]) + "."
                )
        else:
            texto = (
                f"No encontré un proveedor que coincida con “{buscado}” "
                "en el espejo PostgreSQL."
            )
        return texto + _nota_corte_datos(datos_catalogo), False

    proveedor = resultado["proveedor"]
    compra = resultado.get("compra")
    lineas = list(resultado.get("lineas") or [])
    if not compra or not lineas:
        texto = (
            f"Encontré al proveedor {proveedor['descripcion']} "
            f"({proveedor['codigo']}), pero no hay compras vigentes "
            "registradas en el espejo PostgreSQL."
        )
        return texto + _nota_corte_datos(datos_catalogo), False

    fecha = compra.get("fecha")
    fecha_texto = (
        fecha.isoformat()
        if hasattr(fecha, "isoformat")
        else (str(fecha) if fecha else "sin fecha")
    )
    resumen = (
        f"La última compra registrada a {proveedor['descripcion']} "
        f"({proveedor['codigo']}) fue el {fecha_texto} "
        f"(documento {compra.get('documento') or 'N/D'}): "
        f"{len(lineas)} {_nombre_cantidad_productos(len(lineas))}"
    )
    if compra.get("total_neto"):
        resumen += (
            f" por un total neto de {_formatear_usd(compra['total_neto'])}"
        )
    resumen += "."

    mostrar = lineas[:20]
    detalle = []
    for indice, linea in enumerate(mostrar, 1):
        item = (
            f"{indice}. {linea['descripcion']} ({linea['codigo']}): "
            f"{_unidades_texto(linea['cantidad'])}"
        )
        if linea.get("costo_unitario") is not None:
            item += f" a {_formatear_usd(linea['costo_unitario'])}"
        detalle.append(item)
    texto = resumen + "\n" + "\n".join(detalle)
    if len(lineas) > len(mostrar):
        texto += (
            f"\nSe muestran {len(mostrar)} de {len(lineas)} líneas; "
            "descarga el Excel para ver todas."
        )
    return texto + _nota_corte_datos(datos_catalogo), True


def _responder_proveedor_compra_periodo(
    deteccion: DeteccionIntent,
    pregunta: str,
    datos_catalogo: dict[str, Any],
) -> tuple[str, bool]:
    from app.services import estadisticas_ventas

    desde, hasta, periodo = obtener_rango_periodo_ventas(deteccion, pregunta)
    filtro = (deteccion.filtro_producto or "").strip()
    if filtro and not deteccion.productos:
        return (
            "No encontré productos en el catálogo que coincidan con "
            f"“{filtro}”.",
            False,
        )
    codigos = tuple(producto["codigo"] for producto in deteccion.productos)
    resultado = estadisticas_ventas.obtener_proveedores_compra_periodo(
        desde, hasta, codigos
    )
    proveedores = list(resultado.get("proveedores") or [])
    alcance = f" de “{filtro}”" if filtro else ""
    if not proveedores:
        return (
            f"No hay compras vigentes registradas{alcance} durante {periodo} "
            f"({desde.isoformat()} a {hasta.isoformat()})."
            + _nota_corte_datos(datos_catalogo, hasta=hasta, ventas_validas=0),
            False,
        )
    cantidad = len(proveedores)
    sujeto = "1 proveedor" if cantidad == 1 else f"{cantidad} proveedores"
    encabezado = (
        f"Encontré {sujeto} en las compras vigentes{alcance} durante "
        f"{periodo} ({desde.isoformat()} a {hasta.isoformat()}):"
    )
    lineas_texto: list[str] = []
    for indice, proveedor in enumerate(proveedores[:10], start=1):
        compras = int(proveedor["compras"])
        n_lineas = int(proveedor["lineas"])
        detalle = (
            f"{indice}. {proveedor['descripcion']} ({proveedor['codigo']}): "
            f"{compras} {'compra' if compras == 1 else 'compras'}, "
            f"{n_lineas} {'línea' if n_lineas == 1 else 'líneas'}, "
            f"{_unidades_texto(proveedor['unidades'])}"
        )
        if proveedor.get("documentos"):
            detalle += (
                " · documento(s) "
                + ", ".join(str(doc) for doc in proveedor["documentos"])
            )
        ultima_fecha = proveedor.get("ultima_fecha")
        if hasattr(ultima_fecha, "isoformat"):
            detalle += f" · última fecha {ultima_fecha.isoformat()}"
        lineas_texto.append(detalle)
    texto = encabezado + "\n" + "\n".join(lineas_texto)
    if cantidad > 10:
        texto += (
            f"\nSe muestran 10 de {cantidad} proveedores; descarga el Excel "
            "para ver todos."
        )
    nota = _nota_corte_datos(
        datos_catalogo,
        hasta=hasta,
        ventas_validas=int(resultado.get("total_lineas") or 0),
    )
    return texto + nota, True


def _responder_compras_periodo(
    deteccion: DeteccionIntent, pregunta: str, datos_catalogo: dict[str, Any]
) -> tuple[str, bool]:
    from app.services import estadisticas_ventas

    desde, hasta, periodo = obtener_rango_periodo_ventas(deteccion, pregunta)
    resumen = estadisticas_ventas.obtener_estadisticas_compras(desde, hasta)
    consulta = normalizar(pregunta)
    if "ultima compra" in consulta:
        ultima = resumen.get("ultima_compra")
        if ultima is None:
            return (
                "No hay compras vigentes registradas en la copia DBISAM.",
                False,
            )
        return (
            f"La última compra registrada fue el {ultima['fecha'].isoformat()} "
            f"(documento {ultima['documento']}) por un total neto de "
            f"{_formatear_usd(ultima['total_neto'])}.",
            True,
        )
    texto = (
        f"Durante {periodo} se registraron {resumen['compras_validas']} "
        f"compras válidas por un total neto de "
        f"{_formatear_usd(resumen['total_neto'])} y "
        f"{_unidades_texto(resumen['unidades'])}."
    )
    nota = _nota_corte_datos(
        datos_catalogo, hasta=hasta, ventas_validas=resumen["compras_validas"]
    )
    return texto + nota, resumen["compras_validas"] > 0


def _responder_analitica_ventas(
    deteccion: DeteccionIntent, pregunta: str, datos_catalogo: dict[str, Any]
) -> tuple[str, bool]:
    from app.services import estadisticas_ventas

    clave = deteccion.clave
    hoy = _fecha_actual_ventas()

    if clave == "comparacion_ventas_periodos":
        desde_actual = hoy.replace(day=1)
        hasta_actual = hoy
        ultimo_mes_pasado = desde_actual - timedelta(days=1)
        desde_pasado = ultimo_mes_pasado.replace(day=1)
        hasta_pasado = ultimo_mes_pasado
        actual = estadisticas_ventas.obtener_estadisticas(desde_actual, hasta_actual)
        pasado = estadisticas_ventas.obtener_estadisticas(desde_pasado, hasta_pasado)
        total_actual = actual["resumen"]["total_neto"]
        total_pasado = pasado["resumen"]["total_neto"]
        diff = total_actual - total_pasado
        if total_pasado > 0:
            pct = (diff / total_pasado) * 100.0
            pct_txt = f" ({pct:+.2f} %)"
        else:
            pct_txt = ""
        texto = (
            f"Este mes ({desde_actual.isoformat()} a {hasta_actual.isoformat()}): "
            f"{_formatear_monto(total_actual)} en "
            f"{_ventas_validas_texto(actual['resumen']['ventas_validas'])}.\n"
            f"Mes pasado ({desde_pasado.isoformat()} a {hasta_pasado.isoformat()}): "
            f"{_formatear_monto(total_pasado)} en "
            f"{_ventas_validas_texto(pasado['resumen']['ventas_validas'])}.\n"
            f"Diferencia neta: {_formatear_monto(diff)}{pct_txt}."
        )
        return texto + _nota_corte_datos(
            datos_catalogo,
            hasta=hasta_actual,
            ventas_validas=actual["resumen"]["ventas_validas"],
        ), (
            actual["resumen"]["ventas_validas"] > 0
            or pasado["resumen"]["ventas_validas"] > 0
        )

    desde, hasta, periodo = obtener_rango_periodo_ventas(deteccion, pregunta)

    if clave == "productos_sin_ventas_periodo":
        stats = estadisticas_ventas.obtener_estadisticas(
            desde, hasta, incluir_productos=True
        )
        sin_ventas = [
            prod
            for prod in stats.get("productos", [])
            if prod["unidades_netas"] <= 0
        ]
        if not sin_ventas:
            return (
                f"Todos los productos del catálogo registraron ventas netas "
                f"positivas durante {periodo}.",
                False,
            )
        lineas = [
            f"{indice}. {prod['nombre']} ({prod['codigo']})"
            for indice, prod in enumerate(sin_ventas[:5], start=1)
        ]
        texto = (
            f"Encontré {len(sin_ventas)} productos sin ventas positivas "
            f"durante {periodo} ({desde.isoformat()} a {hasta.isoformat()}):\n"
            + "\n".join(lineas)
        )
        if len(sin_ventas) > 5:
            texto += f"\nSe muestran los primeros 5 de {len(sin_ventas)}."
        return (
            texto + _nota_corte_datos(datos_catalogo, hasta=hasta),
            bool(sin_ventas),
        )

    if clave == "categoria_mas_vendida":
        stats = estadisticas_ventas.obtener_estadisticas(
            desde, hasta, incluir_productos=True
        )
        cat_por_codigo = {
            p["codigo"].casefold(): (p.get("categoria") or "Sin categoría")
            for p in datos_catalogo["productos"]
        }
        totales_cat: dict[str, float] = {}
        for prod in stats.get("productos", []):
            if prod["unidades_netas"] <= 0:
                continue
            cat = cat_por_codigo.get(prod["codigo"].casefold(), "Sin categoría")
            totales_cat[cat] = totales_cat.get(cat, 0.0) + prod["unidades_netas"]
        if not totales_cat:
            return (
                f"No hay unidades vendidas positivas durante {periodo} para "
                "comparar categorías."
                + _nota_corte_datos(
                    datos_catalogo, hasta=hasta, ventas_validas=0
                ),
                False,
            )
        top = sorted(
            totales_cat.items(), key=lambda item: (-item[1], item[0].casefold())
        )[:5]
        lineas = [
            f"{indice}. {cat}: {_unidades_netas_texto(unidades)}"
            for indice, (cat, unidades) in enumerate(top, start=1)
        ]
        return (
            f"Categorías con más unidades vendidas durante {periodo}:\n"
            + "\n".join(lineas)
            + _nota_corte_datos(datos_catalogo, hasta=hasta),
            bool(totales_cat),
        )

    avanzado = estadisticas_ventas.obtener_resumen_ventas_avanzado(desde, hasta)
    nota = _nota_corte_datos(
        datos_catalogo,
        hasta=hasta,
        ventas_validas=avanzado["ventas_validas"],
    )

    if clave == "ultima_venta":
        ultima = avanzado.get("ultima_venta")
        if ultima is None:
            return "No hay ventas vigentes registradas en la copia DBISAM.", False
        return (
            f"La última venta registrada en la copia fue el "
            f"{ultima['fecha'].isoformat()} (factura {ultima['documento']}) "
            f"por un total neto de {_formatear_monto(ultima['total_neto'])}."
            + nota,
            True,
        )

    if clave in {"venta_mas_alta_periodo", "venta_mas_baja_periodo"}:
        objetivo = (
            avanzado.get("venta_mas_alta")
            if clave == "venta_mas_alta_periodo"
            else avanzado.get("venta_mas_baja")
        )
        etiqueta = "más alta" if clave == "venta_mas_alta_periodo" else "más baja"
        if objetivo is None:
            return (
                f"No hay ventas vigentes registradas durante {periodo}." + nota,
                False,
            )
        return (
            f"La venta {etiqueta} durante {periodo} fue la factura "
            f"{objetivo['documento']} del {objetivo['fecha'].isoformat()}, "
            f"por {_formatear_monto(objetivo['total_neto'])} netos." + nota,
            True,
        )

    # ticket_promedio_periodo / promedio_venta_diaria
    if avanzado["ventas_validas"] == 0:
        return (
            f"No hay ventas vigentes registradas durante {periodo} para "
            "calcular promedios." + nota,
            False,
        )
    return (
        f"Durante {periodo} ({avanzado['ventas_validas']} ventas válidas en "
        f"{avanzado['dias_con_ventas']} días con movimiento):\n"
        f"• Ticket promedio por factura: "
        f"{_formatear_monto(avanzado['ticket_promedio'])}\n"
        f"• Promedio por día calendario ({avanzado['dias_rango']} días): "
        f"{_formatear_monto(avanzado['promedio_diario_calendario'])}\n"
        f"• Promedio por día con ventas: "
        f"{_formatear_monto(avanzado['promedio_diario_activo'])}" + nota,
        True,
    )


def _responder_consulta_multiple(
    deteccion: DeteccionIntent, pregunta: str, datos_catalogo: dict[str, Any]
) -> str:
    from app.services import estadisticas_ventas

    coincidencias = list(deteccion.productos)
    if not coincidencias and deteccion.producto is not None:
        coincidencias = [deteccion.producto]
    if not coincidencias:
        termino = deteccion.filtro_producto or "esa consulta"
        return (
            f"No encontré productos que coincidan con “{termino}” en la "
            "copia DBISAM."
        )
    prod = coincidencias[0]
    partes: list[str] = [f"Resumen de {prod['nombre']} ({prod['codigo']}):"]
    if "stock" in deteccion.subintenciones:
        if prod.get("stock") is None:
            partes.append("• Existencia: sin fila registrada (no confirma cero).")
        else:
            partes.append(
                f"• Existencia: {_cantidad(prod['stock'])} unidades registradas."
            )
    if "precio" in deteccion.subintenciones:
        partes.append(
            "• Precio: "
            + _formatear_detalle_precio(prod, datos_catalogo.get("tasa_paralelo"))
        )
    if "ventas" in deteccion.subintenciones:
        try:
            desde, hasta, periodo = obtener_rango_periodo_ventas(
                deteccion, pregunta
            )
            stats = estadisticas_ventas.obtener_estadisticas(
                desde, hasta, incluir_productos=True
            )
            unidades = next(
                (
                    p["unidades_netas"]
                    for p in stats.get("productos", [])
                    if p["codigo"].casefold() == prod["codigo"].casefold()
                ),
                0.0,
            )
            partes.append(
                f"• Ventas ({periodo}): {_unidades_netas_texto(unidades)}."
            )
        except ConsultaPeriodoInvalida as exc:
            partes.append(f"• Ventas: {exc}")
    if len(coincidencias) > 1:
        partes.append(
            f"(Hay {len(coincidencias)} referencias coincidentes; mostrando la primera.)"
        )
    return "\n".join(partes)


def _resolver_seguimiento_historial(
    pregunta: str,
    historial: list[dict[str, Any]] | None,
    productos: list[dict[str, Any]],
) -> tuple[str | None, str | None]:
    """Resuelve preguntas de seguimiento usando los turnos previos del chat."""
    if not historial:
        return None, None
    consulta = normalizar(pregunta)
    if re.search(r"\b(repetir|repitas|respuesta anterior)\b", consulta):
        for msg in reversed(historial):
            if msg.get("rol") == "asistente" and msg.get("contenido"):
                return None, str(msg["contenido"])
        return None, None

    es_segundo_mas_vendido = bool(
        re.match(r"^(y )?(el )?(segundo|2(?:do|da|o|a))\b", consulta)
        and re.search(r"\bmas vendid[oa]s?\b", consulta)
    )
    if es_segundo_mas_vendido:
        for msg in reversed(historial):
            if msg.get("rol") != "usuario":
                continue
            contenido = str(msg.get("contenido") or "")
            consulta_previa = normalizar(contenido)
            if not re.search(
                r"\b(mas vendid[oa]s?|mas se vendio|top|ranking)\b",
                consulta_previa,
            ):
                continue
            reformulada = re.sub(
                r"\bmas vendid[oa]s?\b",
                "segundo mas vendido",
                consulta_previa,
                count=1,
            )
            if reformulada != consulta_previa:
                return reformulada, None
        return None, None

    es_seguimiento_precio = bool(
        re.search(r"^(y )?(el |su )?(precio|cuesta|vale|iva)\b", consulta)
    )
    es_seguimiento_stock = bool(
        re.search(
            r"^(y )?(cuanto |el |su )?(stock|existencias?|unidades|queda|quedan)\b",
            consulta,
        )
    )
    es_seguimiento_proveedor = bool(
        re.search(r"^(y )?(el |su )?(proveedor|telefono|correo)\b", consulta)
    )
    es_primeros = bool(
        re.search(r"\b(primeros?\s+(cinco|5)|los primeros)\b", consulta)
    )
    es_y_ahora = consulta in {"y ahora", "ahora"}
    if not any(
        (
            es_seguimiento_precio,
            es_seguimiento_stock,
            es_seguimiento_proveedor,
            es_primeros,
            es_y_ahora,
        )
    ):
        return None, None

    # Buscar la última pregunta del usuario con un producto/entidad o lista.
    ultima_pregunta_usuario = None
    ultimo_producto = None
    ultimo_termino = None
    for msg in reversed(historial):
        if msg.get("rol") != "usuario":
            continue
        contenido = str(msg.get("contenido") or "")
        if not contenido:
            continue
        if ultima_pregunta_usuario is None:
            ultima_pregunta_usuario = contenido
        coincidencias = buscar_productos_confiables(contenido, productos)
        if coincidencias:
            if len(coincidencias) == 1:
                ultimo_producto = coincidencias[0]["codigo"]
            else:
                primarios, _ = extraer_terminos_producto(contenido)
                if primarios:
                    ultimo_termino = " ".join(primarios)
            break
        primarios, _ = extraer_terminos_producto(contenido)
        if primarios and ultimo_termino is None:
            ultimo_termino = " ".join(primarios)

    if es_primeros and ultima_pregunta_usuario:
        if ultimo_termino or ultimo_producto:
            objetivo = ultimo_producto or ultimo_termino
            return f"¿Tienen {objetivo}?", None
        return f"Top 5 {ultima_pregunta_usuario}", None
    if es_y_ahora and ultima_pregunta_usuario:
        return ultima_pregunta_usuario, None

    objetivo = ultimo_producto or ultimo_termino
    if not objetivo:
        return None, None
    if es_seguimiento_precio:
        return f"¿Cuál es el precio de {objetivo}?", None
    if es_seguimiento_stock:
        return f"¿Cuánto stock queda de {objetivo}?", None
    if es_seguimiento_proveedor:
        return f"¿Quién es el proveedor de {objetivo}?", None
    return None, None


def _datos_consultados(intencion: str) -> str:
    if intencion == INTENT_EXPORTACION_ADMIN_VENTAS_AYER:
        return "ventas por línea del día anterior y existencias actuales"
    if intencion in _INTENTS_VENTAS or intencion in INTENTS_EXPORTACION_VENTAS_LISTA:
        if intencion == "productos_vendidos_stock_periodo":
            return "ventas del período y existencias actuales"
        return "ventas del período consultado"
    if intencion == INTENT_EXPORTACION_VENTAS_STOCK_BAJO:
        return "ventas del período y existencias actuales"
    if intencion in {
        "precio_producto",
        "producto_mas_caro",
        "producto_mas_barato",
        "productos_rango_precio",
    }:
        return "lista de precios P01 e IVA vigentes en la copia DBISAM"
    if intencion in {"proveedores_lista", "proveedor_producto"}:
        return "proveedores del catálogo cargado y registros DBISAM"
    if intencion == "stock_producto_fecha":
        return "existencia actual y movimientos posteriores del espejo PostgreSQL"
    if intencion in {
        "compras_periodo",
        "ultima_compra_producto",
        "ultima_compra_proveedor",
        "proveedor_compra_periodo",
    }:
        return "compras vigentes del espejo PostgreSQL"
    if intencion in {
        "comparacion_ventas_periodos",
        "productos_sin_ventas_periodo",
        "ultima_venta",
        "venta_mas_alta_periodo",
        "venta_mas_baja_periodo",
        "ticket_promedio_periodo",
        "categoria_mas_vendida",
    }:
        return "ventas del período consultado"
    if intencion == "corte_datos":
        return "metadatos de corte de la copia DBISAM"
    return "catálogo de productos y existencias actuales"


_INTENTS_ANALITICA_VENTAS = frozenset(
    {
        "comparacion_ventas_periodos",
        "productos_sin_ventas_periodo",
        "ultima_venta",
        "venta_mas_alta_periodo",
        "venta_mas_baja_periodo",
        "ticket_promedio_periodo",
        "categoria_mas_vendida",
    }
)
_INTENTS_EXPORTACION_PERIODO = frozenset(
    _INTENTS_ANALITICA_VENTAS
    | {"compras_periodo", "proveedor_compra_periodo"}
)
INTENTS_EXPORTACION_RESPUESTA = frozenset(
    _INTENTS_ANALITICA_VENTAS
    | {
        "compras_periodo",
        "consulta_multiple_producto",
        "consultar_producto",
        "precio_producto",
        "producto_mas_caro",
        "producto_mas_barato",
        "productos_rango_precio",
        "proveedores_lista",
        "proveedor_compra_periodo",
        "proveedor_producto",
        "stock_producto_fecha",
        "ultima_compra_proveedor",
    }
)


def responder(
    pregunta: str,
    *,
    historial: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Clasifica una consulta y responde solo con datos de la copia DBISAM."""
    datos = _cargar_datos()
    if _es_pregunta_ventas_ayer_predeterminada(pregunta):
        return responder_ventas_administrativas(pregunta)
    consulta_efectiva = pregunta
    deteccion = detectar(consulta_efectiva, datos["productos"])
    seguimiento_sin_entidad = bool(
        deteccion is not None
        and (
            deteccion.clave == "producto_segundo_mas_vendido"
            or (
                deteccion.clave
                in {
                    "precio_producto",
                    "stock_producto",
                    "proveedor_producto",
                    "ultima_compra_producto",
                    "stock_producto_fecha",
                    "ventas_producto_periodo",
                    "ventas_producto_mes",
                    "ventas_producto_hoy",
                }
                and deteccion.producto is None
                and not deteccion.productos
                and deteccion.filtro_producto is None
                and deteccion.codigo_buscado is None
            )
        )
    )
    if historial and (deteccion is None or seguimiento_sin_entidad):
        reformulada, respuesta_repetida = _resolver_seguimiento_historial(
            pregunta, historial, datos["productos"]
        )
        if respuesta_repetida is not None:
            return {
                "intencion": "repetir_respuesta",
                "respuesta": respuesta_repetida,
                "fuente": ETIQUETA_FUENTE,
                "estadisticas_disponibles": False,
                "exportacion_disponible": False,
            }
        if reformulada is not None:
            consulta_efectiva = reformulada
            deteccion = detectar(consulta_efectiva, datos["productos"])
    fuente = ETIQUETA_FUENTE
    if deteccion is None:
        texto = (
            "No reconocí esa consulta. Puedo consultar catálogo, existencias "
            "registradas, precios e IVA, proveedores y ventas o compras por "
            "períodos (ayer, semana, mes, trimestre, año o fechas concretas); "
            "escribe «ayuda» para ver ejemplos."
        )
        texto = _anexar_preguntas_cercanas(texto, pregunta)
        intencion = "no_reconocida"
        exportacion_disponible = False
    elif deteccion.clave == "consulta_multiple_producto":
        intencion = deteccion.clave
        texto = _responder_consulta_multiple(
            deteccion, consulta_efectiva, datos
        )
        exportacion_disponible = (
            intencion_exportacion_excel(consulta_efectiva) is not None
            and bool(deteccion.producto or deteccion.productos)
        )
    elif deteccion.clave == "stock_producto_fecha":
        intencion = deteccion.clave
        hay_datos = False
        try:
            texto, hay_datos = _responder_stock_producto_fecha(
                deteccion, consulta_efectiva, datos
            )
        except ConsultaPeriodoInvalida as exc:
            texto = str(exc)
        exportacion_disponible = (
            intencion_exportacion_excel(consulta_efectiva) is not None
            and hay_datos
        )
    elif deteccion.clave == "ultima_compra_producto":
        intencion = deteccion.clave
        texto, _hay_datos = _responder_ultima_compra_producto(deteccion, datos)
        exportacion_disponible = False
    elif deteccion.clave == "ultima_compra_proveedor":
        intencion = deteccion.clave
        texto, hay_datos = _responder_ultima_compra_proveedor(deteccion, datos)
        exportacion_disponible = (
            intencion_exportacion_excel(consulta_efectiva) is not None
            and hay_datos
        )
    elif deteccion.clave == "proveedor_compra_periodo":
        intencion = deteccion.clave
        try:
            texto, hay_datos = _responder_proveedor_compra_periodo(
                deteccion, consulta_efectiva, datos
            )
        except ConsultaPeriodoInvalida as exc:
            texto = str(exc)
            exportacion_disponible = False
        else:
            exportacion_disponible = (
                intencion_exportacion_excel(consulta_efectiva) is not None
                and hay_datos
            )
    elif deteccion.clave == "compras_periodo":
        intencion = deteccion.clave
        try:
            texto, hay_datos = _responder_compras_periodo(
                deteccion, consulta_efectiva, datos
            )
        except ConsultaPeriodoInvalida as exc:
            texto = str(exc)
            exportacion_disponible = False
        else:
            exportacion_disponible = (
                intencion_exportacion_excel(consulta_efectiva) is not None
                and hay_datos
            )
    elif deteccion.clave in _INTENTS_ANALITICA_VENTAS:
        intencion = deteccion.clave
        try:
            texto, hay_datos = _responder_analitica_ventas(
                deteccion, consulta_efectiva, datos
            )
            exportacion_disponible = (
                intencion_exportacion_excel(consulta_efectiva) is not None
                and hay_datos
            )
        except ConsultaPeriodoInvalida as exc:
            texto = str(exc)
            exportacion_disponible = False
    elif es_intent_ventas(deteccion):
        intencion = deteccion.clave
        if intencion == "ventas_hoy" and "esta manana" in normalizar(
            consulta_efectiva
        ):
            intencion = "ventas_periodo"
        try:
            texto, _corte, hay_datos = _responder_ventas(
                deteccion, consulta_efectiva
            )
        except ConsultaPeriodoInvalida as exc:
            texto = str(exc)
            exportacion_disponible = False
        else:
            exportacion_disponible = (
                intencion_exportacion_excel(consulta_efectiva) is not None
                and hay_datos
            )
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
                        top_productos = sorted(
                            productos,
                            key=lambda prod: (
                                -prod["unidades_netas_vendidas"],
                                prod["nombre"].casefold(),
                                prod["codigo"],
                            ),
                        )[:5]
                        lineas_top = [
                            f"{indice}. {prod['nombre']} ({prod['codigo']}): "
                            f"{_unidades_netas_texto(prod['unidades_netas_vendidas'])}"
                            for indice, prod in enumerate(top_productos, start=1)
                        ]
                        texto = (
                            f"Encontré {len(productos)} "
                            f"{_nombre_cantidad_productos(len(productos))} con ventas netas "
                            f"positivas del {periodo}:\n"
                            + "\n".join(lineas_top)
                        )
                    if deteccion.clave == "productos_vendidos_stock_periodo":
                        texto += (
                            f" La existencia actual registrada está entre "
                            f"{_cantidad(deteccion.stock_minimo or 0)} y "
                            f"{_cantidad(deteccion.stock_maximo or 0)} unidades."
                        )
                    texto += "\nPuedes descargar el listado completo en Excel."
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
                texto += _nota_corte_datos(
                    datos, hasta=hasta, ventas_validas=len(productos)
                )
                exportacion_disponible = bool(productos)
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
        exportacion_disponible = cantidad > 0
    elif deteccion.clave in {
        "precio_producto",
        "producto_mas_caro",
        "producto_mas_barato",
        "productos_rango_precio",
    }:
        intencion = deteccion.clave
        texto = _responder_precios(deteccion, datos)
        exportacion_disponible = (
            intencion_exportacion_excel(consulta_efectiva) is not None
            and _hay_resultados_precio(deteccion, datos)
        )
    elif deteccion.clave in {"proveedores_lista", "proveedor_producto"}:
        intencion = deteccion.clave
        texto, hay_datos = _responder_proveedores(deteccion, datos)
        exportacion_disponible = (
            intencion_exportacion_excel(consulta_efectiva) is not None
            and hay_datos
        )
    else:
        texto = _responder_intent(deteccion, datos)
        intencion = deteccion.clave
        exportacion_disponible = (
            intencion_exportacion_excel(consulta_efectiva) is not None
        )
        if intencion == "listar_productos":
            exportacion_disponible = bool(datos["productos"])
        elif intencion in INTENTS_EXPORTACION_CATALOGO_FILTRADO:
            exportacion_disponible = bool(
                obtener_productos_catalogo_filtrados(deteccion)
            )
        elif intencion in {"producto_mas_stock", "producto_menos_stock"}:
            exportacion_disponible = any(
                producto["stock"] is not None
                for producto in datos["productos"]
            )

    if (
        consulta_efectiva != pregunta
        and intencion_exportacion_excel(pregunta) is None
    ):
        exportacion_disponible = False

    if (
        exportacion_disponible
        and intencion in INTENTS_EXPORTACION_RESPUESTA
        and "excel" not in texto.casefold()
    ):
        texto += "\nPuedes descargar este resultado en Excel."

    if intencion not in {
        "no_reconocida",
        "saludo_ayuda",
        "criterio_no_disponible",
        "stock_bajo",
        "corte_datos",
        "repetir_respuesta",
        "stock_producto_fecha",
    } and "Corte de la copia DBISAM:" not in texto:
        texto += _nota_corte_datos(datos)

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
                "¿Cuántas categorías hay?",
                "¿Qué marcas de productos manejan?",
                "¿Cuál es el corte de los datos?",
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
                "¿Cuál fue la venta más alta del mes?",
                "¿Cómo se comparan las ventas con el mes pasado?",
                "¿Cuál es el ticket promedio del mes?",
                "¿Qué productos no se han vendido en 90 días?",
                "¿Cuánto compramos este mes?",
                "¿Cuál fue la última venta registrada?",
            ],
        },
        {
            "nombre": "Compras",
            "preguntas": [
                "¿Cuál fue el último producto que compré a Hierro y Materiales de Abreu?",
                "¿Cuál ha sido la última cabilla que se ha comprado?",
                "¿Qué cantidad de cabilla de 7mm compré la última vez?",
                "¿Qué cantidad de cabilla de 10mm compré la última vez?",
                "¿Cuál fue la última compra registrada de sensa color?",
                "¿Cuánto compramos esta semana?",
                "¿Cuánto compramos este mes?",
                "¿Cuántas compras hubo este mes?",
                "¿Cuál fue la última compra registrada?",
                "¿Quién nos vende Cemento gris?",
                "¿A quién se le compró el 11/11/26?",
                "¿A quién le compraron cemento el último mes?",
                "¿Qué proveedor nos vendió cemento el último mes?",
                "¿A quién le compraron cabilla el mes pasado?",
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
                f"¿Cuánto cuesta el código {producto['codigo']}?",
                f"¿Quién es el proveedor del {producto['codigo']}?",
            ],
        },
    ]
    if incluir_administrativa:
        categorias.append(
            {
                "nombre": "Administrativa",
                "preguntas": [
                    PREGUNTA_ADMINISTRATIVA,
                    "Dame una lista de productos que se vendieron entre ayer y hoy",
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


_PALABRAS_IGNORADAS_SUGERENCIAS = frozenset(
    {
        "a",
        "al",
        "como",
        "cual",
        "cuales",
        "con",
        "de",
        "del",
        "dame",
        "donde",
        "el",
        "en",
        "es",
        "esta",
        "hay",
        "la",
        "las",
        "lo",
        "los",
        "me",
        "mi",
        "necesito",
        "para",
        "por",
        "que",
        "se",
        "su",
        "un",
        "una",
        "y",
    }
)


def _clave_termino_sugerencia(termino: str) -> str:
    if termino.startswith(("vend", "venta")):
        return "venta"
    if termino.startswith("compr"):
        return "compra"
    if termino.startswith(("producto", "articulo")):
        return "producto"
    if termino.startswith(("existencia", "stock")):
        return "stock"
    if termino.startswith(("precio", "cuest")):
        return "precio"
    return termino[:-1] if termino.endswith("s") else termino


def _preguntas_cercanas(
    pregunta: str,
    *,
    incluir_administrativa: bool = False,
) -> list[str]:
    terminos = {
        _clave_termino_sugerencia(termino)
        for termino in normalizar(pregunta).split()
        if len(termino) >= 3
        and termino not in _PALABRAS_IGNORADAS_SUGERENCIAS
    }
    if not terminos:
        return []

    coincidencias: list[tuple[int, int, str]] = []
    indice = 0
    for categoria in preguntas_sugeridas(
        incluir_administrativa=incluir_administrativa
    ):
        if (
            incluir_administrativa
            and categoria["nombre"] != "Administrativa"
        ):
            continue
        for sugerencia in categoria["preguntas"]:
            terminos_sugerencia = {
                _clave_termino_sugerencia(termino)
                for termino in normalizar(sugerencia).split()
                if len(termino) >= 3
                and termino not in _PALABRAS_IGNORADAS_SUGERENCIAS
            }
            puntaje = len(terminos.intersection(terminos_sugerencia))
            if puntaje:
                coincidencias.append((puntaje, indice, sugerencia))
            indice += 1

    coincidencias.sort(
        key=lambda coincidencia: (-coincidencia[0], coincidencia[1])
    )
    return [sugerencia for _puntaje, _indice, sugerencia in coincidencias[:3]]


def _anexar_preguntas_cercanas(
    respuesta: str,
    pregunta: str,
    *,
    incluir_administrativa: bool = False,
) -> str:
    sugerencias = _preguntas_cercanas(
        pregunta,
        incluir_administrativa=incluir_administrativa,
    )
    if not sugerencias:
        return respuesta
    return (
        respuesta
        + "\n\nQuizás estas preguntas se acercan a lo que buscas:\n"
        + "\n".join(f"- {sugerencia}" for sugerencia in sugerencias)
    )
