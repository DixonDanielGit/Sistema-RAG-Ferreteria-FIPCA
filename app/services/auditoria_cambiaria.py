"""Cálculo administrativo de brecha cambiaria para una operación."""

from __future__ import annotations

import json
import math
import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Literal
from urllib.error import URLError
from urllib.request import Request, urlopen

from app.config import get_settings
from app.services.dbisam_snapshot import leer_tabla_dbisam

URL_TASA_BCV = "https://ve.dolarapi.com/v1/dolares/oficial"
URL_TASA_BCV_HISTORICO = "https://ve.dolarapi.com/v1/historicos/dolares/oficial"
INTENT_AUDITORIA_CAMBIARIA = "auditoria_cambiaria_administrativa"
UMBRAL_DESCUENTO_PORCENTAJE = Decimal("20")
TIMEOUT_API_SEGUNDOS = 8
MAXIMO_RESPUESTA_API_BYTES = 16_384
MAXIMO_RESPUESTA_HISTORICO_BYTES = 1_048_576
COLUMNAS_AUDITORIA = (
    "Monto Sistema ($)",
    "Tasa BCV",
    "Factura Bs (BCV)",
    "Forma de pago",
    "Bs cobrados",
    "Tasa Paralelo",
    "Valor real recibido (USD/USDT)",
    "Variación conversión (%)",
    "Descuento comercial (%)",
    "Descuento Total (%)",
    "Estado",
)


class ConsultaCambiariaInvalida(ValueError):
    """La consulta no contiene los datos válidos para auditar una venta."""


class TasaCambioNoDisponible(RuntimeError):
    """No se pudo obtener una tasa válida desde sus fuentes oficiales."""


@dataclass(frozen=True)
class Operacion:
    tipo_pago: Literal["bs", "usd"]
    monto_usd: Decimal
    descuento_comercial_porcentaje: Decimal
    bolivares_cobrados: Decimal | None = None
    usdt_neto_recibido: Decimal | None = None


@dataclass(frozen=True)
class ResultadoAuditoria:
    tipo_pago: Literal["bs", "usd"]
    monto_usd: Decimal
    tasa_bcv: Decimal
    total_bs_factura: Decimal
    total_bs: Decimal | None
    tasa_paralelo: Decimal | None
    valor_real_recibido: Decimal
    usdt_neto_recibido: Decimal | None
    variacion_conversion_porcentaje: Decimal
    descuento_comercial_porcentaje: Decimal
    descuento_total_porcentaje: Decimal
    veredicto: str

    def a_dict(self) -> dict[str, Any]:
        return {
            "monto_sistema_usd": float(self.monto_usd),
            "tasa_bcv": float(self.tasa_bcv),
            "total_bs_factura": float(self.total_bs_factura),
            "total_bs": float(self.total_bs) if self.total_bs is not None else None,
            "tasa_paralelo": (
                float(self.tasa_paralelo)
                if self.tasa_paralelo is not None
                else None
            ),
            "valor_real_recibido": float(self.valor_real_recibido),
            "usdt_neto_recibido": (
                float(self.usdt_neto_recibido)
                if self.usdt_neto_recibido is not None
                else None
            ),
            "variacion_conversion_porcentaje": float(
                self.variacion_conversion_porcentaje
            ),
            "descuento_comercial_porcentaje": float(
                self.descuento_comercial_porcentaje
            ),
            "descuento_total": float(self.descuento_total_porcentaje / 100),
            "descuento_total_porcentaje": float(
                self.descuento_total_porcentaje
            ),
            "veredicto": self.veredicto,
        }


def _normalizar(texto: str) -> str:
    normalizado = unicodedata.normalize("NFKD", texto.casefold())
    return "".join(
        caracter
        for caracter in normalizado
        if not unicodedata.combining(caracter)
    )


def _representable_como_float(valor: Decimal) -> bool:
    try:
        return math.isfinite(float(valor))
    except OverflowError:
        return False


_PATRON_MONTO = re.compile(
    r"\bmonto\s+(?:(?:del?\s+)?sistema|facturado|usd)\s*"
    r"(?:\(?\s*(?:usd|\$)\s*\)?)?\s*(?:es|:|=)?\s*"
    r"(?:usd\s*)?\$?\s*([+-]?\d[\d.,]*)",
    re.IGNORECASE,
)
_PATRON_DESCUENTO = re.compile(
    r"\bdescuento(?:\s+comercial)?\s*(?:de|es|:|=)?\s*"
    r"([+-]?\d[\d.,]*)\s*%",
    re.IGNORECASE,
)
_PATRON_DESCUENTO_SIN_PORCENTAJE = re.compile(
    r"\bdescuento(?:\s+comercial)?\s*(?:de|es|:|=)?\s*"
    r"[+-]?\d[\d.,]*(?!\s*%)",
    re.IGNORECASE,
)
_PATRON_BS_COBRADOS = re.compile(
    r"\b(?:total\s+(?:en\s+)?(?:bs\.?|bolivares?)(?:\s+cobrados)?|"
    r"(?:bs|bolivares?)\s+cobrados|"
    r"(?:monto\s+)?cobrado\s+en\s+(?:bs|bolivares?))\s*"
    r"(?:es|:|=)?\s*([+-]?\d[\d.,]*)",
    re.IGNORECASE,
)
_PATRON_USDT_NETO = re.compile(
    r"\b(?:usdt\s+(?:net[oa]s?\s+)?recibid[oa]s?|"
    r"net[oa]s?\s+usdt\s+recibid[oa]s?)\s*"
    r"(?:es|:|=)?\s*([+-]?\d[\d.,]*)",
    re.IGNORECASE,
)
_PATRON_PAGO_BS = re.compile(
    r"\b(?:venta|pago|cobro|pagada|pagado|cobrada|cobrado)\b"
    r".{0,30}\b(?:en|con)\s+(?:efectivo\s+)?"
    r"(?:bs|bolivares|bolivar)\b"
)
_PATRON_PAGO_USD = re.compile(
    r"\b(?:venta|pago|cobro|pagada|pagado|cobrada|cobrado)\b"
    r".{0,30}\b(?:en|con)\s+(?:efectivo\s+)?"
    r"(?:usd|dolares|divisas)\b"
)


def parece_consulta_operacion(pregunta: str) -> bool:
    """Identifica consultas con campos de una operación y moneda de pago."""
    consulta = _normalizar(pregunta)
    return bool(
        _PATRON_MONTO.search(consulta)
        or re.search(r"\bbrecha cambiaria\b", consulta)
        or re.search(r"\bdescuento comercial\b", consulta)
    )


def _parsear_numero(texto: str, campo: str) -> Decimal:
    valor = texto.strip()
    if not valor or not re.fullmatch(r"[+-]?\d[\d.,]*", valor):
        raise ConsultaCambiariaInvalida(
            f"El valor de {campo} no tiene un formato numérico válido."
        )

    signo = ""
    if valor[0] in "+-":
        signo, valor = valor[0], valor[1:]
    if not valor:
        raise ConsultaCambiariaInvalida(
            f"El valor de {campo} no tiene un formato numérico válido."
        )

    if "," in valor and "." in valor:
        separador_decimal = "," if valor.rfind(",") > valor.rfind(".") else "."
        separador_miles = "." if separador_decimal == "," else ","
        entero, decimal = valor.rsplit(separador_decimal, 1)
        grupos = entero.split(separador_miles)
        if (
            len(grupos) > 1
            and (
                not 1 <= len(grupos[0]) <= 3
                or any(len(grupo) != 3 for grupo in grupos[1:])
            )
        ):
            raise ConsultaCambiariaInvalida(
                f"El valor de {campo} no tiene un formato numérico válido."
            )
        valor = "".join(grupos) + "." + decimal
    elif "," in valor or "." in valor:
        separador = "," if "," in valor else "."
        grupos = valor.split(separador)
        if len(grupos) > 2:
            if any(len(grupo) != 3 for grupo in grupos[1:]):
                raise ConsultaCambiariaInvalida(
                    f"El valor de {campo} es ambiguo; use formato 1.234,56."
                )
            valor = "".join(grupos)
        else:
            entero, decimal = grupos
            if len(decimal) == 3 and separador == "." and 1 <= len(entero) <= 3:
                valor = entero + decimal
            elif len(decimal) == 3:
                raise ConsultaCambiariaInvalida(
                    f"El valor de {campo} es ambiguo; use formato 1.234,56."
                )
            elif 1 <= len(decimal) <= 2:
                valor = entero + "." + decimal
            else:
                raise ConsultaCambiariaInvalida(
                    f"El valor de {campo} es ambiguo; use formato 1.234,56."
                )

    try:
        resultado = Decimal(signo + valor)
    except InvalidOperation as exc:
        raise ConsultaCambiariaInvalida(
            f"El valor de {campo} no tiene un formato numérico válido."
        ) from exc
    if not resultado.is_finite():
        raise ConsultaCambiariaInvalida(
            f"El valor de {campo} debe ser un número finito."
        )
    if not _representable_como_float(resultado):
        raise ConsultaCambiariaInvalida(
            f"El valor de {campo} excede el rango numérico admitido."
        )
    return resultado


def parsear_operacion(pregunta: str) -> Operacion | None:
    """Lee una sola operación descrita con campos explícitos en el chat."""
    consulta = _normalizar(pregunta)
    if not parece_consulta_operacion(consulta):
        return None

    pago_bs = _PATRON_PAGO_BS.search(consulta) is not None
    pago_usd = _PATRON_PAGO_USD.search(consulta) is not None
    if pago_bs == pago_usd:
        raise ConsultaCambiariaInvalida(
            "Indica una sola forma de pago: «venta en Bs» o "
            "«venta en efectivo USD»."
        )

    coincidencias_monto = list(_PATRON_MONTO.finditer(consulta))
    if not coincidencias_monto:
        raise ConsultaCambiariaInvalida(
            "Indica el monto con el formato «Monto Sistema USD: 100»."
        )
    if len(coincidencias_monto) > 1:
        raise ConsultaCambiariaInvalida(
            "Indica un solo monto del sistema en USD."
        )
    monto_usd = _parsear_numero(coincidencias_monto[0].group(1), "monto USD")
    if monto_usd <= 0:
        raise ConsultaCambiariaInvalida("El monto USD debe ser mayor que cero.")

    coincidencias_bs = list(_PATRON_BS_COBRADOS.finditer(consulta))
    if len(coincidencias_bs) > 1:
        raise ConsultaCambiariaInvalida(
            "Indica un solo monto de bolívares cobrados."
        )
    bolivares_cobrados = None
    if coincidencias_bs:
        if not pago_bs:
            raise ConsultaCambiariaInvalida(
                "El monto en bolívares cobrados solo aplica a una venta pagada en Bs."
            )
        bolivares_cobrados = _parsear_numero(
            coincidencias_bs[0].group(1),
            "bolívares cobrados",
        )
        if bolivares_cobrados <= 0:
            raise ConsultaCambiariaInvalida(
                "Los bolívares cobrados deben ser mayores que cero."
            )

    coincidencias_usdt = list(_PATRON_USDT_NETO.finditer(consulta))
    if len(coincidencias_usdt) > 1:
        raise ConsultaCambiariaInvalida(
            "Indica un solo monto neto recibido en USDT."
        )
    usdt_neto_recibido = None
    if pago_usd:
        if not coincidencias_usdt:
            raise ConsultaCambiariaInvalida(
                "Para medir la conversión de dólares a USDT, indica el "
                "«USDT netos recibidos»."
            )
        usdt_neto_recibido = _parsear_numero(
            coincidencias_usdt[0].group(1),
            "USDT netos recibidos",
        )
        if usdt_neto_recibido <= 0:
            raise ConsultaCambiariaInvalida(
                "Los USDT netos recibidos deben ser mayores que cero."
            )
    elif coincidencias_usdt:
        raise ConsultaCambiariaInvalida(
            "El dato de USDT netos recibidos solo aplica a un pago en "
            "efectivo USD."
        )

    coincidencias_descuento = list(_PATRON_DESCUENTO.finditer(consulta))
    if len(coincidencias_descuento) > 1:
        raise ConsultaCambiariaInvalida(
            "Indica un solo descuento comercial."
        )
    descuento_comercial = Decimal(0)
    if coincidencias_descuento:
        descuento_comercial = _parsear_numero(
            coincidencias_descuento[0].group(1),
            "descuento comercial",
        )
    elif _PATRON_DESCUENTO_SIN_PORCENTAJE.search(consulta):
        raise ConsultaCambiariaInvalida(
            "Indica el descuento comercial como porcentaje, por ejemplo 5 %."
        )
    if not Decimal(0) <= descuento_comercial <= Decimal(100):
        raise ConsultaCambiariaInvalida(
            "El descuento comercial debe estar entre 0 % y 100 %."
        )

    return Operacion(
        tipo_pago="bs" if pago_bs else "usd",
        monto_usd=monto_usd,
        descuento_comercial_porcentaje=descuento_comercial,
        bolivares_cobrados=bolivares_cobrados,
        usdt_neto_recibido=usdt_neto_recibido,
    )


def obtener_tasa_paralelo(ruta_dbisam: Path) -> Decimal:
    """Lee el factor actual de la moneda Dólares en la copia DBISAM o PostgreSQL."""
    if get_settings().fuente_catalogo == "postgres":
        from app.db.session import consultar_todos

        filas_pg = consultar_todos(
            "SELECT descripcion, factor FROM dbisam_tasa WHERE presente_origen",
            rag=True,
        )
        filas = [
            {"FM_DESCRIPCION": f["descripcion"], "FM_FACTOR": f["factor"]}
            for f in filas_pg
        ]
    else:
        try:
            filas = leer_tabla_dbisam(
                ruta_dbisam / "Smoneda.dat",
                ("FM_DESCRIPCION", "FM_FACTOR"),
            )
        except (OSError, ValueError) as exc:
            raise TasaCambioNoDisponible(
                "No se pudo leer la tasa Paralelo desde Smoneda en la copia DBISAM."
            ) from exc

    filas_dolares = [
        fila
        for fila in filas
        if _normalizar(str(fila.get("FM_DESCRIPCION") or "")).strip()
        == "dolares"
    ]
    if len(filas_dolares) != 1:
        raise TasaCambioNoDisponible(
            "No se encontró una única moneda Dólares para leer la tasa Paralelo."
        )

    valor = filas_dolares[0].get("FM_FACTOR")
    if isinstance(valor, bool) or not isinstance(valor, (int, float, Decimal)):
        raise TasaCambioNoDisponible(
            "La tasa Paralelo de la moneda Dólares no es numérica."
        )
    try:
        tasa = Decimal(str(valor))
    except InvalidOperation as exc:
        raise TasaCambioNoDisponible(
            "La tasa Paralelo de la moneda Dólares no es numérica."
        ) from exc
    if (
        not tasa.is_finite()
        or not _representable_como_float(tasa)
        or tasa <= 0
    ):
        raise TasaCambioNoDisponible(
            "La tasa Paralelo de la moneda Dólares debe ser mayor que cero."
        )
    return tasa


def _solicitar_json_dolarapi(url: str, max_bytes: int) -> Any:
    """Ejecuta una consulta GET a DolarAPI y valida el cuerpo JSON."""
    solicitud = Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "Sistema-RAG-Ferreteria-FIPCA/1.0",
        },
        method="GET",
    )
    try:
        with urlopen(solicitud, timeout=TIMEOUT_API_SEGUNDOS) as respuesta:
            if respuesta.status != 200:
                raise TasaCambioNoDisponible(
                    "DolarAPI no devolvió una respuesta exitosa para la tasa BCV."
                )
            contenido = respuesta.read(max_bytes + 1)
    except TasaCambioNoDisponible:
        raise
    except (OSError, TimeoutError, URLError) as exc:
        raise TasaCambioNoDisponible(
            "No se pudo consultar la tasa BCV en DolarAPI."
        ) from exc

    if len(contenido) > max_bytes:
        raise TasaCambioNoDisponible(
            "La respuesta de DolarAPI excede el tamaño permitido."
        )
    try:
        return json.loads(contenido.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise TasaCambioNoDisponible(
            "DolarAPI devolvió un JSON inválido para la tasa BCV."
        ) from exc


def _validar_promedio_bcv(valor: Any) -> Decimal:
    """Valida que el campo promedio de DolarAPI sea un Decimal positivo finito."""
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        raise TasaCambioNoDisponible(
            "DolarAPI no entregó un promedio numérico para la tasa BCV."
        )
    try:
        tasa = Decimal(str(valor))
    except InvalidOperation as exc:
        raise TasaCambioNoDisponible(
            "DolarAPI no entregó un promedio numérico para la tasa BCV."
        ) from exc
    if (
        not tasa.is_finite()
        or not _representable_como_float(tasa)
        or tasa <= 0
    ):
        raise TasaCambioNoDisponible(
            "El promedio BCV de DolarAPI debe ser mayor que cero."
        )
    return tasa


def obtener_tasa_bcv() -> Decimal:
    """Obtiene el promedio oficial USD publicado por DolarAPI."""
    datos = _solicitar_json_dolarapi(URL_TASA_BCV, MAXIMO_RESPUESTA_API_BYTES)
    if (
        not isinstance(datos, dict)
        or str(datos.get("moneda", "")).upper() != "USD"
        or str(datos.get("fuente", "")).casefold() != "oficial"
    ):
        raise TasaCambioNoDisponible(
            "La respuesta de DolarAPI no corresponde a la tasa oficial USD."
        )
    return _validar_promedio_bcv(datos.get("promedio"))


def obtener_tasa_bcv_historico() -> list[tuple[date, Decimal]]:
    """Obtiene el histórico diario oficial BCV ordenado por fecha ascendente."""
    datos = _solicitar_json_dolarapi(
        URL_TASA_BCV_HISTORICO, MAXIMO_RESPUESTA_HISTORICO_BYTES
    )
    if not isinstance(datos, list):
        raise TasaCambioNoDisponible(
            "DolarAPI devolvió un histórico inválido para la tasa BCV."
        )
    por_fecha: dict[date, Decimal] = {}
    for item in datos:
        if (
            not isinstance(item, dict)
            or str(item.get("fuente", "")).casefold() != "oficial"
        ):
            continue
        fecha_raw = item.get("fecha")
        if not isinstance(fecha_raw, str):
            continue
        try:
            fecha_item = date.fromisoformat(fecha_raw.strip()[:10])
        except ValueError:
            continue
        try:
            tasa = _validar_promedio_bcv(item.get("promedio"))
        except TasaCambioNoDisponible:
            continue
        por_fecha[fecha_item] = tasa
    if not por_fecha:
        raise TasaCambioNoDisponible(
            "DolarAPI no entregó registros históricos válidos para la tasa BCV."
        )
    return sorted(por_fecha.items(), key=lambda par: par[0])


def calcular(
    operacion: Operacion,
    *,
    tasa_paralelo: Decimal | None,
    tasa_bcv: Decimal,
) -> ResultadoAuditoria:
    """Aplica las reglas de brecha cambiaria confirmadas por el usuario."""
    if not tasa_bcv.is_finite() or tasa_bcv <= 0:
        raise ValueError("La tasa BCV debe ser mayor que cero.")
    total_bs_factura = operacion.monto_usd * tasa_bcv
    if operacion.tipo_pago == "bs":
        if tasa_paralelo is None or not tasa_paralelo.is_finite():
            raise ValueError("La tasa Paralelo debe estar disponible.")
        if tasa_paralelo <= 0:
            raise ValueError("La tasa Paralelo debe ser mayor que cero.")
        total_bs = (
            operacion.bolivares_cobrados
            if operacion.bolivares_cobrados is not None
            else total_bs_factura
        )
        valor_real_recibido = total_bs / tasa_paralelo
        usdt_neto_recibido = None
    else:
        if operacion.usdt_neto_recibido is None:
            raise ConsultaCambiariaInvalida(
                "Indica los USDT netos recibidos para calcular la conversión."
            )
        total_bs = None
        valor_real_recibido = operacion.usdt_neto_recibido
        usdt_neto_recibido = operacion.usdt_neto_recibido
        tasa_paralelo = None

    variacion_conversion = (
        (valor_real_recibido - operacion.monto_usd)
        / operacion.monto_usd
        * 100
    )
    perdida_cambiaria = -variacion_conversion
    descuento_total = (
        perdida_cambiaria + operacion.descuento_comercial_porcentaje
    )
    valores_calculados = (
        total_bs_factura,
        total_bs,
        valor_real_recibido,
        variacion_conversion,
        descuento_total,
    )
    if any(
        valor is not None
        and (not valor.is_finite() or not _representable_como_float(valor))
        for valor in valores_calculados
    ):
        raise ConsultaCambiariaInvalida(
            "El resultado excede el rango numérico admitido."
        )
    if descuento_total <= UMBRAL_DESCUENTO_PORCENTAJE:
        veredicto = "✅ DATO BUENO (Rentable)"
    else:
        veredicto = (
            "🚨 DATO MALO (Pérdida de margen - Supera el 20%)"
        )

    return ResultadoAuditoria(
        tipo_pago=operacion.tipo_pago,
        monto_usd=operacion.monto_usd,
        tasa_bcv=tasa_bcv,
        total_bs_factura=total_bs_factura,
        total_bs=total_bs,
        tasa_paralelo=tasa_paralelo,
        valor_real_recibido=valor_real_recibido,
        usdt_neto_recibido=usdt_neto_recibido,
        variacion_conversion_porcentaje=variacion_conversion,
        descuento_comercial_porcentaje=(
            operacion.descuento_comercial_porcentaje
        ),
        descuento_total_porcentaje=descuento_total,
        veredicto=veredicto,
    )


def _formato_es(numero: Decimal, decimales: int = 2) -> str:
    texto = f"{numero:,.{decimales}f}"
    return texto.replace(",", "\0").replace(".", ",").replace("\0", ".")


def formatear_respuesta(resultado: ResultadoAuditoria) -> str:
    if resultado.tipo_pago == "bs":
        valor_real = (
            f"${_formato_es(resultado.valor_real_recibido)} "
            "a tasa Paralelo"
        )
        forma_pago = "Bolívares"
        monto_recibido = (
            f"{_formato_es(resultado.total_bs)} Bs cobrados"
            if resultado.total_bs is not None
            else "No aplica"
        )
        perdida_conversion = (
            "Pérdida cambiaria Bs→USD"
            if resultado.variacion_conversion_porcentaje <= 0
            else "Ganancia cambiaria Bs→USD"
        )
    else:
        valor_real = (
            f"{_formato_es(resultado.valor_real_recibido)} USDT netos"
        )
        forma_pago = "Efectivo USD"
        monto_recibido = "No aplica"
        perdida_conversion = (
            "Pérdida de conversión USD→USDT"
            if resultado.variacion_conversion_porcentaje <= 0
            else "Ganancia de conversión USD→USDT"
        )
    signo_variacion = (
        "+" if resultado.variacion_conversion_porcentaje > 0 else ""
    )
    fila = [
        _formato_es(resultado.monto_usd),
        _formato_es(resultado.tasa_bcv, 4),
        _formato_es(resultado.total_bs_factura),
        forma_pago,
        monto_recibido,
        (
            _formato_es(resultado.tasa_paralelo, 2)
            if resultado.tasa_paralelo is not None
            else "No aplica"
        ),
        _formato_es(resultado.valor_real_recibido),
        f"{signo_variacion}{_formato_es(resultado.variacion_conversion_porcentaje)}",
        _formato_es(resultado.descuento_comercial_porcentaje),
        _formato_es(resultado.descuento_total_porcentaje),
        resultado.veredicto,
    ]
    etiqueta_valor_real = (
        "Valor real recibido"
        if resultado.tipo_pago == "bs"
        else "USDT netos recibidos"
    )
    return "\n".join(
        [
            "Generé el Excel de auditoría cambiaria; descárgalo con "
            "«Descargar Excel».",
            "",
            "1. Resumen Ejecutivo:",
            f"- Monto Sistema: ${_formato_es(resultado.monto_usd)}",
            f"- Tasa BCV: {_formato_es(resultado.tasa_bcv, 4)}",
            f"- Factura emitida a BCV: "
            f"{_formato_es(resultado.total_bs_factura)} Bs",
            f"- Forma de pago: {forma_pago}",
            f"- {perdida_conversion}: "
            f"**{signo_variacion}"
            f"{_formato_es(resultado.variacion_conversion_porcentaje)} %**",
            f"- {etiqueta_valor_real}: {valor_real}",
            f"- Bs cobrados: {monto_recibido}",
            f"- Descuento comercial aplicado: "
            f"{_formato_es(resultado.descuento_comercial_porcentaje)} %",
            f"- Porcentaje de Descuento/Brecha Total: "
            f"**{_formato_es(resultado.descuento_total_porcentaje)} %**",
            f"- Veredicto: **{resultado.veredicto}**",
            "",
            "2. Fila lista para copiar y pegar en Excel "
            "(separada por tabuladores):",
            "\t".join(fila),
        ]
    )
