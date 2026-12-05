from datetime import date

import pytest

from app.services import chat_dbisam
from app.services.chat_intents import detectar


def test_carga_catalogo_y_distingue_existencia_faltante(datos_chat_dbisam):
    productos = datos_chat_dbisam["productos"]
    por_codigo = {producto["codigo"]: producto for producto in productos}

    assert datos_chat_dbisam["resumen"] == {
        "productos_catalogo": 3,
        "productos_con_existencia": 2,
        "productos_sin_fila_existencia": 1,
        "unidades_registradas": 7.0,
    }
    assert por_codigo["A-1"]["categoria"] == "Herramientas"
    assert por_codigo["B-2"]["stock"] is None
    assert por_codigo["C-3"]["stock"] == 0.0


def test_resumen_dashboard_incluye_existencias_por_categoria_y_limites_de_la_copia(
    datos_chat_dbisam,
):
    resumen = chat_dbisam.obtener_resumen_dashboard()

    assert resumen["productos_catalogo"] == 3
    assert resumen["productos_con_existencia"] == 2
    assert resumen["productos_sin_fila_existencia"] == 1
    assert resumen["unidades_registradas"] == 7.0
    assert resumen["unidades_positivas_registradas"] == 7.0
    assert resumen["productos_con_existencia_positiva"] == 1
    assert resumen["productos_agotados"] == 1
    assert resumen["productos_con_existencia_negativa"] == 0
    assert resumen["productos_mayor_existencia"] == [
        {"nombre": "Martillo", "codigo": "A-1", "unidades": 7.0}
    ]
    assert resumen["existencias_por_categoria"] == [
        {"nombre": "Herramientas", "unidades": 7.0, "referencias": 1},
        {"nombre": "Adhesivos", "unidades": 0.0, "referencias": 1},
    ]
    assert resumen["deposito"] == "01"
    assert resumen["fuente"] == chat_dbisam.ETIQUETA_FUENTE
    assert resumen["fecha_actualizacion"] is None


def test_resumen_dashboard_grafica_cinco_mayores_y_agrega_otros(monkeypatch):
    productos = [
        {
            "codigo": f"P-{indice}",
            "nombre": f"Producto {indice}",
            "marca": "",
            "stock": existencia,
        }
        for indice, existencia in enumerate(
            [70.0, 60.0, 50.0, 40.0, 30.0, 20.0, 10.0, 0.0, -2.0, None],
            start=1,
        )
    ]
    monkeypatch.setattr(
        chat_dbisam,
        "_cargar_datos",
        lambda: {
            "productos": productos,
            "resumen": {
                "productos_catalogo": len(productos),
                "productos_con_existencia": len(productos) - 1,
                "productos_sin_fila_existencia": 1,
                "unidades_registradas": 278.0,
            },
            "deposito": "01",
            "corte": "Copia DBISAM de pruebas · tabla SinvDep",
        },
    )

    resumen = chat_dbisam.obtener_resumen_dashboard()

    assert resumen["unidades_positivas_registradas"] == 280.0
    assert resumen["productos_con_existencia_positiva"] == 7
    assert resumen["productos_agotados"] == 1
    assert resumen["productos_con_existencia_negativa"] == 1
    assert resumen["productos_sin_fila_existencia"] == 1
    assert [
        producto["codigo"]
        for producto in resumen["productos_mayor_existencia"][:5]
    ] == ["P-1", "P-2", "P-3", "P-4", "P-5"]
    assert resumen["productos_mayor_existencia"][-1] == {
        "nombre": "Otros productos",
        "codigo": None,
        "unidades": 30.0,
    }


def test_existencias_por_categoria_excluye_filas_ausentes_y_conserva_negativos(
    monkeypatch,
):
    productos = [
        {"codigo": "P-1", "nombre": "A", "categoria": "Ferretería", "stock": 4.0},
        {"codigo": "P-2", "nombre": "B", "categoria": "", "stock": 3.0},
        {"codigo": "P-3", "nombre": "C", "categoria": "Ferretería", "stock": -2.0},
        {"codigo": "P-4", "nombre": "D", "categoria": "Sin ventas", "stock": None},
    ]
    monkeypatch.setattr(
        chat_dbisam,
        "_cargar_datos",
        lambda: {
            "productos": productos,
            "resumen": {
                "productos_catalogo": 4,
                "productos_con_existencia": 3,
                "productos_sin_fila_existencia": 1,
                "unidades_registradas": 5.0,
            },
            "deposito": "01",
            "corte": "Tabla SinvDep",
        },
    )

    resumen = chat_dbisam.obtener_resumen_dashboard()

    assert resumen["productos_con_existencia_positiva"] == 2
    assert resumen["productos_agotados"] == 0
    assert resumen["productos_con_existencia_negativa"] == 1
    assert resumen["productos_sin_fila_existencia"] == 1
    assert resumen["existencias_por_categoria"] == [
        {"nombre": "Sin categoría", "unidades": 3.0, "referencias": 1},
        {"nombre": "Ferretería", "unidades": 2.0, "referencias": 2},
    ]


def test_consulta_producto_sin_fila_no_infiere_stock_cero(datos_chat_dbisam):
    resultado = chat_dbisam.responder("¿Cuánto stock queda del B-2?")

    assert resultado["intencion"] == "stock_producto"
    assert "no confirma que tenga cero unidades" in resultado["respuesta"]
    assert "Datos consultados:" in resultado["respuesta"]
    assert "SinvDep" not in resultado["respuesta"]
    assert resultado["estadisticas_disponibles"] is False


def test_consulta_de_stock_total_explica_cobertura(datos_chat_dbisam):
    resultado = chat_dbisam.responder("¿Cuánto stock total está registrado?")

    assert resultado["intencion"] == "stock_total"
    assert "7 unidades" in resultado["respuesta"]
    assert "1 producto del catálogo no tiene fila" in resultado["respuesta"]
    assert resultado["estadisticas_disponibles"] is False
    assert resultado["exportacion_disponible"] is True
    assert (
        chat_dbisam.intencion_exportacion_excel(
            "¿Cuánto stock total está registrado?"
        )
        == "stock_total"
    )


def test_conteo_generadores_agrega_referencias_y_existencias(
    datos_chat_dbisam,
):
    datos_chat_dbisam["productos"] = [
        {
            "codigo": "G-1",
            "nombre": "Generador 3000",
            "marca": "",
            "stock": 4.0,
        },
        {
            "codigo": "G-2",
            "nombre": "Generadores diesel",
            "marca": "",
            "stock": 0.0,
        },
        {
            "codigo": "G-3",
            "nombre": "Equipo generador",
            "marca": "",
            "stock": None,
        },
        {
            "codigo": "T-1",
            "nombre": "Taladro",
            "marca": "",
            "stock": 100.0,
        },
    ]

    resultado = chat_dbisam.responder("¿Cuántos generadores tenemos?")

    assert resultado["intencion"] == "cantidad_generadores"
    assert "3 referencias distintas de generador" in resultado["respuesta"]
    assert "4 unidades para 2 de ellas" in resultado["respuesta"]
    assert "1 producto del catálogo no tiene fila de existencia" in resultado[
        "respuesta"
    ]
    assert "Generador 3000" not in resultado["respuesta"]
    assert resultado["estadisticas_disponibles"] is False


def test_conteo_generadores_distingue_stock_cero_de_fila_ausente(
    datos_chat_dbisam,
):
    datos_chat_dbisam["productos"] = [
        {
            "codigo": "G-1",
            "nombre": "Generador portátil",
            "marca": "",
            "stock": 0.0,
        },
        {
            "codigo": "G-2",
            "nombre": "Generador industrial",
            "marca": "",
            "stock": None,
        },
    ]

    resultado = chat_dbisam.responder("¿Cuántos generadores hay?")

    assert "2 referencias distintas de generador" in resultado["respuesta"]
    assert "0 unidades para 1 de ellas" in resultado["respuesta"]
    assert "1 producto del catálogo no tiene fila de existencia" in resultado[
        "respuesta"
    ]


def test_conteo_generadores_sin_coincidencias_no_enumera_productos(
    datos_chat_dbisam,
):
    resultado = chat_dbisam.responder("¿Cuántos generadores tenemos?")

    assert resultado["intencion"] == "cantidad_generadores"
    assert "No encontré productos cuya descripción incluya" in resultado[
        "respuesta"
    ]
    assert "No reconocí esa consulta" not in resultado["respuesta"]


def test_stock_de_categoria_suma_todas_las_referencias_coincidentes(
    datos_chat_dbisam,
):
    datos_chat_dbisam["productos"] = [
        {
            "codigo": "T-1",
            "nombre": "Tornillo cabeza plana",
            "categoria": "Tornillos",
            "marca": "",
            "stock": 6.0,
        },
        {
            "codigo": "T-2",
            "nombre": "Tornillos autoperforantes",
            "categoria": "Tornillos",
            "marca": "",
            "stock": 0.0,
        },
        {
            "codigo": "T-3",
            "nombre": "Tornillo para madera",
            "categoria": "Tornillos",
            "marca": "",
            "stock": None,
        },
        {
            "codigo": "G-1",
            "nombre": "Generador portátil",
            "categoria": "Generadores",
            "marca": "",
            "stock": 100.0,
        },
    ]

    resultado = chat_dbisam.responder("¿Cuánto stock hay de tornillos?")

    assert resultado["intencion"] == "stock_categoria"
    assert "6 unidades para 2 de 3 productos" in resultado["respuesta"]
    assert "1 producto del catálogo no tiene fila de existencia" in resultado[
        "respuesta"
    ]
    assert "Tornillo cabeza plana" not in resultado["respuesta"]
    assert resultado["estadisticas_disponibles"] is False


def test_stock_de_categoria_sin_coincidencias_lo_indica(
    datos_chat_dbisam,
):
    resultado = chat_dbisam.responder("¿Cuánto stock hay de tuercas?")

    assert resultado["intencion"] == "stock_categoria"
    assert "No encontré productos cuya categoría registrada coincida con" in resultado[
        "respuesta"
    ]


def test_no_asume_umbral_para_stock_bajo_generico(datos_chat_dbisam):
    resultado = chat_dbisam.responder("¿Qué productos tienen poco stock?")

    assert "mínimos" in resultado["respuesta"]
    assert resultado["estadisticas_disponibles"] is False


def test_lista_productos_agotados_solo_con_fila_cero(datos_chat_dbisam):
    resultado = chat_dbisam.responder("¿Qué productos están agotados?")

    assert resultado["intencion"] == "stock_agotado"
    assert "1 productos" in resultado["respuesta"] or "1 producto" in resultado[
        "respuesta"
    ]
    assert resultado["exportacion_disponible"] is True


def test_filtra_existencias_cercanas_a_cero_sin_inferir_filas_ausentes(
    datos_chat_dbisam,
):
    resultado = chat_dbisam.responder(
        "¿Qué productos tienen existencia cercana a cero?"
    )

    assert resultado["intencion"] == "productos_stock_cercano_cero"
    assert "2 productos" in resultado["respuesta"]
    assert resultado["exportacion_disponible"] is True


def test_filtro_de_existencia_cercana_a_cero_incluye_negativos(monkeypatch):
    productos = [
        {"codigo": codigo, "nombre": codigo, "stock": stock}
        for codigo, stock in (
            ("NEG-15", -15.0),
            ("NEG-1", -1.0),
            ("CERO", 0.0),
            ("POS-15", 15.0),
            ("NEG-16", -16.0),
            ("POS-16", 16.0),
            ("SIN-FILA", None),
        )
    ]
    monkeypatch.setattr(
        chat_dbisam,
        "_cargar_datos",
        lambda: {"productos": productos},
    )
    deteccion = chat_dbisam.detectar(
        "¿Qué productos tienen existencia cercana a cero?",
        productos,
    )

    assert deteccion is not None
    assert (deteccion.stock_minimo, deteccion.stock_maximo) == (-15.0, 15.0)
    resultado = chat_dbisam.obtener_productos_catalogo_filtrados(deteccion)
    assert [producto["codigo"] for producto in resultado] == [
        "NEG-15",
        "NEG-1",
        "CERO",
        "POS-15",
    ]


def test_lista_categoria_usa_fi_categoria(datos_chat_dbisam):
    resultado = chat_dbisam.responder(
        "Dame los productos de la categoría herramientas"
    )

    assert resultado["intencion"] == "productos_categoria"
    assert "2 productos" in resultado["respuesta"]
    assert resultado["exportacion_disponible"] is True


def test_sugerencias_solo_usen_intents_y_entidades_de_la_copia(
    datos_chat_dbisam,
):
    categorias = chat_dbisam.preguntas_sugeridas()
    sugerencias = [
        pregunta
        for categoria in categorias
        for pregunta in categoria["preguntas"]
    ]

    assert [categoria["nombre"] for categoria in categorias] == [
        "Inventario",
        "Ventas",
        "Por producto",
    ]
    assert [len(categoria["preguntas"]) for categoria in categorias] == [
        6,
        9,
        6,
    ]
    assert len(sugerencias) == 21
    assert "¿Cuánto se vendió el pasado mes?" in sugerencias
    assert "¿Cuánto se vendió los últimos 3 meses?" in sugerencias
    assert (
        "Necesito las ventas de tubos laminados del día 25/11/26"
        in sugerencias
    )
    assert all(
        detectar(pregunta, datos_chat_dbisam["productos"]) is not None
        for pregunta in sugerencias
    )
    assert any("A-1" in pregunta for pregunta in sugerencias)
    for pregunta in sugerencias:
        deteccion = detectar(pregunta, datos_chat_dbisam["productos"])
        assert deteccion is not None
        assert (
            chat_dbisam.permite_estadisticas(deteccion)
            or chat_dbisam.exportacion_disponible(pregunta)
        )


def test_categoria_administrativa_solo_se_agrega_bajo_solicitud(
    datos_chat_dbisam, monkeypatch
):
    monkeypatch.setattr(
        chat_dbisam,
        "_fecha_actual_ventas",
        lambda: date(2026, 12, 5),
    )
    sugerencias = chat_dbisam.preguntas_sugeridas(
        incluir_administrativa=True
    )

    assert sugerencias[-1] == {
        "nombre": "Administrativa",
        "preguntas": [
            "Dame una lista de productos que se vendieron ayer",
            "Dame una lista de productos que se vendieron hoy",
            "Dame una lista de productos que se vendieron esta semana",
            "Dame una lista de productos que se vendieron este mes",
            "Dame una lista de productos que se vendieron el mes pasado",
            "Dame una lista de productos que se vendieron los últimos 3 meses",
            "Dame una lista de productos que se vendieron el año pasado",
        ],
    }
    for pregunta in sugerencias[-1]["preguntas"]:
        assert chat_dbisam.intencion_exportacion_excel(pregunta) is not None
        assert (
            chat_dbisam.obtener_rango_ventas_administrativas(pregunta)
            is not None
        )


def test_respuesta_administrativa_ofrece_excel_para_ayer(
    datos_chat_dbisam, monkeypatch
):
    monkeypatch.setattr(
        chat_dbisam,
        "_fecha_actual_ventas",
        lambda: date(2026, 12, 5),
    )

    resultado = chat_dbisam.responder(
        "Dame una lista de productos que se vendieron ayer"
    )

    assert resultado["intencion"] == (
        chat_dbisam.INTENT_EXPORTACION_ADMIN_VENTAS_AYER
    )
    assert "2026-12-04" in resultado["respuesta"]
    assert "Descargar Excel" in resultado["respuesta"]
    assert resultado["exportacion_disponible"] is True


def test_falla_explicito_si_no_esta_montada_la_copia(monkeypatch, tmp_path):
    monkeypatch.setattr(chat_dbisam, "RUTA_DBISAM", tmp_path / "sin-copia")
    chat_dbisam._cargar_datos.cache_clear()

    with pytest.raises(
        chat_dbisam.FuenteDBISAMNoDisponible,
        match="No está montada la copia DBISAM",
    ):
        chat_dbisam._cargar_datos()

    chat_dbisam._cargar_datos.cache_clear()


def test_falla_si_el_stock_repite_producto(monkeypatch, datos_chat_dbisam):
    catalogo = [
        {
            "FI_CODIGO": codigo,
            "FI_DESCRIPCION": codigo,
            "FI_CATEGORIA": "CAT-1",
            "FI_MARCA": "Marca",
        }
        for codigo in ("A-1", "B-2")
    ]
    categorias = [{"FD_CODIGO": "CAT-1", "FD_DESCRIPCION": "Categoria"}]
    filas = [
        {
            "FT_CODIGOPRODUCTO": "A-1",
            "FT_CODIGODEPOSITO": deposito,
            "FT_EXISTENCIA": 2.0,
        }
        for deposito in ("01", "02")
    ]

    def leer_tabla(ruta, _campos):
        if ruta.name == "Sinventario.dat":
            return catalogo
        if ruta.name == "Scategoria.dat":
            return categorias
        return filas

    monkeypatch.setattr(chat_dbisam, "leer_tabla_dbisam", leer_tabla)
    chat_dbisam._cargar_datos.cache_clear()

    with pytest.raises(
        chat_dbisam.FuenteDBISAMNoDisponible,
        match="claves duplicadas",
    ):
        chat_dbisam._cargar_datos()

    chat_dbisam._cargar_datos.cache_clear()


def test_falla_si_la_copia_tiene_varios_depositos(monkeypatch, datos_chat_dbisam):
    catalogo = [
        {
            "FI_CODIGO": codigo,
            "FI_DESCRIPCION": codigo,
            "FI_CATEGORIA": "CAT-1",
            "FI_MARCA": "Marca",
        }
        for codigo in ("A-1", "B-2")
    ]
    categorias = [{"FD_CODIGO": "CAT-1", "FD_DESCRIPCION": "Categoria"}]
    filas = [
        {
            "FT_CODIGOPRODUCTO": codigo,
            "FT_CODIGODEPOSITO": deposito,
            "FT_EXISTENCIA": 2.0,
        }
        for codigo, deposito in (("A-1", "01"), ("B-2", "02"))
    ]

    def leer_tabla(ruta, _campos):
        if ruta.name == "Sinventario.dat":
            return catalogo
        if ruta.name == "Scategoria.dat":
            return categorias
        return filas

    monkeypatch.setattr(chat_dbisam, "leer_tabla_dbisam", leer_tabla)
    chat_dbisam._cargar_datos.cache_clear()

    with pytest.raises(
        chat_dbisam.FuenteDBISAMNoDisponible,
        match="varios depósitos",
    ):
        chat_dbisam._cargar_datos()

    chat_dbisam._cargar_datos.cache_clear()
