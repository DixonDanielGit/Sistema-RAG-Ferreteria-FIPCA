import datetime as dt
import os
import struct
from pathlib import Path

from app.services.dbisam_sync import sincronizar
from tests.conftest import RAG_PRUEBA, con_base, conexion_admin
from tests.integration.test_dbisam_sync_idempotente import (
    _crear_copia_sintetica,
    _crear_tabla,
    _escribir_usuarios,
    _fila_str,
)


def _escribir_ventas(carpeta: Path, cabeceras: list[tuple], lineas: list[tuple], anuladas: list[tuple] = ()) -> None:
    cabs_bytes = []
    for id_op, tipo, doc, est, vis, tot, fac, emision in cabeceras:
        b = bytearray(140)
        b[26] = 1
        struct.pack_into("<i", b, 27, id_op)
        b[31] = 1
        struct.pack_into("<i", b, 32, tipo)
        _fila_str(b, 37, doc, 10)
        b[48] = 1
        struct.pack_into("<i", b, 49, est)
        b[53] = 1 if vis else 0
        b[54] = 1
        struct.pack_into("<d", b, 55, tot)
        b[63] = 1
        struct.pack_into("<d", b, 64, fac)
        b[72] = 1
        ms = (emision - dt.datetime(1, 1, 1)).total_seconds() * 1000.0
        struct.pack_into("<d", b, 73, ms)
        b[81] = 1
        struct.pack_into("<I", b, 82, 36_000_000)  # 10:00:00
        b[86] = 1
        struct.pack_into("<i", b, 87, dt.date(1899, 12, 30).toordinal())
        b[91] = 1
        struct.pack_into("<i", b, 92, 1)
        b[95] = 1
        struct.pack_into("<i", b, 96, 1)
        _fila_str(b, 101, "Cliente prueba", 30)
        cabs_bytes.append(bytes(b))

    _crear_tabla(
        carpeta / "SOperacionInv.dat",
        [
            ("FTI_AUTOINCREMENT", 6, 0, 27),
            ("FTI_TIPO", 6, 0, 32),
            ("FTI_DOCUMENTO", 1, 10, 37),
            ("FTI_STATUS", 6, 0, 49),
            ("FTI_VISIBLE", 4, 0, 53),
            ("FTI_TOTALNETO", 7, 0, 55),
            ("FTI_FACTORREFERENCIA", 7, 0, 64),
            ("FTI_FECHAEMISION", 11, 0, 73),
            ("FTI_HORA", 10, 0, 82),
            ("FTI_FECHAFACTURA", 2, 0, 87),
            ("FTI_DEPOSITOSOURCE", 6, 0, 92),
            ("FTI_USER", 6, 0, 96),
            ("FTI_PERSONACONTACTO", 1, 30, 101),
        ],
        cabs_bytes,
        140,
    )
    if not (carpeta / "Susuarios.dat").exists():
        _escribir_usuarios(carpeta)

    lins_bytes = []
    for id_lin, id_op, tipo_op, doc, est, cod, cant, fecha_op, precio in lineas:
        b = bytearray(120)
        b[26] = 1
        struct.pack_into("<i", b, 27, id_lin)
        b[31] = 1
        struct.pack_into("<i", b, 32, id_op)
        b[36] = 1
        struct.pack_into("<i", b, 37, 0)
        _fila_str(b, 42, doc, 10)
        b[53] = 1
        struct.pack_into("<i", b, 54, tipo_op)
        b[58] = 1
        struct.pack_into("<i", b, 59, est)
        b[63] = 1
        _fila_str(b, 65, cod, 10)
        b[76] = 1
        struct.pack_into("<d", b, 77, cant)
        b[85] = 1
        struct.pack_into("<i", b, 86, fecha_op.toordinal())
        b[90] = 1
        struct.pack_into("<d", b, 91, precio)
        b[99] = 1
        struct.pack_into("<d", b, 100, precio)
        b[108] = 1
        struct.pack_into("<d", b, 109, 5.0)
        lins_bytes.append(bytes(b))

    _crear_tabla(
        carpeta / "SDetalleVenta.dat",
        [
            ("FDI_AUTOINCREMENT", 6, 0, 27),
            ("FDI_OPERACION_AUTOINCREMENT", 6, 0, 32),
            ("FDI_LINEA", 6, 0, 37),
            ("FDI_DOCUMENTO", 1, 10, 42),
            ("FDI_TIPOOPERACION", 6, 0, 54),
            ("FDI_STATUS", 6, 0, 59),
            ("FDI_VISIBLE", 4, 0, 63),
            ("FDI_CODIGO", 1, 10, 65),
            ("FDI_CANTIDAD", 7, 0, 77),
            ("FDI_FECHAOPERACION", 2, 0, 86),
            ("FDI_PRECIOCONDESCUENTO", 7, 0, 91),
            ("FDI_PRECIOSINDESCUENTO", 7, 0, 100),
            ("FDI_COSTOACTUALEXT", 7, 0, 109),
        ],
        lins_bytes,
        120,
    )

    an_bytes = []
    for id_op, tipo in anuladas:
        b = bytearray(40)
        b[26] = 1
        struct.pack_into("<i", b, 27, id_op)
        b[31] = 1
        struct.pack_into("<i", b, 32, tipo)
        an_bytes.append(bytes(b))
    _crear_tabla(
        carpeta / "Anulaciones" / "SOperacionInv.dat",
        [("FTI_AUTOINCREMENT", 6, 0, 27), ("FTI_TIPO", 6, 0, 32)],
        an_bytes,
        40,
    )


def test_sync_ventas_incremental_retroactiva_y_reconciliacion(bases_de_prueba, tmp_path: Path):
    dsn_rag = con_base(os.environ["DATABASE_URL_RAG"], RAG_PRUEBA)
    carpeta = tmp_path / "Data"
    _crear_copia_sintetica(carpeta)

    # Carga inicial: 2 ventas (una sin lineas, otra con 1 linea)
    _escribir_ventas(
        carpeta,
        cabeceras=[
            (1, 11, "0001", 1, True, 100.0, 1000.0, dt.datetime(2026, 12, 10, 0, 0)),
            (2, 11, "0002", 1, True, 50.0, 1000.0, dt.datetime(2026, 12, 10, 0, 0)),
        ],
        lineas=[
            (101, 1, 11, "0001", 1, "P1", 2.0, dt.date(2026, 12, 9), 50.0),
        ],
    )
    r1 = sincronizar(modo="auto", ruta_datos=carpeta, dsn_rag=dsn_rag)
    assert r1.resultado == "ok"

    con = conexion_admin(RAG_PRUEBA)
    try:
        with con.cursor() as cur:
            cur.execute(
                "SELECT cliente, usuario FROM dbisam_venta WHERE id_operacion = 1 AND tipo = 11"
            )
            assert cur.fetchone() == ("Cliente prueba", "usuario_prueba")
    finally:
        con.close()

    _escribir_usuarios(carpeta, nombre="usuario_actualizado")
    r1_usuario = sincronizar(modo="auto", ruta_datos=carpeta, dsn_rag=dsn_rag)
    assert r1_usuario.resultado == "ok"
    assert r1_usuario.conjuntos["ventas"].filas_leidas > 0
    con = conexion_admin(RAG_PRUEBA)
    try:
        with con.cursor() as cur:
            cur.execute(
                "SELECT usuario FROM dbisam_venta WHERE id_operacion = 1 AND tipo = 11"
            )
            assert cur.fetchone() == ("usuario_actualizado",)
    finally:
        con.close()

    # Incremental: agrega venta retroactiva (emision 2026-12-10, fecha_operacion 2026-11-01)
    # y quita venta 2 (incremental no debe borrarla)
    _escribir_ventas(
        carpeta,
        cabeceras=[
            (1, 11, "0001", 1, True, 100.0, 1000.0, dt.datetime(2026, 12, 10, 0, 0)),
            (3, 11, "0003", 1, True, 75.0, 1000.0, dt.datetime(2026, 12, 10, 0, 0)),
        ],
        lineas=[
            (101, 1, 11, "0001", 1, "P1", 2.0, dt.date(2026, 12, 9), 50.0),
            (102, 3, 11, "0003", 1, "P1", 3.0, dt.date(2026, 11, 1), 25.0),
        ],
        anuladas=[(1, 11)],
    )
    r2 = sincronizar(modo="incremental", ruta_datos=carpeta, dsn_rag=dsn_rag)
    assert r2.resultado == "ok"

    con = conexion_admin(RAG_PRUEBA)
    try:
        with con.cursor() as cur:
            cur.execute("SELECT fecha_operacion, presente_origen FROM dbisam_venta WHERE id_operacion = 3")
            assert cur.fetchone() == (dt.date(2026, 11, 1), True)
            cur.execute("SELECT fecha_operacion, presente_origen FROM dbisam_venta WHERE id_operacion = 2")
            assert cur.fetchone() == (None, True)
    finally:
        con.close()

    # Reconciliacion marca venta 2 como presente_origen = False
    r3 = sincronizar(modo="reconciliacion", ruta_datos=carpeta, dsn_rag=dsn_rag)
    assert r3.resultado == "ok"

    con = conexion_admin(RAG_PRUEBA)
    try:
        with con.cursor() as cur:
            cur.execute("SELECT presente_origen FROM dbisam_venta WHERE id_operacion = 2")
            assert cur.fetchone() == (False,)
    finally:
        con.close()
