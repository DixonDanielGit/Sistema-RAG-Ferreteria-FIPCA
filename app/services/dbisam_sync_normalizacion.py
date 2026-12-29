"""Funciones puras de normalizacion de filas DBISAM hacia el espejo PostgreSQL."""

from __future__ import annotations

import datetime as dt
import math
from decimal import Decimal, InvalidOperation
from typing import Any


def _texto(valor: Any, max_len: int | None = None) -> str:
    if valor is None:
        return ""
    s = str(valor).strip()
    if max_len is not None and len(s) > max_len:
        return s[:max_len]
    return s


def _entero(valor: Any) -> int | None:
    if valor is None or isinstance(valor, bool):
        return None
    if isinstance(valor, int):
        return valor
    if isinstance(valor, float):
        if not math.isfinite(valor):
            return None
        return int(valor)
    texto = str(valor).strip()
    if not texto:
        return None
    try:
        return int(texto)
    except ValueError:
        return None


def _booleano_nullable(valor: Any) -> bool | None:
    if valor is None:
        return None
    return bool(valor)


def _numero(valor: Any) -> Decimal | None:
    if valor is None or isinstance(valor, bool):
        return None
    if isinstance(valor, Decimal):
        return valor if valor.is_finite() else None
    if isinstance(valor, float):
        if not math.isfinite(valor):
            return None
        return Decimal(str(valor))
    if isinstance(valor, int):
        return Decimal(valor)
    texto = str(valor).strip()
    if not texto:
        return None
    try:
        dec = Decimal(texto)
    except InvalidOperation:
        return None
    return dec if dec.is_finite() else None


def _fecha(valor: Any) -> dt.date | None:
    if valor is None:
        return None
    if isinstance(valor, dt.datetime):
        fecha = valor.date()
    elif isinstance(valor, dt.date):
        fecha = valor
    else:
        return None
    if fecha == dt.date(1899, 12, 30):
        return None
    return fecha


def _hora(valor: Any) -> dt.time | None:
    if valor is None:
        return None
    if isinstance(valor, dt.datetime):
        return valor.time()
    if isinstance(valor, dt.time):
        return valor
    return None


def _incidencia(tabla: str, clave: str | None, motivo: str, datos: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "tabla": tabla,
        "clave": clave,
        "motivo": motivo,
        "datos": datos or {},
    }


def normalizar_venta_cabecera(fila: dict[str, Any]) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    incidencias: list[dict[str, Any]] = []
    id_op = _entero(fila.get("FTI_AUTOINCREMENT"))
    tipo = _entero(fila.get("FTI_TIPO"))
    if id_op is None or tipo is None:
        incidencias.append(
            _incidencia("dbisam_venta", None, "clave_invalida", {"id": fila.get("FTI_AUTOINCREMENT"), "tipo": fila.get("FTI_TIPO")})
        )
        return None, incidencias

    clave = f"{id_op}:{tipo}"
    fecha_emision = _fecha(fila.get("FTI_FECHAEMISION"))
    if fila.get("FTI_FECHAEMISION") is not None and fecha_emision is None:
        incidencias.append(_incidencia("dbisam_venta", clave, "fecha_invalida", {"campo": "FTI_FECHAEMISION"}))

    hora_emision = _hora(fila.get("FTI_HORA"))
    emitida_en: dt.datetime | None = None
    if fecha_emision is not None:
        emitida_en = dt.datetime.combine(fecha_emision, hora_emision or dt.time.min)

    fecha_factura = _fecha(fila.get("FTI_FECHAFACTURA"))
    total_neto = _numero(fila.get("FTI_TOTALNETO"))
    if fila.get("FTI_TOTALNETO") is not None and total_neto is None:
        incidencias.append(_incidencia("dbisam_venta", clave, "cantidad_invalida", {"campo": "FTI_TOTALNETO"}))

    factor_ref = _numero(fila.get("FTI_FACTORREFERENCIA"))
    if fila.get("FTI_FACTORREFERENCIA") is not None and factor_ref is None:
        incidencias.append(_incidencia("dbisam_venta", clave, "cantidad_invalida", {"campo": "FTI_FACTORREFERENCIA"}))

    cliente = _texto(fila.get("FTI_PERSONACONTACTO"), 200)
    cantidad_nulos = cliente.count("\x00")
    if cantidad_nulos:
        cliente = " ".join(cliente.replace("\x00", " ").split())
        incidencias.append(
            _incidencia(
                "dbisam_venta",
                clave,
                "caracter_nul_normalizado",
                {
                    "campo": "FTI_PERSONACONTACTO",
                    "ocurrencias": cantidad_nulos,
                },
            )
        )

    registro = {
        "id_operacion": id_op,
        "tipo": tipo,
        "documento": _texto(fila.get("FTI_DOCUMENTO"), 40),
        "estado": _entero(fila.get("FTI_STATUS")),
        "visible": bool(fila.get("FTI_VISIBLE")) if fila.get("FTI_VISIBLE") is not None else False,
        "total_neto": total_neto,
        "factor_referencia": factor_ref,
        "fecha_emision": fecha_emision,
        "hora_emision": hora_emision,
        "emitida_en": emitida_en,
        "fecha_factura": fecha_factura,
        "deposito_origen": _entero(fila.get("FTI_DEPOSITOSOURCE")),
        "cliente": cliente,
        "id_usuario": _entero(fila.get("FTI_USER")),
    }
    return registro, incidencias


def normalizar_venta_linea(
    fila: dict[str, Any],
    *,
    tabla: str = "dbisam_venta_linea",
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    incidencias: list[dict[str, Any]] = []
    id_linea = _entero(fila.get("FDI_AUTOINCREMENT"))
    if id_linea is None:
        incidencias.append(_incidencia(tabla, None, "linea_sin_id", {"documento": _texto(fila.get("FDI_DOCUMENTO"), 40)}))
        return None, incidencias

    id_op = _entero(fila.get("FDI_OPERACION_AUTOINCREMENT"))
    tipo_op = _entero(fila.get("FDI_TIPOOPERACION"))
    if id_op is None or tipo_op is None:
        incidencias.append(_incidencia(tabla, str(id_linea), "linea_sin_operacion", {"documento": _texto(fila.get("FDI_DOCUMENTO"), 40)}))
        return None, incidencias

    clave = str(id_linea)
    fecha_op = _fecha(fila.get("FDI_FECHAOPERACION"))
    if fila.get("FDI_FECHAOPERACION") is not None and fecha_op is None:
        incidencias.append(_incidencia(tabla, clave, "fecha_invalida", {"campo": "FDI_FECHAOPERACION"}))

    cantidad = _numero(fila.get("FDI_CANTIDAD"))
    if fila.get("FDI_CANTIDAD") is not None and cantidad is None:
        incidencias.append(_incidencia(tabla, clave, "cantidad_invalida", {"campo": "FDI_CANTIDAD"}))

    registro = {
        "id_linea": id_linea,
        "id_operacion": id_op,
        "linea": _entero(fila.get("FDI_LINEA")),
        "documento": _texto(fila.get("FDI_DOCUMENTO"), 40),
        "tipo_operacion": tipo_op,
        "estado": _entero(fila.get("FDI_STATUS")),
        "visible": bool(fila.get("FDI_VISIBLE")) if fila.get("FDI_VISIBLE") is not None else False,
        "codigo": _texto(fila.get("FDI_CODIGO"), 64),
        "cantidad": cantidad,
        "fecha_operacion": fecha_op,
        "precio_con_descuento": _numero(fila.get("FDI_PRECIOCONDESCUENTO")),
        "precio_sin_descuento": _numero(fila.get("FDI_PRECIOSINDESCUENTO")),
        "costo_actual_ext": _numero(fila.get("FDI_COSTOACTUALEXT")),
    }
    if tabla == "dbisam_compra_linea":
        registro["codigo_proveedor"] = _texto(fila.get("FDI_CLIENTEPROVEEDOR"), 64)
    return registro, incidencias


def normalizar_anulacion(fila: dict[str, Any]) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    id_op = _entero(fila.get("FTI_AUTOINCREMENT"))
    tipo = _entero(fila.get("FTI_TIPO"))
    if id_op is None or tipo is None:
        return None, [_incidencia("dbisam_anulacion", None, "clave_invalida")]
    documento = _texto(fila.get("FTI_DOCUMENTO"), 40)
    fecha_emision = _fecha(fila.get("FTI_FECHAEMISION"))
    return {
        "id_operacion": id_op,
        "tipo": tipo,
        "documento": documento or None,
        "fecha_emision": fecha_emision,
    }, []


def normalizar_producto(fila: dict[str, Any]) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    codigo = _texto(fila.get("FI_CODIGO"), 64)
    return {
        "codigo": codigo,
        "descripcion": _texto(fila.get("FI_DESCRIPCION")),
        "categoria_codigo": _texto(fila.get("FI_CATEGORIA"), 64),
        "marca": _texto(fila.get("FI_MARCA"), 64),
        "estado": _booleano_nullable(fila.get("FI_STATUS")),
    }, []


def normalizar_categoria(fila: dict[str, Any]) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    codigo = _texto(fila.get("FD_CODIGO"), 64)
    return {
        "codigo": codigo,
        "descripcion": _texto(fila.get("FD_DESCRIPCION")),
        "estado": _booleano_nullable(fila.get("FD_STATUS")),
    }, []


def normalizar_deposito(fila: dict[str, Any]) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    codigo = _entero(fila.get("FDP_CODIGO"))
    if codigo is None:
        return None, [_incidencia("dbisam_deposito", None, "clave_invalida", {"codigo": str(fila.get("FDP_CODIGO"))})]
    return {
        "codigo": codigo,
        "descripcion": _texto(fila.get("FDP_DESCRIPCION")),
        "estado": _booleano_nullable(fila.get("FDP_STATUS")),
    }, []


def normalizar_existencia(fila: dict[str, Any]) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    incidencias: list[dict[str, Any]] = []
    codigo = _texto(fila.get("FT_CODIGOPRODUCTO"), 64)
    deposito = _entero(fila.get("FT_CODIGODEPOSITO"))
    lote = _texto(fila.get("FT_LOTE"), 128)
    if deposito is None:
        incidencias.append(_incidencia("dbisam_existencia", codigo, "clave_invalida", {"deposito": str(fila.get("FT_CODIGODEPOSITO"))}))
        return None, incidencias

    existencia = _numero(fila.get("FT_EXISTENCIA"))
    if fila.get("FT_EXISTENCIA") is not None and existencia is None:
        incidencias.append(_incidencia("dbisam_existencia", f"{codigo}:{deposito}:{lote}", "cantidad_invalida"))

    return {
        "codigo": codigo,
        "deposito": deposito,
        "lote": lote,
        "existencia": existencia,
        "tipo": _entero(fila.get("FT_TIPO")),
        "estado": _entero(fila.get("FT_STATUS")),
        "visible": _booleano_nullable(fila.get("FT_VISIBLE")),
    }, incidencias


def normalizar_precio(fila: dict[str, Any]) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    codigo = _texto(fila.get("FIC_CODEITEM"), 64)
    return {
        "codigo": codigo,
        "costo_actual_ext": _numero(fila.get("FIC_COSTOACTEXTRANJERO")),
        "p01_sin_impuesto": _numero(fila.get("FIC_P01PRECIOSINIMPUESTO")),
        "p01_total": _numero(fila.get("FIC_P01IPRECIOTOTAL")),
        "p01_total_ext": _numero(fila.get("FIC_P01PRECIOTOTALEXT")),
        "iva_activo": _booleano_nullable(fila.get("FIC_IMP01ACTIVO")),
        "iva_exento": _booleano_nullable(fila.get("FIC_IMP01EXENTO")),
        "iva_monto": _numero(fila.get("FIC_IMP01MONTO")),
    }, []


def normalizar_proveedor(fila: dict[str, Any]) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    codigo = _texto(fila.get("FP_CODIGO"), 64)
    return {
        "codigo": codigo,
        "descripcion": _texto(fila.get("FP_DESCRIPCION")),
        "telefono": _texto(fila.get("FP_TELEFONO")),
        "email": _texto(fila.get("FP_EMAIL")),
        "contacto": _texto(fila.get("FP_CONTACTO")),
        "rif": _texto(fila.get("FP_RIF")),
        "estado": _booleano_nullable(fila.get("FP_STATUS")),
    }, []


def normalizar_producto_proveedor(fila: dict[str, Any]) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    cod_prod = _texto(fila.get("FTP_CODEPRODUCTO"), 64)
    cod_prov = _texto(fila.get("FTP_CODPROVEEDOR"), 64)
    if not cod_prod or not cod_prov:
        return None, [_incidencia("dbisam_producto_proveedor", f"{cod_prod}:{cod_prov}", "clave_invalida")]
    return {
        "codigo_producto": cod_prod,
        "codigo_proveedor": cod_prov,
    }, []


def normalizar_tasa(fila: dict[str, Any]) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    codigo = _entero(fila.get("FM_CODE"))
    if codigo is None:
        return None, [_incidencia("dbisam_tasa", None, "clave_invalida", {"codigo": str(fila.get("FM_CODE"))})]
    return {
        "codigo": codigo,
        "descripcion": _texto(fila.get("FM_DESCRIPCION")),
        "factor": _numero(fila.get("FM_FACTOR")),
        "estado": _booleano_nullable(fila.get("FM_STATUS")),
    }, []
