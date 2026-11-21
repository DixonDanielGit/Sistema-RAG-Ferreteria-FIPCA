"""Proteccion del login contra fuerza bruta.

Se usa una ventana deslizante en memoria por cuenta y por IP, con bloqueos de
1, 5 y hasta 15 minutos. Es una mitigacion local: si el sistema se despliega
con varios procesos, cada uno mantiene su propio contador. Para el piloto de un
solo proceso es suficiente y no agrega escrituras a la base en cada intento.

Los intentos de cada clave comienzan una ventana nueva al bloquearse. Un login
correcto reinicia tambien el nivel progresivo, para no castigar a una persona
que se equivoco varias veces y luego recordo su clave.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from math import ceil

from app.config import Settings, get_settings


_DURACIONES_BLOQUEO_SEGUNDOS = (60, 300, 900)


@dataclass
class _EstadoIntentos:
    marcas: list[float] = field(default_factory=list)
    bloqueado_hasta: float = 0.0
    nivel_bloqueo: int = 0


@dataclass(frozen=True)
class ResultadoIntento:
    permitido: bool
    bloqueo_nuevo: bool = False


class LimitadorLogin:
    """Ventana de intentos fallidos y bloqueo progresivo por clave."""

    def __init__(self) -> None:
        self._registros: dict[str, _EstadoIntentos] = {}
        self._candado = threading.Lock()

    def permitir(
        self, claves: tuple[str, ...], maximo: int, ventana_minutos: int
    ) -> bool:
        """True si ninguna clave alcanzo el maximo; si permite, registra el intento."""
        return self.evaluar(claves, maximo, ventana_minutos).permitido

    def evaluar(
        self, claves: tuple[str, ...], maximo: int, ventana_minutos: int
    ) -> ResultadoIntento:
        """Indica si se permite y si este intento acaba de abrir un bloqueo."""
        ahora = time.monotonic()
        limite = ahora - ventana_minutos * 60

        with self._candado:
            estados: dict[str, _EstadoIntentos] = {}
            for clave in claves:
                estado = self._registros.setdefault(clave, _EstadoIntentos())
                estado.marcas = [marca for marca in estado.marcas if marca > limite]
                if estado.bloqueado_hasta <= ahora:
                    estado.bloqueado_hasta = 0.0
                estados[clave] = estado

            if any(estado.bloqueado_hasta > ahora for estado in estados.values()):
                return ResultadoIntento(permitido=False)

            agotadas = [
                estado
                for estado in estados.values()
                if len(estado.marcas) >= maximo
            ]
            if agotadas:
                for estado in estados.values():
                    estado.marcas.clear()
                for estado in agotadas:
                    indice = min(
                        estado.nivel_bloqueo,
                        len(_DURACIONES_BLOQUEO_SEGUNDOS) - 1,
                    )
                    estado.bloqueado_hasta = (
                        ahora + _DURACIONES_BLOQUEO_SEGUNDOS[indice]
                    )
                    estado.nivel_bloqueo += 1
                return ResultadoIntento(permitido=False, bloqueo_nuevo=True)

            for estado in estados.values():
                estado.marcas.append(ahora)
            return ResultadoIntento(permitido=True)

    def segundos_restantes(self, claves: tuple[str, ...]) -> int:
        """Devuelve el mayor tiempo de bloqueo activo entre las claves."""
        ahora = time.monotonic()
        with self._candado:
            restantes = [
                estado.bloqueado_hasta - ahora
                for clave in claves
                if (estado := self._registros.get(clave)) is not None
                and estado.bloqueado_hasta > ahora
            ]
        return ceil(max(restantes, default=0.0))

    def reiniciar_claves(self, claves: tuple[str, ...]) -> None:
        """Limpia los contadores y el nivel progresivo tras un login correcto."""
        with self._candado:
            for clave in claves:
                self._registros.pop(clave, None)

    def reiniciar(self) -> None:
        """Limpia todo el estado (pruebas y reinicios controlados)."""
        with self._candado:
            self._registros.clear()


limitador = LimitadorLogin()


def claves_de_intento(identificador: str, ip: str) -> tuple[str, ...]:
    """Claves que se controlan en cada intento: la cuenta y la IP."""
    return (
        f"cuenta:{identificador.strip().lower()}",
        f"ip:{ip}",
    )


def permitir_intento(
    identificador: str,
    ip: str,
    *,
    settings: Settings | None = None,
) -> bool:
    config = settings or get_settings()
    return limitador.permitir(
        claves_de_intento(identificador, ip),
        config.login_max_intentos,
        config.login_ventana_minutos,
    )


def evaluar_intento(
    identificador: str,
    ip: str,
    *,
    settings: Settings | None = None,
) -> ResultadoIntento:
    config = settings or get_settings()
    return limitador.evaluar(
        claves_de_intento(identificador, ip),
        config.login_max_intentos,
        config.login_ventana_minutos,
    )


def segundos_de_espera(
    identificador: str,
    ip: str,
) -> int:
    return max(1, limitador.segundos_restantes(claves_de_intento(identificador, ip)))


def registrar_exito(
    identificador: str,
    ip: str,
) -> None:
    limitador.reiniciar_claves(claves_de_intento(identificador, ip))
