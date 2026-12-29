"""Lectura de estadisticas y detalle de ventas desde el espejo PostgreSQL."""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from datetime import date
from typing import Any

from app.db.session import consultar_todos, consultar_uno
from app.services import chat_dbisam
from app.services.chat_intents import normalizar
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
    ventas_por_dia: dict[date, float] = {}
    unidades_por_periodo: defaultdict[date, float] = defaultdict(float)
    for fila in filas_tendencia:
        fecha_venta = fila["fecha_operacion"]
        total_diario = float(fila["total_neto"] or 0)
        p = _agrupar_por(fecha_venta, agrupacion)
        ventas_por_dia[fecha_venta] = total_diario
        ventas_por_periodo[p] += total_diario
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
        "totales_por_dia": [
            {"fecha": fecha, "total_neto": total}
            for fecha, total in sorted(ventas_por_dia.items())
        ],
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
               v.cliente,
               v.usuario,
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
                "cliente": (fila.get("cliente") or "").strip(),
                "usuario": (fila.get("usuario") or "").strip(),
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
                "factor_referencia": factor_ref,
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


_PALABRAS_IGNORADAS_PROVEEDOR = frozenset(
    {
        "a",
        "al",
        "c",
        "ca",
        "cia",
        "compania",
        "de",
        "del",
        "e",
        "el",
        "empresa",
        "en",
        "la",
        "las",
        "los",
        "para",
        "por",
        "proveedor",
        "proveedores",
        "rl",
        "s",
        "sa",
        "senor",
        "senora",
        "un",
        "una",
        "y",
    }
)
_UMBRAL_PROVEEDOR = 0.82
_MARGEN_PROVEEDOR = 0.05
_MAX_SUGERENCIAS_PROVEEDOR = 3


def _tokens_proveedor(texto: str) -> list[str]:
    return [
        token
        for token in normalizar(texto).split()
        if len(token) > 1 and token not in _PALABRAS_IGNORADAS_PROVEEDOR
    ]


def _distancia_edicion(a: str, b: str) -> int:
    if a == b:
        return 0
    if len(a) < len(b):
        a, b = b, a
    anterior = list(range(len(b) + 1))
    for indice, caracter_a in enumerate(a, 1):
        actual = [indice]
        for posicion, caracter_b in enumerate(b, 1):
            actual.append(
                min(
                    anterior[posicion] + 1,
                    actual[posicion - 1] + 1,
                    anterior[posicion - 1] + (caracter_a != caracter_b),
                )
            )
        anterior = actual
    return anterior[-1]


def _similitud_texto(a: str, b: str) -> float:
    if a == b:
        return 1.0
    if not a or not b:
        return 0.0
    return 1.0 - _distancia_edicion(a, b) / max(len(a), len(b))


def puntaje_proveedor(consulta: str, nombre: str) -> float:
    """Similitud simple por tokens y edición, tolerante a errores de escritura."""
    consulta_norm = normalizar(consulta)
    nombre_norm = normalizar(nombre)
    if not consulta_norm or not nombre_norm:
        return 0.0
    if consulta_norm == nombre_norm:
        return 1.0
    tokens_consulta = _tokens_proveedor(consulta)
    tokens_nombre = _tokens_proveedor(nombre)
    puntaje_tokens = 0.0
    if tokens_consulta and tokens_nombre:
        total = sum(len(token) for token in tokens_consulta)
        coincidencia = 0.0
        for token in tokens_consulta:
            mejor = max(
                _similitud_texto(token, candidato)
                for candidato in tokens_nombre
            )
            coincidencia += len(token) * mejor
        puntaje_tokens = coincidencia / total
    compacta_consulta = "".join(consulta_norm.split())
    compacta_nombre = "".join(nombre_norm.split())
    return max(
        puntaje_tokens,
        _similitud_texto(compacta_consulta, compacta_nombre),
    )


def _sugerencias_proveedor(
    ordenados: list[tuple[float, bool, str, str]],
) -> list[str]:
    sugerencias: list[str] = []
    for _puntaje, _compras, nombre, _codigo in ordenados:
        if nombre and nombre not in sugerencias:
            sugerencias.append(nombre)
        if len(sugerencias) >= _MAX_SUGERENCIAS_PROVEEDOR:
            break
    return sugerencias


def resolver_proveedor(
    consulta: str, proveedores: list[dict[str, Any]]
) -> dict[str, Any]:
    """Resuelve un nombre de proveedor o devuelve sugerencias si es dudoso."""
    ordenados: list[tuple[float, bool, str, str]] = []
    for fila in proveedores:
        codigo = str(fila.get("codigo") or "").strip()
        nombre = str(fila.get("descripcion") or "").strip()
        puntaje = puntaje_proveedor(consulta, nombre)
        if puntaje > 0:
            ordenados.append(
                (
                    puntaje,
                    bool(fila.get("tiene_compras", True)),
                    nombre,
                    codigo,
                )
            )
    ordenados.sort(
        key=lambda item: (
            -item[0],
            not item[1],
            item[2].casefold(),
            item[3],
        )
    )
    if not ordenados or ordenados[0][0] < _UMBRAL_PROVEEDOR:
        return {
            "estado": "no_encontrado",
            "proveedor": None,
            "sugerencias": _sugerencias_proveedor(ordenados),
        }
    segundo = ordenados[1][0] if len(ordenados) > 1 else 0.0
    if ordenados[0][0] - segundo < _MARGEN_PROVEEDOR:
        return {
            "estado": "ambiguo",
            "proveedor": None,
            "sugerencias": _sugerencias_proveedor(ordenados),
        }
    _puntaje, _compras, nombre, codigo = ordenados[0]
    return {
        "estado": "encontrado",
        "proveedor": {"codigo": codigo, "descripcion": nombre},
        "sugerencias": [],
    }


def _costo_unitario_compra(
    costo_ext: Any, precio_con_descuento: Any
) -> float | None:
    if costo_ext is not None:
        costo = float(costo_ext)
        if costo > 0:
            return round(costo, 4)
    if precio_con_descuento is not None:
        return round(float(precio_con_descuento), 4)
    return None


def obtener_ultima_compra_proveedor(nombre_buscado: str) -> dict[str, Any]:
    """Resuelve el proveedor y devuelve las líneas de su última compra."""
    filas = consultar_todos(
        """
        SELECT pr.codigo,
               pr.descripcion,
               EXISTS (
                   SELECT 1
                     FROM dbisam_compra_linea c
                    WHERE c.codigo_proveedor = pr.codigo
                      AND c.tipo_operacion = 6
                      AND c.presente_origen
               ) AS tiene_compras
          FROM dbisam_proveedor pr
         WHERE pr.presente_origen
           AND COALESCE(pr.estado, TRUE)
        """,
        rag=True,
    )
    resolucion = resolver_proveedor(nombre_buscado, list(filas))
    if resolucion["estado"] != "encontrado":
        return resolucion
    proveedor = resolucion["proveedor"]
    cabecera = consultar_uno(
        """
        SELECT c.id_operacion,
               c.tipo_operacion,
               COALESCE(
                   MAX(NULLIF(BTRIM(c.documento), '')),
                   MAX(NULLIF(BTRIM(v.documento), ''))
               ) AS documento,
               MAX(COALESCE(c.fecha_operacion, v.fecha_emision)) AS fecha,
               MAX(v.total_neto) AS total_neto
          FROM dbisam_compra_linea c
          JOIN dbisam_venta v
            ON v.id_operacion = c.id_operacion
           AND v.tipo = c.tipo_operacion
         WHERE c.codigo_proveedor = %s
           AND c.tipo_operacion = 6
           AND c.presente_origen
           AND (c.estado IS NULL OR c.estado = 1)
           AND v.tipo = 6
           AND v.estado = 1
           AND v.visible
           AND v.presente_origen
           AND COALESCE(c.fecha_operacion, v.fecha_emision) IS NOT NULL
         GROUP BY c.id_operacion, c.tipo_operacion
         ORDER BY fecha DESC, c.id_operacion DESC
         LIMIT 1
        """,
        (proveedor["codigo"],),
        rag=True,
    )
    if cabecera is None:
        return {
            "estado": "encontrado",
            "proveedor": proveedor,
            "compra": None,
            "lineas": [],
            "sugerencias": [],
        }
    filas_lineas = consultar_todos(
        """
        SELECT c.codigo,
               COALESCE(NULLIF(BTRIM(p.descripcion), ''), c.codigo) AS descripcion,
               c.cantidad,
               c.precio_con_descuento,
               c.costo_actual_ext
          FROM dbisam_compra_linea c
          LEFT JOIN dbisam_producto p
            ON p.codigo = c.codigo
           AND p.presente_origen
         WHERE c.id_operacion = %s
           AND c.tipo_operacion = %s
           AND c.codigo_proveedor = %s
           AND c.presente_origen
           AND (c.estado IS NULL OR c.estado = 1)
         ORDER BY c.id_linea
        """,
        (
            cabecera["id_operacion"],
            cabecera["tipo_operacion"],
            proveedor["codigo"],
        ),
        rag=True,
    )
    lineas = [
        {
            "codigo": str(fila["codigo"] or "").strip(),
            "descripcion": str(fila["descripcion"] or fila["codigo"] or "").strip(),
            "cantidad": round(float(fila["cantidad"] or 0), 2),
            "precio_con_descuento": float(fila["precio_con_descuento"])
            if fila["precio_con_descuento"] is not None
            else None,
            "costo_ext": float(fila["costo_actual_ext"])
            if fila["costo_actual_ext"] is not None
            else None,
            "costo_unitario": _costo_unitario_compra(
                fila["costo_actual_ext"], fila["precio_con_descuento"]
            ),
        }
        for fila in filas_lineas
    ]
    return {
        "estado": "encontrado",
        "proveedor": proveedor,
        "compra": {
            "id_operacion": int(cabecera["id_operacion"]),
            "documento": str(cabecera["documento"] or "").strip(),
            "fecha": cabecera["fecha"],
            "total_neto": round(float(cabecera["total_neto"] or 0), 2),
        },
        "lineas": lineas,
        "sugerencias": [],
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


def _fecha_compra_simple(valor: Any) -> date | None:
    if isinstance(valor, dt.datetime):
        return valor.date()
    if isinstance(valor, dt.date):
        return valor
    return None


def _consultar_filas_compra_periodo(
    desde: date,
    hasta: date,
    codigos: tuple[str, ...] = (),
) -> list[dict[str, Any]]:
    params: list[Any] = [desde, hasta]
    filtro_codigos = ""
    if codigos:
        marcas = ", ".join(["%s"] * len(codigos))
        filtro_codigos = f" AND c.codigo IN ({marcas})"
        params.extend(codigos)
    return consultar_todos(
        f"""
        SELECT c.codigo_proveedor,
               COALESCE(NULLIF(BTRIM(pr.descripcion), ''), '') AS proveedor,
               c.id_operacion,
               c.tipo_operacion,
               COALESCE(
                   NULLIF(BTRIM(c.documento), ''),
                   NULLIF(BTRIM(v.documento), ''),
                   ''
               ) AS documento,
               COALESCE(c.fecha_operacion, v.fecha_emision) AS fecha,
               COALESCE(NULLIF(BTRIM(c.codigo), ''), '') AS codigo,
               COALESCE(
                   NULLIF(BTRIM(p.descripcion), ''),
                   NULLIF(BTRIM(c.codigo), ''),
                   ''
               ) AS descripcion,
               c.cantidad,
               c.costo_actual_ext,
               c.precio_con_descuento
          FROM dbisam_compra_linea c
          JOIN dbisam_venta v
            ON v.id_operacion = c.id_operacion
           AND v.tipo = c.tipo_operacion
           AND v.tipo = 6
           AND v.estado = 1
           AND v.visible
           AND v.presente_origen
          LEFT JOIN dbisam_producto p
            ON p.codigo = c.codigo
           AND p.presente_origen
          LEFT JOIN dbisam_proveedor pr
            ON pr.codigo = c.codigo_proveedor
           AND pr.presente_origen
         WHERE c.tipo_operacion = 6
           AND c.presente_origen
           AND (c.estado IS NULL OR c.estado = 1)
           AND COALESCE(c.fecha_operacion, v.fecha_emision) BETWEEN %s AND %s
           {filtro_codigos}
         ORDER BY fecha ASC, c.id_operacion ASC, c.id_linea ASC
        """,
        tuple(params),
        rag=True,
    )


def _normalizar_linea_compra(fila: dict[str, Any]) -> dict[str, Any]:
    codigo_proveedor = str(fila["codigo_proveedor"] or "").strip()
    proveedor = str(fila["proveedor"] or "").strip()
    if not proveedor:
        proveedor = (
            "Proveedor no identificado"
            if not codigo_proveedor
            else f"Proveedor {codigo_proveedor}"
        )
    codigo_proveedor_visible = codigo_proveedor or "N/D"
    cantidad = round(float(fila["cantidad"] or 0), 2)
    costo_unitario = _costo_unitario_compra(
        fila["costo_actual_ext"], fila["precio_con_descuento"]
    )
    costo_total = (
        round(cantidad * costo_unitario, 2)
        if costo_unitario is not None
        else None
    )
    documento = str(fila["documento"] or "").strip()
    codigo = str(fila["codigo"] or "").strip()
    descripcion = str(fila["descripcion"] or codigo).strip()
    return {
        "codigo_proveedor": codigo_proveedor_visible,
        "proveedor": proveedor,
        "id_operacion": int(fila["id_operacion"]),
        "tipo_operacion": int(fila["tipo_operacion"]),
        "documento": documento,
        "fecha": _fecha_compra_simple(fila["fecha"]),
        "codigo": codigo,
        "descripcion": descripcion,
        "cantidad": cantidad,
        "costo_unitario": costo_unitario,
        "costo_total": costo_total,
    }


def obtener_proveedores_compra_periodo(
    desde: date,
    hasta: date,
    codigos: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Devuelve las compras vigentes del periodo agrupadas por proveedor."""
    filas = _consultar_filas_compra_periodo(desde, hasta, codigos)

    lineas: list[dict[str, Any]] = []
    agrupados: dict[tuple[str, str], dict[str, Any]] = {}
    for fila in filas:
        linea = _normalizar_linea_compra(fila)
        lineas.append(linea)
        codigo_proveedor_visible = linea["codigo_proveedor"]
        proveedor = linea["proveedor"]
        cantidad = linea["cantidad"]
        costo_total = linea["costo_total"]
        fecha = linea["fecha"]
        documento = linea["documento"]

        clave = (codigo_proveedor_visible, proveedor)
        resumen = agrupados.get(clave)
        if resumen is None:
            resumen = {
                "codigo": codigo_proveedor_visible,
                "descripcion": proveedor,
                "compras": set(),
                "documentos": set(),
                "lineas": 0,
                "unidades": 0.0,
                "total_estimado": 0.0,
                "ultima_fecha": None,
            }
            agrupados[clave] = resumen
        resumen["compras"].add(
            (linea["id_operacion"], linea["tipo_operacion"])
        )
        if documento:
            resumen["documentos"].add(documento)
        resumen["lineas"] += 1
        resumen["unidades"] += cantidad
        if costo_total is not None:
            resumen["total_estimado"] += costo_total
        if fecha is not None and (
            resumen["ultima_fecha"] is None
            or fecha > resumen["ultima_fecha"]
        ):
            resumen["ultima_fecha"] = fecha

    proveedores = [
        {
            "codigo": resumen["codigo"],
            "descripcion": resumen["descripcion"],
            "compras": len(resumen["compras"]),
            "documentos": sorted(resumen["documentos"]),
            "lineas": resumen["lineas"],
            "unidades": round(resumen["unidades"], 2),
            "total_estimado": round(resumen["total_estimado"], 2),
            "ultima_fecha": resumen["ultima_fecha"],
        }
        for resumen in agrupados.values()
    ]
    proveedores.sort(
        key=lambda item: (
            -item["compras"],
            -item["unidades"],
            item["descripcion"].casefold(),
            item["codigo"],
        )
    )
    return {
        "desde": desde,
        "hasta": hasta,
        "codigos_producto": list(codigos),
        "lineas": lineas,
        "proveedores": proveedores,
        "total_proveedores": len(proveedores),
        "total_lineas": len(lineas),
        "total_unidades": round(
            sum(linea["cantidad"] for linea in lineas), 2
        ),
        "total_estimado": round(
            sum(proveedor["total_estimado"] for proveedor in proveedores),
            2,
        ),
    }


def obtener_compras_detalladas_periodo(
    desde: date,
    hasta: date,
    codigos: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Devuelve las líneas vigentes de compra y su resumen por producto."""
    filas = _consultar_filas_compra_periodo(desde, hasta, codigos)
    lineas = [_normalizar_linea_compra(fila) for fila in filas]

    agrupados: dict[tuple[str, str], dict[str, Any]] = {}
    for linea in lineas:
        clave = (linea["codigo"], linea["descripcion"])
        resumen = agrupados.get(clave)
        if resumen is None:
            resumen = {
                "codigo": linea["codigo"],
                "descripcion": linea["descripcion"],
                "cantidad": 0.0,
                "lineas": 0,
                "compras": set(),
                "lineas_con_costo": 0,
                "unidades_con_costo": 0.0,
                "costo_total": 0.0,
            }
            agrupados[clave] = resumen
        resumen["cantidad"] += linea["cantidad"]
        resumen["lineas"] += 1
        resumen["compras"].add(
            (linea["id_operacion"], linea["tipo_operacion"])
        )
        if linea["costo_total"] is not None:
            resumen["lineas_con_costo"] += 1
            resumen["unidades_con_costo"] += linea["cantidad"]
            resumen["costo_total"] += linea["costo_total"]

    productos: list[dict[str, Any]] = []
    for resumen in agrupados.values():
        if resumen["unidades_con_costo"] > 0:
            promedio = (
                resumen["costo_total"] / resumen["unidades_con_costo"]
            )
        elif resumen["lineas_con_costo"]:
            promedio = resumen["costo_total"] / resumen["lineas_con_costo"]
        else:
            promedio = None
        productos.append(
            {
                "codigo": resumen["codigo"],
                "descripcion": resumen["descripcion"],
                "cantidad": round(resumen["cantidad"], 2),
                "lineas": resumen["lineas"],
                "compras": len(resumen["compras"]),
                "costo_unitario_promedio": (
                    round(promedio, 4) if promedio is not None else None
                ),
                "costo_total": (
                    round(resumen["costo_total"], 2)
                    if resumen["lineas_con_costo"]
                    else None
                ),
            }
        )
    productos.sort(
        key=lambda item: (
            -item["cantidad"],
            item["descripcion"].casefold(),
            item["codigo"],
        )
    )

    total_estimado = sum(
        linea["costo_total"]
        for linea in lineas
        if linea["costo_total"] is not None
    )
    return {
        "desde": desde,
        "hasta": hasta,
        "codigos_producto": list(codigos),
        "lineas": lineas,
        "productos": productos,
        "total_lineas": len(lineas),
        "total_productos": len(productos),
        "total_unidades": round(
            sum(linea["cantidad"] for linea in lineas), 2
        ),
        "total_estimado": round(total_estimado, 2),
        "lineas_sin_costo": sum(
            1 for linea in lineas if linea["costo_unitario"] is None
        ),
    }
