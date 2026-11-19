"""Validacion y reparacion de codigos y nombres extraidos del catalogo.

Cubre las reglas que impiden guardar como producto una presentacion ("Tambor
220 Kg"), una medida ("100 KG"), una cantidad ("12") o un precio ("4,13"), y
la recuperacion del nombre real cuando el lector lo dejo en otra columna.
"""

from decimal import Decimal

import pytest

from app.services import etl_service


@pytest.mark.parametrize(
    ("valor", "motivo"),
    [
        ("Tambor 220 Kg", "presentacion"),
        ("Saco 20,00 Kg", "presentacion"),
        ("Garrafa 5,2 Kg", "presentacion"),
        ("PAILA", "presentacion"),
        ("100 KG", "medida"),
        ("(0.6L)", "medida"),
        ("500ML", "medida"),
        ("4 Gal", "medida"),
        ("20,00 Kg", "medida"),
        ("MM", "medida"),
        ("rpm", "medida"),
        ("12", "sin_letras"),
        ("4,13", "sin_letras"),
        ("PZA", "etiqueta"),
        ("Prc:", "etiqueta"),
        ("", "vacio"),
        ("Broca (3/16", "parentesis"),
        ("MARTILLO 1/2", None),
        ('UNION PVC 3/4" (SxS)', None),
        ("TUBO PVC 20MM", None),
        ("SikaCem Fluidicante", None),
        ("TORN. AUTO. C/PAN 12 X 3/4", None),
        ("ALCAYATA TIPO L 2 (AMARILLO)", None),
        ("Caja de Herramientas 12 pzas", None),
        ("TAMBOR PLASTICO 200 L", None),
    ],
)
def test_motivo_nombre_invalido(valor, motivo):
    assert etl_service.motivo_nombre_invalido(valor) == motivo


@pytest.mark.parametrize(
    ("codigo", "nombre", "esperado"),
    [
        (
            "0632510000-3 ALCAYATA TIPO L 2 (AMARILLO)",
            "12",
            ("0632510000-3", "ALCAYATA TIPO L 2 (AMARILLO)"),
        ),
        (
            "1 1140035012A6",
            "TORN DRYWALL UNC FOSF. 6 X 1/2",
            ("1140035012A6", "TORN DRYWALL UNC FOSF. 6 X 1/2"),
        ),
        ("2001100000 3", "(AMARILLO)", ("2001100000", "(AMARILLO)")),
        ("SF-70042", "Juego de brocas", ("SF-70042", "Juego de brocas")),
    ],
)
def test_separa_codigo_con_nombre_pegado(codigo, nombre, esperado):
    assert etl_service._separar_codigo_y_nombre(codigo, nombre) == esperado


def _producto(codigo, nombre, precio="10.00", descripcion=None):
    return {
        "codigo": codigo,
        "nombre": nombre,
        "precio": Decimal(precio),
        "descripcion": descripcion,
    }


def test_descarta_nombres_que_no_son_productos():
    productos = [
        _producto("A-1", "Tambor 220 Kg"),
        _producto("A-2", "100 KG"),
        _producto("A-3", "12"),
        _producto("A-4", "PZA"),
        _producto("10-45", "MM"),
        _producto("A-6", "MARTILLO 1/2"),
    ]

    limpios, errores, detalles = etl_service._normalizar_nombres_extraidos(
        productos, 0, []
    )

    assert [producto["codigo"] for producto in limpios] == ["A-6"]
    assert errores == 5
    assert any("sin nombre util" in detalle for detalle in detalles)


def test_recupera_el_nombre_desde_la_descripcion():
    productos = [_producto("A-6", "12", descripcion="MARTILLO DEMOLEDOR")]

    limpios, errores, _ = etl_service._normalizar_nombres_extraidos(productos, 0, [])

    assert errores == 0
    assert limpios[0]["nombre"] == "MARTILLO DEMOLEDOR"
    assert limpios[0]["descripcion"] == "MARTILLO DEMOLEDOR"


def test_unifica_el_codigo_pegado_con_la_ficha_buena():
    productos = [
        _producto("0632510000-3", "ALCAYATA TIPO L 2 (AMARILLO) 12"),
        _producto(
            "0632510000-3 ALCAYATA TIPO L 2 (AMARILLO)", "12", descripcion="12"
        ),
    ]

    limpios, _, detalles = etl_service._normalizar_nombres_extraidos(productos, 0, [])

    assert len(limpios) == 1
    assert limpios[0]["codigo"] == "0632510000-3"
    assert limpios[0]["nombre"].startswith("ALCAYATA TIPO L 2")
    assert any("duplicado" in detalle for detalle in detalles)


def test_descarta_filas_con_codigo_que_es_un_precio():
    productos = [
        _producto("20.00", "PZA 5"),
        _producto("21.00", "MARTILLO"),
    ]

    limpios, errores, detalles = etl_service._normalizar_nombres_extraidos(
        productos, 0, []
    )

    assert limpios == []
    assert errores == 2
    assert any("codigo invalido" in detalle for detalle in detalles)


def test_limpiar_descripcion_que_no_es_texto():
    productos = [_producto("B-1", "MARTILLO", descripcion="12")]

    limpios, _, _ = etl_service._normalizar_nombres_extraidos(productos, 0, [])

    assert limpios[0]["descripcion"] is None


def test_union_prefiere_el_nombre_valido_a_la_cantidad():
    cantidad = [
        {
            "codigo": "X-1",
            "nombre": "12",
            "precio": Decimal("1.00"),
            "descripcion": "12",
            "marca": "TAMBOTORCA",
        }
    ]
    valido = [
        {
            "codigo": "X-1",
            "nombre": "ALCAYATA TIPO OJO #1",
            "precio": Decimal("1.00"),
            "descripcion": None,
            "marca": None,
        }
    ]

    productos, _, _ = etl_service._unir_estrategias_pdf(
        [("lectura-a", cantidad, 0, []), ("lectura-b", valido, 0, [])]
    )

    assert len(productos) == 1
    assert productos[0]["nombre"] == "ALCAYATA TIPO OJO #1"


def test_union_descarta_ruido_de_columnas_corridas():
    ruido = [
        {
            "codigo": "20.00",
            "nombre": "PZA 5",
            "precio": Decimal("47.77"),
            "descripcion": None,
        }
    ]

    productos, _, _ = etl_service._unir_estrategias_pdf([("espacial", ruido, 0, [])])

    assert productos == []


def _pagina(palabras):
    return etl_service._PaginaPlana(
        palabras=[
            {"x0": x, "top": y, "text": texto} for x, y, texto in palabras
        ]
    )


def test_espacial_hereda_el_nombre_del_bloque():
    pagina = _pagina(
        [
            (30, 100, "-"),
            (45, 100, "SikaCem"),
            (95, 100, "Fluidicante"),
            (30, 90, "100150"),
            (100, 90, "Garrafa"),
            (150, 90, "4,5"),
            (175, 90, "Kg"),
            (400, 90, "54,34"),
            (30, 80, "100151"),
            (100, 80, "Paila"),
            (145, 80, "20"),
            (165, 80, "L"),
            (400, 80, "170,35"),
        ]
    )

    productos, errores, _ = etl_service._extraer_pdf_espacial([pagina])

    assert errores == 0
    assert [producto["codigo"] for producto in productos] == ["100150", "100151"]
    assert {producto["nombre"] for producto in productos} == {
        "SikaCem Fluidicante"
    }
    assert productos[0]["precio"] == Decimal("54.34")
    assert productos[1]["precio"] == Decimal("170.35")


def test_espacial_usa_el_nombre_que_viene_antes_del_codigo():
    pagina = _pagina(
        [
            (30, 100, "-Sika"),
            (70, 100, "Plastiment"),
            (130, 100, "102270"),
            (180, 100, "Litro"),
            (220, 100, "1,2"),
            (245, 100, "Kg"),
            (400, 100, "$2,73"),
        ]
    )

    productos, _, _ = etl_service._extraer_pdf_espacial([pagina])

    assert len(productos) == 1
    assert productos[0]["nombre"] == "Sika Plastiment"
    assert productos[0]["precio"] == Decimal("2.73")


@pytest.mark.parametrize(
    "encabezado",
    [
        "Empaque PAQ-12",
        "Empaque CAJA- 4",
        "Presentación XL",
        "(1X40= 40UND) P.UND",
        "1X50= 50UND",
        "Min. Venta",
        "Voltaje: 110VAC",
        "Prc: A-5025",
        "CARGA Prc:",
        "Venta",
    ],
)
def test_descarta_encabezados_de_columna_pegados_al_valor(encabezado):
    assert etl_service.motivo_nombre_invalido(encabezado) == "etiqueta"


@pytest.mark.parametrize(
    "nombre",
    [
        "VENTILADOR DE PIE 20 PULG",
        "Caja de Herramientas 12 pzas",
        "TAMBOR PLASTICO 200 L",
        "BOMBILLO LED VOLTAGE 80W E27",
        "REFLECTOR LATA MULTIVOLTAJE 50W",
    ],
)
def test_no_confunde_nombres_reales_con_encabezados(nombre):
    assert etl_service.motivo_nombre_invalido(nombre) is None


def test_codigo_numerico_largo_se_acepta_dentro_de_una_tarjeta():
    # Fuera de "CODIGO X" un numero de 12 digitos parece un telefono, pero
    # dentro de la tarjeta es el codigo real (TAMBOTORCA).
    assert etl_service._es_codigo_cuadro_pdf("611203200642") is True
    assert etl_service._es_codigo_pdf("611203200642") is False
    # Una medida o un precio decimal se siguen rechazando.
    assert etl_service._es_codigo_cuadro_pdf("20.00") is False
    assert etl_service._es_codigo_cuadro_pdf("100KG") is False


def test_analiza_repara_codigo_con_nombre_pegado_sin_tocar_la_ficha_buena():
    from scripts.limpiar_nombres_invalidos import _analizar

    productos = [
        {"id": 1, "codigo": "A-1", "nombre": "MARTILLO", "descripcion": None,
         "precio": Decimal("5.00")},
        {"id": 2, "codigo": "0630001000-3 ALCAYATA TIPO OJO #1", "nombre": "12",
         "descripcion": None, "precio": Decimal("5.00")},
        {"id": 3, "codigo": "0630001000-3", "nombre": "ALCAYATA TIPO OJO #1",
         "descripcion": None, "precio": Decimal("5.00")},
    ]

    analisis = _analizar(productos)
    plan = {accion["id"]: accion for accion in analisis["plan"]}

    assert 1 not in plan
    # El codigo roto apunta a su ficha buena ya existente: se fusiona.
    assert plan[2]["fusionar_con"] == 3
    assert analisis["sin_nombre"] == []


def test_analiza_marca_como_sin_nombre_la_presentacion_irrecuperable():
    from scripts.limpiar_nombres_invalidos import _analizar

    productos = [
        {"id": 1, "codigo": "B-1", "nombre": "Tambor 220 Kg",
         "descripcion": None, "precio": Decimal("9.00")},
        {"id": 2, "codigo": "B-2", "nombre": "100 KG",
         "descripcion": "MARTILLO DEMOLEDOR", "precio": Decimal("9.00")},
    ]

    analisis = _analizar(productos)

    sin_nombre = {item["id"] for item in analisis["sin_nombre"]}
    assert sin_nombre == {1}
    plan = {accion["id"]: accion for accion in analisis["plan"]}
    assert plan[2]["nombre_nuevo"] == "MARTILLO DEMOLEDOR"


def test_espacial_guarda_la_presentacion_aparte_del_nombre():
    pagina = _pagina(
        [
            (30, 100, "Sika"),
            (80, 100, "Silicon®"),
            (30, 90, "500126"),
            (100, 90, "Galón"),
            (150, 90, "3"),
            (170, 90, "Kg"),
            (400, 90, "$62,39"),
        ]
    )

    productos, _, _ = etl_service._extraer_pdf_espacial([pagina])

    assert productos[0]["nombre"] == "Sika Silicon®"
    assert productos[0]["presentacion"] == "Galón 3 Kg"
    assert productos[0]["precio"] == Decimal("62.39")


def test_espacial_guarda_la_nota_de_venta_minima_en_la_descripcion():
    pagina = _pagina(
        [
            (30, 80, "Martillo"),
            (95, 80, "acero"),
            (30, 100, "A-1"),
            (200, 100, "10,00"),
            (30, 110, "Venta"),
            (90, 110, "Minima"),
            (150, 110, "3,00"),
        ]
    )

    productos, _, _ = etl_service._extraer_pdf_espacial([pagina])

    assert productos[0]["nombre"] == "Martillo acero"
    assert productos[0]["descripcion"] == "Venta Minima 3,00"


def test_normalizacion_no_borra_la_descripcion_con_notas():
    productos = [
        _producto("C-1", "MARTILLO", descripcion="Venta Minima 3,00"),
    ]

    limpios, _, _ = etl_service._normalizar_nombres_extraidos(productos, 0, [])

    assert limpios[0]["descripcion"] == "Venta Minima 3,00"


def test_detecta_si_el_catalogo_no_incluye_iva():
    assert (
        etl_service._iva_del_catalogo_pdf(
            "Lista de precio no incluye IVA, flete y manejo."
        )
        is False
    )
    assert etl_service._iva_del_catalogo_pdf("Precios + IVA") is False
    assert etl_service._iva_del_catalogo_pdf("Precios con IVA incluido") is True
    assert etl_service._iva_del_catalogo_pdf("Catalogo general 2026") is None


def test_tabla_ref_usa_ref_como_precio_y_unitario_en_la_descripcion():
    productos, errores, _ = etl_service._extraer_filas(
        [
            ["CODIGO", "DESCRIPCION", "REF", "UND P/EMP", "PRECIO UNIT"],
            ["1100029009A3", "TORN. AUTO. C/PAN 4 X 3/8", "6.02", "500", "0.012"],
        ]
    )

    assert errores == 0
    producto = productos[0]
    assert producto["codigo"] == "1100029009A3"
    assert producto["nombre"] == "TORN. AUTO. C/PAN 4 X 3/8"
    assert producto["precio"] == Decimal("6.02")
    assert producto["presentacion"] == "500"
    assert producto["descripcion"] == "Precio unitario: 0.012"


def test_espacial_recupera_el_nombre_del_bloque_con_sku_rotulado():
    # FERSOLUTION: nombre arriba, precio en medio y "SKU: BRK-0972" abajo.
    # En el orden de lectura el SKU se ve antes que el nombre; la herencia
    # hacia abajo lo recupera. El codigo lejano solo marca la columna.
    pagina = _pagina(
        [
            (67.2, 90, "Abrazadera"),
            (120, 90, "acero"),
            (160, 90, "inoxidable"),
            (50, 100, "Precio:"),
            (90, 100, "$"),
            (110, 100, "5,54"),
            (50, 110, "SKU:"),
            (67.2, 110, "BRK-0972"),
            (379.5, 120, "XXX-999"),
        ]
    )

    productos, errores, _ = etl_service._extraer_pdf_espacial([pagina])

    assert errores == 0
    assert productos[0]["codigo"] == "BRK-0972"
    assert productos[0]["nombre"] == "Abrazadera acero inoxidable"
    assert productos[0]["precio"] == Decimal("5.54")


def test_espacial_no_hereda_nombre_si_el_codigo_no_esta_rotulado():
    # Un codigo sin "SKU:" no dispara la herencia: se conserva el
    # comportamiento estable para no inventar precios en otros catalogos.
    pagina = _pagina(
        [
            (67.2, 90, "Nombre"),
            (120, 90, "ajeno"),
            (50, 100, "Precio:"),
            (90, 100, "$"),
            (110, 100, "5,54"),
            (67.2, 110, "ABC-123"),
            (379.5, 110, "XXX-999"),
        ]
    )

    productos, errores, _ = etl_service._extraer_pdf_espacial([pagina])

    assert productos == []


def test_cabecera_ref_cuando_el_precio_unitario_esta_en_un_solo_campo():
    columnas = etl_service._mapear_cabecera(
        ["CODIGO", "DESCRIPCION", "REF", "UND P/EMP PRECIO UNIT"]
    )
    assert columnas == {
        "codigo": 0,
        "nombre": 1,
        "precio": 2,
        "presentacion": 3,
        "precio_unitario": 4,
    }
