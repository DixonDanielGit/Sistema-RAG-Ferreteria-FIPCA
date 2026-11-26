import fitz
import pytest

from app.services import chat_estadisticas


def _valores(informe):
    return {indicador["etiqueta"]: indicador["valor"] for indicador in informe["indicadores"]}


def test_estadisticas_de_ventas_explican_el_promedio_por_transaccion():
    informe = chat_estadisticas.generar_estadisticas("¿Cuánto se vendió hoy?")
    valores = _valores(informe)

    assert informe["intencion"] == "ventas_hoy"
    assert valores["Ventas registradas"] == "$387.50"
    assert valores["Transacciones"] == "12"
    assert valores["Promedio por transacción"] == "$32.29"
    assert "promedio fue $32.29" in informe["lectura"]


def test_estadisticas_de_stock_muestran_faltante_y_productos():
    informe = chat_estadisticas.generar_estadisticas(
        "¿Qué productos tienen poco stock?"
    )
    valores = _valores(informe)

    assert valores["Productos en o bajo mínimo"] == "3"
    assert valores["Unidades para llegar al mínimo"] == "15"
    assert len(informe["detalles"]) == 3


def test_graficos_seleccionan_el_tipo_adecuado_y_conservan_los_datos():
    ventas = chat_estadisticas.generar_estadisticas("¿Cuánto se vendió hoy?")
    stock_bajo = chat_estadisticas.generar_estadisticas(
        "¿Qué productos tienen poco stock?"
    )
    pareto = chat_estadisticas.generar_estadisticas(
        "Top 3 productos más vendidos"
    )
    inventario = chat_estadisticas.generar_estadisticas(
        "¿Cuántas unidades hay en inventario?"
    )
    producto = chat_estadisticas.generar_estadisticas(
        "¿Cuánto stock tiene el TAL-650?"
    )

    assert ventas["grafico"]["tipo"] == "circular"
    assert sum(punto["valor"] for punto in ventas["grafico"]["valores"]) == 17

    assert stock_bajo["grafico"]["tipo"] == "barras_apiladas"
    for punto in stock_bajo["grafico"]["valores"]:
        assert punto["valor"] + punto["valor_secundario"] == next(
            producto["stock_minimo"]
            for producto in chat_estadisticas.chat_demo._cargar_datos()[
                "productos"
            ]
            if producto["nombre"] == punto["etiqueta"]
        )

    assert pareto["grafico"]["tipo"] == "pareto"
    assert pareto["grafico"]["valores"][-1]["acumulado"] == 1
    assert inventario["grafico"]["tipo"] == "circular"
    assert producto["grafico"]["tipo"] == "barras"


@pytest.mark.parametrize(
    "pregunta,tipo_grafico",
    [
        ("¿Cuánto se vendió hoy?", "circular"),
        ("¿Qué productos tienen poco stock?", "barras_apiladas"),
        ("Top 3 productos más vendidos", "pareto"),
        ("¿Cuántas unidades hay en inventario?", "circular"),
        ("¿Cuánto stock tiene el TAL-650?", "barras"),
    ],
)
def test_pdf_incluye_el_grafico_del_informe(pregunta, tipo_grafico):
    informe = chat_estadisticas.generar_estadisticas(pregunta)
    archivo = chat_estadisticas.generar_pdf(informe)

    with fitz.open(stream=archivo, filetype="pdf") as documento:
        assert len(documento) == 1
        assert informe["grafico"]["titulo"] in documento[0].get_text()
        assert len(documento[0].get_drawings()) > 5


def test_estadisticas_no_se_generan_para_una_pregunta_sin_intencion():
    with pytest.raises(ValueError, match="No hay estadísticas disponibles"):
        chat_estadisticas.generar_estadisticas("¿Qué clima hará mañana?")


def test_pdf_se_genera_conteniendo_el_informe():
    informe = chat_estadisticas.generar_estadisticas("Top 3 productos más vendidos")

    documento = chat_estadisticas.generar_pdf(informe)

    assert documento.startswith(b"%PDF-")
    assert len(documento) > 500
