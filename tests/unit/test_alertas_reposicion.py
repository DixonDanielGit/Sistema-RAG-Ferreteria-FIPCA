from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from app.schemas.alertas_reposicion_schema import ConfiguracionAlertasReposicion
from app.services import alertas_reposicion
from app.services.chat_dbisam import FuenteDBISAMNoDisponible


@pytest.mark.parametrize(
    ("periodo", "hoy", "esperado"),
    [
        ("diario", date(2026, 12, 3), (date(2026, 12, 2), date(2026, 12, 2))),
        (
            "semanal",
            date(2026, 12, 3),
            (date(2026, 11, 23), date(2026, 11, 29)),
        ),
        (
            "mensual",
            date(2026, 12, 3),
            (date(2026, 11, 1), date(2026, 11, 30)),
        ),
        (
            "anual",
            date(2026, 12, 3),
            (date(2025, 1, 1), date(2025, 12, 31)),
        ),
        (
            "mensual",
            date(2024, 3, 10),
            (date(2024, 2, 1), date(2024, 2, 29)),
        ),
    ],
)
def test_rango_periodo_usa_el_ultimo_periodo_completo(periodo, hoy, esperado):
    assert alertas_reposicion.rango_periodo(periodo, hoy) == esperado


def test_rango_periodo_rechaza_unidad_desconocida():
    with pytest.raises(ValueError, match="no es válido"):
        alertas_reposicion.rango_periodo("trimestral", date(2026, 12, 3))


@pytest.mark.parametrize(
    ("frecuencia", "ahora", "esperado"),
    [
        (
            "diaria_1",
            datetime(2026, 12, 3, 9, 5, tzinfo=ZoneInfo("America/Caracas")),
            "diaria_1:2026-12-03:09:00",
        ),
        (
            "diaria_2",
            datetime(2026, 12, 3, 15, 7, tzinfo=ZoneInfo("America/Caracas")),
            "diaria_2:2026-12-03:15:00",
        ),
        (
            "diaria_3",
            datetime(2026, 12, 3, 17, 10, tzinfo=ZoneInfo("America/Caracas")),
            "diaria_3:2026-12-03:17:00",
        ),
        (
            "diaria_1",
            datetime(2026, 12, 3, 8, 59, tzinfo=ZoneInfo("America/Caracas")),
            None,
        ),
        (
            "semanal",
            datetime(2026, 12, 7, 9, 4, tzinfo=ZoneInfo("America/Caracas")),
            "semanal:2026-12-07:09:00",
        ),
        (
            "semanal",
            datetime(2026, 12, 8, 10, 0, tzinfo=ZoneInfo("America/Caracas")),
            "semanal:2026-12-07:09:00",
        ),
        (
            "mensual",
            datetime(2026, 12, 1, 9, 6, tzinfo=ZoneInfo("America/Caracas")),
            "mensual:2026-12-01:09:00",
        ),
        (
            "mensual",
            datetime(2026, 12, 2, 10, 0, tzinfo=ZoneInfo("America/Caracas")),
            "mensual:2026-12-01:09:00",
        ),
    ],
)
def test_slot_programado_respeta_frecuencia_y_ventana(
    frecuencia, ahora, esperado
):
    assert alertas_reposicion._slot_programado(frecuencia, ahora) == esperado


def test_configuracion_no_se_puede_activar_sin_deposito():
    with pytest.raises(ValidationError, match="Seleccione un depósito"):
        ConfiguracionAlertasReposicion(habilitada=True)


def test_calculo_usa_promedio_diario_y_cobertura(monkeypatch):
    monkeypatch.setattr(
        alertas_reposicion,
        "_leer_depositos",
        lambda: [{"codigo": 2, "descripcion": "Principal"}],
    )
    monkeypatch.setattr(
        alertas_reposicion.estadisticas_ventas,
        "obtener_estadisticas",
        lambda desde, hasta, incluir_productos: {
            "productos": [{"codigo": "A1", "unidades_netas": 30}]
        },
    )
    monkeypatch.setattr(
        alertas_reposicion,
        "_leer_stock",
        lambda deposito: [
            {"codigo": "A1", "nombre": "Tubo", "stock": 10.0},
            {"codigo": "B2", "nombre": "Sin ventas", "stock": 0.0},
            {"codigo": "C3", "nombre": "Negativo", "stock": -2.0},
            {"codigo": "D4", "nombre": "En objetivo", "stock": 14.0},
        ],
    )

    calculo = alertas_reposicion.calcular_recomendaciones(
        {
            "periodo_ventas": "mensual",
            "dias_cobertura": 14,
            "deposito_codigo": 2,
        },
        hoy=date(2026, 12, 3),
    )

    assert calculo["desde"] == date(2026, 11, 1)
    assert calculo["hasta"] == date(2026, 11, 30)
    assert calculo["dias_periodo"] == 30
    assert calculo["codigos_evaluados"] == {"A1", "B2", "C3", "D4"}
    assert [item["codigo"] for item in calculo["productos"]] == ["C3", "A1"]
    assert calculo["productos"][0]["urgente"] is True
    assert calculo["productos"][0]["cantidad_sugerida"] == 2.0
    assert calculo["productos"][1]["promedio_diario"] == 1.0
    assert calculo["productos"][1]["objetivo_cobertura"] == 14.0
    assert calculo["productos"][1]["cantidad_sugerida"] == 4.0


def test_lectura_stock_rechaza_codigo_deposito_fraccionario(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(alertas_reposicion, "RUTA_DBISAM", tmp_path)
    tablas = {
        "Sinventario.dat": [
            {"FI_CODIGO": "A1", "FI_DESCRIPCION": "Tubo"},
        ],
        "SinvDep.dat": [
            {
                "FT_CODIGOPRODUCTO": "A1",
                "FT_CODIGODEPOSITO": 1.5,
                "FT_EXISTENCIA": 2.0,
            },
        ],
    }
    monkeypatch.setattr(
        alertas_reposicion,
        "leer_tabla_dbisam",
        lambda ruta, campos: tablas[ruta.name],
    )

    with pytest.raises(FuenteDBISAMNoDisponible, match="código de depósito inválido"):
        alertas_reposicion._leer_stock(1)
