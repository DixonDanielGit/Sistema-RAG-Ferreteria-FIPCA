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
    assert por_codigo["B-2"]["stock"] is None
    assert por_codigo["C-3"]["stock"] == 0.0


def test_consulta_producto_sin_fila_no_infiere_stock_cero(datos_chat_dbisam):
    resultado = chat_dbisam.responder("¿Cuánto stock queda del B-2?")

    assert resultado["intencion"] == "stock_producto"
    assert "no confirma que tenga cero unidades" in resultado["respuesta"]
    assert resultado["estadisticas_disponibles"] is False


def test_consulta_de_stock_total_explica_cobertura(datos_chat_dbisam):
    resultado = chat_dbisam.responder("¿Cuánto stock total está registrado?")

    assert resultado["intencion"] == "stock_total"
    assert "7 unidades" in resultado["respuesta"]
    assert "1 producto del catálogo no tiene fila" in resultado["respuesta"]
    assert resultado["estadisticas_disponibles"] is True


@pytest.mark.parametrize(
    "pregunta,frase",
    [
        ("¿Qué productos tienen poco stock?", "mínimos"),
        ("¿Cuánto se vendió hoy?", "ventas"),
        ("¿Qué productos están agotados?", "agotados"),
    ],
)
def test_no_responde_intents_no_validados(
    datos_chat_dbisam, pregunta, frase
):
    resultado = chat_dbisam.responder(pregunta)

    assert frase in resultado["respuesta"]
    assert resultado["estadisticas_disponibles"] is False


def test_sugerencias_solo_usen_intents_y_entidades_de_la_copia(
    datos_chat_dbisam,
):
    sugerencias = chat_dbisam.preguntas_sugeridas()

    assert len(sugerencias) >= 5
    assert all(
        detectar(pregunta, datos_chat_dbisam["productos"]) is not None
        for pregunta in sugerencias
    )
    assert any("A-1" in pregunta for pregunta in sugerencias)
    assert any("FuerzaPro" in pregunta for pregunta in sugerencias)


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
            "FI_MARCA": "Marca",
        }
        for codigo in ("A-1", "B-2")
    ]
    filas = [
        {
            "FT_CODIGOPRODUCTO": "A-1",
            "FT_CODIGODEPOSITO": deposito,
            "FT_EXISTENCIA": 2.0,
        }
        for deposito in ("01", "02")
    ]

    def leer_tabla(ruta, _campos):
        return catalogo if ruta.name == "Sinventario.dat" else filas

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
            "FI_MARCA": "Marca",
        }
        for codigo in ("A-1", "B-2")
    ]
    filas = [
        {
            "FT_CODIGOPRODUCTO": codigo,
            "FT_CODIGODEPOSITO": deposito,
            "FT_EXISTENCIA": 2.0,
        }
        for codigo, deposito in (("A-1", "01"), ("B-2", "02"))
    ]

    def leer_tabla(ruta, _campos):
        return catalogo if ruta.name == "Sinventario.dat" else filas

    monkeypatch.setattr(chat_dbisam, "leer_tabla_dbisam", leer_tabla)
    chat_dbisam._cargar_datos.cache_clear()

    with pytest.raises(
        chat_dbisam.FuenteDBISAMNoDisponible,
        match="varios depósitos",
    ):
        chat_dbisam._cargar_datos()

    chat_dbisam._cargar_datos.cache_clear()
