"""Lectura de estadisticas y detalle de ventas desde el espejo PostgreSQL."""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from datetime import date
from typing import Any

from app.db.session import consultar_todos, consultar_uno
from app.services import chat_dbisam
from app.services.ventas_precios import (
    normalizar_precios_usd,
    numero,
    numero_opcional,
    porcentajes_historicos_venta,
)

TIPO_OPERACION_VENTA = 11
TIPO_OPERACION_DEVOLUCION = 12
TIPO_OPERACION_COMPRA = 6
ESTADO_VIGENTE = 1
FUENTE_POSTGRES = "PostgreSQL · espejo DBISAM"


def obtener_metadatos_ventas() -> dict[str, Any]:
    """Construye los metadatos de corte a partir de dbisam_sync_estado."""
    fila = consultar_uno(
        """
        SELECT ultimo_resultado, ultima_carga
          FROM dbisam_sync_estado
         WHERE tabla = 'ventas'
        """,
        rag=True,
    )
    if not fila or fila["ultima_carga"] is None:
        return {
            "estado": "no_disponible",
            "fecha_actualizacion": None,
            "antiguedad_segundos": None,
        }

    ultima_carga: dt.datetime = fila["ultima_carga"]
    ultimo_resultado = fila["ultimo_resultado"]
    if ultimo_resultado == "ok":
        estado = "disponible"
    elif ultimo_resultado in {"parcial", "error"}:
        estado = "desactualizada"
    else:
        estado = "no_disponible"

    ahora = dt.datetime.now(dt.timezone.utc)
    if ultima_carga.tzinfo is None:
        ultima_carga = ultima_carga.replace(tzinfo=dt.timezone.utc)
    antiguedad = max(0, int((ahora - ultima_carga).total_seconds()))
    return {
        "estado": estado,
        "fecha_actualizacion": ultima_carga.isoformat(),
        "antiguedad_segundos": antiguedad,
    }


def _construir_nota_ventas(snapshot: dict[str, Any]) -> str:
    nota = (
        "Fuente: espejo PostgreSQL (última sincronización). La fecha proviene de "
        "FDI_FECHAOPERACION y el total neto de FTI_TOTALNETO; este no equivale al "
        "dinero cobrado. Se excluyen operaciones tipo 11 registradas en Anulaciones; "
        "los rankings incluyen productos con unidades netas positivas."
    )
    if snapshot["estado"] == "desactualizada":
        nota += " Aviso: falló el último refresco de sincronización."
    elif (
        snapshot["antiguedad_segundos"] is not None
        and snapshot["antiguedad_segundos"] > 86_400
    ):
        nota += " Aviso: la última sincronización tiene más de 24 horas."
    return nota


def obtener_estadisticas(
    desde: date,
    hasta: date,
    *,
    incluir_productos: bool = False,
) -> dict[str, Any]:
    from app.services.estadisticas_ventas import (
        _agrupar_por,
        _seleccionar_agrupacion,
        _siguiente_periodo,
        validar_rango,
    )

    validar_rango(desde, hasta)
    agrupacion = _seleccionar_agrupacion(desde, hasta)
    resumen_fila = consultar_uno(
        """
        WITH ventas_vigentes AS (
            SELECT v.id_operacion, v.tipo, v.total_neto, v.fecha_operacion
              FROM dbisam_venta v
             WHERE v.tipo IN (11, 12)
               AND v.estado = 1
               AND v.visible
               AND v.presente_origen
               AND v.fecha_operacion BETWEEN %s AND %s
               AND EXISTS (
                   SELECT 1
                     FROM dbisam_venta_linea l
                    WHERE l.id_operacion = v.id_operacion
                      AND l.tipo_operacion = v.tipo
                      AND l.estado = 1
                      AND l.presente_origen
               )
               AND NOT EXISTS (
                   SELECT 1
                     FROM dbisam_anulacion a
                    WHERE a.documento = v.documento
                      AND a.documento <> ''
                      AND a.tipo = v.tipo
                      AND a.fecha_emision = v.fecha_emision
                      AND a.presente_origen
               )
        ),
        unidades AS (
            SELECT l.id_operacion, l.tipo_operacion, SUM(l.cantidad) AS unidades
              FROM dbisam_venta_linea l
              JOIN ventas_vigentes v
                ON v.id_operacion = l.id_operacion
               AND v.tipo = l.tipo_operacion
             WHERE l.tipo_operacion IN (11, 12)
               AND l.estado = 1
               AND l.presente_origen
             GROUP BY l.id_operacion, l.tipo_operacion
        )
        SELECT COUNT(*) FILTER (WHERE v.tipo = 11) AS ventas_validas,
               COALESCE(SUM(CASE WHEN v.tipo = 12 THEN -v.total_neto ELSE v.total_neto END), 0) AS total_neto,
               COALESCE(SUM(CASE WHEN v.tipo = 12 THEN -u.unidades ELSE u.unidades END), 0) AS unidades_netas
          FROM ventas_vigentes v
          LEFT JOIN unidades u
            ON u.id_operacion = v.id_operacion
           AND u.tipo_operacion = v.tipo
        """,
        (desde, hasta),
        rag=True,
    )

    ventas_validas = int(resumen_fila["ventas_validas"]) if resumen_fila else 0
    total_neto = float(resumen_fila["total_neto"]) if resumen_fila else 0.0
    unidades_netas = float(resumen_fila["unidades_netas"]) if resumen_fila else 0.0

    # Tendencia por dia y agregacion en Python para respetar _agrupar_por
    filas_tendencia = consultar_todos(
        """
        WITH ventas_vigentes AS (
            SELECT v.id_operacion, v.tipo, v.total_neto, v.fecha_operacion
              FROM dbisam_venta v
             WHERE v.tipo IN (11, 12)
               AND v.estado = 1
               AND v.visible
               AND v.presente_origen
               AND v.fecha_operacion BETWEEN %s AND %s
               AND EXISTS (
                   SELECT 1 FROM dbisam_venta_linea l
                    WHERE l.id_operacion = v.id_operacion
                      AND l.tipo_operacion = v.tipo
                      AND l.estado = 1
                      AND l.presente_origen
               )
               AND NOT EXISTS (
                   SELECT 1 FROM dbisam_anulacion a
                    WHERE a.documento = v.documento
                      AND a.documento <> ''
                      AND a.tipo = v.tipo
                      AND a.fecha_emision = v.fecha_emision
                      AND a.presente_origen
               )
        ),
        unidades_dia AS (
            SELECT v.fecha_operacion,
                   SUM(CASE WHEN l.tipo_operacion = 12 THEN -l.cantidad ELSE l.cantidad END) AS unidades
              FROM dbisam_venta_linea l
              JOIN ventas_vigentes v
                ON v.id_operacion = l.id_operacion
               AND v.tipo = l.tipo_operacion
             WHERE l.tipo_operacion IN (11, 12)
               AND l.estado = 1
               AND l.presente_origen
             GROUP BY v.fecha_operacion
        ),
        ventas_dia AS (
            SELECT fecha_operacion,
                   SUM(CASE WHEN tipo = 12 THEN -total_neto ELSE total_neto END) AS total_neto
              FROM ventas_vigentes
             GROUP BY fecha_operacion
        )
        SELECT vd.fecha_operacion,
               vd.total_neto,
               COALESCE(ud.unidades, 0) AS unidades
          FROM ventas_dia vd
          LEFT JOIN unidades_dia ud ON ud.fecha_operacion = vd.fecha_operacion
        """,
        (desde, hasta),
        rag=True,
    )
    ventas_por_periodo: defaultdict[date, float] = defaultdict(float)
    unidades_por_periodo: defaultdict[date, float] = defaultdict(float)
    for fila in filas_tendencia:
        p = _agrupar_por(fila["fecha_operacion"], agrupacion)
        ventas_por_periodo[p] += float(fila["total_neto"] or 0)
        unidades_por_periodo[p] += float(fila["unidades"] or 0)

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

    # Unidades por producto vendido
    filas_productos = consultar_todos(
        """
        WITH lineas AS (
            SELECT l.codigo, SUM(l.cantidad) AS unidades
              FROM dbisam_venta_linea l
              JOIN dbisam_venta v
                ON v.id_operacion = l.id_operacion
               AND v.tipo = l.tipo_operacion
             WHERE l.tipo_operacion = 11
               AND l.estado = 1
               AND l.presente_origen
               AND v.tipo = 11
               AND v.estado = 1
               AND v.visible
               AND v.presente_origen
               AND v.fecha_operacion BETWEEN %s AND %s
               AND NOT EXISTS (
                   SELECT 1 FROM dbisam_anulacion a
                    WHERE a.documento = v.documento
                      AND a.documento <> ''
                      AND a.tipo = 11
                      AND a.fecha_emision = v.fecha_emision
                      AND a.presente_origen
               )
             GROUP BY l.codigo
            HAVING SUM(l.cantidad) > 0
        )
        SELECT l.codigo,
               COALESCE(NULLIF(p.descripcion, ''),
                        'Producto sin catálogo (' || l.codigo || ')') AS nombre,
               l.unidades
          FROM lineas l
          LEFT JOIN dbisam_producto p
            ON p.codigo = l.codigo AND p.presente_origen
        """,
        (desde, hasta),
        rag=True,
    )
    productos_vendidos = [
        {
            "codigo": f["codigo"],
            "nombre": f["nombre"],
            "unidades_netas": round(float(f["unidades"]), 2),
        }
        for f in filas_productos
    ]
    ordenar_nombre = lambda item: (item["nombre"].casefold(), item["codigo"])
    mas_vendidos = sorted(
        productos_vendidos,
        key=lambda item: (-item["unidades_netas"], *ordenar_nombre(item)),
    )[:5]
    menos_vendidos = sorted(
        productos_vendidos,
        key=lambda item: (item["unidades_netas"], *ordenar_nombre(item)),
    )[:5]

    sin_ventas_fila = consultar_uno(
        """
        SELECT COUNT(*) AS cantidad
          FROM dbisam_producto p
         WHERE p.presente_origen
           AND COALESCE((
                SELECT SUM(l.cantidad)
                  FROM dbisam_venta_linea l
                  JOIN dbisam_venta v
                    ON v.id_operacion = l.id_operacion
                   AND v.tipo = l.tipo_operacion
                 WHERE l.codigo = p.codigo
                   AND l.tipo_operacion = 11
                   AND l.estado = 1
                   AND l.presente_origen
                   AND v.tipo = 11
                   AND v.estado = 1
                   AND v.visible
                   AND v.presente_origen
                   AND v.fecha_operacion BETWEEN %s AND %s
                   AND NOT EXISTS (
                       SELECT 1 FROM dbisam_anulacion a
                        WHERE a.documento = v.documento
                          AND a.documento <> ''
                          AND a.tipo = 11
                          AND a.fecha_emision = v.fecha_emision
                          AND a.presente_origen
                   )
           ), 0) <= 0
        """,
        (desde, hasta),
        rag=True,
    )
    productos_sin_ventas = int(sin_ventas_fila["cantidad"]) if sin_ventas_fila else 0

    snapshot = obtener_metadatos_ventas()
    resultado: dict[str, Any] = {
        "desde": desde,
        "hasta": hasta,
        "agrupacion": agrupacion,
        "resumen": {
            "total_neto": round(total_neto, 2),
            "ventas_validas": ventas_validas,
            "unidades_netas": round(unidades_netas, 2),
            "promedio_neto": round(
                total_neto / ventas_validas if ventas_validas else 0, 2
            ),
            "productos_sin_ventas": productos_sin_ventas,
        },
        "tendencia": periodos,
        "mas_vendidos": mas_vendidos,
        "menos_vendidos": menos_vendidos,
        "fuente": FUENTE_POSTGRES,
        "snapshot": snapshot,
        "nota": _construir_nota_ventas(snapshot),
    }

    if incluir_productos:
        unidades_map = {f["codigo"]: float(f["unidades"]) for f in filas_productos}
        catalogo = consultar_todos(
            """
            SELECT codigo,
                   COALESCE(NULLIF(descripcion, ''), 'Producto ' || codigo) AS nombre
              FROM dbisam_producto
             WHERE presente_origen
            """,
            rag=True,
        )
        resultado["productos"] = [
            {
                "codigo": f["codigo"],
                "nombre": f["nombre"],
                "unidades_netas": round(unidades_map.get(f["codigo"], 0.0), 2),
            }
            for f in sorted(
                catalogo,
                key=lambda item: (item["nombre"].casefold(), item["codigo"]),
            )
        ]

    return resultado


def obtener_ventas_detalladas_periodo(
    desde: date,
    hasta: date,
) -> list[dict[str, Any]]:
    from app.services.estadisticas_ventas import validar_rango

    validar_rango(desde, hasta)
    filas = consultar_todos(
        """
        SELECT l.fecha_operacion AS fecha_venta,
               v.documento,
               l.codigo,
               p.codigo AS p_codigo,
               COALESCE(NULLIF(p.descripcion, ''), 'Producto ' || l.codigo) AS nombre,
               l.cantidad AS cantidad_vendida,
               stock.stock AS cantidad_actual,
               COALESCE(stock.filas, 0) AS filas_existencia,
               l.precio_con_descuento AS precio_final_bruto,
               l.precio_sin_descuento AS precio_sin_descuento_historico,
               l.costo_actual_ext AS costo_historico,
               v.factor_referencia,
               pr.costo_actual_ext,
               pr.p01_sin_impuesto,
               pr.p01_total_ext
          FROM dbisam_venta_linea l
          JOIN dbisam_venta v
            ON v.id_operacion = l.id_operacion
           AND v.tipo = l.tipo_operacion
          LEFT JOIN dbisam_producto p
            ON p.codigo = l.codigo AND p.presente_origen
          LEFT JOIN dbisam_precio pr
            ON pr.codigo = l.codigo AND pr.presente_origen
          LEFT JOIN (
                SELECT codigo,
                       COUNT(*) AS filas,
                       CASE
                           WHEN COUNT(*) FILTER (WHERE existencia IS NULL) > 0 THEN NULL
                           ELSE MAX(existencia)
                       END AS stock
                  FROM dbisam_existencia
                 WHERE presente_origen
                 GROUP BY codigo
          ) stock ON stock.codigo = l.codigo
         WHERE l.tipo_operacion = 11
           AND l.estado = 1
           AND l.presente_origen
           AND v.tipo = 11
           AND v.estado = 1
           AND v.visible
           AND v.presente_origen
           AND v.fecha_operacion BETWEEN %s AND %s
           AND NOT EXISTS (
               SELECT 1 FROM dbisam_anulacion a
                WHERE a.documento = v.documento
                  AND a.documento <> ''
                  AND a.tipo = 11
                  AND a.fecha_emision = v.fecha_emision
                  AND a.presente_origen
           )
           AND l.cantidad > 0
         ORDER BY l.id_linea
        """,
        (desde, hasta),
        rag=True,
    )

    resultado: list[dict[str, Any]] = []
    for fila in filas:
        if int(fila["filas_existencia"]) > 1:
            raise chat_dbisam.FuenteDBISAMNoDisponible(
                "SinvDep contiene filas duplicadas de existencia para un mismo producto."
            )
        if not fila["codigo"] or fila["p_codigo"] is None:
            continue

        cantidad = numero(fila["cantidad_vendida"], "FDI_CANTIDAD")
        precio_final_bruto = numero(
            fila["precio_final_bruto"], "FDI_PRECIOCONDESCUENTO"
        )
        factor_ref = numero_opcional(
            fila["factor_referencia"], "FTI_FACTORREFERENCIA"
        )
        precio_sin_descuento_bruto = numero_opcional(
            fila["precio_sin_descuento_historico"],
            "FDI_PRECIOSINDESCUENTO",
        )
        precio_sin_descuento_historico = None
        if (
            precio_sin_descuento_bruto is not None
            and precio_sin_descuento_bruto > 0
        ):
            precio_sin_descuento_historico, _, _ = normalizar_precios_usd(
                precio_sin_descuento_bruto,
                fila["p01_sin_impuesto"],
                fila["p01_total_ext"],
                factor_ref,
            )
        precio_final, precio_lista, precio_final_es_usd = normalizar_precios_usd(
            precio_final_bruto,
            fila["p01_sin_impuesto"],
            fila["p01_total_ext"],
            factor_ref,
        )
        if precio_final <= 0:
            continue

        precio_unidad_bcv_dbisam = numero_opcional(
            fila["p01_total_ext"], "FIC_P01PRECIOTOTALEXT"
        )
        if precio_unidad_bcv_dbisam is not None and precio_unidad_bcv_dbisam <= 0:
            precio_unidad_bcv_dbisam = None

        costo_actual_ext = numero_opcional(
            fila["costo_actual_ext"], "FIC_COSTOACTEXTRANJERO"
        )
        if costo_actual_ext is not None and costo_actual_ext <= 0:
            costo_actual_ext = None
        costo_historico = numero_opcional(
            fila["costo_historico"], "FDI_COSTOACTUALEXT"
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
        cantidad_actual = (
            float(fila["cantidad_actual"])
            if fila["cantidad_actual"] is not None
            else None
        )
        descuento = (
            0.0
            if precio_lista is None
            else (precio_lista - precio_final) / precio_lista
        )
        resultado.append(
            {
                "fecha_venta": fila["fecha_venta"],
                "documento": (fila["documento"] or "").strip(),
                "codigo": fila["codigo"],
                "nombre": fila["nombre"],
                "cantidad_vendida": cantidad,
                "cantidad_actual": cantidad_actual,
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


def obtener_resumen_ventas_avanzado(desde: date, hasta: date) -> dict[str, Any]:
    from app.services.estadisticas_ventas import validar_rango

    validar_rango(desde, hasta)
    ultima_fila = consultar_uno(
        """
        SELECT v.id_operacion, v.documento, v.total_neto, v.fecha_operacion
          FROM dbisam_venta v
         WHERE v.tipo = 11
           AND v.estado = 1
           AND v.visible
           AND v.presente_origen
           AND v.fecha_operacion IS NOT NULL
           AND EXISTS (
               SELECT 1 FROM dbisam_venta_linea l
                WHERE l.id_operacion = v.id_operacion
                  AND l.tipo_operacion = v.tipo
                  AND l.estado = 1
                  AND l.presente_origen
           )
           AND NOT EXISTS (
               SELECT 1 FROM dbisam_anulacion a
                WHERE a.documento = v.documento
                  AND a.documento <> ''
                  AND a.tipo = v.tipo
                  AND a.fecha_emision = v.fecha_emision
                  AND a.presente_origen
           )
         ORDER BY v.fecha_operacion DESC, v.id_operacion DESC
         LIMIT 1
        """,
        rag=True,
    )
    ultima_fecha_copia = ultima_fila["fecha_operacion"] if ultima_fila else None
    ultima_venta_global = (
        {
            "documento": (ultima_fila["documento"] or "").strip(),
            "fecha": ultima_fecha_copia,
            "total_neto": round(float(ultima_fila["total_neto"] or 0), 2),
        }
        if ultima_fila
        else None
    )

    filas = consultar_todos(
        """
        SELECT v.id_operacion, v.tipo, v.documento, v.total_neto, v.fecha_operacion
          FROM dbisam_venta v
         WHERE v.tipo IN (11, 12)
           AND v.estado = 1
           AND v.visible
           AND v.presente_origen
           AND v.fecha_operacion BETWEEN %s AND %s
           AND EXISTS (
               SELECT 1 FROM dbisam_venta_linea l
                WHERE l.id_operacion = v.id_operacion
                  AND l.tipo_operacion = v.tipo
                  AND l.estado = 1
                  AND l.presente_origen
           )
           AND NOT EXISTS (
               SELECT 1 FROM dbisam_anulacion a
                WHERE a.documento = v.documento
                  AND a.documento <> ''
                  AND a.tipo = v.tipo
                  AND a.fecha_emision = v.fecha_emision
                  AND a.presente_origen
           )
        """,
        (desde, hasta),
        rag=True,
    )

    ventas_rango = [
        {
            "id": int(f["id_operacion"]),
            "documento": (f["documento"] or "").strip(),
            "fecha": f["fecha_operacion"],
            "total_neto": round(float(f["total_neto"] or 0), 2),
        }
        for f in filas
        if int(f["tipo"]) == 11
    ]
    total_devoluciones = sum(
        float(f["total_neto"] or 0)
        for f in filas
        if int(f["tipo"]) == 12
    )
    dias_con_ventas = {v["fecha"] for v in ventas_rango}
    total_periodo = round(
        sum(v["total_neto"] for v in ventas_rango) - total_devoluciones, 2
    )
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
    """Estima el stock al cierre de ``fecha_objetivo`` revirtiendo movimientos posteriores."""
    if not codigos:
        return {}
    filas = consultar_todos(
        """
        WITH prods AS (
            SELECT unnest(%s::varchar[]) AS codigo
        ),
        stock_actual AS (
            SELECT e.codigo,
                   COALESCE(SUM(e.existencia), 0) AS existencia
              FROM dbisam_existencia e
              JOIN prods p ON p.codigo = e.codigo
             WHERE e.presente_origen
             GROUP BY e.codigo
        ),
        mov_ventas AS (
            SELECT l.codigo,
                   COALESCE(SUM(CASE WHEN l.tipo_operacion = 12 THEN -l.cantidad ELSE l.cantidad END), 0) AS neto_vendido
              FROM dbisam_venta_linea l
              JOIN dbisam_venta v
                ON v.id_operacion = l.id_operacion
               AND v.tipo = l.tipo_operacion
              JOIN prods p ON p.codigo = l.codigo
             WHERE l.tipo_operacion IN (11, 12)
               AND l.estado = 1
               AND l.presente_origen
               AND v.tipo IN (11, 12)
               AND v.estado = 1
               AND v.visible
               AND v.presente_origen
               AND v.fecha_operacion > %s
               AND NOT EXISTS (
                   SELECT 1 FROM dbisam_anulacion a
                    WHERE a.documento = v.documento
                      AND a.documento <> ''
                      AND a.tipo = v.tipo
                      AND a.fecha_emision = v.fecha_emision
                      AND a.presente_origen
               )
             GROUP BY l.codigo
        ),
        mov_compras AS (
            SELECT c.codigo,
                   COALESCE(SUM(c.cantidad), 0) AS comprado
              FROM dbisam_compra_linea c
              LEFT JOIN dbisam_venta v
                ON v.id_operacion = c.id_operacion
               AND v.tipo = c.tipo_operacion
              JOIN prods p ON p.codigo = c.codigo
             WHERE c.presente_origen
               AND (c.estado IS NULL OR c.estado = 1)
               AND COALESCE(c.fecha_operacion, v.fecha_emision) > %s
             GROUP BY c.codigo
        )
        SELECT p.codigo,
               sa.existencia AS stock_actual,
               COALESCE(mv.neto_vendido, 0) AS vendido_posterior,
               COALESCE(mc.comprado, 0) AS comprado_posterior
          FROM prods p
          LEFT JOIN stock_actual sa ON sa.codigo = p.codigo
          LEFT JOIN mov_ventas mv ON mv.codigo = p.codigo
          LEFT JOIN mov_compras mc ON mc.codigo = p.codigo
        """,
        (list(codigos), fecha_objetivo, fecha_objetivo),
        rag=True,
    )
    resultado: dict[str, dict[str, float]] = {}
    for f in filas:
        if f["stock_actual"] is None:
            continue
        actual = float(f["stock_actual"])
        vendido = float(f["vendido_posterior"] or 0)
        comprado = float(f["comprado_posterior"] or 0)
        estimado = actual + vendido - comprado
        resultado[f["codigo"]] = {
            "stock_actual": round(actual, 2),
            "vendido_posterior": round(vendido, 2),
            "comprado_posterior": round(comprado, 2),
            "stock_fecha": round(estimado, 2),
        }
    return resultado


def contar_facturas_filtradas(
    desde: date,
    hasta: date,
    codigos: tuple[str, ...],
) -> dict[str, Any]:
    """Cuenta facturas vigentes en el rango que incluyen alguno de los códigos."""
    from app.services.estadisticas_ventas import validar_rango

    validar_rango(desde, hasta)
    if not codigos:
        return {"facturas": 0, "unidades_netas": 0.0}
    fila = consultar_uno(
        """
        WITH ventas_vigentes AS (
            SELECT v.id_operacion, v.tipo
              FROM dbisam_venta v
             WHERE v.tipo = 11
               AND v.estado = 1
               AND v.visible
               AND v.presente_origen
               AND v.fecha_operacion BETWEEN %s AND %s
               AND NOT EXISTS (
                   SELECT 1 FROM dbisam_anulacion a
                    WHERE a.documento = v.documento
                      AND a.documento <> ''
                      AND a.tipo = 11
                      AND a.fecha_emision = v.fecha_emision
                      AND a.presente_origen
               )
        )
        SELECT COUNT(DISTINCT l.id_operacion) AS facturas,
               COALESCE(SUM(l.cantidad), 0) AS unidades_netas
          FROM dbisam_venta_linea l
          JOIN ventas_vigentes v
            ON v.id_operacion = l.id_operacion
           AND v.tipo = l.tipo_operacion
         WHERE l.tipo_operacion = 11
           AND l.estado = 1
           AND l.presente_origen
           AND l.codigo = ANY(%s)
        """,
        (desde, hasta, list(codigos)),
        rag=True,
    )
    return {
        "facturas": int(fila["facturas"]) if fila else 0,
        "unidades_netas": round(float(fila["unidades_netas"] or 0), 2) if fila else 0.0,
    }


def obtener_ultima_compra_producto(codigos: tuple[str, ...]) -> dict[str, Any]:
    """Busca la última compra registrada en PostgreSQL para los códigos dados."""
    if not codigos:
        return {"registro": None, "lineas_totales": 0, "cabeceras_compra": 0}
    fila = consultar_uno(
        """
        SELECT c.id_operacion,
               c.documento,
               COALESCE(c.fecha_operacion, v.fecha_emision) AS fecha,
               c.codigo,
               COALESCE(NULLIF(p.descripcion, ''), c.codigo) AS descripcion,
               c.cantidad,
               c.costo_actual_ext,
               c.precio_con_descuento,
               COALESCE(
                   NULLIF(pr_exacto.descripcion, ''),
                   NULLIF(c.codigo_proveedor, ''),
                   (SELECT string_agg(DISTINCT pr.descripcion, ', ' ORDER BY pr.descripcion)
                      FROM dbisam_producto_proveedor pp
                      JOIN dbisam_proveedor pr
                        ON pr.codigo = pp.codigo_proveedor
                       AND pr.presente_origen
                     WHERE pp.codigo_producto = c.codigo
                       AND pp.presente_origen),
                   ''
               ) AS proveedor
          FROM dbisam_compra_linea c
          LEFT JOIN dbisam_venta v
            ON v.id_operacion = c.id_operacion
           AND v.tipo = c.tipo_operacion
          LEFT JOIN dbisam_producto p
            ON p.codigo = c.codigo
           AND p.presente_origen
          LEFT JOIN dbisam_proveedor pr_exacto
            ON pr_exacto.codigo = c.codigo_proveedor
           AND pr_exacto.presente_origen
         WHERE c.presente_origen
           AND (c.estado IS NULL OR c.estado = 1)
           AND c.codigo = ANY(%s)
         ORDER BY COALESCE(c.fecha_operacion, v.fecha_emision) DESC NULLS LAST,
                  c.id_operacion DESC,
                  c.id_linea DESC
         LIMIT 1
        """,
        (list(codigos),),
        rag=True,
    )
    if fila is not None:
        return {
            "registro": {
                "codigo": fila["codigo"],
                "descripcion": fila["descripcion"],
                "documento": (fila["documento"] or "").strip(),
                "fecha": fila["fecha"],
                "cantidad": round(float(fila["cantidad"] or 0), 2),
                "costo_ext": float(fila["costo_actual_ext"])
                if fila["costo_actual_ext"] is not None
                else None,
                "precio_con_descuento": float(fila["precio_con_descuento"])
                if fila["precio_con_descuento"] is not None
                else None,
                "proveedor": (fila["proveedor"] or "").strip() or None,
            },
            "lineas_totales": 1,
            "cabeceras_compra": 1,
        }
    estado = consultar_uno(
        """
        SELECT (SELECT COUNT(*) FROM dbisam_compra_linea WHERE presente_origen) AS lineas,
               (SELECT COUNT(*) FROM dbisam_venta WHERE tipo = 6 AND presente_origen) AS cabeceras
        """,
        rag=True,
    )
    return {
        "registro": None,
        "lineas_totales": int(estado["lineas"]) if estado else 0,
        "cabeceras_compra": int(estado["cabeceras"]) if estado else 0,
    }


def obtener_estadisticas_compras(desde: date, hasta: date) -> dict[str, Any]:
    from app.services.estadisticas_ventas import validar_rango

    validar_rango(desde, hasta)
    ultima_fila = consultar_uno(
        """
        SELECT v.id_operacion, v.documento, v.total_neto,
               COALESCE(v.fecha_operacion, v.fecha_emision) AS fecha_compra
          FROM dbisam_venta v
         WHERE v.tipo = 6
           AND v.estado = 1
           AND v.visible
           AND v.presente_origen
           AND COALESCE(v.fecha_operacion, v.fecha_emision) IS NOT NULL
         ORDER BY COALESCE(v.fecha_operacion, v.fecha_emision) DESC,
                  v.id_operacion DESC
         LIMIT 1
        """,
        rag=True,
    )
    ultima_fecha_compra = ultima_fila["fecha_compra"] if ultima_fila else None
    ultima_compra = (
        {
            "documento": (ultima_fila["documento"] or "").strip(),
            "fecha": ultima_fecha_compra,
            "total_neto": round(float(ultima_fila["total_neto"] or 0), 2),
        }
        if ultima_fila
        else None
    )

    resumen = consultar_uno(
        """
        WITH compras_vigentes AS (
            SELECT v.id_operacion, v.tipo, v.total_neto
              FROM dbisam_venta v
             WHERE v.tipo = 6
               AND v.estado = 1
               AND v.visible
               AND v.presente_origen
               AND COALESCE(v.fecha_operacion, v.fecha_emision) BETWEEN %s AND %s
        ),
        unidades AS (
            SELECT l.id_operacion, l.tipo_operacion, SUM(l.cantidad) AS unidades
              FROM dbisam_compra_linea l
              JOIN compras_vigentes c
                ON c.id_operacion = l.id_operacion
               AND c.tipo = l.tipo_operacion
             WHERE l.estado = 1
               AND l.presente_origen
             GROUP BY l.id_operacion, l.tipo_operacion
        )
        SELECT COUNT(*) AS compras_validas,
               COALESCE(SUM(c.total_neto), 0) AS total_neto,
               COALESCE(SUM(u.unidades), 0) AS unidades
          FROM compras_vigentes c
          LEFT JOIN unidades u
            ON u.id_operacion = c.id_operacion
           AND u.tipo_operacion = c.tipo
        """,
        (desde, hasta),
        rag=True,
    )
    return {
        "desde": desde,
        "hasta": hasta,
        "compras_validas": int(resumen["compras_validas"]) if resumen else 0,
        "total_neto": round(float(resumen["total_neto"]) if resumen else 0.0, 2),
        "unidades": round(float(resumen["unidades"]) if resumen else 0.0, 2),
        "ultima_compra": ultima_compra,
        "ultima_fecha_compra": ultima_fecha_compra,
    }
