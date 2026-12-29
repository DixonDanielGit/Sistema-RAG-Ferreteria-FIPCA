"""Supervision, cancelacion y timeout de las ejecuciones del ETL DBISAM.

A2 se abre siempre en solo lectura. Cancelar o interrumpir una ejecucion
consiste en detener el subproceso del ETL (que puede estar bloqueado en E/S
de red) y cerrar su backend de PostgreSQL para liberar de inmediato el lock
advisory, antes de cerrar la fila ``en_curso``.
"""

from __future__ import annotations

import logging
import os
import signal
import time
from typing import Any

from app.db.session import consultar_todos, consultar_uno, ejecutar

logger = logging.getLogger("ferreteria.sincronizacion.supervision")

SQL_EJECUCION_EN_CURSO = """
    SELECT id_ejecucion, modo, inicio, pid, backend_pid
      FROM dbisam_sync_ejecucion
     WHERE resultado = 'en_curso'
     ORDER BY inicio DESC
     LIMIT 1
"""

RESULTADOS_INTERRUPCION = frozenset({"error", "cancelada"})


def obtener_ejecucion_en_curso() -> dict[str, Any] | None:
    """Devuelve la ejecución activa registrada en PostgreSQL."""
    return consultar_uno(SQL_EJECUCION_EN_CURSO, rag=True)


def _proceso_vivo(pid: int | None) -> bool:
    if not pid or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _terminar_proceso(pid: int | None, espera_segundos: float = 2.0) -> None:
    if not pid or pid <= 0 or not _proceso_vivo(pid):
        return
    senales = [signal.SIGTERM]
    sigkill = getattr(signal, "SIGKILL", None)
    if sigkill is not None and sigkill != signal.SIGTERM:
        senales.append(sigkill)
    for senal in senales:
        try:
            os.kill(pid, senal)
        except (ProcessLookupError, PermissionError, OSError) as exc:
            logger.warning("No se pudo enviar la señal %s al PID %s: %s", senal, pid, exc)
            return
        limite = time.monotonic() + espera_segundos
        while _proceso_vivo(pid) and time.monotonic() < limite:
            time.sleep(0.1)
        if not _proceso_vivo(pid):
            return


def _terminar_backend(backend_pid: int | None) -> None:
    if not backend_pid or backend_pid <= 0:
        return
    try:
        ejecutar("SELECT pg_terminate_backend(%s)", (backend_pid,), rag=True)
    except Exception:
        logger.exception(
            "No se pudo cerrar el backend PostgreSQL %s; el lock advisory podria persistir",
            backend_pid,
        )


def finalizar_ejecucion(
    ejecucion: dict[str, Any],
    resultado: str,
    mensaje: str,
) -> bool:
    """Detiene el proceso y cierra la fila ``en_curso`` de una ejecución.

    Devuelve True si la fila seguia activa y se cerro con ``resultado``.
    """
    if resultado not in RESULTADOS_INTERRUPCION:
        raise ValueError(f"Resultado de interrupcion invalido: {resultado}")

    id_ejecucion = int(ejecucion["id_ejecucion"])
    _terminar_proceso(ejecucion.get("pid"))
    _terminar_backend(ejecucion.get("backend_pid"))
    fila = ejecutar(
        """
        UPDATE dbisam_sync_ejecucion
           SET resultado = %s,
               fin = CURRENT_TIMESTAMP,
               mensaje = %s
         WHERE id_ejecucion = %s
           AND resultado = 'en_curso'
        RETURNING id_ejecucion
        """,
        (resultado, mensaje, id_ejecucion),
        rag=True,
    )
    if fila is None:
        logger.info(
            "La ejecucion %s ya habia terminado antes de interrumpirla.",
            id_ejecucion,
        )
        return False
    logger.warning(
        "Ejecucion DBISAM %s interrumpida: resultado=%s mensaje=%s",
        id_ejecucion,
        resultado,
        mensaje,
    )
    return True


def cancelar_ejecucion_actual() -> dict[str, Any]:
    """Cancela la ejecución activa, si existe, a petición del usuario."""
    ejecucion = obtener_ejecucion_en_curso()
    if ejecucion is None:
        return {"cancelada": False, "id_ejecucion": None}
    cancelada = finalizar_ejecucion(
        ejecucion, "cancelada", "Sincronización cancelada por el usuario."
    )
    return {"cancelada": cancelada, "id_ejecucion": int(ejecucion["id_ejecucion"])}


def interrumpir_por_pid(pid: int, resultado: str, mensaje: str) -> bool:
    """Interrumpe únicamente la ejecución activa que pertenece a ``pid``."""
    ejecucion = obtener_ejecucion_en_curso()
    if ejecucion is None or ejecucion.get("pid") != pid:
        return False
    return finalizar_ejecucion(ejecucion, resultado, mensaje)


def interrumpir_ejecuciones_vencidas(timeout_segundos: int) -> int:
    """Cierra por timeout las ejecuciones activas que superen el límite."""
    vencidas = consultar_todos(
        """
        SELECT id_ejecucion, modo, inicio, pid, backend_pid
          FROM dbisam_sync_ejecucion
         WHERE resultado = 'en_curso'
           AND inicio < CURRENT_TIMESTAMP - (%s * INTERVAL '1 second')
         ORDER BY inicio
        """,
        (int(timeout_segundos),),
        rag=True,
    )
    mensaje = f"Sincronización interrumpida por tiempo excedido ({timeout_segundos} s)."
    return sum(1 for fila in vencidas if finalizar_ejecucion(fila, "error", mensaje))
