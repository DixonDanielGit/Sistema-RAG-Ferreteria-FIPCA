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
    assert "factor_referencia" in ventas[0]


def test_detalle_postgres_expone_factor_referencia_de_la_factura(
    monkeypatch,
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
        "precio_final_bruto": 88000.0,
        "precio_sin_descuento_historico": 100.0,
        "costo_historico": 50.0,
        "factor_referencia": 1100.0,
        "costo_actual_ext": 40.0,
        "p01_sin_impuesto": 120.0,
        "p01_total_ext": 90.0,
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

    assert ventas[0]["factor_referencia"] == pytest.approx(1100.0)


def test_normalizar_anulacion_extrae_documento():
    import datetime as dt
    from app.services.dbisam_sync_normalizacion import normalizar_anulacion

    reg, inc = normalizar_anulacion(
        {
            "FTI_AUTOINCREMENT": 2386,
            "FTI_TIPO": 11,
            "FTI_DOCUMENTO": " 00063264 ",
            "FTI_FECHAEMISION": dt.datetime(2026, 12, 17, 0, 0),
        }
    )
    assert inc == []
    assert reg == {
        "id_operacion": 2386,
        "tipo": 11,
        "documento": "00063264",
        "fecha_emision": dt.date(2026, 12, 17),
    }

    reg_sin_doc, inc_sin_doc = normalizar_anulacion(
        {"FTI_AUTOINCREMENT": 1, "FTI_TIPO": 11}
    )
    assert inc_sin_doc == []
    assert reg_sin_doc == {
        "id_operacion": 1,
        "tipo": 11,
        "documento": None,
        "fecha_emision": None,
    }


def test_obtener_estadisticas_cruza_anulaciones_por_documento(monkeypatch):
    consultas: list[str] = []

    def fake_uno(sql, *_args, **_kwargs):
        consultas.append(sql)
        if "ventas_validas" in sql:
            return {"ventas_validas": 1, "total_neto": 100.0, "unidades_netas": 2.0}
        if "dbisam_sync_estado" in sql:
            return {"ultimo_resultado": "ok", "ultima_carga": None}
        return {"cantidad": 0}

    def fake_todos(sql, *_args, **_kwargs):
        consultas.append(sql)
        if "FROM ventas_dia vd" in sql:
            return [
                {
                    "fecha_operacion": date(2026, 12, 16),
                    "total_neto": 100.0,
                    "unidades": 2.0,
                }
            ]
        return []

    monkeypatch.setattr(ventas_postgres, "consultar_uno", fake_uno)
    monkeypatch.setattr(ventas_postgres, "consultar_todos", fake_todos)

    res = ventas_postgres.obtener_estadisticas(
        date(2026, 12, 16),
        date(2026, 12, 16),
    )
    assert res["resumen"]["total_neto"] == 100.0
    assert res["totales_por_dia"] == [
        {"fecha": date(2026, 12, 16), "total_neto": 100.0}
    ]
    sql_anulaciones = [q for q in consultas if "dbisam_anulacion" in q]
    assert sql_anulaciones
    for q in sql_anulaciones:
        assert "a.documento = v.documento" in q
        assert "a.id_operacion = v.id_operacion" not in q


def test_upsert_operacion_lineas_soporta_compras(monkeypatch):
    from app.services import dbisam_sync

    sqls: list[str] = []

    class FakeCursor:
        rowcount = 1

        def execute(self, sql, *_args):
            sqls.append(sql)

    monkeypatch.setattr(
        dbisam_sync,
        "_ejecutar_lotes",
        lambda _cur, sql, _tuplas, _tpl, _ps: sqls.append(sql) or 1,
    )
    linea = {
        "id_linea": 6650,
        "id_operacion": 51975,
        "linea": 9,
        "documento": "09122026",
        "tipo_operacion": 6,
        "estado": 1,
        "visible": True,
        "codigo": "SPAC-2",
        "cantidad": 4.0,
        "fecha_operacion": date(2026, 12, 9),
        "precio_con_descuento": 13.13,
        "precio_sin_descuento": 13.13,
        "costo_actual_ext": None,
    }
    escritas = dbisam_sync._upsert_operacion_lineas(
        FakeCursor(),
        "dbisam_compra_linea",
        [linea],
        reconciliar=True,
        page_size=100,
    )
    assert escritas == 2
    assert any("INSERT INTO dbisam_compra_linea" in q for q in sqls)
    assert any("UPDATE dbisam_compra_linea" in q for q in sqls)


def test_estadisticas_y_resumen_avanzado_restan_devoluciones_tipo_12(monkeypatch):
    sqls: list[str] = []

    def fake_uno(sql, *_args, **_kwargs):
        sqls.append(sql)
        if "ventas_validas" in sql:
            return {
                "ventas_validas": 139,
                "total_neto": 2619067.66,
                "unidades_netas": 1092.75,
            }
        if "dbisam_sync_estado" in sql:
            return {"ultimo_resultado": "ok", "ultima_carga": None}
        return {
            "cantidad": 0,
            "fecha_operacion": date(2026, 12, 17),
            "documento": "F-1",
            "total_neto": 100.0,
        }

    def fake_todos(sql, *_args, **_kwargs):
        sqls.append(sql)
        if "SELECT v.id_operacion, v.tipo, v.documento" in sql:
            return [
                {"id_operacion": 1, "tipo": 11, "documento": "F-1", "fecha_operacion": date(2026, 12, 17), "total_neto": 2961418.46},
                {"id_operacion": 2, "tipo": 12, "documento": "NC-1", "fecha_operacion": date(2026, 12, 17), "total_neto": 342350.80},
            ]
        return []

    monkeypatch.setattr(ventas_postgres, "consultar_uno", fake_uno)
    monkeypatch.setattr(ventas_postgres, "consultar_todos", fake_todos)

    est = ventas_postgres.obtener_estadisticas(date(2026, 12, 17), date(2026, 12, 17))
    assert est["resumen"]["total_neto"] == 2619067.66
    assert any("CASE WHEN v.tipo = 12 THEN -v.total_neto" in q for q in sqls)

    avanzado = ventas_postgres.obtener_resumen_ventas_avanzado(date(2026, 12, 17), date(2026, 12, 17))
    assert avanzado["total_neto"] == 2619067.66
    assert avanzado["ventas_validas"] == 1
