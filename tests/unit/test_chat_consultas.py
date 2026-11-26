"""Pruebas de intents de inventario sobre el origen DBISAM."""

import pytest

from app.services import chat_dbisam
from app.services.chat_intents import CATALOGO_INTENTS, detectar


VARIANTES_INTENTS = (
    ("¿Qué productos tienen poco stock?", "stock_bajo"),
    ("Productos con existencias bajas", "stock_bajo"),
    ("Lista los productos agotados", "stock_agotado"),
    ("¿Qué productos no tienen stock?", "stock_agotado"),
    ("¿Cuánto stock queda del A-1?", "stock_producto"),
    ("Existencias del martillo", "stock_producto"),
    ("¿Cuántas unidades hay en inventario?", "stock_total"),
    ("Stock total del negocio", "stock_total"),
    ("¿Cuánto stock hay de tornillos?", "stock_categoria"),
    ("Stock de tornillo", "stock_categoria"),
    ("¿Cuánto stock tiene la marca FuerzaPro?", "stock_marca"),
    ("Muéstrame el catálogo", "listar_productos"),
    ("¿Qué productos hay?", "listar_productos"),
    ("¿Cuántos productos tenemos?", "cantidad_productos"),
    ("¿Cuántos generadores tenemos?", "cantidad_generadores"),
    ("¿Cuántos generadores hay?", "cantidad_generadores"),
    ("Número de generadores", "cantidad_generadores"),
    ("¿Qué producto tiene más stock?", "producto_mas_stock"),
    ("¿Qué artículo tiene menos existencias?", "producto_menos_stock"),
    ("¿Cuánto se vendió hoy?", "ventas_hoy"),
    ("Ventas de hoy", "ventas_hoy"),
    ("¿Cuántas facturas hubo hoy?", "transacciones_hoy"),
    ("¿Cuánto vendimos este mes?", "ventas_mes"),
    ("Total facturado del mes", "ventas_mes"),
    ("¿Cuántas transacciones este mes?", "transacciones_mes"),
    ("¿Cuál fue el producto más vendido?", "producto_mas_vendido"),
    ("¿Qué se vendió más?", "producto_mas_vendido"),
    ("¿Cuál fue el menos vendido?", "producto_menos_vendido"),
    ("¿Cuántas unidades se vendieron hoy del A-1?", "ventas_producto_hoy"),
    (
        "¿Cuántas unidades se vendieron del A-1 este mes?",
        "ventas_producto_mes",
    ),
    ("Top 3 productos más vendidos", "productos_mas_vendidos"),
    ("Dame un resumen del inventario", "resumen_inventario"),
)


@pytest.mark.parametrize(("pregunta", "esperada"), VARIANTES_INTENTS)
def test_detecta_variantes_de_intents(
    datos_chat_dbisam, pregunta, esperada
):
    deteccion = detectar(pregunta, datos_chat_dbisam["productos"])

    assert deteccion is not None
    assert deteccion.clave == esperada


def test_catalogo_cubre_21_intents_y_32_variantes():
    assert len(CATALOGO_INTENTS) == 21
    assert len(VARIANTES_INTENTS) == 32


def test_detecta_la_categoria_solicitada_en_consulta_de_stock(
    datos_chat_dbisam,
):
    deteccion = detectar(
        "¿Cuánto stock hay de tornillos?",
        datos_chat_dbisam["productos"],
    )

    assert deteccion is not None
    assert deteccion.clave == "stock_categoria"
    assert deteccion.categoria == "tornillos"


def test_respuesta_stock_bajo_indica_que_el_minimo_no_esta_validado(
    datos_chat_dbisam,
):
    resultado = chat_dbisam.responder("¿Qué productos tienen poco stock?")

    assert resultado["intencion"] == "stock_bajo"
    assert resultado["estadisticas_disponibles"] is False
    assert "mínimos" in resultado["respuesta"]
    assert resultado["fuente"] == chat_dbisam.ETIQUETA_FUENTE


def test_consulta_stock_por_codigo_usa_la_existencia_registrada(
    datos_chat_dbisam,
):
    resultado = chat_dbisam.responder("¿Cuánto stock queda del A-1?")

    assert resultado["intencion"] == "stock_producto"
    assert "7 unidades registradas en SinvDep" in resultado["respuesta"]
    assert resultado["estadisticas_disponibles"] is True


def test_ventas_se_reconocen_pero_no_se_inventan(datos_chat_dbisam):
    resultado = chat_dbisam.responder("¿Cuánto se vendió hoy?")

    assert resultado["intencion"] == "ventas_hoy"
    assert "todavía no están disponibles" in resultado["respuesta"]
    assert resultado["estadisticas_disponibles"] is False


def test_no_reconoce_consulta_fuera_del_catalogo_y_no_ejecuta_sql(
    datos_chat_dbisam,
):
    resultado = chat_dbisam.responder("DROP TABLE productos")

    assert resultado["intencion"] == "no_reconocida"
    assert "No reconocí esa consulta" in resultado["respuesta"]
    assert "DROP TABLE" not in resultado["respuesta"]


def test_tolera_transposicion_y_explica_la_correccion(datos_chat_dbisam):
    resultado = chat_dbisam.responder("¿Qué productos tienen poco stokc?")

    assert resultado["intencion"] == "stock_bajo"
    assert "Interpreté “stokc” → “stock”." in resultado["respuesta"]

