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


def test_estadisticas_no_se_generan_para_una_pregunta_sin_intencion():
    with pytest.raises(ValueError, match="No hay estadísticas disponibles"):
        chat_estadisticas.generar_estadisticas("¿Qué clima hará mañana?")


def test_pdf_se_genera_conteniendo_el_informe():
    informe = chat_estadisticas.generar_estadisticas("Top 3 productos más vendidos")

    documento = chat_estadisticas.generar_pdf(informe)

    assert documento.startswith(b"%PDF-")
    assert len(documento) > 500
