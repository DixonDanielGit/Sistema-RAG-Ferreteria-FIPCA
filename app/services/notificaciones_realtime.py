"""Distribucion en memoria de avisos a sockets conectados en este proceso."""

from __future__ import annotations

import asyncio
import logging
import threading

logger = logging.getLogger("ferreteria.notificaciones")


class GestorNotificaciones:
    """Publica solo IDs; el navegador obtiene el contenido por REST."""

    def __init__(self) -> None:
        self._conexiones: dict[
            int,
            set[
                tuple[
                    asyncio.AbstractEventLoop,
                    asyncio.Queue[dict[str, str | int]],
                ]
            ],
        ] = {}
        self._candado = threading.Lock()

    def suscribir(
        self, id_usuario: int, bucle: asyncio.AbstractEventLoop
    ) -> asyncio.Queue[dict[str, str | int]]:
        cola: asyncio.Queue[dict[str, str | int]] = asyncio.Queue(maxsize=100)
        with self._candado:
            self._conexiones.setdefault(id_usuario, set()).add((bucle, cola))
        return cola

    def cancelar_suscripcion(
        self, id_usuario: int, cola: asyncio.Queue[dict[str, str | int]]
    ) -> None:
        with self._candado:
            conexiones = self._conexiones.get(id_usuario)
            if conexiones is None:
                return
            self._conexiones[id_usuario] = {
                conexion for conexion in conexiones if conexion[1] is not cola
            }
            if not self._conexiones[id_usuario]:
                self._conexiones.pop(id_usuario, None)

    def publicar(
        self,
        id_usuario: int,
        id_notificacion: int,
        *,
        evento: str = "notificacion_nueva",
    ) -> None:
        with self._candado:
            conexiones = tuple(self._conexiones.get(id_usuario, ()))

        mensaje = {"evento": evento, "id": id_notificacion}
        for bucle, cola in conexiones:
            try:
                bucle.call_soon_threadsafe(self._agregar_a_cola, cola, mensaje)
            except RuntimeError:
                logger.debug("Se omitio un socket cuyo bucle ya se cerro")

    @staticmethod
    def _agregar_a_cola(
        cola: asyncio.Queue[dict[str, str | int]],
        mensaje: dict[str, str | int],
    ) -> None:
        if cola.full():
            logger.warning("Cola WebSocket llena; el cliente resincronizara por REST")
            return
        cola.put_nowait(mensaje)


gestor_notificaciones = GestorNotificaciones()
