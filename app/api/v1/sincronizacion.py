"""Endpoints de estado y ejecucion manual de la sincronizacion DBISAM -> PostgreSQL."""

from __future__ import annotations

import logging
import subprocess
import sys
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.api.deps import requiere_admin
from app.config import get_settings
from app.core.logging import registrar_evento
from app.db.session import consultar_todos, consultar_uno

logger = logging.getLogger("ferreteria.sincronizacion.api")
router = APIRouter(prefix="/sincronizacion/dbisam", tags=["Sincronizacion DBISAM"])
RAIZ_PROYECTO = Path(__file__).resolve().parents[3]


@router.get("/estado", summary="Consultar estado de la sincronizacion DBISAM")
def estado_sincronizacion(
    _: dict[str, Any] = Depends(requiere_admin),
) -> dict[str, Any]:
    config = get_settings()
    en_curso_fila = consultar_uno(
        """
        SELECT id_ejecucion, modo, inicio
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
    return {
        "habilitado": config.dbisam_sync_habilitado,
        "intervalo_minutos": config.dbisam_sync_intervalo_minutos,
        "fuente_ventas": config.fuente_ventas,
        "fuente_catalogo": config.fuente_catalogo,
        "en_curso": en_curso_fila is not None,
        "ejecucion_en_curso": (
            {
                "id_ejecucion": en_curso_fila["id_ejecucion"],
                "modo": en_curso_fila["modo"],
                "inicio": en_curso_fila["inicio"].isoformat(),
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
    }


@router.post(
    "",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Iniciar sincronizacion DBISAM -> PostgreSQL en segundo plano",
)
def iniciar_sincronizacion(
    request: Request,
    usuario: dict[str, Any] = Depends(requiere_admin),
) -> dict[str, Any]:
    en_curso = consultar_uno(
        """
        SELECT id_ejecucion
          FROM dbisam_sync_ejecucion
         WHERE resultado = 'en_curso'
           AND inicio >= CURRENT_TIMESTAMP - INTERVAL '1 hour'
         LIMIT 1
        """,
        rag=True,
    )
    if en_curso is not None:
        registrar_evento(
            "SINCRONIZACION_DBISAM_CONFLICTO",
            usuario=usuario.get("usuario"),
            id_usuario=usuario.get("id_usuario"),
            ip=request.client.host if request.client else None,
            resultado="conflicto",
            detalle={"ejecucion_id": en_curso["id_ejecucion"]},
        )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ya hay una sincronización en curso.",
        )

    subprocess.Popen(
        [sys.executable, "-m", "scripts.sincronizar_dbisam", "--modo", "auto"],
        cwd=str(RAIZ_PROYECTO),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    registrar_evento(
        "SINCRONIZACION_DBISAM_INICIADA",
        usuario=usuario.get("usuario"),
        id_usuario=usuario.get("id_usuario"),
        ip=request.client.host if request.client else None,
        resultado="iniciada",
        detalle={"modo": "auto"},
    )
    return {
        "estado": "iniciada",
        "modo": "auto",
        "mensaje": "Sincronización iniciada en segundo plano.",
    }
