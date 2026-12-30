from __future__ import annotations

from datetime import date
from io import BytesIO

import pytest
from openpyxl import load_workbook

from app.services import (
    chat_dbisam,
    chat_exportaciones,
    chat_intents,
    estadisticas_ventas,
    ventas_postgres,
)

_PRODUCTOS = [
    {
        "codigo": "RIEL-22",
        "nombre": 'RIEL 2"X2MM',
        "categoria": "FERRETERIA",
        "marca": "",
        "stock": 4.0,
    },
]

_PROVEEDORES = [
    {
        "codigo": "J295036906",
        "descripcion": "HIERRO Y MATERIALES DE ABREU CA",
        "tiene_compras": True,
    },
    {
        "codigo": "J312551976",
        "descripcion": "TORNILLOS ESTRADA C.A.",
        "tiene_compras": True,
    },
    {
        "codigo": "J298352264",
        "descripcion": "FERCOVEN C.A.",
        "tiene_compras": True,
    },
    {
        "codigo": "J000000001",
        "descripcion": "HIERRO BARQUISIMETO C.A.",
        "tiene_compras": True,
    },
]


def _datos_catalogo() -> dict:
    return {
        "productos": _PRODUCTOS,
        "resumen": {},
        "deposito": "01",
        "fecha_archivo_copia": None,
        "ultima_fecha_venta": None,
    }


def _resultado_compra() -> dict:
    return {
        "estado": "encontrado",
        "proveedor": {
            "codigo": "J295036906",
            "descripcion": "HIERRO Y MATERIALES DE ABREU CA",
        },
        "compra": {
            "id_operacion": 51138,
            "documento": "04122026",
            "fecha": date(2026, 12, 4),
            "total_neto": 1747.77,
        },
        "lineas": [
            {
                "codigo": "RIEL-22",
                "descripcion": 'RIEL 2"X2MM',
                "cantidad": 10.0,
                "precio_con_descuento": 27.5,
                "costo_ext": None,
                "costo_unitario": 27.5,
            }
        ],
        "sugerencias": [],
    }


@pytest.mark.parametrize(
    ("pregunta", "esperado"),
    (
        (
            "CUAL FUE EL ULTIMO PRODUCTO QUE COMPRE A "
            "HIERRO Y MATERIALES DE ABREU",
            "hierro y materiales de abreu",
        ),
        (
            "que productos le compramos a HIERRO Y MATERIALES DE ABREU",
            "hierro y materiales de abreu",
        ),
        (
            "ultima compra del proveedor TORNILLOS ESTRADA",
            "tornillos estrada",
        ),
        (
            "que le compre a HIERRO Y MATERIALES DE ABREU en el ultimo mes",
            "hierro y materiales de abreu",
        ),
    ),
)
def test_detecta_ultima_compra_de_proveedor(pregunta, esperado):
    deteccion = chat_intents.detectar(pregunta, _PRODUCTOS)

    assert deteccion is not None
    assert deteccion.clave == "ultima_compra_proveedor"
    assert deteccion.proveedor_buscado == esperado


def test_ultima_compra_de_producto_no_se_confunde_con_proveedor():
    productos = [
        {
            "codigo": "CBEST-126",
            "nombre": "CABILLA ESTRIADA 12MMx6M",
            "categoria": "FERRETERIA",
            "marca": "",
            "stock": 30.0,
        },
        {
            "codigo": "PLSW-41",
            "nombre": "PLAST SENSAC VIGOR A BLANCO CUÑETE 4GL",
            "categoria": "PINTURAS",
            "marca": "",
            "stock": 5.0,
        },
    ]

    cabilla = chat_intents.detectar(
        "cual ha sido la ultima cabilla que se ha comprado", productos
    )
    sensa = chat_intents.detectar("ultima compra de sensa color", productos)

    assert cabilla is not None
    assert cabilla.clave == "ultima_compra_producto"
    assert sensa is not None
    assert sensa.clave == "ultima_compra_producto"


def test_pregunta_proveedor_de_producto_sin_periodo_responde_ultima_compra(
    monkeypatch,
):
    producto = {
        "codigo": "CURV-34",
        "nombre": "CURVA ELEC PAVCO 3/4 X 90°",
        "categoria": "ELECTRICIDAD",
        "marca": "",
        "stock": 10.0,
    }
    datos = {**_datos_catalogo(), "productos": [producto]}
    codigos_consultados = []

    def fake_ultima_compra(codigos):
        codigos_consultados.extend(codigos)
        return {
            "registro": {
                "codigo": "CURV-34",
                "descripcion": producto["nombre"],
                "fecha": date(2026, 12, 4),
                "documento": "04122026",
                "cantidad": 12.0,
                "proveedor": "PAVCO DISTRIBUIDORA CA",
                "costo_ext": None,
                "precio_con_descuento": None,
            },
            "lineas_totales": 1,
            "cabeceras_compra": 1,
        }

    monkeypatch.setattr(chat_dbisam, "_cargar_datos", lambda: datos)
    monkeypatch.setattr(
        estadisticas_ventas,
        "obtener_ultima_compra_producto",
        fake_ultima_compra,
    )

    respuesta = chat_dbisam.responder(
        "a que proveedor le compramos el codo electrico pavco 3/4x90°"
    )

    assert respuesta["intencion"] == "ultima_compra_producto"
    assert codigos_consultados == ["CURV-34"]
    assert "PAVCO DISTRIBUIDORA CA" in respuesta["respuesta"]
    assert "La última compra registrada" in respuesta["respuesta"]
    assert (
        "Si desea consultar una compra específica, indique la fecha "
        "o el período para filtrar."
        in respuesta["respuesta"]
    )


@pytest.mark.parametrize(
    ("pregunta", "codigos_esperados"),
    (
        (
            "CUANDO FUE LA ULTIMA VEZ QUE COMPRAMOS MALLA PISO",
            {"MALLA-01", "MALLA-02"},
        ),
        (" CUANDO COMPRAMOS LA MALLA PISO", {"MALLA-01", "MALLA-02"}),
        ("¿En qué fecha adquirimos el mallazo para piso?", {"MALLA-01", "MALLA-02"}),
        (
            "¿Cuándo fue la compra más reciente de malla electrosoldada para pisos?",
            {"MALLA-02"},
        ),
    ),
)
def test_responde_fecha_ultima_compra_de_varios_productos(
    monkeypatch, pregunta, codigos_esperados
):
    productos = [
        {
            "codigo": "MALLA-01",
            "nombre": "MALLA PISO 2X3 MALLA 10CM",
            "categoria": "CONSTRUCCION",
            "marca": "",
            "stock": 5.0,
        },
        {
            "codigo": "MALLA-02",
            "nombre": "MALLA ELECTROSOLDADA PISO 2X3",
            "categoria": "CONSTRUCCION",
            "marca": "",
            "stock": 3.0,
        },
    ]
    datos = {**_datos_catalogo(), "productos": productos}
    codigos_consultados = []

    def fake_ultima_compra(codigos):
        codigos_consultados.extend(codigos)
        return {
            "registro": {
                "codigo": "MALLA-02",
                "descripcion": "MALLA ELECTROSOLDADA PISO 2X3",
                "fecha": date(2026, 12, 18),
                "documento": "18122026",
                "cantidad": 10.0,
                "proveedor": "MATERIALES EJEMPLO CA",
                "costo_ext": None,
                "precio_con_descuento": None,
            },
            "lineas_totales": 1,
            "cabeceras_compra": 1,
        }

    monkeypatch.setattr(chat_dbisam, "_cargar_datos", lambda: datos)
    monkeypatch.setattr(
        estadisticas_ventas,
        "obtener_ultima_compra_producto",
        fake_ultima_compra,
    )

    respuesta = chat_dbisam.responder(pregunta)

    assert respuesta["intencion"] == "ultima_compra_producto"
    assert set(codigos_consultados) == codigos_esperados
    assert "2026-12-18" in respuesta["respuesta"]
    assert "MATERIALES EJEMPLO CA" in respuesta["respuesta"]


def test_pregunta_sugerida_ultimo_producto_comprado_a_abreu(monkeypatch):
    monkeypatch.setattr(chat_dbisam, "_cargar_datos", _datos_catalogo)
    categorias = chat_dbisam.preguntas_sugeridas()
    compras = next(c for c in categorias if c["nombre"] == "Compras")

    pregunta = (
        "¿Cuál fue el último producto que compré a "
        "Hierro y Materiales de Abreu?"
    )
    assert pregunta in compras["preguntas"]
    deteccion = chat_intents.detectar(pregunta, _PRODUCTOS)
    assert deteccion is not None
    assert deteccion.clave == "ultima_compra_proveedor"
    assert deteccion.proveedor_buscado == "hierro y materiales de abreu"


def test_resolver_proveedor_tolera_errores_de_escritura():
    resultado = ventas_postgres.resolver_proveedor(
        "HIERO Y MATERIALES DE ABRREU", _PROVEEDORES
    )

    assert resultado["estado"] == "encontrado"
    assert resultado["proveedor"]["codigo"] == "J295036906"


def test_resolver_proveedor_sugiere_cuando_no_encuentra():
    resultado = ventas_postgres.resolver_proveedor(
        "FERRETERIA INEXISTENTE XYZ", _PROVEEDORES
    )

    assert resultado["estado"] == "no_encontrado"
    assert resultado["proveedor"] is None
    assert resultado["sugerencias"]


def test_resolver_proveedor_sugiere_cuando_es_ambiguo():
    resultado = ventas_postgres.resolver_proveedor("HIERRO", _PROVEEDORES)

    assert resultado["estado"] == "ambiguo"
    assert resultado["proveedor"] is None
    assert "HIERRO Y MATERIALES DE ABREU CA" in resultado["sugerencias"]


def test_obtener_ultima_compra_proveedor_consulta_cabecera_y_lineas(
    monkeypatch,
):
    def fake_todos(sql, params=None, **_kwargs):
        if "FROM dbisam_proveedor" in sql:
            return [dict(fila) for fila in _PROVEEDORES]
        if "FROM dbisam_compra_linea c" in sql:
            assert params[0] == 51138
            assert params[2] == "J295036906"
            return [
                {
                    "codigo": "RIEL-22",
                    "descripcion": 'RIEL 2"X2MM',
                    "cantidad": 10.0,
                    "precio_con_descuento": 27.5,
                    "costo_actual_ext": None,
                }
            ]
        raise AssertionError(sql)

    def fake_uno(sql, params=None, **_kwargs):
        assert "FROM dbisam_compra_linea c" in sql
        assert params == ("J295036906",)
        return {
            "id_operacion": 51138,
            "tipo_operacion": 6,
            "documento": "04122026",
            "fecha": date(2026, 12, 4),
            "total_neto": 1747.77,
        }

    monkeypatch.setattr(ventas_postgres, "consultar_todos", fake_todos)
    monkeypatch.setattr(ventas_postgres, "consultar_uno", fake_uno)

    resultado = ventas_postgres.obtener_ultima_compra_proveedor(
        "HIERO Y MATERIALES DE ABREU"
    )

    assert resultado["estado"] == "encontrado"
    assert resultado["proveedor"]["descripcion"] == (
        "HIERRO Y MATERIALES DE ABREU CA"
    )
    assert resultado["compra"]["documento"] == "04122026"
    assert resultado["compra"]["fecha"] == date(2026, 12, 4)
    assert resultado["lineas"][0]["costo_unitario"] == 27.5


def test_responder_ultima_compra_proveedor_lista_productos_y_habilita_excel(
    monkeypatch,
):
    monkeypatch.setattr(chat_dbisam, "_cargar_datos", _datos_catalogo)
    monkeypatch.setattr(
        estadisticas_ventas,
        "obtener_ultima_compra_proveedor",
        lambda _nombre: _resultado_compra(),
    )

    respuesta = chat_dbisam.responder(
        "CUAL FUE EL ULTIMO PRODUCTO QUE COMPRE A "
        "HIERRO Y MATERIALES DE ABREU"
    )

    assert respuesta["intencion"] == "ultima_compra_proveedor"
    assert respuesta["exportacion_disponible"] is True
    assert "HIERRO Y MATERIALES DE ABREU CA" in respuesta["respuesta"]
    assert 'RIEL 2"X2MM' in respuesta["respuesta"]
    assert "documento 04122026" in respuesta["respuesta"]
    assert "2026-12-04" in respuesta["respuesta"]
    assert (
        "Datos consultados: compras vigentes del espejo PostgreSQL."
        in respuesta["respuesta"]
    )


def test_responder_ultima_compra_proveedor_sugiere_si_no_encuentra(
    monkeypatch,
):
    monkeypatch.setattr(chat_dbisam, "_cargar_datos", _datos_catalogo)
    monkeypatch.setattr(
        estadisticas_ventas,
        "obtener_ultima_compra_proveedor",
        lambda _nombre: {
            "estado": "no_encontrado",
            "proveedor": None,
            "sugerencias": ["HIERRO Y MATERIALES DE ABREU CA"],
        },
    )

    respuesta = chat_dbisam.responder("que le compre a hiero materiales")

    assert respuesta["intencion"] == "ultima_compra_proveedor"
    assert respuesta["exportacion_disponible"] is False
    assert "Quisiste decir HIERRO Y MATERIALES DE ABREU CA" in respuesta["respuesta"]


def test_exportar_ultima_compra_proveedor_a_excel(monkeypatch):
    monkeypatch.setattr(chat_dbisam, "_cargar_datos", _datos_catalogo)
    monkeypatch.setattr(
        estadisticas_ventas,
        "obtener_ultima_compra_proveedor",
        lambda _nombre: _resultado_compra(),
    )
    pregunta = (
        "CUAL FUE EL ULTIMO PRODUCTO QUE COMPRE A "
        "HIERRO Y MATERIALES DE ABREU"
    )

    assert (
        chat_dbisam.intencion_exportacion_excel(pregunta)
        == "ultima_compra_proveedor"
    )
    archivo = chat_exportaciones.generar_excel(pregunta)
    hoja = load_workbook(
        BytesIO(archivo.contenido), data_only=False
    )["Última compra"]

    assert archivo.intencion == "ultima_compra_proveedor"
    assert archivo.filas == 1
    assert archivo.nombre == "ultima-compra-proveedor-2026-12-04.xlsx"
    assert hoja["A1"].value == "Proveedor"
    assert hoja["B1"].value == "HIERRO Y MATERIALES DE ABREU CA"
    assert hoja["A9"].value == "Código"
    assert hoja["A10"].value == "RIEL-22"
    assert hoja["B10"].value == 'RIEL 2"X2MM'
    assert hoja["C10"].value == 10
    assert hoja["D10"].value == 27.5
    assert hoja["E10"].value == "04122026"
    assert hoja["F10"].value == "2026-12-04"
    assert hoja["G10"].value == "HIERRO Y MATERIALES DE ABREU CA"
