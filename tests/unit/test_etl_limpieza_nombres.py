"""Limpieza del nombre base de los productos leidos de un catalogo.

Los proveedores usan rellenos ("-----", "***", "...") y agregan columnas
numericas como REF o UND P/EMP despues del nombre. Ninguno de esos datos forma
parte del nombre del producto; el ETL debe conservar el nombre base, descartar
las filas que no tengan un nombre util y no tocar nombres ni precios que ya
funcionaban.
"""

from decimal import Decimal

import pytest

from app.services import etl_service


@pytest.mark.parametrize(
    ("entrada", "esperado"),
    [
        ("Martillo de una ----- 123", "Martillo de una"),
        ("Cartucho --", "Cartucho"),
        ("Cemento gris ---- 25 Kg", "Cemento gris"),
        ("EP Blanco 522478 *** 3,79 kg", "EP Blanco 522478"),
    ],
)
def test_el_nombre_se_corta_antes_del_relleno(entrada, esperado):
    assert etl_service._limpiar_nombre_producto(entrada) == esperado


@pytest.mark.parametrize(
    "entrada",
    [
        "--- ----",
        "-- 1200 Kg",
        "*** 2,37 kg",
        "   ",
    ],
)
def test_un_nombre_hecho_solo_de_relleno_queda_vacio(entrada):
    assert etl_service._limpiar_nombre_producto(entrada) == ""


@pytest.mark.parametrize(
    "entrada",
    [
        'ABRAZADERA EMT 1/2"',
        "TORN. AUTO. C/PAN 12 X 3/4",
        "S-400 Epoxifenolico AB Gris",
        "TECH IMPORT 3M Cinta",
        "PAPEL LIJA 2000 9\"X11\"",
        "TUBO PVC 1/2 X 6 MTS",
        "ADHESIVO MONT.",
        "Voltaje:",
        "8 MTS.",
        "12345",
        "Tuberia 1/2 ... PVC",
    ],
)
def test_los_nombres_validos_no_se_modifican(entrada):
    assert etl_service._limpiar_nombre_producto(entrada) == entrada


@pytest.mark.parametrize(
    ("entrada", "precio", "esperado"),
    [
        ("TORN. AUTO. C/PAN 12 X 3/4 16.77 300", None, "TORN. AUTO. C/PAN 12 X 3/4"),
        ("TORN. AUTO. C/PAN 12 X 1 20.26 300", None, "TORN. AUTO. C/PAN 12 X 1"),
        ("TORN. AUTO. C/PAN 12 X 3/4 0.045", None, "TORN. AUTO. C/PAN 12 X 3/4"),
        (
            'UNION UNIVERSAL PVC 3/4" (SxS) 0,81',
            Decimal("0.81"),
            'UNION UNIVERSAL PVC 3/4" (SxS)',
        ),
        ("CINTA AISLANTE 100", None, "CINTA AISLANTE 100"),
        ("TORN. AUTO. C/PAN 10 X 3", None, "TORN. AUTO. C/PAN 10 X 3"),
        ("TUBO PVC 1/2 1.5", None, "TUBO PVC 1/2 1.5"),
        ("ALAMBRE DE ACERO 0,50", Decimal("5.00"), "ALAMBRE DE ACERO 0,50"),
    ],
)
def test_los_numeros_extra_del_final_se_descartan(entrada, precio, esperado):
    assert etl_service._quitar_numeros_extra_al_final(entrada, precio) == esperado


def _producto(nombre, codigo="ABC123"):
    return {
        "codigo": codigo,
        "nombre": nombre,
        "marca": None,
        "precio": Decimal("5.25"),
        "descuentos": Decimal("0.00"),
        "descripcion": None,
    }


def test_la_limpieza_final_conserva_nombres_y_precios_validos():
    productos, filas_error, detalles = etl_service._normalizar_nombres_extraidos(
        [
            _producto("Cartucho --"),
            _producto("TORN. AUTO. C/PAN 12 X 3/4 16.77 300", "TORN01"),
            _producto("S-400 Epoxifenolico AB Gris", "S400"),
        ],
        2,
        ["Fila 9: error previo"],
    )

    assert [producto["nombre"] for producto in productos] == [
        "Cartucho",
        "TORN. AUTO. C/PAN 12 X 3/4",
        "S-400 Epoxifenolico AB Gris",
    ]
    assert all(producto["precio"] == Decimal("5.25") for producto in productos)
    assert filas_error == 2
    assert detalles == ["Fila 9: error previo"]


def test_la_limpieza_final_descarta_filas_sin_nombre_util():
    productos, filas_error, detalles = etl_service._normalizar_nombres_extraidos(
        [
            _producto("--- ----", "531281"),
            _producto("*** 2,37 kg", "535382"),
            _producto("Martillo de una", "MART01"),
        ],
        0,
        [],
    )

    assert [producto["codigo"] for producto in productos] == ["MART01"]
    assert filas_error == 2
    assert detalles == ["2 fila(s) sin nombre util se descartaron"]


def test_la_extraccion_completa_limpia_el_nombre_y_respeta_el_precio():
    resultado = etl_service.extraer_catalogo_en_memoria(
        "catalogo.txt",
        (
            "codigo;nombre;precio\n"
            "ABC123;MARTILLO DE UNA ----- 123;5,25\n"
            "DEF456;TORN. AUTO. C/PAN 12 X 3/4 16.77 300;7,50\n"
        ).encode("utf-8"),
    )

    assert resultado["estado"] == "ok"
    assert [producto["nombre"] for producto in resultado["productos"]] == [
        "MARTILLO DE UNA",
        "TORN. AUTO. C/PAN 12 X 3/4",
    ]
    assert [producto["precio"] for producto in resultado["productos"]] == [
        Decimal("5.25"),
        Decimal("7.50"),
    ]
