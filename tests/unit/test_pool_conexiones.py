"""Pruebas unitarias del pool de conexiones (RNF-01).

Cubren el caso que aparece cuando PostgreSQL cierra conexiones inactivas: el
pool devuelve una conexion ya cerrada y la API no debe reutilizarla.
"""

from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from psycopg2.extensions import parse_dsn
from psycopg2.pool import PoolError

from app.db.session import BaseDeDatosNoDisponible, _PoolDiferido
from app.db.session import _dsn_para_conexion


class ConexionFalsa:
    def __init__(self, cerrada: bool = False) -> None:
        self.closed = 1 if cerrada else 0


class PoolFalso:
    def __init__(self, conexiones: list[ConexionFalsa]) -> None:
        self._cola = list(conexiones)
        self.devuelta: list[tuple[ConexionFalsa, bool]] = []

    def getconn(self) -> ConexionFalsa:
        return self._cola.pop(0)

    def putconn(self, conexion: ConexionFalsa, close: bool = False) -> None:
        self.devuelta.append((conexion, close))


class CursorOperativoFalso:
    def __enter__(self):
        return self

    def __exit__(self, *_args) -> None:
        return None


class ConexionOperativaFalsa(ConexionFalsa):
    def __enter__(self):
        return self

    def __exit__(self, *_args) -> None:
        return None

    def cursor(self, *, cursor_factory=None):
        return CursorOperativoFalso()


class PoolConcurrenteFalso:
    def __init__(self) -> None:
        self._candado = threading.Lock()
        self.activas = 0
        self.maximo_activas = 0

    def getconn(self) -> ConexionOperativaFalsa:
        with self._candado:
            if self.activas:
                raise PoolError("pool agotado")
            self.activas += 1
            self.maximo_activas = max(self.maximo_activas, self.activas)
        return ConexionOperativaFalsa()

    def putconn(self, _conexion, close: bool = False) -> None:
        with self._candado:
            self.activas -= 1


class TestConexionesCerradas:
    def test_descarta_la_cerrada_y_entrega_la_siguiente(self):
        cerrada = ConexionFalsa(cerrada=True)
        viva = ConexionFalsa()
        pool = PoolFalso([cerrada, viva])
        diferido = _PoolDiferido("prueba", lambda _config: "")

        assert diferido._obtener_conexion(pool) is viva
        assert pool.devuelta == [(cerrada, True)]

    def test_si_todas_estan_cerradas_avisa_sin_reutilizarlas(self):
        primera = ConexionFalsa(cerrada=True)
        segunda = ConexionFalsa(cerrada=True)
        pool = PoolFalso([primera, segunda])
        diferido = _PoolDiferido("prueba", lambda _config: "")

        with pytest.raises(BaseDeDatosNoDisponible):
            diferido._obtener_conexion(pool)

        assert [conexion for conexion, _ in pool.devuelta] == [primera, segunda]
        assert all(cerrar for _, cerrar in pool.devuelta)


def test_localhost_usa_ipv4_en_windows(monkeypatch):
    monkeypatch.setattr("app.db.session.sys.platform", "win32")
    dsn = "postgresql://usuario:clave@localhost:5432/ferreteria_usuarios"

    dsn_conexion, host = _dsn_para_conexion(dsn)

    assert host == "127.0.0.1"
    parametros = parse_dsn(dsn_conexion)
    assert parametros["host"] == "localhost"
    assert parametros["hostaddr"] == "127.0.0.1"


def test_no_cambia_host_remoto_en_windows(monkeypatch):
    monkeypatch.setattr("app.db.session.sys.platform", "win32")
    dsn = "postgresql://usuario:clave@postgres.interno:5432/ferreteria_usuarios"

    assert _dsn_para_conexion(dsn) == (dsn, "postgres.interno")


def test_espera_una_conexion_libre_en_vez_de_fallar_por_saturacion():
    pool = PoolConcurrenteFalso()
    diferido = _PoolDiferido("prueba", lambda _config: "")
    diferido._pool = pool
    diferido._semaforo = threading.BoundedSemaphore(1)

    def usar_conexion():
        with diferido.cursor():
            time.sleep(0.02)

    with ThreadPoolExecutor(max_workers=3) as ejecutor:
        list(ejecutor.map(lambda _indice: usar_conexion(), range(3)))

    assert pool.maximo_activas == 1
    assert pool.activas == 0


def test_agotar_tiempo_de_espera_de_pool_reporta_error(monkeypatch):
    diferido = _PoolDiferido("prueba", lambda _config: "")
    diferido._pool = PoolFalso([])
    diferido._semaforo = threading.BoundedSemaphore(1)
    diferido._semaforo.acquire()
    monkeypatch.setattr(
        "app.db.session.TIEMPO_ESPERA_POOL_SEGUNDOS", 0.01
    )

    with pytest.raises(BaseDeDatosNoDisponible, match="Tiempo agotado"):
        with diferido.cursor():
            pass

    diferido._semaforo.release()
