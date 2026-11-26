import struct
from pathlib import Path

import pytest

from app.services.dbisam_lector import (
    FormatoDBISAMInvalido,
    leer_tabla_dbisam,
)


def _tabla_dbisam(
    ruta: Path,
    campos: list[tuple[str, int, int, int]],
    filas: list[bytes],
    tamano_fila: int,
):
    datos = bytearray(0x200 + len(campos) * 768)
    struct.pack_into("<I", datos, 0x29, sum(fila[0] == 0 for fila in filas))
    struct.pack_into("<H", datos, 0x2D, tamano_fila)
    struct.pack_into("<H", datos, 0x2F, len(campos))

    for indice, (nombre, tipo, longitud, desplazamiento) in enumerate(campos):
        inicio = 0x200 + indice * 768
        struct.pack_into("<H", datos, inicio, indice + 1)
        nombre_bytes = nombre.encode("ascii")
        datos[inicio + 2] = len(nombre_bytes)
        datos[inicio + 3 : inicio + 3 + len(nombre_bytes)] = nombre_bytes
        struct.pack_into("<H", datos, inicio + 0xA4, tipo)
        struct.pack_into("<H", datos, inicio + 0xA6, longitud)
        struct.pack_into("<H", datos, inicio + 0xAC, desplazamiento - 1)

    for fila in filas:
        assert len(fila) == tamano_fila
        datos.extend(fila)
    ruta.write_bytes(datos)


def test_lee_campos_solicitados_e_ignora_memo_y_filas_borradas(tmp_path):
    ruta = tmp_path / "Tabla.dat"
    tamano_fila = 48
    fila_activa = bytearray(tamano_fila)
    fila_activa[26] = 1
    fila_activa[27:34] = b"ABC-01\x00"
    fila_activa[34] = 1
    struct.pack_into("<d", fila_activa, 35, 12.5)

    fila_borrada = bytearray(tamano_fila)
    fila_borrada[0] = 1

    _tabla_dbisam(
        ruta,
        [
            ("CODIGO", 1, 6, 27),
            ("MEMO", 5635, 0, 34),
            ("EXISTENCIA", 5383, 0, 35),
        ],
        [bytes(fila_activa), bytes(fila_borrada)],
        tamano_fila,
    )

    filas = leer_tabla_dbisam(ruta, ("CODIGO", "EXISTENCIA"))

    assert filas == [{"CODIGO": "ABC-01", "EXISTENCIA": 12.5}]


def test_falla_si_el_campo_solicitado_tiene_tipo_no_soportado(tmp_path):
    ruta = tmp_path / "Tabla.dat"
    _tabla_dbisam(
        ruta,
        [("MEMO", 5635, 0, 27)],
        [bytes(40)],
        40,
    )

    with pytest.raises(FormatoDBISAMInvalido, match="tipo DBISAM no compatible"):
        leer_tabla_dbisam(ruta, ("MEMO",))


def test_falla_si_el_archivo_no_coincide_con_el_conteo_de_filas(tmp_path):
    ruta = tmp_path / "Tabla.dat"
    _tabla_dbisam(
        ruta,
        [("CODIGO", 1, 4, 27)],
        [bytes(40)],
        40,
    )
    ruta.write_bytes(ruta.read_bytes() + b"\x00")

    with pytest.raises(FormatoDBISAMInvalido, match="no coincide"):
        leer_tabla_dbisam(ruta, ("CODIGO",))
