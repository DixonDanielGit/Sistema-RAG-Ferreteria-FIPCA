"""Lectura de catalogo, existencias, precios, proveedores y tasas desde PostgreSQL."""

from __future__ import annotations

import datetime as dt
import math
import unicodedata
from functools import lru_cache
from typing import Any

from app.db.session import consultar_todos, consultar_uno

CONJUNTOS_CATALOGO = ("catalogo", "existencias", "precios")


def _normalizar_texto(texto: str) -> str:
    sin_acentos = "".join(
        c
        for c in unicodedata.normalize("NFKD", texto or "")
        if not unicodedata.combining(c)
    )
    return " ".join(sin_acentos.casefold().split())


def _finito_positivo(valor: Any) -> float | None:
    if valor is None:
        return None
    f = float(valor)
    if not math.isfinite(f) or f <= 0:
        return None
    return f


def obtener_metadatos() -> dict[str, Any]:
    """Metadatos de corte del catalogo a partir de dbisam_sync_estado."""
    filas = consultar_todos(
        """
        SELECT tabla, ultimo_resultado, ultima_carga
          FROM dbisam_sync_estado
         WHERE tabla = ANY(%s)
        """,
        (list(CONJUNTOS_CATALOGO),),
        rag=True,
    )
    por_tabla = {f["tabla"]: f for f in filas}
    if any(
        t not in por_tabla
        or por_tabla[t]["ultima_carga"] is None
        or por_tabla[t]["ultimo_resultado"] == "no_disponible"
        for t in CONJUNTOS_CATALOGO
    ):
        return {
            "estado": "no_disponible",
            "fecha_actualizacion": None,
            "antiguedad_segundos": None,
        }

    resultados = [por_tabla[t]["ultimo_resultado"] for t in CONJUNTOS_CATALOGO]
    if any(r in {"parcial", "error"} for r in resultados):
        estado = "desactualizada"
    elif all(r == "ok" for r in resultados):
        estado = "disponible"
    else:
        estado = "no_disponible"

    cargas = [
        (
            f["ultima_carga"].replace(tzinfo=dt.timezone.utc)
            if f["ultima_carga"].tzinfo is None
            else f["ultima_carga"]
        )
        for f in (por_tabla[t] for t in CONJUNTOS_CATALOGO)
    ]
    min_carga = min(cargas)
    ahora = dt.datetime.now(dt.timezone.utc)
    antiguedad = max(0, int((ahora - min_carga).total_seconds()))
    return {
        "estado": estado,
        "fecha_actualizacion": min_carga.isoformat(),
        "antiguedad_segundos": antiguedad,
    }


def _validar_paridad_catalogo() -> None:
    from app.services import chat_dbisam

    vacio_prod = consultar_uno(
        "SELECT 1 FROM dbisam_producto WHERE presente_origen AND codigo = '' LIMIT 1",
        rag=True,
    )
    if vacio_prod:
        raise chat_dbisam.FuenteDBISAMNoDisponible(
            "Sinventario contiene códigos de producto vacíos."
        )

    vacio_cat = consultar_uno(
        "SELECT 1 FROM dbisam_categoria WHERE presente_origen AND codigo = '' LIMIT 1",
        rag=True,
    )
    if vacio_cat:
        raise chat_dbisam.FuenteDBISAMNoDisponible(
            "Scategoria contiene códigos de categoría vacíos."
        )

    huerfana_ex = consultar_uno(
        """
        SELECT 1
          FROM dbisam_existencia e
         WHERE e.presente_origen
           AND NOT EXISTS (
               SELECT 1 FROM dbisam_producto p
                WHERE p.codigo = e.codigo AND p.presente_origen
           )
         LIMIT 1
        """,
        rag=True,
    )
    if huerfana_ex:
        raise chat_dbisam.FuenteDBISAMNoDisponible(
            "SinvDep contiene existencias para productos ausentes en Sinventario."
        )

    nula_ex = consultar_uno(
        "SELECT 1 FROM dbisam_existencia WHERE presente_origen AND existencia IS NULL LIMIT 1",
        rag=True,
    )
    if nula_ex:
        raise chat_dbisam.FuenteDBISAMNoDisponible(
            "SinvDep contiene valores de existencia inválidos."
        )

    dup_ex = consultar_uno(
        """
        SELECT 1
          FROM dbisam_existencia
         WHERE presente_origen
         GROUP BY codigo
        HAVING COUNT(*) > 1
         LIMIT 1
        """,
        rag=True,
    )
    if dup_ex:
        raise chat_dbisam.FuenteDBISAMNoDisponible(
            "SinvDep contiene múltiples filas de existencia para un mismo producto."
        )

    deps_ex = consultar_uno(
        """
        SELECT COUNT(DISTINCT deposito) AS total
          FROM dbisam_existencia
         WHERE presente_origen
        """,
        rag=True,
    )
    if deps_ex and int(deps_ex["total"]) > 1:
        raise chat_dbisam.FuenteDBISAMNoDisponible(
            "SinvDep contiene múltiples depósitos; no está habilitada la consolidación."
        )


def _leer_datos_postgres() -> dict[str, Any]:
    _validar_paridad_catalogo()

    filas_prod = consultar_todos(
        """
        SELECT p.codigo,
               p.descripcion,
               p.categoria_codigo,
               p.marca,
               c.descripcion AS categoria_descripcion,
               stock.stock,
               pr.costo_actual_ext,
               pr.p01_sin_impuesto,
               pr.p01_total,
               pr.p01_total_ext,
               pr.iva_activo,
               pr.iva_exento,
               pr.iva_monto
          FROM dbisam_producto p
          LEFT JOIN dbisam_categoria c
            ON c.codigo = p.categoria_codigo AND c.presente_origen
          LEFT JOIN (
                SELECT codigo,
                       CASE
                           WHEN COUNT(*) FILTER (WHERE existencia IS NULL) > 0 THEN NULL
                           ELSE MAX(existencia)
                       END AS stock
                  FROM dbisam_existencia
                 WHERE presente_origen
                 GROUP BY codigo
          ) stock ON stock.codigo = p.codigo
          LEFT JOIN dbisam_precio pr
            ON pr.codigo = p.codigo AND pr.presente_origen
         WHERE p.presente_origen
         ORDER BY lower(COALESCE(NULLIF(p.descripcion, ''), 'Producto ' || p.codigo)),
                  p.codigo
        """,
        rag=True,
    )

    estados_filas = consultar_todos(
        """
        SELECT tabla, ultimo_resultado, ultima_carga
          FROM dbisam_sync_estado
         WHERE tabla IN ('precios', 'proveedores', 'ventas', 'catalogo', 'existencias')
        """,
        rag=True,
    )
    estados = {f["tabla"]: f for f in estados_filas}
    precios_disponibles = (
        "precios" in estados and estados["precios"]["ultimo_resultado"] == "ok"
    )
    proveedores_disponibles = (
        "proveedores" in estados and estados["proveedores"]["ultimo_resultado"] == "ok"
    )

    tasa_filas = consultar_todos(
        "SELECT descripcion, factor FROM dbisam_tasa WHERE presente_origen",
        rag=True,
    )
    dolares = [
        float(f["factor"])
        for f in tasa_filas
        if "dolar" in _normalizar_texto(f["descripcion"])
        and f["factor"] is not None
        and float(f["factor"]) > 0
    ]
    tasa_paralelo: float | None = dolares[0] if len(dolares) == 1 else None

    productos: list[dict[str, Any]] = []
    categorias_set: set[str] = set()
    con_existencia = 0
    sin_existencia = 0
    unidades_registradas = 0.0

    for f in filas_prod:
        codigo = f["codigo"]
        nombre = (f["descripcion"] or "").strip() or f"Producto {codigo}"
        cat_cod = (f["categoria_codigo"] or "").strip()
        cat_desc = (f["categoria_descripcion"] or "").strip()
        if cat_desc:
            categoria = cat_desc
            categorias_set.add(categoria)
        elif cat_cod:
            categoria = f"Categoría {cat_cod} (sin descripción)"
            categorias_set.add(categoria)
        else:
            categoria = ""

        stock = float(f["stock"]) if f["stock"] is not None else None
        if stock is None:
            sin_existencia += 1
        else:
            con_existencia += 1
            unidades_registradas += stock

        exento_iva = bool(f["iva_exento"]) if f["iva_exento"] is not None else False
        iva_monto = _finito_positivo(f["iva_monto"])
        iva_porcentaje = 0.0 if exento_iva else (iva_monto if iva_monto is not None else 16.0)

        productos.append(
            {
                "codigo": codigo,
                "nombre": nombre,
                "categoria": categoria,
                "marca": (f["marca"] or "").strip(),
                "stock": stock,
                "precio_usd": _finito_positivo(f["p01_total_ext"]),
                "precio_bs": _finito_positivo(f["p01_sin_impuesto"]),
                "precio_bs_con_iva": _finito_positivo(f["p01_total"]),
                "exento_iva": exento_iva,
                "iva_porcentaje": iva_porcentaje,
            }
        )

    proveedores: dict[str, dict[str, str]] = {}
    proveedores_por_producto: dict[str, list[str]] = {}
    if proveedores_disponibles:
        filas_pv = consultar_todos(
            """
            SELECT codigo, descripcion, telefono, email, contacto, rif
              FROM dbisam_proveedor
             WHERE presente_origen
            """,
            rag=True,
        )
        for pv in filas_pv:
            cod = pv["codigo"]
            if not cod:
                continue
            proveedores[cod] = {
                "codigo": cod,
                "nombre": (pv["descripcion"] or "").strip() or cod,
                "telefono": (pv["telefono"] or "").strip(),
                "correo": (pv["email"] or "").strip(),
                "contacto": (pv["contacto"] or "").strip(),
                "rif": (pv["rif"] or "").strip(),
            }
        filas_rel = consultar_todos(
            """
            SELECT codigo_producto, codigo_proveedor
              FROM dbisam_producto_proveedor
             WHERE presente_origen
            """,
            rag=True,
        )
        for rel in filas_rel:
            cp = (rel["codigo_producto"] or "").strip().casefold()
            cpr = (rel["codigo_proveedor"] or "").strip()
            if not cp or cpr not in proveedores:
                continue
            lista = proveedores_por_producto.setdefault(cp, [])
            if cpr not in lista:
                lista.append(cpr)

    dep_fila = consultar_uno(
        "SELECT DISTINCT deposito FROM dbisam_existencia WHERE presente_origen LIMIT 1",
        rag=True,
    )
    deposito = str(dep_fila["deposito"]) if dep_fila else None

    ult_venta_fila = consultar_uno(
        """
        SELECT MAX(fecha_operacion) AS ultima
          FROM dbisam_venta_linea
         WHERE tipo_operacion = 11
           AND estado = 1
           AND presente_origen
        """,
        rag=True,
    )
    ultima_fecha_venta = ult_venta_fila["ultima"] if ult_venta_fila else None

    cargas = [
        f["ultima_carga"]
        for f in estados.values()
        if f["ultima_carga"] is not None
    ]
    fecha_archivo_copia = max(cargas) if cargas else None

    return {
        "productos": productos,
        "categorias": sorted(categorias_set, key=str.casefold),
        "tasa_paralelo": tasa_paralelo,
        "precios_disponibles": precios_disponibles,
        "proveedores": proveedores,
        "proveedores_por_producto": proveedores_por_producto,
        "proveedores_disponibles": proveedores_disponibles,
        "fecha_archivo_copia": fecha_archivo_copia,
        "descripcion_fecha_corte": "última carga registrada",
        "ultima_fecha_venta": ultima_fecha_venta,
        "ultima_fecha_venta_disponible": ultima_fecha_venta is not None,
        "resumen": {
            "productos_catalogo": len(productos),
            "productos_con_existencia": con_existencia,
            "productos_sin_fila_existencia": sin_existencia,
            "unidades_registradas": unidades_registradas,
        },
        "deposito": deposito,
        "corte": "Tabla SinvDep",
    }


@lru_cache(maxsize=1)
def _obtener_datos_chat_cache(_marca: str | None) -> dict[str, Any]:
    return _leer_datos_postgres()


def obtener_datos_chat() -> dict[str, Any]:
    metadatos = obtener_metadatos()
    return _obtener_datos_chat_cache(metadatos["fecha_actualizacion"])


obtener_datos_chat.cache_clear = _obtener_datos_chat_cache.cache_clear
