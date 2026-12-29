"""Pruebas de las tasas que muestra el módulo de estadísticas de ventas.

La tasa BCV llega de una API externa con caché de 15 minutos y la tasa
interna se lee de la base de datos. Mientras no haya datos, el módulo debe
informar la falta sin interrumpir la consulta de estadísticas.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.services import auditoria_cambiaria, tasas_cambio


@pytest.fixture
def cache_limpio(monkeypatch):
    """Reinicia la caché de la tasa BCV entre pruebas."""
    monkeypatch.setattr(
        tasas_cambio,
        "_cache_bcv_historico",
        {
            "tabla": None,
            "momento": None,
            "intento": None,
            "motivo": None,
        },
    )
    monkeypatch.setattr(
        tasas_cambio,
        "_cache_bcv",
        {
            "valor": None,
            "momento": None,
            "fecha": None,
            "intento": None,
            "motivo": None,
        },
    )


def _expirar_cache() -> None:
    """Avanza la caché para que corresponda reintentar la consulta."""
    cache = tasas_cambio._cache_bcv
    if cache["momento"] is not None:
        cache["momento"] -= tasas_cambio.TTL_BCV_SEGUNDOS + 1
    if cache["intento"] is not None:
        cache["intento"] -= (
            tasas_cambio.INTERVALO_REINTENTO_SEGUNDOS + 1
        )


# ---------------------------------------------------------------------
# Tasa BCV (API externa con caché)
# ---------------------------------------------------------------------

def test_tasa_bcv_se_consulta_una_vez_durante_la_vigencia(
    cache_limpio, monkeypatch
):
    llamadas = []
    monkeypatch.setattr(
        auditoria_cambiaria,
        "obtener_tasa_bcv",
        lambda: llamadas.append(1) or Decimal("52.3416"),
    )

    primera = tasas_cambio.obtener_tasas()["bcv"]
    segunda = tasas_cambio.obtener_tasas()["bcv"]

    assert llamadas == [1]
    assert primera["valor"] == pytest.approx(52.3416)
    assert primera["fuente"] == tasas_cambio.FUENTE_BCV
    assert primera["actualizada"] is not None
    assert primera["motivo"] is None
    assert segunda == primera


def test_tasa_bcv_vuelve_a_consultar_cuando_pasa_la_vigencia(
    cache_limpio, monkeypatch
):
    valores = iter([Decimal("100"), Decimal("200")])
    monkeypatch.setattr(
        auditoria_cambiaria,
        "obtener_tasa_bcv",
        lambda: next(valores),
    )

    primera = tasas_cambio.obtener_tasas()["bcv"]
    _expirar_cache()
    segunda = tasas_cambio.obtener_tasas()["bcv"]

    assert primera["valor"] == pytest.approx(100.0)
    assert segunda["valor"] == pytest.approx(200.0)


def test_tasa_bcv_usa_el_ultimo_valor_si_la_api_falla(
    cache_limpio, monkeypatch
):
    monkeypatch.setattr(
        auditoria_cambiaria,
        "obtener_tasa_bcv",
        lambda: Decimal("52.3416"),
    )
    original = tasas_cambio.obtener_tasas()["bcv"]

    def fallar():
        raise auditoria_cambiaria.TasaCambioNoDisponible(
            "No se pudo consultar la tasa BCV en DolarAPI."
        )

    monkeypatch.setattr(auditoria_cambiaria, "obtener_tasa_bcv", fallar)
    _expirar_cache()
    reintento = tasas_cambio.obtener_tasas()["bcv"]

    assert original["valor"] == pytest.approx(52.3416)
    assert reintento["valor"] == pytest.approx(52.3416)
    assert reintento["actualizada"] == original["actualizada"]
    assert "último valor" in reintento["motivo"]


def test_tasa_bcv_informa_la_falta_cuando_no_hay_valor_previo(
    cache_limpio, monkeypatch
):
    def fallar():
        raise auditoria_cambiaria.TasaCambioNoDisponible(
            "No se pudo consultar la tasa BCV en DolarAPI."
        )

    monkeypatch.setattr(auditoria_cambiaria, "obtener_tasa_bcv", fallar)

    registro = tasas_cambio.obtener_tasas()["bcv"]

    assert registro["valor"] is None
    assert registro["actualizada"] is None
    assert registro["motivo"] == (
        "No se pudo consultar la tasa BCV en DolarAPI."
    )


def test_tasa_bcv_no_reintenta_de_inmediato_tras_un_fallo(
    cache_limpio, monkeypatch
):
    llamadas = []

    def fallar():
        llamadas.append(1)
        raise auditoria_cambiaria.TasaCambioNoDisponible("Sin conexión.")

    monkeypatch.setattr(auditoria_cambiaria, "obtener_tasa_bcv", fallar)

    primera = tasas_cambio.obtener_tasas()["bcv"]
    segunda = tasas_cambio.obtener_tasas()["bcv"]

    assert llamadas == [1]
    assert primera["motivo"] == "Sin conexión."
    assert segunda["motivo"] == "Sin conexión."


# ---------------------------------------------------------------------
# Tasa interna (base de datos)
# ---------------------------------------------------------------------

def test_tasa_interna_se_lee_de_la_base_de_datos(monkeypatch):
    monkeypatch.setattr(
        auditoria_cambiaria,
        "obtener_tasa_paralelo",
        lambda _ruta: Decimal("61.5"),
    )

    registro = tasas_cambio.obtener_tasas()["interna"]

    assert registro["valor"] == pytest.approx(61.5)
    assert registro["fuente"] == tasas_cambio.FUENTE_INTERNA
    assert registro["motivo"] is None


def test_tasa_interna_sin_datos_no_interrumpe_las_estadisticas(monkeypatch):
    def sin_datos(_ruta):
        raise auditoria_cambiaria.TasaCambioNoDisponible(
            "No se encontró una única moneda Dólares para leer la tasa Paralelo."
        )

    monkeypatch.setattr(
        auditoria_cambiaria, "obtener_tasa_paralelo", sin_datos
    )

    registro = tasas_cambio.obtener_tasas()["interna"]

    assert registro["valor"] is None
    assert registro["fuente"] == tasas_cambio.FUENTE_INTERNA
    assert registro["motivo"] == (
        "Sin datos de tasa interna en la base de datos."
    )


def test_obtener_tasas_devuelve_ambas_fuentes(monkeypatch):
    monkeypatch.setattr(
        auditoria_cambiaria,
        "obtener_tasa_bcv",
        lambda: Decimal("52.3416"),
    )
    monkeypatch.setattr(
        auditoria_cambiaria,
        "obtener_tasa_paralelo",
        lambda _ruta: Decimal("61.5"),
    )

    tasas = tasas_cambio.obtener_tasas()

    assert set(tasas) == {"bcv", "interna"}
    assert all(
        set(registro) == {"valor", "fuente", "actualizada", "motivo"}
        for registro in tasas.values()
    )


def test_describir_tasa_incluye_fuente_y_fecha():
    registro = {
        "valor": 52.5,
        "fuente": "DolarAPI (oficial BCV)",
        "actualizada": "2026-12-17T10:35:00-04:00",
        "motivo": None,
    }

    assert tasas_cambio.describir(registro) == (
        "DolarAPI (oficial BCV) · actualizada el 17/12/2026 10:35"
    )


def test_describir_tasa_sin_valor_devuelve_el_motivo():
    registro = {
        "valor": None,
        "fuente": "Base de datos (dbisam_tasa)",
        "actualizada": None,
        "motivo": "Sin datos de tasa interna en la base de datos.",
    }

    assert tasas_cambio.describir(registro) == (
        "Sin datos de tasa interna en la base de datos."
    )


# ---------------------------------------------------------------------
# Total neto convertido con cada tasa
# ---------------------------------------------------------------------

def test_totales_en_usd_dividen_el_total_por_cada_tasa():
    tasas = {
        "bcv": {"valor": 50.0},
        "interna": {"valor": 25.0},
    }

    totales = tasas_cambio.totales_en_usd(1000.0, tasas)

    assert totales["bcv"] == pytest.approx(20.0)
    assert totales["interna"] == pytest.approx(40.0)


def test_totales_en_usd_se_redondean_a_dos_decimales():
    tasas = {
        "bcv": {"valor": 52.5},
        "interna": {"valor": None},
    }

    totales = tasas_cambio.totales_en_usd(125.0, tasas)

    assert totales["bcv"] == 2.38
    assert totales["interna"] is None


def test_totales_en_usd_sin_tasa_interna_no_inventan_el_total():
    tasas = {
        "bcv": {"valor": 939.9151},
        "interna": {
            "valor": None,
            "motivo": "Sin datos de tasa interna en la base de datos.",
        },
    }

    totales = tasas_cambio.totales_en_usd(300.0, tasas)

    assert totales["bcv"] == pytest.approx(0.32)
    assert totales["interna"] is None


def test_totales_en_usd_rechazan_tasas_no_utilizables():
    tasas_invalidas = [
        {"valor": 0},
        {"valor": -5.0},
        {"valor": None},
        None,
    ]

    for tasa in tasas_invalidas:
        totales = tasas_cambio.totales_en_usd(
            100.0, {"bcv": tasa, "interna": tasa}
        )
        assert totales == {"bcv": None, "interna": None}


def test_promedios_en_usd_dividen_el_promedio_por_cada_tasa():
    tasas = {
        "bcv": {"valor": 50.0},
        "interna": {"valor": 25.0},
    }

    promedios = tasas_cambio.promedios_en_usd(150.0, tasas)

    assert promedios["bcv"] == pytest.approx(3.0)
    assert promedios["interna"] == pytest.approx(6.0)


def test_promedios_en_usd_sin_tasa_interna_no_inventan_el_promedio():
    tasas = {
        "bcv": {"valor": 939.9151},
        "interna": {"valor": None},
    }

    promedios = tasas_cambio.promedios_en_usd(300.0, tasas)

    assert promedios["bcv"] == pytest.approx(0.32)
    assert promedios["interna"] is None


def test_conversion_bcv_suma_montos_diarios_convertidos_con_su_tasa(monkeypatch):
    tasas_por_fecha = {
        date(2026, 4, 4): {"valor": 50.0},
        date(2026, 4, 5): {"valor": 100.0},
    }
    monkeypatch.setattr(
        tasas_cambio,
        "_tasa_bcv_aplicable",
        lambda fecha: tasas_por_fecha[fecha],
    )

    total, promedio, faltantes = tasas_cambio.convertir_totales_diarios_a_usd_bcv(
        [
            {"fecha": date(2026, 4, 4), "total_neto": 100.0},
            {"fecha": date(2026, 4, 5), "total_neto": 200.0},
        ],
        ventas_validas=2,
    )

    assert total == 4.0
    assert promedio == 2.0
    assert faltantes == []


def test_conversion_bcv_incompleta_no_entrega_total_parcial(monkeypatch):
    fecha = date(2026, 4, 4)
    monkeypatch.setattr(
        tasas_cambio,
        "_tasa_bcv_aplicable",
        lambda _fecha: {"valor": None},
    )

    total, promedio, faltantes = tasas_cambio.convertir_totales_diarios_a_usd_bcv(
        [{"fecha": fecha, "total_neto": 100.0}],
        ventas_validas=1,
    )

    assert total is None
    assert promedio is None
    assert faltantes == [fecha]


def test_obtener_tasas_usa_tasa_bcv_de_fecha_hasta(monkeypatch, cache_limpio):
    from datetime import date

    monkeypatch.setattr(
        auditoria_cambiaria,
        "obtener_tasa_bcv_historico",
        lambda: [
            (date(2026, 1, 30), Decimal("58.1200")),
            (date(2026, 12, 11), Decimal("939.3233")),
            (date(2026, 12, 16), Decimal("939.7554")),
            (date(2026, 12, 18), Decimal("940.7704")),
        ],
    )
    monkeypatch.setattr(
        auditoria_cambiaria,
        "obtener_tasa_bcv",
        lambda: Decimal("940.7704"),
    )
    monkeypatch.setattr(
        auditoria_cambiaria,
        "obtener_tasa_paralelo",
        lambda *_a, **_kw: Decimal("1100.0"),
    )

    # Un solo día pasado: usa la tasa exacta de ese día.
    un_dia = tasas_cambio.obtener_tasas(
        desde=date(2026, 12, 16),
        hasta=date(2026, 12, 16),
    )["bcv"]
    assert un_dia["valor"] == pytest.approx(939.7554)
    assert un_dia["actualizada"] == "2026-12-16"

    # Rango pasado (ej. 4 al 31 de enero): usa la tasa de hasta (31, o 30 si 31 fue fin de semana).
    rango_enero = tasas_cambio.obtener_tasas(
        desde=date(2026, 1, 4),
        hasta=date(2026, 1, 31),
    )["bcv"]
    assert rango_enero["valor"] == pytest.approx(58.1200)
    assert rango_enero["actualizada"] == "2026-01-30"

    # Rango hasta hoy: usa la última tasa BCV disponible.
    hoy = date.today()
    hasta_hoy = tasas_cambio.obtener_tasas(
        desde=date(2026, 12, 1),
        hasta=hoy,
    )["bcv"]
    assert hasta_hoy["valor"] == pytest.approx(940.7704)
