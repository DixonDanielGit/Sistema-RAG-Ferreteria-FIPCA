from datetime import date
from decimal import Decimal

import pytest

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
    assert "Durante hoy" in respuesta["respuesta"]
    assert "Datos consultados: ventas del período consultado." in respuesta[
        "respuesta"
    ]
    assert "FDI_FECHAOPERACION" not in respuesta["respuesta"]
    assert llamada == {
        "desde": date(2026, 4, 10),
        "hasta": date(2026, 4, 10),
        "incluir_productos": True,
    }
    assert respuesta["estadisticas_disponibles"] is False
    assert respuesta["exportacion_disponible"] is True


def test_responde_cantidad_de_ventas_del_dia(monkeypatch, datos_chat_dbisam):
    llamada = _preparar_consulta(monkeypatch, _datos_ventas())

    respuesta = chat_dbisam.responder("¿Cuántas facturas hubo hoy?")

    assert respuesta["intencion"] == "transacciones_hoy"
    assert "3 ventas válidas con detalle" in respuesta["respuesta"]
    assert llamada["desde"] == date(2026, 4, 10)
    assert llamada["hasta"] == date(2026, 4, 10)


@pytest.mark.parametrize(
    ("pregunta", "desde", "hasta", "periodo"),
    [
        (
            "¿Cuántas ventas hubo EL MES DE NOVIEMBRE DE 2026?",
            date(2026, 11, 1),
            date(2026, 11, 30),
            "Durante noviembre de 2026",
        ),
        (
            "¿Cuántas ventas hubo el mes pasado?",
            date(2026, 3, 1),
            date(2026, 3, 31),
            "Durante el mes pasado",
        ),
    ],
)
def test_responde_cantidad_de_ventas_del_mes(
    monkeypatch, datos_chat_dbisam, pregunta, desde, hasta, periodo
):
    llamada = _preparar_consulta(monkeypatch, _datos_ventas())

    respuesta = chat_dbisam.responder(pregunta)

    assert respuesta["intencion"] == "transacciones_mes"
    assert periodo in respuesta["respuesta"]
    assert "3 ventas válidas con detalle" in respuesta["respuesta"]
    assert llamada["desde"] == desde
    assert llamada["hasta"] == hasta


@pytest.mark.parametrize(
    ("pregunta", "desde", "hasta", "periodo"),
    (
        (
            "¿Cuánto se vendió en el mes de noviembre?",
            date(2026, 11, 1),
            date(2026, 11, 30),
            "noviembre de 2026",
        ),
        (
            "¿Cuánto se vendió el trimestre pasado?",
            date(2026, 7, 1),
            date(2026, 9, 30),
            "el trimestre pasado",
        ),
        (
            "¿Cuánto se vendió en el semestre pasado?",
            date(2026, 1, 1),
            date(2026, 6, 30),
            "el semestre pasado",
        ),
        (
            "¿Cuánto se vendió anoche?",
            date(2026, 12, 8),
            date(2026, 12, 8),
            "anoche (ayer)",
        ),
        (
            "¿Cuánto se vendió esta mañana?",
            date(2026, 12, 9),
            date(2026, 12, 9),
            "hoy",
        ),
    ),
)
def test_interpreta_periodos_que_antes_no_reconocia(
    monkeypatch, datos_chat_dbisam, pregunta, desde, hasta, periodo
):
    llamada = _preparar_consulta(monkeypatch, _datos_ventas())
    monkeypatch.setattr(
        chat_dbisam,
        "_fecha_actual_ventas",
        lambda: date(2026, 12, 9),
    )

    respuesta = chat_dbisam.responder(pregunta)

    assert respuesta["intencion"] == "ventas_periodo"
    assert f"Durante {periodo}" in respuesta["respuesta"]
    assert llamada["desde"] == desde
    assert llamada["hasta"] == hasta


def test_responde_ventas_de_ayer_con_fecha_local_y_total_neto(
    monkeypatch, datos_chat_dbisam
):
    llamada = _preparar_consulta(monkeypatch, _datos_ventas())

    respuesta = chat_dbisam.responder("¿Cuánto se vendió ayer?")

    assert respuesta["intencion"] == "ventas_periodo"
    assert "Durante ayer" in respuesta["respuesta"]
    assert "Bs. 1.234,50 de total neto facturado" in respuesta["respuesta"]
    assert "12 unidades netas" in respuesta["respuesta"]
    assert "no equivale al dinero cobrado" in respuesta["respuesta"]
    assert llamada["desde"] == date(2026, 4, 9)
    assert llamada["hasta"] == date(2026, 4, 9)


@pytest.mark.parametrize(
    "pregunta",
    [
        "NECESITO LAS VENTAS DE TUBOS LAMINADOS DEL DIA 25/11/26",
        "CUANTOS TUBOS LAMMINADOS SE VENDIERON EL 25/11/26",
    ],
)
def test_responde_ventas_de_grupo_de_productos_en_fecha_corta(
    monkeypatch, pregunta
):
    productos = [
        {
            "codigo": "TL-1",
            "nombre": "Tubo laminado galvanizado 1",
            "categoria": "Tubería",
            "marca": "",
            "stock": 4.0,
        },
        {
            "codigo": "TL-2",
            "nombre": "Tubo laminado galvanizado 2",
            "categoria": "Tubería",
            "marca": "",
            "stock": 2.0,
        },
        {
            "codigo": "PVC-1",
            "nombre": "Tubo PVC 1",
            "categoria": "Tubería",
            "marca": "",
            "stock": 10.0,
        },
    ]
    datos = {"productos": productos, "resumen": {}}
    monkeypatch.setattr(chat_dbisam, "_cargar_datos", lambda: datos)
    monkeypatch.setattr(
        chat_dbisam,
        "_leer_datos",
        lambda: {**datos, "deposito": "01"},
    )
    monkeypatch.setattr(
        chat_dbisam,
        "_fecha_actual_ventas",
        lambda: date(2026, 12, 3),
    )
    llamada = {}

    def obtener_ventas(desde, hasta, *, incluir_productos=False):
        llamada.update(
            desde=desde,
            hasta=hasta,
            incluir_productos=incluir_productos,
        )
        return {
            "productos": [
                {"codigo": "TL-1", "unidades_netas": 5.0},
                {"codigo": "TL-2", "unidades_netas": 3.0},
                {"codigo": "PVC-1", "unidades_netas": 20.0},
            ]
        }

    monkeypatch.setattr(
        estadisticas_ventas,
        "obtener_estadisticas",
        obtener_ventas,
    )

    respuesta = chat_dbisam.responder(pregunta)

    assert respuesta["intencion"] == "productos_vendidos_periodo"
    assert "2 referencias de “tubos laminados”" in respuesta["respuesta"]
    assert "8 unidades netas en total" in respuesta["respuesta"]
    assert "Tubo laminado galvanizado 1 (TL-1): 5 unidades netas" in (
        respuesta["respuesta"]
    )
    assert "Tubo laminado galvanizado 2 (TL-2): 3 unidades netas" in (
        respuesta["respuesta"]
    )
    assert "Tubo PVC" not in respuesta["respuesta"]
    assert respuesta["exportacion_disponible"] is True
    assert llamada == {
        "desde": date(2026, 11, 25),
        "hasta": date(2026, 11, 25),
        "incluir_productos": True,
    }


def test_tolera_errores_en_consultas_de_ventas_sin_mencionarlos(
    monkeypatch, datos_chat_dbisam
):
    _preparar_consulta(monkeypatch, _datos_ventas())

    respuesta = chat_dbisam.responder("¿Cuánto vnetas hoy?")

    assert respuesta["intencion"] == "ventas_hoy"
    assert "Interpreté" not in respuesta["respuesta"]
    assert "Bs. 1.234,50" in respuesta["respuesta"]


@pytest.mark.parametrize(
    ("pregunta", "desde", "hasta", "etiqueta"),
    [
        ("¿Qué se vendió anteayer?", date(2026, 4, 8), date(2026, 4, 8), "anteayer"),
        (
            "Ventas del día anterior",
            date(2026, 4, 9),
            date(2026, 4, 9),
            "el día anterior",
        ),
        ("Ventas esta semana", date(2026, 4, 6), date(2026, 4, 10), "esta semana"),
        (
            "Ventas la semana pasada",
            date(2026, 3, 30),
            date(2026, 4, 5),
            "la semana completa anterior",
        ),
        ("Ventas el mes pasado", date(2026, 3, 1), date(2026, 3, 31), "el mes pasado"),
        (
            "¿Cuánto se vendió el pasado mes?",
            date(2026, 3, 1),
            date(2026, 3, 31),
            "el mes pasado",
        ),
        (
            "¿Cuánto se vendió los últimos 3 meses?",
            date(2026, 1, 10),
            date(2026, 4, 10),
            "los últimos 3 meses",
        ),
        (
            "Ventas este año",
            date(2026, 1, 1),
            date(2026, 4, 10),
            "este año",
        ),
        (
            "Ventas año pasado",
            date(2025, 1, 1),
            date(2025, 12, 31),
            "el año pasado",
        ),
        (
            "Ventas año 2026",
            date(2026, 1, 1),
            date(2026, 12, 31),
            "el año 2026",
        ),
        (
            "Ventas los últimos 3 años",
            date(2023, 4, 10),
            date(2026, 4, 10),
            "los últimos 3 años",
        ),
        (
            "Productos vendidos en noviembre 2026",
            date(2026, 11, 1),
            date(2026, 11, 30),
            "noviembre de 2026",
        ),
        (
            "Productos vendidos en marzo",
            date(2026, 3, 1),
            date(2026, 3, 31),
            "marzo de 2026",
        ),
        (
            "Ventas de los últimos 7 días",
            date(2026, 4, 4),
            date(2026, 4, 10),
            "los últimos 7 días",
        ),
        (
            "Ventas de hace 3 días",
            date(2026, 4, 7),
            date(2026, 4, 7),
            "el 2026-04-07 (hace 3 días)",
        ),
        (
            "Ventas del 1 al 15 de mayo",
            date(2026, 5, 1),
            date(2026, 5, 15),
            "el período del 2026-05-01 al 2026-05-15",
        ),
        (
            "Ventas del 2026-04-01 al 2026-04-05",
            date(2026, 4, 1),
            date(2026, 4, 5),
            "el período del 2026-04-01 al 2026-04-05",
        ),
        (
            "Dame una lista de productos que se vendieron entre ayer y hoy",
            date(2026, 4, 9),
            date(2026, 4, 10),
            "entre ayer y hoy",
        ),
        (
            "Lista los productos vendidos desde anteayer hasta ayer",
            date(2026, 4, 8),
            date(2026, 4, 9),
            "entre anteayer y ayer",
        ),
        (
            "Lista los productos vendidos el 27/11/26 con existencia cercana a cero",
            date(2026, 11, 27),
            date(2026, 11, 27),
            "el 2026-11-27",
        ),
        (
            "Lista los productos vendidos el 27 de noviembre de 26 con existencia cercana a cero",
            date(2026, 11, 27),
            date(2026, 11, 27),
            "el 2026-11-27",
        ),
        (
            "Lista los productos vendidos del 27 al 29 de noviembre de 26",
            date(2026, 11, 27),
            date(2026, 11, 29),
            "el período del 2026-11-27 al 2026-11-29",
        ),
        (
            "dame una lista de productos que se vendieron desde el 1 al 9 de diciembre con utilidad 0",
            date(2026, 12, 1),
            date(2026, 12, 9),
            "el período del 2026-12-01 al 2026-12-09",
        ),
        (
            "dame una lista de productos que se vendieron desde el 1-29/11/2026 con utilidad 0",
            date(2026, 11, 1),
            date(2026, 11, 29),
            "el período del 2026-11-01 al 2026-11-29",
        ),
        (
            "dame una lista de productos que se vendieron entre el 01/12/2026 a 29/12/2026 con utilidad 0",
            date(2026, 12, 1),
            date(2026, 12, 29),
            "el período del 2026-12-01 al 2026-12-29",
        ),
        (
            "dame una lista de productos que se vendieron entre el 1/12/2026 a 29/12/2026 con utilidad 0",
            date(2026, 12, 1),
            date(2026, 12, 29),
            "el período del 2026-12-01 al 2026-12-29",
        ),
    ],
)
def test_resuelve_periodos_temporales_y_limites_inclusivos(
    monkeypatch, datos_chat_dbisam, pregunta, desde, hasta, etiqueta
):
    monkeypatch.setattr(
        chat_dbisam,
        "_fecha_actual_ventas",
        lambda: date(2026, 4, 10),
    )
    deteccion = chat_dbisam.detectar(
        pregunta, datos_chat_dbisam["productos"]
    )

    assert deteccion is not None
    assert chat_dbisam.obtener_rango_periodo_ventas(
        deteccion, pregunta
    ) == (desde, hasta, etiqueta)


def test_rechaza_rango_relativo_con_fechas_invertidas(
    monkeypatch, datos_chat_dbisam
):
    monkeypatch.setattr(
        chat_dbisam,
        "_fecha_actual_ventas",
        lambda: date(2026, 4, 10),
    )
    pregunta = "Lista los productos vendidos entre hoy y ayer"
    deteccion = chat_dbisam.detectar(
        pregunta, datos_chat_dbisam["productos"]
    )

    assert deteccion is not None
    with pytest.raises(
        chat_dbisam.ConsultaPeriodoInvalida,
        match="fecha inicial no puede ser posterior",
    ):
        chat_dbisam.obtener_rango_periodo_ventas(deteccion, pregunta)


def test_pregunta_de_ventas_sin_periodo_conserva_mes_actual(
    monkeypatch, datos_chat_dbisam
):
    monkeypatch.setattr(
        chat_dbisam,
        "_fecha_actual_ventas",
        lambda: date(2026, 4, 10),
    )
    deteccion = chat_dbisam.detectar(
        "Top 10 productos más vendidos",
        datos_chat_dbisam["productos"],
    )

    assert deteccion is not None
    assert chat_dbisam.obtener_rango_periodo_ventas(
        deteccion, "Top 10 productos más vendidos"
    ) == (date(2026, 4, 1), date(2026, 4, 10), "este mes")


def test_periodo_no_interpretado_se_explica_y_no_ofrece_excel(
    monkeypatch, datos_chat_dbisam
):
    _preparar_consulta(monkeypatch, _datos_ventas())

    respuesta = chat_dbisam.responder(
        "Top 10 productos más vendidos el lustro pasado"
    )

    assert respuesta["intencion"] == "productos_mas_vendidos"
    assert "No pude interpretar ese período" in respuesta["respuesta"]
    assert respuesta["exportacion_disponible"] is False


def test_modo_administrativo_resuelve_fecha_especifica_para_excel(
    monkeypatch, datos_chat_dbisam
):
    monkeypatch.setattr(
        chat_dbisam,
        "_fecha_actual_ventas",
        lambda: date(2026, 12, 5),
    )
    monkeypatch.setattr(
        estadisticas_ventas,
        "obtener_ventas_detalladas_periodo",
        lambda *_args: [
            {
                "codigo": "A-1",
                "nombre": "Martillo",
                "cantidad_vendida": 2.0,
                "precio_final": 80.0,
            },
            {
                "codigo": "A-1",
                "nombre": "Martillo",
                "cantidad_vendida": 1.0,
                "precio_final": 95.0,
            },
            {
                "codigo": "B-2",
                "nombre": "Taladro",
                "cantidad_vendida": 1.0,
                "precio_final": 200.0,
            },
        ],
    )
    pregunta = "Dame una lista de productos que se vendieron el 30/11/26"

    resultado = chat_dbisam.responder_ventas_administrativas(pregunta)

    assert resultado["intencion"] == (
        chat_dbisam.INTENT_EXPORTACION_ADMIN_VENTAS_PERIODO
    )
    assert "2026-11-30" in resultado["respuesta"]
    assert "Excel" in resultado["respuesta"]
    assert "Descargar Excel" in resultado["respuesta"]
    assert "2 productos distintos" in resultado["respuesta"]
    assert "4 unidades vendidas en total" in resultado["respuesta"]
    assert "Martillo" not in resultado["respuesta"]
    assert "Taladro" not in resultado["respuesta"]
    assert resultado["exportacion_disponible"] is True


@pytest.mark.parametrize(
    ("pregunta", "desde", "hasta", "productos_coincidentes"),
    (
        (
            "productos vendidos por debajo de costo",
            date(2026, 12, 1),
            date(2026, 12, 30),
            {"PERDIDA-1", "PERDIDA-2"},
        ),
    ),
)
def test_modo_administrativo_filtra_ventas_por_debajo_de_costo(
    monkeypatch,
    datos_chat_dbisam,
    pregunta,
    desde,
    hasta,
    productos_coincidentes,
):
    llamada = {}
    lineas = [
        {
            "codigo": "PERDIDA-1",
            "nombre": "Producto debajo de costo",
            "fecha_venta": date(2026, 12, 2),
            "recargo_sobre_costo_historico": -10.0,
        },
        {
            "codigo": "PERDIDA-2",
            "nombre": "Producto con pérdida mayor",
            "fecha_venta": date(2026, 12, 3),
            "recargo_sobre_costo_historico": -25.0,
        },
        {
            "codigo": "CERO-1",
            "nombre": "Producto sin utilidad",
            "fecha_venta": date(2026, 12, 4),
            "recargo_sobre_costo_historico": 0.0,
        },
        {
            "codigo": "GANANCIA-1",
            "nombre": "Producto con ganancia",
            "fecha_venta": date(2026, 12, 5),
            "recargo_sobre_costo_historico": 15.0,
        },
        {
            "codigo": "SIN-COSTO",
            "nombre": "Producto sin costo histórico",
            "fecha_venta": date(2026, 12, 6),
            "recargo_sobre_costo_historico": None,
        },
    ]

    def obtener_lineas(fecha_desde, fecha_hasta):
        llamada.update(desde=fecha_desde, hasta=fecha_hasta)
        return lineas

    monkeypatch.setattr(
        chat_dbisam,
        "_fecha_actual_ventas",
        lambda: date(2026, 12, 30),
    )
    monkeypatch.setattr(
        estadisticas_ventas,
        "obtener_ventas_detalladas_periodo",
        obtener_lineas,
    )

    resultado = chat_dbisam.responder_ventas_administrativas(pregunta)

    assert llamada == {"desde": desde, "hasta": hasta}
    assert resultado["intencion"] == chat_dbisam.INTENT_RECARGO_ADMINISTRATIVO
    for codigo in productos_coincidentes:
        assert codigo in resultado["respuesta"]
    assert "GANANCIA-1" not in resultado["respuesta"]
    assert "SIN-COSTO" not in resultado["respuesta"]
    assert resultado["exportacion_disponible"] is True


def test_utilidad_cero_muestra_resumen_general_del_periodo(
    monkeypatch, datos_chat_dbisam
):
    lineas = [
        {
            "codigo": "PERDIDA-1",
            "nombre": "Producto debajo de costo",
            "fecha_venta": date(2026, 12, 2),
            "cantidad_vendida": 1.0,
        },
        {
            "codigo": "CERO-1",
            "nombre": "Producto sin utilidad",
            "fecha_venta": date(2026, 12, 4),
            "cantidad_vendida": 2.0,
        },
        {
            "codigo": "GANANCIA-1",
            "nombre": "Producto con ganancia",
            "fecha_venta": date(2026, 12, 5),
            "cantidad_vendida": 3.0,
        },
        {
            "codigo": "SIN-COSTO",
            "nombre": "Producto sin costo histórico",
            "fecha_venta": date(2026, 12, 6),
            "cantidad_vendida": 4.0,
        },
    ]
    monkeypatch.setattr(
        estadisticas_ventas,
        "obtener_ventas_detalladas_periodo",
        lambda *_args: lineas,
    )
    pregunta_utilidad = (
        "Dame una lista de productos que se vendieron entre "
        "el 01/12/2026 a 29/12/2026 con utilidad 0"
    )
    pregunta_general = (
        "Dame una lista de productos que se vendieron entre "
        "el 01/12/2026 a 29/12/2026"
    )

    resultado_utilidad = chat_dbisam.responder_ventas_administrativas(
        pregunta_utilidad
    )
    resultado_general = chat_dbisam.responder_ventas_administrativas(
        pregunta_general
    )

    assert resultado_utilidad == resultado_general
    assert resultado_utilidad["intencion"] == (
        chat_dbisam.INTENT_EXPORTACION_ADMIN_VENTAS_PERIODO
    )
    assert "4 productos distintos y 10 unidades vendidas en total" in (
        resultado_utilidad["respuesta"]
    )
    assert resultado_utilidad["exportacion_disponible"] is True


def test_modo_administrativo_rechaza_fecha_invalida_sin_exportacion(
    datos_chat_dbisam,
):
    resultado = chat_dbisam.responder_ventas_administrativas(
        "Dame una lista de productos que se vendieron el 31/11/26"
    )

    assert resultado["intencion"] == (
        "ventas_periodo_administrativa_invalido"
    )
    assert "fecha indicada no es válida" in resultado["respuesta"]
    assert resultado["exportacion_disponible"] is False


def test_respuesta_administrativa_resume_productos_y_ofrece_excel(
    monkeypatch, datos_chat_dbisam
):
    monkeypatch.setattr(
        chat_dbisam,
        "_fecha_actual_ventas",
        lambda: date(2026, 12, 5),
    )
    lineas = [
        {
            "codigo": f"P-{indice}",
            "nombre": f"Producto con nombre largo {indice} " + "X" * 120,
            "cantidad_vendida": 1.0,
            "precio_final": 10.0,
        }
        for indice in range(60)
    ]
    monkeypatch.setattr(
        estadisticas_ventas,
        "obtener_ventas_detalladas_periodo",
        lambda *_args: lineas,
    )

    resultado = chat_dbisam.responder_ventas_administrativas(
        "Dame una lista de productos que se vendieron el 30/11/26"
    )

    assert "2026-11-30" in resultado["respuesta"]
    assert "Excel" in resultado["respuesta"]
    assert "Descargar Excel" in resultado["respuesta"]
    assert "60 productos distintos" in resultado["respuesta"]
    assert "60 unidades vendidas en total" in resultado["respuesta"]
    assert "Si deseas consultar o guardar la lista completa" in (
        resultado["respuesta"]
    )
    assert "Producto con nombre largo" not in resultado["respuesta"]
    assert "P-0" not in resultado["respuesta"]
    assert len(resultado["respuesta"]) <= 5000
    assert resultado["exportacion_disponible"] is True


def test_modo_administrativo_acepta_rango_con_guiones(
    monkeypatch, datos_chat_dbisam
):
    monkeypatch.setattr(
        estadisticas_ventas,
        "obtener_ventas_detalladas_periodo",
        lambda *_args: [],
    )

    resultado = chat_dbisam.responder_ventas_administrativas(
        "Dame una lista de productos que se vendieron desde "
        "12-06-2026 hasta 13-09-2026"
    )

    assert resultado["intencion"] == (
        chat_dbisam.INTENT_EXPORTACION_ADMIN_VENTAS_PERIODO
    )
    assert "2026-06-12 a 2026-09-13" in resultado["respuesta"]
    assert "No se encontraron ventas vigentes" in resultado["respuesta"]
    assert resultado["exportacion_disponible"] is False
    assert "Descargar Excel" not in resultado["respuesta"]


def test_modo_administrativo_sugiere_preguntas_si_falta_periodo(
    datos_chat_dbisam,
):
    resultado = chat_dbisam.responder_ventas_administrativas(
        "Dame una lista de productos vendidos"
    )

    assert resultado["intencion"] == (
        "ventas_periodo_administrativa_no_reconocido"
    )
    assert "Quizás estas preguntas se acercan a lo que buscas:" in (
        resultado["respuesta"]
    )
    assert "Dame una lista de productos que se vendieron ayer" in (
        resultado["respuesta"]
    )


def test_modo_administrativo_resuelve_ventas_totales_por_periodo(
    monkeypatch, datos_chat_dbisam
):
    monkeypatch.setattr(
        chat_dbisam,
        "_fecha_actual_ventas",
        lambda: date(2026, 12, 5),
    )
    monkeypatch.setattr(
        estadisticas_ventas,
        "obtener_ventas_detalladas_periodo",
        lambda *_args: [
            {
                "codigo": "A-1",
                "nombre": "Martillo",
                "cantidad_vendida": 2.0,
            }
        ],
    )

    resultado = chat_dbisam.responder_ventas_administrativas(
        "¿Cuánto se vendió ayer?"
    )

    assert resultado["intencion"] == (
        chat_dbisam.INTENT_EXPORTACION_ADMIN_VENTAS_PERIODO
    )
    assert "2026-12-04" in resultado["respuesta"]
    assert resultado["exportacion_disponible"] is True


def test_modo_administrativo_lista_ventas_entre_ayer_y_hoy(
    monkeypatch,
):
    monkeypatch.setattr(
        chat_dbisam,
        "_fecha_actual_ventas",
        lambda: date(2026, 12, 11),
    )
    monkeypatch.setattr(
        chat_dbisam, "_cargar_datos", lambda: {"productos": []}
    )
    periodo_consultado = {}

    def obtener_ventas(desde, hasta):
        periodo_consultado.update(desde=desde, hasta=hasta)
        return [
            {
                "codigo": "A-1",
                "nombre": "Martillo",
                "cantidad_vendida": 2.0,
            },
            {
                "codigo": "A-1",
                "nombre": "Martillo",
                "cantidad_vendida": 1.0,
            },
            {
                "codigo": "B-2",
                "nombre": "Taladro",
                "cantidad_vendida": 2.0,
            },
        ]

    monkeypatch.setattr(
        estadisticas_ventas,
        "obtener_ventas_detalladas_periodo",
        obtener_ventas,
    )

    resultado = chat_dbisam.responder_ventas_administrativas(
        "Dame una lista de productos que se vendieron entre ayer y hoy"
    )

    assert periodo_consultado == {
        "desde": date(2026, 12, 10),
        "hasta": date(2026, 12, 11),
    }
    assert resultado["intencion"] == (
        chat_dbisam.INTENT_EXPORTACION_ADMIN_VENTAS_PERIODO
    )
    assert "2026-12-10 a 2026-12-11" in resultado["respuesta"]
    assert "entre ayer y hoy" in resultado["respuesta"]
    assert "2 productos distintos" in resultado["respuesta"]
    assert "5 unidades vendidas en total" in resultado["respuesta"]
    assert "Martillo" not in resultado["respuesta"]
    assert "Taladro" not in resultado["respuesta"]
    assert "descarga el Excel con el botón «Descargar Excel»" in resultado[
        "respuesta"
    ]
    assert resultado["exportacion_disponible"] is True


def test_modo_administrativo_guia_las_consultas_de_inventario(
    datos_chat_dbisam,
):
    resultado = chat_dbisam.responder_ventas_administrativas(
        "¿Cuánto stock queda del A-1?"
    )

    assert resultado["intencion"] == (
        "ventas_periodo_administrativa_no_reconocido"
    )
    assert "desactiva el Modo Administrativo" in resultado["respuesta"]
    assert "No pude interpretar el período" not in resultado["respuesta"]
    assert resultado["exportacion_disponible"] is False


def test_modo_administrativo_guia_los_rankings_al_modo_estandar(
    datos_chat_dbisam,
):
    resultado = chat_dbisam.responder_ventas_administrativas(
        "¿Cuál es el producto más vendido?"
    )

    assert resultado["intencion"] == (
        "ventas_periodo_administrativa_no_reconocido"
    )
    assert "rankings de productos" in resultado["respuesta"]
    assert "Desactiva el Modo Administrativo" in resultado["respuesta"]
    assert "No indicaste un período" not in resultado["respuesta"]


def test_modo_administrativo_responde_las_tasas_vigentes(
    monkeypatch, datos_chat_dbisam
):
    monkeypatch.setattr(
        chat_dbisam.auditoria_cambiaria,
        "obtener_tasa_bcv",
        lambda: Decimal("900"),
    )
    monkeypatch.setattr(
        chat_dbisam.auditoria_cambiaria,
        "obtener_tasa_paralelo",
        lambda _ruta: Decimal("990"),
    )

    resultado = chat_dbisam.responder_ventas_administrativas(
        "¿Cuál es la tasa BCV?"
    )

    assert resultado["intencion"] == chat_dbisam.INTENT_TASAS_ADMINISTRATIVAS
    assert "900,0000" in resultado["respuesta"]
    assert "990,00" in resultado["respuesta"]
    assert "10,00 %" in resultado["respuesta"]
    assert resultado["exportacion_disponible"] is False


def test_modo_estandar_no_ejecuta_auditoria_cambiaria(
    monkeypatch, datos_chat_dbisam
):
    monkeypatch.setattr(
        chat_dbisam,
        "analizar_operacion_cambiaria",
        lambda _pregunta: pytest.fail(
            "El modo estándar no debe calcular la brecha cambiaria"
        ),
    )

    resultado = chat_dbisam.responder("Venta en Bs; Monto Sistema USD: 100")

    assert resultado["intencion"] == "no_reconocida"
    assert resultado["exportacion_disponible"] is False


@pytest.mark.parametrize(
    ("pregunta", "es_administrativa"),
    (
        ("Dame los productos vendidos entre ayer y hoy", True),
        ("¿Qué ventas tienen descuento negativo?", True),
        ("Ventas con recargo negativo", True),
        ("productos vendidos por debajo de costo", True),
        (
            "dame una lista de productos que se vendieron en diciembre con utilidad 0",
            True,
        ),
        ("¿Cuánto stock queda del A-1?", False),
        ("Top 10 productos más vendidos", False),
        ("¿Cuántas unidades se vendieron hoy?", False),
        ("¿Qué productos no se han vendido en 90 días?", False),
    ),
)
def test_separa_detalle_financiero_de_consultas_operativas(
    pregunta, es_administrativa
):
    assert chat_dbisam.es_pregunta_administrativa(pregunta) is es_administrativa


@pytest.mark.parametrize(
    "pregunta",
    (
        "¿Qué productos no se han vendido en 90 días?",
        "¿Qué productos no se vendieron en 90 días?",
        "¿Qué productos no tienen ventas?",
        "¿Cuáles productos no tuvieron ventas este mes?",
        "¿Qué productos no han vendido nada en el último mes?",
        "Lista de productos no vendidos en 30 días",
        "Productos sin ventas en 30 días",
        "Productos sin movimiento en el mes",
        "¿Qué productos no registran ventas?",
    ),
)
def test_productos_sin_ventas_se_responde_en_modo_estandar(
    monkeypatch, datos_chat_dbisam, pregunta
):
    datos = _datos_ventas()
    datos["productos"] = [
        {"codigo": "A-1", "nombre": "Martillo", "unidades_netas": 0.0},
        {"codigo": "B-2", "nombre": "Taladro", "unidades_netas": -1.0},
    ]
    llamada = _preparar_consulta(monkeypatch, datos)

    assert chat_dbisam.es_pregunta_administrativa(pregunta) is False
    respuesta = chat_dbisam.responder(pregunta)

    assert respuesta["intencion"] == "productos_sin_ventas_periodo"
    assert "productos sin ventas positivas" in respuesta["respuesta"]
    assert "Martillo (A-1)" in respuesta["respuesta"]
    assert llamada["incluir_productos"] is True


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


def test_responde_unidades_del_codigo_en_el_ano_actual(
    monkeypatch, datos_chat_dbisam
):
    datos_chat_dbisam["productos"].append(
        {
            "codigo": "0T5-04080",
            "nombre": "Producto codificado",
            "categoria": "Herramientas",
            "marca": "",
            "stock": 4.0,
        }
    )
    ventas = _datos_ventas()
    ventas["productos"] = ventas["productos"] + [
        {
            "codigo": "0T5-04080",
            "nombre": "Producto codificado",
            "unidades_netas": 16.0,
        }
    ]
    llamada = _preparar_consulta(monkeypatch, ventas)

    respuesta = chat_dbisam.responder(
        "¿Cuántas unidades se vendieron del 0T5-04080 este año?"
    )

    assert respuesta["intencion"] == "ventas_producto_periodo"
    assert "Producto codificado (0T5-04080) registra 16 unidades netas" in (
        respuesta["respuesta"]
    )
    assert llamada["desde"] == date(2026, 1, 1)
    assert llamada["hasta"] == date(2026, 4, 10)


def test_responde_y_exporta_unidades_de_varios_productos(
    monkeypatch, datos_chat_dbisam
):
    llamada = _preparar_consulta(monkeypatch, _datos_ventas())

    respuesta = chat_dbisam.responder(
        "¿Cuántas unidades se vendieron de estos productos A-1, B-2 este año?"
    )

    assert respuesta["intencion"] == "productos_vendidos_periodo"
    assert "11 unidades netas" in respuesta["respuesta"]
    assert "2 productos seleccionados" in respuesta["respuesta"]
    assert respuesta["exportacion_disponible"] is True
    assert llamada["desde"] == date(2026, 1, 1)
    assert llamada["hasta"] == date(2026, 4, 10)


def test_lista_ventas_sin_resultados_no_ofrece_excel(
    monkeypatch, datos_chat_dbisam
):
    _preparar_consulta(monkeypatch, _datos_ventas())
    fecha = date(2026, 4, 9)
    monkeypatch.setattr(
        chat_dbisam,
        "obtener_productos_vendidos_periodo",
        lambda *_args: {
            "desde": fecha,
            "hasta": fecha,
            "productos": [],
        },
    )

    respuesta = chat_dbisam.responder("Lista los productos vendidos ayer")

    assert respuesta["intencion"] == "productos_vendidos_periodo"
    assert respuesta["exportacion_disponible"] is False
    assert "descargar" not in respuesta["respuesta"].casefold()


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


def test_producto_mas_vendido_del_ultimo_ano_acepta_error_tipografico(
    monkeypatch, datos_chat_dbisam
):
    llamada = _preparar_consulta(monkeypatch, _datos_ventas())
    monkeypatch.setattr(
        chat_dbisam, "_fecha_actual_ventas", lambda: date(2026, 12, 11)
    )

    respuesta = chat_dbisam.responder(
        "ME PUEDES DECIR CUAL ES EL PRODUCTO MÁS VENBNDIDO DEL ULTIMO AÑO?"
    )

    assert respuesta["intencion"] == "producto_mas_vendido"
    assert "Martillo (A-1)" in respuesta["respuesta"]
    assert "último año (12 meses hasta hoy)" in respuesta["respuesta"]
    assert llamada["desde"] == date(2025, 12, 11)
    assert llamada["hasta"] == date(2026, 12, 11)


@pytest.mark.parametrize(
    ("pregunta", "desde", "hasta"),
    (
        (
            "VENTAS EN BOLIVARES DEL 8 DE DICIENBRE",
            date(2026, 12, 8),
            date(2026, 12, 8),
        ),
        (
            "¿Cuánto se ha vendido desde el 08 de diciembre hasta ayer 10 de diciembre?",
            date(2026, 12, 8),
            date(2026, 12, 10),
        ),
    ),
)
def test_responde_ventas_en_bs_para_fecha_y_rango_explicitos(
    monkeypatch,
    datos_chat_dbisam,
    pregunta,
    desde,
    hasta,
):
    llamada = _preparar_consulta(monkeypatch, _datos_ventas())
    monkeypatch.setattr(
        chat_dbisam, "_fecha_actual_ventas", lambda: date(2026, 12, 11)
    )

    respuesta = chat_dbisam.responder(pregunta)

    assert respuesta["intencion"] == "ventas_periodo"
    assert "Bs. 1.234,50" in respuesta["respuesta"]
    assert llamada["desde"] == desde
    assert llamada["hasta"] == hasta


def test_seguimiento_responde_segundo_producto_del_mismo_periodo(
    monkeypatch, datos_chat_dbisam
):
    llamada = _preparar_consulta(monkeypatch, _datos_ventas())
    monkeypatch.setattr(
        chat_dbisam, "_fecha_actual_ventas", lambda: date(2026, 12, 11)
    )
    historial = [
        {
            "rol": "usuario",
            "contenido": "¿Cuál fue el producto más vendido del último año?",
        },
        {
            "rol": "asistente",
            "contenido": "El producto más vendido fue Martillo.",
        },
    ]

    respuesta = chat_dbisam.responder(
        "¿Y el segundo más vendido?",
        historial=historial,
    )

    assert respuesta["intencion"] == "producto_segundo_mas_vendido"
    assert "Taladro (B-2)" in respuesta["respuesta"]
    assert "último año (12 meses hasta hoy)" in respuesta["respuesta"]
    assert llamada["desde"] == date(2025, 12, 11)
    assert llamada["hasta"] == date(2026, 12, 11)


def test_ranking_respeta_el_limite_pedido(monkeypatch, datos_chat_dbisam):
    _preparar_consulta(monkeypatch, _datos_ventas())

    respuesta = chat_dbisam.responder(
        "Top 2 productos más vendidos este mes"
    )

    assert "Los 2 productos con más unidades netas" in respuesta["respuesta"]
    assert "1. Martillo (A-1): 8 unidades" in respuesta["respuesta"]
    assert "2. Taladro (B-2): 3 unidades" in respuesta["respuesta"]
    assert "3. Cinta" not in respuesta["respuesta"]


@pytest.mark.parametrize("limite", [0, 101])
def test_ranking_fuera_del_limite_se_explica_y_no_ofrece_excel(
    monkeypatch, datos_chat_dbisam, limite
):
    _preparar_consulta(monkeypatch, _datos_ventas())

    respuesta = chat_dbisam.responder(
        f"Top {limite} productos más vendidos este mes"
    )

    assert "entre 1 y 100" in respuesta["respuesta"]
    assert respuesta["exportacion_disponible"] is False


def test_consulta_de_ventas_no_inventa_si_no_hay_productos_vendidos(
    monkeypatch, datos_chat_dbisam
):
    datos = _datos_ventas()
    datos["mas_vendidos"] = []
    datos["productos"] = []
    _preparar_consulta(monkeypatch, datos)

    respuesta = chat_dbisam.responder(
        "¿Cuál fue el producto más vendido hoy?"
    )

    assert respuesta["intencion"] == "producto_mas_vendido"
    assert "No hay productos con unidades netas positivas" in respuesta[
        "respuesta"
    ]


@pytest.mark.parametrize(
    ("hoy", "desde", "hasta"),
    [
        (date(2026, 4, 13), date(2026, 4, 6), date(2026, 4, 12)),
        (date(2026, 4, 12), date(2026, 3, 30), date(2026, 4, 5)),
    ],
)
def test_rango_de_semana_anterior_es_lunes_a_domingo(hoy, desde, hasta):
    assert chat_dbisam.rango_semana_completa_anterior(hoy) == (desde, hasta)


def test_filtra_ventas_por_existencias_actuales_inclusivas(monkeypatch):
    llamada = {}
    inventario = {
        "deposito": "01",
        "productos": [
            {"codigo": "P-0", "nombre": "Cero", "stock": 0.0},
            {"codigo": "P-15", "nombre": "Quince", "stock": 15.0},
            {"codigo": "P-16", "nombre": "Dieciséis", "stock": 16.0},
            {"codigo": "P-?", "nombre": "Sin fila", "stock": None},
            {"codigo": "P-N", "nombre": "Negativo", "stock": -1.0},
            {"codigo": "P-N15", "nombre": "Negativo quince", "stock": -15.0},
            {"codigo": "P-N16", "nombre": "Negativo dieciséis", "stock": -16.0},
            {"codigo": "P-S", "nombre": "Sin ventas", "stock": 2.0},
        ],
    }

    def obtener_ventas(desde, hasta, *, incluir_productos=False):
        llamada.update(
            desde=desde,
            hasta=hasta,
            incluir_productos=incluir_productos,
        )
        return {
            "productos": [
                {"codigo": "P-0", "unidades_netas": 1.0},
                {"codigo": "P-15", "unidades_netas": 2.0},
                {"codigo": "P-16", "unidades_netas": 3.0},
                {"codigo": "P-?", "unidades_netas": 4.0},
                {"codigo": "P-N", "unidades_netas": 5.0},
                {"codigo": "P-N15", "unidades_netas": 6.0},
                {"codigo": "P-N16", "unidades_netas": 7.0},
                {"codigo": "P-S", "unidades_netas": 0.0},
            ]
        }

    monkeypatch.setattr(chat_dbisam, "_leer_datos", lambda: inventario)
    monkeypatch.setattr(
        estadisticas_ventas, "obtener_estadisticas", obtener_ventas
    )

    resultado = chat_dbisam.obtener_productos_vendidos_stock_bajo_semana_anterior(
        date(2026, 4, 13),
        stock_minimo=-15.0,
        stock_maximo=15.0,
    )

    assert llamada == {
        "desde": date(2026, 4, 6),
        "hasta": date(2026, 4, 12),
        "incluir_productos": True,
    }
    assert resultado["deposito"] == "01"
    assert resultado["productos"] == [
        {
            "codigo": "P-0",
            "nombre": "Cero",
            "existencia_actual": 0.0,
            "unidades_netas_vendidas": 1.0,
        },
        {
            "codigo": "P-N",
            "nombre": "Negativo",
            "existencia_actual": -1.0,
            "unidades_netas_vendidas": 5.0,
        },
        {
            "codigo": "P-N15",
            "nombre": "Negativo quince",
            "existencia_actual": -15.0,
            "unidades_netas_vendidas": 6.0,
        },
        {
            "codigo": "P-15",
            "nombre": "Quince",
            "existencia_actual": 15.0,
            "unidades_netas_vendidas": 2.0,
        },
    ]


def test_filtra_ventas_ayer_por_stock_actual_y_excluye_sin_fila(
    monkeypatch, datos_chat_dbisam
):
    monkeypatch.setattr(
        chat_dbisam,
        "_fecha_actual_ventas",
        lambda: date(2026, 4, 10),
    )
    monkeypatch.setattr(
        chat_dbisam,
        "_leer_datos",
        lambda: {
            "deposito": "01",
            "productos": [
                {
                    "codigo": "P-0",
                    "nombre": "Cero",
                    "categoria": "General",
                    "marca": "",
                    "stock": 0.0,
                },
                {
                    "codigo": "P-15",
                    "nombre": "Quince",
                    "categoria": "General",
                    "marca": "",
                    "stock": 15.0,
                },
                {
                    "codigo": "P-16",
                    "nombre": "Dieciséis",
                    "categoria": "General",
                    "marca": "",
                    "stock": 16.0,
                },
                {
                    "codigo": "P-SF",
                    "nombre": "Sin fila",
                    "categoria": "General",
                    "marca": "",
                    "stock": None,
                },
            ],
        },
    )
    monkeypatch.setattr(
        estadisticas_ventas,
        "obtener_estadisticas",
        lambda desde, hasta, **_kwargs: {
            "productos": [
                {"codigo": codigo, "unidades_netas": 1.0}
                for codigo in ("P-0", "P-15", "P-16", "P-SF")
            ]
        },
    )
    deteccion = chat_dbisam.detectar(
        "Lista los productos vendidos ayer con stock entre 0 y 15",
        datos_chat_dbisam["productos"],
    )

    assert deteccion is not None
    assert deteccion.clave == "productos_vendidos_stock_periodo"
    resultado = chat_dbisam.obtener_productos_vendidos_periodo(
        deteccion,
        "Lista los productos vendidos ayer con stock entre 0 y 15",
    )

    assert resultado["desde"] == date(2026, 4, 9)
    assert resultado["hasta"] == date(2026, 4, 9)
    assert [producto["codigo"] for producto in resultado["productos"]] == [
        "P-0",
        "P-15",
    ]


def test_filtra_ventas_en_fecha_corta_por_existencia_actual(
    monkeypatch, datos_chat_dbisam
):
    pregunta = (
        "Me puedes hacer una lista con los productos vendidos el 27/11/26 "
        'y cuya existencia sea igual o cercana a "0"?'
    )
    llamada = {}
    monkeypatch.setattr(
        chat_dbisam,
        "_fecha_actual_ventas",
        lambda: date(2026, 12, 3),
    )
    monkeypatch.setattr(
        chat_dbisam,
        "_leer_datos",
        lambda: {
            "deposito": "01",
            "productos": [
                {
                    "codigo": "P-0",
                    "nombre": "Cero",
                    "categoria": "General",
                    "marca": "",
                    "stock": 0.0,
                },
                {
                    "codigo": "P-15",
                    "nombre": "Quince",
                    "categoria": "General",
                    "marca": "",
                    "stock": 15.0,
                },
                {
                    "codigo": "P-16",
                    "nombre": "Dieciséis",
                    "categoria": "General",
                    "marca": "",
                    "stock": 16.0,
                },
                {
                    "codigo": "P-N1",
                    "nombre": "Negativo uno",
                    "categoria": "General",
                    "marca": "",
                    "stock": -1.0,
                },
                {
                    "codigo": "P-N15",
                    "nombre": "Negativo quince",
                    "categoria": "General",
                    "marca": "",
                    "stock": -15.0,
                },
                {
                    "codigo": "P-N16",
                    "nombre": "Negativo dieciséis",
                    "categoria": "General",
                    "marca": "",
                    "stock": -16.0,
                },
            ],
        },
    )

    def obtener_ventas(desde, hasta, *, incluir_productos=False):
        llamada.update(
            desde=desde,
            hasta=hasta,
            incluir_productos=incluir_productos,
        )
        return {
            "productos": [
                {"codigo": "P-0", "unidades_netas": 1.0},
                {"codigo": "P-15", "unidades_netas": 2.0},
                {"codigo": "P-16", "unidades_netas": 3.0},
                {"codigo": "P-N1", "unidades_netas": 4.0},
                {"codigo": "P-N15", "unidades_netas": 5.0},
                {"codigo": "P-N16", "unidades_netas": 6.0},
            ]
        }

    monkeypatch.setattr(
        estadisticas_ventas,
        "obtener_estadisticas",
        obtener_ventas,
    )
    deteccion = chat_dbisam.detectar(pregunta, datos_chat_dbisam["productos"])

    assert deteccion is not None
    assert deteccion.clave == "productos_vendidos_stock_periodo"
    assert (deteccion.stock_minimo, deteccion.stock_maximo) == (-15.0, 15.0)

    resultado = chat_dbisam.obtener_productos_vendidos_periodo(
        deteccion,
        pregunta,
    )

    assert llamada == {
        "desde": date(2026, 11, 27),
        "hasta": date(2026, 11, 27),
        "incluir_productos": True,
    }
    assert [producto["codigo"] for producto in resultado["productos"]] == [
        "P-0",
        "P-N15",
        "P-N1",
        "P-15",
    ]


@pytest.mark.parametrize(
    ("pregunta", "rango"),
    [
        (
            "Lista los productos vendidos la semana pasada con stock entre 0 y 15",
            "existencia actual entre 0 y 15 unidades",
        ),
        (
            "me puedes hacer una lista de todos los productos que se vendieron "
            "la semana pasada, cuya existencia sea cercana a 0?",
            "existencia actual entre -15 y 15 unidades",
        ),
    ],
)
def test_lista_de_ventas_ofrece_excel_sin_panel_estadistico(
    monkeypatch, datos_chat_dbisam, pregunta, rango
):
    monkeypatch.setattr(
        chat_dbisam,
        "obtener_productos_vendidos_stock_bajo_semana_anterior",
        lambda **_kwargs: {
            "desde": date(2026, 4, 6),
            "hasta": date(2026, 4, 12),
            "productos": [{"codigo": "A-1"}],
        },
    )

    respuesta = chat_dbisam.responder(pregunta)

    assert (
        respuesta["intencion"]
        == "productos_vendidos_stock_bajo_semana_anterior"
    )
    assert respuesta["estadisticas_disponibles"] is False
    assert respuesta["exportacion_disponible"] is True
    assert "Interpreté" not in respuesta["respuesta"]
    assert rango in respuesta["respuesta"]
    assert "sin fila de existencia" in respuesta["respuesta"]
    assert "Datos consultados: ventas del período y existencias actuales." in respuesta[
        "respuesta"
    ]
    assert "SinvDep" not in respuesta["respuesta"]
