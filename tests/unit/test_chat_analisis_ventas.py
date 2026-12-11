from datetime import date

import pytest

from app.services import chat_analisis_ventas, ventas_precios


@pytest.mark.parametrize(
    ("pregunta", "metrica", "operador", "valor", "valor_maximo"),
    (
        (
            "Lista los productos con recargo sobre costo negativo",
            "recargo_sobre_costo",
            "negativo",
            None,
            None,
        ),
        (
            "Ventas con recargo sobre costo positivo",
            "recargo_sobre_costo",
            "positivo",
            None,
            None,
        ),
        (
            "Dame ventas con descuento cero",
            "descuento",
            "cero",
            None,
            None,
        ),
        (
            "Ventas con descuentos mayores a 5,5%",
            "descuento",
            "mayor",
            5.5,
            None,
        ),
        (
            "Ventas con recargo sobre costo entre -5% y 10%",
            "recargo_sobre_costo",
            "entre",
            -5.0,
            10.0,
        ),
        (
            "Ventas con descuento >= 0%",
            "descuento",
            "mayor_igual",
            0.0,
            None,
        ),
    ),
)
def test_detecta_filtros_de_porcentaje_administrativos(
    pregunta, metrica, operador, valor, valor_maximo
):
    consulta = chat_analisis_ventas.detectar_consulta(pregunta)

    assert consulta is not None
    assert consulta.metrica == metrica
    assert consulta.operador == operador
    assert consulta.valor == valor
    assert consulta.valor_maximo == valor_maximo


def test_rechaza_rango_de_porcentaje_invertido_con_error_explicito():
    consulta = chat_analisis_ventas.detectar_consulta(
        "Descuentos entre 20% y 10%"
    )

    assert consulta is not None
    assert consulta.error == (
        "El límite inicial del porcentaje no puede superar el final."
    )


def test_reconoce_recargo_sin_mencionar_costo_y_rechaza_signos_conflictivos():
    recargo = chat_analisis_ventas.detectar_consulta(
        "Ventas con recargo negativo"
    )
    ambiguo = chat_analisis_ventas.detectar_consulta(
        "Ventas con descuento positivo o negativo"
    )

    assert recargo is not None
    assert recargo.metrica == "recargo_sobre_costo"
    assert recargo.operador == "negativo"
    assert ambiguo is not None
    assert ambiguo.error == (
        "Indica si buscas porcentajes negativos, iguales a cero o positivos."
    )


@pytest.mark.parametrize(
    (
        "precio_sin_descuento",
        "precio_con_descuento",
        "costo",
        "descuento",
        "recargo",
    ),
    (
        (100.0, 80.0, 50.0, 20.0, 100.0),
        (100.0, 110.0, 125.0, -10.0, -20.0),
        (100.0, 100.0, 100.0, 0.0, 0.0),
        (None, 50.0, 50.0, None, None),
        (100.0, 80.0, 0.0, 20.0, None),
    ),
)
def test_calcula_porcentajes_historicos_con_signos_y_bases_invalidas(
    precio_sin_descuento,
    precio_con_descuento,
    costo,
    descuento,
    recargo,
):
    assert ventas_precios.porcentajes_historicos_venta(
        precio_sin_descuento,
        precio_con_descuento,
        costo,
    ) == (descuento, recargo)


def test_analiza_signos_y_no_calculables_sin_confundirlos_con_cero():
    lineas = [
        {
            "porcentaje_descuento_historico": 20.0,
            "recargo_sobre_costo_historico": 100.0,
        },
        {
            "porcentaje_descuento_historico": -10.0,
            "recargo_sobre_costo_historico": -20.0,
        },
        {
            "porcentaje_descuento_historico": 0.0,
            "recargo_sobre_costo_historico": 25.0,
        },
        {
            "porcentaje_descuento_historico": None,
            "recargo_sobre_costo_historico": None,
        },
    ]
    consulta = chat_analisis_ventas.detectar_consulta(
        "Ventas con descuento positivo"
    )
    assert consulta is not None

    resultado = chat_analisis_ventas.analizar_lineas(
        consulta,
        lineas,
        date(2026, 12, 1),
        date(2026, 12, 11),
        "este mes",
    )

    assert resultado.lineas == (lineas[0],)
    assert resultado.cantidad_calculable == 3
    assert resultado.cantidad_no_calculable == 1
    assert (resultado.negativos, resultado.ceros, resultado.positivos) == (
        1,
        1,
        1,
    )
    assert resultado.promedio == pytest.approx(10 / 3)
