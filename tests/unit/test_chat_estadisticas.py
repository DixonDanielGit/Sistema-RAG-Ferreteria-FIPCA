from datetime import date

import fitz
import pytest

from app.schemas.chat_schema import RespuestaEstadisticas
from app.services import chat_dbisam, chat_estadisticas


def test_estadisticas_de_existencias_muestran_cobertura_y_fuente(
    datos_chat_dbisam,
):
    informe = chat_estadisticas.generar_estadisticas(
        "¿Cuánto stock total está registrado?"
    )
    valores = {
        indicador["etiqueta"]: indicador["valor"]
        for indicador in informe["indicadores"]
    }

    assert informe["intencion"] == "stock_total"
    assert informe["fuente"] == chat_dbisam.ETIQUETA_FUENTE
    assert valores["Unidades registradas"] == "7"
    assert valores["Productos con existencia"] == "2"
    assert valores["Sin fila de existencia"] == "1"
    assert "no se interpreta como existencia cero" in informe["descripcion"]


@pytest.mark.parametrize(
    "pregunta",
    ["¿Cuántos productos tenemos?", "Dame un resumen del inventario"],
)
def test_resumen_de_catalogo_muestra_detalles_en_chat_y_pdf(
    datos_chat_dbisam, pregunta
):
    informe = chat_estadisticas.generar_estadisticas(pregunta)
    detalles = {fila["nombre"]: fila["valor"] for fila in informe["detalles"]}

    assert informe["detalle_titulo"] == "Cobertura del catálogo"
    assert detalles == {
        "Productos en catálogo": "3",
        "Con existencia registrada": "2",
        "Sin fila de existencia": "1",
    }

    archivo = chat_estadisticas.generar_pdf(informe)
    with fitz.open(stream=archivo, filetype="pdf") as documento:
        texto = "\n".join(pagina.get_text() for pagina in documento)
        assert "Productos en catálogo" in texto
        assert "Con existencia registrada" in texto
        assert "Cobertura del catálogo" not in texto
        assert "No hay registros para mostrar en este corte." not in texto


def test_estadisticas_de_producto_no_inventan_minimos_ni_ventas(
    datos_chat_dbisam,
):
    informe = chat_estadisticas.generar_estadisticas(
        "¿Cuánto stock queda del A-1?"
    )

    etiquetas = {indicador["etiqueta"] for indicador in informe["indicadores"]}
    assert etiquetas == {"Existencia registrada", "Código", "Marca"}
    assert informe["grafico"]["tipo"] == "barras"


def test_ranking_de_existencias_respeta_el_limite_pedido(datos_chat_dbisam):
    datos_chat_dbisam["productos"] = [
        {
            "codigo": f"P-{indice:02}",
            "nombre": f"Producto {indice:02}",
            "marca": "",
            "stock": float(indice),
        }
        for indice in range(12)
    ]

    informe = chat_estadisticas.generar_estadisticas(
        "Lista los 10 produtos con menos stock"
    )

    assert informe["intencion"] == "producto_menos_stock"
    assert len(informe["detalles"]) == 10
    assert informe["detalles"][0]["nombre"] == "Producto 00"
    assert informe["detalles"][-1]["nombre"] == "Producto 09"


@pytest.mark.parametrize(
    "pregunta",
    [
        "¿Qué productos tienen poco stock?",
        "¿Qué productos están agotados?",
        "¿Cuánto stock queda del B-2?",
    ],
)
def test_no_genera_estadisticas_con_datos_no_validados(
    datos_chat_dbisam, pregunta
):
    with pytest.raises(ValueError, match="No hay estadísticas disponibles"):
        chat_estadisticas.generar_estadisticas(pregunta)


@pytest.mark.parametrize(
    ("pregunta", "intencion"),
    [
        ("¿Cuánto se vendió hoy?", "ventas_hoy"),
        ("¿Cuánto se vendió ayer?", "ventas_periodo"),
        ("¿Cuántas ventas hubo hoy?", "transacciones_hoy"),
        ("¿Cuánto se vendió este mes?", "ventas_mes"),
        ("¿Cuántas ventas hubo este mes?", "transacciones_mes"),
        ("¿Cuál fue el producto más vendido hoy?", "producto_mas_vendido"),
        (
            "¿Cuál fue el producto menos vendido este mes?",
            "producto_menos_vendido",
        ),
        (
            "Top 5 productos más vendidos este mes",
            "productos_mas_vendidos",
        ),
        (
            "Top 10 productos más vendidos en los últimos 7 días",
            "productos_mas_vendidos",
        ),
        (
            "¿Cuántas unidades se vendieron hoy del A-1?",
            "ventas_producto_hoy",
        ),
        (
            "¿Cuántas unidades se vendieron del A-1 este mes?",
            "ventas_producto_mes",
        ),
        (
            "¿Cuántas unidades se vendieron del A-1 ayer?",
            "ventas_producto_periodo",
        ),
    ],
)
def test_genera_estadisticas_de_ventas_con_esquema_valido(
    monkeypatch, datos_chat_dbisam, pregunta, intencion
):
    productos = [
        {"codigo": "A-1", "nombre": "Martillo", "unidades_netas": 8.5},
        {"codigo": "B-2", "nombre": "Taladro", "unidades_netas": 2.5},
        {"codigo": "C-3", "nombre": "Cinta", "unidades_netas": 1.0},
    ]
    monkeypatch.setattr(
        chat_dbisam, "_fecha_actual_ventas", lambda: date(2026, 4, 10)
    )
    monkeypatch.setattr(
        chat_estadisticas.estadisticas_ventas,
        "obtener_estadisticas",
        lambda *_args, **_kwargs: {
            "resumen": {
                "total_neto": 1234.5,
                "ventas_validas": 3,
                "unidades_netas": 12.0,
                "promedio_neto": 411.5,
            },
            "tendencia": [
                {
                    "periodo": "2026-04-10",
                    "total_neto": 1234.5,
                    "unidades_netas": 12.0,
                }
            ],
            "mas_vendidos": productos,
            "menos_vendidos": list(reversed(productos)),
            "productos": productos,
            "fuente": "Copia DBISAM · SOperacionInv y SDetalleVenta",
        },
    )

    informe = chat_estadisticas.generar_estadisticas(pregunta)
    respuesta = RespuestaEstadisticas(**informe)

    assert informe["intencion"] == intencion
    assert "2026-04-" in informe["corte"]
    assert respuesta.grafico is not None
    if intencion in {
        "ventas_hoy",
        "ventas_mes",
        "ventas_periodo",
        "transacciones_hoy",
        "transacciones_mes",
        "transacciones_periodo",
    }:
        assert any(
            indicador["etiqueta"] == "Total neto facturado"
            and indicador["valor"] == "Bs. 1.234,50"
            for indicador in informe["indicadores"]
        )
    if intencion == "ventas_producto_hoy":
        assert informe["titulo"] == "Ventas de Martillo hoy"
    if intencion == "ventas_producto_mes":
        assert informe["titulo"] == "Ventas de Martillo este mes"
    if intencion in {"ventas_producto_hoy", "ventas_producto_mes"}:
        assert any(
            indicador["etiqueta"] == "Participación en unidades positivas"
            and indicador["valor"] == "70.8%"
            for indicador in informe["indicadores"]
        )
    archivo = chat_estadisticas.generar_pdf(informe)
    with fitz.open(stream=archivo, filetype="pdf") as documento:
        texto_pdf = "\n".join(pagina.get_text() for pagina in documento)
        assert informe["titulo"] in texto_pdf


def test_pdf_muestra_la_fuente_dbisam_y_el_grafico(datos_chat_dbisam):
    informe = chat_estadisticas.generar_estadisticas(
        "¿Cuánto stock total está registrado?"
    )
    archivo = chat_estadisticas.generar_pdf(informe)

    with fitz.open(stream=archivo, filetype="pdf") as documento:
        texto = documento[0].get_text()
        assert len(documento) == 1
        assert informe["grafico"]["titulo"] in texto
        assert "SinvDep" in texto
        assert (
            "Unidades registradas\n7\nSuma de las filas de existencia de "
            "SinvDep."
        ) in texto
        assert "Valores ilustrativos" not in texto
        assert len(documento[0].get_drawings()) > 5


@pytest.mark.parametrize(
    "pregunta",
    [
        "¿Cuánto stock queda del A-1?",
        "¿Cuánto stock tiene la marca FuerzaPro?",
        "¿Qué producto tiene más stock?",
        "¿Qué artículo tiene menos existencias?",
        "¿Cuánto stock total está registrado?",
        "¿Cuántos productos tenemos?",
        "Dame un resumen del inventario",
    ],
)
def test_pdf_se_genera_para_cada_tipo_de_estadistica_dbisam(
    datos_chat_dbisam, pregunta
):
    informe = chat_estadisticas.generar_estadisticas(pregunta)
    archivo = chat_estadisticas.generar_pdf(informe)

    with fitz.open(stream=archivo, filetype="pdf") as documento:
        assert len(documento) >= 1
        assert informe["titulo"] in "\n".join(
            pagina.get_text() for pagina in documento
        )


def test_pdf_admite_el_nombre_largo_de_la_marca(datos_chat_dbisam):
    marca = "ESTANTE DE ALUMINIO PASILLO 1"
    for producto in datos_chat_dbisam["productos"]:
        if producto["marca"] == "FuerzaPro":
            producto["marca"] = marca

    informe = chat_estadisticas.generar_estadisticas(
        f"¿Cuánto stock tiene la marca {marca}?"
    )
    archivo = chat_estadisticas.generar_pdf(informe)

    with fitz.open(stream=archivo, filetype="pdf") as documento:
        texto = "\n".join(pagina.get_text() for pagina in documento)
        assert f"Existencias registradas: {marca}" in texto
        assert "7 unidades" in texto


def test_pdf_muestra_leyenda_sin_tabla_de_detalles():
    informe = {
        "titulo": "Existencias registradas: ESTANTE DE ALUMINIO PASILLO 1",
        "pregunta": "¿Cuánto stock tiene la marca FuerzaPro?",
        "descripcion": "Existencias registradas en la copia DBISAM.",
        "lectura": "Se registran 40 productos.",
        "indicadores": [
            {
                "etiqueta": "Productos",
                "valor": "40",
                "descripcion": "Productos con existencia registrada.",
            }
        ],
        "detalle_titulo": "Productos considerados",
        "detalles": [
            {
                "nombre": (
                    "ESTANTE DE ALUMINIO PASILLO 1 " + "MODULO " * 15
                    if numero == 1
                    else f"Producto {numero:02}"
                ),
                "valor": f"{numero} unidades",
                "descripcion": (
                    f"Código: P-{numero:02} · Marca: FuerzaPro "
                    + "Referencia " * 15
                    if numero == 2
                    else (
                        ""
                        if numero == 3
                        else f"Código: P-{numero:02} · Marca: FuerzaPro"
                    )
                ),
            }
            for numero in range(1, 41)
        ],
        "grafico": {
            "tipo": "barras",
            "titulo": "Existencias por producto",
            "descripcion": "Existencias registradas por producto.",
            "valores": [
                {"etiqueta": f"Producto {numero:02}", "valor": numero}
                for numero in range(1, 41)
            ],
        },
        "fuente": "Copia DBISAM de pruebas",
        "corte": "SinvDep",
    }

    archivo = chat_estadisticas.generar_pdf(informe)

    with fitz.open(stream=archivo, filetype="pdf") as documento:
        texto = "\n".join(pagina.get_text() for pagina in documento)
        texto_primera_pagina = documento[0].get_text()
        assert len(documento) == 1
        assert "Existencias registradas: ESTANTE DE ALUMINIO PASILLO 1" in texto
        assert "Gráfico de barras (10 mayores)" in texto
        assert "Leyenda del gráfico" in texto_primera_pagina
        assert "Producto 40: 40 unidades" in texto_primera_pagina
        assert "Producto 31: 31 unidades" in texto_primera_pagina
        assert "ESTANTE DE ALUMINIO" in texto
        assert "Producto 01" not in texto
        assert "MODULO" not in texto
        assert "Cada color representa el producto identificado en la leyenda." in texto
        colores_relleno = {
            tuple(dibujo["fill"])
            for dibujo in documento[0].get_drawings()
            if dibujo["fill"] is not None
        }
        assert len(colores_relleno) >= 10
