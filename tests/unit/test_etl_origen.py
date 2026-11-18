"""Pruebas de la ubicacion (pagina/hoja/fila) que el ETL guarda por producto.

Es la base del boton "Ver en el catalogo": el buscador necesita saber donde
esta cada ficha dentro del original. Se comprueba que el lector de XLSX guarda
la hoja y la fila real de Excel, que el de PDF guarda la pagina (incluso
cuando la estrategia que gana solo ve texto plano) y que la ubicacion
sobrevive a las uniones y a la consolidacion de codigos repetidos.
"""

from __future__ import annotations

import io
from decimal import Decimal

from openpyxl import Workbook

from app.services import etl_service


def _bytes_excel(filas):
    libro = Workbook()
    hoja = libro.active
    for fila in filas:
        hoja.append(fila)
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


def _pagina(texto: str) -> etl_service._PaginaPlana:
    return etl_service._PaginaPlana(texto=texto)


# ---------------------------------------------------------------------
# XLSX: hoja y fila real de Excel
# ---------------------------------------------------------------------

def test_xlsx_registra_hoja_y_fila_real():
    contenido = _bytes_excel(
        [
            [],
            ["Codigo", "Nombre", "Precio"],
            ["A-1", "Martillo", 10],
            ["A-2", "Clavo", 2],
        ]
    )

    productos, _errores, _detalles = etl_service._extraer_xlsx(contenido)

    por_codigo = {producto["codigo"]: producto for producto in productos}
    assert por_codigo["A-1"]["origen_ubicacion"] == {
        "hoja": "Sheet",
        "hoja_indice": 0,
        "cabecera": 2,
        "fila": 3,
    }
    assert por_codigo["A-2"]["origen_ubicacion"]["fila"] == 4


def test_xlsx_la_fila_no_se_desplaza_por_filas_en_blanco():
    contenido = _bytes_excel(
        [
            ["Codigo", "Nombre", "Precio"],
            ["B-1", "Primero", 1],
            [],
            ["B-2", "Segundo", 2],
        ]
    )

    productos, _errores, _detalles = etl_service._extraer_xlsx(contenido)

    por_codigo = {producto["codigo"]: producto for producto in productos}
    assert por_codigo["B-1"]["origen_ubicacion"]["fila"] == 2
    assert por_codigo["B-2"]["origen_ubicacion"]["fila"] == 4


# ---------------------------------------------------------------------
# PDF: pagina 1-based
# ---------------------------------------------------------------------

def test_pdf_registra_la_pagina_desde_el_texto(monkeypatch):
    cabecera = "Codigo  Producto  Precio"
    pagina1 = _pagina(cabecera)
    pagina2 = _pagina("SKU-0009  Martillo  2,50")
    texto = cabecera + "\nSKU-0009  Martillo  2,50"
    monkeypatch.setattr(
        etl_service,
        "_cargar_pdf_en_paginas_planas",
        lambda _contenido: (texto + "\n", [pagina1, pagina2]),
    )

    productos, _errores, _detalles = etl_service._extraer_pdf(b"pdf de prueba")

    encontrado = next(p for p in productos if p["codigo"] == "SKU-0009")
    assert encontrado["origen_ubicacion"]["pagina"] == 2
    assert encontrado["origen_ubicacion"]["texto_ancla"] == "SKU-0009"


def test_completar_paginas_pdf_no_pisa_una_pagina_ya_conocida():
    paginas = [_pagina("NADA"), _pagina("ABC-1 martillo 1,00")]
    productos = [
        {"codigo": "ABC-1", "origen_ubicacion": {"pagina": 7}},
        {"codigo": "ABC-1", "origen_ubicacion": None},
    ]

    etl_service._completar_paginas_pdf(productos, paginas)

    assert productos[0]["origen_ubicacion"]["pagina"] == 7
    assert productos[1]["origen_ubicacion"]["pagina"] == 2


# ---------------------------------------------------------------------
# Construccion de la ficha
# ---------------------------------------------------------------------

def test_producto_desde_fila_omite_claves_nulas_del_origen():
    producto = etl_service._producto_desde_fila(
        ["X-1", "Algo", "5,00"],
        {"codigo": 0, "nombre": 1, "precio": 2},
        1,
        origen={"pagina": None, "texto_ancla": "X-1"},
    )

    assert producto["origen_ubicacion"] == {"texto_ancla": "X-1"}


def test_producto_desde_fila_sin_origen_no_agrega_la_clave():
    producto = etl_service._producto_desde_fila(
        ["X-2", "Algo", "5,00"],
        {"codigo": 0, "nombre": 1, "precio": 2},
        1,
    )

    assert "origen_ubicacion" not in producto


# ---------------------------------------------------------------------
# La ubicacion sobrevive a uniones y consolidaciones
# ---------------------------------------------------------------------

def test_consolidar_codigos_conserva_la_ubicacion_de_la_ficha_elegida():
    productos = [
        {"codigo": "B-1", "nombre": "Clavo", "origen_ubicacion": {"pagina": 4}},
        {
            "codigo": "B-1",
            "nombre": "Clavo galvanizado",
            "origen_ubicacion": {"pagina": 9},
        },
    ]

    unicos, _duplicadas, _errores, _detalles = etl_service._consolidar_codigos(
        productos
    )

    assert len(unicos) == 1
    assert unicos[0]["nombre"] == "Clavo galvanizado"
    assert unicos[0]["origen_ubicacion"] == {"pagina": 9}


def test_consolidar_codigos_hereda_la_ubicacion_que_falte():
    productos = [
        {"codigo": "B-2", "nombre": "Tornillo largo", "origen_ubicacion": None},
        {"codigo": "B-2", "nombre": "Tornillo", "origen_ubicacion": {"pagina": 7}},
    ]

    unicos, _duplicadas, _errores, _detalles = etl_service._consolidar_codigos(
        productos
    )

    assert unicos[0]["nombre"] == "Tornillo largo"
    assert unicos[0]["origen_ubicacion"] == {"pagina": 7}


def test_unir_estrategias_pdf_conserva_la_ubicacion():
    resultados = [
        (
            "espacial",
            [
                {
                    "codigo": "C-1",
                    "nombre": "Llave",
                    "precio": Decimal("1.00"),
                    "origen_ubicacion": {"pagina": 3, "texto_ancla": "C-1"},
                }
            ],
            0,
            [],
        ),
        (
            "tabla",
            [
                {
                    "codigo": "C-1",
                    "nombre": "Llave",
                    "precio": Decimal("1.00"),
                }
            ],
            0,
            [],
        ),
    ]

    productos, _errores, _detalles = etl_service._unir_estrategias_pdf(resultados)

    assert len(productos) == 1
    assert productos[0]["origen_ubicacion"] == {"pagina": 3, "texto_ancla": "C-1"}
