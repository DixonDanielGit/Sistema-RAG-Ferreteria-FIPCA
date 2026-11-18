"""El upsert del catalogo nunca pisa un nombre bueno con uno invalido.

Solicitud del cliente: el catalogo no debe quedar con nombres que son una
presentacion ("Tambor 220 Kg"), una cantidad o un encabezado. El ETL ya no los
produce, pero la API de ingesta comparte el mismo upsert, asi que el guardia
vive en la sentencia ``ON CONFLICT``.
"""

import hashlib
import uuid

from app.models import inventario as inventario_model


def _archivo(conexion) -> int:
    sufijo = uuid.uuid4().hex
    with conexion.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO archivos_subidos
                (nombre, tipo, ruta, hash_sha256, tamano_bytes, estado,
                 filas_ok, id_usuario)
            VALUES ('catalogo.xlsx', 'xlsx', %s, %s, 10, 'ok', 1, 1)
            RETURNING id_archivo
            """,
            (f"{sufijo}.xlsx", hashlib.sha256(sufijo.encode()).hexdigest()),
        )
        return cursor.fetchone()[0]


def _producto(codigo: str, nombre: str, precio: str) -> dict:
    return {
        "codigo": codigo,
        "nombre": nombre,
        "precio": precio,
        "marca": None,
        "descripcion": None,
    }


def _nombre_actual(conexion, codigo: str) -> tuple[str, str]:
    with conexion.cursor() as cursor:
        cursor.execute(
            "SELECT nombre, precio FROM productos WHERE codigo = %s", (codigo,)
        )
        return cursor.fetchone()


def test_upsert_conserva_el_nombre_cuando_el_nuevo_es_invalido(conexion_rag_limpieza):
    conexion = conexion_rag_limpieza
    id_archivo = _archivo(conexion)
    codigo = f"GUARD-{uuid.uuid4().hex[:10]}"

    try:
        inventario_model.insertar_o_actualizar_productos(
            id_archivo, [_producto(codigo, "ALCAYATA TIPO OJO #1", "10.00")]
        )

        # Un archivo posterior trae la presentacion como nombre y un precio
        # nuevo: el precio se actualiza, el nombre bueno se conserva.
        inventario_model.insertar_o_actualizar_productos(
            id_archivo, [_producto(codigo, "Tambor 220 Kg", "12.50")]
        )

        nombre, precio = _nombre_actual(conexion, codigo)
        assert nombre == "ALCAYATA TIPO OJO #1"
        assert str(precio) == "12.50"

        # Un nombre valido si reemplaza al anterior.
        inventario_model.insertar_o_actualizar_productos(
            id_archivo, [_producto(codigo, "ALCAYATA TIPO GANCHO 1/2", "13.00")]
        )

        nombre, precio = _nombre_actual(conexion, codigo)
        assert nombre == "ALCAYATA TIPO GANCHO 1/2"
        assert str(precio) == "13.00"
    finally:
        with conexion.cursor() as cursor:
            cursor.execute("DELETE FROM productos WHERE codigo = %s", (codigo,))
            cursor.execute(
                "DELETE FROM archivos_subidos WHERE id_archivo = %s", (id_archivo,)
            )
