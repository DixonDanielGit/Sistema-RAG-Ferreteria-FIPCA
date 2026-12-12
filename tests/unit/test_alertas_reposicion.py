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


def test_notificacion_selecciona_los_cinco_productos_con_mas_ventas():
    productos = [
        {
            "codigo": codigo,
            "nombre": codigo,
            "unidades_vendidas": ventas,
            "urgente": urgente,
        }
        for codigo, ventas, urgente in [
            ("A1", 15, False),
            ("B2", 40, False),
            ("C3", 20, False),
            ("D4", 20, True),
            ("E5", 10, False),
            ("F6", 5, True),
        ]
    ]

    resultado = alertas_reposicion._seleccionar_productos_prioritarios(productos)

    assert [producto["codigo"] for producto in resultado] == [
        "B2",
        "D4",
        "C3",
        "A1",
        "E5",
    ]
    assert [producto["codigo"] for producto in productos] == [
        "A1",
        "B2",
        "C3",
        "D4",
        "E5",
        "F6",
    ]


def test_notificacion_conserva_todos_los_productos_para_exportar(monkeypatch):
    productos = [
        {
            "codigo": f"P-{indice:04d}",
            "nombre": f"Producto {indice:04d}",
            "unidades_vendidas": 1000 - indice,
            "urgente": False,
        }
        for indice in range(1000)
    ]
    calculo = {
        "desde": date(2026, 11, 1),
        "hasta": date(2026, 11, 30),
        "periodo": "mensual",
        "dias_cobertura": 14,
        "deposito": {"codigo": 2, "descripcion": "Principal"},
        "productos": productos,
        "codigos_evaluados": {item["codigo"] for item in productos},
    }
    guardado = {}
    monkeypatch.setattr(
        alertas_reposicion.alertas_model,
        "obtener_configuracion",
        lambda: {
            "habilitada": True,
            "deposito_codigo": 2,
            "ultimo_slot_ejecutado": None,
        },
    )
    monkeypatch.setattr(
        alertas_reposicion,
        "calcular_recomendaciones",
        lambda *_args, **_kwargs: calculo,
    )
    monkeypatch.setattr(
        alertas_reposicion.alertas_model,
        "preparar_estado",
        lambda _deposito, recomendaciones, _slot, _codigos: recomendaciones,
    )
    monkeypatch.setattr(
        alertas_reposicion.notificaciones_model,
        "ids_admins_activos",
        lambda: [7],
    )

    def crear_notificacion(_destinatarios, *, detalle, **_kwargs):
        guardado["detalle"] = detalle
        return [{"id_destinatario": 7, "id_notificacion": 10}]

    monkeypatch.setattr(
        alertas_reposicion.alertas_model,
        "crear_para_destinatarios",
        crear_notificacion,
    )
    monkeypatch.setattr(
        alertas_reposicion.alertas_model,
        "marcar_productos_notificados",
        lambda *_args: None,
    )
    monkeypatch.setattr(
        alertas_reposicion.alertas_model,
        "marcar_slot_ejecutado",
        lambda *_args: None,
    )
    monkeypatch.setattr(
        alertas_reposicion.gestor_notificaciones,
        "publicar",
        lambda *_args, **_kwargs: None,
    )

    assert alertas_reposicion.procesar_slot("slot-prueba") == 1
    assert len(guardado["detalle"]["productos"]) == 5
    assert len(guardado["detalle"]["productos_exportacion"]) == 1000
    assert [
        item["codigo"]
        for item in guardado["detalle"]["productos_exportacion"][:5]
    ] == [f"P-{indice:04d}" for indice in range(5)]


def test_exportacion_de_notificacion_antigua_recalcula_todo_el_periodo(
    monkeypatch,
):
    productos = [
        {
            "codigo": "B2",
            "nombre": "Tubo",
            "unidades_vendidas": 20,
            "urgente": False,
        },
        {
            "codigo": "A1",
            "nombre": "Codo",
            "unidades_vendidas": 35,
            "urgente": False,
        },
    ]
    llamada = {}

    def calcular(configuracion, hoy):
        llamada["configuracion"] = configuracion
        llamada["hoy"] = hoy
        return {
            "desde": date(2026, 11, 1),
            "hasta": date(2026, 11, 30),
            "productos": productos,
        }

    monkeypatch.setattr(
        alertas_reposicion, "calcular_recomendaciones", calcular
    )
    detalle = {
        "desde": "2026-11-01",
        "hasta": "2026-11-30",
        "periodo": "mensual",
        "dias_cobertura": 14,
        "deposito": {"codigo": 2, "descripcion": "Principal"},
        "productos": productos[:1],
    }

    resultado = alertas_reposicion.productos_para_exportar(detalle)

    assert llamada["configuracion"] == {
        "periodo_ventas": "mensual",
        "dias_cobertura": 14,
        "deposito_codigo": 2,
    }
    assert llamada["hoy"] == date(2026, 12, 1)
    assert [producto["codigo"] for producto in resultado] == ["A1", "B2"]


def test_lectura_depositos_usa_espejo_postgres(monkeypatch):
    llamada = {}

    def consultar(sql, parametros=None, *, rag=False):
        llamada.update(sql=sql, parametros=parametros, rag=rag)
        return [{"codigo": 2, "descripcion": " Principal "}]

    monkeypatch.setattr(alertas_reposicion, "consultar_todos", consultar)

    assert alertas_reposicion._leer_depositos() == [
        {"codigo": 2, "descripcion": "Principal"}
    ]
    assert "FROM dbisam_deposito" in llamada["sql"]
    assert llamada["rag"] is True


def test_lectura_stock_usa_espejo_postgres(monkeypatch):
    llamada = {}

    def consultar(sql, parametros=None, *, rag=False):
        llamada.update(sql=sql, parametros=parametros, rag=rag)
        return [
            {"codigo": "A1", "nombre": "Tubo", "existencia": 2.0},
            {"codigo": "B2", "nombre": "Codo", "existencia": 0.0},
        ]

    monkeypatch.setattr(alertas_reposicion, "consultar_todos", consultar)

    assert alertas_reposicion._leer_stock(2) == [
        {"codigo": "A1", "nombre": "Tubo", "stock": 2.0},
        {"codigo": "B2", "nombre": "Codo", "stock": 0.0},
    ]
    assert "FROM dbisam_existencia" in llamada["sql"]
    assert "JOIN dbisam_producto" in llamada["sql"]
    assert llamada["parametros"] == (2,)
    assert llamada["rag"] is True


def test_lectura_stock_rechaza_filas_invalidas_del_espejo(monkeypatch):
    monkeypatch.setattr(
        alertas_reposicion,
        "consultar_todos",
        lambda *_args, **_kwargs: [
            {"codigo": "A1", "nombre": "", "existencia": 2.0}
        ],
    )

    with pytest.raises(FuenteDBISAMNoDisponible, match="claves duplicadas"):
        alertas_reposicion._leer_stock(1)
