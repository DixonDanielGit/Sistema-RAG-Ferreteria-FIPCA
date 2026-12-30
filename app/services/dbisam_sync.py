"""Sincronizacion incremental y completa de tablas DBISAM hacia PostgreSQL."""

from __future__ import annotations

import datetime as dt
import json
import logging
import os
import time
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Sequence
from zoneinfo import ZoneInfo

import psycopg2
import psycopg2.extras

from app.config import get_settings
from app.services.dbisam_lector import (
    FormatoDBISAMInvalido,
    iterar_tabla_dbisam,
    leer_tabla_dbisam,
)
from app.services.dbisam_sync_normalizacion import (
    normalizar_anulacion,
    normalizar_categoria,
    normalizar_deposito,
    normalizar_existencia,
    normalizar_precio,
    normalizar_producto,
    normalizar_producto_proveedor,
    normalizar_proveedor,
    normalizar_tasa,
    normalizar_venta_cabecera,
    normalizar_venta_linea,
)
from app.services.dbisam_sync_ventana import (
    calcular_marca_agua,
    calcular_ventana,
    requiere_reconciliacion,
    seleccionar_operaciones_ventana,
)

logger = logging.getLogger("ferreteria.sincronizacion.dbisam")
ZONA_HORARIA_VENTAS = ZoneInfo("America/Caracas")
LOCK_NOMBRE = "ferreteria.dbisam_sync"
MODOS_VALIDOS = frozenset({"auto", "incremental", "completa", "reconciliacion", "ventas", "catalogo"})
CONJUNTOS_VALIDOS = frozenset(
    {"anulaciones", "catalogo", "existencias", "precios", "proveedores", "tasas", "ventas"}
)


@dataclass
class ResultadoConjunto:
    tabla: str
    resultado: str
    filas_leidas: int = 0
    filas_escritas: int = 0
    filas_incidencia: int = 0
    duracion_ms: int = 0
    mensaje: str = ""


@dataclass
class ResultadoSincronizacion:
    resultado: str
    modo: str
    ejecucion_id: int | None = None
    dry_run: bool = False
    mensaje: str = ""
    conjuntos: dict[str, ResultadoConjunto] = field(default_factory=dict)

    def a_dict(self) -> dict[str, Any]:
        return {
            "resultado": self.resultado,
            "modo": self.modo,
            "ejecucion_id": self.ejecucion_id,
            "dry_run": self.dry_run,
            "mensaje": self.mensaje,
            "conjuntos": {
                k: {
                    "tabla": v.tabla,
                    "resultado": v.resultado,
                    "filas_leidas": v.filas_leidas,
                    "filas_escritas": v.filas_escritas,
                    "filas_incidencia": v.filas_incidencia,
                    "duracion_ms": v.duracion_ms,
                    "mensaje": v.mensaje,
                }
                for k, v in self.conjuntos.items()
            },
        }


def _ahora_local() -> dt.datetime:
    return dt.datetime.now(ZONA_HORARIA_VENTAS).replace(tzinfo=None)


def _ahora_utc() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _resolver_archivo(base_dir: Path, *partes: str) -> Path | None:
    actual = base_dir
    for parte in partes:
        candidato = actual / parte
        if candidato.exists():
            actual = candidato
            continue
        if not actual.is_dir():
            return None
        objetivo = parte.casefold()
        encontrado = next(
            (item for item in actual.iterdir() if item.name.casefold() == objetivo),
            None,
        )
        if encontrado is None:
            return None
        actual = encontrado
    return actual if actual.is_file() else None


def _marca_archivo(ruta: Path) -> tuple[int, int, int, int, int]:
    st = os.stat(ruta)
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)


def _marca_fuente(ruta: Path | None) -> str | None:
    """Serializa la marca de un archivo de lectura; nunca lo modifica."""
    if ruta is None or not ruta.is_file():
        return None
    try:
        return json.dumps(_marca_archivo(ruta), separators=(",", ":"))
    except OSError:
        return None


def _obtener_marcas_fuente(cur, tabla: str) -> dict[str, str]:
    cur.execute(
        "SELECT marcas_fuente FROM dbisam_sync_estado WHERE tabla = %s",
        (tabla,),
    )
    fila = cur.fetchone()
    if fila is None:
        return {}
    valor = fila[0]
    return dict(valor) if isinstance(valor, dict) else {}


def _fuente_sin_cambios(
    ruta: Path | None,
    clave: str,
    marcas: dict[str, str],
) -> bool:
    marca = _marca_fuente(ruta)
    return marca is not None and marcas.get(clave) == marca


def _fuente_cambio(
    ruta: Path | None,
    clave: str,
    marcas: dict[str, str],
) -> bool:
    return (
        ruta is not None
        and ruta.is_file()
        and not _fuente_sin_cambios(ruta, clave, marcas)
    )


def _obtener_codigos_catalogo(cur) -> set[str]:
    cur.execute(
        "SELECT codigo FROM dbisam_producto WHERE presente_origen"
    )
    return {str(fila[0]) for fila in cur.fetchall()}


def _leer_tabla_estable(
    ruta: Path | None,
    campos: Sequence[str],
    *,
    opcional: bool = False,
) -> tuple[str, list[dict[str, Any]]]:
    """Lee una tabla DBISAM validando que la marca de archivo no cambie."""
    if ruta is None or not ruta.is_file():
        if opcional:
            return "no_disponible", []
        raise FileNotFoundError(f"No existe el archivo DBISAM requerido: {ruta}")

    for intento in range(2):
        inicio_lectura = time.monotonic()
        marca_antes = _marca_archivo(ruta)
        filas = leer_tabla_dbisam(ruta, campos)
        marca_despues = _marca_archivo(ruta)
        estable = marca_antes == marca_despues
        logger.info(
            "Medicion DBISAM: archivo=%s tamaño_bytes=%d filas_leidas=%d "
            "intento=%d lectura_ms=%d estable=%s",
            ruta.name,
            marca_antes[2],
            len(filas),
            intento + 1,
            int((time.monotonic() - inicio_lectura) * 1000),
            estable,
        )
        if estable:
            return "ok", filas
        if intento == 0:
            time.sleep(0.2)

    return "inestable", filas


def _leer_tabla_estable_normalizada(
    ruta: Path | None,
    campos: Sequence[str],
    normalizar: Callable[
        [dict[str, Any]], tuple[dict[str, Any] | None, list[dict[str, Any]]]
    ],
    clave_fn: Callable[[dict[str, Any]], Any],
    tabla: str,
    incidencias: list[dict[str, Any]],
    *,
    opcional: bool = False,
    recolectar_incidencias: bool = True,
) -> tuple[str, list[dict[str, Any]], int]:
    """Lee, normaliza y deduplica por streaming validando la marca del archivo."""
    if ruta is None or not ruta.is_file():
        if opcional:
            return "no_disponible", [], 0
        raise FileNotFoundError(f"No existe el archivo DBISAM requerido: {ruta}")

    for intento in range(2):
        inicio_lectura = time.monotonic()
        marca_antes = _marca_archivo(ruta)
        por_pk: dict[Any, dict[str, Any]] = {}
        incs_normalizacion: list[dict[str, Any]] = []
        incs_duplicados: list[dict[str, Any]] = []
        total = 0
        with closing(iterar_tabla_dbisam(ruta, campos)) as filas:
            for fila in filas:
                total += 1
                registro, incs = normalizar(fila)
                if recolectar_incidencias:
                    incs_normalizacion.extend(incs)
                if registro is None:
                    continue
                pk = clave_fn(registro)
                if pk in por_pk and recolectar_incidencias:
                    incs_duplicados.append(
                        {
                            "tabla": tabla,
                            "clave": str(pk),
                            "motivo": "clave_duplicada",
                            "datos": {},
                        }
                    )
                por_pk[pk] = registro

        marca_despues = _marca_archivo(ruta)
        estable = marca_antes == marca_despues
        logger.info(
            "Medicion DBISAM: tabla=%s archivo=%s tamaño_bytes=%d "
            "filas_leidas=%d claves_unicas=%d intento=%d "
            "lectura_normalizacion_ms=%d estable=%s",
            tabla,
            ruta.name,
            marca_antes[2],
            total,
            len(por_pk),
            intento + 1,
            int((time.monotonic() - inicio_lectura) * 1000),
            estable,
        )
        if estable:
            if recolectar_incidencias:
                incidencias.extend(incs_normalizacion)
                incidencias.extend(incs_duplicados)
            return "ok", list(por_pk.values()), total
        if intento == 0:
            time.sleep(0.2)

    if recolectar_incidencias:
        incidencias.extend(incs_normalizacion)
        incidencias.extend(incs_duplicados)
    return "inestable", list(por_pk.values()), total


def _planificar_lectura_ventas(
    *,
    modo: str,
    destino_vacio: bool,
    marca_actual: dt.datetime | None,
    reconciliacion_vencida: bool,
    usuarios_cambiaron: bool,
    cabeceras_cambiaron: bool,
    lineas_venta_cambiaron: bool,
    compras_cambiaron: bool,
) -> dict[str, bool]:
    """Decide qué archivos de ventas/compras deben releerse en esta corrida."""
    es_reconciliacion = modo == "reconciliacion"
    if (
        modo in {"auto", "ventas"}
        and not destino_vacio
        and marca_actual is not None
        and reconciliacion_vencida
    ):
        es_reconciliacion = True

    carga_completa = (
        es_reconciliacion
        or modo == "completa"
        or destino_vacio
        or marca_actual is None
    )
    es_completa = carga_completa or usuarios_cambiaron
    procesar_ventas = es_completa or cabeceras_cambiaron or lineas_venta_cambiaron
    # Un cambio de usuario solo afecta las cabeceras de venta: no obliga a
    # releer SDetalleCompra si ese archivo y las cabeceras no cambiaron.
    procesar_compras = (
        carga_completa or cabeceras_cambiaron or compras_cambiaron
    )
    return {
        "es_reconciliacion": es_reconciliacion,
        "carga_completa": carga_completa,
        "es_completa": es_completa,
        "procesar_ventas": procesar_ventas,
        "procesar_compras": procesar_compras,
        # Las cabeceras sirven como contexto para la ventana de compras aunque
        # no se vayan a reescribir las ventas.
        "leer_cabeceras": procesar_ventas or procesar_compras,
        "leer_lineas_venta": procesar_ventas,
        "leer_compras": procesar_compras,
        "leer_usuarios": procesar_ventas,
    }


def _deduplicar(
    registros: list[dict[str, Any]],
    clave_fn: Callable[[dict[str, Any]], Any],
    tabla: str,
    incidencias: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Conserva el ultimo registro por PK para evitar errores de ON CONFLICT en lotes."""
    por_pk: dict[Any, dict[str, Any]] = {}
    for reg in registros:
        pk = clave_fn(reg)
        if pk in por_pk:
            incidencias.append(
                {
                    "tabla": tabla,
                    "clave": str(pk),
                    "motivo": "clave_duplicada",
                    "datos": {},
                }
            )
        por_pk[pk] = reg
    return list(por_pk.values())


def _ejecutar_lotes(
    cur,
    sql: str,
    tuplas: list[tuple[Any, ...]],
    template: str,
    page_size: int,
) -> int:
    """Ejecuta execute_values en bloques de ``page_size`` y suma todas las filas afectadas."""
    total = 0
    for inicio in range(0, len(tuplas), page_size):
        lote = tuplas[inicio : inicio + page_size]
        psycopg2.extras.execute_values(
            cur,
            sql,
            lote,
            template=template,
            page_size=page_size,
        )
        total += max(cur.rowcount, 0)
    return total


def _registrar_incidencias(
    cur,
    id_ejecucion: int | None,
    incidencias: list[dict[str, Any]],
    page_size: int,
) -> None:
    if not incidencias or id_ejecucion is None:
        return
    filas = [
        (
            id_ejecucion,
            inc["tabla"],
            inc.get("clave"),
            inc["motivo"],
            json.dumps(inc.get("datos") or {}, default=str, ensure_ascii=False),
        )
        for inc in incidencias
    ]
    psycopg2.extras.execute_values(
        cur,
        """
        INSERT INTO dbisam_sync_incidencia (id_ejecucion, tabla, clave, motivo, datos)
        VALUES %s
        """,
        filas,
        template="(%s, %s, %s, %s, %s::jsonb)",
        page_size=page_size,
    )


def _upsert_anulaciones(cur, filas: list[dict[str, Any]], reconciliar: bool, page_size: int) -> int:
    escritas = 0
    if filas:
        tuplas = [
            (f["id_operacion"], f["tipo"], f.get("documento"), f.get("fecha_emision"))
            for f in filas
        ]
        escritas += _ejecutar_lotes(
            cur,
            """
            INSERT INTO dbisam_anulacion (id_operacion, tipo, documento, fecha_emision, presente_origen, actualizado_en)
            VALUES %s
            ON CONFLICT (id_operacion, tipo) DO UPDATE SET
                documento = EXCLUDED.documento,
                fecha_emision = EXCLUDED.fecha_emision,
                presente_origen = TRUE,
                actualizado_en = CURRENT_TIMESTAMP
            WHERE dbisam_anulacion.presente_origen IS DISTINCT FROM TRUE
               OR dbisam_anulacion.documento IS DISTINCT FROM EXCLUDED.documento
               OR dbisam_anulacion.fecha_emision IS DISTINCT FROM EXCLUDED.fecha_emision
            """,
            tuplas,
            "(%s, %s, %s, %s, TRUE, CURRENT_TIMESTAMP)",
            page_size,
        )

    if reconciliar:
        claves = [(f["id_operacion"], f["tipo"]) for f in filas]
        if claves:
            cur.execute(
                """
                UPDATE dbisam_anulacion a
                   SET presente_origen = FALSE,
                       actualizado_en = CURRENT_TIMESTAMP
                 WHERE a.presente_origen
                   AND NOT EXISTS (
                       SELECT 1 FROM unnest(%s::integer[], %s::smallint[]) AS k(id_op, t)
                        WHERE k.id_op = a.id_operacion AND k.t = a.tipo
                   )
                """,
                ([c[0] for c in claves], [c[1] for c in claves]),
            )
        else:
            cur.execute(
                """
                UPDATE dbisam_anulacion
                   SET presente_origen = FALSE,
                       actualizado_en = CURRENT_TIMESTAMP
                 WHERE presente_origen
                """
            )
        escritas += max(cur.rowcount, 0)
    return escritas


def _upsert_categorias(cur, filas: list[dict[str, Any]], reconciliar: bool, page_size: int) -> int:
    escritas = 0
    if filas:
        tuplas = [(f["codigo"], f["descripcion"], f["estado"]) for f in filas]
        escritas += _ejecutar_lotes(
            cur,
            """
            INSERT INTO dbisam_categoria (codigo, descripcion, estado, presente_origen, actualizado_en)
            VALUES %s
            ON CONFLICT (codigo) DO UPDATE SET
                descripcion = EXCLUDED.descripcion,
                estado = EXCLUDED.estado,
                presente_origen = TRUE,
                actualizado_en = CURRENT_TIMESTAMP
            WHERE (dbisam_categoria.descripcion, dbisam_categoria.estado, dbisam_categoria.presente_origen)
                  IS DISTINCT FROM (EXCLUDED.descripcion, EXCLUDED.estado, TRUE)
            """,
            tuplas,
            "(%s, %s, %s, TRUE, CURRENT_TIMESTAMP)",
            page_size,
        )
    if reconciliar:
        codigos = [f["codigo"] for f in filas]
        cur.execute(
            """
            UPDATE dbisam_categoria
               SET presente_origen = FALSE, actualizado_en = CURRENT_TIMESTAMP
             WHERE presente_origen AND NOT (codigo = ANY(%s))
            """,
            (codigos,),
        )
        escritas += max(cur.rowcount, 0)
    return escritas


def _upsert_productos(cur, filas: list[dict[str, Any]], reconciliar: bool, page_size: int) -> int:
    escritas = 0
    if filas:
        tuplas = [
            (f["codigo"], f["descripcion"], f["categoria_codigo"], f["marca"], f["estado"])
            for f in filas
        ]
        escritas += _ejecutar_lotes(
            cur,
            """
            INSERT INTO dbisam_producto (codigo, descripcion, categoria_codigo, marca, estado, presente_origen, actualizado_en)
            VALUES %s
            ON CONFLICT (codigo) DO UPDATE SET
                descripcion = EXCLUDED.descripcion,
                categoria_codigo = EXCLUDED.categoria_codigo,
                marca = EXCLUDED.marca,
                estado = EXCLUDED.estado,
                presente_origen = TRUE,
                actualizado_en = CURRENT_TIMESTAMP
            WHERE (dbisam_producto.descripcion, dbisam_producto.categoria_codigo, dbisam_producto.marca, dbisam_producto.estado, dbisam_producto.presente_origen)
                  IS DISTINCT FROM (EXCLUDED.descripcion, EXCLUDED.categoria_codigo, EXCLUDED.marca, EXCLUDED.estado, TRUE)
            """,
            tuplas,
            "(%s, %s, %s, %s, %s, TRUE, CURRENT_TIMESTAMP)",
            page_size,
        )
    if reconciliar:
        codigos = [f["codigo"] for f in filas]
        cur.execute(
            """
            UPDATE dbisam_producto
               SET presente_origen = FALSE, actualizado_en = CURRENT_TIMESTAMP
             WHERE presente_origen AND NOT (codigo = ANY(%s))
            """,
            (codigos,),
        )
        escritas += max(cur.rowcount, 0)
    return escritas


def _upsert_depositos(cur, filas: list[dict[str, Any]], reconciliar: bool, page_size: int) -> int:
    escritas = 0
    if filas:
        tuplas = [(f["codigo"], f["descripcion"], f["estado"]) for f in filas]
        psycopg2.extras.execute_values(
            cur,
            """
            INSERT INTO dbisam_deposito (codigo, descripcion, estado, presente_origen, actualizado_en)
            VALUES %s
            ON CONFLICT (codigo) DO UPDATE SET
                descripcion = EXCLUDED.descripcion,
                estado = EXCLUDED.estado,
                presente_origen = TRUE,
                actualizado_en = CURRENT_TIMESTAMP
            WHERE (dbisam_deposito.descripcion, dbisam_deposito.estado, dbisam_deposito.presente_origen)
                  IS DISTINCT FROM (EXCLUDED.descripcion, EXCLUDED.estado, TRUE)
            """,
            tuplas,
            template="(%s, %s, %s, TRUE, CURRENT_TIMESTAMP)",
            page_size=page_size,
        )
        escritas += max(cur.rowcount, 0)
    if reconciliar:
        codigos = [f["codigo"] for f in filas]
        cur.execute(
            """
            UPDATE dbisam_deposito
               SET presente_origen = FALSE, actualizado_en = CURRENT_TIMESTAMP
             WHERE presente_origen AND NOT (codigo = ANY(%s::integer[]))
            """,
            (codigos,),
        )
        escritas += max(cur.rowcount, 0)
    return escritas


def _upsert_existencias(cur, filas: list[dict[str, Any]], reconciliar: bool, page_size: int) -> int:
    escritas = 0
    if filas:
        tuplas = [
            (f["codigo"], f["deposito"], f["lote"], f["existencia"], f["tipo"], f["estado"], f["visible"])
            for f in filas
        ]
        escritas += _ejecutar_lotes(
            cur,
            """
            INSERT INTO dbisam_existencia (codigo, deposito, lote, existencia, tipo, estado, visible, presente_origen, actualizado_en)
            VALUES %s
            ON CONFLICT (codigo, deposito, lote) DO UPDATE SET
                existencia = EXCLUDED.existencia,
                tipo = EXCLUDED.tipo,
                estado = EXCLUDED.estado,
                visible = EXCLUDED.visible,
                presente_origen = TRUE,
                actualizado_en = CURRENT_TIMESTAMP
            WHERE (dbisam_existencia.existencia, dbisam_existencia.tipo, dbisam_existencia.estado, dbisam_existencia.visible, dbisam_existencia.presente_origen)
                  IS DISTINCT FROM (EXCLUDED.existencia, EXCLUDED.tipo, EXCLUDED.estado, EXCLUDED.visible, TRUE)
            """,
            tuplas,
            "(%s, %s, %s, %s, %s, %s, %s, TRUE, CURRENT_TIMESTAMP)",
            page_size,
        )
    if reconciliar:
        if filas:
            cur.execute(
                """
                UPDATE dbisam_existencia e
                   SET presente_origen = FALSE, actualizado_en = CURRENT_TIMESTAMP
                 WHERE e.presente_origen
                   AND NOT EXISTS (
                       SELECT 1 FROM unnest(%s::varchar[], %s::integer[], %s::varchar[]) AS k(c, d, l)
                        WHERE k.c = e.codigo AND k.d = e.deposito AND k.l = e.lote
                   )
                """,
                ([f["codigo"] for f in filas], [f["deposito"] for f in filas], [f["lote"] for f in filas]),
            )
        else:
            cur.execute(
                """
                UPDATE dbisam_existencia
                   SET presente_origen = FALSE, actualizado_en = CURRENT_TIMESTAMP
                 WHERE presente_origen
                """
            )
        escritas += max(cur.rowcount, 0)
    return escritas


def _upsert_precios(cur, filas: list[dict[str, Any]], reconciliar: bool, page_size: int) -> int:
    escritas = 0
    if filas:
        tuplas = [
            (
                f["codigo"],
                f["costo_actual_ext"],
                f["p01_sin_impuesto"],
                f["p01_total"],
                f["p01_total_ext"],
                f["iva_activo"],
                f["iva_exento"],
                f["iva_monto"],
            )
            for f in filas
        ]
        escritas += _ejecutar_lotes(
            cur,
            """
            INSERT INTO dbisam_precio (
                codigo, costo_actual_ext, p01_sin_impuesto, p01_total, p01_total_ext,
                iva_activo, iva_exento, iva_monto, presente_origen, actualizado_en
            )
            VALUES %s
            ON CONFLICT (codigo) DO UPDATE SET
                costo_actual_ext = EXCLUDED.costo_actual_ext,
                p01_sin_impuesto = EXCLUDED.p01_sin_impuesto,
                p01_total = EXCLUDED.p01_total,
                p01_total_ext = EXCLUDED.p01_total_ext,
                iva_activo = EXCLUDED.iva_activo,
                iva_exento = EXCLUDED.iva_exento,
                iva_monto = EXCLUDED.iva_monto,
                presente_origen = TRUE,
                actualizado_en = CURRENT_TIMESTAMP
            WHERE (
                dbisam_precio.costo_actual_ext, dbisam_precio.p01_sin_impuesto,
                dbisam_precio.p01_total, dbisam_precio.p01_total_ext,
                dbisam_precio.iva_activo, dbisam_precio.iva_exento,
                dbisam_precio.iva_monto, dbisam_precio.presente_origen
            ) IS DISTINCT FROM (
                EXCLUDED.costo_actual_ext, EXCLUDED.p01_sin_impuesto,
                EXCLUDED.p01_total, EXCLUDED.p01_total_ext,
                EXCLUDED.iva_activo, EXCLUDED.iva_exento,
                EXCLUDED.iva_monto, TRUE
            )
            """,
            tuplas,
            "(%s, %s, %s, %s, %s, %s, %s, %s, TRUE, CURRENT_TIMESTAMP)",
            page_size,
        )
    if reconciliar:
        codigos = [f["codigo"] for f in filas]
        cur.execute(
            """
            UPDATE dbisam_precio
               SET presente_origen = FALSE, actualizado_en = CURRENT_TIMESTAMP
             WHERE presente_origen AND NOT (codigo = ANY(%s))
            """,
            (codigos,),
        )
        escritas += max(cur.rowcount, 0)
    return escritas


def _upsert_proveedores(
    cur,
    provs: list[dict[str, Any]],
    rels: list[dict[str, Any]],
    reconciliar: bool,
    page_size: int,
) -> int:
    escritas = 0
    if provs:
        tuplas = [
            (f["codigo"], f["descripcion"], f["telefono"], f["email"], f["contacto"], f["rif"], f["estado"])
            for f in provs
        ]
        psycopg2.extras.execute_values(
            cur,
            """
            INSERT INTO dbisam_proveedor (codigo, descripcion, telefono, email, contacto, rif, estado, presente_origen, actualizado_en)
            VALUES %s
            ON CONFLICT (codigo) DO UPDATE SET
                descripcion = EXCLUDED.descripcion,
                telefono = EXCLUDED.telefono,
                email = EXCLUDED.email,
                contacto = EXCLUDED.contacto,
                rif = EXCLUDED.rif,
                estado = EXCLUDED.estado,
                presente_origen = TRUE,
                actualizado_en = CURRENT_TIMESTAMP
            WHERE (
                dbisam_proveedor.descripcion, dbisam_proveedor.telefono, dbisam_proveedor.email,
                dbisam_proveedor.contacto, dbisam_proveedor.rif, dbisam_proveedor.estado,
                dbisam_proveedor.presente_origen
            ) IS DISTINCT FROM (
                EXCLUDED.descripcion, EXCLUDED.telefono, EXCLUDED.email,
                EXCLUDED.contacto, EXCLUDED.rif, EXCLUDED.estado, TRUE
            )
            """,
            tuplas,
            template="(%s, %s, %s, %s, %s, %s, %s, TRUE, CURRENT_TIMESTAMP)",
            page_size=page_size,
        )
        escritas += max(cur.rowcount, 0)

    if rels:
        tuplas_rel = [(r["codigo_producto"], r["codigo_proveedor"]) for r in rels]
        escritas += _ejecutar_lotes(
            cur,
            """
            INSERT INTO dbisam_producto_proveedor (codigo_producto, codigo_proveedor, presente_origen, actualizado_en)
            VALUES %s
            ON CONFLICT (codigo_producto, codigo_proveedor) DO UPDATE SET
                presente_origen = TRUE,
                actualizado_en = CURRENT_TIMESTAMP
            WHERE dbisam_producto_proveedor.presente_origen IS DISTINCT FROM TRUE
            """,
            tuplas_rel,
            "(%s, %s, TRUE, CURRENT_TIMESTAMP)",
            page_size,
        )

    if reconciliar:
        codigos_p = [f["codigo"] for f in provs]
        cur.execute(
            """
            UPDATE dbisam_proveedor
               SET presente_origen = FALSE, actualizado_en = CURRENT_TIMESTAMP
             WHERE presente_origen AND NOT (codigo = ANY(%s))
            """,
            (codigos_p,),
        )
        escritas += max(cur.rowcount, 0)

        if rels:
            cur.execute(
                """
                UPDATE dbisam_producto_proveedor pp
                   SET presente_origen = FALSE, actualizado_en = CURRENT_TIMESTAMP
                 WHERE pp.presente_origen
                   AND NOT EXISTS (
                       SELECT 1 FROM unnest(%s::varchar[], %s::varchar[]) AS k(cp, cpr)
                        WHERE k.cp = pp.codigo_producto AND k.cpr = pp.codigo_proveedor
                   )
                """,
                ([r["codigo_producto"] for r in rels], [r["codigo_proveedor"] for r in rels]),
            )
        else:
            cur.execute(
                """
                UPDATE dbisam_producto_proveedor
                   SET presente_origen = FALSE, actualizado_en = CURRENT_TIMESTAMP
                 WHERE presente_origen
                """
            )
        escritas += max(cur.rowcount, 0)
    return escritas


def _upsert_tasas(cur, filas: list[dict[str, Any]], reconciliar: bool, page_size: int) -> int:
    escritas = 0
    if filas:
        tuplas = [(f["codigo"], f["descripcion"], f["factor"], f["estado"]) for f in filas]
        psycopg2.extras.execute_values(
            cur,
            """
            INSERT INTO dbisam_tasa (codigo, descripcion, factor, estado, presente_origen, actualizado_en)
            VALUES %s
            ON CONFLICT (codigo) DO UPDATE SET
                descripcion = EXCLUDED.descripcion,
                factor = EXCLUDED.factor,
                estado = EXCLUDED.estado,
                presente_origen = TRUE,
                actualizado_en = CURRENT_TIMESTAMP
            WHERE (dbisam_tasa.descripcion, dbisam_tasa.factor, dbisam_tasa.estado, dbisam_tasa.presente_origen)
                  IS DISTINCT FROM (EXCLUDED.descripcion, EXCLUDED.factor, EXCLUDED.estado, TRUE)
            """,
            tuplas,
            template="(%s, %s, %s, %s, TRUE, CURRENT_TIMESTAMP)",
            page_size=page_size,
        )
        escritas += max(cur.rowcount, 0)
    if reconciliar:
        codigos = [f["codigo"] for f in filas]
        cur.execute(
            """
            UPDATE dbisam_tasa
               SET presente_origen = FALSE, actualizado_en = CURRENT_TIMESTAMP
             WHERE presente_origen AND NOT (codigo = ANY(%s::integer[]))
            """,
            (codigos,),
        )
        escritas += max(cur.rowcount, 0)
    return escritas


def _reconciliar_ausencias_lineas(
    cur,
    tabla: Literal["dbisam_venta_linea", "dbisam_compra_linea"],
    lineas: list[dict[str, Any]],
) -> int:
    if lineas:
        cur.execute(
            f"""
            UPDATE {tabla} l
               SET presente_origen = FALSE, actualizado_en = CURRENT_TIMESTAMP
             WHERE l.presente_origen
               AND NOT (l.id_linea = ANY(%s::bigint[]))
            """,
            ([l["id_linea"] for l in lineas],),
        )
    else:
        cur.execute(
            f"""
            UPDATE {tabla}
               SET presente_origen = FALSE, actualizado_en = CURRENT_TIMESTAMP
             WHERE presente_origen
            """
        )
    return max(cur.rowcount, 0)


def _upsert_operacion_lineas(
    cur,
    tabla: Literal["dbisam_venta_linea", "dbisam_compra_linea"],
    lineas: list[dict[str, Any]],
    *,
    reconciliar: bool,
    page_size: int,
) -> int:
    """Inserta o actualiza renglones de venta o compra y reconcilia ausencias."""
    if tabla not in {"dbisam_venta_linea", "dbisam_compra_linea"}:
        raise ValueError(f"Tabla de renglones no soportada: {tabla}")
    escritas = 0
    if lineas:
        con_proveedor = tabla == "dbisam_compra_linea"
        tuplas_lin = [
            (
                l["id_linea"],
                l["id_operacion"],
                l["linea"],
                l["documento"],
                l["tipo_operacion"],
                l["estado"],
                l["visible"],
                l["codigo"],
                l["cantidad"],
                l["fecha_operacion"],
                l["precio_con_descuento"],
                l["precio_sin_descuento"],
                l["costo_actual_ext"],
                *(
                    (l.get("codigo_proveedor") or "",)
                    if con_proveedor
                    else ()
                ),
            )
            for l in lineas
        ]
        col_prov = ", codigo_proveedor" if con_proveedor else ""
        upd_prov = (
            ",\n                codigo_proveedor = EXCLUDED.codigo_proveedor"
            if con_proveedor
            else ""
        )
        cmp_prov_a = f", {tabla}.codigo_proveedor" if con_proveedor else ""
        cmp_prov_b = ", EXCLUDED.codigo_proveedor" if con_proveedor else ""
        tpl_prov = ", %s" if con_proveedor else ""
        escritas += _ejecutar_lotes(
            cur,
            f"""
            INSERT INTO {tabla} (
                id_linea, id_operacion, linea, documento, tipo_operacion,
                estado, visible, codigo, cantidad, fecha_operacion,
                precio_con_descuento, precio_sin_descuento, costo_actual_ext{col_prov},
                presente_origen, actualizado_en
            )
            VALUES %s
            ON CONFLICT (id_linea) DO UPDATE SET
                id_operacion = EXCLUDED.id_operacion,
                linea = EXCLUDED.linea,
                documento = EXCLUDED.documento,
                tipo_operacion = EXCLUDED.tipo_operacion,
                estado = EXCLUDED.estado,
                visible = EXCLUDED.visible,
                codigo = EXCLUDED.codigo,
                cantidad = EXCLUDED.cantidad,
                fecha_operacion = EXCLUDED.fecha_operacion,
                precio_con_descuento = EXCLUDED.precio_con_descuento,
                precio_sin_descuento = EXCLUDED.precio_sin_descuento,
                costo_actual_ext = EXCLUDED.costo_actual_ext{upd_prov},
                presente_origen = TRUE,
                actualizado_en = CURRENT_TIMESTAMP
            WHERE (
                {tabla}.id_operacion, {tabla}.linea,
                {tabla}.documento, {tabla}.tipo_operacion,
                {tabla}.estado, {tabla}.visible,
                {tabla}.codigo, {tabla}.cantidad,
                {tabla}.fecha_operacion, {tabla}.precio_con_descuento,
                {tabla}.precio_sin_descuento, {tabla}.costo_actual_ext{cmp_prov_a},
                {tabla}.presente_origen
            ) IS DISTINCT FROM (
                EXCLUDED.id_operacion, EXCLUDED.linea,
                EXCLUDED.documento, EXCLUDED.tipo_operacion,
                EXCLUDED.estado, EXCLUDED.visible,
                EXCLUDED.codigo, EXCLUDED.cantidad,
                EXCLUDED.fecha_operacion, EXCLUDED.precio_con_descuento,
                EXCLUDED.precio_sin_descuento, EXCLUDED.costo_actual_ext{cmp_prov_b}, TRUE
            )
            """,
            tuplas_lin,
            f"(%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s{tpl_prov}, TRUE, CURRENT_TIMESTAMP)",
            page_size,
        )

    if reconciliar:
        escritas += _reconciliar_ausencias_lineas(cur, tabla, lineas)
    return escritas


def _upsert_ventas(
    cur,
    cabeceras: list[dict[str, Any]],
    lineas: list[dict[str, Any]],
    *,
    reconciliar: bool,
    page_size: int,
    incidencias: list[dict[str, Any]],
) -> int:
    escritas = 0
    if cabeceras:
        tuplas_cab = [
            (
                c["id_operacion"],
                c["tipo"],
                c["documento"],
                c["estado"],
                c["visible"],
                c["total_neto"],
                c["factor_referencia"],
                c["fecha_emision"],
                c["hora_emision"],
                c["emitida_en"],
                c["fecha_factura"],
                c["deposito_origen"],
                c.get("cliente") or "",
                c.get("usuario") or "",
            )
            for c in cabeceras
        ]
        escritas += _ejecutar_lotes(
            cur,
            """
            INSERT INTO dbisam_venta (
                id_operacion, tipo, documento, estado, visible, total_neto,
                factor_referencia, fecha_emision, hora_emision, emitida_en,
                fecha_factura, deposito_origen, cliente, usuario,
                presente_origen, actualizado_en
            )
            VALUES %s
            ON CONFLICT (id_operacion, tipo) DO UPDATE SET
                documento = EXCLUDED.documento,
                estado = EXCLUDED.estado,
                visible = EXCLUDED.visible,
                total_neto = EXCLUDED.total_neto,
                factor_referencia = EXCLUDED.factor_referencia,
                fecha_emision = EXCLUDED.fecha_emision,
                hora_emision = EXCLUDED.hora_emision,
                emitida_en = EXCLUDED.emitida_en,
                fecha_factura = EXCLUDED.fecha_factura,
                deposito_origen = EXCLUDED.deposito_origen,
                cliente = EXCLUDED.cliente,
                usuario = EXCLUDED.usuario,
                presente_origen = TRUE,
                actualizado_en = CURRENT_TIMESTAMP
            WHERE (
                dbisam_venta.documento, dbisam_venta.estado, dbisam_venta.visible,
                dbisam_venta.total_neto, dbisam_venta.factor_referencia,
                dbisam_venta.fecha_emision, dbisam_venta.hora_emision,
                dbisam_venta.emitida_en, dbisam_venta.fecha_factura,
                dbisam_venta.deposito_origen, dbisam_venta.cliente,
                dbisam_venta.usuario, dbisam_venta.presente_origen
            ) IS DISTINCT FROM (
                EXCLUDED.documento, EXCLUDED.estado, EXCLUDED.visible,
                EXCLUDED.total_neto, EXCLUDED.factor_referencia,
                EXCLUDED.fecha_emision, EXCLUDED.hora_emision,
                EXCLUDED.emitida_en, EXCLUDED.fecha_factura,
                EXCLUDED.deposito_origen, EXCLUDED.cliente,
                EXCLUDED.usuario, TRUE
            )
            """,
            tuplas_cab,
            "(%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE, CURRENT_TIMESTAMP)",
            page_size,
        )

    escritas += _upsert_operacion_lineas(
        cur,
        "dbisam_venta_linea",
        lineas,
        reconciliar=False,
        page_size=page_size,
    )

    if reconciliar:
        if cabeceras:
            cur.execute(
                """
                UPDATE dbisam_venta v
                   SET presente_origen = FALSE, actualizado_en = CURRENT_TIMESTAMP
                 WHERE v.presente_origen
                   AND NOT EXISTS (
                       SELECT 1 FROM unnest(%s::integer[], %s::smallint[]) AS k(id_op, t)
                        WHERE k.id_op = v.id_operacion AND k.t = v.tipo
                   )
                """,
                ([c["id_operacion"] for c in cabeceras], [c["tipo"] for c in cabeceras]),
            )
        else:
            cur.execute(
                """
                UPDATE dbisam_venta
                   SET presente_origen = FALSE, actualizado_en = CURRENT_TIMESTAMP
                 WHERE presente_origen
                """
            )
        escritas += max(cur.rowcount, 0)

        escritas += _reconciliar_ausencias_lineas(cur, "dbisam_venta_linea", lineas)

    afectadas = {(c["id_operacion"], c["tipo"]) for c in cabeceras} | {
        (l["id_operacion"], l["tipo_operacion"]) for l in lineas
    }
    if afectadas:
        ids_af = [p[0] for p in afectadas]
        tipos_af = [p[1] for p in afectadas]
        cur.execute(
            """
            WITH afectadas AS (
                SELECT id_op, t FROM unnest(%s::integer[], %s::smallint[]) AS a(id_op, t)
            ),
            fechas AS (
                SELECT l.id_operacion,
                       l.tipo_operacion,
                       MIN(l.fecha_operacion) AS minima,
                       COUNT(DISTINCT l.fecha_operacion) AS distintas,
                       COUNT(*) FILTER (WHERE l.fecha_operacion IS NULL) AS nulas
                  FROM dbisam_venta_linea l
                  JOIN afectadas a
                    ON a.id_op = l.id_operacion AND a.t = l.tipo_operacion
                 WHERE l.presente_origen
                   AND l.estado = 1
                 GROUP BY l.id_operacion, l.tipo_operacion
            ),
            actualizadas AS (
                UPDATE dbisam_venta v
                   SET fecha_operacion = CASE
                           WHEN f.distintas = 1 AND f.nulas = 0 THEN f.minima
                           ELSE NULL
                       END,
                       actualizado_en = CURRENT_TIMESTAMP
                  FROM fechas f
                 WHERE v.id_operacion = f.id_operacion
                   AND v.tipo = f.tipo_operacion
                   AND v.fecha_operacion IS DISTINCT FROM (
                       CASE WHEN f.distintas = 1 AND f.nulas = 0 THEN f.minima ELSE NULL END
                   )
                RETURNING v.id_operacion, v.tipo, f.distintas, f.nulas
            )
            SELECT id_operacion, tipo, distintas, nulas FROM actualizadas
             WHERE distintas > 1 OR nulas > 0
            """,
            (ids_af, tipos_af),
        )
        for id_op, tipo_op, distintas, nulas in cur.fetchall():
            incidencias.append(
                {
                    "tabla": "dbisam_venta",
                    "clave": f"{id_op}:{tipo_op}",
                    "motivo": "fechas_distintas",
                    "datos": {"distintas": distintas, "nulas": nulas},
                }
            )

        # Operaciones sin lineas vigentes quedan con fecha_operacion = NULL
        cur.execute(
            """
            UPDATE dbisam_venta v
               SET fecha_operacion = NULL,
                   actualizado_en = CURRENT_TIMESTAMP
             FROM unnest(%s::integer[], %s::smallint[]) AS a(id_op, t)
            WHERE v.id_operacion = a.id_op
              AND v.tipo = a.t
              AND v.fecha_operacion IS NOT NULL
              AND NOT EXISTS (
                  SELECT 1 FROM dbisam_venta_linea l
                   WHERE l.id_operacion = v.id_operacion
                     AND l.tipo_operacion = v.tipo
                     AND l.presente_origen
                     AND l.estado = 1
              )
            """,
            (ids_af, tipos_af),
        )
    return escritas


def _guardar_estado_conjunto(
    cur,
    conjunto: ResultadoConjunto,
    *,
    modo: str,
    marca_agua: dt.datetime | None = None,
    reconciliado: bool = False,
    avanzar_marca: bool = True,
    marcas_fuente: dict[str, str] | None = None,
    actualizar_marcas: bool = False,
) -> None:
    cur.execute(
        """
        INSERT INTO dbisam_sync_estado (
            tabla, marca_agua, ultima_carga, ultima_reconciliacion,
            ultimo_modo, ultimo_resultado, filas_leidas, filas_escritas,
            filas_incidencia, duracion_ms, mensaje, marcas_fuente, actualizado_en
        )
        VALUES (
            %s, %s,
            CASE WHEN %s IN ('ok', 'parcial') THEN CURRENT_TIMESTAMP ELSE NULL END,
            CASE WHEN %s AND %s = 'ok' THEN CURRENT_TIMESTAMP ELSE NULL END,
            %s, %s, %s, %s, %s, %s, %s,
            %s::jsonb, CURRENT_TIMESTAMP
        )
        ON CONFLICT (tabla) DO UPDATE SET
            marca_agua = CASE
                WHEN %s AND EXCLUDED.marca_agua IS NOT NULL THEN EXCLUDED.marca_agua
                ELSE dbisam_sync_estado.marca_agua
            END,
            ultima_carga = CASE
                WHEN EXCLUDED.ultimo_resultado IN ('ok', 'parcial') THEN CURRENT_TIMESTAMP
                ELSE dbisam_sync_estado.ultima_carga
            END,
            ultima_reconciliacion = CASE
                WHEN %s AND EXCLUDED.ultimo_resultado = 'ok' THEN CURRENT_TIMESTAMP
                ELSE dbisam_sync_estado.ultima_reconciliacion
            END,
            ultimo_modo = EXCLUDED.ultimo_modo,
            ultimo_resultado = EXCLUDED.ultimo_resultado,
            filas_leidas = EXCLUDED.filas_leidas,
            filas_escritas = EXCLUDED.filas_escritas,
            filas_incidencia = EXCLUDED.filas_incidencia,
            duracion_ms = EXCLUDED.duracion_ms,
            mensaje = EXCLUDED.mensaje,
            marcas_fuente = CASE
                WHEN %s AND EXCLUDED.marcas_fuente IS NOT NULL THEN EXCLUDED.marcas_fuente
                ELSE dbisam_sync_estado.marcas_fuente
            END,
            actualizado_en = CURRENT_TIMESTAMP
        """,
        (
            conjunto.tabla,
            marca_agua if avanzar_marca else None,
            conjunto.resultado,
            reconciliado,
            conjunto.resultado,
            modo,
            conjunto.resultado,
            conjunto.filas_leidas,
            conjunto.filas_escritas,
            conjunto.filas_incidencia,
            conjunto.duracion_ms,
            conjunto.mensaje,
            json.dumps(marcas_fuente or {}, ensure_ascii=False),
            avanzar_marca,
            reconciliado,
            actualizar_marcas,
        ),
    )


def comprobar_fuente(carpeta: Path | None = None) -> tuple[bool, str]:
    """Comprueba en solo lectura que la carpeta DBISAM responde.

    Se ejecuta en un subproceso con timeout antes de iniciar una sincronizacion
    para fallar rapido cuando la unidad de red de A2 esta desconectada y una
    llamada ``stat`` o ``read`` podria bloquearse indefinidamente.
    """
    ruta = Path(carpeta) if carpeta is not None else get_settings().dbisam_data_path
    try:
        if not ruta.is_dir():
            return False, f"La ruta DBISAM no esta disponible: {ruta}"
        criticos = (
            ("SOperacionInv.dat",),
            ("SDetalleVenta.dat",),
            ("Anulaciones", "SOperacionInv.dat"),
            ("Sinventario.dat",),
        )
        for partes in criticos:
            archivo = _resolver_archivo(ruta, *partes)
            if archivo is None:
                continue
            with archivo.open("rb") as entrada:
                if not entrada.read(512):
                    return False, f"El archivo DBISAM esta vacio: {archivo}"
        return True, "Fuente DBISAM disponible (solo lectura)."
    except OSError as exc:
        return False, f"No se pudo leer la fuente DBISAM: {exc}"


def sincronizar(
    *,
    modo: str = "auto",
    desde: dt.date | None = None,
    hasta: dt.date | None = None,
    dry_run: bool = False,
    tabla: str | None = None,
    ruta_datos: Path | None = None,
    dsn_rag: str | None = None,
) -> ResultadoSincronizacion:
    """Ejecuta una corrida de sincronizacion DBISAM -> PostgreSQL."""
    if modo not in MODOS_VALIDOS:
        raise ValueError(f"Modo invalido: {modo}")
    if tabla is not None and tabla not in CONJUNTOS_VALIDOS:
        raise ValueError(f"Tabla invalida: {tabla}")

    settings = get_settings()
    carpeta = Path(ruta_datos) if ruta_datos is not None else settings.dbisam_data_path
    if not carpeta.is_dir():
        return ResultadoSincronizacion(
            resultado="error",
            modo=modo,
            dry_run=dry_run,
            mensaje=f"La ruta DBISAM no esta disponible: {carpeta}",
        )

    dsn = (dsn_rag or settings.database_url_rag).strip()
    if not dsn:
        return ResultadoSincronizacion(
            resultado="error",
            modo=modo,
            dry_run=dry_run,
            mensaje="Falta DATABASE_URL_RAG para ejecutar la sincronizacion.",
        )

    if tabla is not None:
        objetivos = [tabla]
    elif modo == "ventas":
        objetivos = ["anulaciones", "ventas"]
    elif modo == "catalogo":
        objetivos = ["catalogo", "existencias", "precios", "proveedores", "tasas"]
    else:
        objetivos = ["anulaciones", "catalogo", "existencias", "precios", "proveedores", "tasas", "ventas"]

    page_size = settings.dbisam_sync_lote
    con = psycopg2.connect(dsn, connect_timeout=10)
    lock_tomado = False
    id_ejecucion: int | None = None
    res = ResultadoSincronizacion(resultado="ok", modo=modo, dry_run=dry_run)

    try:
        con.autocommit = True
        with con.cursor() as cur:
            cur.execute("SET statement_timeout = '10min'")
            cur.execute("SET idle_in_transaction_session_timeout = '15min'")
            cur.execute("SELECT pg_try_advisory_lock(hashtext(%s))", (LOCK_NOMBRE,))
            lock_tomado = bool(cur.fetchone()[0])
            if not lock_tomado:
                return ResultadoSincronizacion(
                    resultado="en_curso",
                    modo=modo,
                    dry_run=dry_run,
                    mensaje="Ya hay una sincronizacion en curso.",
                )

            if not dry_run:
                cur.execute(
                    """
                    UPDATE dbisam_sync_ejecucion
                       SET resultado = 'error',
                           fin = CURRENT_TIMESTAMP,
                           mensaje = 'Ejecucion interrumpida por tiempo excedido'
                     WHERE resultado = 'en_curso'
                       AND inicio < CURRENT_TIMESTAMP - (%s * INTERVAL '1 second')
                    """,
                    (max(60, int(settings.dbisam_sync_timeout_segundos * 1.5)),),
                )
                cur.execute("SELECT pg_backend_pid()")
                backend_pid = int(cur.fetchone()[0])
                desde_ts = dt.datetime.combine(desde, dt.time.min) if desde else None
                hasta_ts = dt.datetime.combine(hasta, dt.time.max) if hasta else None
                cur.execute(
                    """
                    INSERT INTO dbisam_sync_ejecucion
                        (modo, tabla, desde, hasta, pid, backend_pid, resultado)
                    VALUES (%s, %s, %s, %s, %s, %s, 'en_curso')
                    RETURNING id_ejecucion
                    """,
                    (modo, tabla, desde_ts, hasta_ts, os.getpid(), backend_pid),
                )
                id_ejecucion = int(cur.fetchone()[0])
                res.ejecucion_id = id_ejecucion

        con.autocommit = False
        codigos_catalogo_leidos: set[str] | None = None
        claves_cabeceras_leidas: set[tuple[int, int]] | None = None

        # Anulaciones
        if "anulaciones" in objetivos:
            t0 = time.monotonic()
            inc_anul: list[dict[str, Any]] = []
            try:
                ruta_anul = _resolver_archivo(carpeta, "Anulaciones", "SOperacionInv.dat")
                with con.cursor() as cur:
                    marcas_anul = _obtener_marcas_fuente(cur, "anulaciones")
                leer_anul = not _fuente_sin_cambios(
                    ruta_anul,
                    "Anulaciones/SOperacionInv.dat",
                    marcas_anul,
                )
                if leer_anul:
                    estado_arch, norm, total_anul = _leer_tabla_estable_normalizada(
                        ruta_anul,
                        ("FTI_AUTOINCREMENT", "FTI_TIPO", "FTI_DOCUMENTO", "FTI_FECHAEMISION"),
                        normalizar_anulacion,
                        lambda r: (r["id_operacion"], r["tipo"]),
                        "dbisam_anulacion",
                        inc_anul,
                        opcional=True,
                    )
                else:
                    estado_arch, norm, total_anul = "ok", [], 0
                if estado_arch == "no_disponible":
                    conj = ResultadoConjunto("anulaciones", "no_disponible", mensaje="Archivo ausente")
                else:
                    estable = estado_arch == "ok"
                    escritas = 0
                    if not dry_run:
                        with con.cursor() as cur:
                            escritas = _upsert_anulaciones(cur, norm, leer_anul and estable, page_size)
                            _registrar_incidencias(cur, id_ejecucion, inc_anul, page_size)
                    conj = ResultadoConjunto(
                        "anulaciones",
                        "ok" if estable else "parcial",
                        total_anul,
                        escritas,
                        len(inc_anul),
                        int((time.monotonic() - t0) * 1000),
                    )
                    if not dry_run:
                        with con.cursor() as cur:
                            marcas_actualizadas = dict(marcas_anul)
                            if leer_anul and estado_arch == "ok":
                                marca = _marca_fuente(ruta_anul)
                                if marca is not None:
                                    marcas_actualizadas["Anulaciones/SOperacionInv.dat"] = marca
                            _guardar_estado_conjunto(
                                cur,
                                conj,
                                modo=modo,
                                reconciliado=estable,
                                avanzar_marca=False,
                                marcas_fuente=marcas_actualizadas,
                                actualizar_marcas=True,
                            )
                        con.commit()
            except (OSError, FormatoDBISAMInvalido, psycopg2.Error) as exc:
                con.rollback()
                conj = ResultadoConjunto("anulaciones", "error", duracion_ms=int((time.monotonic() - t0) * 1000), mensaje=str(exc))
            res.conjuntos["anulaciones"] = conj

        # Catalogo (categorias, productos, depositos)
        if "catalogo" in objetivos:
            t0 = time.monotonic()
            inc_cat: list[dict[str, Any]] = []
            try:
                ruta_cat = _resolver_archivo(carpeta, "Scategoria.dat")
                ruta_prod = _resolver_archivo(carpeta, "Sinventario.dat")
                ruta_dep = _resolver_archivo(carpeta, "Sdepositos.dat")
                with con.cursor() as cur:
                    marcas_cat = _obtener_marcas_fuente(cur, "catalogo")

                leer_cat = not _fuente_sin_cambios(ruta_cat, "Scategoria.dat", marcas_cat)
                leer_prod = not _fuente_sin_cambios(ruta_prod, "Sinventario.dat", marcas_cat)
                leer_dep = not _fuente_sin_cambios(ruta_dep, "Sdepositos.dat", marcas_cat)

                if leer_cat:
                    est_c, cats, total_c = _leer_tabla_estable_normalizada(
                        ruta_cat,
                        ("FD_CODIGO", "FD_DESCRIPCION", "FD_STATUS"),
                        normalizar_categoria,
                        lambda r: r["codigo"],
                        "dbisam_categoria",
                        inc_cat,
                    )
                else:
                    est_c, cats, total_c = "ok", [], 0
                if leer_prod:
                    est_p, prods, total_p = _leer_tabla_estable_normalizada(
                        ruta_prod,
                        ("FI_CODIGO", "FI_DESCRIPCION", "FI_CATEGORIA", "FI_MARCA", "FI_STATUS"),
                        normalizar_producto,
                        lambda r: r["codigo"],
                        "dbisam_producto",
                        inc_cat,
                    )
                else:
                    est_p, prods, total_p = "ok", [], 0
                if leer_dep:
                    est_d, deps, total_d = _leer_tabla_estable_normalizada(
                        ruta_dep,
                        ("FDP_CODIGO", "FDP_DESCRIPCION", "FDP_STATUS"),
                        normalizar_deposito,
                        lambda r: r["codigo"],
                        "dbisam_deposito",
                        inc_cat,
                    )
                else:
                    est_d, deps, total_d = "ok", [], 0

                if leer_prod:
                    codigos_catalogo_leidos = {p["codigo"] for p in prods}

                estable = est_c == "ok" and est_p == "ok" and est_d == "ok"
                escritas = 0
                if not dry_run:
                    with con.cursor() as cur:
                        escritas += _upsert_categorias(cur, cats, leer_cat and est_c == "ok", page_size)
                        escritas += _upsert_productos(cur, prods, leer_prod and est_p == "ok", page_size)
                        escritas += _upsert_depositos(cur, deps, leer_dep and est_d == "ok", page_size)
                        _registrar_incidencias(cur, id_ejecucion, inc_cat, page_size)
                        codigos_catalogo_leidos = _obtener_codigos_catalogo(cur)
                conj = ResultadoConjunto(
                    "catalogo",
                    "ok" if estable else "parcial",
                    (total_c + total_p + total_d) if (leer_cat or leer_prod or leer_dep) else 0,
                    escritas,
                    len(inc_cat),
                    int((time.monotonic() - t0) * 1000),
                )
                if not dry_run:
                    with con.cursor() as cur:
                        marcas_actualizadas = dict(marcas_cat)
                        for ruta, clave, leida, estado in (
                            (ruta_cat, "Scategoria.dat", leer_cat, est_c),
                            (ruta_prod, "Sinventario.dat", leer_prod, est_p),
                            (ruta_dep, "Sdepositos.dat", leer_dep, est_d),
                        ):
                            if leida and estado == "ok":
                                marca = _marca_fuente(ruta)
                                if marca is not None:
                                    marcas_actualizadas[clave] = marca
                        _guardar_estado_conjunto(
                            cur,
                            conj,
                            modo=modo,
                            reconciliado=estable,
                            avanzar_marca=False,
                            marcas_fuente=marcas_actualizadas,
                            actualizar_marcas=True,
                        )
                    con.commit()
            except (OSError, FormatoDBISAMInvalido, psycopg2.Error) as exc:
                con.rollback()
                conj = ResultadoConjunto("catalogo", "error", duracion_ms=int((time.monotonic() - t0) * 1000), mensaje=str(exc))
            res.conjuntos["catalogo"] = conj

        # Existencias
        if "existencias" in objetivos:
            t0 = time.monotonic()
            inc_ex: list[dict[str, Any]] = []
            try:
                ruta_ex = _resolver_archivo(carpeta, "SinvDep.dat")
                with con.cursor() as cur:
                    marcas_ex = _obtener_marcas_fuente(cur, "existencias")
                leer_ex = not _fuente_sin_cambios(ruta_ex, "SinvDep.dat", marcas_ex)
                if leer_ex:
                    est_ex, exs, total_ex = _leer_tabla_estable_normalizada(
                        ruta_ex,
                        ("FT_CODIGOPRODUCTO", "FT_CODIGODEPOSITO", "FT_LOTE", "FT_EXISTENCIA", "FT_TIPO", "FT_STATUS", "FT_VISIBLE"),
                        normalizar_existencia,
                        lambda r: (r["codigo"], r["deposito"], r["lote"]),
                        "dbisam_existencia",
                        inc_ex,
                    )
                else:
                    est_ex, exs, total_ex = "ok", [], 0
                estable = est_ex == "ok"
                escritas = 0
                if not dry_run:
                    with con.cursor() as cur:
                        escritas = _upsert_existencias(cur, exs, leer_ex and estable, page_size)
                        _registrar_incidencias(cur, id_ejecucion, inc_ex, page_size)
                conj = ResultadoConjunto(
                    "existencias",
                    "ok" if estable else "parcial",
                    total_ex if leer_ex else 0,
                    escritas,
                    len(inc_ex),
                    int((time.monotonic() - t0) * 1000),
                )
                if not dry_run:
                    with con.cursor() as cur:
                        marcas_actualizadas = dict(marcas_ex)
                        if leer_ex and est_ex == "ok":
                            marca = _marca_fuente(ruta_ex)
                            if marca is not None:
                                marcas_actualizadas["SinvDep.dat"] = marca
                        _guardar_estado_conjunto(
                            cur,
                            conj,
                            modo=modo,
                            reconciliado=estable,
                            avanzar_marca=False,
                            marcas_fuente=marcas_actualizadas,
                            actualizar_marcas=True,
                        )
                    con.commit()
            except (OSError, FormatoDBISAMInvalido, psycopg2.Error) as exc:
                con.rollback()
                conj = ResultadoConjunto("existencias", "error", duracion_ms=int((time.monotonic() - t0) * 1000), mensaje=str(exc))
            res.conjuntos["existencias"] = conj

        # Precios
        if "precios" in objetivos:
            t0 = time.monotonic()
            inc_pr: list[dict[str, Any]] = []
            try:
                ruta_pr = _resolver_archivo(carpeta, "a2InvCostosPrecios.dat")
                with con.cursor() as cur:
                    marcas_pr = _obtener_marcas_fuente(cur, "precios")
                leer_pr = not _fuente_sin_cambios(ruta_pr, "a2InvCostosPrecios.dat", marcas_pr)
                if leer_pr:
                    est_pr, prs, total_pr = _leer_tabla_estable_normalizada(
                        ruta_pr,
                        (
                            "FIC_CODEITEM",
                            "FIC_COSTOACTEXTRANJERO",
                            "FIC_P01PRECIOSINIMPUESTO",
                            "FIC_P01IPRECIOTOTAL",
                            "FIC_P01PRECIOTOTALEXT",
                            "FIC_IMP01ACTIVO",
                            "FIC_IMP01EXENTO",
                            "FIC_IMP01MONTO",
                        ),
                        normalizar_precio,
                        lambda r: r["codigo"],
                        "dbisam_precio",
                        inc_pr,
                        opcional=True,
                    )
                else:
                    est_pr, prs, total_pr = "ok", [], 0
                if est_pr == "no_disponible":
                    conj = ResultadoConjunto("precios", "no_disponible", mensaje="Archivo ausente")
                    if not dry_run:
                        with con.cursor() as cur:
                            _guardar_estado_conjunto(cur, conj, modo=modo, reconciliado=False, avanzar_marca=False)
                        con.commit()
                else:
                    estable = est_pr == "ok"
                    escritas = 0
                    if not dry_run:
                        with con.cursor() as cur:
                            escritas = _upsert_precios(cur, prs, leer_pr and estable, page_size)
                            _registrar_incidencias(cur, id_ejecucion, inc_pr, page_size)
                    conj = ResultadoConjunto(
                        "precios",
                        "ok" if estable else "parcial",
                        total_pr if leer_pr else 0,
                        escritas,
                        len(inc_pr),
                        int((time.monotonic() - t0) * 1000),
                    )
                    if not dry_run:
                        with con.cursor() as cur:
                            marcas_actualizadas = dict(marcas_pr)
                            if leer_pr and est_pr == "ok":
                                marca = _marca_fuente(ruta_pr)
                                if marca is not None:
                                    marcas_actualizadas["a2InvCostosPrecios.dat"] = marca
                            _guardar_estado_conjunto(
                                cur,
                                conj,
                                modo=modo,
                                reconciliado=estable,
                                avanzar_marca=False,
                                marcas_fuente=marcas_actualizadas,
                                actualizar_marcas=True,
                            )
                        con.commit()
            except (OSError, FormatoDBISAMInvalido, psycopg2.Error) as exc:
                con.rollback()
                conj = ResultadoConjunto("precios", "error", duracion_ms=int((time.monotonic() - t0) * 1000), mensaje=str(exc))
            res.conjuntos["precios"] = conj

        # Proveedores
        if "proveedores" in objetivos:
            t0 = time.monotonic()
            inc_pv: list[dict[str, Any]] = []
            try:
                ruta_pv = _resolver_archivo(carpeta, "Sproveedor.dat")
                ruta_pp = _resolver_archivo(carpeta, "Sprovinvent.dat")
                with con.cursor() as cur:
                    marcas_pv = _obtener_marcas_fuente(cur, "proveedores")
                leer_pv = not _fuente_sin_cambios(ruta_pv, "Sproveedor.dat", marcas_pv)
                leer_pp = not _fuente_sin_cambios(ruta_pp, "Sprovinvent.dat", marcas_pv)
                if leer_pv:
                    est_pv, provs, total_pv = _leer_tabla_estable_normalizada(
                        ruta_pv,
                        ("FP_CODIGO", "FP_DESCRIPCION", "FP_TELEFONO", "FP_EMAIL", "FP_CONTACTO", "FP_RIF", "FP_STATUS"),
                        normalizar_proveedor,
                        lambda r: r["codigo"],
                        "dbisam_proveedor",
                        inc_pv,
                        opcional=True,
                    )
                else:
                    est_pv, provs, total_pv = "ok", [], 0
                if leer_pp:
                    est_pp, rels, total_pp = _leer_tabla_estable_normalizada(
                        ruta_pp,
                        ("FTP_CODEPRODUCTO", "FTP_CODPROVEEDOR"),
                        normalizar_producto_proveedor,
                        lambda r: (r["codigo_producto"], r["codigo_proveedor"]),
                        "dbisam_producto_proveedor",
                        inc_pv,
                        opcional=True,
                    )
                else:
                    est_pp, rels, total_pp = "ok", [], 0
                if est_pv == "no_disponible" or est_pp == "no_disponible":
                    conj = ResultadoConjunto("proveedores", "no_disponible", mensaje="Archivo ausente")
                    if not dry_run:
                        with con.cursor() as cur:
                            _guardar_estado_conjunto(cur, conj, modo=modo, reconciliado=False, avanzar_marca=False)
                        con.commit()
                else:
                    estable = est_pv == "ok" and est_pp == "ok"
                    escritas = 0
                    if not dry_run:
                        with con.cursor() as cur:
                            escritas = _upsert_proveedores(
                                cur,
                                provs,
                                rels,
                                (leer_pv and leer_pp and estable),
                                page_size,
                            )
                            _registrar_incidencias(cur, id_ejecucion, inc_pv, page_size)
                    conj = ResultadoConjunto(
                        "proveedores",
                        "ok" if estable else "parcial",
                        (total_pv + total_pp) if (leer_pv or leer_pp) else 0,
                        escritas,
                        len(inc_pv),
                        int((time.monotonic() - t0) * 1000),
                    )
                    if not dry_run:
                        with con.cursor() as cur:
                            marcas_actualizadas = dict(marcas_pv)
                            for ruta, clave, leida, estado in (
                                (ruta_pv, "Sproveedor.dat", leer_pv, est_pv),
                                (ruta_pp, "Sprovinvent.dat", leer_pp, est_pp),
                            ):
                                if leida and estado == "ok":
                                    marca = _marca_fuente(ruta)
                                    if marca is not None:
                                        marcas_actualizadas[clave] = marca
                            _guardar_estado_conjunto(
                                cur,
                                conj,
                                modo=modo,
                                reconciliado=estable,
                                avanzar_marca=False,
                                marcas_fuente=marcas_actualizadas,
                                actualizar_marcas=True,
                            )
                        con.commit()
            except (OSError, FormatoDBISAMInvalido, psycopg2.Error) as exc:
                con.rollback()
                conj = ResultadoConjunto("proveedores", "error", duracion_ms=int((time.monotonic() - t0) * 1000), mensaje=str(exc))
            res.conjuntos["proveedores"] = conj

        # Tasas
        if "tasas" in objetivos:
            t0 = time.monotonic()
            inc_ts: list[dict[str, Any]] = []
            try:
                ruta_ts = _resolver_archivo(carpeta, "Smoneda.dat")
                with con.cursor() as cur:
                    marcas_ts = _obtener_marcas_fuente(cur, "tasas")
                leer_ts = not _fuente_sin_cambios(ruta_ts, "Smoneda.dat", marcas_ts)
                if leer_ts:
                    est_ts, tasas, total_ts = _leer_tabla_estable_normalizada(
                        ruta_ts,
                        ("FM_CODE", "FM_DESCRIPCION", "FM_FACTOR", "FM_STATUS"),
                        normalizar_tasa,
                        lambda r: r["codigo"],
                        "dbisam_tasa",
                        inc_ts,
                        opcional=True,
                    )
                else:
                    est_ts, tasas, total_ts = "ok", [], 0
                if est_ts == "no_disponible":
                    conj = ResultadoConjunto("tasas", "no_disponible", mensaje="Archivo ausente")
                    if not dry_run:
                        with con.cursor() as cur:
                            _guardar_estado_conjunto(cur, conj, modo=modo, reconciliado=False, avanzar_marca=False)
                        con.commit()
                else:
                    estable = est_ts == "ok"
                    escritas = 0
                    if not dry_run:
                        with con.cursor() as cur:
                            escritas = _upsert_tasas(cur, tasas, leer_ts and estable, page_size)
                            _registrar_incidencias(cur, id_ejecucion, inc_ts, page_size)
                    conj = ResultadoConjunto(
                        "tasas",
                        "ok" if estable else "parcial",
                        total_ts if leer_ts else 0,
                        escritas,
                        len(inc_ts),
                        int((time.monotonic() - t0) * 1000),
                    )
                    if not dry_run:
                        with con.cursor() as cur:
                            marcas_actualizadas = dict(marcas_ts)
                            if leer_ts and est_ts == "ok":
                                marca = _marca_fuente(ruta_ts)
                                if marca is not None:
                                    marcas_actualizadas["Smoneda.dat"] = marca
                            _guardar_estado_conjunto(
                                cur,
                                conj,
                                modo=modo,
                                reconciliado=estable,
                                avanzar_marca=False,
                                marcas_fuente=marcas_actualizadas,
                                actualizar_marcas=True,
                            )
                        con.commit()
            except (OSError, FormatoDBISAMInvalido, psycopg2.Error) as exc:
                con.rollback()
                conj = ResultadoConjunto("tasas", "error", duracion_ms=int((time.monotonic() - t0) * 1000), mensaje=str(exc))
            res.conjuntos["tasas"] = conj

        # Ventas
        if "ventas" in objetivos:
            t0 = time.monotonic()
            inc_vn: list[dict[str, Any]] = []
            try:
                with con.cursor() as cur:
                    cur.execute(
                        "SELECT marca_agua, ultima_reconciliacion FROM dbisam_sync_estado WHERE tabla = 'ventas'"
                    )
                    fila_est = cur.fetchone()
                    marca_actual: dt.datetime | None = fila_est[0] if fila_est else None
                    ultima_rec: dt.datetime | None = fila_est[1] if fila_est else None
                    cur.execute("SELECT COUNT(*) FROM dbisam_venta")
                    destino_vacio = int(cur.fetchone()[0]) == 0
                    marcas_vn = _obtener_marcas_fuente(cur, "ventas")

                ruta_cab = _resolver_archivo(carpeta, "SOperacionInv.dat")
                ruta_lin = _resolver_archivo(carpeta, "SDetalleVenta.dat")
                ruta_comp = _resolver_archivo(carpeta, "SDetalleCompra.dat")
                ruta_usuarios = _resolver_archivo(carpeta, "Susuarios.dat")
                usuarios_cambiaron = not _fuente_sin_cambios(
                    ruta_usuarios, "Susuarios.dat", marcas_vn
                )

                reconciliacion_vencida = requiere_reconciliacion(
                    ultima_rec,
                    _ahora_utc(),
                    settings.dbisam_sync_reconciliacion_horas,
                )
                cabeceras_cambiaron = not _fuente_sin_cambios(
                    ruta_cab, "SOperacionInv.dat", marcas_vn
                )
                lineas_venta_cambiaron = not _fuente_sin_cambios(
                    ruta_lin, "SDetalleVenta.dat", marcas_vn
                )
                compras_cambiaron = _fuente_cambio(
                    ruta_comp, "SDetalleCompra.dat", marcas_vn
                )
                plan = _planificar_lectura_ventas(
                    modo=modo,
                    destino_vacio=destino_vacio,
                    marca_actual=marca_actual,
                    reconciliacion_vencida=reconciliacion_vencida,
                    usuarios_cambiaron=usuarios_cambiaron,
                    cabeceras_cambiaron=cabeceras_cambiaron,
                    lineas_venta_cambiaron=lineas_venta_cambiaron,
                    compras_cambiaron=compras_cambiaron,
                )
                es_reconciliacion = plan["es_reconciliacion"]
                es_completa = plan["es_completa"]
                procesar_ventas = plan["procesar_ventas"]
                procesar_compras = plan["procesar_compras"]
                leer_cabeceras = plan["leer_cabeceras"]
                leer_lineas_venta = plan["leer_lineas_venta"]
                leer_compras = plan["leer_compras"]
                leer_usuarios = plan["leer_usuarios"]

                campos_detalle = (
                    "FDI_AUTOINCREMENT",
                    "FDI_OPERACION_AUTOINCREMENT",
                    "FDI_LINEA",
                    "FDI_DOCUMENTO",
                    "FDI_TIPOOPERACION",
                    "FDI_STATUS",
                    "FDI_VISIBLE",
                    "FDI_CODIGO",
                    "FDI_CANTIDAD",
                    "FDI_FECHAOPERACION",
                    "FDI_PRECIOCONDESCUENTO",
                    "FDI_PRECIOSINDESCUENTO",
                    "FDI_COSTOACTUALEXT",
                )
                if leer_cabeceras:
                    est_cab, cabs_norm, total_cab = _leer_tabla_estable_normalizada(
                        ruta_cab,
                        (
                            "FTI_AUTOINCREMENT",
                            "FTI_TIPO",
                            "FTI_DOCUMENTO",
                            "FTI_STATUS",
                            "FTI_VISIBLE",
                            "FTI_TOTALNETO",
                            "FTI_FACTORREFERENCIA",
                            "FTI_FECHAEMISION",
                            "FTI_HORA",
                            "FTI_FECHAFACTURA",
                            "FTI_DEPOSITOSOURCE",
                            "FTI_PERSONACONTACTO",
                            "FTI_USER",
                        ),
                        normalizar_venta_cabecera,
                        lambda r: (r["id_operacion"], r["tipo"]),
                        "dbisam_venta",
                        inc_vn,
                        recolectar_incidencias=procesar_ventas,
                    )
                else:
                    est_cab, cabs_norm, total_cab = "ok", [], 0

                if leer_lineas_venta:
                    est_lin, lins_norm, total_lin = _leer_tabla_estable_normalizada(
                        ruta_lin,
                        campos_detalle,
                        normalizar_venta_linea,
                        lambda r: r["id_linea"],
                        "dbisam_venta_linea",
                        inc_vn,
                    )
                else:
                    est_lin, lins_norm, total_lin = "ok", [], 0

                if leer_compras:
                    est_comp, comp_norm, total_comp = _leer_tabla_estable_normalizada(
                        ruta_comp,
                        (*campos_detalle, "FDI_CLIENTEPROVEEDOR"),
                        lambda f: normalizar_venta_linea(f, tabla="dbisam_compra_linea"),
                        lambda r: r["id_linea"],
                        "dbisam_compra_linea",
                        inc_vn,
                        opcional=True,
                    )
                else:
                    est_comp, comp_norm, total_comp = "ok", [], 0

                if leer_usuarios:
                    est_usuarios, cr_usuarios = _leer_tabla_estable(
                        ruta_usuarios, ("Code", "Nombre")
                    )
                    total_usuarios = len(cr_usuarios)
                else:
                    est_usuarios, cr_usuarios = "ok", []
                    total_usuarios = 0

                usuarios_por_id: dict[int, str] = {}
                if procesar_ventas:
                    for fila_usuario in cr_usuarios:
                        valor_id_usuario = fila_usuario.get("Code")
                        id_usuario = (
                            valor_id_usuario
                            if isinstance(valor_id_usuario, int)
                            and not isinstance(valor_id_usuario, bool)
                            else None
                        )
                        nombre_usuario = str(fila_usuario.get("Nombre") or "").strip()
                        if id_usuario is None or not nombre_usuario:
                            inc_vn.append(
                                {
                                    "tabla": "dbisam_venta",
                                    "clave": None,
                                    "motivo": "usuario_origen_invalido",
                                    "datos": {},
                                }
                            )
                            continue
                        if id_usuario in usuarios_por_id:
                            inc_vn.append(
                                {
                                    "tabla": "dbisam_venta",
                                    "clave": str(id_usuario),
                                    "motivo": "usuario_origen_duplicado",
                                    "datos": {},
                                }
                            )
                            continue
                        usuarios_por_id[id_usuario] = nombre_usuario

                    for cabecera in cabs_norm:
                        id_usuario = cabecera.pop("id_usuario", None)
                        cabecera["usuario"] = usuarios_por_id.get(id_usuario, "")
                        if id_usuario is not None and not cabecera["usuario"]:
                            inc_vn.append(
                                {
                                    "tabla": "dbisam_venta",
                                    "clave": f"{cabecera['id_operacion']}:{cabecera['tipo']}",
                                    "motivo": "usuario_sin_mapeo",
                                    "datos": {},
                                }
                            )

                lectura_estable = (
                    est_cab == "ok"
                    and est_lin == "ok"
                    and est_comp in {"ok", "no_disponible"}
                    and est_usuarios == "ok"
                )

                if es_completa and desde is None and hasta is None:
                    cabs_sel = cabs_norm if procesar_ventas else []
                    lins_sel = lins_norm if procesar_ventas else []
                    comp_sel = comp_norm if procesar_compras else []
                else:
                    win_desde, win_hasta = calcular_ventana(
                        marca_actual,
                        settings.dbisam_sync_solape_dias,
                        settings.dbisam_sync_recuperacion_dias,
                        _ahora_local(),
                    )
                    if desde is not None:
                        d_ts = dt.datetime.combine(desde, dt.time.min)
                        win_desde = max(win_desde, d_ts) if win_desde is not None else d_ts
                    if hasta is not None:
                        win_hasta = dt.datetime.combine(hasta, dt.time.max)
                    if procesar_ventas:
                        cabs_sel, lins_sel = seleccionar_operaciones_ventana(
                            cabs_norm, lins_norm, win_desde, win_hasta
                        )
                    else:
                        cabs_sel, lins_sel = [], []
                    if procesar_compras:
                        _, comp_sel = seleccionar_operaciones_ventana(
                            cabs_norm, comp_norm, win_desde, win_hasta
                        )
                    else:
                        comp_sel = []

                # Incidencias cruzadas sobre el subconjunto seleccionado
                cabs_por_id = {(c["id_operacion"], c["tipo"]): c for c in cabs_norm}
                for l in lins_sel:
                    cab = cabs_por_id.get((l["id_operacion"], l["tipo_operacion"]))
                    if cab is None:
                        inc_vn.append(
                            {
                                "tabla": "dbisam_venta_linea",
                                "clave": str(l["id_linea"]),
                                "motivo": "linea_sin_cabecera",
                                "datos": {"id_operacion": l["id_operacion"], "tipo": l["tipo_operacion"]},
                            }
                        )
                    elif l["documento"] and cab["documento"] and l["documento"] != cab["documento"]:
                        inc_vn.append(
                            {
                                "tabla": "dbisam_venta_linea",
                                "clave": str(l["id_linea"]),
                                "motivo": "documento_incoherente",
                                "datos": {"linea_doc": l["documento"], "cab_doc": cab["documento"]},
                            }
                        )
                    if codigos_catalogo_leidos is not None and l["estado"] == 1 and l["codigo"] not in codigos_catalogo_leidos:
                        inc_vn.append(
                            {
                                "tabla": "dbisam_venta_linea",
                                "clave": str(l["id_linea"]),
                                "motivo": "producto_sin_catalogo",
                                "datos": {"codigo": l["codigo"]},
                            }
                        )

                nueva_marca = (
                    calcular_marca_agua(cabs_norm, lins_norm)
                    if procesar_ventas
                    else None
                )
                marcar_ausencias = es_reconciliacion and lectura_estable and desde is None and hasta is None
                escritas = 0
                if not dry_run:
                    with con.cursor() as cur:
                        if procesar_ventas:
                            escritas = _upsert_ventas(
                                cur,
                                cabs_sel,
                                lins_sel,
                                reconciliar=marcar_ausencias,
                                page_size=page_size,
                                incidencias=inc_vn,
                            )
                        if procesar_compras and est_comp == "ok":
                            escritas += _upsert_operacion_lineas(
                                cur,
                                "dbisam_compra_linea",
                                comp_sel,
                                reconciliar=marcar_ausencias,
                                page_size=page_size,
                            )
                        _registrar_incidencias(cur, id_ejecucion, inc_vn, page_size)

                conj = ResultadoConjunto(
                    "ventas",
                    "ok" if lectura_estable else "parcial",
                    total_cab + total_lin + total_comp + total_usuarios,
                    escritas,
                    len(inc_vn),
                    int((time.monotonic() - t0) * 1000),
                )
                if not dry_run:
                    with con.cursor() as cur:
                        marcas_actualizadas = dict(marcas_vn)
                        if lectura_estable:
                            for ruta, clave, leida in (
                                # Las cabeceras también se marcan cuando solo se
                                # leyeron como contexto para la ventana de compras.
                                (ruta_cab, "SOperacionInv.dat", leer_cabeceras),
                                (ruta_lin, "SDetalleVenta.dat", leer_lineas_venta),
                                (ruta_comp, "SDetalleCompra.dat", leer_compras),
                                (ruta_usuarios, "Susuarios.dat", leer_usuarios),
                            ):
                                if leida:
                                    marca = _marca_fuente(ruta)
                                    if marca is not None:
                                        marcas_actualizadas[clave] = marca
                        _guardar_estado_conjunto(
                            cur,
                            conj,
                            modo=modo,
                            marca_agua=nueva_marca,
                            reconciliado=marcar_ausencias,
                            avanzar_marca=lectura_estable and nueva_marca is not None,
                            marcas_fuente=marcas_actualizadas,
                            actualizar_marcas=True,
                        )
                    con.commit()
            except (OSError, FormatoDBISAMInvalido, psycopg2.Error) as exc:
                con.rollback()
                conj = ResultadoConjunto("ventas", "error", duracion_ms=int((time.monotonic() - t0) * 1000), mensaje=str(exc))
            res.conjuntos["ventas"] = conj

        # Resultado global y retencion
        estados = [c.resultado for c in res.conjuntos.values()]
        if any(e == "error" for e in estados):
            res.resultado = "parcial" if any(e == "ok" for e in estados) else "error"
        elif any(e == "parcial" for e in estados):
            res.resultado = "parcial"
        elif estados and all(e == "no_disponible" for e in estados):
            res.resultado = "no_disponible"
        else:
            res.resultado = "ok"

        if not dry_run and id_ejecucion is not None:
            total_leidas = sum(c.filas_leidas for c in res.conjuntos.values())
            total_escritas = sum(c.filas_escritas for c in res.conjuntos.values())
            total_inc = sum(c.filas_incidencia for c in res.conjuntos.values())
            total_ms = sum(c.duracion_ms for c in res.conjuntos.values())
            with con.cursor() as cur:
                cur.execute(
                    """
                    UPDATE dbisam_sync_ejecucion
                       SET fin = CURRENT_TIMESTAMP,
                           filas_leidas = %s,
                           filas_escritas = %s,
                           filas_incidencia = %s,
                           resultado = %s,
                           duracion_ms = %s,
                           mensaje = %s
                     WHERE id_ejecucion = %s
                    """,
                    (total_leidas, total_escritas, total_inc, res.resultado, total_ms, res.mensaje or None, id_ejecucion),
                )
                cur.execute(
                    "DELETE FROM dbisam_sync_incidencia WHERE detectada_en < CURRENT_TIMESTAMP - INTERVAL '90 days'"
                )
                cur.execute(
                    "DELETE FROM dbisam_sync_ejecucion WHERE inicio < CURRENT_TIMESTAMP - INTERVAL '365 days'"
                )
            con.commit()

        return res
    finally:
        if lock_tomado:
            try:
                con.autocommit = True
                with con.cursor() as cur:
                    cur.execute("SELECT pg_advisory_unlock(hashtext(%s))", (LOCK_NOMBRE,))
            except psycopg2.Error:
                pass
        con.close()
