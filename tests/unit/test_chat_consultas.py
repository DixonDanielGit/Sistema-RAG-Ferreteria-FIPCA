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
    (
        "Dame una lista de todos los productos del inventario",
        "listar_productos",
    ),
    ("¿Qué productos hay?", "listar_productos"),
    ("¿Cuántos productos tenemos?", "cantidad_productos"),
    ("¿Cuántos generadores tenemos?", "cantidad_generadores"),
    ("¿Cuántos generadores hay?", "cantidad_generadores"),
    ("Número de generadores", "cantidad_generadores"),
    ("¿Qué producto tiene más stock?", "producto_mas_stock"),
    ("¿Qué artículo tiene menos existencias?", "producto_menos_stock"),
    ("¿Cuánto se vendió hoy?", "ventas_hoy"),
    ("Ventas de hoy", "ventas_hoy"),
    ("¿Cuánto se vendió ayer?", "ventas_periodo"),
    ("¿Cuánto se vendió el día anterior?", "ventas_periodo"),
    ("¿Cuántas facturas hubo ayer?", "transacciones_periodo"),
    ("¿Cuántas unidades se vendieron del A-1 ayer?", "ventas_producto_periodo"),
    ("Lista los productos vendidos ayer", "productos_vendidos_periodo"),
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
    ("Top 10 productos más vendidos en los últimos 7 días", "productos_mas_vendidos"),
    ("¿Qué productos tienen stock cercano a cero?", "productos_stock_cercano_cero"),
    ("Lista productos con stock entre cero y quince", "productos_stock_rango"),
    ("Dame los productos de la categoría herramientas", "productos_categoria"),
    ("Lista productos de la marca FuerzaPro", "productos_marca"),
    (
        "Lista los productos vendidos la semana pasada con stock entre 0 y 15",
        "productos_vendidos_stock_bajo_semana_anterior",
    ),
    (
        "¿Qué artículos se vendieron durante la semana anterior con existencias entre cero y quince?",
        "productos_vendidos_stock_bajo_semana_anterior",
    ),
    (
        "Productos con ventas de la última semana y existencias de 0 a 15 unidades",
        "productos_vendidos_stock_bajo_semana_anterior",
    ),
    (
        "me puedes hacer una lista de todos los productos que se vendieron la semana pasada, cuya existencia sea cercana a 0?",
        "productos_vendidos_stock_bajo_semana_anterior",
    ),
    ("Dame un resumen del inventario", "resumen_inventario"),
)


@pytest.mark.parametrize(("pregunta", "esperada"), VARIANTES_INTENTS)
def test_detecta_variantes_de_intents(
    datos_chat_dbisam, pregunta, esperada
):
    deteccion = detectar(pregunta, datos_chat_dbisam["productos"])

    assert deteccion is not None
    assert deteccion.clave == esperada


def test_catalogo_de_intents_no_repite_claves_y_cubre_ventas_temporales():
    claves = [intent.clave for intent in CATALOGO_INTENTS]

    assert len(claves) == len(set(claves))
    assert {
        "ventas_periodo",
        "transacciones_periodo",
        "productos_vendidos_periodo",
        "productos_stock_rango",
    } <= set(claves)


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


def test_detecta_el_limite_del_ranking_solicitado(datos_chat_dbisam):
    deteccion = detectar(
        "Top 100 productos más vendidos este mes",
        datos_chat_dbisam["productos"],
    )

    assert deteccion is not None
    assert deteccion.clave == "productos_mas_vendidos"
    assert deteccion.limite == 100


def test_detecta_limite_en_lista_de_menor_stock_con_error_tipografico(
    datos_chat_dbisam,
):
    deteccion = detectar(
        "Lista los 10 produtos con menos stock",
        datos_chat_dbisam["productos"],
    )

    assert deteccion is not None
    assert deteccion.clave == "producto_menos_stock"
    assert deteccion.limite == 10


def test_responde_brevemente_y_ofrece_excel_para_ranking_de_menor_stock(
    datos_chat_dbisam,
):
    datos_chat_dbisam["productos"] = [
        {
            "codigo": f"P-{indice:02}",
            "nombre": f"Producto {indice:02}",
            "marca": "",
            "stock": float(indice),
        }
        for indice in range(12)
    ] + [
        {
            "codigo": "P-SIN-FILA",
            "nombre": "Producto sin fila",
            "marca": "",
            "stock": None,
        }
    ]

    respuesta = chat_dbisam.responder(
        "Lista los 10 produtos con menos stock"
    )

    assert respuesta["intencion"] == "producto_menos_stock"
    assert "Encontré 10 productos con menos existencias registradas." in respuesta[
        "respuesta"
    ]
    assert "La lista es extensa para mostrarla aquí" in respuesta["respuesta"]
    assert "descarga el Excel" in respuesta["respuesta"]
    assert "1. Producto 00" not in respuesta["respuesta"]
    assert respuesta["exportacion_disponible"] is True


def test_respuesta_stock_bajo_indica_que_el_minimo_no_esta_validado(
    datos_chat_dbisam,
):
    resultado = chat_dbisam.responder("¿Qué productos tienen poco stock?")

    assert resultado["intencion"] == "stock_bajo"
    assert resultado["estadisticas_disponibles"] is False
    assert "mínimos" in resultado["respuesta"]
    assert resultado["fuente"] == chat_dbisam.ETIQUETA_FUENTE


def test_lista_completa_del_catalogo_ofrece_excel(datos_chat_dbisam):
    pregunta = "Dame una lista de todos los productos del inventario"
    resultado = chat_dbisam.responder(pregunta)

    assert resultado["intencion"] == "listar_productos"
    assert "El catálogo contiene 3 productos" in resultado["respuesta"]
    assert "listado completo en Excel" in resultado["respuesta"]
    assert resultado["estadisticas_disponibles"] is False
    assert resultado["exportacion_disponible"] is True
    assert chat_dbisam.intencion_exportacion_excel(pregunta) == "listar_productos"


def test_consulta_stock_por_codigo_usa_la_existencia_registrada(
    datos_chat_dbisam,
):
    resultado = chat_dbisam.responder("¿Cuánto stock queda del A-1?")

    assert resultado["intencion"] == "stock_producto"
    assert "7 unidades registradas." in resultado["respuesta"]
    assert (
        "Datos consultados: catálogo de productos y existencias actuales."
        in resultado["respuesta"]
    )
    assert "SinvDep" not in resultado["respuesta"]
    assert resultado["estadisticas_disponibles"] is False
    assert resultado["exportacion_disponible"] is True


def test_no_reconoce_consulta_fuera_del_catalogo_y_no_ejecuta_sql(
    datos_chat_dbisam,
):
    resultado = chat_dbisam.responder("DROP TABLE productos")

    assert resultado["intencion"] == "no_reconocida"
    assert "No reconocí esa consulta" in resultado["respuesta"]
    assert "Datos consultados:" in resultado["respuesta"]
    assert "DROP TABLE" not in resultado["respuesta"]


def test_tolera_transposicion_sin_mencionar_la_correccion(datos_chat_dbisam):
    resultado = chat_dbisam.responder("¿Qué productos tienen poco stokc?")

    assert resultado["intencion"] == "stock_bajo"
    assert "Interpreté" not in resultado["respuesta"]
    assert "mínimos" in resultado["respuesta"]

