from pathlib import Path

from tests.conftest import RAG_PRUEBA, conexion_admin

RAIZ = Path(__file__).resolve().parents[2]

TABLAS_ESPERADAS = {
    "dbisam_venta",
    "dbisam_venta_linea",
    "dbisam_anulacion",
    "dbisam_producto",
    "dbisam_categoria",
    "dbisam_deposito",
    "dbisam_existencia",
    "dbisam_precio",
    "dbisam_proveedor",
    "dbisam_producto_proveedor",
    "dbisam_tasa",
    "dbisam_compra_linea",
    "dbisam_sync_estado",
    "dbisam_sync_ejecucion",
    "dbisam_sync_incidencia",
}


def test_migracion_32_0_idempotente_y_baja_reversible(bases_de_prueba):
    subida_sql = (RAIZ / "scripts" / "migracion_32_0.sql").read_text(encoding="utf-8")
    baja_sql = (RAIZ / "scripts" / "eliminar_migracion_32_0.sql").read_text(encoding="utf-8")

    con = conexion_admin(RAG_PRUEBA)
    try:
        with con.cursor() as cur:
            # Aplicar por segunda vez (idempotencia)
            cur.execute(subida_sql)

            cur.execute(
                """
                SELECT table_name
                  FROM information_schema.tables
                 WHERE table_schema = 'public'
                   AND table_name LIKE 'dbisam_%'
                """
            )
            existentes = {fila[0] for fila in cur.fetchall()}
            assert TABLAS_ESPERADAS.issubset(existentes)

            # Verificar permisos de app_ferreteria
            cur.execute(
                """
                SELECT privilege_type
                  FROM information_schema.role_table_grants
                 WHERE grantee = 'app_ferreteria'
                   AND table_name = 'dbisam_venta'
                """
            )
            privilegios = {fila[0] for fila in cur.fetchall()}
            assert {"SELECT", "INSERT", "UPDATE", "DELETE"}.issubset(privilegios)
            assert "TRUNCATE" not in privilegios

        # Probar baja dentro de transaccion con ROLLBACK
        con.autocommit = False
        try:
            with con.cursor() as cur:
                cur.execute(baja_sql)
                cur.execute(
                    """
                    SELECT COUNT(*)
                      FROM information_schema.tables
                     WHERE table_schema = 'public'
                       AND table_name LIKE 'dbisam_%'
                    """
                )
                assert cur.fetchone()[0] == 0
        finally:
            con.rollback()
            con.autocommit = True

        # Verificar que las tablas siguen ahi tras ROLLBACK y reaplicar
        with con.cursor() as cur:
            cur.execute(subida_sql)
            cur.execute(
                """
                SELECT table_name
                  FROM information_schema.tables
                 WHERE table_schema = 'public'
                   AND table_name LIKE 'dbisam_%'
                """
            )
            assert TABLAS_ESPERADAS.issubset({fila[0] for fila in cur.fetchall()})
    finally:
        con.close()


def test_migracion_33_0_guarda_marcas_fuente_jsonb(bases_de_prueba):
    con = conexion_admin(RAG_PRUEBA)
    try:
        with con.cursor() as cur:
            subida_sql = (RAIZ / "scripts" / "migracion_33_0.sql").read_text(encoding="utf-8")
            cur.execute(subida_sql)
            cur.execute(
                """
                SELECT data_type, column_default
                  FROM information_schema.columns
                 WHERE table_name = 'dbisam_sync_estado'
                   AND column_name = 'marcas_fuente'
                """
            )
            fila = cur.fetchone()
            assert fila is not None
            assert fila[0] == "jsonb"
            assert "{}" in (fila[1] or "")
    finally:
        con.close()
