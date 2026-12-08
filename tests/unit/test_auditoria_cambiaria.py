import json
from decimal import Decimal

import pytest

from app.services import auditoria_cambiaria


def test_parsea_una_operacion_en_bolivares_y_formato_espanol():
    operacion = auditoria_cambiaria.parsear_operacion(
        "Venta en Bs; Monto del Sistema USD: 1.234,56; "
        "descuento comercial: 5 %"
    )

    assert operacion is not None
    assert operacion.tipo_pago == "bs"
    assert operacion.monto_usd == Decimal("1234.56")
    assert operacion.descuento_comercial_porcentaje == Decimal("5")


def test_pago_usd_mide_variacion_real_de_la_conversion_a_usdt():
    operacion = auditoria_cambiaria.parsear_operacion(
        "Venta en efectivo USD; Monto Sistema USD: 100; "
        "USDT netos recibidos: 98"
    )

    assert operacion is not None
    resultado = auditoria_cambiaria.calcular(
        operacion,
        tasa_paralelo=None,
        tasa_bcv=Decimal("880"),
    )

    assert resultado.valor_real_recibido == Decimal("98")
    assert resultado.variacion_conversion_porcentaje == Decimal("-2")
    assert resultado.tasa_bcv == Decimal("880")
    assert resultado.total_bs_factura == Decimal("88000")
    assert resultado.total_bs is None
    assert resultado.tasa_paralelo is None
    assert resultado.descuento_total_porcentaje == Decimal("2")
    assert resultado.veredicto == "✅ DATO BUENO (Rentable)"


def test_pago_usd_puede_reflejar_ganancia_de_conversion():
    operacion = auditoria_cambiaria.parsear_operacion(
        "Venta en efectivo USD; Monto Sistema USD: 100; "
        "USDT netos recibidos: 102"
    )

    assert operacion is not None
    resultado = auditoria_cambiaria.calcular(
        operacion,
        tasa_paralelo=None,
        tasa_bcv=Decimal("880"),
    )

    assert resultado.variacion_conversion_porcentaje == Decimal("2")
    assert resultado.descuento_total_porcentaje == Decimal("-2")


def test_usa_bolivares_exactos_si_el_usuario_los_indica():
    operacion = auditoria_cambiaria.parsear_operacion(
        "Venta en Bs; Monto Sistema USD: 100; Total Bs: 90.000"
    )

    assert operacion is not None
    assert operacion.bolivares_cobrados == Decimal("90000")
    resultado = auditoria_cambiaria.calcular(
        operacion,
        tasa_paralelo=Decimal("1100"),
        tasa_bcv=Decimal("1000"),
    )
    assert resultado.total_bs == Decimal("90000")
    assert resultado.valor_real_recibido == Decimal("90000") / Decimal("1100")


def test_umbral_incluye_20_por_ciento_y_alerta_sobre_ese_limite():
    operacion = auditoria_cambiaria.Operacion(
        tipo_pago="bs",
        monto_usd=Decimal("100"),
        descuento_comercial_porcentaje=Decimal("0"),
    )
    al_limite = auditoria_cambiaria.calcular(
        operacion,
        tasa_paralelo=Decimal("1100"),
        tasa_bcv=Decimal("880"),
    )
    sobre_limite = auditoria_cambiaria.calcular(
        auditoria_cambiaria.Operacion(
            tipo_pago="bs",
            monto_usd=Decimal("100"),
            descuento_comercial_porcentaje=Decimal("0.01"),
        ),
        tasa_paralelo=Decimal("1100"),
        tasa_bcv=Decimal("880"),
    )

    assert al_limite.descuento_total_porcentaje == Decimal("20")
    assert al_limite.veredicto == "✅ DATO BUENO (Rentable)"
    assert sobre_limite.descuento_total_porcentaje == Decimal("20.01")
    assert sobre_limite.veredicto.startswith("🚨 DATO MALO")


@pytest.mark.parametrize(
    "pregunta",
    [
        "Monto Sistema USD: 100",
        "Venta en Bs; Monto Sistema USD: 0",
        "Venta en Bs; Monto Sistema USD: 100; descuento comercial: -1%",
        "Venta en Bs; Monto Sistema USD: 100; descuento comercial: 5",
        "Venta en Bs y venta en efectivo USD; Monto Sistema USD: 100",
        "Venta en Bs; Monto Sistema USD: 1,234",
        "Venta en efectivo USD; Monto Sistema USD: 100",
    ],
)
def test_rechaza_operacion_incompleta_o_invalida(pregunta):
    with pytest.raises(auditoria_cambiaria.ConsultaCambiariaInvalida):
        auditoria_cambiaria.parsear_operacion(pregunta)


def test_ignora_consulta_que_no_es_una_operacion():
    assert (
        auditoria_cambiaria.parsear_operacion(
            "¿Cuánto se vendió en bolívares durante noviembre?"
        )
        is None
    )


def test_lee_factor_unico_de_dolares_desde_smoneda(monkeypatch, tmp_path):
    llamada = {}

    def leer(ruta, campos):
        llamada["ruta"] = ruta
        llamada["campos"] = campos
        return [
            {"FM_DESCRIPCION": "Bolívares", "FM_FACTOR": 1.0},
            {"FM_DESCRIPCION": "Dólares", "FM_FACTOR": 1100.0},
        ]

    monkeypatch.setattr(auditoria_cambiaria, "leer_tabla_dbisam", leer)

    assert auditoria_cambiaria.obtener_tasa_paralelo(tmp_path) == Decimal(
        "1100.0"
    )
    assert llamada["ruta"] == tmp_path / "Smoneda.dat"
    assert llamada["campos"] == ("FM_DESCRIPCION", "FM_FACTOR")


def test_falla_si_hay_mas_de_una_moneda_dolares(monkeypatch, tmp_path):
    monkeypatch.setattr(
        auditoria_cambiaria,
        "leer_tabla_dbisam",
        lambda *_args: [
            {"FM_DESCRIPCION": "Dólares", "FM_FACTOR": 1100.0},
            {"FM_DESCRIPCION": "Dolares", "FM_FACTOR": 1200.0},
        ],
    )

    with pytest.raises(
        auditoria_cambiaria.TasaCambioNoDisponible,
        match="única moneda Dólares",
    ):
        auditoria_cambiaria.obtener_tasa_paralelo(tmp_path)


def test_consulta_promedio_oficial_usd_de_dolarapi(monkeypatch):
    class Respuesta:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self, _max_bytes):
            return json.dumps(
                {"moneda": "USD", "fuente": "oficial", "promedio": 987.65}
            ).encode("utf-8")

    def abrir(solicitud, *, timeout):
        assert solicitud.full_url == auditoria_cambiaria.URL_TASA_BCV
        assert timeout == auditoria_cambiaria.TIMEOUT_API_SEGUNDOS
        return Respuesta()

    monkeypatch.setattr(auditoria_cambiaria, "urlopen", abrir)

    assert auditoria_cambiaria.obtener_tasa_bcv() == Decimal("987.65")


def test_rechaza_respuesta_no_oficial_de_dolarapi(monkeypatch):
    class Respuesta:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self, _max_bytes):
            return json.dumps(
                {"moneda": "USD", "fuente": "paralelo", "promedio": 987.65}
            ).encode("utf-8")

    monkeypatch.setattr(
        auditoria_cambiaria,
        "urlopen",
        lambda *_args, **_kwargs: Respuesta(),
    )

    with pytest.raises(
        auditoria_cambiaria.TasaCambioNoDisponible,
        match="tasa oficial USD",
    ):
        auditoria_cambiaria.obtener_tasa_bcv()


@pytest.mark.parametrize(
    "pregunta, mensaje",
    [
        (
            "Venta en Bs; Monto Sistema USD: 100; "
            "Monto Sistema USD: 200",
            "un solo monto",
        ),
        (
            "Venta en Bs; Monto Sistema USD: 100; "
            "descuento comercial: 5 %; descuento comercial: 6 %",
            "un solo descuento",
        ),
    ],
)
def test_rechaza_datos_repetidos_o_ambiguos(pregunta, mensaje):
    with pytest.raises(auditoria_cambiaria.ConsultaCambiariaInvalida, match=mensaje):
        auditoria_cambiaria.parsear_operacion(pregunta)


def test_falla_si_no_existe_la_moneda_dolares(monkeypatch, tmp_path):
    monkeypatch.setattr(
        auditoria_cambiaria,
        "leer_tabla_dbisam",
        lambda *_args: [{"FM_DESCRIPCION": "Bolívares", "FM_FACTOR": 1.0}],
    )

    with pytest.raises(
        auditoria_cambiaria.TasaCambioNoDisponible,
        match="única moneda Dólares",
    ):
        auditoria_cambiaria.obtener_tasa_paralelo(tmp_path)


def test_falla_si_el_factor_paralelo_no_es_numerico(monkeypatch, tmp_path):
    monkeypatch.setattr(
        auditoria_cambiaria,
        "leer_tabla_dbisam",
        lambda *_args: [{"FM_DESCRIPCION": "Dólares", "FM_FACTOR": "1100"}],
    )

    with pytest.raises(
        auditoria_cambiaria.TasaCambioNoDisponible,
        match="no es numérica",
    ):
        auditoria_cambiaria.obtener_tasa_paralelo(tmp_path)


def test_rechaza_promedio_bcv_no_positivo(monkeypatch):
    class Respuesta:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self, _max_bytes):
            return json.dumps(
                {"moneda": "USD", "fuente": "oficial", "promedio": 0}
            ).encode("utf-8")

    monkeypatch.setattr(
        auditoria_cambiaria,
        "urlopen",
        lambda *_args, **_kwargs: Respuesta(),
    )

    with pytest.raises(
        auditoria_cambiaria.TasaCambioNoDisponible,
        match="mayor que cero",
    ):
        auditoria_cambiaria.obtener_tasa_bcv()


def test_respuesta_incluye_resumen_y_fila_tabulada():
    operacion = auditoria_cambiaria.Operacion(
        tipo_pago="bs",
        monto_usd=Decimal("100"),
        descuento_comercial_porcentaje=Decimal("5"),
    )
    resultado = auditoria_cambiaria.calcular(
        operacion,
        tasa_paralelo=Decimal("1100"),
        tasa_bcv=Decimal("880"),
    )

    respuesta = auditoria_cambiaria.formatear_respuesta(resultado)
    fila = respuesta.rsplit("\n", 1)[1]

    assert respuesta.startswith("Generé el Excel")
    assert "Factura emitida a BCV: 88.000,00 Bs" in respuesta
    assert "Pérdida cambiaria Bs→USD: **-20,00 %**" in respuesta
    assert "**25,00 %**" in respuesta
    assert len(fila.split("\t")) == len(
        auditoria_cambiaria.COLUMNAS_AUDITORIA
    )
    assert fila.split("\t")[8] == "5,00"


def test_respuesta_usd_muestra_no_aplica_y_variacion_de_conversion():
    operacion = auditoria_cambiaria.Operacion(
        tipo_pago="usd",
        monto_usd=Decimal("100"),
        descuento_comercial_porcentaje=Decimal("0"),
        usdt_neto_recibido=Decimal("97.5"),
    )
    resultado = auditoria_cambiaria.calcular(
        operacion,
        tasa_paralelo=None,
        tasa_bcv=Decimal("880"),
    )

    respuesta = auditoria_cambiaria.formatear_respuesta(resultado)
    fila = respuesta.rsplit("\n", 1)[1].split("\t")

    assert "Forma de pago: Efectivo USD" in respuesta
    assert "Pérdida de conversión USD→USDT: **-2,50 %**" in respuesta
    assert "USDT netos recibidos: 97,50 USDT netos" in respuesta
    assert fila[3] == "Efectivo USD"
    assert fila[4] == "No aplica"
    assert fila[5] == "No aplica"
    assert fila[6] == "97,50"
    assert fila[7] == "-2,50"
