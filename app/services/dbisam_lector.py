"""Lector experimental de solo lectura para campos DBISAM escalares."""

from __future__ import annotations

import datetime as dt
import math
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

_CABECERA_TAMANO = 0x200
_CAMPO_TAMANO = 768
_TAMANO_CABECERA_FILA = 26
_TAMANO_TIPOS = {
    2: 4,
    4: 1,
    5: 2,
    6: 4,
    7: 8,
    10: 4,
    11: 8,
    5383: 8,
    7430: 4,
}


class FormatoDBISAMInvalido(ValueError):
    """La tabla no coincide con el formato DBISAM que admite este lector."""


@dataclass(frozen=True)
class _Campo:
    tipo: int
    desplazamiento: int
    tamano: int


def _decodificar_nombre(datos: bytes) -> str:
    nombre = datos.split(b"\x00", 1)[0]
    try:
        return nombre.decode("utf-8")
    except UnicodeDecodeError:
        return nombre.decode("cp1252")


def _tamano_campo(tipo: int, longitud: int) -> int:
    if tipo == 1 and longitud > 0:
        return longitud + 1
    tamano = _TAMANO_TIPOS.get(tipo)
    if tamano is None:
        raise FormatoDBISAMInvalido(
            f"El campo solicitado usa un tipo DBISAM no compatible: {tipo}"
        )
    return tamano


def _decodificar_valor(
    datos: memoryview,
    inicio_fila: int,
    nombre: str,
    campo: _Campo,
) -> Any:
    inicio = inicio_fila + campo.desplazamiento
    fin = inicio + campo.tamano

    if fin > len(datos):
        raise FormatoDBISAMInvalido(f"El campo {nombre} excede el tamaño de fila")

    if campo.tipo != 4 and datos[inicio - 1] == 0:
        return None

    if campo.tipo == 1:
        texto = bytes(datos[inicio:fin]).decode("cp1252", errors="replace")
        return texto.rstrip("\x00")
    if campo.tipo == 2:
        dias = struct.unpack_from("<i", datos, inicio)[0]
        if dias <= 0:
            return None
        try:
            fecha = dt.date.fromordinal(dias)
        except (OverflowError, ValueError):
            return None
        if fecha == dt.date(1899, 12, 30):
            return None
        return fecha
    if campo.tipo == 4:
        return datos[inicio] != 0
    if campo.tipo == 5:
        return struct.unpack_from("<h", datos, inicio)[0]
    if campo.tipo == 6:
        return struct.unpack_from("<i", datos, inicio)[0]
    if campo.tipo in {7, 5383}:
        return struct.unpack_from("<d", datos, inicio)[0]
    if campo.tipo == 10:
        ms = struct.unpack_from("<I", datos, inicio)[0]
        if ms >= 86_400_000:
            return None
        segundos_totales, ms_resto = divmod(ms, 1000)
        horas, resto = divmod(segundos_totales, 3600)
        minutos, segundos = divmod(resto, 60)
        return dt.time(horas, minutos, segundos, ms_resto * 1000)
    if campo.tipo == 11:
        ms = struct.unpack_from("<d", datos, inicio)[0]
        if not math.isfinite(ms) or ms <= 0 or ms >= 3e14:
            return None
        try:
            return dt.datetime(1, 1, 1) + dt.timedelta(milliseconds=ms)
        except (OverflowError, ValueError):
            return None
    if campo.tipo == 7430:
        return struct.unpack_from("<I", datos, inicio)[0]
    raise FormatoDBISAMInvalido(f"Tipo DBISAM no compatible: {campo.tipo}")


def leer_tabla_dbisam(ruta: Path, campos_solicitados: Sequence[str]) -> list[dict[str, Any]]:
    """Lee campos escalares concretos de una tabla DBISAM sin escribirla."""
    if not campos_solicitados or len(set(campos_solicitados)) != len(campos_solicitados):
        raise ValueError("Indique una lista no vacía de campos únicos")

    try:
        datos = ruta.read_bytes()
    except OSError as exc:
        raise OSError(f"No se pudo leer la tabla DBISAM: {ruta}") from exc

    if len(datos) < _CABECERA_TAMANO:
        raise FormatoDBISAMInvalido("El archivo es menor que la cabecera DBISAM")

    filas_activas = struct.unpack_from("<I", datos, 0x29)[0]
    tamano_fila = struct.unpack_from("<H", datos, 0x2D)[0]
    total_campos = struct.unpack_from("<H", datos, 0x2F)[0]
    inicio_datos = _CABECERA_TAMANO + total_campos * _CAMPO_TAMANO
    if tamano_fila < _TAMANO_CABECERA_FILA or inicio_datos > len(datos):
        raise FormatoDBISAMInvalido("La cabecera DBISAM contiene tamaños inválidos")

    area_filas = len(datos) - inicio_datos
    filas_calculadas = filas_activas * tamano_fila
    filas_borradas, resto = divmod(area_filas - filas_calculadas, tamano_fila)
    if filas_borradas < 0 or resto:
        raise FormatoDBISAMInvalido(
            "El tamaño de archivo no coincide con el conteo de filas DBISAM"
        )

    campos: dict[str, _Campo] = {}
    encontrados: set[str] = set()
    for indice in range(total_campos):
        inicio = _CABECERA_TAMANO + indice * _CAMPO_TAMANO
        indice_campo = struct.unpack_from("<H", datos, inicio)[0]
        longitud_nombre = datos[inicio + 2]
        if indice_campo != indice + 1 or longitud_nombre > 162:
            raise FormatoDBISAMInvalido("Definición de campo DBISAM inválida")

        nombre = _decodificar_nombre(
            datos[inicio + 3 : inicio + 3 + longitud_nombre]
        )
        if nombre not in campos_solicitados:
            continue

        tipo = struct.unpack_from("<H", datos, inicio + 0xA4)[0]
        longitud = struct.unpack_from("<H", datos, inicio + 0xA6)[0]
        desplazamiento = struct.unpack_from("<H", datos, inicio + 0xAC)[0] + 1
        tamano = _tamano_campo(tipo, longitud)
        if desplazamiento < 1 or desplazamiento + tamano > tamano_fila:
            raise FormatoDBISAMInvalido(
                f"El campo {nombre} excede el tamaño de fila"
            )
        campos[nombre] = _Campo(tipo, desplazamiento, tamano)
        encontrados.add(nombre)

    faltantes = set(campos_solicitados) - encontrados
    if faltantes:
        raise FormatoDBISAMInvalido(
            f"No se encontraron campos solicitados: {', '.join(sorted(faltantes))}"
        )

    resultado = []
    total_filas = filas_activas + filas_borradas
    vista_datos = memoryview(datos)
    for indice in range(total_filas):
        inicio = inicio_datos + indice * tamano_fila
        if vista_datos[inicio] != 0:
            continue
        resultado.append(
            {
                nombre: _decodificar_valor(vista_datos, inicio, nombre, campo)
                for nombre, campo in campos.items()
            }
        )
    return resultado
