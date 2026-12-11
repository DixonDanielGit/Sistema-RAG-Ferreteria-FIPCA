from datetime import date

import pytest

from app.services import ventas_postgres


@pytest.mark.parametrize(
    (
        "precio_final",
        "precio_sin_descuento",
        "costo",
        "descuento",
        "recargo",
    ),
    (
        (80.0, 100.0, 50.0, 20.0, 100.0),
        (110.0, 100.0, 125.0, -10.0, -20.0),
        (100.0, 100.0, 0.0, 0.0, None),
    ),
)
def test_detalle_postgres_calcula_porcentajes_con_datos_historicos(
    monkeypatch,
    precio_final,
    precio_sin_descuento,
    costo,
    descuento,
    recargo,
):
    fila = {
        "fecha_venta": date(2026, 12, 10),
        "documento": "F-1",
        "codigo": "A-1",
        "p_codigo": "A-1",
        "nombre": "Martillo",
        "cantidad_vendida": 2.0,
        "cantidad_actual": 5.0,
        "filas_existencia": 1,
        "precio_final_bruto": precio_final,
        "precio_sin_descuento_historico": precio_sin_descuento,
        "costo_historico": costo,
        "factor_referencia": None,
        "costo_actual_ext": 40.0,
        "p01_sin_impuesto": 120.0,
        "p01_total_ext": 120.0,
    }
    monkeypatch.setattr(
        ventas_postgres,
        "consultar_todos",
        lambda *_args, **_kwargs: [fila],
    )

    ventas = ventas_postgres.obtener_ventas_detalladas_periodo(
        date(2026, 12, 10),
        date(2026, 12, 10),
    )

    assert ventas[0]["porcentaje_descuento_historico"] == pytest.approx(
        descuento
    )
    assert ventas[0]["recargo_sobre_costo_historico"] == (
        None if recargo is None else pytest.approx(recargo)
    )
    assert ventas[0]["costo_historico"] == (
        None if costo == 0 else costo
    )
