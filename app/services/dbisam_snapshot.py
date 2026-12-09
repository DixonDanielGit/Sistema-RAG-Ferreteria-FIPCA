"""Snapshot validado y de solo lectura para las consultas DBISAM."""

from __future__ import annotations

import asyncio
import contextvars
import functools
import logging
import math
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from types import MappingProxyType
from typing import Any, Callable, Mapping, ParamSpec, Sequence, TypeVar

from app.config import get_settings
from app.services.dbisam_lector import (
    FormatoDBISAMInvalido,
    leer_tabla_dbisam as _leer_tabla_dbisam_directo,
)

logger = logging.getLogger("ferreteria.dbisam_snapshot")
INTERVALO_REFRESCO_SEGUNDOS = 30 * 60
_Parametros = ParamSpec("_Parametros")
_Resultado = TypeVar("_Resultado")


@dataclass(frozen=True)
class _DefinicionTabla:
    ruta: str
    campos: tuple[str, ...]
    opcional: bool = False


_TABLAS = (
    _DefinicionTabla(
        "Sinventario.dat",
        ("FI_CODIGO", "FI_DESCRIPCION", "FI_CATEGORIA", "FI_MARCA"),
    ),
    _DefinicionTabla(
        "SinvDep.dat",
        ("FT_CODIGOPRODUCTO", "FT_CODIGODEPOSITO", "FT_EXISTENCIA"),
    ),
    _DefinicionTabla("Scategoria.dat", ("FD_CODIGO", "FD_DESCRIPCION")),
    _DefinicionTabla(
        "SOperacionInv.dat",
        (
            "FTI_AUTOINCREMENT",
            "FTI_DOCUMENTO",
            "FTI_TIPO",
            "FTI_STATUS",
            "FTI_VISIBLE",
            "FTI_TOTALNETO",
            "FTI_FACTORREFERENCIA",
        ),
    ),
    _DefinicionTabla(
        "SDetalleVenta.dat",
        (
            "FDI_OPERACION_AUTOINCREMENT",
            "FDI_DOCUMENTO",
            "FDI_TIPOOPERACION",
            "FDI_STATUS",
            "FDI_CODIGO",
            "FDI_CANTIDAD",
            "FDI_FECHAOPERACION",
            "FDI_PRECIOCONDESCUENTO",
        ),
    ),
    _DefinicionTabla(
        "Anulaciones/SOperacionInv.dat",
        ("FTI_AUTOINCREMENT", "FTI_TIPO"),
    ),
    _DefinicionTabla(
        "a2InvCostosPrecios.dat",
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
        opcional=True,
    ),
    _DefinicionTabla(
        "Smoneda.dat",
        ("FM_DESCRIPCION", "FM_FACTOR"),
        opcional=True,
    ),
    _DefinicionTabla(
        "Sproveedor.dat",
        (
            "FP_CODIGO",
            "FP_DESCRIPCION",
            "FP_TELEFONO",
            "FP_EMAIL",
            "FP_CONTACTO",
            "FP_RIF",
        ),
        opcional=True,
    ),
    _DefinicionTabla(
        "Sprovinvent.dat",
        ("FTP_CODEPRODUCTO", "FTP_CODPROVEEDOR"),
        opcional=True,
    ),
    _DefinicionTabla(
        "Sdepositos.dat",
        ("FDP_CODIGO", "FDP_DESCRIPCION"),
        opcional=True,
    ),
    _DefinicionTabla(
        "SDetalleCompra.dat",
        (
            "FDI_OPERACION_AUTOINCREMENT",
            "FDI_DOCUMENTO",
            "FDI_TIPOOPERACION",
            "FDI_STATUS",
            "FDI_CODIGO",
            "FDI_CANTIDAD",
            "FDI_FECHAOPERACION",
        ),
        opcional=True,
    ),
)


@dataclass(frozen=True)
class SnapshotDBISAM:
    raiz: Path
    filas: Mapping[str, tuple[Mapping[str, Any], ...]]
    archivos_ausentes: frozenset[str]
    marcas_archivos: Mapping[str, tuple[int, int, int, int, int] | None]
    capturado_en: datetime


@dataclass(frozen=True)
class EstadoSnapshotDBISAM:
    snapshot: SnapshotDBISAM | None
    ultimo_error: str | None = None


class SnapshotDBISAMNoDisponible(OSError):
    """No existe una captura DBISAM validada para atender la consulta."""


_candado_estado = threading.Lock()
_candado_refresco = threading.Lock()
_estado = EstadoSnapshotDBISAM(snapshot=None)
_snapshot_fijado: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "dbisam_snapshot_fijado", default=False
)
_snapshot_actual: contextvars.ContextVar[SnapshotDBISAM | None] = (
    contextvars.ContextVar("dbisam_snapshot_actual", default=None)
)


def _marca_archivo(ruta: Path) -> tuple[int, int, int, int, int] | None:
    try:
        info = ruta.stat()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise SnapshotDBISAMNoDisponible(
            f"No se pudo verificar el archivo DBISAM {ruta.name}."
        ) from exc
    return (
        info.st_dev,
        info.st_ino,
        info.st_size,
        info.st_mtime_ns,
        info.st_ctime_ns,
    )


def _capturar_marcas(
    raiz: Path,
) -> dict[str, tuple[int, int, int, int, int] | None]:
    marcas: dict[str, tuple[int, int, int, int, int] | None] = {}
    for tabla in _TABLAS:
        ruta = raiz / tabla.ruta
        marca = _marca_archivo(ruta)
        if marca is None and not tabla.opcional:
            raise SnapshotDBISAMNoDisponible(
                f"Falta la tabla DBISAM requerida {tabla.ruta}."
            )
        marcas[tabla.ruta] = marca
    return marcas


def _validar_relaciones(
    filas: Mapping[str, tuple[Mapping[str, Any], ...]],
    ausentes: frozenset[str],
) -> None:
    def numero_valido(valor: Any) -> bool:
        return (
            not isinstance(valor, bool)
            and isinstance(valor, (int, float))
            and math.isfinite(float(valor))
        )

    catalogo = filas["Sinventario.dat"]
    codigos: set[str] = set()
    for fila in catalogo:
        codigo = str(fila["FI_CODIGO"] or "").strip()
        if not codigo or codigo in codigos:
            raise FormatoDBISAMInvalido(
                "Sinventario contiene códigos de producto vacíos o duplicados."
            )
        codigos.add(codigo)
    if not codigos:
        raise FormatoDBISAMInvalido("Sinventario no contiene productos.")

    depositos: set[int] = set()
    existencias: set[str] = set()
    for fila in filas["SinvDep.dat"]:
        codigo = str(fila["FT_CODIGOPRODUCTO"] or "").strip()
        deposito = fila["FT_CODIGODEPOSITO"]
        existencia = fila["FT_EXISTENCIA"]
        if (
            not codigo
            or codigo not in codigos
            or codigo in existencias
            or isinstance(deposito, bool)
            or not isinstance(deposito, int)
            or isinstance(existencia, bool)
            or not isinstance(existencia, (int, float))
            or not math.isfinite(float(existencia))
        ):
            raise FormatoDBISAMInvalido(
                "SinvDep contiene claves, depósitos o cantidades inválidas."
            )
        existencias.add(codigo)
        depositos.add(deposito)
    if len(depositos) > 1:
        raise FormatoDBISAMInvalido(
            "La copia DBISAM contiene varios depósitos y no se pueden "
            "consolidar en el snapshot."
        )

    claves_categoria: set[str] = set()
    for fila in filas["Scategoria.dat"]:
        codigo = str(fila["FD_CODIGO"] or "").strip().casefold()
        if not codigo or codigo in claves_categoria:
            raise FormatoDBISAMInvalido(
                "Scategoria contiene códigos vacíos o duplicados."
            )
        claves_categoria.add(codigo)

    if "Sdepositos.dat" not in ausentes:
        codigos_deposito: set[int] = set()
        for fila in filas["Sdepositos.dat"]:
            codigo = fila["FDP_CODIGO"]
            if (
                isinstance(codigo, bool)
                or not isinstance(codigo, int)
                or codigo < 0
                or codigo in codigos_deposito
            ):
                raise FormatoDBISAMInvalido(
                    "Sdepositos contiene códigos inválidos o duplicados."
                )
            codigos_deposito.add(codigo)
        if not depositos.issubset(codigos_deposito):
            raise FormatoDBISAMInvalido(
                "SinvDep referencia depósitos ausentes de Sdepositos."
            )

    anulaciones: set[int] = set()
    for fila in filas["Anulaciones/SOperacionInv.dat"]:
        if fila["FTI_TIPO"] != 11:
            continue
        identificador = fila["FTI_AUTOINCREMENT"]
        if identificador is None:
            raise FormatoDBISAMInvalido(
                "Anulaciones contiene una operación sin identificador."
            )
        anulaciones.add(int(identificador))
    operaciones = filas["SOperacionInv.dat"]
    for nombre_detalle in ("SDetalleVenta.dat",):
        if nombre_detalle in ausentes:
            continue
        tipo = 11 if nombre_detalle == "SDetalleVenta.dat" else 6
        cabeceras: dict[int, Mapping[str, Any]] = {}
        for fila in operaciones:
            if fila["FTI_TIPO"] != tipo:
                continue
            identificador = fila["FTI_AUTOINCREMENT"]
            if identificador is None or int(identificador) in cabeceras:
                raise FormatoDBISAMInvalido(
                    "SOperacionInv contiene identificadores duplicados o vacíos."
                )
            cabeceras[int(identificador)] = fila

        fechas: dict[int, date] = {}
        for detalle in filas[nombre_detalle]:
            if (
                detalle["FDI_TIPOOPERACION"] != tipo
                or detalle["FDI_STATUS"] != 1
            ):
                continue
            identificador = detalle["FDI_OPERACION_AUTOINCREMENT"]
            if identificador is None:
                raise FormatoDBISAMInvalido(
                    f"{nombre_detalle} contiene una línea sin identificador."
                )
            clave = int(identificador)
            if tipo == 11 and clave in anulaciones:
                continue
            cabecera = cabeceras.get(clave)
            if cabecera is None:
                raise FormatoDBISAMInvalido(
                    f"{nombre_detalle} contiene una línea sin cabecera coincidente."
                )
            if str(detalle["FDI_DOCUMENTO"] or "").strip() != str(
                cabecera["FTI_DOCUMENTO"] or ""
            ).strip():
                raise FormatoDBISAMInvalido(
                    f"El documento de una línea de {nombre_detalle} no "
                    "coincide con su cabecera."
                )
            if (
                cabecera["FTI_STATUS"] != 1
                or cabecera["FTI_VISIBLE"] is not True
            ):
                continue
            if not numero_valido(cabecera["FTI_TOTALNETO"]):
                raise FormatoDBISAMInvalido(
                    "SOperacionInv contiene un total neto inválido."
                )
            if not numero_valido(detalle["FDI_CANTIDAD"]):
                raise FormatoDBISAMInvalido(
                    f"{nombre_detalle} contiene una cantidad inválida."
                )
            if tipo == 11 and not str(detalle["FDI_CODIGO"] or "").strip():
                raise FormatoDBISAMInvalido(
                    "SDetalleVenta contiene una línea sin código de producto."
                )
            fecha = detalle["FDI_FECHAOPERACION"]
            if not isinstance(fecha, date) or fecha == date(1899, 12, 30):
                raise FormatoDBISAMInvalido(
                    f"Una línea vigente de {nombre_detalle} no tiene fecha válida."
                )
            fecha_previa = fechas.setdefault(clave, fecha)
            if fecha_previa != fecha:
                raise FormatoDBISAMInvalido(
                    f"Las líneas de una operación de {nombre_detalle} "
                    "tienen fechas distintas."
                )


def refrescar_snapshot(raiz: Path | None = None) -> SnapshotDBISAM:
    """Lee y valida todas las tablas antes de publicar el nuevo snapshot."""
    global _estado
    raiz = raiz or get_settings().dbisam_data_path
    with _candado_refresco:
        try:
            directorio = raiz.resolve(strict=True)
            if not directorio.is_dir():
                raise SnapshotDBISAMNoDisponible(
                    "La ruta configurada para la copia DBISAM no es una carpeta."
                )

            marcas_iniciales = _capturar_marcas(directorio)
            filas: dict[str, tuple[Mapping[str, Any], ...]] = {}
            ausentes: set[str] = set()
            for tabla in _TABLAS:
                if marcas_iniciales[tabla.ruta] is None:
                    ausentes.add(tabla.ruta)
                    continue
                registros = _leer_tabla_dbisam_directo(
                    directorio / tabla.ruta, tabla.campos
                )
                filas[tabla.ruta] = tuple(
                    MappingProxyType(dict(registro)) for registro in registros
                )

            marcas_finales = _capturar_marcas(directorio)
            if marcas_finales != marcas_iniciales:
                raise SnapshotDBISAMNoDisponible(
                    "Los archivos DBISAM cambiaron durante la captura; "
                    "se descartó el snapshot candidato."
                )

            snapshot = SnapshotDBISAM(
                raiz=directorio,
                filas=MappingProxyType(filas),
                archivos_ausentes=frozenset(ausentes),
                marcas_archivos=MappingProxyType(marcas_finales),
                capturado_en=datetime.now(timezone.utc),
            )
            _validar_relaciones(snapshot.filas, snapshot.archivos_ausentes)
        except Exception as exc:
            with _candado_estado:
                _estado = EstadoSnapshotDBISAM(
                    snapshot=_estado.snapshot,
                    ultimo_error=repr(exc),
                )
            raise

        with _candado_estado:
            _estado = EstadoSnapshotDBISAM(snapshot=snapshot)
        logger.info(
            "Snapshot DBISAM publicado: %d tablas, captura %s",
            len(snapshot.filas),
            snapshot.capturado_en.isoformat(),
        )
        return snapshot


def obtener_estado() -> EstadoSnapshotDBISAM:
    with _candado_estado:
        return _estado


def obtener_snapshot_actual() -> SnapshotDBISAM | None:
    if _snapshot_fijado.get():
        return _snapshot_actual.get()
    return obtener_estado().snapshot


@contextmanager
def usar_snapshot() -> Iterator[SnapshotDBISAM | None]:
    """Fija una misma versión de la captura durante una operación completa."""
    if _snapshot_fijado.get():
        yield _snapshot_actual.get()
        return
    snapshot = obtener_estado().snapshot
    token_fijado = _snapshot_fijado.set(True)
    token_snapshot = _snapshot_actual.set(snapshot)
    try:
        yield snapshot
    finally:
        _snapshot_actual.reset(token_snapshot)
        _snapshot_fijado.reset(token_fijado)


def con_snapshot(
    funcion: Callable[_Parametros, _Resultado],
) -> Callable[_Parametros, _Resultado]:
    """Fija una misma captura durante una operación síncrona de servicio."""

    @functools.wraps(funcion)
    def envoltura(
        *args: _Parametros.args, **kwargs: _Parametros.kwargs
    ) -> _Resultado:
        with usar_snapshot():
            return funcion(*args, **kwargs)

    return envoltura


def obtener_metadatos() -> dict[str, Any]:
    estado = obtener_estado()
    snapshot = obtener_snapshot_actual()
    return {
        "estado": (
            "no_disponible"
            if snapshot is None
            else "desactualizada"
            if estado.ultimo_error
            else "disponible"
        ),
        "fecha_actualizacion": (
            snapshot.capturado_en.isoformat() if snapshot is not None else None
        ),
        "antiguedad_segundos": (
            max(
                0,
                int(
                    (
                        datetime.now(timezone.utc) - snapshot.capturado_en
                    ).total_seconds()
                ),
            )
            if snapshot is not None
            else None
        ),
    }


def tabla_disponible(ruta: Path) -> bool:
    snapshot = obtener_snapshot_actual()
    if snapshot is None:
        raise SnapshotDBISAMNoDisponible(
            "La copia DBISAM todavía no tiene una captura validada."
        )
    try:
        nombre = ruta.resolve(strict=False).relative_to(snapshot.raiz).as_posix()
    except ValueError as exc:
        raise SnapshotDBISAMNoDisponible(
            "La ruta solicitada no pertenece a la copia DBISAM capturada."
        ) from exc
    return (
        nombre in snapshot.filas
        and nombre not in snapshot.archivos_ausentes
    )


def leer_tabla_dbisam(
    ruta: Path, campos_solicitados: Sequence[str]
) -> list[dict[str, Any]]:
    """Proyecta campos desde el snapshot publicado sin abrir archivos."""
    snapshot = obtener_snapshot_actual()
    if snapshot is None:
        raise SnapshotDBISAMNoDisponible(
            "La copia DBISAM todavía no tiene una captura validada."
        )

    try:
        nombre = ruta.resolve(strict=False).relative_to(snapshot.raiz).as_posix()
    except ValueError as exc:
        raise SnapshotDBISAMNoDisponible(
            "La ruta solicitada no pertenece a la copia DBISAM capturada."
        ) from exc
    if nombre in snapshot.archivos_ausentes:
        raise FileNotFoundError(f"No existe la tabla DBISAM opcional {nombre}.")
    registros = snapshot.filas.get(nombre)
    if registros is None:
        raise SnapshotDBISAMNoDisponible(
            f"La tabla DBISAM {nombre} no forma parte del snapshot."
        )
    if not campos_solicitados or len(set(campos_solicitados)) != len(
        campos_solicitados
    ):
        raise ValueError("Indique una lista no vacía de campos únicos")
    if registros:
        campos_faltantes = set(campos_solicitados) - set(registros[0].keys())
    else:
        campos_faltantes = {
            campo
            for campo in campos_solicitados
            if campo not in _campos_tabla(nombre)
        }
    if campos_faltantes:
        raise FormatoDBISAMInvalido(
            f"No se capturaron los campos solicitados: "
            f"{', '.join(sorted(campos_faltantes))}"
        )
    return [
        {campo: registro[campo] for campo in campos_solicitados}
        for registro in registros
    ]


def _campos_tabla(nombre: str) -> frozenset[str]:
    for tabla in _TABLAS:
        if tabla.ruta == nombre:
            return frozenset(tabla.campos)
    return frozenset()


async def ejecutar_periodicamente() -> None:
    """Refresca el snapshot cada 30 minutos, conservando el último válido."""
    while True:
        await asyncio.sleep(INTERVALO_REFRESCO_SEGUNDOS)
        try:
            await asyncio.to_thread(refrescar_snapshot)
        except Exception:
            logger.exception(
                "Falló el refresco DBISAM; se conserva el último snapshot válido."
            )
