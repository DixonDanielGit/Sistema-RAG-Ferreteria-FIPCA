from datetime import date

from app.services import chat_dbisam, estadisticas_ventas


def _datos_ventas():
    productos = [
        {"codigo": "A-1", "nombre": "Martillo", "unidades_netas": 8.0},
        {"codigo": "B-2", "nombre": "Taladro", "unidades_netas": 3.0},
        {"codigo": "C-3", "nombre": "Cinta", "unidades_netas": 1.0},
    ]
    return {
        "resumen": {
            "total_neto": 1234.5,
            "ventas_validas": 3,
            "unidades_netas": 12.0,
        },
        "mas_vendidos": productos,
        "menos_vendidos": list(reversed(productos)),
        "productos": productos,
        "fuente": "Copia DBISAM · SOperacionInv y SDetalleVenta",
    }


def _preparar_consulta(monkeypatch, respuesta):
    llamada = {}

    def obtener(desde, hasta, *, incluir_productos=False):
        llamada.update(
            desde=desde,
            hasta=hasta,
            incluir_productos=incluir_productos,
        )
        return respuesta

    monkeypatch.setattr(estadisticas_ventas, "obtener_estadisticas", obtener)
    monkeypatch.setattr(
        chat_dbisam,
        "_fecha_actual_ventas",
        lambda: date(2026, 4, 10),
    )
    return llamada


def test_responde_ventas_de_hoy_con_total_neto_y_periodo_validado(
    monkeypatch, datos_chat_dbisam
):
    llamada = _preparar_consulta(monkeypatch, _datos_ventas())

    respuesta = chat_dbisam.responder("¿Cuánto se vendió hoy?")

    assert respuesta["intencion"] == "ventas_hoy"
    assert "Bs. 1.234,50 de total neto facturado" in respuesta["respuesta"]
    assert "3 ventas válidas" in respuesta["respuesta"]
    assert "no equivale al dinero cobrado" in respuesta["respuesta"]
    assert "2026-04-10 a 2026-04-10" in respuesta["respuesta"]
    assert llamada == {
        "desde": date(2026, 4, 10),
        "hasta": date(2026, 4, 10),
        "incluir_productos": True,
    }
    assert respuesta["estadisticas_disponibles"] is True


def test_responde_cantidad_de_ventas_del_dia(monkeypatch, datos_chat_dbisam):
    llamada = _preparar_consulta(monkeypatch, _datos_ventas())

    respuesta = chat_dbisam.responder("¿Cuántas facturas hubo hoy?")

    assert respuesta["intencion"] == "transacciones_hoy"
    assert "3 ventas válidas con detalle" in respuesta["respuesta"]
    assert llamada["desde"] == date(2026, 4, 10)
    assert llamada["hasta"] == date(2026, 4, 10)


def test_indica_correcciones_en_consultas_de_ventas(
    monkeypatch, datos_chat_dbisam
):
    _preparar_consulta(monkeypatch, _datos_ventas())

    respuesta = chat_dbisam.responder("¿Cuánto vnetas hoy?")

    assert respuesta["intencion"] == "ventas_hoy"
    assert "Interpreté" in respuesta["respuesta"]
    assert "Bs. 1.234,50" in respuesta["respuesta"]


def test_responde_unidades_del_producto_en_el_mes_actual(
    monkeypatch, datos_chat_dbisam
):
    llamada = _preparar_consulta(monkeypatch, _datos_ventas())

    respuesta = chat_dbisam.responder(
        "¿Cuántas unidades se vendieron del A-1 este mes?"
    )

    assert respuesta["intencion"] == "ventas_producto_mes"
    assert "Martillo (A-1) registra 8 unidades netas" in respuesta["respuesta"]
    assert "durante este mes" in respuesta["respuesta"]
    assert llamada["desde"] == date(2026, 4, 1)
    assert llamada["hasta"] == date(2026, 4, 10)


def test_responde_producto_menos_vendido_entre_los_positivos(
    monkeypatch, datos_chat_dbisam
):
    _preparar_consulta(monkeypatch, _datos_ventas())

    respuesta = chat_dbisam.responder(
        "¿Cuál fue el producto menos vendido este mes?"
    )

    assert respuesta["intencion"] == "producto_menos_vendido"
    assert "Cinta (C-3)" in respuesta["respuesta"]
    assert "1 unidad" in respuesta["respuesta"]
    assert "unidades netas positivas" in respuesta["respuesta"]


def test_responde_rankings_de_ventas_del_periodo_pedido(
    monkeypatch, datos_chat_dbisam
):
    llamada = _preparar_consulta(monkeypatch, _datos_ventas())

    respuesta = chat_dbisam.responder(
        "Top 5 productos más vendidos este mes"
    )

    assert respuesta["intencion"] == "productos_mas_vendidos"
    assert "durante este mes" in respuesta["respuesta"]
    assert "1. Martillo (A-1): 8 unidades" in respuesta["respuesta"]
    assert "3. Cinta (C-3): 1 unidad" in respuesta["respuesta"]
    assert llamada["desde"] == date(2026, 4, 1)
    assert llamada["hasta"] == date(2026, 4, 10)


def test_consulta_de_ventas_no_inventa_si_no_hay_productos_vendidos(
    monkeypatch, datos_chat_dbisam
):
    datos = _datos_ventas()
    datos["mas_vendidos"] = []
    _preparar_consulta(monkeypatch, datos)

    respuesta = chat_dbisam.responder(
        "¿Cuál fue el producto más vendido hoy?"
    )

    assert respuesta["intencion"] == "producto_mas_vendido"
    assert "No hay productos con unidades netas positivas" in respuesta[
        "respuesta"
    ]
