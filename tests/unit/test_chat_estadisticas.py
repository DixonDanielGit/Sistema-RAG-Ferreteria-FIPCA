import fitz
import pytest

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


@pytest.mark.parametrize(
    "pregunta",
    [
        "¿Qué productos tienen poco stock?",
        "¿Cuánto se vendió hoy?",
        "¿Qué productos están agotados?",
        "¿Cuánto stock queda del B-2?",
    ],
)
def test_no_genera_estadisticas_con_datos_no_validados(
    datos_chat_dbisam, pregunta
):
    with pytest.raises(ValueError, match="No hay estadísticas disponibles"):
        chat_estadisticas.generar_estadisticas(pregunta)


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
