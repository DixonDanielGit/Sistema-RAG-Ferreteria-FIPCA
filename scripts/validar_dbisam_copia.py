"""Valida estructura e integridad de una copia DBISAM sin mostrar registros."""

from __future__ import annotations

import argparse
import math
import struct
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

from app.services.dbisam_lector import leer_tabla_dbisam

TIPO_VENTA = 11
ESTADO_VIGENTE = 1
ESQUEMAS = {
    "Sinventario.dat": {
        "FI_CODIGO": (1, 30),
        "FI_DESCRIPCION": (1, 40),
        "FI_CATEGORIA": (1, 30),
        "FI_STATUS": (4, 0),
        "FI_MARCA": (1, 30),
    },
    "Scategoria.dat": {
        "FD_CODIGO": (1, 30),
        "FD_DESCRIPCION": (1, 40),
    },
    "SinvDep.dat": {
        "FT_CODIGOPRODUCTO": (1, 30),
        "FT_CODIGODEPOSITO": (6, 0),
        "FT_EXISTENCIA": (5383, 0),
    },
    "Sdepositos.dat": {
        "FDP_CODIGO": (7430, 0),
        "FDP_DESCRIPCION": (1, 40),
    },
    "SFixed.dat": {
        "FX_TIPO": (1, 10),
        "FX_CODIGO": (1, 50),
        "FX_EXISTENCIA": (5383, 0),
        "FX_EXISTENCIAMINIMA": (5383, 0),
    },
    "SOperacionInv.dat": {
        "FTI_AUTOINCREMENT": (7430, 0),
        "FTI_DOCUMENTO": (1, 15),
        "FTI_TIPO": (6, 0),
        "FTI_STATUS": (6, 0),
        "FTI_VISIBLE": (4, 0),
        "FTI_TOTALNETO": (5383, 0),
    },
    "SDetalleVenta.dat": {
        "FDI_OPERACION_AUTOINCREMENT": (6, 0),
        "FDI_TIPOOPERACION": (6, 0),
        "FDI_DOCUMENTO": (1, 20),
        "FDI_CODIGO": (1, 40),
        "FDI_CANTIDAD": (7, 0),
        "FDI_STATUS": (6, 0),
        "FDI_FECHAOPERACION": (2, 0),
    },
    "Anulaciones/SOperacionInv.dat": {
        "FTI_AUTOINCREMENT": (7430, 0),
        "FTI_TIPO": (6, 0),
    },
}


class CopiaDBISAMInvalida(ValueError):
    """La copia no satisface los supuestos estructurales de los flujos habilitados."""


def _texto(valor: Any) -> str:
    return str(valor or "").strip()


def _numero_valido(valor: Any) -> bool:
    return (
        isinstance(valor, (int, float))
        and not isinstance(valor, bool)
        and math.isfinite(float(valor))
    )


def _validar_esquema(ruta: Path, esperado: dict[str, tuple[int, int]]) -> None:
    with ruta.open("rb") as archivo:
        cabecera = archivo.read(0x200)
        if len(cabecera) != 0x200:
            raise CopiaDBISAMInvalida(
                f"La cabecera de {ruta.name} está incompleta."
            )
        total_campos = struct.unpack_from("<H", cabecera, 0x2F)[0]
        encontrados = {}
        for indice in range(total_campos):
            definicion = archivo.read(768)
            if len(definicion) != 768:
                raise CopiaDBISAMInvalida(
                    f"La definición de campos de {ruta.name} está incompleta."
                )
            if struct.unpack_from("<H", definicion, 0)[0] != indice + 1:
                raise CopiaDBISAMInvalida(
                    f"La definición de campos de {ruta.name} no es válida."
                )
            longitud_nombre = definicion[2]
            if longitud_nombre > 162:
                raise CopiaDBISAMInvalida(
                    f"La definición de campos de {ruta.name} no es válida."
                )
            nombre = definicion[3 : 3 + longitud_nombre].decode(
                "cp1252", errors="replace"
            )
            if nombre in esperado:
                if nombre in encontrados:
                    raise CopiaDBISAMInvalida(
                        f"{ruta.name} contiene nombres de campo duplicados."
                    )
                encontrados[nombre] = (
                    struct.unpack_from("<H", definicion, 0xA4)[0],
                    struct.unpack_from("<H", definicion, 0xA6)[0],
                )

    if encontrados != esperado:
        raise CopiaDBISAMInvalida(
            f"Los tipos o longitudes de campos de {ruta.name} no coinciden."
        )


def _leer_tablas(
    directorio: Path,
) -> tuple[dict[str, list[dict[str, Any]]], list[dict[str, Any]]]:
    tablas: dict[str, list[dict[str, Any]]] = {}
    resumen_archivos = []
    for relativo, esquema in ESQUEMAS.items():
        ruta = directorio / relativo
        _validar_esquema(ruta, esquema)
        filas = leer_tabla_dbisam(ruta, tuple(esquema))
        tablas[relativo] = filas

        indice = ruta.with_suffix(".idx")
        if not indice.is_file() or indice.stat().st_size == 0:
            raise CopiaDBISAMInvalida(
                f"Falta el archivo de índice DBISAM requerido: {indice.name}."
            )
        blob = ruta.with_suffix(".blb")
        resumen_archivos.append(
            {
                "tabla": relativo,
                "filas": len(filas),
                "bytes_dat": ruta.stat().st_size,
                "bytes_idx": indice.stat().st_size,
                "bytes_blb": blob.stat().st_size if blob.is_file() else None,
            }
        )
    return tablas, resumen_archivos


def _validar_relaciones(
    tablas: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    catalogo = tablas["Sinventario.dat"]
    categorias = tablas["Scategoria.dat"]
    existencias = tablas["SinvDep.dat"]
    depositos = tablas["Sdepositos.dat"]
    operaciones = tablas["SOperacionInv.dat"]
    detalles = tablas["SDetalleVenta.dat"]
    anulaciones = tablas["Anulaciones/SOperacionInv.dat"]

    codigos = [_texto(fila["FI_CODIGO"]) for fila in catalogo]
    claves_productos = set(codigos)
    if (
        any(not codigo for codigo in codigos)
        or len(claves_productos) != len(codigos)
    ):
        raise CopiaDBISAMInvalida(
            "Sinventario contiene claves vacías o duplicadas."
        )

    codigos_categoria = [
        _texto(fila["FD_CODIGO"]) for fila in categorias
    ]
    claves_categoria = {codigo.casefold() for codigo in codigos_categoria}
    if (
        any(not codigo for codigo in codigos_categoria)
        or len(claves_categoria) != len(codigos_categoria)
    ):
        raise CopiaDBISAMInvalida(
            "Scategoria contiene códigos vacíos o duplicados."
        )
    descripciones_categoria = {
        _texto(fila["FD_CODIGO"]).casefold(): _texto(fila["FD_DESCRIPCION"])
        for fila in categorias
    }
    codigos_categoria_producto = [
        _texto(fila["FI_CATEGORIA"]) for fila in catalogo
    ]
    productos_categoria_huerfana = sum(
        bool(codigo) and codigo.casefold() not in claves_categoria
        for codigo in codigos_categoria_producto
    )
    productos_categoria_sin_descripcion = sum(
        bool(codigo)
        and not descripciones_categoria.get(codigo.casefold())
        for codigo in codigos_categoria_producto
    )
    if productos_categoria_huerfana or productos_categoria_sin_descripcion:
        raise CopiaDBISAMInvalida(
            "Sinventario referencia categorías sin descripción en Scategoria."
        )

    ids_deposito = [fila["FDP_CODIGO"] for fila in depositos]
    claves_depositos = set(ids_deposito)
    if (
        any(identificador is None for identificador in ids_deposito)
        or len(claves_depositos) != len(ids_deposito)
    ):
        raise CopiaDBISAMInvalida("Sdepositos contiene claves vacías o duplicadas.")

    pares_stock = [
        (
            _texto(fila["FT_CODIGOPRODUCTO"]),
            fila["FT_CODIGODEPOSITO"],
        )
        for fila in existencias
    ]
    productos_huerfanos_stock = sum(
        codigo not in claves_productos for codigo, _ in pares_stock
    )
    depositos_huerfanos = sum(
        deposito not in claves_depositos for _, deposito in pares_stock
    )
    if (
        len(set(pares_stock)) != len(pares_stock)
        or productos_huerfanos_stock
        or depositos_huerfanos
        or any(not codigo for codigo, _ in pares_stock)
        or any(not _numero_valido(fila["FT_EXISTENCIA"]) for fila in existencias)
    ):
        raise CopiaDBISAMInvalida(
            "SinvDep tiene claves repetidas, referencias huérfanas o cantidades inválidas."
        )

    ventas = [fila for fila in operaciones if fila["FTI_TIPO"] == TIPO_VENTA]
    claves_venta = [
        (fila["FTI_AUTOINCREMENT"], fila["FTI_TIPO"]) for fila in ventas
    ]
    if any(clave[0] is None for clave in claves_venta) or len(
        set(claves_venta)
    ) != len(claves_venta):
        raise CopiaDBISAMInvalida(
            "SOperacionInv contiene claves de venta vacías o duplicadas."
        )
    ventas_por_clave = dict(zip(claves_venta, ventas))

    anuladas = [
        (fila["FTI_AUTOINCREMENT"], fila["FTI_TIPO"])
        for fila in anulaciones
        if fila["FTI_TIPO"] == TIPO_VENTA
    ]
    claves_anuladas = set(anuladas)
    detalle_tipo_venta = [
        fila for fila in detalles if fila["FDI_TIPOOPERACION"] == TIPO_VENTA
    ]
    detalle_vigente = [
        fila
        for fila in detalle_tipo_venta
        if fila["FDI_STATUS"] == ESTADO_VIGENTE
    ]

    detalles_huerfanos_raw = sum(
        (
            fila["FDI_OPERACION_AUTOINCREMENT"],
            fila["FDI_TIPOOPERACION"],
        )
        not in ventas_por_clave
        for fila in detalle_tipo_venta
    )
    detalles_huerfanos = 0
    documentos_incoherentes = 0
    productos_huerfanos_venta = 0
    referencias_cabecera_no_vigente = 0
    fechas_por_venta = {}
    for fila in detalle_vigente:
        clave = (
            fila["FDI_OPERACION_AUTOINCREMENT"],
            fila["FDI_TIPOOPERACION"],
        )
        if clave in claves_anuladas:
            continue
        cabecera = ventas_por_clave.get(clave)
        if cabecera is None:
            detalles_huerfanos += 1
            continue
        if _texto(fila["FDI_DOCUMENTO"]) != _texto(cabecera["FTI_DOCUMENTO"]):
            documentos_incoherentes += 1
        if (
            cabecera["FTI_STATUS"] != ESTADO_VIGENTE
            or cabecera["FTI_VISIBLE"] is not True
        ):
            referencias_cabecera_no_vigente += 1
        elif not _numero_valido(cabecera["FTI_TOTALNETO"]):
            raise CopiaDBISAMInvalida(
                "SOperacionInv tiene total neto inválido en ventas vigentes."
            )
        if _texto(fila["FDI_CODIGO"]) not in claves_productos:
            productos_huerfanos_venta += 1
        if not _numero_valido(fila["FDI_CANTIDAD"]):
            raise CopiaDBISAMInvalida(
                "SDetalleVenta tiene cantidades no numéricas en líneas vigentes."
            )
        fecha = fila["FDI_FECHAOPERACION"]
        if (
            not isinstance(fecha, date)
            or fecha == date(1899, 12, 30)
        ):
            raise CopiaDBISAMInvalida(
                "SDetalleVenta tiene fechas inválidas en líneas vigentes."
            )
        fecha_anterior = fechas_por_venta.setdefault(clave, fecha)
        if fecha_anterior != fecha:
            raise CopiaDBISAMInvalida(
                "Las líneas vigentes de una venta tienen fechas distintas."
            )

    if (
        detalles_huerfanos
        or documentos_incoherentes
        or productos_huerfanos_venta
        or referencias_cabecera_no_vigente
    ):
        raise CopiaDBISAMInvalida(
            "Las líneas vigentes de venta no coinciden con sus cabeceras o catálogo."
        )

    status_cabeceras = Counter(
        (fila["FTI_STATUS"], fila["FTI_VISIBLE"]) for fila in ventas
    )
    status_detalles = Counter(fila["FDI_STATUS"] for fila in detalle_tipo_venta)
    return {
        "productos": len(catalogo),
        "categorias": len(categorias),
        "productos_sin_categoria": sum(
            not codigo for codigo in codigos_categoria_producto
        ),
        "productos_con_categoria_huerfana": productos_categoria_huerfana,
        "productos_con_categoria_sin_descripcion": (
            productos_categoria_sin_descripcion
        ),
        "depositos": len(claves_depositos),
        "existencias": len(existencias),
        "pares_producto_deposito_unicos": len(set(pares_stock)),
        "productos_huerfanos_en_existencias": productos_huerfanos_stock,
        "depositos_huerfanos": depositos_huerfanos,
        "depositos_en_existencias": len({deposito for _, deposito in pares_stock}),
        "ventas_tipo_11": len(ventas),
        "claves_venta_duplicadas": len(claves_venta) - len(set(claves_venta)),
        "detalles_tipo_11": len(detalle_tipo_venta),
        "detalles_tipo_11_sin_cabecera": detalles_huerfanos_raw,
        "detalles_vigentes_tipo_11": len(detalle_vigente),
        "detalles_vigentes_sin_cabecera": detalles_huerfanos,
        "documentos_incoherentes": documentos_incoherentes,
        "productos_huerfanos_en_ventas": productos_huerfanos_venta,
        "detalles_vigentes_con_cabecera_no_vigente": (
            referencias_cabecera_no_vigente
        ),
        "anulaciones_tipo_11": len(anuladas),
        "anulaciones_sin_cabecera": sum(
            clave not in ventas_por_clave for clave in anuladas
        ),
        "claves_anulacion_duplicadas": len(anuladas) - len(claves_anuladas),
        "estados_cabecera_venta": dict(status_cabeceras),
        "estados_detalle_venta": dict(status_detalles),
    }


def validar_directorio(directorio: Path) -> dict[str, Any]:
    """Lee campos seleccionados y devuelve solo metadatos y agregados."""
    if not directorio.is_dir():
        raise CopiaDBISAMInvalida(
            f"No existe el directorio de la copia DBISAM: {directorio}"
        )
    try:
        tablas, resumen_archivos = _leer_tablas(directorio)
    except CopiaDBISAMInvalida:
        raise
    except (OSError, ValueError, struct.error) as exc:
        raise CopiaDBISAMInvalida(
            f"No se pudo validar la estructura DBISAM requerida: {exc}"
        ) from exc
    return {
        "archivos": resumen_archivos,
        "relaciones": _validar_relaciones(tablas),
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Valida la estructura e integridad DBISAM en solo lectura; "
            "no imprime registros."
        )
    )
    parser.add_argument(
        "directorio", type=Path, help="Carpeta Data de la copia DBISAM"
    )
    args = parser.parse_args()
    try:
        resumen = validar_directorio(args.directorio)
    except CopiaDBISAMInvalida as exc:
        parser.error(str(exc))

    for archivo in resumen["archivos"]:
        blob = (
            f"{archivo['bytes_blb']} bytes .blb"
            if archivo["bytes_blb"] is not None
            else ".blb ausente"
        )
        print(
            f"{archivo['tabla']}: {archivo['filas']} filas, "
            f"{archivo['bytes_dat']} bytes .dat, "
            f"{archivo['bytes_idx']} bytes .idx, {blob}"
        )
    for nombre, valor in resumen["relaciones"].items():
        print(f"{nombre}: {valor}")


if __name__ == "__main__":
    main()
