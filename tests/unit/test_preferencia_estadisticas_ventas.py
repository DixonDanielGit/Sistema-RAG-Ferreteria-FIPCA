from contextlib import contextmanager
from datetime import date

import pytest

from app.models import preferencia_estadisticas_ventas as modelo


class CursorFalso:
    def __init__(self, respuesta=None):
        self.respuesta = respuesta
        self.consultas = []

    def execute(self, sql, parametros=()):
        self.consultas.append((" ".join(sql.split()), parametros))

    def fetchone(self):
        return self.respuesta


def _instalar_cursor(monkeypatch, cursor, commit_esperado):
    @contextmanager
    def cursor_falso(*, commit=True):
        assert commit is commit_esperado
        yield cursor

    monkeypatch.setattr(modelo, "cursor_usuarios", cursor_falso)


def test_obtener_preferencia_ausente_usa_mes_actual(monkeypatch):
    cursor = CursorFalso()
    _instalar_cursor(monkeypatch, cursor, commit_esperado=False)

    preferencia = modelo.obtener(31)

    assert preferencia == {"periodo": "mes_actual", "desde": None, "hasta": None}
    assert cursor.consultas[0][1] == (31,)
    assert "where id_usuario = %s" in cursor.consultas[0][0].lower()


def test_guardar_preferencia_asocia_solo_la_cuenta_autenticada(monkeypatch):
    guardada = {
        "periodo": "personalizado",
        "desde": date(2024, 1, 1),
        "hasta": date(2024, 12, 31),
    }
    cursor = CursorFalso(guardada)
    _instalar_cursor(monkeypatch, cursor, commit_esperado=True)

    resultado = modelo.guardar(
        31,
        "personalizado",
        date(2024, 1, 1),
        date(2024, 12, 31),
    )

    assert resultado == guardada
    assert cursor.consultas[0][1] == (
        31,
        "personalizado",
        date(2024, 1, 1),
        date(2024, 12, 31),
    )
    assert "on conflict (id_usuario) do update" in cursor.consultas[0][0].lower()


@pytest.mark.parametrize("id_usuario", [0, -1, True, "31"])
def test_rechaza_identificador_de_usuario_invalido(id_usuario):
    with pytest.raises(ValueError, match="usuario"):
        modelo.obtener(id_usuario)
