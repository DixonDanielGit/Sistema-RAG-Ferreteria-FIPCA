"""Pruebas de extracción para catálogos de hierros y perfiles sin código estándar.

Cubre los formatos inferidos:
1. `filas_minimo` (catálogo ABREU): productos con política de compra mínima
   entre paréntesis y precio unitario al final de la línea.
2. `dos_columnas_caliven` (catálogo CALIVEN): catálogo en dos columnas visuales
   con medidas dimensionales complejas y precios sin código explícito.
3. Rechazo de formatos no permitidos como imágenes (`.jpeg`) según RF-02.1.
"""

from decimal import Decimal
from pathlib import Path

from app.services import etl_service

CATALOGOS_HIERROS = Path(__file__).resolve().parents[2] / "CATÁLOGOS" / "HIERROS"


def test_detecta_formato_filas_minimo():
    texto = "\n".join(
        [
            "TUBO GALVANIZADO 1/2 ( MINIMO 4 UNID) 21,00",
            "TUBO GALVANIZADO 3/4 ( MINIMO 4 UNID) 32,00",
        ]
        * 6
    )
    formatos = etl_service._detectar_formatos_inferidos_pdf(texto)
    assert "filas_minimo" in formatos


def test_detecta_formato_dos_columnas_caliven():
    texto = (
        "LISTA DE PRECIOS\n"
        "Disponibilidad y precio vigente.\n"
        "TUBO HP CUAD 1/2 3,10\n"
        "Disponibilidad y precio vigente.\n"
    )
    formatos = etl_service._detectar_formatos_inferidos_pdf(texto)
    assert "dos_columnas_caliven" in formatos


def test_fichas_filas_minimo_extrae_productos_y_politica():
    texto_pagina = (
        "LISTA DE PRECIO AL MAYOR\n"
        "1\n"
        "03/11/2026\n"
        "PRODUCTO UNIDADES MINIMAS DE VENTAS AL MAYOR PRECIO UNITARIO\n"
        "BEBEDERO DE COCHINO\n"
        "BEBEDERO AUTOMATICO PARA CERDO ( MINIMO 15 UNID) 1,20\n"
        "TUBO GALVANIZADO ASTM A53\n"
        "TUBO HIERRO NEGRO 1/2 ASTM A53 X 6.40MTS SIN ROSCA ( MINIMO 4 UNID) 21,00\n"
    )
    pagina = etl_service._PaginaPlana(palabras=[], dibujos=[], texto=texto_pagina)
    fichas = etl_service._fichas_filas_minimo_pagina(pagina)

    assert len(fichas) == 2
    assert fichas[0]["nombre"] == "BEBEDERO AUTOMATICO PARA CERDO"
    assert fichas[0]["precio"] == "1,20"
    assert fichas[0]["politica_ventas"] == "MINIMO 15 UNID"
    assert fichas[0]["descripcion"] == "Categoría: BEBEDERO DE COCHINO"

    assert fichas[1]["nombre"] == "TUBO HIERRO NEGRO 1/2 ASTM A53 X 6.40MTS SIN ROSCA"
    assert fichas[1]["precio"] == "21,00"
    assert fichas[1]["politica_ventas"] == "MINIMO 4 UNID"
    assert fichas[1]["descripcion"] == "Categoría: TUBO GALVANIZADO ASTM A53"


def test_fichas_filas_minimo_ignora_numero_pagina_al_final():
    """El ultimo token de la linea puede ser un numero de pagina, no el precio.

    Linea real del catalogo ABREU:
        TUBO 2 1/2 X 1 1/2 CAL 1,4MM ( MINIMO 06 UNID) 22,20 3
    El "3" es el numero de pagina; el precio real es "22,20".
    """
    texto_pagina = (
        "LISTA DE PRECIO AL MAYOR\n"
        "3\n"
        "BARRAS\n"
        "TUBO 2 1/2 X 1 1/2 CAL 1,4MM ( MINIMO 06 UNID) 22,20 3\n"
        "TUBO 3 X 1 CAL 0.80 ( MINIMO 10 UNID) 11,40 3\n"
    )
    pagina = etl_service._PaginaPlana(palabras=[], dibujos=[], texto=texto_pagina)
    fichas = etl_service._fichas_filas_minimo_pagina(pagina)

    assert len(fichas) == 2
    assert fichas[0]["nombre"] == "TUBO 2 1/2 X 1 1/2 CAL 1,4MM"
    assert fichas[0]["precio"] == "22,20"
    assert fichas[0]["politica_ventas"] == "MINIMO 06 UNID"
    assert fichas[1]["nombre"] == "TUBO 3 X 1 CAL 0.80"
    assert fichas[1]["precio"] == "11,40"
    assert fichas[1]["politica_ventas"] == "MINIMO 10 UNID"


def test_fichas_filas_minimo_ignora_encabezado_de_seccion_con_numero_pagina():
    """Un encabezado de seccion seguido de un numero de pagina no se toma como producto.

    Linea real del catalogo ABREU:
        TUBO REDONDO HP   4
    El "4" es el numero de pagina; "TUBO REDONDO HP" es una seccion, no un producto.
    """
    texto_pagina = (
        "TUBO REDONDO HP 4\n"
        "TUBO REDONDO HP 1 1/4 X 0.90 X 6 MTS ( MINIMO 6 UNID) 9,10\n"
    )
    pagina = etl_service._PaginaPlana(palabras=[], dibujos=[], texto=texto_pagina)
    fichas = etl_service._fichas_filas_minimo_pagina(pagina)

    assert len(fichas) == 1
    assert fichas[0]["nombre"] == "TUBO REDONDO HP 1 1/4 X 0.90 X 6 MTS"
    assert fichas[0]["precio"] == "9,10"


def test_fichas_dos_columnas_caliven_extrae_ambas_columnas():
    # Simulamos palabras con coordenadas X < 305 y X >= 305
    palabras = [
        # Columna 1 (izquierda)
        {"x0": 50, "x1": 80, "top": 100, "text": "TUBO"},
        {"x0": 85, "x1": 110, "top": 100, "text": "CUADRADO"},
        {"x0": 115, "x1": 140, "top": 100, "text": "1X1"},
        {"x0": 250, "x1": 280, "top": 100, "text": "5,50"},
        # Columna 2 (derecha)
        {"x0": 350, "x1": 380, "top": 100, "text": "PLETINA"},
        {"x0": 385, "x1": 420, "top": 100, "text": "2X1/4"},
        {"x0": 530, "x1": 560, "top": 100, "text": "12,80"},
    ]
    pagina = etl_service._PaginaPlana(palabras=palabras, dibujos=[], texto="")
    fichas = etl_service._fichas_dos_columnas_caliven_pagina(pagina)

    assert len(fichas) == 2
    assert fichas[0]["nombre"] == "TUBO CUADRADO 1X1"
    assert fichas[0]["precio"] == "5,50"
    assert fichas[1]["nombre"] == "PLETINA 2X1/4"
    assert fichas[1]["precio"] == "12,80"


def test_extraccion_memoria_abreu_pdf():
    ruta = CATALOGOS_HIERROS / "ABREU.pdf"
    if not ruta.exists():
        return
    contenido = ruta.read_bytes()
    resultado = etl_service.extraer_catalogo_en_memoria("ABREU.pdf", contenido)

    assert resultado["estado"] == "ok"
    assert resultado["filas_error"] == 0
    assert resultado["filas_ok"] >= 500
    assert len(resultado["productos"]) == resultado["filas_ok"]
    primer_producto = resultado["productos"][0]
    assert primer_producto["codigo"].startswith("SN-")
    assert primer_producto["nombre"] == "BEBEDERO AUTOMATICO PARA CERDO"
    assert primer_producto["precio"] == Decimal("1.20")
    assert primer_producto["politica_ventas"] == "MINIMO 15 UNID"


def test_extraccion_memoria_caliven_pdf():
    ruta = CATALOGOS_HIERROS / "CALIVEN.pdf"
    if not ruta.exists():
        return
    contenido = ruta.read_bytes()
    resultado = etl_service.extraer_catalogo_en_memoria("CALIVEN.pdf", contenido)

    assert resultado["estado"] == "ok"
    assert resultado["filas_error"] == 0
    assert resultado["filas_ok"] >= 400
    assert len(resultado["productos"]) == resultado["filas_ok"]
    primer_producto = resultado["productos"][0]
    assert primer_producto["codigo"].startswith("SN-")
    assert "TUBO HP CUAD" in primer_producto["nombre"]
    assert primer_producto["precio"] == Decimal("3.10")


def test_extraccion_memoria_dismetal_jpeg_rechazado_con_mensaje_claro():
    ruta = CATALOGOS_HIERROS / "DISMETAL.jpeg"
    if not ruta.exists():
        return
    contenido = ruta.read_bytes()
    resultado = etl_service.extraer_catalogo_en_memoria("DISMETAL.jpeg", contenido)

    assert resultado["estado"] == "rechazado"
    assert "Formato no permitido" in resultado["detalle"]
    assert resultado["filas_ok"] == 0
