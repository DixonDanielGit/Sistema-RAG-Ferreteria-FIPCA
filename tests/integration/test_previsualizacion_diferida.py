"""Previsualizacion diferida repetida: una sola fila por archivo.

Un Excel obliga a elegir la columna de precio y el cliente vuelve a
previsualizar el mismo archivo. La segunda llamada debe actualizar la fila
pendiente (mismo ``id_archivo`` y mismo token) y reescribir el JSON de
productos, no crear un registro nuevo que despues aparezca como rechazado.
"""

from __future__ import annotations

import hashlib
import io

import pytest
from openpyxl import Workbook

from app.config import get_settings

pytestmark = pytest.mark.usefixtures("usuarios_limpios")


def _xlsx_en_memoria() -> bytes:
    libro = Workbook()
    hoja = libro.active
    hoja.append(["Codigo", "Nombre", "Precio"])
    hoja.append(["PREV-1", "Martillo", 4.5])
    hoja.append(["PREV-2", "Destornillador", 6.25])
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


def test_previsualizacion_repetida_reutiliza_el_registro(
    cliente, crear_cuenta, conexion_rag_limpieza
):
    cuenta = crear_cuenta()
    ingreso = cliente.post(
        "/api/v1/auth/login",
        json={"identificador": cuenta["usuario"], "password": cuenta["password"]},
    )
    assert ingreso.status_code == 200, ingreso.text

    contenido = _xlsx_en_memoria()
    archivo = ("catalogo-precios.xlsx", contenido, "application/vnd.ms-excel")
    primera = cliente.post(
        "/api/v1/inventario/previsualizacion",
        files=[("archivo", archivo)],
    )
    assert primera.status_code == 200, primera.text
    inicial = primera.json()
    token = inicial["token"]
    id_archivo = inicial["id_archivo"]

    try:
        segunda = cliente.post(
            "/api/v1/inventario/previsualizacion",
            files=[("archivo", archivo)],
            data={"token_previo": token},
        )
        assert segunda.status_code == 200, segunda.text
        repetida = segunda.json()

        assert repetida["id_archivo"] == id_archivo
        assert repetida["token"] == token

        with conexion_rag_limpieza.cursor() as cursor:
            cursor.execute(
                """
                SELECT count(*)
                  FROM archivos_subidos
                 WHERE hash_sha256 = %s
                """,
                (hashlib.sha256(contenido).hexdigest(),),
            )
            assert cursor.fetchone()[0] == 1

        # El JSON de la previsualizacion se reescribio para la confirmacion.
        directorio = get_settings().uploads_dir.resolve()
        assert (directorio / f"{token}.productos.json").is_file()
        assert (directorio / f"{token}.xlsx").is_file()
    finally:
        with conexion_rag_limpieza.cursor() as cursor:
            cursor.execute(
                "DELETE FROM archivos_subidos WHERE id_archivo = %s", (id_archivo,)
            )
