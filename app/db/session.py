"""Pool de conexiones a PostgreSQL (RNF-01, RNF-03).

La aplicacion usa dos bases independientes, cada una con su propio pool:

* ``ferreteria_rag``      -> catalogo de productos.
* ``ferreteria_usuarios`` -> usuarios, roles y bitacora.

Los pools se crean de forma diferida (en el primer uso) para que importar la
aplicacion no dependa de que la base este levantada.
"""

from __future__ import annotations

import logging
import sys
import threading
import time
from contextlib import contextmanager
from typing import Any, Iterable, Iterator

import psycopg2
from psycopg2 import pool as pg_pool
from psycopg2.extras import RealDictCursor

from app.config import get_settings

logger = logging.getLogger("ferreteria.pool")
TIEMPO_ESPERA_POOL_SEGUNDOS = 10
UMBRAL_ESPERA_POOL_AVISO_SEGUNDOS = 0.25
UMBRAL_CONEXION_OCUPADA_AVISO_SEGUNDOS = 1.0


def _dsn_para_conexion(dsn: str) -> tuple[str, str]:
    parametros = psycopg2.extensions.parse_dsn(dsn)
    host = parametros.get("host", "")
    if sys.platform == "win32" and host.lower() == "localhost":
        return (
            psycopg2.extensions.make_dsn(dsn, hostaddr="127.0.0.1"),
            "127.0.0.1",
        )
    return dsn, host or "local"


class BaseDeDatosNoDisponible(RuntimeError):
    """No fue posible obtener una conexion a PostgreSQL."""


class _PoolDiferido:
    """Envuelve un ThreadedConnectionPool creado bajo demanda."""

    def __init__(self, nombre: str, obtener_dsn) -> None:
        self._nombre = nombre
        self._obtener_dsn = obtener_dsn
        self._pool: pg_pool.ThreadedConnectionPool | None = None
        self._semaforo: threading.BoundedSemaphore | None = None
        self._candado = threading.Lock()

    def _crear(self) -> pg_pool.ThreadedConnectionPool:
        config = get_settings()
        dsn = self._obtener_dsn(config)

        if not dsn or not dsn.strip():
            raise BaseDeDatosNoDisponible(
                f"No hay cadena de conexion configurada para {self._nombre}"
            )

        try:
            dsn_conexion, host_conexion = _dsn_para_conexion(dsn)
            logger.info(
                "Creando pool PostgreSQL: base=%s host=%s minimo=%s maximo=%s",
                self._nombre,
                host_conexion,
                config.db_pool_minimo,
                config.db_pool_maximo,
            )
            pool = pg_pool.ThreadedConnectionPool(
                config.db_pool_minimo,
                config.db_pool_maximo,
                dsn=dsn_conexion,
                connect_timeout=5,
                application_name=f"ferreteria-api-{self._nombre}",
            )
            self._semaforo = threading.BoundedSemaphore(config.db_pool_maximo)
            return pool
        except psycopg2.Error as exc:
            raise BaseDeDatosNoDisponible(
                f"No se pudo conectar a {self._nombre}: {exc}"
            ) from exc

    def obtener(self):
        if self._pool is None:
            with self._candado:
                if self._pool is None:
                    self._pool = self._crear()
        return self._pool

    def _obtener_conexion(self, pool):
        """Pide una conexion y descarta las que PostgreSQL ya cerro.

        Un servidor PostgreSQL puede cerrar conexiones inactivas (reinicio,
        timeout del servidor). El pool las sigue entregando y reutilizarlas
        rompe la peticion con ``InterfaceError: connection already closed``.
        La conexion cerrada se devuelve marcada para cierre y se pide otra.
        """
        for _ in range(2):
            conexion = pool.getconn()
            if getattr(conexion, "closed", 0) == 0:
                return conexion
            pool.putconn(conexion, close=True)

        raise BaseDeDatosNoDisponible(
            f"Las conexiones de {self._nombre} estan cerradas; "
            "reintente cuando la base vuelva a estar disponible"
        )

    @contextmanager
    def cursor(self, *, commit: bool = True) -> Iterator[RealDictCursor]:
        """Entrega un cursor y gestiona la transaccion.

        Si el bloque termina sin error se confirma; si hay excepcion se
        revierte. La conexion siempre vuelve al pool.
        """
        pool = self.obtener()
        semaforo = self._semaforo
        if semaforo is None:
            raise BaseDeDatosNoDisponible(
                f"El pool de {self._nombre} no esta inicializado correctamente"
            )
        inicio_espera = time.perf_counter()
        if not semaforo.acquire(timeout=TIEMPO_ESPERA_POOL_SEGUNDOS):
            raise BaseDeDatosNoDisponible(
                f"Tiempo agotado esperando una conexion para {self._nombre}"
            )
        espera = time.perf_counter() - inicio_espera
        if espera >= UMBRAL_ESPERA_POOL_AVISO_SEGUNDOS:
            logger.warning(
                "Espera de pool: base=%s segundos=%.3f maximo=%s",
                self._nombre,
                espera,
                pool.maxconn,
            )

        conexion = None
        inicio_uso = None
        try:
            inicio_obtencion = time.perf_counter()
            try:
                conexion = self._obtener_conexion(pool)
            except pg_pool.PoolError as exc:
                raise BaseDeDatosNoDisponible(
                    f"Sin conexiones disponibles para {self._nombre}"
                ) from exc
            obtencion = time.perf_counter() - inicio_obtencion
            if obtencion >= UMBRAL_ESPERA_POOL_AVISO_SEGUNDOS:
                logger.warning(
                    "Adquisicion de conexion: base=%s segundos=%.3f",
                    self._nombre,
                    obtencion,
                )
            inicio_uso = time.perf_counter()
            with conexion:
                with conexion.cursor(cursor_factory=RealDictCursor) as cur:
                    yield cur
                if not commit:
                    conexion.rollback()
        finally:
            try:
                if conexion is not None and inicio_uso is not None:
                    uso = time.perf_counter() - inicio_uso
                    if uso >= UMBRAL_CONEXION_OCUPADA_AVISO_SEGUNDOS:
                        logger.warning(
                            "Conexion ocupada: base=%s segundos=%.3f",
                            self._nombre,
                            uso,
                        )
                    pool.putconn(conexion)
            finally:
                semaforo.release()

    def cerrar(self) -> None:
        with self._candado:
            if self._pool is not None:
                self._pool.closeall()
                self._pool = None
                self._semaforo = None


_pool_rag = _PoolDiferido("ferreteria_rag", lambda c: c.database_url_rag)
_pool_usuarios = _PoolDiferido("ferreteria_usuarios", lambda c: c.database_url_usuarios)


def cursor_rag(*, commit: bool = True):
    """Cursor sobre la base del catalogo."""
    return _pool_rag.cursor(commit=commit)


def cursor_usuarios(*, commit: bool = True):
    """Cursor sobre la base de usuarios y auditoria."""
    return _pool_usuarios.cursor(commit=commit)


def consultar_uno(sql: str, parametros: Iterable[Any] | None = None, *, rag: bool = False):
    """Ejecuta un SELECT y devuelve la primera fila como diccionario."""
    fabrica = cursor_rag if rag else cursor_usuarios
    with fabrica(commit=False) as cur:
        cur.execute(sql, tuple(parametros or ()))
        return cur.fetchone()


def consultar_todos(sql: str, parametros: Iterable[Any] | None = None, *, rag: bool = False):
    """Ejecuta un SELECT y devuelve todas las filas."""
    fabrica = cursor_rag if rag else cursor_usuarios
    with fabrica(commit=False) as cur:
        cur.execute(sql, tuple(parametros or ()))
        return cur.fetchall()


def ejecutar(sql: str, parametros: Iterable[Any] | None = None, *, rag: bool = False):
    """Ejecuta un INSERT/UPDATE/DELETE y devuelve la primera fila si la hay."""
    fabrica = cursor_rag if rag else cursor_usuarios
    with fabrica(commit=True) as cur:
        cur.execute(sql, tuple(parametros or ()))
        if cur.description is None:
            return None
        return cur.fetchone()


def cerrar_pools() -> None:
    """Cierra todos los pools (apagado ordenado de la aplicacion)."""
    _pool_rag.cerrar()
    _pool_usuarios.cerrar()
