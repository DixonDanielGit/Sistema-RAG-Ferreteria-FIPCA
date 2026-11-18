"""Lectura de tarjetas con etiquetas propias (SKU:, Codigo:/Prc:, Ref.).

Cada catalogo de este grupo rotula el codigo y el precio dentro de la tarjeta
del producto. Estas pruebas cubren la eleccion del perfil, la lectura por
recuadro dibujado y por columna, y las guardas que evitan inventar precios o
tomar una etiqueta vecina como dato.
"""

from decimal import Decimal

from app.services import etl_service


def _pagina(palabras, dibujos=None):
    return etl_service._PaginaPlana(
        palabras=[
            {"x0": x, "x1": x + 10, "top": y, "bottom": y + 8, "text": texto}
            for x, y, texto in palabras
        ],
        dibujos=dibujos or [],
    )


def _fondo(x1=600, bottom=800):
    return {"tipo": "f", "item": "re", "x0": 0.0, "top": 0.0, "x1": x1, "bottom": bottom}


def _tarjeta(x0, top, x1, bottom):
    return {"tipo": "s", "item": "re", "x0": x0, "top": top, "x1": x1, "bottom": bottom}


def test_elige_el_perfil_por_los_rotulos_del_catalogo():
    assert (
        etl_service._perfil_tarjetas_etiquetadas_pdf(
            "\n".join(["SKU: A-1", "Precio: $1,00"] * 25)
        )["formato"]
        == "tarjetas_sku"
    )
    assert (
        etl_service._perfil_tarjetas_etiquetadas_pdf(
            "\n".join(["Codigo : 1-1", "Prc: 1.00", "Ref: A-1"] * 25)
        )["formato"]
        == "tarjetas_prc"
    )
    assert (
        etl_service._perfil_tarjetas_etiquetadas_pdf(
            "\n".join(["CODIGO: FR1", "PRECIO: $0,18"] * 25)
        )["formato"]
        == "tarjetas_precio"
    )
    assert (
        etl_service._perfil_tarjetas_etiquetadas_pdf(
            "\n".join(
                ["Descripcion", "Marca", "Ref.", "Presentacion", "Codigo: X"] * 25
            )
        )["formato"]
        == "tarjetas_descripcion_ref"
    )


def test_no_elige_perfil_para_un_catalogo_de_cuadros():
    # TAMBOTORCA usa "DESCRIPCION" y "Ref." pero no "Codigo:": no debe caer en
    # el perfil de PANAMERICANA, o se inventarian filas.
    texto = "\n".join(["DESCRIPCION", "Ref.", "UND P/EMP"] * 40)
    assert etl_service._perfil_tarjetas_etiquetadas_pdf(texto) is None


def test_lee_una_tarjeta_dentro_de_su_recuadro():
    pagina = _pagina(
        [
            (30, 20, "BOMBA"),
            (80, 20, "DE"),
            (110, 20, "AGUA"),
            (30, 120, "Presentación"),
            (30, 130, "Caja"),
            (60, 130, "20Kg"),
            (30, 150, "Ref."),
            (60, 150, "Kg"),
            (120, 150, "Código:"),
            (30, 160, "81,88"),
            (120, 170, "U-JET120M"),
        ],
        dibujos=[_fondo(), _tarjeta(10, 10, 200, 300)],
    )
    perfil = etl_service.PERFIL_TARJETAS_PRESENTACION_REF_PDF

    fichas = etl_service._fichas_tarjetas_etiquetadas_pagina(pagina, perfil)

    assert len(fichas) == 1
    assert fichas[0]["codigo"] == "U-JET120M"
    assert fichas[0]["nombre"] == "BOMBA DE AGUA"
    assert fichas[0]["precio"] == "81,88"
    assert fichas[0]["presentacion"] == "Caja 20Kg"


def test_une_la_medida_al_codigo_cuando_viene_con_espacio():
    pagina = _pagina(
        [
            (30, 20, "E-6013"),
            (80, 20, "GRIS"),
            (30, 150, "Ref."),
            (120, 150, "Código:"),
            (30, 160, "3,45"),
            (120, 170, "SW10"),
            (160, 170, "1/8"),
        ],
        dibujos=[_fondo(), _tarjeta(10, 10, 200, 300)],
    )
    perfil = etl_service.PERFIL_TARJETAS_PRESENTACION_REF_PDF

    fichas = etl_service._fichas_tarjetas_etiquetadas_pagina(pagina, perfil)

    assert fichas[0]["codigo"] == "SW10-1/8"
    assert fichas[0]["nombre"] == "E-6013 GRIS"
    assert fichas[0]["precio"] == "3,45"


def test_no_toma_la_etiqueta_vecina_como_presentacion():
    # La fila trae "Presentacion" y "Ref." juntas: el valor de la presentacion
    # llega despues ("Caja 20kg") y "Ref." no debe colarse.
    pagina = _pagina(
        [
            (30, 20, "E-6018"),
            (80, 20, "GRIS"),
            (30, 150, "Presentación"),
            (120, 150, "Ref."),
            (30, 160, "Caja"),
            (60, 160, "20kg"),
            (150, 160, "3,61"),
            (120, 170, "Código:"),
            (160, 170, "WIZ18"),
        ],
        dibujos=[_fondo(), _tarjeta(10, 10, 240, 300)],
    )
    perfil = etl_service.PERFIL_TARJETAS_DESCRIPCION_REF_PDF

    fichas = etl_service._fichas_tarjetas_etiquetadas_pagina(pagina, perfil)

    assert len(fichas) == 1
    assert fichas[0]["presentacion"] == "Caja 20kg"
    assert fichas[0]["precio"] == "3,61"
    assert fichas[0]["codigo"] == "WIZ18"


def test_lee_por_columna_cuando_la_tarjeta_no_tiene_recuadro():
    # FERSOLUTION: sin bordes, con el nombre arriba y "SKU:"/"Precio:" debajo.
    pagina = _pagina(
        [
            (70, 188, "Abrazadera"),
            (120, 188, "acero"),
            (220, 188, "Codo"),
            (260, 188, "pvc"),
            (70, 216, "Precio:"),
            (100, 216, "$"),
            (115, 216, "5,54"),
            (220, 216, "Precio:"),
            (250, 216, "$"),
            (265, 216, "2,50"),
            (70, 233, "SKU:"),
            (95, 233, "BRK-0972"),
            (220, 233, "SKU:"),
            (245, 233, "COD-1"),
        ]
    )
    perfil = etl_service.PERFIL_TARJETAS_SKU_PDF

    fichas = etl_service._fichas_tarjetas_etiquetadas_pagina(pagina, perfil)

    por_codigo = {ficha["codigo"]: ficha for ficha in fichas}
    assert set(por_codigo) == {"BRK-0972", "COD-1"}
    assert por_codigo["BRK-0972"]["nombre"] == "Abrazadera acero"
    assert por_codigo["BRK-0972"]["precio"] == "5,54"
    assert por_codigo["COD-1"]["nombre"] == "Codo pvc"


def test_un_codigo_rotulado_con_letra_y_digitos_no_es_una_medida():
    productos, _, _ = etl_service._normalizar_nombres_extraidos(
        [
            {
                "codigo": "G0001",
                "nombre": "GUANTE PETROLERO",
                "precio": Decimal("27.00"),
                "codigo_rotulado": True,
            }
        ],
        0,
        [],
    )
    assert [producto["codigo"] for producto in productos] == ["G0001"]


def test_un_codigo_sin_rotular_que_parece_medida_se_descarta():
    productos, _, _ = etl_service._normalizar_nombres_extraidos(
        [
            {
                "codigo": "PZ2",
                "nombre": "PZ3 T10 T15 T20",
                "precio": Decimal("55.00"),
            }
        ],
        0,
        [],
    )
    assert productos == []
