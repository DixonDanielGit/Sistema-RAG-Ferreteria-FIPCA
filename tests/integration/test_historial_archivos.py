"""El historial del panel solo lista catalogos, no previsualizaciones.

Una previsualizacion pendiente o cancelada no es un catalogo. Si se listara,
el mismo archivo apareceria dos veces: la fila rechazada de la
previsualizacion y la carga definitiva.
"""

from __future__ import annotations

import uuid

import pytest

from app.models import inventario as inventario_model

pytestmark = pytest.mark.usefixtures("usuarios_limpios")


def _insertar(conexion, nombre: str, *, estado: str, token=None) -> int:
    with conexion.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO archivos_subidos
                (nombre, tipo, ruta, tamano_bytes, estado, filas_ok, id_usuario,
                 token_confirmacion)
            VALUES (%s, 'xlsx', %s, 1024, %s, 1, 1, %s)
            RETURNING id_archivo
            """,
            (nombre, f"{uuid.uuid4().hex}.xlsx", estado, token),
        )
        return cursor.fetchone()[0]


def test_historial_oculta_las_previsualizaciones_no_confirmadas(
    conexion_rag_limpieza,
):
    pendiente = _insertar(
        conexion_rag_limpieza,
        "previsualizacion-pendiente.xlsx",
        estado="pendiente",
        token=uuid.uuid4(),
    )
    rechazado = _insertar(
        conexion_rag_limpieza,
        "previsualizacion-cancelada.xlsx",
        estado="rechazado",
        token=uuid.uuid4(),
    )
    cargado = _insertar(
        conexion_rag_limpieza,
        "catalogo-cargado.xlsx",
        estado="ok",
    )
    try:
        listados = {
            fila["id_archivo"]
            for fila in inventario_model.listar_archivos(100)
        }

        assert cargado in listados
        assert pendiente not in listados
        assert rechazado not in listados
    finally:
        with conexion_rag_limpieza.cursor() as cursor:
            cursor.execute(
                "DELETE FROM archivos_subidos WHERE id_archivo = ANY(%s)",
                ([pendiente, rechazado, cargado],),
            )
