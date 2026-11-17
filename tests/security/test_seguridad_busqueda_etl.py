"""Revisión de seguridad del buscador y del ETL (tarea 7 de la Semana 5).

Cubre cuatro frentes:

* la consulta del usuario viaja como parámetro y no se concatena en SQL;
* el orden de resultados solo acepta columnas de una lista blanca;
* el ETL sanea nombres de archivo y no devuelve ni registra el contenido;
* la configuración no imprime credenciales y ``.env.example`` solo trae
  marcadores, no secretos reales.
"""

from __future__ import annotations

import logging
from contextlib import contextmanager
from pathlib import Path

import pytest

from app.config import Settings
from app.models import inventario as inventario_model
from app.models.inventario import (
    _escapar_ilike,
    _orden_sql_busqueda,
    buscar_productos_fulltext,
)
from app.services import etl_service

RAIZ = Path(__file__).resolve().parents[2]


class _CursorFalso:
    def __init__(self) -> None:
        self.consultas: list[tuple[str, tuple]] = []

    def execute(self, consulta: str, parametros=()) -> None:
        self.consultas.append((" ".join(consulta.split()), parametros))

    def fetchone(self):
        return {"total": 0}

    def fetchall(self):
        return []


def test_la_consulta_del_usuario_viaja_como_parametro(monkeypatch):
    cursor = _CursorFalso()

    @contextmanager
    def cursor_falso(*, commit):
        assert commit is False
        yield cursor

    monkeypatch.setattr(inventario_model, "cursor_rag", cursor_falso)

    carga = "'; DROP TABLE productos; --"
    filas, total = buscar_productos_fulltext(carga, 10, 0, None, "asc")

    assert (filas, total) == ([], 0)
    consulta, parametros = cursor.consultas[0]
    assert carga not in consulta
    assert carga in parametros
    assert consulta.count("%s") == len(parametros)


def test_los_comodines_de_ilike_se_escapan():
    assert _escapar_ilike("100%_x\\") == "100\\%\\_x\\\\"


def test_el_orden_solo_acepta_columnas_de_la_lista_blanca():
    with pytest.raises(ValueError, match="no permitida"):
        _orden_sql_busqueda("nombre; DROP TABLE productos", "asc", "p.nombre ASC")

    with pytest.raises(ValueError, match="direccion"):
        _orden_sql_busqueda("nombre", "asc; DROP TABLE productos", "p.nombre ASC")


def test_el_etl_quita_la_ruta_del_nombre_para_no_escribir_fuera(monkeypatch):
    contenido = b"Codigo;Nombre;Precio\nSKU-1;Martillo;12,50\n"

    resultado = etl_service.extraer_catalogo_en_memoria(
        "../../secreto.txt", contenido
    )

    assert resultado["nombre"] == "secreto.txt"
    assert resultado["estado"] == "ok"


def test_el_etl_no_echa_el_contenido_en_el_detalle_de_error():
    contenido = (
        "Codigo;Nombre;Precio\n"
        "SKU-1;Martillo;TOKEN_SECRETO_123\n"
    ).encode()

    resultado = etl_service.extraer_catalogo_en_memoria("catalogo.txt", contenido)

    assert resultado["estado"] == "error"
    assert "Precio invalido" in resultado["detalle"]
    assert "TOKEN_SECRETO_123" not in resultado["detalle"]


def test_el_etl_no_registra_el_contenido_del_catalogo(caplog):
    caplog.set_level(logging.INFO, logger="ferreteria.etl")
    contenido = (
        "Codigo;Nombre;Precio;Descripcion\n"
        "SKU-1;Martillo;12,50;TOKEN_SECRETO_123\n"
    ).encode()

    resultado = etl_service.previsualizar_archivo("catalogo.txt", contenido)

    assert resultado["productos_detectados"] == 1
    assert "TOKEN_SECRETO_123" not in caplog.text


def test_la_configuracion_no_imprime_credenciales():
    config = Settings(
        database_url_rag="postgresql://app:SECRETO_DB@localhost/ferreteria_rag",
        database_url_usuarios="postgresql://app:SECRETO_USUARIOS@localhost/usuarios",
        admin_database_url="postgresql://admin:SECRETO_ADMIN@localhost/ferreteria",
        jwt_secret="SECRETO_JWT_1234567890",
        smtp_usuario="usuario-smtp",
        smtp_password="SECRETO_SMTP",
    )

    texto = repr(config)

    for secreto in (
        "SECRETO_DB",
        "SECRETO_USUARIOS",
        "SECRETO_ADMIN",
        "SECRETO_JWT_1234567890",
        "usuario-smtp",
        "SECRETO_SMTP",
    ):
        assert secreto not in texto


def test_env_example_solo_contiene_marcadores_y_no_duplica_claves():
    lineas = [
        linea.strip()
        for linea in (RAIZ / ".env.example").read_text(encoding="utf-8").splitlines()
        if linea.strip() and not linea.lstrip().startswith("#")
    ]
    claves = [linea.split("=", 1)[0] for linea in lineas]

    assert len(claves) == len(set(claves)), "Hay variables duplicadas en .env.example"
    for linea in lineas:
        clave, _, valor = linea.partition("=")
        if clave.endswith(("PASSWORD", "SECRET", "TOKEN", "API_KEY")):
            assert not valor or valor.startswith("cambia_"), (
                f"{clave} parece contener un secreto real"
            )


def test_el_archivo_env_esta_ignorado_por_git():
    lineas = (RAIZ / ".gitignore").read_text(encoding="utf-8").splitlines()

    assert ".env" in {linea.strip() for linea in lineas}
