"""Supervision, cancelacion y timeout de ejecuciones DBISAM."""

import os
import signal

import pytest

from app.services import dbisam_sync_supervision as supervision


def _ejecucion(pid=4242, backend_pid=777):
    return {
        "id_ejecucion": 12,
        "modo": "auto",
        "inicio": "2026-12-29T10:00:00+00:00",
        "pid": pid,
        "backend_pid": backend_pid,
    }


def test_cancelar_detiene_proceso_y_backend_y_cierra_fila(monkeypatch):
    ejecucion = _ejecucion()
    señales = []
    backend_terminado = []
    consultas = []

    monkeypatch.setattr(supervision, "obtener_ejecucion_en_curso", lambda: ejecucion)
    monkeypatch.setattr(
        supervision,
        "_terminar_proceso",
        lambda pid: señales.append(("proceso", pid)),
    )
    monkeypatch.setattr(
        supervision,
        "_terminar_backend",
        lambda pid: backend_terminado.append(pid),
    )

    def _ejecutar(sql, parametros=None, *, rag=False):
        consultas.append((sql, parametros, rag))
        return {"id_ejecucion": 12}

    monkeypatch.setattr(supervision, "ejecutar", _ejecutar)
    monkeypatch.setattr(
        supervision,
        "registrar_evento",
        lambda *args, **kwargs: None,
        raising=False,
    )

    resultado = supervision.cancelar_ejecucion_actual()

    assert resultado == {"cancelada": True, "id_ejecucion": 12}
    assert señales == [("proceso", 4242)]
    assert backend_terminado == [777]
    assert "cancelada" in consultas[0][1]
    assert "Sincronización cancelada por el usuario." in consultas[0][1]
    assert consultas[0][2] is True


def test_cancelar_sin_ejecucion_activa_no_toca_procesos(monkeypatch):
    monkeypatch.setattr(supervision, "obtener_ejecucion_en_curso", lambda: None)
    monkeypatch.setattr(supervision, "_terminar_proceso", lambda _pid: pytest.fail("No deberia matar nada"))
    monkeypatch.setattr(supervision, "_terminar_backend", lambda _pid: pytest.fail("No deberia cerrar backend"))

    assert supervision.cancelar_ejecucion_actual() == {
        "cancelada": False,
        "id_ejecucion": None,
    }


def test_timeout_cierra_todas_las_ejecuciones_vencidas(monkeypatch):
    vencidas = [_ejecucion(pid=101, backend_pid=201), _ejecucion(pid=102, backend_pid=202)]
    parametros_vistos = []
    cerradas = []

    monkeypatch.setattr(
        supervision,
        "consultar_todos",
        lambda sql, parametros=None, *, rag=False: parametros_vistos.append(parametros) or vencidas,
    )
    monkeypatch.setattr(
        supervision,
        "finalizar_ejecucion",
        lambda fila, resultado, mensaje: cerradas.append((fila["pid"], resultado)) or True,
    )

    assert supervision.interrumpir_ejecuciones_vencidas(900) == 2
    assert parametros_vistos == [(900,)]
    assert cerradas == [(101, "error"), (102, "error")]


def test_interrumpir_por_pid_ignora_otra_ejecucion(monkeypatch):
    monkeypatch.setattr(supervision, "obtener_ejecucion_en_curso", lambda: _ejecucion(pid=4242))
    monkeypatch.setattr(
        supervision,
        "finalizar_ejecucion",
        lambda *_args: pytest.fail("No deberia interrumpir otro PID"),
    )

    assert supervision.interrumpir_por_pid(9999, "error", "Tiempo excedido") is False


def test_finalizar_ejecucion_rechaza_resultado_no_permitido():
    with pytest.raises(ValueError):
        supervision.finalizar_ejecucion(_ejecucion(), "ok", "no permitido")


def test_terminar_proceso_usa_senales_de_interrupcion(monkeypatch):
    enviadas = []
    monkeypatch.setattr(supervision, "_proceso_vivo", lambda pid: len(enviadas) < 2)
    monkeypatch.setattr(os, "kill", lambda pid, senal: enviadas.append(senal))
    monkeypatch.setattr(supervision.time, "sleep", lambda _segundos: None)

    supervision._terminar_proceso(4242)

    assert enviadas[0] == signal.SIGTERM
    assert len(enviadas) >= 1
