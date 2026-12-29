from datetime import date

import pytest

from app.services import chat_dbisam, estadisticas_ventas


@pytest.fixture
def fuentes_ventas(monkeypatch, tmp_path):
    (tmp_path / "Anulaciones").mkdir()
    tablas = {
        "SOperacionInv.dat": [
            {
                "FTI_AUTOINCREMENT": 1,
                "FTI_DOCUMENTO": "F-1",
                "FTI_TIPO": 11,
                "FTI_STATUS": 1,
                "FTI_VISIBLE": True,
                "FTI_FECHAFACTURA": date(1899, 12, 30),
                "FTI_TOTALNETO": 100.0,
            },
            {
                "FTI_AUTOINCREMENT": 2,
                "FTI_DOCUMENTO": "F-2",
                "FTI_TIPO": 11,
                "FTI_STATUS": 1,
                "FTI_VISIBLE": True,
                "FTI_FECHAFACTURA": date(1899, 12, 30),
                "FTI_TOTALNETO": 200.0,
            },
            {
                "FTI_AUTOINCREMENT": 3,
                "FTI_DOCUMENTO": "F-3",
                "FTI_TIPO": 11,
                "FTI_STATUS": 1,
                "FTI_VISIBLE": True,
                "FTI_FECHAFACTURA": date(1899, 12, 30),
                "FTI_TOTALNETO": 300.0,
            },
            {
                "FTI_AUTOINCREMENT": 4,
                "FTI_DOCUMENTO": "I-1",
                "FTI_TIPO": 4,
                "FTI_STATUS": 1,
                "FTI_VISIBLE": True,
                "FTI_FECHAFACTURA": date(1899, 12, 30),
                "FTI_TOTALNETO": 900.0,
            },
            {
                "FTI_AUTOINCREMENT": 5,
                "FTI_DOCUMENTO": "F-5",
                "FTI_TIPO": 11,
                "FTI_STATUS": 1,
                "FTI_VISIBLE": True,
                "FTI_FECHAFACTURA": date(1899, 12, 30),
                "FTI_TOTALNETO": 500.0,
            },
            {
                "FTI_AUTOINCREMENT": 6,
                "FTI_DOCUMENTO": "C-1",
                "FTI_TIPO": 6,
                "FTI_STATUS": 1,
                "FTI_VISIBLE": True,
                "FTI_FECHAFACTURA": date(1899, 12, 30),
                "FTI_TOTALNETO": 75.0,
            },
        ],
        "SDetalleVenta.dat": [
            {
                "FDI_OPERACION_AUTOINCREMENT": 1,
                "FDI_DOCUMENTO": "F-1",
                "FDI_TIPOOPERACION": 11,
                "FDI_STATUS": 1,
                "FDI_CODIGO": "A-1",
                "FDI_CANTIDAD": 3.0,
                "FDI_FECHAOPERACION": date(2026, 4, 4),
            },
            {
                "FDI_OPERACION_AUTOINCREMENT": 1,
                "FDI_DOCUMENTO": "F-1",
                "FDI_TIPOOPERACION": 11,
                "FDI_STATUS": 1,
                "FDI_CODIGO": "B-2",
                "FDI_CANTIDAD": 1.0,
                "FDI_FECHAOPERACION": date(2026, 4, 4),
            },
            {
                "FDI_OPERACION_AUTOINCREMENT": 2,
                "FDI_DOCUMENTO": "F-2",
                "FDI_TIPOOPERACION": 11,
                "FDI_STATUS": 1,
                "FDI_CODIGO": "A-1",
                "FDI_CANTIDAD": 2.0,
                "FDI_FECHAOPERACION": date(2026, 4, 5),
            },
            {
                "FDI_OPERACION_AUTOINCREMENT": 3,
                "FDI_DOCUMENTO": "F-3",
                "FDI_TIPOOPERACION": 11,
                "FDI_STATUS": 1,
                "FDI_CODIGO": "C-3",
                "FDI_CANTIDAD": 7.0,
                "FDI_FECHAOPERACION": date(2026, 4, 5),
            },
            {
                "FDI_OPERACION_AUTOINCREMENT": 4,
                "FDI_DOCUMENTO": "I-1",
                "FDI_TIPOOPERACION": 4,
                "FDI_STATUS": 1,
                "FDI_CODIGO": "C-3",
                "FDI_CANTIDAD": 100.0,
                "FDI_FECHAOPERACION": date(2026, 4, 5),
            },
        ],
        "SDetalleCompra.dat": [
            {
                "FDI_OPERACION_AUTOINCREMENT": 6,
                "FDI_DOCUMENTO": "C-1",
                "FDI_TIPOOPERACION": 6,
                "FDI_STATUS": 1,
                "FDI_CODIGO": "A-1",
                "FDI_CANTIDAD": 3.0,
                "FDI_FECHAOPERACION": date(2026, 4, 5),
            },
        ],
        "Anulaciones": [
            {"FTI_AUTOINCREMENT": 3, "FTI_TIPO": 11},
        ],
        "Sinventario.dat": [
            {"FI_CODIGO": "A-1", "FI_DESCRIPCION": "Martillo"},
            {"FI_CODIGO": "B-2", "FI_DESCRIPCION": "Taladro"},
            {"FI_CODIGO": "C-3", "FI_DESCRIPCION": "Cinta"},
            {"FI_CODIGO": "D-4", "FI_DESCRIPCION": "Lima"},
        ],
    }

    def leer_tabla(ruta, _campos):
        if ruta.parent.name == "Anulaciones":
            return tablas["Anulaciones"]
        return tablas[ruta.name]

    monkeypatch.setattr(estadisticas_ventas, "RUTA_DBISAM", tmp_path)
    monkeypatch.setattr(estadisticas_ventas, "leer_tabla_dbisam", leer_tabla)
    return tablas


def test_calcula_ventas_del_rango_y_excluye_anulaciones_y_cabeceras_vacias(
    fuentes_ventas,
):
    datos = estadisticas_ventas.obtener_estadisticas(
        date(2026, 4, 4), date(2026, 4, 5)
    )

    assert datos["resumen"] == {
        "total_neto": 300.0,
        "ventas_validas": 2,
        "unidades_netas": 6.0,
        "promedio_neto": 150.0,
        "productos_sin_ventas": 2,
    }
    assert datos["agrupacion"] == "dia"
    assert datos["tendencia"] == [
        {
            "periodo": "2026-04-04",
            "total_neto": 100.0,
            "unidades_netas": 4.0,
        },
        {
            "periodo": "2026-04-05",
            "total_neto": 200.0,
            "unidades_netas": 2.0,
        },
    ]
    assert datos["totales_por_dia"] == [
        {"fecha": date(2026, 4, 4), "total_neto": 100.0},
        {"fecha": date(2026, 4, 5), "total_neto": 200.0},
    ]
    assert [producto["codigo"] for producto in datos["mas_vendidos"]] == [
        "A-1",
        "B-2",
    ]
    assert [producto["codigo"] for producto in datos["menos_vendidos"]] == [
        "B-2",
        "A-1",
    ]


def test_calcula_ticket_extremos_promedios_y_ultima_venta(fuentes_ventas):
    datos = estadisticas_ventas.obtener_resumen_ventas_avanzado(
        date(2026, 4, 4), date(2026, 4, 5)
    )

    assert datos["ventas_validas"] == 2
    assert datos["total_neto"] == 300.0
    assert datos["ticket_promedio"] == 150.0
    assert datos["promedio_diario_calendario"] == 150.0
    assert datos["promedio_diario_activo"] == 150.0
    assert datos["venta_mas_alta"]["documento"] == "F-2"
    assert datos["venta_mas_baja"]["documento"] == "F-1"
    assert datos["ultima_venta"] == {
        "documento": "F-2",
        "fecha": date(2026, 4, 5),
        "total_neto": 200.0,
    }


def test_calcula_compras_validas_y_ultima_compra(fuentes_ventas):
    datos = estadisticas_ventas.obtener_estadisticas_compras(
        date(2026, 4, 5), date(2026, 4, 5)
    )

    assert datos["compras_validas"] == 1
    assert datos["total_neto"] == 75.0
    assert datos["unidades"] == 3.0
    assert datos["ultima_compra"] == {
        "documento": "C-1",
        "fecha": date(2026, 4, 5),
        "total_neto": 75.0,
    }


def test_obtiene_lineas_del_dia_con_stock_y_precios_sin_incluir_anuladas(
    monkeypatch, tmp_path
):
    (tmp_path / "Anulaciones").mkdir()
    tablas = {
        "SOperacionInv.dat": [
            {
                "FTI_AUTOINCREMENT": 1,
                "FTI_DOCUMENTO": "F-1",
                "FTI_TIPO": 11,
                "FTI_STATUS": 1,
                "FTI_VISIBLE": True,
            },
            {
                "FTI_AUTOINCREMENT": 2,
                "FTI_DOCUMENTO": "F-2",
                "FTI_TIPO": 11,
                "FTI_STATUS": 1,
                "FTI_VISIBLE": True,
            },
            {
                "FTI_AUTOINCREMENT": 3,
                "FTI_DOCUMENTO": "F-3",
                "FTI_TIPO": 11,
                "FTI_STATUS": 1,
                "FTI_VISIBLE": True,
            },
        ],
        "SDetalleVenta.dat": [
            {
                "FDI_OPERACION_AUTOINCREMENT": 1,
                "FDI_DOCUMENTO": "F-1",
                "FDI_TIPOOPERACION": 11,
                "FDI_STATUS": 1,
                "FDI_CODIGO": "A-1",
                "FDI_CANTIDAD": 2.0,
                "FDI_FECHAOPERACION": date(2026, 12, 4),
                "FDI_PRECIOSINDESCUENTO": 80.0,
                "FDI_PRECIOCONDESCUENTO": 80.0,
                "FDI_COSTOACTUALEXT": 40.0,
            },
            {
                "FDI_OPERACION_AUTOINCREMENT": 2,
                "FDI_DOCUMENTO": "F-2",
                "FDI_TIPOOPERACION": 11,
                "FDI_STATUS": 1,
                "FDI_CODIGO": "A-1",
                "FDI_CANTIDAD": 5.0,
                "FDI_FECHAOPERACION": date(2026, 12, 4),
                "FDI_PRECIOSINDESCUENTO": 100.0,
                "FDI_PRECIOCONDESCUENTO": 70.0,
            },
            {
                "FDI_OPERACION_AUTOINCREMENT": 3,
                "FDI_DOCUMENTO": "F-3",
                "FDI_TIPOOPERACION": 11,
                "FDI_STATUS": 1,
                "FDI_CODIGO": "A-1",
                "FDI_CANTIDAD": 3.0,
                "FDI_FECHAOPERACION": date(2026, 12, 3),
                "FDI_PRECIOSINDESCUENTO": 100.0,
                "FDI_PRECIOCONDESCUENTO": 90.0,
            },
        ],
        "a2InvCostosPrecios.dat": [
            {
                "FIC_CODEITEM": "A-1",
                "FIC_P01PRECIOSINIMPUESTO": 100.0,
            }
        ],
        "Anulaciones": [{"FTI_AUTOINCREMENT": 2, "FTI_TIPO": 11}],
    }

    def leer_tabla(ruta, _campos):
        if ruta.parent.name == "Anulaciones":
            return tablas["Anulaciones"]
        return tablas[ruta.name]

    monkeypatch.setattr(estadisticas_ventas, "RUTA_DBISAM", tmp_path)
    monkeypatch.setattr(estadisticas_ventas, "leer_tabla_dbisam", leer_tabla)
    monkeypatch.setattr(
        chat_dbisam,
        "obtener_catalogo_actual",
        lambda: {
            "productos": [
                {
                    "codigo": "A-1",
                    "nombre": "Martillo",
                    "stock": 7.0,
                }
            ]
        },
    )

    ventas = estadisticas_ventas.obtener_ventas_detalladas_fecha(
        date(2026, 12, 4)
    )

    assert ventas == [
        {
            "fecha_venta": date(2026, 12, 4),
            "documento": "F-1",
            "codigo": "A-1",
            "nombre": "Martillo",
            "cantidad_vendida": 2.0,
            "cantidad_actual": 7.0,
            "precio_venta": 100.0,
            "precio_final": 80.0,
            "precio_sin_descuento_historico": 80.0,
            "costo_historico": 40.0,
            "porcentaje_descuento_historico": 0.0,
            "recargo_sobre_costo_historico": 100.0,
            "precio_final_bruto": 80.0,
            "precio_final_es_usd": True,
            "precio_unidad_bcv_dbisam": None,
            "precio_base": None,
            "porcentaje_descuento": 0.2,
        }
    ]
    tablas["SDetalleVenta.dat"].append(
        {
            "FDI_OPERACION_AUTOINCREMENT": 1,
            "FDI_DOCUMENTO": "F-1",
            "FDI_TIPOOPERACION": 11,
            "FDI_STATUS": 1,
            "FDI_CODIGO": "A-1",
            "FDI_CANTIDAD": 1.0,
            "FDI_FECHAOPERACION": date(2026, 12, 4),
            "FDI_PRECIOSINDESCUENTO": 100.0,
            "FDI_PRECIOCONDESCUENTO": 110.0,
        }
    )
    ventas_con_precio_superior = estadisticas_ventas.obtener_ventas_detalladas_fecha(
        date(2026, 12, 4)
    )
    assert ventas_con_precio_superior[1]["porcentaje_descuento"] == pytest.approx(
        -0.1
    )

    tablas["a2InvCostosPrecios.dat"][0]["FIC_P01PRECIOSINIMPUESTO"] = 0.0
    ventas_sin_pvp = estadisticas_ventas.obtener_ventas_detalladas_fecha(
        date(2026, 12, 4)
    )
    assert ventas_sin_pvp[0]["precio_venta"] is None
    assert ventas_sin_pvp[0]["porcentaje_descuento"] == 0.0

    ventas_periodo = estadisticas_ventas.obtener_ventas_detalladas_periodo(
        date(2026, 12, 3),
        date(2026, 12, 4),
    )
    assert sorted(venta["cantidad_vendida"] for venta in ventas_periodo) == [
        1.0,
        2.0,
        3.0,
    ]


def test_ventas_detalladas_falla_si_hay_varios_depositos(monkeypatch, tmp_path):
    (tmp_path / "Anulaciones").mkdir()
    monkeypatch.setattr(estadisticas_ventas, "RUTA_DBISAM", tmp_path)
    monkeypatch.setattr(
        estadisticas_ventas,
        "leer_tabla_dbisam",
        lambda *_args: [],
    )

    def varios_depositos():
        raise chat_dbisam.FuenteDBISAMNoDisponible(
            "La copia DBISAM contiene varios depósitos."
        )

    monkeypatch.setattr(
        chat_dbisam, "obtener_catalogo_actual", varios_depositos
    )

    with pytest.raises(
        chat_dbisam.FuenteDBISAMNoDisponible,
        match="varios depósitos",
    ):
        estadisticas_ventas.obtener_ventas_detalladas_fecha(
            date(2026, 12, 4)
        )


def test_incluye_unidades_por_todo_el_catalogo_solo_si_se_solicitan(
    fuentes_ventas,
):
    desde = date(2026, 4, 4)
    hasta = date(2026, 4, 5)

    publico = estadisticas_ventas.obtener_estadisticas(desde, hasta)
    interno = estadisticas_ventas.obtener_estadisticas(
        desde, hasta, incluir_productos=True
    )

    assert "productos" not in publico
    assert {
        producto["codigo"]: producto["unidades_netas"]
        for producto in interno["productos"]
    } == {
        "A-1": 5.0,
        "B-2": 1.0,
        "C-3": 0.0,
        "D-4": 0.0,
    }


def test_la_anulacion_se_compara_por_identificador_y_tipo(fuentes_ventas):
    fuentes_ventas["Anulaciones"].append(
        {"FTI_AUTOINCREMENT": 1, "FTI_TIPO": 4}
    )

    datos = estadisticas_ventas.obtener_estadisticas(
        date(2026, 4, 4), date(2026, 4, 4)
    )

    assert datos["resumen"]["ventas_validas"] == 1
    assert datos["resumen"]["total_neto"] == 100.0


@pytest.mark.parametrize(
    ("desde", "hasta", "agrupacion"),
    [
        (date(2026, 4, 1), date(2026, 5, 15), "semana"),
        (date(2026, 1, 1), date(2026, 7, 5), "mes"),
    ],
)
def test_elige_agrupacion_semanal_o_mensual(
    fuentes_ventas, desde, hasta, agrupacion
):
    datos = estadisticas_ventas.obtener_estadisticas(desde, hasta)

    assert datos["agrupacion"] == agrupacion
    assert datos["tendencia"]


def test_rango_invertido_se_rechaza_antes_de_leer_datos(monkeypatch):
    def no_debe_leer():
        raise AssertionError("no debe cargar fuentes")

    monkeypatch.setattr(estadisticas_ventas, "_leer_fuentes", no_debe_leer)

    with pytest.raises(ValueError, match="fecha inicial"):
        estadisticas_ventas.obtener_estadisticas(
            date(2026, 4, 5), date(2026, 4, 4)
        )


def test_rango_mayor_a_diez_anos_se_rechaza(fuentes_ventas):
    with pytest.raises(ValueError, match="10 años"):
        estadisticas_ventas.obtener_estadisticas(
            date(2010, 1, 1), date(2026, 1, 1)
        )


def test_rechaza_fechas_distintas_entre_lineas_de_una_venta(fuentes_ventas):
    fuentes_ventas["SDetalleVenta.dat"].append(
        {
            "FDI_OPERACION_AUTOINCREMENT": 1,
            "FDI_DOCUMENTO": "F-1",
            "FDI_TIPOOPERACION": 11,
            "FDI_STATUS": 1,
            "FDI_CODIGO": "A-1",
            "FDI_CANTIDAD": 1.0,
            "FDI_FECHAOPERACION": date(2026, 4, 3),
        }
    )

    with pytest.raises(
        chat_dbisam.FuenteDBISAMNoDisponible,
        match="fechas de operación distintas",
    ):
        estadisticas_ventas.obtener_estadisticas(
            date(2026, 4, 4), date(2026, 4, 5)
        )


def test_rechaza_fecha_sentinela_de_dbisam(fuentes_ventas):
    fuentes_ventas["SDetalleVenta.dat"][0]["FDI_FECHAOPERACION"] = date(
        1899, 12, 30
    )

    with pytest.raises(
        chat_dbisam.FuenteDBISAMNoDisponible,
        match="fecha de operación válida",
    ):
        estadisticas_ventas.obtener_estadisticas(
            date(2026, 4, 4), date(2026, 4, 5)
        )


def test_un_detalle_sin_cabecera_no_se_omite_silenciosamente(fuentes_ventas):
    fuentes_ventas["SDetalleVenta.dat"].append(
        {
            "FDI_OPERACION_AUTOINCREMENT": 99,
            "FDI_DOCUMENTO": "F-99",
            "FDI_TIPOOPERACION": 11,
            "FDI_STATUS": 1,
            "FDI_CODIGO": "A-1",
            "FDI_CANTIDAD": 1.0,
        }
    )

    with pytest.raises(
        chat_dbisam.FuenteDBISAMNoDisponible,
        match="sin cabecera",
    ):
        estadisticas_ventas.obtener_estadisticas(
            date(2026, 4, 4), date(2026, 4, 5)
        )


def test_normaliza_precios_a_usd_y_excluye_lineas_sin_precio(
    monkeypatch, tmp_path
):
    (tmp_path / "Anulaciones").mkdir()
    tablas = {
        "SOperacionInv.dat": [
            {
                "FTI_AUTOINCREMENT": 1,
                "FTI_DOCUMENTO": "F-1",
                "FTI_TIPO": 11,
                "FTI_STATUS": 1,
                "FTI_VISIBLE": True,
                "FTI_FACTORREFERENCIA": 1100.0,
            }
        ],
        "SDetalleVenta.dat": [
            {
                "FDI_OPERACION_AUTOINCREMENT": 1,
                "FDI_DOCUMENTO": "F-1",
                "FDI_TIPOOPERACION": 11,
                "FDI_STATUS": 1,
                "FDI_CODIGO": "A-1",
                "FDI_CANTIDAD": 2.0,
                "FDI_FECHAOPERACION": date(2026, 12, 4),
                "FDI_PRECIOCONDESCUENTO": 880.0,
            },
            {
                "FDI_OPERACION_AUTOINCREMENT": 1,
                "FDI_DOCUMENTO": "F-1",
                "FDI_TIPOOPERACION": 11,
                "FDI_STATUS": 1,
                "FDI_CODIGO": "B-2",
                "FDI_CANTIDAD": 1.0,
                "FDI_FECHAOPERACION": date(2026, 12, 4),
                "FDI_PRECIOCONDESCUENTO": 5.4,
            },
            {
                "FDI_OPERACION_AUTOINCREMENT": 1,
                "FDI_DOCUMENTO": "F-1",
                "FDI_TIPOOPERACION": 11,
                "FDI_STATUS": 1,
                "FDI_CODIGO": "C-3",
                "FDI_CANTIDAD": 1.0,
                "FDI_FECHAOPERACION": date(2026, 12, 4),
                "FDI_PRECIOCONDESCUENTO": 0.0,
            },
        ],
        "a2InvCostosPrecios.dat": [
            {
                "FIC_CODEITEM": "A-1",
                "FIC_COSTOACTEXTRANJERO": 7.0,
                "FIC_P01PRECIOSINIMPUESTO": -14107.99,
                "FIC_P01PRECIOTOTALEXT": 0.8,
            },
            {
                "FIC_CODEITEM": "B-2",
                "FIC_COSTOACTEXTRANJERO": 4.5,
                "FIC_P01PRECIOSINIMPUESTO": 6600.0,
                "FIC_P01PRECIOTOTALEXT": 6.0,
            },
            {
                "FIC_CODEITEM": "C-3",
                "FIC_COSTOACTEXTRANJERO": None,
                "FIC_P01PRECIOSINIMPUESTO": 100.0,
                "FIC_P01PRECIOTOTALEXT": 1.0,
            },
        ],
        "Anulaciones": [],
    }
    monkeypatch.setattr(estadisticas_ventas, "RUTA_DBISAM", tmp_path)
    monkeypatch.setattr(
        estadisticas_ventas,
        "leer_tabla_dbisam",
        lambda ruta, _campos: (
            tablas["Anulaciones"]
            if ruta.parent.name == "Anulaciones"
            else tablas[ruta.name]
        ),
    )
    monkeypatch.setattr(
        chat_dbisam,
        "obtener_catalogo_actual",
        lambda: {
            "productos": [
                {"codigo": "A-1", "nombre": "Brocha", "stock": 5.0},
                {"codigo": "B-2", "nombre": "Taladro", "stock": 3.0},
                {"codigo": "C-3", "nombre": "Sin precio", "stock": 2.0},
            ]
        },
    )

    ventas = estadisticas_ventas.obtener_ventas_detalladas_fecha(
        date(2026, 12, 4)
    )

    assert len(ventas) == 2
    assert ventas[0]["codigo"] == "A-1"
    assert ventas[0]["precio_final"] == pytest.approx(0.8)
    assert ventas[0]["precio_final_bruto"] == pytest.approx(880.0)
    assert ventas[0]["precio_final_es_usd"] is False
    assert ventas[0]["precio_venta"] == pytest.approx(0.8)
    assert ventas[0]["precio_unidad_bcv_dbisam"] == pytest.approx(0.8)
    assert ventas[0]["precio_base"] == pytest.approx(7.0)
    assert ventas[0]["porcentaje_descuento"] == pytest.approx(0.0)

    assert ventas[1]["codigo"] == "B-2"
    assert ventas[1]["precio_final"] == pytest.approx(5.4)
    assert ventas[1]["precio_final_bruto"] == pytest.approx(5.4)
    assert ventas[1]["precio_final_es_usd"] is True
    assert ventas[1]["precio_venta"] == pytest.approx(6.0)
    assert ventas[1]["precio_unidad_bcv_dbisam"] == pytest.approx(6.0)
    assert ventas[1]["precio_base"] == pytest.approx(4.5)
    assert ventas[1]["porcentaje_descuento"] == pytest.approx(0.1)
