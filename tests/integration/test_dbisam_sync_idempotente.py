import datetime as dt
import struct
from pathlib import Path

from app.services.dbisam_sync import sincronizar
from tests.conftest import RAG_PRUEBA, con_base, conexion_admin
import os


def _crear_tabla(ruta: Path, campos: list[tuple[str, int, int, int]], filas: list[bytes], tamano_fila: int) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    datos = bytearray(0x200 + len(campos) * 768)
    struct.pack_into("<I", datos, 0x29, len(filas))
    struct.pack_into("<H", datos, 0x2D, tamano_fila)
    struct.pack_into("<H", datos, 0x2F, len(campos))
    for i, (nombre, tipo, longitud, desp) in enumerate(campos):
        ini = 0x200 + i * 768
        struct.pack_into("<H", datos, ini, i + 1)
        nb = nombre.encode("ascii")
        datos[ini + 2] = len(nb)
        datos[ini + 3 : ini + 3 + len(nb)] = nb
        struct.pack_into("<H", datos, ini + 0xA4, tipo)
        struct.pack_into("<H", datos, ini + 0xA6, longitud)
        struct.pack_into("<H", datos, ini + 0xAC, desp - 1)
    for f in filas:
        datos.extend(f)
    ruta.write_bytes(datos)


def _fila_str(buf: bytearray, desp: int, texto: str, longitud: int) -> None:
    buf[desp - 1] = 1
    b = texto.encode("cp1252")[:longitud]
    buf[desp : desp + len(b)] = b


def _escribir_usuarios(carpeta: Path, nombre: str = "usuario_prueba") -> None:
    fila = bytearray(80)
    fila[67] = 1
    struct.pack_into("<I", fila, 68, 1)
    _fila_str(fila, 27, nombre, 40)
    _crear_tabla(
        carpeta / "Susuarios.dat",
        [("Nombre", 1, 40, 27), ("Code", 7430, 0, 68)],
        [bytes(fila)],
        80,
    )


def _crear_copia_sintetica(carpeta: Path, *, incluir_segundo_prod: bool = True, desc_p1: str = "Martillo") -> None:
    # Scategoria.dat
    f_cat = bytearray(60)
    _fila_str(f_cat, 27, "C1", 10)
    _fila_str(f_cat, 39, "Herramientas", 18)
    f_cat[58] = 1
    _crear_tabla(
        carpeta / "Scategoria.dat",
        [("FD_CODIGO", 1, 10, 27), ("FD_DESCRIPCION", 1, 18, 39), ("FD_STATUS", 4, 0, 58)],
        [bytes(f_cat)],
        60,
    )

    # Sinventario.dat
    prods = []
    for cod, desc in ([("P1", desc_p1), ("P2", "Clavo")] if incluir_segundo_prod else [("P1", desc_p1)]):
        fp = bytearray(90)
        _fila_str(fp, 27, cod, 10)
        _fila_str(fp, 39, desc, 20)
        _fila_str(fp, 61, "C1", 10)
        _fila_str(fp, 73, "FIPCA", 10)
        fp[85] = 1
        prods.append(bytes(fp))
    _crear_tabla(
        carpeta / "Sinventario.dat",
        [
            ("FI_CODIGO", 1, 10, 27),
            ("FI_DESCRIPCION", 1, 20, 39),
            ("FI_CATEGORIA", 1, 10, 61),
            ("FI_MARCA", 1, 10, 73),
            ("FI_STATUS", 4, 0, 85),
        ],
        prods,
        90,
    )

    # Sdepositos.dat
    fd = bytearray(60)
    fd[26] = 1
    struct.pack_into("<i", fd, 27, 1)
    _fila_str(fd, 32, "ALMACEN", 20)
    fd[54] = 1
    _crear_tabla(
        carpeta / "Sdepositos.dat",
        [("FDP_CODIGO", 6, 0, 27), ("FDP_DESCRIPCION", 1, 20, 32), ("FDP_STATUS", 4, 0, 54)],
        [bytes(fd)],
        60,
    )

    # SinvDep.dat
    fex = bytearray(60)
    _fila_str(fex, 27, "P1", 10)
    fex[38] = 1
    struct.pack_into("<i", fex, 39, 1)
    fex[43] = 0  # FT_LOTE null
    fex[47] = 1
    struct.pack_into("<d", fex, 48, 15.0)
    fex[56] = 1
    struct.pack_into("<h", fex, 57, 4)
    fex[59] = 0
    _crear_tabla(
        carpeta / "SinvDep.dat",
        [
            ("FT_CODIGOPRODUCTO", 1, 10, 27),
            ("FT_CODIGODEPOSITO", 6, 0, 39),
            ("FT_LOTE", 1, 2, 44),
            ("FT_EXISTENCIA", 7, 0, 48),
            ("FT_TIPO", 5, 0, 57),
            ("FT_STATUS", 5, 0, 60),
            ("FT_VISIBLE", 4, 0, 62),
        ],
        [bytes(fex).ljust(64, b"\x00")],
        64,
    )

    # Anulaciones/SOperacionInv.dat
    _crear_tabla(
        carpeta / "Anulaciones" / "SOperacionInv.dat",
        [("FTI_AUTOINCREMENT", 6, 0, 27), ("FTI_TIPO", 6, 0, 32)],
        [],
        40,
    )

    # SOperacionInv.dat & SDetalleVenta.dat vacios para esta prueba de catalogo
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
        [],
        140,
    )
    _escribir_usuarios(carpeta)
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
        [],
        120,
    )


def test_sync_idempotente_actualiza_y_reconcilia(bases_de_prueba, tmp_path: Path):
    dsn_rag = con_base(os.environ["DATABASE_URL_RAG"], RAG_PRUEBA)
    carpeta = tmp_path / "Data"
    _crear_copia_sintetica(carpeta, incluir_segundo_prod=True, desc_p1="Martillo")

    r1 = sincronizar(modo="auto", ruta_datos=carpeta, dsn_rag=dsn_rag)
    assert r1.resultado == "ok"
    assert r1.conjuntos["catalogo"].filas_escritas > 0

    # Segunda corrida sin cambios: 0 escritas
    r2 = sincronizar(modo="auto", ruta_datos=carpeta, dsn_rag=dsn_rag)
    assert r2.resultado == "ok"
    assert r2.conjuntos["catalogo"].filas_escritas == 0
    assert r2.conjuntos["catalogo"].filas_leidas == 0
    assert r2.conjuntos["existencias"].filas_leidas == 0
    assert r2.conjuntos["ventas"].filas_leidas == 0

    # Modificar P1 y quitar P2 -> catalogo marca ausencia de P2
    _crear_copia_sintetica(carpeta, incluir_segundo_prod=False, desc_p1="Martillo Pro")
    r3 = sincronizar(modo="auto", ruta_datos=carpeta, dsn_rag=dsn_rag)
    assert r3.resultado == "ok"

    con = conexion_admin(RAG_PRUEBA)
    try:
        with con.cursor() as cur:
            cur.execute("SELECT descripcion, presente_origen FROM dbisam_producto WHERE codigo = 'P1'")
            assert cur.fetchone() == ("Martillo Pro", True)
            cur.execute("SELECT presente_origen FROM dbisam_producto WHERE codigo = 'P2'")
            assert cur.fetchone() == (False,)
    finally:
        con.close()
