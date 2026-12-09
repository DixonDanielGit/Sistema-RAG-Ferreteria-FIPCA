"""Cálculo y ciclo periódico de sugerencias de reposición, solo lectura."""

from __future__ import annotations

import asyncio
import logging
import math
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from starlette.concurrency import run_in_threadpool

from app.config import get_settings
from app.models import alertas_reposicion as alertas_model
from app.models import notificaciones as notificaciones_model
from app.services import estadisticas_ventas
from app.services import dbisam_snapshot
from app.services.chat_dbisam import FuenteDBISAMNoDisponible
from app.services.dbisam_snapshot import leer_tabla_dbisam
from app.services.notificaciones_realtime import gestor_notificaciones

logger = logging.getLogger("ferreteria.alertas_reposicion")
RUTA_DBISAM = get_settings().dbisam_data_path
ZONA_HORARIA = ZoneInfo("America/Caracas")
_CANDADO_CICLO = asyncio.Lock()
_HORAS_FRECUENCIA = {
    "diaria_1": (time(9),),
    "diaria_2": (time(9), time(15)),
    "diaria_3": (time(9), time(13), time(17)),
}
MAX_PRODUCTOS_NOTIFICACION = 5


def rango_periodo(periodo: str, hoy: date) -> tuple[date, date]:
    if periodo == "diario":
        ayer = hoy - timedelta(days=1)
        return ayer, ayer
    if periodo == "semanal":
        hasta = hoy - timedelta(days=hoy.weekday() + 1)
        return hasta - timedelta(days=6), hasta
    if periodo == "mensual":
        primer_dia = hoy.replace(day=1)
        hasta = primer_dia - timedelta(days=1)
        return hasta.replace(day=1), hasta
    if periodo == "anual":
        return date(hoy.year - 1, 1, 1), date(hoy.year - 1, 12, 31)
    raise ValueError("El período de ventas configurado no es válido.")


def _leer_depositos() -> list[dict[str, Any]]:
    if not RUTA_DBISAM.is_dir():
        raise FuenteDBISAMNoDisponible(
            "No está montada la copia DBISAM para las alertas de reposición."
        )
    try:
        filas = leer_tabla_dbisam(
            RUTA_DBISAM / "Sdepositos.dat",
            ("FDP_CODIGO", "FDP_DESCRIPCION"),
        )
    except (OSError, ValueError) as exc:
        raise FuenteDBISAMNoDisponible(
            "No se pudo leer la tabla DBISAM de depósitos."
        ) from exc

    depositos: dict[int, str] = {}
    for fila in filas:
        codigo = fila["FDP_CODIGO"]
        descripcion = str(fila["FDP_DESCRIPCION"] or "").strip()
        if isinstance(codigo, bool) or not isinstance(codigo, int) or codigo < 0:
            raise FuenteDBISAMNoDisponible(
                "Sdepositos contiene un código de depósito inválido."
            )
        if codigo in depositos:
            raise FuenteDBISAMNoDisponible(
                "Sdepositos contiene códigos de depósito duplicados."
            )
        depositos[codigo] = descripcion or f"Depósito {codigo}"
    return [
        {"codigo": codigo, "descripcion": descripcion}
        for codigo, descripcion in sorted(depositos.items())
    ]


def listar_depositos() -> list[dict[str, Any]]:
    return _leer_depositos()


def _leer_stock(deposito_codigo: int) -> list[dict[str, Any]]:
    if not RUTA_DBISAM.is_dir():
        raise FuenteDBISAMNoDisponible(
            "No está montada la copia DBISAM para las alertas de reposición."
        )
    try:
        catalogo = leer_tabla_dbisam(
            RUTA_DBISAM / "Sinventario.dat",
            ("FI_CODIGO", "FI_DESCRIPCION"),
        )
        existencias = leer_tabla_dbisam(
            RUTA_DBISAM / "SinvDep.dat",
            ("FT_CODIGOPRODUCTO", "FT_CODIGODEPOSITO", "FT_EXISTENCIA"),
        )
    except (OSError, ValueError) as exc:
        raise FuenteDBISAMNoDisponible(
            "No se pudieron leer el catálogo y las existencias DBISAM."
        ) from exc

    nombres: dict[str, str] = {}
    for fila in catalogo:
        codigo = str(fila["FI_CODIGO"] or "").strip()
        if not codigo or codigo in nombres:
            raise FuenteDBISAMNoDisponible(
                "Sinventario contiene códigos de producto vacíos o duplicados."
            )
        nombres[codigo] = str(fila["FI_DESCRIPCION"] or "").strip() or codigo

    productos: dict[str, dict[str, Any]] = {}
    for fila in existencias:
        raw_deposito = fila["FT_CODIGODEPOSITO"]
        if isinstance(raw_deposito, bool) or not isinstance(raw_deposito, int):
            raise FuenteDBISAMNoDisponible(
                "SinvDep contiene un código de depósito inválido."
            )
        codigo_deposito = raw_deposito
        if codigo_deposito != deposito_codigo:
            continue
        codigo = str(fila["FT_CODIGOPRODUCTO"] or "").strip()
        existencia = fila["FT_EXISTENCIA"]
        if (
            not codigo
            or codigo not in nombres
            or codigo in productos
            or isinstance(existencia, bool)
            or not isinstance(existencia, (int, float))
            or not math.isfinite(float(existencia))
        ):
            raise FuenteDBISAMNoDisponible(
                "SinvDep contiene claves duplicadas, productos sin catálogo "
                "o cantidades inválidas en el depósito seleccionado."
            )
        productos[codigo] = {
            "codigo": codigo,
            "nombre": nombres[codigo],
            "stock": float(existencia),
        }
    if not productos:
        raise FuenteDBISAMNoDisponible(
            "El depósito seleccionado no tiene filas de existencia en SinvDep."
        )
    return list(productos.values())


@dbisam_snapshot.con_snapshot
def calcular_recomendaciones(
    configuracion: dict[str, Any],
    hoy: date | None = None,
) -> dict[str, Any]:
    deposito_codigo = configuracion.get("deposito_codigo")
    if deposito_codigo is None:
        raise ValueError("Configure el depósito antes de calcular alertas.")
    depositos = _leer_depositos()
    deposito = next(
        (item for item in depositos if item["codigo"] == int(deposito_codigo)),
        None,
    )
    if deposito is None:
        raise FuenteDBISAMNoDisponible(
            "El depósito configurado ya no existe en la copia DBISAM."
        )

    fecha_hoy = hoy or datetime.now(ZONA_HORARIA).date()
    desde, hasta = rango_periodo(str(configuracion["periodo_ventas"]), fecha_hoy)
    dias_periodo = (hasta - desde).days + 1
    ventas = estadisticas_ventas.obtener_estadisticas(
        desde, hasta, incluir_productos=True
    )
    unidades_por_codigo = {
        str(item["codigo"]): float(item["unidades_netas"])
        for item in ventas["productos"]
        if float(item["unidades_netas"]) > 0
    }

    dias_cobertura = int(configuracion["dias_cobertura"])
    existencias = _leer_stock(int(deposito_codigo))
    productos: list[dict[str, Any]] = []
    for producto in existencias:
        stock = producto["stock"]
        unidades = unidades_por_codigo.get(producto["codigo"], 0.0)
        promedio_diario = unidades / dias_periodo
        objetivo = promedio_diario * dias_cobertura
        urgente = stock < 0
        if not urgente and (promedio_diario <= 0 or stock >= objetivo):
            continue
        productos.append(
            {
                "codigo": producto["codigo"],
                "nombre": producto["nombre"],
                "existencia_actual": round(stock, 2),
                "unidades_vendidas": round(unidades, 2),
                "promedio_diario": round(promedio_diario, 4),
                "objetivo_cobertura": round(objetivo, 2),
                "cantidad_sugerida": round(max(0.0, objetivo - stock), 2),
                "urgente": urgente,
            }
        )
    productos.sort(
        key=lambda item: (
            not item["urgente"],
            item["existencia_actual"] - item["objetivo_cobertura"],
            item["nombre"].casefold(),
            item["codigo"],
        )
    )
    return {
        "desde": desde,
        "hasta": hasta,
        "periodo": configuracion["periodo_ventas"],
        "dias_periodo": dias_periodo,
        "dias_cobertura": dias_cobertura,
        "deposito": deposito,
        "productos": productos,
        "codigos_evaluados": {str(item["codigo"]) for item in existencias},
    }


def _slot_programado(
    frecuencia: str, ahora: datetime | None = None
) -> str | None:
    momento = ahora or datetime.now(ZONA_HORARIA)
    local = (
        momento.replace(tzinfo=ZONA_HORARIA)
        if momento.tzinfo is None
        else momento.astimezone(ZONA_HORARIA)
    )
    if frecuencia in _HORAS_FRECUENCIA:
        horas_vencidas = [
            hora
            for hora in _HORAS_FRECUENCIA[frecuencia]
            if (local.hour, local.minute) >= (hora.hour, hora.minute)
        ]
        if horas_vencidas:
            hora_programada = horas_vencidas[-1]
            return (
                f"{frecuencia}:{local.date().isoformat()}:"
                f"{hora_programada.strftime('%H:%M')}"
            )
    if frecuencia in {"semanal", "mensual"} and (local.hour, local.minute) >= (
        9,
        0,
    ):
        if frecuencia == "semanal":
            fecha_slot = local.date() - timedelta(days=local.weekday())
        else:
            fecha_slot = local.date().replace(day=1)
        return f"{frecuencia}:{fecha_slot.isoformat()}:09:00"
    return None


def _ordenar_productos_prioritarios(
    productos: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    return sorted(
        productos,
        key=lambda producto: (
            -float(producto["unidades_vendidas"]),
            not producto["urgente"],
            str(producto["nombre"]).casefold(),
            str(producto["codigo"]),
        ),
    )


def _seleccionar_productos_prioritarios(
    productos: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    return _ordenar_productos_prioritarios(productos)[:MAX_PRODUCTOS_NOTIFICACION]


def productos_para_exportar(
    detalle: dict[str, Any],
) -> list[dict[str, Any]]:
    productos = detalle.get("productos_exportacion")
    if isinstance(productos, list):
        return productos

    deposito = detalle.get("deposito")
    if not isinstance(deposito, dict):
        raise ValueError("La notificación no contiene datos del depósito.")
    deposito_codigo = deposito.get("codigo")
    dias_cobertura = detalle.get("dias_cobertura")
    periodo = detalle.get("periodo")
    try:
        desde = date.fromisoformat(detalle["desde"])
        hasta = date.fromisoformat(detalle["hasta"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(
            "La notificación no contiene un período válido para exportar."
        ) from exc
    if (
        isinstance(deposito_codigo, bool)
        or not isinstance(deposito_codigo, int)
        or deposito_codigo < 0
        or isinstance(dias_cobertura, bool)
        or not isinstance(dias_cobertura, int)
        or not isinstance(periodo, str)
    ):
        raise ValueError(
            "La notificación no contiene parámetros válidos para exportar."
        )

    calculo = calcular_recomendaciones(
        {
            "periodo_ventas": periodo,
            "dias_cobertura": dias_cobertura,
            "deposito_codigo": deposito_codigo,
        },
        hoy=hasta + timedelta(days=1),
    )
    if calculo["desde"] != desde or calculo["hasta"] != hasta:
        raise ValueError(
            "No se pudo reconstruir el período original de esta notificación."
        )
    return _ordenar_productos_prioritarios(calculo["productos"])


def procesar_slot(slot: str, hoy: date | None = None) -> int:
    configuracion = alertas_model.obtener_configuracion()
    if (
        not configuracion["habilitada"]
        or configuracion["deposito_codigo"] is None
        or configuracion["ultimo_slot_ejecutado"] == slot
    ):
        return 0

    calculo = calcular_recomendaciones(configuracion, hoy=hoy)
    depositos_codigo = int(configuracion["deposito_codigo"])
    recomendaciones = _seleccionar_productos_prioritarios(
        alertas_model.preparar_estado(
            depositos_codigo,
            calculo["productos"],
            slot,
            calculo["codigos_evaluados"],
        )
    )
    destinatarios = notificaciones_model.ids_admins_activos()
    notificaciones: list[dict[str, Any]] = []
    if recomendaciones and destinatarios:
        sustantivo = "producto" if len(recomendaciones) == 1 else "productos"
        titulo = f"Sugerencias de reposición · {len(recomendaciones)} {sustantivo}"
        resumen = (
            f"{len(recomendaciones)} productos requieren revisión en "
            f"{calculo['deposito']['descripcion']}."
        )
        detalle = {
            "desde": calculo["desde"].isoformat(),
            "hasta": calculo["hasta"].isoformat(),
            "periodo": calculo["periodo"],
            "dias_cobertura": calculo["dias_cobertura"],
            "deposito": calculo["deposito"],
            "productos": recomendaciones,
            "productos_exportacion": _ordenar_productos_prioritarios(
                calculo["productos"]
            ),
        }
        notificaciones = alertas_model.crear_para_destinatarios(
            destinatarios,
            slot=slot,
            titulo=titulo,
            resumen=resumen,
            detalle=detalle,
        )
        if notificaciones:
            alertas_model.marcar_productos_notificados(
                depositos_codigo, recomendaciones, slot
            )
            for notificacion in notificaciones:
                gestor_notificaciones.publicar(
                    int(notificacion["id_destinatario"]),
                    int(notificacion["id_notificacion"]),
                    evento="alerta_reposicion_nueva",
                )
    alertas_model.marcar_slot_ejecutado(slot)
    return len(notificaciones)


async def ejecutar_periodicamente() -> None:
    """Revisa el calendario sin bloquear el servidor web."""
    while True:
        try:
            async with _CANDADO_CICLO:
                configuracion = await run_in_threadpool(
                    alertas_model.obtener_configuracion
                )
                if configuracion["habilitada"]:
                    slot = _slot_programado(str(configuracion["frecuencia"]))
                    if slot:
                        await run_in_threadpool(procesar_slot, slot)
        except Exception:
            logger.exception("Falló la evaluación periódica de reposición.")
            await asyncio.sleep(300)
        await asyncio.sleep(30)
