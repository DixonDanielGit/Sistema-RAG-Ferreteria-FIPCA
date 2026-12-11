"""Registro de eventos y middleware de auditoria (RF-05.1).

Dos piezas:

* ``registrar_evento``: lo llaman las rutas para dejar constancia de una accion
  concreta (login, alta de usuario, cambio de precio...).
* ``AuditoriaMiddleware``: intercepta cada peticion a la API y escribe en la
  bitacora los eventos marcados por la ruta o, si no hubo evento explicito,
  cualquier respuesta de error (4xx/5xx).

La escritura en la bitacora nunca debe tumbar una peticion: si la base de
auditoria falla, el error se registra en el log del proceso y la respuesta
sigue su curso.
"""

from __future__ import annotations

import json
import logging
import re
import time
import unicodedata
from typing import Any

from fastapi import Request
from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

from app.config import get_settings

logger = logging.getLogger("ferreteria.auditoria")

PREFIJO_API = "/api/v1"
UMBRAL_PETICION_LENTA_SEGUNDOS = 1.0

MODULOS = {
    "auth": "auth",
    "inventario": "inventario",
    "bitacora": "bitacora",
}

# Rutas que no se auditan: ruido sin valor forense.
RUTAS_EXCLUIDAS = {"/", "/salud", "/favicon.ico", "/docs", "/redoc", "/openapi.json"}

_PATRON_IPS = re.compile(r"^[0-9a-fA-F:.]{3,45}$")

# Claves cuyo contenido nunca debe llegar a la bitacora. Se comparan sin
# acentos ni mayusculas para cubrir password, contraseña, hash, token, etc.
_MARCAS_SECRETAS = (
    "password",
    "contrasena",
    "hash",
    "token",
    "secret",
    "clave",
)
_PROFUNDIDAD_MAXIMA_DETALLE = 5
_ELEMENTOS_MAXIMOS_DETALLE = 50
_TEXTO_MAXIMO_DETALLE = 500
_DETALLE_MAXIMO_BYTES = 8000


def configurar_logging(nivel: int = logging.INFO) -> None:
    """Formato unico de logs para toda la aplicacion."""
    if logging.getLogger().handlers:
        logging.getLogger().setLevel(nivel)
        return

    logging.basicConfig(
        level=nivel,
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    # Librerias externas: solo avisos relevantes.
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)


def modulo_de_ruta(ruta: str) -> str | None:
    """Deduce el modulo auditado a partir de la ruta de la API."""
    if not ruta.startswith(PREFIJO_API):
        return None
    resto = ruta[len(PREFIJO_API) :].strip("/").split("/")[0]
    if not resto:
        return None
    return MODULOS.get(resto, resto[:50])


def ip_de_peticion(request: Request) -> str:
    """IP de origen, respetando X-Forwarded-For solo si hay proxy de confianza."""
    config = get_settings()

    if config.confiar_en_proxy:
        reenviada = request.headers.get("x-forwarded-for", "")
        if reenviada:
            primera = reenviada.split(",")[0].strip()
            if _PATRON_IPS.match(primera):
                return primera

    cliente = request.client
    return cliente.host if cliente and cliente.host else "desconocida"


def _normalizar_clave(clave: str) -> str:
    """Minusculas y sin acentos, para detectar nombres de campos sensibles."""
    return (
        unicodedata.normalize("NFKD", clave)
        .encode("ascii", "ignore")
        .decode("ascii")
        .lower()
    )


def _es_clave_secreta(clave: str) -> bool:
    normalizada = _normalizar_clave(clave)
    return any(marca in normalizada for marca in _MARCAS_SECRETAS)


def sanear_detalle(valor: Any, *, profundidad: int = 0) -> Any:
    """Copia un detalle de auditoria sin secretos y con tamano acotado.

    Se aplica antes de guardar en ``bitacora.detalle``: cualquier campo cuyo
    nombre sugiera contrasena, hash o token se reemplaza por ``[redactado]``.
    Los valores se convierten a tipos JSON y se recortan para no inflar la
    bitacora con objetos enormes.
    """
    if profundidad > _PROFUNDIDAD_MAXIMA_DETALLE:
        return "[truncado]"

    if isinstance(valor, dict):
        limpio: dict[str, Any] = {}
        for indice, (clave, item) in enumerate(valor.items()):
            if indice >= _ELEMENTOS_MAXIMOS_DETALLE:
                break
            nombre = str(clave)[:80]
            limpio[nombre] = (
                "[redactado]"
                if _es_clave_secreta(nombre)
                else sanear_detalle(item, profundidad=profundidad + 1)
            )
        return limpio

    if isinstance(valor, (list, tuple, set)):
        return [
            sanear_detalle(item, profundidad=profundidad + 1)
            for item in list(valor)[:_ELEMENTOS_MAXIMOS_DETALLE]
        ]

    if valor is None or isinstance(valor, (bool, int, float)):
        return valor

    return str(valor)[:_TEXTO_MAXIMO_DETALLE]


def _detalle_para_bitacora(detalle: dict[str, Any] | None) -> dict[str, Any] | None:
    """Sanea y comprueba que el detalle se pueda serializar como JSON."""
    if not detalle:
        return None

    limpio = sanear_detalle(detalle)
    if not isinstance(limpio, dict):
        return None

    try:
        serializado = json.dumps(limpio, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return None

    if len(serializado.encode("utf-8")) > _DETALLE_MAXIMO_BYTES:
        # Un detalle desmedido no debe romper la auditoria: se conserva un
        # resumen textual, ya saneado, con el tamano acotado.
        return {"resumen": serializado[:_TEXTO_MAXIMO_DETALLE]}
    return limpio


def registrar_evento(
    request: Request,
    accion: str,
    id_usuario: int | None = None,
    *,
    detalle: dict[str, Any] | None = None,
) -> None:
    """Marca un evento para que el middleware lo escriba al terminar la peticion.

    ``detalle`` viaja como JSONB a la bitacora. Nunca incluya contrasenas,
    hashes ni tokens: ademas de la responsabilidad del llamador, esta funcion
    aplica :func:`sanear_detalle` como ultima barrera.
    """
    request.state.auditoria = {
        "accion": accion,
        "id_usuario": id_usuario,
        "detalle": _detalle_para_bitacora(detalle),
    }


class AuditoriaMiddleware(BaseHTTPMiddleware):
    """Escribe en la bitacora los eventos de la API."""

    async def dispatch(self, request: Request, call_next) -> Response:
        inicio = time.perf_counter()
        estado = "error"
        request.state.auditoria = None
        request.state.usuario_auditado = None
        request.state.peticion_inicio = inicio

        modulo = modulo_de_ruta(request.url.path)

        try:
            try:
                respuesta = await call_next(request)
            except Exception:
                if modulo:
                    await run_in_threadpool(
                        self._escribir,
                        request,
                        id_usuario=getattr(
                            request.state, "usuario_auditado", None
                        ),
                        accion=(
                            f"error no controlado en {request.method} "
                            f"{request.url.path}"
                        ),
                        modulo=modulo,
                        detalle=None,
                    )
                raise

            estado = str(respuesta.status_code)
            if modulo and request.url.path not in RUTAS_EXCLUIDAS:
                evento = getattr(request.state, "auditoria", None)

                if evento:
                    await run_in_threadpool(
                        self._escribir,
                        request,
                        id_usuario=evento.get("id_usuario"),
                        accion=evento.get("accion", ""),
                        modulo=modulo,
                        detalle=evento.get("detalle"),
                    )
                elif respuesta.status_code >= 400:
                    await run_in_threadpool(
                        self._escribir,
                        request,
                        id_usuario=getattr(
                            request.state, "usuario_auditado", None
                        ),
                        accion=(
                            f"{request.method} {request.url.path} respondio "
                            f"{respuesta.status_code}"
                        ),
                        modulo=modulo,
                        detalle=None,
                    )

            return respuesta
        finally:
            duracion = time.perf_counter() - inicio
            if duracion >= UMBRAL_PETICION_LENTA_SEGUNDOS:
                logger.warning(
                    "Peticion lenta: metodo=%s ruta=%s estado=%s duracion=%.3fs",
                    request.method,
                    request.url.path,
                    estado,
                    duracion,
                )

    @staticmethod
    def _escribir(
        request: Request,
        *,
        id_usuario: int | None,
        accion: str,
        modulo: str,
        detalle: dict[str, Any] | None,
    ) -> None:
        if not accion.strip():
            return

        try:
            # Importacion diferida: evita cargar el pool antes de que la app
            # este configurada (y permite probar el middleware sin base).
            from app.models import bitacora

            bitacora.registrar(
                id_usuario=id_usuario,
                accion=accion,
                ip=ip_de_peticion(request),
                modulo=modulo,
                detalle=detalle,
            )
        except Exception as exc:  # noqa: BLE001 - la auditoria no debe romper la API
            logger.error("No se pudo escribir en la bitacora: %s", exc)
