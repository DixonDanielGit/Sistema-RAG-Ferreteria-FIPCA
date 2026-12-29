"""Tasas de cambio del módulo de estadísticas de ventas.

Reúne las dos tasas que muestra el resumen del módulo:

* **BCV**: se consulta en la API oficial de DolarAPI y se guarda en caché
  durante ``TTL_BCV_SEGUNDOS`` para no depender de la red en cada carga;
* **interna**: se lee de la tabla ``dbisam_tasa`` de la base de datos con la
  misma extracción que usa el chat («tasa Paralelo»).

Ninguna falla tira abajo las estadísticas: si una tasa no está disponible se
devuelve ``valor: None`` y el motivo queda en ``motivo`` para mostrarlo.
"""

from __future__ import annotations

import logging
import math
import threading
import time
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from app.config import get_settings
from app.services import auditoria_cambiaria

logger = logging.getLogger("ferreteria.tasas")

# Vigencia de la tasa BCV consultada y pausa mínima entre intentos fallidos.
TTL_BCV_SEGUNDOS = 900
INTERVALO_REINTENTO_SEGUNDOS = 60
FUENTE_BCV = "DolarAPI (oficial BCV)"
FUENTE_INTERNA = "Base de datos (dbisam_tasa)"

_bloqueo = threading.Lock()
_cache_bcv: dict[str, Any] = {
    "valor": None,  # último valor consultado con éxito
    "momento": None,  # time.monotonic() de esa consulta
    "fecha": None,  # fecha local ISO de esa consulta
    "intento": None,  # time.monotonic() del último intento
    "motivo": None,  # motivo del último intento fallido
}
_cache_bcv_historico: dict[str, Any] = {
    "tabla": None,  # list[tuple[date, Decimal]] ordenada ascendente
    "momento": None,
    "intento": None,
    "motivo": None,
}


def _respuesta(
    valor: Any,
    fuente: str,
    fecha: str | None,
    motivo: str | None,
) -> dict[str, Any]:
    return {
        "valor": float(valor) if valor is not None else None,
        "fuente": fuente,
        "actualizada": fecha,
        "motivo": motivo,
    }


def _formato_fecha(iso: str) -> str:
    if len(iso) == 10:
        return date.fromisoformat(iso).strftime("%d/%m/%Y")
    momento = datetime.fromisoformat(iso)
    return momento.strftime("%d/%m/%Y %H:%M")


def describir(registro: dict[str, Any]) -> str:
    """Descripción en español de una tasa para reportes y notas."""
    if registro.get("valor") is None:
        return registro.get("motivo") or "Sin datos disponibles."
    partes = [registro.get("fuente") or ""]
    fecha = registro.get("actualizada")
    if fecha:
        partes.append(f"actualizada el {_formato_fecha(fecha)}")
    if registro.get("motivo"):
        partes.append(str(registro["motivo"]))
    return " · ".join(parte for parte in partes if parte)


def _respuesta_bcv_cache(valor: Any, motivo: str) -> dict[str, Any]:
    """Devuelve el último valor guardado o el motivo por el que falta."""
    if valor is not None:
        return _respuesta(
            valor,
            FUENTE_BCV,
            _cache_bcv["fecha"],
            f"{motivo} Se muestra el último valor consultado.",
        )
    return _respuesta(None, FUENTE_BCV, None, motivo)


def _tasa_bcv() -> dict[str, Any]:
    """Tasa BCV desde DolarAPI con caché de 15 minutos y reintento acotado."""
    with _bloqueo:
        ahora = time.monotonic()
        valor_cache = _cache_bcv["valor"]
        momento_cache = _cache_bcv["momento"]
        ultimo_intento = _cache_bcv["intento"]

        vigente = (
            valor_cache is not None
            and momento_cache is not None
            and ahora - momento_cache < TTL_BCV_SEGUNDOS
        )
        if vigente:
            return _respuesta(
                valor_cache, FUENTE_BCV, _cache_bcv["fecha"], None
            )

        puede_reintentar = (
            ultimo_intento is None
            or ahora - ultimo_intento >= INTERVALO_REINTENTO_SEGUNDOS
        )
        if puede_reintentar:
            _cache_bcv["intento"] = ahora
            try:
                valor = auditoria_cambiaria.obtener_tasa_bcv()
            except auditoria_cambiaria.TasaCambioNoDisponible as exc:
                logger.info("Tasa BCV no disponible: %s", exc)
                _cache_bcv["motivo"] = str(exc)
                return _respuesta_bcv_cache(valor_cache, str(exc))
            except Exception:
                logger.exception("No se pudo consultar la tasa BCV")
                _cache_bcv["motivo"] = (
                    "No se pudo consultar la tasa BCV en DolarAPI."
                )
                return _respuesta_bcv_cache(
                    valor_cache, _cache_bcv["motivo"]
                )
            _cache_bcv["valor"] = valor
            _cache_bcv["momento"] = ahora
            _cache_bcv["fecha"] = datetime.now().astimezone().isoformat(
                timespec="seconds"
            )
            _cache_bcv["motivo"] = None
            return _respuesta(valor, FUENTE_BCV, _cache_bcv["fecha"], None)

        # Hubo un intento fallido hace poco: no se vuelve a golpear la API.
        motivo = _cache_bcv["motivo"] or (
            "No se pudo consultar la tasa BCV en DolarAPI."
        )
        return _respuesta_bcv_cache(valor_cache, motivo)


def _buscar_tasa_en_historico(
    tabla: list[tuple[date, Any]],
    fecha_objetivo: date,
) -> tuple[date, Any] | None:
    """Devuelve la tasa publicada en ``fecha_objetivo`` o la más reciente anterior."""
    elegida: tuple[date, Any] | None = None
    for fecha_item, tasa in tabla:
        if fecha_item > fecha_objetivo:
            break
        elegida = (fecha_item, tasa)
    return elegida


def _tasa_bcv_por_fecha(fecha_objetivo: date) -> dict[str, Any]:
    """Tasa BCV para una fecha puntual desde el histórico de DolarAPI."""
    with _bloqueo:
        ahora = time.monotonic()
        tabla_cache = _cache_bcv_historico["tabla"]
        momento_cache = _cache_bcv_historico["momento"]
        ultimo_intento = _cache_bcv_historico["intento"]

        vigente = (
            tabla_cache is not None
            and momento_cache is not None
            and ahora - momento_cache < TTL_BCV_SEGUNDOS
        )
        if not vigente:
            puede_reintentar = (
                ultimo_intento is None
                or ahora - ultimo_intento >= INTERVALO_REINTENTO_SEGUNDOS
            )
            if puede_reintentar:
                _cache_bcv_historico["intento"] = ahora
                try:
                    tabla_nueva = auditoria_cambiaria.obtener_tasa_bcv_historico()
                except auditoria_cambiaria.TasaCambioNoDisponible as exc:
                    logger.info("Histórico BCV no disponible: %s", exc)
                    _cache_bcv_historico["motivo"] = str(exc)
                except Exception:
                    logger.exception("No se pudo consultar el histórico BCV")
                    _cache_bcv_historico["motivo"] = (
                        "No se pudo consultar la tasa BCV en DolarAPI."
                    )
                else:
                    tabla_cache = tabla_nueva
                    _cache_bcv_historico["tabla"] = tabla_nueva
                    _cache_bcv_historico["momento"] = ahora
                    _cache_bcv_historico["motivo"] = None

        if tabla_cache is not None:
            encontrada = _buscar_tasa_en_historico(tabla_cache, fecha_objetivo)
            if encontrada is not None:
                fecha_pub, valor = encontrada
                motivo = (
                    None
                    if vigente or _cache_bcv_historico["motivo"] is None
                    else f"{_cache_bcv_historico['motivo']} Se muestra el último valor consultado."
                )
                return _respuesta(valor, FUENTE_BCV, fecha_pub.isoformat(), motivo)
            return _respuesta(
                None,
                FUENTE_BCV,
                None,
                f"No hay tasa BCV registrada para {fecha_objetivo.strftime('%d/%m/%Y')}.",
            )

        motivo = _cache_bcv_historico["motivo"] or (
            "No se pudo consultar la tasa BCV en DolarAPI."
        )
        return _respuesta(None, FUENTE_BCV, None, motivo)


def _tasa_bcv_aplicable(fecha_objetivo: date) -> dict[str, Any]:
    if fecha_objetivo < date.today():
        return _tasa_bcv_por_fecha(fecha_objetivo)
    return _tasa_bcv()


def _tasa_interna() -> dict[str, Any]:
    """Tasa interna desde la base de datos; si no hay datos, no falla."""
    try:
        valor = auditoria_cambiaria.obtener_tasa_paralelo(
            get_settings().dbisam_data_path
        )
    except auditoria_cambiaria.TasaCambioNoDisponible as exc:
        logger.info("Tasa interna no disponible: %s", exc)
        return _respuesta(
            None,
            FUENTE_INTERNA,
            None,
            "Sin datos de tasa interna en la base de datos.",
        )
    except Exception:
        logger.exception("No se pudo leer la tasa interna")
        return _respuesta(
            None, FUENTE_INTERNA, None, "No se pudo leer la tasa interna."
        )
    return _respuesta(valor, FUENTE_INTERNA, None, None)


def _convertir_a_usd(
    monto_bs: Any,
    tasas: dict[str, Any],
) -> dict[str, float | None]:
    """Divide un monto en Bs entre cada tasa.

    Devuelve ``None`` cuando la tasa no está disponible o no es utilizable;
    así el monto no se inventa con una tasa que no existe.
    """

    def convertir(registro: dict[str, Any] | None) -> float | None:
        valor_tasa = registro.get("valor") if registro else None
        if (
            isinstance(valor_tasa, bool)
            or not isinstance(valor_tasa, (int, float))
            or not valor_tasa > 0
        ):
            return None
        try:
            monto = float(monto_bs)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(monto):
            return None
        return round(monto / float(valor_tasa), 2)

    return {
        "interna": convertir(tasas.get("interna")),
        "bcv": convertir(tasas.get("bcv")),
    }


def totales_en_usd(
    total_bs: Any,
    tasas: dict[str, Any],
) -> dict[str, float | None]:
    """Convierte el total neto en Bs con cada tasa."""
    return _convertir_a_usd(total_bs, tasas)


def promedios_en_usd(
    promedio_bs: Any,
    tasas: dict[str, Any],
) -> dict[str, float | None]:
    """Convierte el promedio neto por venta en Bs con cada tasa."""
    return _convertir_a_usd(promedio_bs, tasas)


def convertir_totales_diarios_a_usd_bcv(
    totales_por_dia: list[dict[str, Any]],
    ventas_validas: int,
) -> tuple[float | None, float | None, list[date]]:
    """Convierte cada total diario con la tasa BCV publicada para esa fecha."""
    total_usd = Decimal(0)
    fechas_sin_tasa: list[date] = []

    for fila in totales_por_dia:
        fecha = fila["fecha"]
        total_bs = Decimal(str(fila["total_neto"]))
        if total_bs == 0:
            continue

        tasa_bcv = _tasa_bcv_aplicable(fecha)
        valor_tasa = tasa_bcv.get("valor")
        if (
            isinstance(valor_tasa, bool)
            or not isinstance(valor_tasa, (int, float))
            or not math.isfinite(float(valor_tasa))
            or valor_tasa <= 0
        ):
            fechas_sin_tasa.append(fecha)
            continue

        try:
            total_usd += total_bs / Decimal(str(valor_tasa))
        except (InvalidOperation, ZeroDivisionError):
            fechas_sin_tasa.append(fecha)

    if fechas_sin_tasa:
        return None, None, fechas_sin_tasa
    total_redondeado = round(float(total_usd), 2)
    promedio = (
        round(float(total_usd / Decimal(ventas_validas)), 2)
        if ventas_validas > 0
        else 0.0
    )
    return total_redondeado, promedio, []


def obtener_tasas(
    desde: date | None = None,
    hasta: date | None = None,
) -> dict[str, Any]:
    """Tasas BCV (API) e interna (base de datos) del módulo de estadísticas.

    ``bcv`` es la tasa de referencia de ``hasta``. Los totales de un rango
    se convierten por separado con la tasa aplicable a cada día.
    """
    fecha_objetivo = hasta if hasta is not None else desde
    bcv = _tasa_bcv_aplicable(fecha_objetivo) if fecha_objetivo else _tasa_bcv()
    return {"bcv": bcv, "interna": _tasa_interna()}
