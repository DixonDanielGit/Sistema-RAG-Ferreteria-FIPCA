"""Lectura por columnas del catalogo TOTAL TOOLS."""

from decimal import Decimal
from pathlib import Path

from app.services import etl_service


def _palabra(x, y, texto, ancho=12):
    return {
        "x0": x,
        "x1": x + ancho,
        "top": y,
        "bottom": y + 8,
        "text": texto,
    }


def test_lector_total_tools_correlaciona_sku_nombre_y_precio_por_columna():
    pagina = etl_service._PaginaPlana(
        palabras=[
            _palabra(100, 20, "Unit"),
            _palabra(130, 20, "Uni/Min"),
            _palabra(165, 20, "Uni/Pack"),
            _palabra(210, 20, "Precio"),
            _palabra(400, 20, "Unit"),
            _palabra(430, 20, "Uni/Min"),
            _palabra(465, 20, "Uni/Pack"),
            _palabra(510, 20, "Precio"),
            _palabra(50, 40, "Taladro", 35),
            _palabra(90, 40, "inalambrico", 55),
            _palabra(385, 40, "Esmeril", 35),
            _palabra(425, 40, "angular", 40),
            _palabra(185, 60, "UTDL2025", 60),
            _palabra(485, 60, "UTAG2025", 60),
            _palabra(100, 75, "Velocidad:"),
            _palabra(175, 75, "3500-10000"),
            _palabra(250, 75, "UTFAKE123", 60),
            _palabra(315, 75, "rpm"),
            _palabra(200, 100, "$"),
            _palabra(215, 100, "42.50"),
            _palabra(500, 100, "$"),
            _palabra(515, 100, "60.00"),
        ],
        texto="",
    )

    productos, errores, _ = etl_service._extraer_pdf_total_tools([pagina])

    assert errores == 0
    assert [
        (producto["codigo"], producto["nombre"], producto["precio"])
        for producto in productos
    ] == [
        ("UTDL2025", "Taladro inalambrico", Decimal("42.50")),
        ("UTAG2025", "Esmeril angular", Decimal("60.00")),
    ]


def test_reconoce_las_cabeceras_repetidas_de_total_tools():
    texto = "TOTAL TOOLS\n" + (
        "Unit Uni/Min Uni/Pack Precio\n" * 5
    )

    assert etl_service._es_catalogo_total_tools(texto)


def test_total_tools_real_no_confunde_especificaciones_con_codigos():
    ruta = (
        Path(__file__).resolve().parents[2]
        / "CATÁLOGOS"
        / "TOTAL TOOLS.pdf"
    )
    if not ruta.exists():
        return

    resultado = etl_service.extraer_catalogo_en_memoria(
        ruta.name, ruta.read_bytes()
    )
    por_codigo = {
        producto["codigo"]: producto for producto in resultado["productos"]
    }

    assert len(por_codigo) >= 2000
    assert por_codigo["UTAGLI4260182"]["nombre"] == (
        "Esmeril Angular Inalambrico 42V"
    )
    assert por_codigo["UTAGLI4260182"]["precio"] == Decimal("414.30")
    assert por_codigo["TMLI2022"]["nombre"] == (
        "Multiherramienta Inalambrica 20V c/Accesorios"
    )
    assert por_codigo["TMLI2022"]["precio"] == Decimal("47.77")
    assert por_codigo["UTCKLI20255"]["nombre"].startswith(
        "Juego de Taladro de Impacto"
    )
    assert not {
        "3500-10",
        "000/20",
        "8000-13",
        "350C/550C",
        "10-45",
    } & por_codigo.keys()
