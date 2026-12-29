"""Punto de entrada de la API (FastAPI).

Arranque en desarrollo:

    uvicorn app.main:app --reload

Documentacion interactiva: http://localhost:8000/docs
"""

from __future__ import annotations

import asyncio
import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.api.api_router import api_router
from app.api.deps import usuario_de_cookie
from app.api.v1 import web
from app.config import get_settings
from app.core.logging import AuditoriaMiddleware, configurar_logging
from app.db.session import BaseDeDatosNoDisponible, cerrar_pools, consultar_todos, consultar_uno, ejecutar
from app.models import inventario as inventario_model
from app.services import etl_service
from app.services import alertas_reposicion
from app.services.dbisam_sync_supervision import (
    interrumpir_ejecuciones_vencidas,
    interrumpir_por_pid,
)

logger = logging.getLogger("ferreteria")

DIRECTORIO_ESTATICOS = Path(__file__).resolve().parent / "static"

ETIQUETAS_VALIDACION = {
    "identificador": "Usuario",
    "password": "Contrasena",
    "cedula": "Cedula",
    "nombre": "Nombre",
    "apellido": "Apellido",
    "usuario": "Usuario",
    "rol": "Rol",
    "token": "Token",
    "pregunta": "Pregunta",
    "ids_archivos": "Catalogos seleccionados",
}


def _limpiar_previsualizaciones_vencidas(config) -> None:
    """Limpia archivos de previsualizacion que expiraron mientras el
    servidor no estaba corriendo.

    Se ejecuta al arrancar la aplicacion. Marca como ``rechazado`` los
    registros en estado ``pendiente`` con mas de ``PREVIEW_EXPIRACION_MINUTOS``
    de antiguedad y borra sus archivos del disco.
    """
    try:
        expirados = consultar_todos(
            """
            SELECT id_archivo, token_confirmacion
              FROM archivos_subidos
             WHERE estado = 'pendiente'
               AND token_confirmacion IS NOT NULL
               AND fecha_de_subida < CURRENT_TIMESTAMP - INTERVAL '1 minute' * %s
            """,
            (config.preview_expiracion_minutos,),
            rag=True,
        )
    except Exception:
        logger.warning("No se pudo consultar previsualizaciones vencidas", exc_info=True)
        return

    if not expirados:
        logger.info("No hay previsualizaciones vencidas que limpiar")
        return

    directorio = config.uploads_dir.resolve()
    limpiados = 0
    for registro in expirados:
        token = registro.get("token_confirmacion")
        if not token:
            continue
        try:
            ejecutar(
                """
                UPDATE archivos_subidos
                   SET estado = 'rechazado',
                       terminado_en = CURRENT_TIMESTAMP
                 WHERE id_archivo = %s
                   AND estado = 'pendiente'
                """,
                (registro["id_archivo"],),
                rag=True,
            )
            for nombre_archivo in [f"{token}.productos.json"]:
                ruta = directorio / nombre_archivo
                ruta.unlink(missing_ok=True)
            limpiados += 1
        except Exception:
            logger.warning("Error al limpiar preview token=%s", token, exc_info=True)

    if limpiados:
        logger.info("Previsualizaciones vencidas limpiadas: %d", limpiados)


async def _ejecutar_sync_periodicamente(intervalo_minutos: int, timeout_segundos: int) -> None:
    """Ejecuta el ETL DBISAM -> PostgreSQL en un subproceso cada N minutos."""
    raiz = Path(__file__).resolve().parent.parent
    while True:
        await asyncio.sleep(max(1, intervalo_minutos) * 60)
        proc = None
        try:
            proc = await asyncio.create_subprocess_exec(
                sys.executable,
                "-m",
                "scripts.sincronizar_dbisam",
                "--modo",
                "auto",
                cwd=str(raiz),
            )
            await asyncio.wait_for(proc.wait(), timeout=timeout_segundos)
            if proc.returncode != 0:
                logger.warning("Sincronizacion DBISAM periodica termino con codigo %d", proc.returncode)
        except asyncio.CancelledError:
            raise
        except TimeoutError:
            logger.error(
                "Sincronizacion DBISAM periodica excedio %s s; interrumpiendo PID %s",
                timeout_segundos,
                proc.pid if proc is not None else None,
            )
            if proc is not None:
                proc.kill()
                await proc.wait()
                await asyncio.to_thread(
                    interrumpir_por_pid,
                    proc.pid,
                    "error",
                    f"Sincronización interrumpida por tiempo excedido ({timeout_segundos} s).",
                )
        except Exception:
            logger.exception("Error ejecutando la sincronizacion DBISAM periodica")


async def _vigilar_sincronizaciones_vencidas(timeout_segundos: int) -> None:
    """Cierra ejecuciones colgadas (manuales o periodicas) y libera el lock."""
    while True:
        await asyncio.sleep(30)
        try:
            interrumpidas = await asyncio.to_thread(
                interrumpir_ejecuciones_vencidas, timeout_segundos
            )
            if interrumpidas:
                logger.error(
                    "Se interrumpieron %s sincronizaciones DBISAM por timeout (%s s)",
                    interrumpidas,
                    timeout_segundos,
                )
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Error al vigilar ejecuciones DBISAM vencidas")


@asynccontextmanager
async def ciclo_de_vida(_: FastAPI):
    config = get_settings()
    logger.info("%s v%s iniciando en entorno '%s'", config.nombre, config.version, config.entorno)
    logger.info(
        "Limites ETL: filas=%s paginas_pdf=%s paginas_docx=%s",
        etl_service.MAX_FILAS_ARCHIVO,
        etl_service.MAX_PAGINAS_PDF,
        etl_service.MAX_PAGINAS_DOCX,
    )
    _limpiar_previsualizaciones_vencidas(config)
    tarea_alertas = asyncio.create_task(
        alertas_reposicion.ejecutar_periodicamente()
    )
    timeout_sync = getattr(config, "dbisam_sync_timeout_segundos", 1800)
    tarea_sync = (
        asyncio.create_task(
            _ejecutar_sync_periodicamente(config.dbisam_sync_intervalo_minutos, timeout_sync)
        )
        if config.dbisam_sync_habilitado
        else None
    )
    tarea_vigilancia_sync = asyncio.create_task(
        _vigilar_sincronizaciones_vencidas(timeout_sync)
    )
    try:
        yield
    finally:
        tarea_alertas.cancel()
        tarea_vigilancia_sync.cancel()
        tareas = [tarea_alertas, tarea_vigilancia_sync]
        if tarea_sync is not None:
            tarea_sync.cancel()
            tareas.append(tarea_sync)
        await asyncio.gather(*tareas, return_exceptions=True)
        cerrar_pools()
        logger.info("Conexiones cerradas; aplicacion detenida")


def crear_aplicacion() -> FastAPI:
    """Fabrica de la aplicacion (permite instanciarla en pruebas)."""
    config = get_settings()
    config.validar()
    configurar_logging()

    aplicacion = FastAPI(
        title=config.nombre,
        description=(
            f"API de {config.empresa}. Gestion de inventario, "
            "autenticacion por roles y auditoria."
        ),
        version=config.version,
        lifespan=ciclo_de_vida,
    )

    # El ultimo middleware agregado es el mas externo: la auditoria ve la
    # peticion ya validada por CORS.
    aplicacion.add_middleware(AuditoriaMiddleware)

    if config.cors_origenes:
        aplicacion.add_middleware(
            CORSMiddleware,
            allow_origins=list(config.cors_origenes),
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type"],
        )

    aplicacion.include_router(api_router)
    aplicacion.include_router(web.router)

    if DIRECTORIO_ESTATICOS.is_dir():
        # El navegador cachea los estaticos con expiracion heuristica cuando la
        # respuesta no trae Cache-Control: quedaban desatualizados tras
        # reconstruir el contenedor y el usuario seguia viendo JS viejo. Con
        # no-cache siempre revendica (ETag) y solo baja cuando cambio.
        class EstaticosRevalidables(StaticFiles):
            def file_response(self, *args, **kwargs):  # type: ignore[override]
                respuesta = super().file_response(*args, **kwargs)
                respuesta.headers["Cache-Control"] = "no-cache"
                return respuesta

        aplicacion.mount(
            "/static",
            EstaticosRevalidables(directory=str(DIRECTORIO_ESTATICOS)),
            name="static",
        )

    @aplicacion.exception_handler(BaseDeDatosNoDisponible)
    async def sin_base_de_datos(_: Request, exc: BaseDeDatosNoDisponible) -> JSONResponse:
        logger.error("Base de datos no disponible: %s", exc)
        return JSONResponse(
            status_code=503,
            content={"detail": "Servicio temporalmente no disponible. Intente mas tarde."},
        )

    @aplicacion.exception_handler(RequestValidationError)
    async def solicitud_invalida(_: Request, exc: RequestValidationError) -> JSONResponse:
        """Devuelve errores de validacion legibles y consistentes para la interfaz."""
        errores = []
        for error in exc.errors():
            ubicacion = [str(parte) for parte in error.get("loc", ()) if parte not in ("body", "query", "path")]
            campo = ".".join(ubicacion) or "solicitud"
            etiqueta = ETIQUETAS_VALIDACION.get(campo, campo.replace("_", " ").capitalize())
            contexto = error.get("ctx") or {}
            tipo = error.get("type")
            causa = contexto.get("error")

            if isinstance(causa, ValueError):
                mensaje = str(causa)
            elif tipo == "missing":
                mensaje = "Este dato es obligatorio."
            elif tipo == "string_too_short":
                mensaje = f"Debe tener al menos {contexto.get('min_length', 'el minimo requerido')} caracteres."
            elif tipo == "string_too_long":
                mensaje = f"No puede superar {contexto.get('max_length', 'el maximo permitido')} caracteres."
            elif tipo == "extra_forbidden":
                mensaje = "Este dato no esta permitido."
            elif tipo == "json_invalid":
                mensaje = "Revise el formato de los datos enviados e intente de nuevo."
            elif tipo in ("int_parsing", "int_type"):
                mensaje = "Indique un numero entero valido."
            elif tipo in ("greater_than_equal", "greater_than"):
                limite = contexto.get("ge", contexto.get("gt"))
                mensaje = f"El valor debe ser mayor{'' if tipo == 'greater_than' else ' o igual'} que {limite}."
            elif tipo in ("too_short", "too_long"):
                mensaje = "Revise la cantidad de elementos seleccionados."
            elif tipo == "literal_error":
                mensaje = "Seleccione una de las opciones permitidas."
            else:
                mensaje = "Revise el formato de este dato e intente de nuevo."

            errores.append(
                {"campo": campo, "etiqueta": etiqueta, "mensaje": mensaje}
            )

        detalle = "; ".join(
            f"{error['etiqueta']}: {error['mensaje']}" for error in errores
        )
        mensaje = (
            f"Revise los datos indicados: {detalle}"
            if detalle
            else "Revise los datos enviados e intente de nuevo."
        )
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={
                "ok": False,
                "mensaje": mensaje,
                "detail": mensaje,
                "errores": errores,
            },
        )

    @aplicacion.get(
        "/", tags=["Sistema"], summary="Informacion del servicio", response_model=None
    )
    def raiz(request: Request):
        """Navegador -> interfaz web; cliente de API -> informacion JSON."""
        if "text/html" in request.headers.get("accept", ""):
            destino = "/dashboard" if usuario_de_cookie(request) else "/login"
            return RedirectResponse(url=destino, status_code=status.HTTP_303_SEE_OTHER)

        return {
            "sistema": config.nombre,
            "empresa": config.empresa,
            "version": config.version,
            "documentacion": "/docs",
            "salud": "/salud",
            "interfaz": "/login",
        }

    @aplicacion.get("/salud", tags=["Sistema"], summary="Estado de las bases de datos")
    def salud() -> dict:
        estados: dict[str, str] = {}
        for nombre, es_rag in (("ferreteria_rag", True), ("ferreteria_usuarios", False)):
            try:
                consultar_uno("SELECT 1 AS ok", rag=es_rag)
                estados[nombre] = "operativa"
            except Exception as exc:  # noqa: BLE001 - el chequeo nunca debe fallar
                logger.warning("Chequeo de salud fallido en %s: %s", nombre, exc)
                estados[nombre] = "no disponible"

        todo_bien = all(estado == "operativa" for estado in estados.values())
        return {
            "estado": "ok" if todo_bien else "degradado",
            "bases": estados,
            "version": config.version,
        }

    return aplicacion


app = crear_aplicacion()
