"""Pruebas de caja blanca del esquema inicial definido en init.sql.

Verifican que las dos bases de datos del MER se creen correctamente, que
las tablas vivan en la base que les corresponde y que las reglas de
negocio (IVA fijo, valores no negativos, bitacora inmutable) se cumplan.

Requieren el contenedor de PostgreSQL levantado:

    docker compose up -d

Si la base no esta disponible, las pruebas se marcan como omitidas para
no romper la suite en equipos sin Docker.
"""

import os
import uuid
from pathlib import Path

import pytest

psycopg2 = pytest.importorskip("psycopg2")
from psycopg2 import errors  # noqa: E402  (depende del importorskip)

RAG_DB = "ferreteria_rag"
USERS_DB = "ferreteria_usuarios"
MAINTENANCE_DB = os.getenv("TEST_DB_MAINTENANCE", "ferreteria")

CONNECTION = {
    "host": os.getenv("TEST_DB_HOST", "localhost"),
    "port": os.getenv("TEST_DB_PORT", "5432"),
    "user": os.getenv("TEST_DB_USER", "admin_ferreteria"),
    "password": os.getenv("TEST_DB_PASSWORD", "admin_ferreteria2026**"),
    "connect_timeout": 3,
}

TABLAS_RAG = {"archivos_subidos", "proveedores", "categoria", "productos"}
TABLAS_USUARIOS = {
    "rol",
    "usuarios",
    "bitacora",
    "historial_busquedas",
    "acceso_administrativo_usuario",
}


def _connect(dbname):
    """Abre una conexion o marca la prueba como omitida si no hay servidor."""
    try:
        conn = psycopg2.connect(dbname=dbname, **CONNECTION)
    except psycopg2.OperationalError as exc:
        pytest.skip(f"PostgreSQL no disponible: {exc}")
    conn.autocommit = False
    return conn


@pytest.fixture
def rag():
    conn = _connect(RAG_DB)
    yield conn
    conn.rollback()
    conn.close()


@pytest.fixture
def usuarios():
    conn = _connect(USERS_DB)
    yield conn
    conn.rollback()
    conn.close()


@pytest.fixture
def mantenimiento():
    conn = _connect(MAINTENANCE_DB)
    yield conn
    conn.rollback()
    conn.close()


def _tablas(conn):
    with conn.cursor() as cur:
        cur.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
        )
        return {fila[0] for fila in cur.fetchall()}


def _columnas(conn, tabla):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = %s
            """,
            (tabla,),
        )
        return {fila[0] for fila in cur.fetchall()}


def _crear_usuario(conn):
    """Inserta un usuario de prueba y devuelve su id."""
    sufijo = uuid.uuid4().hex[:12]
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO usuarios
                (id_rol, cedula, nombre, apellido, usuario, password)
            SELECT id_rol, %s, 'Ana', 'Perez', %s, 'hash_de_prueba'
            FROM rol WHERE nombre = 'admin'
            RETURNING id
            """,
            (f"V-{sufijo}", f"usuario_{sufijo}"),
        )
        return cur.fetchone()[0]


# ---------------------------------------------------------------------
# Bases de datos
# ---------------------------------------------------------------------

def test_existen_las_dos_bases_de_datos(mantenimiento):
    with mantenimiento.cursor() as cur:
        cur.execute("SELECT datname FROM pg_database")
        bases = {fila[0] for fila in cur.fetchall()}

    assert RAG_DB in bases, "Falta la base principal del sistema RAG"
    assert USERS_DB in bases, "Falta la base de usuarios"


def test_tablas_en_la_base_rag(rag):
    assert TABLAS_RAG.issubset(_tablas(rag))


def test_tablas_en_la_base_usuarios(usuarios):
    assert TABLAS_USUARIOS.issubset(_tablas(usuarios))


def test_las_tablas_no_se_cruzan_entre_bases(rag, usuarios):
    assert TABLAS_USUARIOS.isdisjoint(_tablas(rag))
    assert TABLAS_RAG.isdisjoint(_tablas(usuarios))


# ---------------------------------------------------------------------
# Extensiones e indices
# ---------------------------------------------------------------------

def test_extension_vector_instalada_en_rag(rag):
    with rag.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_extension WHERE extname = 'vector'")
        assert cur.fetchone() is not None


def test_indice_hnsw_sobre_descripcion_vectorial(rag):
    with rag.cursor() as cur:
        cur.execute(
            """
            SELECT indexdef FROM pg_indexes
            WHERE tablename = 'productos'
              AND indexdef ILIKE '%hnsw%'
            """
        )
        assert cur.fetchone() is not None, "Falta el indice HNSW de pgvector"


# ---------------------------------------------------------------------
# Columnas exigidas por el SRS
# ---------------------------------------------------------------------

def test_productos_tiene_columnas_del_srs(rag):
    assert {"codigo", "iva", "descuentos"} <= _columnas(rag, "productos")


def test_usuarios_tiene_columna_activo(usuarios):
    assert "activo" in _columnas(usuarios, "usuarios")


def test_usuarios_tiene_columna_de_cambio_obligatorio(usuarios):
    assert "debe_cambiar_clave" in _columnas(usuarios, "usuarios")


def test_usuarios_no_guarda_correo(usuarios):
    assert "correo" not in _columnas(usuarios, "usuarios")


def test_migracion_23_0_elimina_correo_y_tokens_de_recuperacion():
    raiz = Path(__file__).resolve().parents[2]
    esquema = (raiz / "init.sql").read_text(encoding="utf-8").lower()
    migracion = (raiz / "scripts" / "migracion_23_0.sql").read_text(
        encoding="utf-8"
    ).lower()
    aplicador = (raiz / "scripts" / "aplicar_migracion.py").read_text(
        encoding="utf-8"
    )

    tabla_usuarios = esquema.split("create table usuarios", 1)[1].split(
        "\n);", 1
    )[0]
    assert "correo" not in tabla_usuarios
    assert "drop column if exists correo" in migracion
    assert "drop table if exists tokens_recuperacion" in migracion
    assert '"23_0": ("database_url_usuarios", "ferreteria_usuarios")' in aplicador


def test_migracion_15_0_coincide_con_init_sql():
    raiz = Path(__file__).resolve().parents[2]
    esquema = (raiz / "init.sql").read_text(encoding="utf-8").lower()
    migracion = (raiz / "scripts" / "migracion_15_0.sql").read_text(
        encoding="utf-8"
    ).lower()

    assert "debe_cambiar_clave boolean not null default false" in esquema
    assert "add column if not exists debe_cambiar_clave" in migracion
    assert "default false" in migracion


def test_bitacora_permite_filtrar_por_ip_y_modulo(usuarios):
    assert {"ip", "modulo", "detalle"} <= _columnas(usuarios, "bitacora")


def test_migracion_16_0_agrega_el_detalle_de_auditoria():
    raiz = Path(__file__).resolve().parents[2]
    esquema = (raiz / "init.sql").read_text(encoding="utf-8").lower()
    migracion = (raiz / "scripts" / "migracion_16_0.sql").read_text(
        encoding="utf-8"
    ).lower()

    assert "detalle jsonb" in esquema
    assert "add column if not exists detalle jsonb" in migracion
    assert "grant select, insert on bitacora" in migracion


def test_migracion_20_0_coincide_con_el_esquema_del_historial():
    raiz = Path(__file__).resolve().parents[2]
    esquema = (raiz / "init.sql").read_text(encoding="utf-8").lower()
    migracion = (raiz / "scripts" / "migracion_20_0.sql").read_text(
        encoding="utf-8"
    ).lower()
    aplicador = (raiz / "scripts" / "aplicar_migracion.py").read_text(
        encoding="utf-8"
    )

    for fragmento in (
        "create table historial_busquedas",
        "consulta_normalizada text not null",
        "unique (id_usuario, consulta_normalizada)",
        "on delete cascade",
        "grant select, insert, update, delete on historial_busquedas",
    ):
        assert fragmento in esquema

    assert "create table if not exists historial_busquedas" in migracion
    assert "idx_historial_busquedas_recientes" in migracion
    assert "grant select, insert, update, delete" in migracion
    assert '"20_0": ("database_url_usuarios", "ferreteria_usuarios")' in aplicador


def test_migracion_21_0_coincide_con_el_historial_central():
    """El historial central debe existir en init.sql y en la migracion 21_0."""
    raiz = Path(__file__).resolve().parents[2]
    esquema = (raiz / "init.sql").read_text(encoding="utf-8").lower()
    migracion = (raiz / "scripts" / "migracion_21_0.sql").read_text(
        encoding="utf-8"
    ).lower()
    aplicador = (raiz / "scripts" / "aplicar_migracion.py").read_text(
        encoding="utf-8"
    )

    for fragmento in (
        "create table bitacora_busquedas",
        "consulta varchar(200) not null",
        "on delete restrict",
        "grant select, insert on bitacora_busquedas",
        "consultar_historial_busquedas_global",
    ):
        assert fragmento in esquema

    assert "create table if not exists bitacora_busquedas" in migracion
    assert "idx_bitacora_busquedas_fecha" in migracion
    assert "idx_bitacora_busquedas_usuario" in migracion
    assert "grant select, insert on bitacora_busquedas" in migracion
    assert "consultar_historial_busquedas_global" in migracion
    assert '"21_0": ("database_url_usuarios", "ferreteria_usuarios")' in aplicador


def test_migracion_22_0_coincide_con_el_chat_privado():
    raiz = Path(__file__).resolve().parents[2]
    esquema = (raiz / "init.sql").read_text(encoding="utf-8").lower()
    migracion = (raiz / "scripts" / "migracion_22_0.sql").read_text(
        encoding="utf-8"
    ).lower()
    aplicador = (raiz / "scripts" / "aplicar_migracion.py").read_text(
        encoding="utf-8"
    )

    for fragmento in (
        "create table chat_conversaciones",
        "create table chat_mensajes",
        "on delete cascade",
        "grant select, insert, update, delete on chat_conversaciones",
        "grant select, insert, update, delete on chat_mensajes",
    ):
        assert fragmento in esquema

    assert "create table if not exists chat_conversaciones" in migracion
    assert "create table if not exists chat_mensajes" in migracion
    assert "idx_chat_conversaciones_usuario" in migracion
    assert "idx_chat_mensajes_conversacion" in migracion
    assert '"22_0": ("database_url_usuarios", "ferreteria_usuarios")' in aplicador


def test_migracion_24_0_registra_el_permiso_de_estadisticas_de_ventas():
    raiz = Path(__file__).resolve().parents[2]
    esquema = (raiz / "init.sql").read_text(encoding="utf-8").lower()
    migracion = (raiz / "scripts" / "migracion_24_0.sql").read_text(
        encoding="utf-8"
    ).lower()
    aplicador = (raiz / "scripts" / "aplicar_migracion.py").read_text(
        encoding="utf-8"
    )

    permiso = "estadisticas:ventas:consultar"
    assert permiso in esquema
    assert permiso in migracion
    assert "lower(r.nombre) = 'admin'" in migracion
    assert "lower(r.nombre) = 'ventas'" not in migracion
    assert '"24_0": ("database_url_usuarios", "ferreteria_usuarios")' in aplicador


def test_migracion_25_0_crea_preferencia_personal_de_estadisticas():
    raiz = Path(__file__).resolve().parents[2]
    esquema = (raiz / "init.sql").read_text(encoding="utf-8").lower()
    migracion = (raiz / "scripts" / "migracion_25_0.sql").read_text(
        encoding="utf-8"
    ).lower()
    aplicador = (raiz / "scripts" / "aplicar_migracion.py").read_text(
        encoding="utf-8"
    )

    for sql in (esquema, migracion):
        assert "create table" in sql
        assert "preferencias_estadisticas_ventas" in sql
        assert "on delete cascade" in sql
        assert "fecha_hasta - fecha_desde <= 3660" in sql
        assert "grant select, insert, update" in sql
    assert '"25_0": ("database_url_usuarios", "ferreteria_usuarios")' in aplicador


def test_migracion_31_0_persiste_marca_administrativa_del_chat():
    raiz = Path(__file__).resolve().parents[2]
    esquema = (raiz / "init.sql").read_text(encoding="utf-8").lower()
    migracion = (raiz / "scripts" / "migracion_31_0.sql").read_text(
        encoding="utf-8"
    ).lower()
    aplicador = (raiz / "scripts" / "aplicar_migracion.py").read_text(
        encoding="utf-8"
    )

    declaracion = "modo_administrativo boolean not null default false"
    assert declaracion in esquema
    assert (
        "add column if not exists modo_administrativo "
        "boolean not null default false"
    ) in migracion
    assert '"31_0": ("database_url_usuarios", "ferreteria_usuarios")' in aplicador


def test_migracion_17_0_agrega_la_ubicacion_del_producto():
    """El visor necesita saber la pagina (PDF) o la hoja/fila (XLSX)."""
    raiz = Path(__file__).resolve().parents[2]
    esquema = (raiz / "init.sql").read_text(encoding="utf-8").lower()
    migracion = (raiz / "scripts" / "migracion_17_0.sql").read_text(
        encoding="utf-8"
    ).lower()

    assert "origen_ubicacion jsonb" in esquema
    assert "add column if not exists origen_ubicacion jsonb" in migracion
    assert "grant select, insert, update on productos" in migracion


def test_roles_admin_y_ventas_sembrados(usuarios):
    with usuarios.cursor() as cur:
        cur.execute("SELECT nombre FROM rol")
        roles = {fila[0] for fila in cur.fetchall()}

    assert {"admin", "ventas"} <= roles


# ---------------------------------------------------------------------
# Reglas de negocio de productos
# ---------------------------------------------------------------------

def test_valores_por_defecto_de_producto(rag):
    with rag.cursor() as cur:
        cur.execute(
            """
            INSERT INTO productos (nombre, precio)
            VALUES ('Martillo de prueba', 12.50)
            RETURNING "iva", descuentos, stock
            """
        )
        iva, descuentos, stock = cur.fetchone()

    assert str(iva) == "16.00"
    assert str(descuentos) == "0.00"
    assert stock == 0


def test_iva_distinto_de_16_es_rechazado(rag):
    with rag.cursor() as cur:
        with pytest.raises(errors.CheckViolation):
            cur.execute(
                """
                INSERT INTO productos (nombre, precio, "iva")
                VALUES ('Producto IVA invalido', 10.00, 21.00)
                """
            )


def test_precio_negativo_es_rechazado(rag):
    with rag.cursor() as cur:
        with pytest.raises(errors.CheckViolation):
            cur.execute(
                """
                INSERT INTO productos (nombre, precio)
                VALUES ('Producto con precio negativo', -1.00)
                """
            )


def test_stock_negativo_es_rechazado(rag):
    with rag.cursor() as cur:
        with pytest.raises(errors.CheckViolation):
            cur.execute(
                """
                INSERT INTO productos (nombre, precio, stock)
                VALUES ('Producto con stock negativo', 5.00, -1)
                """
            )


def test_codigo_de_producto_es_unico(rag):
    with rag.cursor() as cur:
        cur.execute(
            "INSERT INTO productos (codigo, nombre, precio) VALUES ('SKU-1', 'A', 1.00)"
        )
        with pytest.raises(errors.UniqueViolation):
            cur.execute(
                "INSERT INTO productos (codigo, nombre, precio) VALUES ('SKU-1', 'B', 2.00)"
            )


def test_migracion_7_0_coincide_con_init_sql():
    raiz = Path(__file__).resolve().parents[2]
    esquema = (raiz / "init.sql").read_text(encoding="utf-8").lower()
    migracion = (raiz / "scripts" / "migracion_7_0.sql").read_text(
        encoding="utf-8"
    ).lower()

    for fragmento in (
        "plazo_entrega_dias",
        "punto_reorden",
        "modelo_embedding",
        "producto_proveedor",
        "historial_precios",
        "compras",
        "detalle_compra",
        "evaluacion_proveedor",
        "stock_movimientos",
        "configuracion_stock",
        "producto_alias",
        "tasa_cambio",
    ):
        assert fragmento in esquema, f"init.sql no define {fragmento}"
        assert fragmento in migracion, f"la migracion 7_0 no define {fragmento}"


def test_migracion_8_0_completa_proveedor_desde_archivo_sin_adivinar():
    raiz = Path(__file__).resolve().parents[2]
    migracion = (raiz / "scripts" / "migracion_8_0.sql").read_text(
        encoding="utf-8"
    ).lower()

    assert "update productos as producto" in migracion
    assert "from archivos_subidos as archivo" in migracion
    assert "producto.id_archivo = archivo.id_archivo" in migracion
    assert "producto.id_proveedor is null" in migracion
    assert "archivo.id_proveedor is not null" in migracion
    assert "descripcion_vectorial = null" in migracion
    assert "modelo_embedding = null" in migracion
    assert "vectorizado_en = null" in migracion


def test_migracion_11_0_retira_la_columna_heredada_de_markdown():
    raiz = Path(__file__).resolve().parents[2]
    esquema = (raiz / "init.sql").read_text(encoding="utf-8").lower()
    migracion = (raiz / "scripts" / "migracion_11_0.sql").read_text(
        encoding="utf-8"
    ).lower()

    # El diseno actual no guarda Markdown: el ETL es local y persiste los
    # campos comerciales directamente en PostgreSQL.
    assert "contenido_markdown" not in esquema
    assert "alter table archivos_subidos" in migracion
    assert "drop column if exists contenido_markdown" in migracion
    # No se generan ni se esperan archivos Markdown en disco.
    assert "markdown/<id_archivo>.md" not in migracion


def test_migracion_13_0_coincide_con_init_sql():
    """La previsualizacion diferida necesita su columna desde el volumen nuevo.

    Sin ``token_confirmacion`` la carga falla al registrar la previsualizacion
    aunque la extraccion del archivo sea correcta.
    """
    raiz = Path(__file__).resolve().parents[2]
    esquema = (raiz / "init.sql").read_text(encoding="utf-8").lower()
    migracion = (raiz / "scripts" / "migracion_13_0.sql").read_text(
        encoding="utf-8"
    ).lower()

    assert "token_confirmacion uuid unique" in esquema
    assert "token_confirmacion uuid unique" in migracion
    # El token lo genera la previsualizacion; no debe rellenarse solo.
    assert "default gen_random_uuid()" not in esquema
    assert "default gen_random_uuid()" not in migracion
    # La cancelacion de una previsualizacion marca el catalogo como rechazado.
    assert "'rechazado'" in esquema
    assert "'rechazado'" in migracion
    assert "idx_archivos_token_pendiente" in esquema
    assert "idx_archivos_token_pendiente" in migracion


# ---------------------------------------------------------------------
# Bitacora: inmutabilidad y auditoria
# ---------------------------------------------------------------------

def test_bitacora_admite_usuario_nulo_para_login_fallido(usuarios):
    with usuarios.cursor() as cur:
        cur.execute(
            """
            INSERT INTO bitacora (accion, ip, modulo)
            VALUES ('Login fallido: usuario inexistente', '127.0.0.1', 'auth')
            RETURNING id_bitacora
            """
        )
        assert cur.fetchone()[0] is not None


def test_bitacora_rechaza_update(usuarios):
    id_usuario = _crear_usuario(usuarios)
    with usuarios.cursor() as cur:
        cur.execute(
            "INSERT INTO bitacora (id_usuario, accion, modulo) "
            "VALUES (%s, 'Consulta de inventario', 'inventario')",
            (id_usuario,),
        )
        with pytest.raises(errors.RaiseException):
            cur.execute("UPDATE bitacora SET accion = 'alterado'")


def test_bitacora_rechaza_delete(usuarios):
    id_usuario = _crear_usuario(usuarios)
    with usuarios.cursor() as cur:
        cur.execute(
            "INSERT INTO bitacora (id_usuario, accion, modulo) "
            "VALUES (%s, 'Consulta de permisos', 'auth')",
            (id_usuario,),
        )
        with pytest.raises(errors.RaiseException):
            cur.execute("DELETE FROM bitacora")


def test_bitacora_rechaza_truncate(usuarios):
    with usuarios.cursor() as cur:
        with pytest.raises(errors.RaiseException):
            cur.execute("TRUNCATE bitacora")


def test_bitacora_no_borra_auditoria_al_eliminar_usuario(usuarios):
    with usuarios.cursor() as cur:
        cur.execute(
            """
            SELECT confdeltype FROM pg_constraint
            WHERE conname = 'fk_bitacora_usuario'
            """
        )
        fila = cur.fetchone()

    assert fila is not None, "Falta la llave foranea de bitacora hacia usuarios"
    assert fila[0] == "r", "La FK debe ser ON DELETE RESTRICT"
