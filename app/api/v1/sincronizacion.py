"""Endpoints de estado, ejecucion manual y cancelacion de la sincronizacion DBISAM -> PostgreSQL."""

from __future__ import annotations

import logging
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.api.deps import requiere_admin, usuario_actual
from app.api.v1.auth import _confirmar_identidad
from app.config import get_settings
from app.core.logging import registrar_evento
from app.db.session import consultar_todos, consultar_uno
from app.schemas.usuario_schema import ConfirmacionPasswordRequest
from app.services.dbisam_sync_supervision import (
    cancelar_ejecucion_actual,
    interrumpir_por_pid,
)

logger = logging.getLogger("ferreteria.sincronizacion.api")
router = APIRouter(prefix="/sincronizacion/dbisam", tags=["Sincronizacion DBISAM"])
RAIZ_PROYECTO = Path(__file__).resolve().parents[3]


def _leer_salida_sincronizacion(salida) -> None:
    for linea in salida:
        linea = linea.rstrip()
        if linea:
            logger.info("Proceso de sincronizacion DBISAM: %s", linea[:1000])


def _registrar_salida_sincronizacion(
    proceso: subprocess.Popen, timeout_segundos: int
) -> None:
    # La lectura de stdout va en otro hilo: si el ETL se bloquea en E/S de A2
    # sin escribir nada, `wait(timeout=...)` debe poder interrumpirlo igualmente.
    if proceso.stdout is not None:
        threading.Thread(
            target=_leer_salida_sincronizacion,
            args=(proceso.stdout,),
            name="dbisam-sync-stdout",
            daemon=True,
        ).start()

    try:
        codigo = proceso.wait(timeout=max(1, timeout_segundos))
    except subprocess.TimeoutExpired:
        mensaje = (
            f"Sincronización interrumpida por tiempo excedido ({timeout_segundos} s)."
        )
        logger.error("%s Se detiene el subproceso %s.", mensaje, proceso.pid)
        proceso.kill()
        proceso.wait()
        interrumpir_por_pid(proceso.pid, "error", mensaje)
        return

    if codigo != 0:
        logger.error(
            "El proceso de sincronizacion DBISAM termino con codigo %s.",
            codigo,
        )


def _comprobar_fuente_con_timeout(
    timeout_segundos: int, ruta_datos: Path | None = None
) -> tuple[bool, str]:
    """Comprueba la fuente en un subproceso con timeout duro.

    Si la unidad de red de A2 esta colgada, ``is_dir`` o ``read`` pueden
    bloquearse sin limite en el proceso de la API; un subproceso con timeout
    permite fallar rapido sin dejar fila ``en_curso`` ni lock tomado.
    """
    try:
        comando = [
            sys.executable,
            "-m",
            "scripts.sincronizar_dbisam",
            "--comprobar-fuente",
        ]
        if ruta_datos is not None:
            comando.extend(["--ruta-datos", str(ruta_datos)])
        resultado = subprocess.run(
            comando,
            cwd=str(RAIZ_PROYECTO),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_segundos,
        )
    except subprocess.TimeoutExpired:
        return False, (
            "La fuente DBISAM no respondió a tiempo. Verifica la conexión con A2 "
            "o apunta la sincronización a una copia local estable."
        )
    except OSError as exc:
        return False, f"No se pudo comprobar la fuente DBISAM: {exc}"
    if resultado.returncode != 0:
        detalle = (resultado.stdout or resultado.stderr or "").strip()
        return False, detalle or "La fuente DBISAM no está disponible en el servidor."
    return True, "Fuente DBISAM disponible."


@router.get("/ultima", summary="Consultar la ultima sincronizacion completada")
def ultima_sincronizacion(
    _: dict[str, Any] = Depends(usuario_actual),
) -> dict[str, Any]:
    fila = consultar_uno(
        """
        SELECT fin, resultado
          FROM dbisam_sync_ejecucion
         WHERE resultado IN ('ok', 'parcial')
           AND fin IS NOT NULL
         ORDER BY fin DESC
         LIMIT 1
        """,
        rag=True,
    )
    return {
        "ultima_sincronizacion": fila["fin"].isoformat() if fila else None,
        "resultado": fila["resultado"] if fila else None,
    }


@router.get("/estado", summary="Consultar estado de la sincronizacion DBISAM")
def estado_sincronizacion(
    _: dict[str, Any] = Depends(requiere_admin),
) -> dict[str, Any]:
    config = get_settings()
    en_curso_fila = consultar_uno(
        """
        SELECT id_ejecucion, modo, inicio, pid, backend_pid
          FROM dbisam_sync_ejecucion
         WHERE resultado = 'en_curso'
         ORDER BY inicio DESC
         LIMIT 1
        """,
        rag=True,
    )
    conjuntos = consultar_todos(
        """
        SELECT tabla, marca_agua, ultima_carga, ultima_reconciliacion,
               ultimo_modo, ultimo_resultado, filas_leidas, filas_escritas,
               filas_incidencia, duracion_ms, mensaje
          FROM dbisam_sync_estado
         ORDER BY tabla
        """,
        rag=True,
    )
    incidencias = consultar_todos(
        """
        SELECT id_incidencia, id_ejecucion, tabla, clave, motivo, detectada_en
          FROM dbisam_sync_incidencia
         ORDER BY detectada_en DESC
         LIMIT 20
        """,
        rag=True,
    )
    ultima_ejecucion = consultar_uno(
        """
        SELECT id_ejecucion, modo, inicio, fin, filas_leidas,
               filas_escritas, filas_incidencia, resultado, duracion_ms, mensaje
          FROM dbisam_sync_ejecucion
         ORDER BY inicio DESC
         LIMIT 1
        """,
        rag=True,
    )
    return {
        "habilitado": config.dbisam_sync_habilitado,
        "intervalo_minutos": config.dbisam_sync_intervalo_minutos,
        "timeout_segundos": getattr(config, "dbisam_sync_timeout_segundos", 1800),
        "fuente_ventas": config.fuente_ventas,
        "fuente_catalogo": config.fuente_catalogo,
        "en_curso": en_curso_fila is not None,
        "puede_cancelar": en_curso_fila is not None,
        "ejecucion_en_curso": (
            {
                "id_ejecucion": en_curso_fila["id_ejecucion"],
                "modo": en_curso_fila["modo"],
                "inicio": en_curso_fila["inicio"].isoformat(),
                "pid": en_curso_fila.get("pid"),
                "backend_pid": en_curso_fila.get("backend_pid"),
            }
            if en_curso_fila
            else None
        ),
        "conjuntos": [
            {
                "tabla": c["tabla"],
                "marca_agua": c["marca_agua"].isoformat() if c["marca_agua"] else None,
                "ultima_carga": c["ultima_carga"].isoformat() if c["ultima_carga"] else None,
                "ultima_reconciliacion": (
                    c["ultima_reconciliacion"].isoformat()
                    if c["ultima_reconciliacion"]
                    else None
                ),
                "ultimo_modo": c["ultimo_modo"],
                "ultimo_resultado": c["ultimo_resultado"],
                "filas_leidas": c["filas_leidas"],
                "filas_escritas": c["filas_escritas"],
                "filas_incidencia": c["filas_incidencia"],
                "duracion_ms": c["duracion_ms"],
                "mensaje": c["mensaje"],
            }
            for c in conjuntos
        ],
        "incidencias_recientes": [
            {
                "id_incidencia": i["id_incidencia"],
                "id_ejecucion": i["id_ejecucion"],
                "tabla": i["tabla"],
                "clave": i["clave"],
                "motivo": i["motivo"],
                "detectada_en": i["detectada_en"].isoformat() if i["detectada_en"] else None,
            }
            for i in incidencias
        ],
        "ultima_ejecucion": (
            {
                "id_ejecucion": ultima_ejecucion["id_ejecucion"],
                "modo": ultima_ejecucion["modo"],
                "inicio": ultima_ejecucion["inicio"].isoformat(),
                "fin": ultima_ejecucion["fin"].isoformat() if ultima_ejecucion["fin"] else None,
                "filas_leidas": ultima_ejecucion["filas_leidas"],
                "filas_escritas": ultima_ejecucion["filas_escritas"],
                "filas_incidencia": ultima_ejecucion["filas_incidencia"],
                "resultado": ultima_ejecucion["resultado"],
                "duracion_ms": ultima_ejecucion["duracion_ms"],
                "mensaje": ultima_ejecucion["mensaje"],
            }
            if ultima_ejecucion
            else None
        ),
    }


@router.post(
    "",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Iniciar sincronizacion DBISAM -> PostgreSQL en segundo plano",
)
def iniciar_sincronizacion(
    request: Request,
    datos: ConfirmacionPasswordRequest | None = None,
    usuario: dict[str, Any] = Depends(requiere_admin),
) -> dict[str, Any]:
    _confirmar_identidad(
        request,
        usuario,
        datos.password_confirmacion if datos else None,
        obligatorio=True,
        accion="sincronizacion_dbisam",
    )
    en_curso = consultar_uno(
        """
        SELECT id_ejecucion
          FROM dbisam_sync_ejecucion
         WHERE resultado = 'en_curso'
         LIMIT 1
        """,
        rag=True,
    )
    if en_curso is not None:
        registrar_evento(
            request,
            "sincronizacion DBISAM rechazada: ya hay una ejecucion en curso",
            id_usuario=usuario.get("id"),
            detalle={"ejecucion_id": en_curso["id_ejecucion"]},
        )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ya hay una sincronización en curso.",
        )

    config = get_settings()
    preflight_segundos = getattr(config, "dbisam_sync_preflight_segundos", 10)
    disponible, detalle = _comprobar_fuente_con_timeout(
        preflight_segundos, getattr(config, "dbisam_data_path", None)
    )
    if not disponible:
        registrar_evento(
            request,
            "sincronizacion DBISAM rechazada: ruta de datos no disponible",
            id_usuario=usuario.get("id"),
            detalle={"detalle": detalle[:500]},
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=detalle,
        )

    timeout_segundos = getattr(config, "dbisam_sync_timeout_segundos", 1800)
    try:
        proceso = subprocess.Popen(
            [sys.executable, "-m", "scripts.sincronizar_dbisam", "--modo", "auto"],
            cwd=str(RAIZ_PROYECTO),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except OSError as exc:
        logger.exception("No se pudo lanzar el proceso de sincronizacion DBISAM.")
        registrar_evento(
            request,
            "fallo al lanzar el proceso de sincronizacion DBISAM",
            id_usuario=usuario.get("id"),
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="No se pudo iniciar la sincronización. Revisa el log del servidor.",
        ) from exc

    threading.Thread(
        target=_registrar_salida_sincronizacion,
        args=(proceso, timeout_segundos),
        name="dbisam-sync-output",
        daemon=True,
    ).start()
    registrar_evento(
        request,
        "sincronizacion DBISAM iniciada",
        id_usuario=usuario.get("id"),
        detalle={"modo": "auto", "pid": proceso.pid},
    )
    return {
        "estado": "iniciada",
        "modo": "auto",
        "mensaje": "Sincronización iniciada en segundo plano.",
    }


@router.post(
    "/cancelar",
    summary="Cancelar la sincronizacion DBISAM en curso",
)
def cancelar_sincronizacion(
    request: Request,
    datos: ConfirmacionPasswordRequest | None = None,
    usuario: dict[str, Any] = Depends(requiere_admin),
) -> dict[str, Any]:
    _confirmar_identidad(
        request,
        usuario,
        datos.password_confirmacion if datos else None,
        obligatorio=True,
        accion="cancelar_sincronizacion_dbisam",
    )
    resultado = cancelar_ejecucion_actual()
    registrar_evento(
        request,
        "cancelacion de sincronizacion DBISAM solicitada",
        id_usuario=usuario.get("id"),
        detalle=resultado,
    )
    if not resultado["cancelada"]:
        return {
            "estado": "sin_ejecucion",
            "cancelada": False,
            "mensaje": "No había una sincronización en curso.",
        }
    return {
        "estado": "cancelada",
        "cancelada": True,
        "id_ejecucion": resultado["id_ejecucion"],
        "mensaje": "Sincronización cancelada.",
    }
