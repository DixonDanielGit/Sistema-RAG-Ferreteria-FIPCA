import datetime as dt
import math
import struct
from pathlib import Path

from app.services.dbisam_lector import leer_tabla_dbisam
from tests.unit.test_dbisam_lector import _tabla_dbisam


def test_decodifica_tipo_10_hora_valida_y_fuera_de_rango(tmp_path: Path):
    ruta = tmp_path / "Horas.dat"
    tamano_fila = 36
    # 07:16:25.123 -> ((7*3600 + 16*60 + 25) * 1000) + 123 = 26_185_123 ms
    ms_valido = ((7 * 3600 + 16 * 60 + 25) * 1000) + 123

    fila_valida = bytearray(tamano_fila)
    fila_valida[26] = 1
    struct.pack_into("<I", fila_valida, 27, ms_valido)

    fila_nula = bytearray(tamano_fila)
    fila_nula[26] = 0
    struct.pack_into("<I", fila_nula, 27, ms_valido)

    fila_fuera_rango = bytearray(tamano_fila)
    fila_fuera_rango[26] = 1
    struct.pack_into("<I", fila_fuera_rango, 27, 86_400_000)

    _tabla_dbisam(
        ruta,
        [("FTI_HORA", 10, 0, 27)],
        [bytes(fila_valida), bytes(fila_nula), bytes(fila_fuera_rango)],
        tamano_fila,
    )

    filas = leer_tabla_dbisam(ruta, ("FTI_HORA",))
    assert filas == [
        {"FTI_HORA": dt.time(7, 16, 25, 123_000)},
        {"FTI_HORA": None},
        {"FTI_HORA": None},
    ]


def test_decodifica_tipo_11_timestamp_valido_nulo_y_fuera_de_rango(tmp_path: Path):
    ruta = tmp_path / "Fechas.dat"
    tamano_fila = 40
    objetivo = dt.datetime(2026, 12, 10, 14, 30, 5, 250_000)
    ms_valido = (objetivo - dt.datetime(1, 1, 1)).total_seconds() * 1000.0

    fila_valida = bytearray(tamano_fila)
    fila_valida[26] = 1
    struct.pack_into("<d", fila_valida, 27, ms_valido)

    fila_nula = bytearray(tamano_fila)
    fila_nula[26] = 0
    struct.pack_into("<d", fila_nula, 27, ms_valido)

    fila_cero = bytearray(tamano_fila)
    fila_cero[26] = 1
    struct.pack_into("<d", fila_cero, 27, 0.0)

    fila_enorme = bytearray(tamano_fila)
    fila_enorme[26] = 1
    struct.pack_into("<d", fila_enorme, 27, 3.1e14)

    fila_nan = bytearray(tamano_fila)
    fila_nan[26] = 1
    struct.pack_into("<d", fila_nan, 27, math.nan)

    _tabla_dbisam(
        ruta,
        [("FTI_FECHAEMISION", 11, 0, 27)],
        [
            bytes(fila_valida),
            bytes(fila_nula),
            bytes(fila_cero),
            bytes(fila_enorme),
            bytes(fila_nan),
        ],
        tamano_fila,
    )

    filas = leer_tabla_dbisam(ruta, ("FTI_FECHAEMISION",))
    assert filas == [
        {"FTI_FECHAEMISION": objetivo},
        {"FTI_FECHAEMISION": None},
        {"FTI_FECHAEMISION": None},
        {"FTI_FECHAEMISION": None},
        {"FTI_FECHAEMISION": None},
    ]


def test_decodifica_tipo_2_normaliza_1899_12_30_y_negativos_a_none(tmp_path: Path):
    ruta = tmp_path / "FechasFactura.dat"
    tamano_fila = 36

    fila_1899 = bytearray(tamano_fila)
    fila_1899[26] = 1
    struct.pack_into("<i", fila_1899, 27, dt.date(1899, 12, 30).toordinal())

    fila_valida = bytearray(tamano_fila)
    fila_valida[26] = 1
    struct.pack_into("<i", fila_valida, 27, dt.date(2026, 12, 10).toordinal())

    fila_negativa = bytearray(tamano_fila)
    fila_negativa[26] = 1
    struct.pack_into("<i", fila_negativa, 27, -5)

    _tabla_dbisam(
        ruta,
        [("FTI_FECHAFACTURA", 2, 0, 27)],
        [bytes(fila_1899), bytes(fila_valida), bytes(fila_negativa)],
        tamano_fila,
    )

    filas = leer_tabla_dbisam(ruta, ("FTI_FECHAFACTURA",))
    assert filas == [
        {"FTI_FECHAFACTURA": None},
        {"FTI_FECHAFACTURA": dt.date(2026, 12, 10)},
        {"FTI_FECHAFACTURA": None},
    ]
