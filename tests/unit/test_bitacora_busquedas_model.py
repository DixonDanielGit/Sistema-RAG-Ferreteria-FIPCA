"""Pruebas del filtrado y ordenamiento del historial global."""

from app.models import bitacora_busquedas


class CursorFalso:
    def __init__(self):
        self.llamadas = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, consulta, parametros=()):
        self.llamadas.append((" ".join(consulta.split()), list(parametros)))

    def fetchone(self):
        return {"total": 1}

    def fetchall(self):
        if "SELECT DISTINCT r.nombre" in self.llamadas[-1][0]:
            return [{"nombre": "admin"}]
        return [
            {
                "id_evento": 1,
                "id_usuario": 1,
                "usuario": "ana",
                "rol": "admin",
                "consulta": "taladro",
                "consultada_en": "2025-01-01T10:00:00",
            }
        ]


def test_busqueda_general_parametriza_todos_los_campos(monkeypatch):
    cursor = CursorFalso()
    monkeypatch.setattr(
        bitacora_busquedas, "cursor_usuarios", lambda **_kwargs: cursor
    )
    termino = "' OR 1=1 --"

    bitacora_busquedas.listar(buscar=termino)

    consulta, parametros = cursor.llamadas[1]
    assert consulta.count("ILIKE %s") == 5
    assert parametros[:5] == [f"%{termino}%"] * 5
    assert "ORDER BY b.consultada_en DESC" in consulta


def test_listar_ordena_por_cada_columna_permitida(monkeypatch):
    columnas = {
        "fecha": "b.consultada_en",
        "usuario": "u.usuario",
        "rol": "r.nombre",
        "consulta": "b.consulta",
    }

    for campo, expresion_sql in columnas.items():
        cursor = CursorFalso()
        monkeypatch.setattr(
            bitacora_busquedas, "cursor_usuarios", lambda **_kwargs: cursor
        )

        bitacora_busquedas.listar(ordenar_por=campo, direccion="asc")

        assert (
            f"ORDER BY {expresion_sql} ASC, b.id_evento DESC"
            in cursor.llamadas[1][0]
        )
