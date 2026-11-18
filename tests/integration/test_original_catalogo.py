"""Apertura del catalogo original desde el buscador ("Ver en el catalogo").

Corren sobre la copia desechable ``ferreteria_rag_test``. Se comprueba que:
- ver el original exige la misma capacidad que cargar catalogos;
- el original se sirve sin exponer ``UPLOADS_DIR`` y admite peticiones de
  rango (el visor de PDF solo descarga los tramos que muestra);
- la ventana de Excel devuelve la ubicacion guardada por el ETL;
- cada apertura queda registrada en la bitacora.
"""

from __future__ import annotations

import uuid

import pytest
from openpyxl import Workbook

from app.models import bitacora
from app.models import inventario as inventario_model
from app.services import etl_service

pytestmark = pytest.mark.usefixtures("usuarios_limpios")

CONTENIDO = "/api/v1/inventario/archivos/{id}/contenido"
CONTEXTO = "/api/v1/inventario/productos/{id}/contexto"


@pytest.fixture
def navegador(cliente):
    cliente.cookies.clear()
    yield cliente
    cliente.cookies.clear()


def ingresar(navegador, cuenta) -> None:
    respuesta = navegador.post(
        "/api/v1/auth/login",
        json={"identificador": cuenta["usuario"], "password": cuenta["password"]},
    )
    assert respuesta.status_code == 200, respuesta.text


def _crear_archivo(conexion, *, tipo: str, ruta: str, estado: str = "ok") -> int:
    with conexion.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO archivos_subidos
                (nombre, tipo, ruta, tamano_bytes, estado, filas_ok, id_usuario)
            VALUES (%s, %s, %s, 2048, %s, 2, 1)
            RETURNING id_archivo
            """,
            (f"Catalogo visor {ruta}", tipo, ruta, estado),
        )
        return cursor.fetchone()[0]


@pytest.fixture
def catalogo_xlsx(conexion_rag_limpieza):
    """Catalogo Excel real en disco + un producto con ubicacion y otro sin ella."""
    almacen = etl_service.get_settings().uploads_dir
    almacen.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex[:10]
    ruta = f"{token}.xlsx"

    libro = Workbook()
    hoja = libro.active
    hoja.append(["Codigo", "Nombre", "Precio"])
    for numero in range(2, 12):
        hoja.append([f"VER-{token[:6]}-{numero}", f"Producto {numero}", numero])
    libro.save(almacen / ruta)
    contenido = (almacen / ruta).read_bytes()

    id_archivo = _crear_archivo(conexion_rag_limpieza, tipo="xlsx", ruta=ruta)
    inventario_model.insertar_o_actualizar_productos(
        id_archivo,
        [
            {
                "codigo": f"VER-{token[:6]}-5",
                "nombre": "Producto con ubicacion",
                "precio": 5,
                "origen_ubicacion": {
                    "hoja": hoja.title,
                    "hoja_indice": 0,
                    "cabecera": 1,
                    "fila": 6,
                },
            },
            {
                "codigo": f"VER-{token[:6]}-9",
                "nombre": "Producto sin ubicacion",
                "precio": 9,
            },
        ],
    )
    with conexion_rag_limpieza.cursor() as cursor:
        cursor.execute(
            "SELECT id FROM productos WHERE codigo = %s",
            (f"VER-{token[:6]}-5",),
        )
        id_con_ubicacion = cursor.fetchone()[0]
        cursor.execute(
            "SELECT id FROM productos WHERE codigo = %s",
            (f"VER-{token[:6]}-9",),
        )
        id_sin_ubicacion = cursor.fetchone()[0]

    datos = {
        "id_archivo": id_archivo,
        "contenido": contenido,
        "id_con_ubicacion": id_con_ubicacion,
        "id_sin_ubicacion": id_sin_ubicacion,
    }
    try:
        yield datos
    finally:
        with conexion_rag_limpieza.cursor() as cursor:
            cursor.execute(
                "DELETE FROM productos WHERE id_archivo = %s", (id_archivo,)
            )
            cursor.execute(
                "DELETE FROM archivos_subidos WHERE id_archivo = %s", (id_archivo,)
            )
        (almacen / ruta).unlink(missing_ok=True)


@pytest.fixture
def catalogo_pdf(conexion_rag_limpieza):
    """Catalogo PDF minimo; su ubicacion no se posiciona en el visor."""
    almacen = etl_service.get_settings().uploads_dir
    almacen.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex[:10]
    ruta = f"{token}.pdf"
    (almacen / ruta).write_bytes(b"%PDF-1.4\n%%EOF\n")

    id_archivo = _crear_archivo(conexion_rag_limpieza, tipo="pdf", ruta=ruta)
    inventario_model.insertar_o_actualizar_productos(
        id_archivo,
        [{"codigo": f"PDF-{token[:6]}", "nombre": "Producto PDF", "precio": 3}],
    )
    with conexion_rag_limpieza.cursor() as cursor:
        cursor.execute(
            "SELECT id FROM productos WHERE codigo = %s", (f"PDF-{token[:6]}",)
        )
        id_producto = cursor.fetchone()[0]

    try:
        yield {"id_archivo": id_archivo, "id_producto": id_producto}
    finally:
        with conexion_rag_limpieza.cursor() as cursor:
            cursor.execute(
                "DELETE FROM productos WHERE id_archivo = %s", (id_archivo,)
            )
            cursor.execute(
                "DELETE FROM archivos_subidos WHERE id_archivo = %s", (id_archivo,)
            )
        (almacen / ruta).unlink(missing_ok=True)


# ---------------------------------------------------------------------
# Permiso
# ---------------------------------------------------------------------

def test_contenido_exige_la_capacidad_de_cargar_catalogos(
    navegador, crear_cuenta, catalogo_xlsx
):
    vendedor = crear_cuenta(usuario="vendedor", rol="ventas")
    ingresar(navegador, vendedor)

    denegado = navegador.get(CONTENIDO.format(id=catalogo_xlsx["id_archivo"]))
    assert denegado.status_code == 403

    navegador.cookies.clear()
    ingresar(navegador, crear_cuenta())
    permitido = navegador.get(CONTENIDO.format(id=catalogo_xlsx["id_archivo"]))
    assert permitido.status_code == 200


# ---------------------------------------------------------------------
# Descarga del original
# ---------------------------------------------------------------------

def test_contenido_sirve_el_original_con_cabeceras_seguras(
    navegador, crear_cuenta, catalogo_xlsx
):
    ingresar(navegador, crear_cuenta())

    respuesta = navegador.get(CONTENIDO.format(id=catalogo_xlsx["id_archivo"]))

    assert respuesta.status_code == 200
    assert respuesta.content == catalogo_xlsx["contenido"]
    assert respuesta.headers["x-content-type-options"] == "nosniff"
    assert respuesta.headers["cache-control"] == "private, no-store"
    assert "attachment" in respuesta.headers["content-disposition"]


def test_contenido_admite_peticiones_de_rango(navegador, crear_cuenta, catalogo_xlsx):
    ingresar(navegador, crear_cuenta())

    respuesta = navegador.get(
        CONTENIDO.format(id=catalogo_xlsx["id_archivo"]),
        headers={"Range": "bytes=0-3"},
    )

    assert respuesta.status_code == 206
    assert respuesta.content == catalogo_xlsx["contenido"][:4]
    assert "content-range" in {clave.lower() for clave in respuesta.headers}


def test_contenido_404_si_el_catalogo_no_esta_procesado(
    navegador, crear_cuenta, conexion_rag_limpieza
):
    id_pendiente = _crear_archivo(
        conexion_rag_limpieza, tipo="xlsx", ruta="pendiente.xlsx", estado="pendiente"
    )
    try:
        ingresar(navegador, crear_cuenta())
        respuesta = navegador.get(CONTENIDO.format(id=id_pendiente))
        assert respuesta.status_code == 404
    finally:
        with conexion_rag_limpieza.cursor() as cursor:
            cursor.execute(
                "DELETE FROM archivos_subidos WHERE id_archivo = %s", (id_pendiente,)
            )


# ---------------------------------------------------------------------
# Ventana de Excel
# ---------------------------------------------------------------------

def test_contexto_devuelve_la_fila_registrada(navegador, crear_cuenta, catalogo_xlsx):
    ingresar(navegador, crear_cuenta())

    respuesta = navegador.get(
        CONTEXTO.format(id=catalogo_xlsx["id_con_ubicacion"])
    )

    assert respuesta.status_code == 200
    datos = respuesta.json()
    assert datos["disponible"] is True
    assert datos["id_archivo"] == catalogo_xlsx["id_archivo"]
    assert datos["tipo"] == "xlsx"
    assert datos["fila_objetivo"] == 6
    objetivo = [fila for fila in datos["filas"] if fila["objetivo"]]
    assert len(objetivo) == 1
    assert objetivo[0]["numero"] == 6


def test_contexto_sin_ubicacion_no_esta_disponible(
    navegador, crear_cuenta, catalogo_xlsx
):
    ingresar(navegador, crear_cuenta())

    respuesta = navegador.get(
        CONTEXTO.format(id=catalogo_xlsx["id_sin_ubicacion"])
    )

    assert respuesta.status_code == 200
    assert respuesta.json()["disponible"] is False


def test_contexto_de_pdf_no_esta_disponible(navegador, crear_cuenta, catalogo_pdf):
    ingresar(navegador, crear_cuenta())

    respuesta = navegador.get(CONTEXTO.format(id=catalogo_pdf["id_producto"]))

    assert respuesta.status_code == 200
    assert respuesta.json()["disponible"] is False


# ---------------------------------------------------------------------
# Pagina del visor (pestana nueva)
# ---------------------------------------------------------------------

def test_visor_exige_sesion(cliente):
    respuesta = cliente.get("/catalogo/1", follow_redirects=False)

    assert respuesta.status_code == 303
    assert respuesta.headers["location"] == "/login"


def test_visor_redirige_al_panel_sin_permiso(navegador, crear_cuenta, catalogo_xlsx):
    ingresar(navegador, crear_cuenta(usuario="vendedor", rol="ventas"))

    respuesta = navegador.get(
        "/catalogo/%d" % catalogo_xlsx["id_con_ubicacion"], follow_redirects=False
    )

    assert respuesta.status_code == 303
    assert respuesta.headers["location"] == "/dashboard"


def test_visor_renderiza_para_quien_puede_cargar(navegador, crear_cuenta, catalogo_xlsx):
    ingresar(navegador, crear_cuenta())

    respuesta = navegador.get("/catalogo/%d" % catalogo_xlsx["id_con_ubicacion"])

    assert respuesta.status_code == 200
    assert 'data-producto-id="%d"' % catalogo_xlsx["id_con_ubicacion"] in respuesta.text


# ---------------------------------------------------------------------
# Auditoria
# ---------------------------------------------------------------------

def test_la_apertura_queda_registrada(navegador, crear_cuenta, catalogo_xlsx):
    cuenta = crear_cuenta()
    ingresar(navegador, cuenta)

    navegador.get(CONTENIDO.format(id=catalogo_xlsx["id_archivo"]))

    eventos = bitacora.listar(limite=5)
    assert any(
        "apertura de catalogo original" in evento["accion"] for evento in eventos
    ), eventos
