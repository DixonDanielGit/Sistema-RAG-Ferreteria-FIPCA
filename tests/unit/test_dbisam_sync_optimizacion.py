"""Optimizaciones de lectura streaming y planificacion de ventas DBISAM."""

from __future__ import annotations

import datetime as dt
import logging
import struct
from pathlib import Path
from types import SimpleNamespace

from app.services import dbisam_lector
from app.services import dbisam_sync as sync
from tests.unit.test_dbisam_lector import _tabla_dbisam


def test_iterar_tabla_dbisam_lee_por_bloques_y_sin_read_bytes(tmp_path, monkeypatch):
    ruta = tmp_path / "Tabla.dat"
    tamano_fila = 48
    filas_bytes = []
    for codigo, existencia, activa in [
        ("COD-00", 1.5, True),
        ("COD-01", 2.5, False),
        ("COD-02", 3.5, True),
        ("COD-03", 4.5, True),
    ]:
        fila = bytearray(tamano_fila)
        if activa:
            fila[26] = 1
            fila[27:33] = codigo.encode("ascii").ljust(6, b"\x00")
            fila[34] = 1
            struct.pack_into("<d", fila, 35, existencia)
        else:
            fila[0] = 1
            fila[26] = 1
            fila[27:33] = codigo.encode("ascii").ljust(6, b"\x00")
            fila[34] = 1
            struct.pack_into("<d", fila, 35, existencia)
        filas_bytes.append(bytes(fila))

    _tabla_dbisam(
        ruta,
        [
            ("CODIGO", 1, 6, 27),
            ("EXISTENCIA", 5383, 0, 35),
        ],
        filas_bytes,
        tamano_fila,
    )
    contenido_original = ruta.read_bytes()
    modos_apertura: list[str] = []
    abrir_original = Path.open

    def abrir_registrando(self, mode="r", *args, **kwargs):
        if self == ruta:
            modos_apertura.append(mode)
        return abrir_original(self, mode, *args, **kwargs)

    def no_leer_todo(self):
        raise AssertionError("No debe cargar todo el archivo con read_bytes")

    monkeypatch.setattr(Path, "open", abrir_registrando)
    monkeypatch.setattr(Path, "read_bytes", no_leer_todo)
    # Un tamaño menor que una fila obliga a recorrer varios bloques.
    monkeypatch.setattr(dbisam_lector, "_BLOQUE_LECTURA", 32)

    filas = list(dbisam_lector.iterar_tabla_dbisam(ruta, ("CODIGO", "EXISTENCIA")))

    assert filas == [
        {"CODIGO": "COD-00", "EXISTENCIA": 1.5},
        {"CODIGO": "COD-02", "EXISTENCIA": 3.5},
        {"CODIGO": "COD-03", "EXISTENCIA": 4.5},
    ]
    assert modos_apertura == ["rb"]
    # La fuente queda intacta; se lee con el método original guardado.
    with abrir_original(ruta, "rb") as archivo:
        assert archivo.read() == contenido_original


def _plan(**cambios):
    base = {
        "modo": "auto",
        "destino_vacio": False,
        "marca_actual": dt.datetime(2026, 12, 20, 10, 0),
        "reconciliacion_vencida": False,
        "usuarios_cambiaron": False,
        "cabeceras_cambiaron": False,
        "lineas_venta_cambiaron": False,
        "compras_cambiaron": False,
    }
    base.update(cambios)
    return sync._planificar_lectura_ventas(**base)


def test_plan_de_ventas_solo_relee_compras_si_solo_cambio_compras():
    plan = _plan(compras_cambiaron=True)

    assert plan["procesar_compras"] is True
    assert plan["procesar_ventas"] is False
    assert plan["leer_cabeceras"] is True  # contexto para la ventana
    assert plan["leer_lineas_venta"] is False
    assert plan["leer_usuarios"] is False
    assert plan["es_reconciliacion"] is False


def test_plan_de_ventas_cambio_de_usuarios_no_relee_compras():
    plan = _plan(usuarios_cambiaron=True)

    assert plan["procesar_ventas"] is True
    assert plan["procesar_compras"] is False
    assert plan["leer_compras"] is False
    assert plan["leer_lineas_venta"] is True
    assert plan["leer_usuarios"] is True


def test_plan_de_ventas_solo_lineas_no_relee_compras_ni_usuarios_extra():
    plan = _plan(lineas_venta_cambiaron=True)

    assert plan["procesar_ventas"] is True
    assert plan["procesar_compras"] is False
    assert plan["leer_compras"] is False
    assert plan["leer_usuarios"] is True


def test_plan_de_ventas_sin_cambios_no_lee_archivos():
    plan = _plan()

    assert plan["procesar_ventas"] is False
    assert plan["procesar_compras"] is False
    assert plan["leer_cabeceras"] is False
    assert plan["leer_lineas_venta"] is False
    assert plan["leer_compras"] is False
    assert plan["leer_usuarios"] is False


def test_plan_de_ventas_reconciliacion_completa_lee_todo():
    por_tiempo = _plan(reconciliacion_vencida=True)
    assert por_tiempo["es_reconciliacion"] is True
    for plan in (por_tiempo, _plan(modo="completa"), _plan(destino_vacio=True)):
        assert plan["es_completa"] is True
        assert plan["procesar_ventas"] is True
        assert plan["procesar_compras"] is True
        assert plan["leer_cabeceras"] is True
        assert plan["leer_lineas_venta"] is True
        assert plan["leer_compras"] is True
        assert plan["leer_usuarios"] is True


def test_normalizacion_streaming_deduplica_y_registra_duplicados(
    tmp_path, caplog
):
    caplog.set_level(logging.INFO, logger="ferreteria.sincronizacion.dbisam")
    ruta = tmp_path / "Duplicados.dat"
    tamano_fila = 40

    def fila(codigo: str, valor: int) -> bytes:
        datos = bytearray(tamano_fila)
        datos[26] = 1
        datos[27:31] = codigo.encode("ascii").ljust(4, b"\x00")
        datos[32] = 1
        struct.pack_into("<i", datos, 33, valor)
        return bytes(datos)

    _tabla_dbisam(
        ruta,
        [
            ("CODIGO", 1, 4, 27),
            ("VALOR", 6, 0, 33),
        ],
        [fila("A", 1), fila("B", 2), fila("A", 3)],
        tamano_fila,
    )
    contenido_original = ruta.read_bytes()
    incidencias = []

    def normalizar(f):
        return {"codigo": f["CODIGO"], "valor": f["VALOR"]}, []

    estado, registros, total = sync._leer_tabla_estable_normalizada(
        ruta,
        ("CODIGO", "VALOR"),
        normalizar,
        lambda r: r["codigo"],
        "dbisam_prueba",
        incidencias,
    )

    assert estado == "ok"
    assert total == 3
    assert registros == [
        {"codigo": "A", "valor": 3},
        {"codigo": "B", "valor": 2},
    ]
    assert incidencias == [
        {
            "tabla": "dbisam_prueba",
            "clave": "A",
            "motivo": "clave_duplicada",
            "datos": {},
        }
    ]
    assert f"archivo={ruta.name}" in caplog.text
    assert f"tamaño_bytes={ruta.stat().st_size}" in caplog.text
    assert "filas_leidas=3 claves_unicas=2 intento=1" in caplog.text
    assert ruta.read_bytes() == contenido_original


class _CursorFalso:
    def __init__(self, conexion):
        self.conexion = conexion
        self._filas: list[tuple] = []
        self.rowcount = 0

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, sql, params=None):
        self.conexion.sqls.append((" ".join(sql.split()), params))
        self._filas = []
        self.rowcount = 0
        if "pg_try_advisory_lock" in sql:
            self._filas = [(True,)]
        elif "pg_backend_pid" in sql:
            self._filas = [(123,)]
        elif "INSERT INTO dbisam_sync_ejecucion" in sql:
            self._filas = [(7,)]
        elif "SELECT marca_agua, ultima_reconciliacion" in sql:
            self._filas = [(self.conexion.marca_actual, self.conexion.ultima_rec)]
        elif "SELECT COUNT(*) FROM dbisam_venta" in sql:
            self._filas = [(1,)]
        elif "SELECT marcas_fuente FROM dbisam_sync_estado" in sql:
            self._filas = [(self.conexion.marcas,)]

    def fetchone(self):
        return self._filas[0] if self._filas else None

    def fetchall(self):
        return list(self._filas)


class _ConexionFalsa:
    def __init__(self, marcas):
        self.marcas = marcas
        self.ahora_local = sync._ahora_local()
        self.marca_actual = self.ahora_local - dt.timedelta(hours=1)
        self.ultima_rec = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=1)
        self.sqls: list[tuple[str, object]] = []

    def cursor(self):
        return _CursorFalso(self)

    def commit(self):
        pass

    def close(self):
        pass


def test_solo_compras_marca_cabeceras_y_la_siguiente_corrida_no_relee(tmp_path, monkeypatch):
    for nombre in (
        "SOperacionInv.dat",
        "SDetalleVenta.dat",
        "SDetalleCompra.dat",
        "Susuarios.dat",
    ):
        (tmp_path / nombre).write_bytes(b"archivo sintetico")

    cabecera = {
        "id_operacion": 1,
        "tipo": 11,
        "emitida_en": sync._ahora_local() - dt.timedelta(days=1),
    }
    linea_compra = {
        "id_linea": 501,
        "id_operacion": 1,
        "tipo_operacion": 11,
        "fecha_operacion": (sync._ahora_local() - dt.timedelta(days=1)).date(),
    }
    marcas = {
        "SOperacionInv.dat": sync._marca_fuente(tmp_path / "SOperacionInv.dat"),
        "SDetalleVenta.dat": sync._marca_fuente(tmp_path / "SDetalleVenta.dat"),
        "Susuarios.dat": sync._marca_fuente(tmp_path / "Susuarios.dat"),
        "SDetalleCompra.dat": '["marca-anterior"]',
    }
    conexion = _ConexionFalsa(marcas)
    monkeypatch.setattr(sync.psycopg2, "connect", lambda *_a, **_k: conexion)
    monkeypatch.setattr(
        sync,
        "get_settings",
        lambda: SimpleNamespace(
            dbisam_data_path=tmp_path,
            database_url_rag="postgresql://prueba",
            dbisam_sync_lote=100,
            dbisam_sync_solape_dias=7,
            dbisam_sync_recuperacion_dias=30,
            dbisam_sync_reconciliacion_horas=168,
            dbisam_sync_timeout_segundos=1800,
        ),
    )

    llamadas: list[str] = []

    def leer_normalizada(ruta, campos, normalizar, clave, tabla, incidencias, **kwargs):
        llamadas.append(ruta.name)
        if ruta.name == "SOperacionInv.dat":
            return "ok", [cabecera], 1
        assert ruta.name == "SDetalleCompra.dat"
        return "ok", [linea_compra], 1

    def no_leer_usuarios(*_args, **_kwargs):
        raise AssertionError("No se deben leer usuarios si solo cambian compras")

    monkeypatch.setattr(sync, "_leer_tabla_estable_normalizada", leer_normalizada)
    monkeypatch.setattr(sync, "_leer_tabla_estable", no_leer_usuarios)

    upserts: list[tuple[str, list[dict]]] = []

    def upsert_compras(_cur, tabla, filas, **_kwargs):
        upserts.append((tabla, filas))
        return len(filas)

    def no_upsert_ventas(*_args, **_kwargs):
        raise AssertionError("No se deben reescribir ventas si solo cambian compras")

    monkeypatch.setattr(sync, "_upsert_operacion_lineas", upsert_compras)
    monkeypatch.setattr(sync, "_upsert_ventas", no_upsert_ventas)
    estados_guardados: list[dict] = []
    monkeypatch.setattr(
        sync,
        "_guardar_estado_conjunto",
        lambda _cur, _conj, **kwargs: estados_guardados.append(kwargs),
    )

    resultado = sync.sincronizar(
        modo="incremental",
        tabla="ventas",
        ruta_datos=tmp_path,
        dsn_rag="postgresql://prueba",
    )

    assert resultado.resultado == "ok"
    assert resultado.conjuntos["ventas"].filas_leidas == 2
    assert resultado.conjuntos["ventas"].filas_escritas == 1
    assert llamadas == ["SOperacionInv.dat", "SDetalleCompra.dat"]
    assert [tabla for tabla, _ in upserts] == ["dbisam_compra_linea"]
    assert upserts[0][1] == [linea_compra]

    guardado = estados_guardados[-1]
    marcas_guardadas = guardado["marcas_fuente"]
    assert marcas_guardadas["SOperacionInv.dat"] == sync._marca_fuente(
        tmp_path / "SOperacionInv.dat"
    )
    assert marcas_guardadas["SDetalleCompra.dat"] == sync._marca_fuente(
        tmp_path / "SDetalleCompra.dat"
    )
    assert guardado["avanzar_marca"] is False

    # La siguiente corrida usa esas marcas: no debe abrir ningún archivo.
    conexion.marcas = marcas_guardadas
    llamadas.clear()
    upserts.clear()
    resultado_sin_cambios = sync.sincronizar(
        modo="incremental",
        tabla="ventas",
        ruta_datos=tmp_path,
        dsn_rag="postgresql://prueba",
    )

    assert resultado_sin_cambios.resultado == "ok"
    assert resultado_sin_cambios.conjuntos["ventas"].filas_leidas == 0
    assert resultado_sin_cambios.conjuntos["ventas"].filas_escritas == 0
    assert llamadas == []
    assert upserts == []
