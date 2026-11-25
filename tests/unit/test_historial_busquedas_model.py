"""Pruebas del historial de busquedas por usuario."""

import pytest

from app.models import historial_busquedas


class CursorFalso:
    def __init__(self, *, filas=None, rowcount=0):
        self.llamadas = []
        self.filas = filas or []
        self.rowcount = rowcount

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, consulta, parametros=()):
        self.llamadas.append((" ".join(consulta.split()), parametros))

    def fetchall(self):
        return self.filas


def test_registrar_normaliza_y_recorta_por_usuario(monkeypatch):
    cursor = CursorFalso()
    monkeypatch.setattr(
        historial_busquedas, "cursor_usuarios", lambda **_kwargs: cursor
    )

    guardada = historial_busquedas.registrar(12, "  Taladro   de banco ")

    assert guardada == "Taladro de banco"
    assert "pg_advisory_xact_lock" in cursor.llamadas[0][0]
    assert cursor.llamadas[1][1] == (12, "Taladro de banco", "taladro de banco")
    assert "ON CONFLICT (id_usuario, consulta_normalizada)" in cursor.llamadas[1][0]
    assert cursor.llamadas[2][1] == (12, 12, 50)


@pytest.mark.parametrize("consulta", ["", "  ", "x" * 201])
def test_registrar_rechaza_consultas_invalidas(consulta):
    with pytest.raises(ValueError):
        historial_busquedas.registrar(12, consulta)


def test_listar_solo_consulta_las_ultimas_cincuenta(monkeypatch):
    cursor = CursorFalso(filas=[{"consulta": "taladro"}, {"consulta": "martillo"}])
    opciones = []
    monkeypatch.setattr(
        historial_busquedas,
        "cursor_usuarios",
        lambda **kwargs: opciones.append(kwargs) or cursor,
    )

    recientes = historial_busquedas.listar(12)

    assert recientes == ["taladro", "martillo"]
    assert opciones == [{"commit": False}]
    assert cursor.llamadas[0][1] == (12, 50)


def test_borrar_filtra_por_usuario_y_serializa_con_registros(monkeypatch):
    cursor = CursorFalso(rowcount=3)
    monkeypatch.setattr(
        historial_busquedas, "cursor_usuarios", lambda **_kwargs: cursor
    )

    eliminadas = historial_busquedas.borrar(12)

    assert eliminadas == 3
    assert "pg_advisory_xact_lock" in cursor.llamadas[0][0]
    assert cursor.llamadas[1][1] == (12,)
