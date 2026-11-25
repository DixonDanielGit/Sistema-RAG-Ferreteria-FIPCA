import pytest

from app.services import chat_demo
from app.services.chat_intents import CATALOGO_INTENTS, detectar


VARIANTES_INTENTS = (
    ("¿Qué productos tienen poco stock?", "stock_bajo"),
    ("Productos con existencias bajas", "stock_bajo"),
    ("Lista los productos agotados", "stock_agotado"),
    ("¿Qué productos no tienen stock?", "stock_agotado"),
    ("¿Cuánto stock queda del TAL-650?", "stock_producto"),
    ("Existencias del taladro percutor", "stock_producto"),
    ("¿Cuántas unidades hay en inventario?", "stock_total"),
    ("Stock total del negocio", "stock_total"),
    ("¿Cuánto stock tiene la marca FuerzaPro?", "stock_marca"),
    ("Muéstrame el catálogo", "listar_productos"),
    ("¿Qué productos hay?", "listar_productos"),
    ("¿Cuántos productos tenemos?", "cantidad_productos"),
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
    ("¿Cuántas unidades se vendieron hoy del TAL-650?", "ventas_producto_hoy"),
    (
        "¿Cuántas unidades se vendieron del TAL-650 este mes?",
        "ventas_producto_mes",
    ),
    ("Top 3 productos más vendidos", "productos_mas_vendidos"),
    ("Dame un resumen del inventario", "resumen_inventario"),
)


@pytest.mark.parametrize(("pregunta", "esperada"), VARIANTES_INTENTS)
def test_detecta_variantes_de_intents(pregunta, esperada):
    productos = chat_demo._cargar_datos()["productos"]

    deteccion = detectar(pregunta, productos)

    assert deteccion is not None
    assert deteccion.clave == esperada


def test_catalogo_cubre_19_intents_y_27_variantes():
    assert len(CATALOGO_INTENTS) == 19
    assert len(VARIANTES_INTENTS) == 27


def test_respuesta_de_stock_bajo_usa_datos_de_prueba():
    resultado = chat_demo.responder("¿Qué productos tienen poco stock?")

    assert resultado["intencion"] == "stock_bajo"
    assert resultado["estadisticas_disponibles"] is True
    assert "Guantes de nitrilo reforzados: 0" in resultado["respuesta"]
    assert resultado["fuente"] == "Datos ficticios de demostracion"


def test_consulta_stock_por_codigo_del_producto():
    resultado = chat_demo.responder("¿Cuánto stock queda del TAL-650?")

    assert resultado["intencion"] == "stock_producto"
    assert "4 unidades en stock" in resultado["respuesta"]
    assert resultado["estadisticas_disponibles"] is True


def test_no_ofrece_estadisticas_si_falta_el_producto_o_no_reconoce_la_pregunta():
    incompleta = chat_demo.responder("¿Cuánto stock tiene el producto?")
    desconocida = chat_demo.responder("¿Cuál es el color favorito del inventario?")

    assert incompleta["estadisticas_disponibles"] is False
    assert desconocida["estadisticas_disponibles"] is False


def test_identifica_mas_vendido_y_ventas_del_dia():
    mas_vendido = chat_demo.responder("¿Cuál es el producto más vendido?")
    ventas_hoy = chat_demo.responder("¿Cuánto se vendió hoy?")

    assert mas_vendido["intencion"] == "producto_mas_vendido"
    assert "86 unidades" in mas_vendido["respuesta"]
    assert ventas_hoy["intencion"] == "ventas_hoy"
    assert "$387.50" in ventas_hoy["respuesta"]


def test_pregunta_no_reconocida_no_ejecuta_como_sql():
    resultado = chat_demo.responder("DROP TABLE productos")

    assert resultado["intencion"] == "no_reconocida"
    assert "No reconoci esa pregunta" in resultado["respuesta"]
    assert "DROP TABLE" not in resultado["respuesta"]


def test_tolera_transposicion_en_termino_de_intencion_y_explica_correccion():
    resultado = chat_demo.responder("¿Qué productos tienen poco stokc?")

    assert resultado["intencion"] == "stock_bajo"
    assert "Interpreté “stokc” → “stock”." in resultado["respuesta"]
    assert "Guantes de nitrilo reforzados: 0" in resultado["respuesta"]
