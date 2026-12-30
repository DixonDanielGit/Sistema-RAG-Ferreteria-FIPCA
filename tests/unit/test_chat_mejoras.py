from __future__ import annotations

from datetime import date

import pytest

from app.services import chat_dbisam, chat_intents


_PRODUCTOS_PRUEBA = [
    {"codigo": "20A-080", "nombre": "ARANDELA PLANA 1/2 (95-105 PZS)", "categoria": "TORNILLOS", "marca": "PASILLO 1A", "stock": 15.0, "precio_usd": 0.5, "precio_bs": 550.0},
    {"codigo": "20A-100", "nombre": "ARANDELA PLANA 1(16-33 PZS)", "categoria": "TORNILLOS", "marca": "PASILLO 1A", "stock": 45.0, "precio_usd": 0.65, "precio_bs": 715.0},
    {"codigo": "20A-108", "nombre": "ARANDELA PLANA 1-1/2 (5-6 PZS)", "categoria": "TORNILLOS", "marca": "PASILLO 1A", "stock": 10.0, "precio_usd": 1.03, "precio_bs": 1133.0},
    {"codigo": "0T5-0810", "nombre": "TOR C/HEX G5-UNC 1/2-13x1", "categoria": "TORNILLOS", "marca": "PASILLO 1B", "stock": 20.0, "precio_usd": 0.2, "precio_bs": 220.0},
    {"codigo": "PLSW-41", "nombre": "PLAST SENSAC VIGOR A BLANCO CUÑETE 4GL", "categoria": "PINTURAS", "marca": "PASILLO 2A", "stock": 5.0, "precio_usd": 35.0, "precio_bs": 38500.0},
    {"codigo": "PLSW-31", "nombre": "PLASTICA LA RENDIDORA BLANCO GL", "categoria": "PINTURAS", "marca": "PASILLO 2A", "stock": 8.0, "precio_usd": 10.0, "precio_bs": 11000.0},
    {"codigo": "BRPLCB-121", "nombre": "BROCHA MGO PLASTICO 1200 1 CEBRA", "categoria": "PINTURAS", "marca": "PASILLO 2B", "stock": 12.0, "precio_usd": 1.5, "precio_bs": 1650.0},
    {"codigo": "PG-09", "nombre": "PEGO MAPLEX MX30 GRIS 15KG", "categoria": "FERRETERIA", "marca": "PASILLO 4", "stock": 14.0, "precio_usd": 6.0, "precio_bs": 6600.0},
    {"codigo": "FDARD-9", "nombre": 'FUNDA RODILLO PELO CORTO 9"', "categoria": "PINTURAS", "marca": "PASILLO 2B", "stock": 9.0, "precio_usd": 2.0, "precio_bs": 2200.0},
    {"codigo": "ES-71", "nombre": "ESMALTE EL PRO ALUMINIO 1/4 GL", "categoria": "PINTURAS", "marca": "PASILLO 2A", "stock": 4.0, "precio_usd": 8.0, "precio_bs": 8800.0},
    {"codigo": "CBEST-126", "nombre": "CABILLA ESTRIADA 12MMx6M", "categoria": "FERRETERIA", "marca": "PASILLO 4", "stock": 30.0, "precio_usd": 7.0, "precio_bs": 7700.0},
]


def test_fraccion_exacta_1_2_excluye_1_y_1_1_2():
    coincidencias = chat_intents.buscar_productos_confiables(
        "cuantas arandelas planas de 1/2 quedan en stock",
        _PRODUCTOS_PRUEBA,
    )
    codigos = [p["codigo"] for p in coincidencias]
    assert codigos == ["20A-080"]


def test_pintura_plastica_incluye_plast_sensac_y_excluye_brochas():
    det = chat_intents.detectar(
        "cuantas ventas hubo la semana pasada de pintura plastica",
        _PRODUCTOS_PRUEBA,
    )
    assert det is not None
    assert det.clave == "productos_vendidos_periodo"
    codigos = {p["codigo"] for p in det.productos}
    assert "PLSW-41" in codigos
    assert "PLSW-31" in codigos
    assert "BRPLCB-121" not in codigos


def test_pego_excluye_funda_rodillo_pelo():
    det = chat_intents.detectar(
        "cuantas ventas hubo la semana pasada de pego",
        _PRODUCTOS_PRUEBA,
    )
    assert det is not None
    codigos = {p["codigo"] for p in det.productos}
    assert "PG-09" in codigos
    assert "FDARD-9" not in codigos


def test_prefijo_codigo_0t5_no_toma_comience():
    det = chat_intents.detectar(
        "cuantas ventas hubo de productos cuyo codigo comience por 0t5",
        _PRODUCTOS_PRUEBA,
    )
    assert det is not None
    assert det.clave == "productos_vendidos_periodo"
    assert det.codigo_buscado == "prefijo:0T5"
    assert [p["codigo"] for p in det.productos] == ["0T5-0810"]


def test_facturas_filtradas_por_departamento_pinturas():
    det = chat_intents.detectar(
        "cuantas facturas hubo la semana pasada del departamento de pinturas",
        _PRODUCTOS_PRUEBA,
    )
    assert det is not None
    assert det.clave == "transacciones_periodo"
    assert det.categoria == "pinturas"
    assert all(p["categoria"] == "PINTURAS" for p in det.productos)


def test_ultima_compra_producto_y_preguntas_sugeridas_compras(monkeypatch):
    det = chat_intents.detectar(
        "cual ha sido la ultima cabilla que se ha comprado",
        _PRODUCTOS_PRUEBA,
    )
    assert det is not None
    assert det.clave == "ultima_compra_producto"
    assert [p["codigo"] for p in det.productos] == ["CBEST-126"]

    monkeypatch.setattr(
        chat_dbisam,
        "_cargar_datos",
        lambda: {"productos": _PRODUCTOS_PRUEBA, "deposito": 1, "resumen": {}},
    )
    categorias = chat_dbisam.preguntas_sugeridas()
    nombres = [c["nombre"] for c in categorias]
    assert "Compras" in nombres
    assert any(
        "pasillos" in chat_dbisam.responder("¿Qué marcas de productos manejan?")["respuesta"].lower()
        for _ in [1]
    )


def test_detecta_fecha_de_compra_con_varios_sinonimos_y_productos():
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
    preguntas = (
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
    )

    for pregunta, codigos_esperados in preguntas:
        deteccion = chat_intents.detectar(pregunta, productos)

        assert deteccion is not None, pregunta
        assert deteccion.clave == "ultima_compra_producto", pregunta
        assert {
            producto["codigo"] for producto in deteccion.productos
        } == codigos_esperados, pregunta


def test_sensa_color_en_dos_palabras_encuentra_plast_sensac():
    det = chat_intents.detectar(
        "¿Cuál fue la última compra registrada de sensa color?",
        _PRODUCTOS_PRUEBA,
    )
    assert det is not None
    assert det.clave == "ultima_compra_producto"
    assert [p["codigo"] for p in det.productos] == ["PLSW-41"]


def test_quien_nos_vende_no_incluye_nos_como_termino():
    productos = _PRODUCTOS_PRUEBA + [
        {"codigo": "CT-I", "nombre": "CEMENTO GRIS SACO 42,5KG", "categoria": "FERRETERIA", "marca": "", "stock": 10.0, "precio_usd": 8.0, "precio_bs": 8800.0},
    ]
    det = chat_intents.detectar("¿Quién nos vende Cemento gris?", productos)
    assert det is not None
    assert det.clave == "proveedor_producto"
    assert [p["codigo"] for p in det.productos] == ["CT-I"]


def test_stock_historico_por_fecha_cemento(monkeypatch):
    from app.services import estadisticas_ventas

    productos = _PRODUCTOS_PRUEBA + [
        {"codigo": "CT-I", "nombre": "CEMENTO GRIS SACO 42,5KG", "categoria": "FERRETERIA", "marca": "", "stock": 675.0, "precio_usd": 8.0, "precio_bs": 8800.0},
    ]
    det = chat_intents.detectar("cuanto cemento quedaba el 17/12/26", productos)
    assert det is not None
    assert det.clave == "stock_producto_fecha"
    assert [p["codigo"] for p in det.productos] == ["CT-I"]

    monkeypatch.setattr(
        chat_dbisam,
        "_cargar_datos",
        lambda: {"productos": productos, "deposito": 1, "resumen": {}},
    )
    monkeypatch.setattr(
        estadisticas_ventas,
        "obtener_stock_historico_productos",
        lambda fecha, codigos: {
            "CT-I": {
                "stock_actual": 675.0,
                "vendido_posterior": 97.0,
                "comprado_posterior": 0.0,
                "stock_fecha": 772.0,
            }
        },
    )
    resp = chat_dbisam.responder("cuanto cemento quedaba el 17/12/26")
    assert resp["intencion"] == "stock_producto_fecha"
    assert "772 unidades estimadas al cierre del 2026-12-17" in resp["respuesta"]
    assert resp["exportacion_disponible"] is True

    from app.services import chat_exportaciones
    archivo = chat_exportaciones.generar_excel("cuanto cemento quedaba el 17/12/26")
    assert archivo.intencion == "stock_producto_fecha"
    assert archivo.filas == 1
    assert archivo.nombre == "stock-historico-2026-12-17.xlsx"

    det_sin_verbo = chat_intents.detectar("cuantas arandelas planas de 1/2 el 17/12/26", productos)
    assert det_sin_verbo is not None
    assert det_sin_verbo.clave == "stock_producto_fecha"
    assert [p["codigo"] for p in det_sin_verbo.productos] == ["20A-080"]

    for variante in (
        "cuanto cemento quedo el 7/1/26",
        "cuanto cemento hubo el 7/1/26",
        "cuanto cemento sobro el 7/1/26",
        "cuanto cemento quedo el mes pasado",
        "cuanto cemento quedo el año pasado",
        "cuanto cemento quedo la semana pasada",
        "cuanto cemento quedo los ultimos 2 meses",
        "cuanto cemento quedo hoy",
        "cuanto cemento quedo ayer",
    ):
        det_var = chat_intents.detectar(variante, productos)
        assert det_var is not None
        assert det_var.clave == "stock_producto_fecha"
        assert [p["codigo"] for p in det_var.productos] == ["CT-I"]


def test_medida_decimal_con_espacio_y_coma():
    productos = _PRODUCTOS_PRUEBA + [
        {"codigo": "CBTRA-526", "nombre": "CABILLA TRAFILADA 5.2MMx6M", "categoria": "FERRETERIA", "marca": "", "stock": 20.0, "precio_usd": 1.5, "precio_bs": 1650.0},
    ]
    for q in (
        "¿Qué cantidad de cabilla de 5.2 mm compré la última vez?",
        "¿Qué cantidad de cabilla de 5,2 mm compré la última vez?",
    ):
        det = chat_intents.detectar(q, productos)
        assert det is not None
        assert det.clave == "ultima_compra_producto"
        assert [p["codigo"] for p in det.productos] == ["CBTRA-526"]


@pytest.mark.parametrize(
    "nombre_catalogo",
    (
        "CURVA ELEC PAVCO 3/4 X 90°",
        "CURVA ELEC PAVCO 3/4x90°",
        'CURVA ELEC PAVCO 3/4" X 90°',
        "CURVA ELEC PAVCO 3/4 X 90 GRADOS",
    ),
)
def test_proveedor_compra_con_curva_de_fraccion(nombre_catalogo):
    productos = [
        {
            "codigo": "CURV-34",
            "nombre": nombre_catalogo,
            "categoria": "ELECTRICIDAD",
            "marca": "",
            "stock": 10.0,
        }
    ]
    for pregunta in (
        "a que proveedor le compramos las CURVA ELEC PAVCO 3/4x90°",
        "a que proveedor le compramos la CURVA ELEC PAVCO 3/4 x 90",
        "¿A qué proveedor nos vendió la CURVA ELEC PAVCO 3/4x90°?",
    ):
        det = chat_intents.detectar(pregunta, productos)
        assert det is not None
        assert det.clave == "ultima_compra_producto"
        assert [p["codigo"] for p in det.productos] == ["CURV-34"]


def test_proveedor_compra_acepta_sinonimo_elec_electrica():
    productos = [
        {
            "codigo": "CURV-34",
            "nombre": "CURVA ELECTRICA PAVCO 3/4 X 90°",
            "categoria": "ELECTRICIDAD",
            "marca": "",
            "stock": 10.0,
        }
    ]
    det = chat_intents.detectar(
        "a que proveedor le compramos las CURVA ELEC PAVCO 3/4x90°",
        productos,
    )
    assert det is not None
    assert det.clave == "ultima_compra_producto"
    assert [p["codigo"] for p in det.productos] == ["CURV-34"]


def test_proveedor_compra_con_codo_sinonimo_y_periodo_explicito():
    productos = [
        {
            "codigo": "CURV-34",
            "nombre": "CURVA ELEC PAVCO 3/4 X 90°",
            "categoria": "ELECTRICIDAD",
            "marca": "",
            "stock": 10.0,
        }
    ]

    det = chat_intents.detectar(
        "quien nos vendio el codo electrico pavco de 3/4 x 90 grados este mes",
        productos,
    )

    assert det is not None
    assert det.clave == "proveedor_compra_periodo"
    assert [p["codigo"] for p in det.productos] == ["CURV-34"]

    ultima = chat_intents.detectar(
        "a que proveedor le compramos el codo electrico pavco 3/4x90 la ultima vez",
        productos,
    )
    assert ultima is not None
    assert ultima.clave == "ultima_compra_producto"
    assert [p["codigo"] for p in ultima.productos] == ["CURV-34"]


@pytest.mark.parametrize(
    ("pregunta", "codigos_esperados"),
    (
        (
            "CUANTOS TIPOS DE MALLA PAJARERA TENEMOS",
            {"MALLA-01", "MALLA-02"},
        ),
        ("¿Cuántas variedades de malla para gallinero hay?", {"MALLA-01", "MALLA-02"}),
        ("¿Qué tipos de malla gallinera tenemos?", {"MALLA-01", "MALLA-02"}),
        ("¿Qué tipos de malla avícola manejamos?", {"MALLA-01", "MALLA-02"}),
        ("¿Cuántas referencias de malla para pájaros hay?", {"MALLA-01", "MALLA-02"}),
        ("¿Cuántos tipos de cemento tenemos?", {"CEM-01", "CEM-02"}),
    ),
)
def test_detecta_cantidad_de_tipos_de_producto(pregunta, codigos_esperados):
    productos = [
        {
            "codigo": "MALLA-01",
            "nombre": "MALLA PAJARERA GALVANIZADA 1/2",
            "categoria": "FERRETERIA",
            "marca": "",
            "stock": 5.0,
        },
        {
            "codigo": "MALLA-02",
            "nombre": "MALLA HEXAGONAL PARA GALLINERO 1/2",
            "categoria": "FERRETERIA",
            "marca": "",
            "stock": 2.0,
        },
        {
            "codigo": "CEM-01",
            "nombre": "CEMENTO GRIS SACO 42KG",
            "categoria": "CONSTRUCCION",
            "marca": "",
            "stock": 10.0,
        },
        {
            "codigo": "CEM-02",
            "nombre": "CEMENTO BLANCO SACO 20KG",
            "categoria": "CONSTRUCCION",
            "marca": "",
            "stock": 6.0,
        },
    ]

    deteccion = chat_intents.detectar(pregunta, productos)

    assert deteccion is not None
    assert deteccion.clave == "cantidad_tipos_producto"
    assert {producto["codigo"] for producto in deteccion.productos} == codigos_esperados


def test_responde_cuantos_tipos_de_malla_pajarera_tenemos(monkeypatch):
    productos = [
        {
            "codigo": "MALLA-01",
            "nombre": "MALLA PAJARERA GALVANIZADA 1/2",
            "categoria": "FERRETERIA",
            "marca": "",
            "stock": 5.0,
        },
        {
            "codigo": "MALLA-02",
            "nombre": "MALLA HEXAGONAL PARA GALLINERO 1/2",
            "categoria": "FERRETERIA",
            "marca": "",
            "stock": 2.0,
        },
        {
            "codigo": "CEM-01",
            "nombre": "CEMENTO GRIS SACO 42KG",
            "categoria": "CONSTRUCCION",
            "marca": "",
            "stock": 10.0,
        },
    ]
    monkeypatch.setattr(
        chat_dbisam,
        "_cargar_datos",
        lambda: {"productos": productos, "resumen": {}},
    )

    respuesta = chat_dbisam.responder(
        "CUANTOS TIPOS DE MALLA PAJARERA TENEMOS"
    )

    assert respuesta["intencion"] == "cantidad_tipos_producto"
    assert "Encontré 2 tipos" in respuesta["respuesta"]
    assert "MALLA-01" in respuesta["respuesta"]
    assert "MALLA-02" in respuesta["respuesta"]
    assert "CEM-01" not in respuesta["respuesta"]


def test_mencion_producto_con_fraccion_y_barra():
    productos = [
        {
            "codigo": "CURV-34",
            "nombre": "CURVA ELEC PAVCO 3/4 X 90°",
            "categoria": "ELECTRICIDAD",
            "marca": "",
            "stock": 10.0,
        }
    ]
    for pregunta in (
        "cuantas ventas hubo de la CURVA ELEC PAVCO 3/4x90° este mes",
        "cuantas CURVA ELEC PAVCO 3/4x90° hay",
    ):
        det = chat_intents.detectar(pregunta, productos)
        assert det is not None
        assert det.producto is not None
        assert det.producto["codigo"] == "CURV-34"


def test_precio_con_fracciones_unidades_y_sinonimos():
    productos = [
        {"codigo": "ES-71", "nombre": "ESMALTE EL PRO ALUMINIO 1/4 GL", "categoria": "PINTURAS", "marca": "", "stock": 4.0},
        {"codigo": "TUB-1/2", "nombre": "TUBO PVC 1/2 PULG", "categoria": "PLOMERIA", "marca": "", "stock": 50.0},
        {"codigo": "CT-I", "nombre": "CEMENTO GRIS SACO 42,5KG", "categoria": "FERRETERIA", "marca": "", "stock": 100.0},
        {"codigo": "CBEST-126", "nombre": "CABILLA ESTRIADA 12MMx6M", "categoria": "FERRETERIA", "marca": "", "stock": 30.0},
        {"codigo": "AR-1/2", "nombre": "ARANDELA PLANA 1/2 (95-105 PZS)", "categoria": "TORNILLOS", "marca": "", "stock": 15.0},
        {"codigo": "AR-1-1/2", "nombre": "ARANDELA PLANA 1-1/2 (5-6 PZS)", "categoria": "TORNILLOS", "marca": "", "stock": 10.0},
    ]
    casos = {
        "cuanto cuesta el esmalte de 1/4": "ES-71",
        "cuanto cuesta el esmalte 1/4 gl": "ES-71",
        "cuanto cuesta el esmalte de 1/4 de galon": "ES-71",
        "cuanto cuesta el esmalte de cuarto de galon": "ES-71",
        "cuanto cuesta el esmalte de un cuarto de galon": "ES-71",
        "cuanto sale el esmalte de 1/4": "ES-71",
        "a como esta el esmalte de 1/4": "ES-71",
        "cuanto cuesta el tubo de 1/2 pulgada": "TUB-1/2",
        "cuanto cuesta el tubo de media pulgada": "TUB-1/2",
        "cuanto cuesta la arandela de media pulgada": "AR-1/2",
        "cuanto cuesta la arandela de una pulgada y media": "AR-1-1/2",
        "cuanto cuesta el cemento de 42.5 kilos": "CT-I",
        "cuanto cuesta la cabilla de 12 milimetros": "CBEST-126",
    }
    for pregunta, codigo in casos.items():
        det = chat_intents.detectar(pregunta, productos)
        assert det is not None, pregunta
        assert det.clave == "precio_producto", pregunta
        assert [p["codigo"] for p in det.productos] == [codigo], pregunta


def test_medida_fraccionada_con_unidad_no_se_recorta():
    assert chat_intents._extraer_medidas_exactas("esmalte de 1/4 gl") == ("1/4",)
    assert chat_intents._extraer_medidas_exactas("tubo de 1/2 pulg") == ("1/2",)
    assert chat_intents._extraer_medidas_exactas("cabilla de 12 mm") == ("12mm",)
