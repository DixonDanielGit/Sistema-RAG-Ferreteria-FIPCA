from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app.services import chat_dbisam, estadisticas_ventas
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


def test_cache_catalogo_se_invalida_cuando_se_publica_otro_snapshot(
    monkeypatch,
):
    cantidad_lecturas = 0

    def leer_datos():
        nonlocal cantidad_lecturas
        cantidad_lecturas += 1
        return {"version": cantidad_lecturas}

    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace

    estado = SimpleNamespace(
        snapshot=SimpleNamespace(
            capturado_en=datetime.now(timezone.utc),
        )
    )
    monkeypatch.setattr(
        chat_dbisam, "obtener_snapshot_actual", lambda: estado.snapshot
    )
    monkeypatch.setattr(chat_dbisam, "_leer_datos", leer_datos)
    chat_dbisam._cargar_datos.cache_clear()

    assert chat_dbisam._cargar_datos() == {"version": 1}
    assert chat_dbisam._cargar_datos() == {"version": 1}

    estado.snapshot = SimpleNamespace(
        capturado_en=estado.snapshot.capturado_en + timedelta(minutes=30)
    )

    assert chat_dbisam._cargar_datos() == {"version": 2}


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


def test_respuesta_de_inventario_muestra_el_corte_de_la_copia(
    datos_chat_dbisam,
):
    datos_chat_dbisam["fecha_archivo_copia"] = datetime(
        2026, 12, 1, 17, 34, tzinfo=ZoneInfo("America/Caracas")
    )
    datos_chat_dbisam["ultima_fecha_venta"] = date(2026, 12, 1)

    resultado = chat_dbisam.responder("¿Cuánto stock queda del A-1?")

    assert "Corte de la copia DBISAM: 2026-12-01 17:34" in resultado["respuesta"]
    assert "última venta vigente 2026-12-01" in resultado["respuesta"]


def test_nota_de_corte_convierte_timestamp_utc_a_hora_de_caracas():
    datos = {
        "fecha_archivo_copia": datetime(
            2026, 12, 29, 14, 41, tzinfo=timezone.utc
        ),
        "descripcion_fecha_corte": "última carga registrada",
        "ultima_fecha_venta": date(2026, 12, 29),
    }

    nota = chat_dbisam._nota_corte_datos(datos)

    assert (
        "Corte de la copia DBISAM: 2026-12-29 10:41 "
        "(última carga registrada)" in nota
    )


def test_nota_de_vigencia_advierte_si_la_copia_supera_24_horas():
    ahora = datetime.now(ZoneInfo("America/Caracas"))
    datos = {
        "fecha_archivo_copia": ahora - timedelta(hours=24, seconds=1),
        "ultima_fecha_venta": ahora.date() - timedelta(days=1),
    }

    nota = chat_dbisam._nota_corte_datos(datos)

    assert "Corte de la copia DBISAM:" in nota
    assert "Advertencia: la copia tiene 25 horas" in nota


def test_cero_posterior_al_corte_no_se_presenta_como_operacion_en_vivo():
    ahora = datetime.now(ZoneInfo("America/Caracas"))
    datos = {
        "fecha_archivo_copia": ahora - timedelta(hours=1),
        "ultima_fecha_venta": ahora.date(),
    }

    nota = chat_dbisam._nota_corte_datos(
        datos,
        hasta=ahora.date() + timedelta(days=1),
        ventas_validas=0,
    )

    assert "no confirma que no hubo actividad en la operación en vivo" in nota


def test_seguimiento_de_precio_no_elige_un_producto_arbitrario(monkeypatch):
    productos = [
        {
            "codigo": "C-1",
            "nombre": "Cemento gris saco",
            "categoria": "Construcción",
            "marca": "",
            "stock": 2.0,
            "precio_usd": 9.5,
            "iva_porcentaje": 16.0,
        },
        {
            "codigo": "C-2",
            "nombre": "Cemento blanco saco",
            "categoria": "Construcción",
            "marca": "",
            "stock": 3.0,
            "precio_usd": 12.0,
            "iva_porcentaje": 16.0,
        },
    ]
    monkeypatch.setattr(
        chat_dbisam,
        "_cargar_datos",
        lambda: {
            "productos": productos,
            "resumen": {},
            "tasa_paralelo": None,
            "fecha_archivo_copia": None,
            "ultima_fecha_venta": None,
        },
    )

    resultado = chat_dbisam.responder(
        "¿Y el precio?",
        historial=[
            {"rol": "usuario", "contenido": "Quiero saber sobre cemento"}
        ],
    )

    assert resultado["intencion"] == "precio_producto"
    assert "Encontré 2 productos coincidentes" in resultado["respuesta"]
    assert "Cemento gris saco (C-1)" in resultado["respuesta"]
    assert "Cemento blanco saco (C-2)" in resultado["respuesta"]


def test_precio_no_se_presenta_como_cero_si_falta_la_lista_p01(monkeypatch):
    producto = {
        "codigo": "C-1",
        "nombre": "Cemento gris saco",
        "categoria": "Construcción",
        "marca": "",
        "stock": 2.0,
    }
    monkeypatch.setattr(
        chat_dbisam,
        "_cargar_datos",
        lambda: {
            "productos": [producto],
            "resumen": {},
            "precios_disponibles": False,
            "fecha_archivo_copia": None,
            "ultima_fecha_venta": None,
        },
    )

    resultado = chat_dbisam.responder("¿Cuánto cuesta el cemento gris?")

    assert "no puedo confirmar ni estimar un precio" in resultado["respuesta"]


def test_proveedor_no_se_infiere_si_falta_la_relacion_dbisam(monkeypatch):
    producto = {
        "codigo": "C-1",
        "nombre": "Cemento gris saco",
        "categoria": "Construcción",
        "marca": "",
        "stock": 2.0,
    }
    monkeypatch.setattr(
        chat_dbisam,
        "_cargar_datos",
        lambda: {
            "productos": [producto],
            "resumen": {},
            "proveedores": {},
            "proveedores_por_producto": {},
            "proveedores_disponibles": False,
            "fecha_archivo_copia": None,
            "ultima_fecha_venta": None,
        },
    )

    resultado = chat_dbisam.responder("¿Quién es el proveedor de C-1?")

    assert "No se pudo verificar el proveedor del producto" in resultado[
        "respuesta"
    ]


def test_ranking_de_precios_compara_moneda_comun(monkeypatch):
    productos = [
        {
            "codigo": "USD-1",
            "nombre": "Producto cien USD",
            "precio_usd": 100.0,
            "precio_bs": None,
            "stock": None,
        },
        {
            "codigo": "BS-1",
            "nombre": "Producto mil quinientos Bs",
            "precio_usd": None,
            "precio_bs": 1500.0,
            "stock": None,
        },
    ]
    monkeypatch.setattr(
        chat_dbisam,
        "_cargar_datos",
        lambda: {
            "productos": productos,
            "resumen": {},
            "precios_disponibles": True,
            "tasa_paralelo": 50.0,
            "fecha_archivo_copia": None,
            "ultima_fecha_venta": None,
        },
    )

    resultado = chat_dbisam.responder("¿Cuál es el producto más caro?")

    assert "comparación en USD" in resultado["respuesta"]
    assert resultado["exportacion_disponible"] is True
    assert "descargar este resultado en Excel" in resultado["respuesta"]
    assert resultado["respuesta"].index("Producto cien USD") < resultado[
        "respuesta"
    ].index("Producto mil quinientos Bs")
    assert "USD 30,00" in resultado["respuesta"]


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
        "Compras",
        "Por producto",
    ]
    assert [len(categoria["preguntas"]) for categoria in categorias] == [
        9,
        15,
        14,
        8,
    ]
    assert len(sugerencias) == 46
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


def test_consulta_no_reconocida_sugiere_preguntas_cercanas(
    monkeypatch, datos_chat_dbisam
):
    monkeypatch.setattr(chat_dbisam, "detectar", lambda *_args: None)

    resultado = chat_dbisam.responder("¿Qué me dice el catálogo?")

    assert resultado["intencion"] == "no_reconocida"
    assert "Quizás estas preguntas se acercan a lo que buscas:" in (
        resultado["respuesta"]
    )
    assert "¿Cuántos artículos hay en el catálogo?" in resultado["respuesta"]


def test_preguntas_cercanas_respetan_modo_administrativo(datos_chat_dbisam):
    sugerencias = chat_dbisam._preguntas_cercanas(
        "Quiero lista de productos vendidos ayer",
        incluir_administrativa=True,
    )

    assert "Dame una lista de productos que se vendieron ayer" in sugerencias
    assert len(sugerencias) <= 3
    assert all(
        pregunta.startswith("Dame una lista") for pregunta in sugerencias
    )
    assert (
        "Dame una lista de productos que se vendieron entre ayer y hoy"
        in chat_dbisam._preguntas_cercanas(
            "Dame una lista de productos que se vendieron entre ayer y hoy",
            incluir_administrativa=True,
        )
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
            "Dame una lista de productos que se vendieron entre ayer y hoy",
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
    monkeypatch.setattr(
        estadisticas_ventas,
        "obtener_ventas_detalladas_periodo",
        lambda *_args: [
            {
                "codigo": "A-1",
                "nombre": "Martillo",
                "cantidad_vendida": 1.0,
            }
        ],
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
        match="captura validada",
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
