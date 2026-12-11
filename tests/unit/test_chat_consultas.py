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
    (
        "NECESITO LOS GENERADORES ELECTRICOS QUE ESTAN DISPONIBLESEN "
        "LOS CATALOGOSCARGADOS Y MELOSEXPORTES A EXCEL",
        "productos_generadores",
    ),
    ("¿Qué producto tiene más stock?", "producto_mas_stock"),
    ("¿Qué artículo tiene menos existencias?", "producto_menos_stock"),
    ("¿Cuánto se vendió hoy?", "ventas_hoy"),
    ("Ventas de hoy", "ventas_hoy"),
    ("¿Cuánto se vendió esta mañana?", "ventas_hoy"),
    ("¿Cuánto se vendió ayer?", "ventas_periodo"),
    ("¿Cuánto se vendió el día anterior?", "ventas_periodo"),
    ("Ventas del día 25/11/26", "ventas_periodo"),
    ("¿Cuántas facturas hubo ayer?", "transacciones_periodo"),
    (
        "¿Cuántas ventas hubo EL MES DE NOVIEMBRE DE 2026?",
        "transacciones_mes",
    ),
    ("¿Cuántas ventas hubo el mes pasado?", "transacciones_mes"),
    ("¿Cuántas unidades se vendieron del A-1 ayer?", "ventas_producto_periodo"),
    ("Lista los productos vendidos ayer", "productos_vendidos_periodo"),
    ("¿Cuántas facturas hubo hoy?", "transacciones_hoy"),
    ("¿Cuánto vendimos este mes?", "ventas_mes"),
    ("¿Cuánto se vendió el pasado mes?", "ventas_mes"),
    ("¿Cuánto se vendió los últimos 3 meses?", "ventas_periodo"),
    ("Total facturado del mes", "ventas_mes"),
    ("¿Cuántas transacciones este mes?", "transacciones_mes"),
    ("¿Cuál fue el producto más vendido?", "producto_mas_vendido"),
    (
        "ME PUEDES DECIR CUAL ES EL PRODUCTO MÁS VENBNDIDO DEL ULTIMO AÑO?",
        "producto_mas_vendido",
    ),
    ("VENTAS EN BOLIVARES DEL 8 DE DICIENBRE", "ventas_periodo"),
    (
        "¿Cuánto se ha vendido desde el 08 de diciembre hasta ayer 10 de diciembre?",
        "ventas_periodo",
    ),
    ("¿Y el segundo más vendido?", "producto_segundo_mas_vendido"),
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
    (
        "Me puedes hacer una lista con los productos vendidos el 27/11/26 y cuya existencia sea igual o cercana a 0?",
        "productos_vendidos_stock_periodo",
    ),
    (
        "Lista los productos vendidos el 27 de noviembre de 26 con existencia cercana a cero",
        "productos_vendidos_stock_periodo",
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


@pytest.mark.parametrize(
    ("pregunta", "esperada"),
    (
        ("¿Qué categoría vende más?", "categoria_mas_vendida"),
        (
            "¿Cómo se comparan las ventas con el mes pasado?",
            "comparacion_ventas_periodos",
        ),
        ("Top 5 más vendidos del mes", "productos_mas_vendidos"),
        ("¿Cuál fue la venta más alta del mes?", "venta_mas_alta_periodo"),
        ("¿Cuánto se vendió los últimos 500 días?", "ventas_periodo"),
    ),
)
def test_detecta_analitica_y_ranking_en_lenguaje_natural(
    datos_chat_dbisam, pregunta, esperada
):
    deteccion = detectar(pregunta, datos_chat_dbisam["productos"])

    assert deteccion is not None
    assert deteccion.clave == esperada


def test_limita_consultas_a_365_dias():
    with pytest.raises(chat_dbisam.ConsultaPeriodoInvalida, match="365 días"):
        chat_dbisam._limite_dias("¿Cuánto se vendió los últimos 500 días?")


def test_consulta_de_codigo_desconocido_no_se_convierte_en_categoria(
    datos_chat_dbisam,
):
    deteccion = detectar(
        "¿Cuánto stock hay del código XYZ-999?",
        datos_chat_dbisam["productos"],
    )

    assert deteccion is not None
    assert deteccion.clave == "stock_producto"
    assert deteccion.codigo_buscado == "XYZ-999"


def test_consulta_con_error_tipografico_recupera_producto(
    datos_chat_dbisam,
):
    deteccion = detectar(
        "¿Cuánto stock hay de martiyo?",
        datos_chat_dbisam["productos"],
    )

    assert deteccion is not None
    assert deteccion.clave == "stock_producto"
    assert deteccion.producto["codigo"] == "A-1"


def test_consulta_multiple_conserva_faceta_precio(datos_chat_dbisam):
    deteccion = detectar(
        "Cemento: precio, stock y ventas de ayer",
        datos_chat_dbisam["productos"],
    )

    assert deteccion is not None
    assert deteccion.clave == "consulta_multiple_producto"
    assert deteccion.subintenciones == ("precio", "stock", "ventas")


def test_esta_manana_no_se_confunde_con_nombre_de_producto_cercano():
    productos = [
        {
            "codigo": "M-1",
            "nombre": "Manguera manual",
            "categoria": "Ferretería",
        }
    ]

    deteccion = detectar("¿Cuánto se vendió esta mañana?", productos)

    assert deteccion is not None
    assert deteccion.clave == "ventas_hoy"
    assert deteccion.producto is None


def test_esta_manana_admite_consulta_de_producto_explicito():
    productos = [
        {
            "codigo": "A-1",
            "nombre": "Martillo",
            "categoria": "Herramientas",
        }
    ]

    deteccion = detectar(
        "¿Cuántas unidades se vendieron del A-1 esta mañana?",
        productos,
    )

    assert deteccion is not None
    assert deteccion.clave == "ventas_producto_hoy"
    assert deteccion.producto is not None
    assert deteccion.producto["codigo"] == "A-1"


@pytest.mark.parametrize(
    ("pregunta", "esperada"),
    (
        ("¿Qué productos no se vendieron en 90 días?", "productos_sin_ventas_periodo"),
        ("¿Cuáles son los proveedores registrados?", "proveedores_lista"),
        ("¿Quién es el proveedor del taladro?", "proveedor_producto"),
        ("¿Cuánto compramos este mes?", "compras_periodo"),
    ),
)
def test_consultas_con_listas_habilitan_exportacion_excel(
    datos_chat_dbisam, pregunta, esperada
):
    assert chat_dbisam.intencion_exportacion_excel(pregunta) == esperada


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


def test_detecta_ventas_de_grupo_de_productos_con_fecha_corta():
    productos = [
        {
            "codigo": "TL-1",
            "nombre": "Tubo laminado galvanizado 1",
            "categoria": "Tubería",
        },
        {
            "codigo": "TL-2",
            "nombre": "Tubo laminado galvanizado 2",
            "categoria": "Tubería",
        },
        {
            "codigo": "PVC-1",
            "nombre": "Tubo PVC 1",
            "categoria": "Tubería",
        },
    ]

    deteccion = detectar(
        "NECESITO LAS VENTAS DE TUBOS LAMINADOS DEL DIA 25/11/26",
        productos,
    )

    assert deteccion is not None
    assert deteccion.clave == "productos_vendidos_periodo"
    assert deteccion.filtro_producto == "tubos laminados"
    assert [producto["codigo"] for producto in deteccion.productos] == [
        "TL-1",
        "TL-2",
    ]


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


def test_lista_generadores_electricos_ofrece_excel(datos_chat_dbisam):
    datos_chat_dbisam["productos"] = [
        {
            "codigo": "GE-1",
            "nombre": "Generador eléctrico 5 kW",
            "categoria": "Equipos",
            "marca": "FuerzaPro",
            "stock": 2.0,
        },
        {
            "codigo": "GG-1",
            "nombre": "Generador a gasolina",
            "categoria": "Equipos",
            "marca": "OtraMarca",
            "stock": 1.0,
        },
        {
            "codigo": "ME-1",
            "nombre": "Motor eléctrico",
            "categoria": "Equipos",
            "marca": "OtraMarca",
            "stock": None,
        },
    ]
    pregunta = (
        "NECESITO LOS GENERADORES ELECTRICOS QUE ESTAN DISPONIBLESEN "
        "LOS CATALOGOSCARGADOS Y MELOSEXPORTES A EXCEL"
    )

    resultado = chat_dbisam.responder(pregunta)

    assert resultado["intencion"] == "productos_generadores"
    assert "Encontré 1 producto del catálogo de generadores eléctricos" in (
        resultado["respuesta"]
    )
    assert "una fila faltante no confirma stock cero" in resultado["respuesta"]
    assert "Puedes descargar el listado en Excel." in resultado["respuesta"]
    assert resultado["exportacion_disponible"] is True
    assert (
        chat_dbisam.intencion_exportacion_excel(pregunta)
        == "productos_generadores"
    )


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


@pytest.mark.parametrize(
    ("pregunta", "esperada"),
    (
        ("¿Qué productos están por agotarse?", "productos_stock_cercano_cero"),
        ("¿Qué productos se agotaron?", "stock_agotado"),
        (
            "¿Qué productos quedan con pocas unidades?",
            "productos_stock_cercano_cero",
        ),
        ("¿Cuáles son los productos de FuerzaPro?", "productos_marca"),
        ("¿Qué productos vende FuerzaPro?", "productos_marca"),
        ("¿Cuál es la categoría del martillo?", "categoria_producto"),
        ("¿Cuál es la marca del martillo?", "marca_producto"),
        ("¿Qué productos tienen IVA?", "productos_iva"),
        ("código A-1", "consultar_producto"),
        ("A-1", "consultar_producto"),
        ("¿Cuál es el promedio de ventas por día?", "ticket_promedio_periodo"),
        ("ingresos de ayer", "ventas_periodo"),
        ("¿Cuánto entró por ventas ayer?", "ventas_periodo"),
        ("¿Qué marcas de productos manejan?", "listar_marcas"),
        ("¿Qué marcas hay?", "listar_marcas"),
        ("Dame los productos con existencia menor a 5", "productos_stock_rango"),
        (
            "¿Cuánto se vendió la semana pasada comparado con la anterior?",
            "comparacion_ventas_periodos",
        ),
    ),
)
def test_detecta_variantes_que_antes_no_tenian_respuesta(
    datos_chat_dbisam, pregunta, esperada
):
    deteccion = detectar(pregunta, datos_chat_dbisam["productos"])

    assert deteccion is not None
    assert deteccion.clave == esperada


def test_responde_las_marcas_registradas(datos_chat_dbisam):
    resultado = chat_dbisam.responder("¿Qué marcas de productos manejan?")

    assert resultado["intencion"] == "listar_marcas"
    assert "FuerzaPro" in resultado["respuesta"]
    assert "OtraMarca" in resultado["respuesta"]
    assert resultado["exportacion_disponible"] is False


def test_responde_filtro_de_existencia_menor_a_un_umbral(datos_chat_dbisam):
    resultado = chat_dbisam.responder(
        "Dame los productos con existencia menor a 5"
    )

    assert resultado["intencion"] == "productos_stock_rango"
    assert "entre 0 y 5 unidades" in resultado["respuesta"]
    assert "Puedes descargar el listado en Excel." in resultado["respuesta"]


def test_responde_categoria_y_marca_de_un_producto(datos_chat_dbisam):
    categoria = chat_dbisam.responder("¿Cuál es la categoría del martillo?")
    marca = chat_dbisam.responder("¿Cuál es la marca del martillo?")

    assert categoria["intencion"] == "categoria_producto"
    assert "Martillo (A-1)" in categoria["respuesta"]
    assert "Herramientas" in categoria["respuesta"]
    assert marca["intencion"] == "marca_producto"
    assert "Martillo (A-1)" in marca["respuesta"]
    assert "FuerzaPro" in marca["respuesta"]


def test_responde_un_codigo_suelto_con_la_ficha_del_producto(datos_chat_dbisam):
    resultado = chat_dbisam.responder("A-1")

    assert resultado["intencion"] == "consultar_producto"
    assert "Martillo (A-1)" in resultado["respuesta"]
    assert resultado["exportacion_disponible"] is True


def test_responde_cuantos_productos_tienen_iva(datos_chat_dbisam):
    resultado = chat_dbisam.responder("¿Qué productos tienen IVA?")

    assert resultado["intencion"] == "productos_iva"
    assert "no incluye la lista de precios e impuestos" in resultado["respuesta"]
    assert resultado["exportacion_disponible"] is False


def test_detalla_el_iva_cuando_la_lista_de_precios_esta_disponible(
    datos_chat_dbisam,
):
    from app.services.chat_intents import DeteccionIntent

    datos = dict(datos_chat_dbisam)
    datos["productos"] = [
        {
            "codigo": "A-1",
            "nombre": "Martillo",
            "stock": 5.0,
            "exento_iva": False,
            "iva_porcentaje": 16.0,
        },
        {
            "codigo": "C-3",
            "nombre": "Cinta",
            "stock": 2.0,
            "exento_iva": True,
            "iva_porcentaje": 0.0,
        },
    ]

    texto = chat_dbisam._responder_intent(
        DeteccionIntent("productos_iva"), datos
    )

    assert "De 2 productos del catálogo, 1 tiene IVA (16 %)." in texto
    assert "1 está exento de IVA." in texto


def test_intent_sin_rama_configurada_no_provoca_error(datos_chat_dbisam):
    from app.services.chat_intents import DeteccionIntent

    texto = chat_dbisam._responder_intent(
        DeteccionIntent("clave_sin_respuesta"), datos_chat_dbisam
    )

    assert "No pude resolver esa consulta" in texto


