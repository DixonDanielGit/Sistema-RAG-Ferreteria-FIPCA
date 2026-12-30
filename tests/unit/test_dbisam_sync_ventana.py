import datetime as dt
import tracemalloc

from app.services.dbisam_sync_ventana import (
    calcular_marca_agua,
    calcular_ventana,
    esta_atrasada,
    requiere_reconciliacion,
    seleccionar_operaciones_ventana,
)


def test_calcular_ventana_primera_carga_solape_y_recuperacion():
    ahora = dt.datetime(2026, 12, 10, 12, 0, 0)
    assert calcular_ventana(None, 7, 30, ahora) == (None, None)

    marca_reciente = dt.datetime(2026, 12, 10, 10, 0, 0)
    desde, hasta = calcular_ventana(marca_reciente, 7, 30, ahora)
    assert desde == marca_reciente - dt.timedelta(days=7)
    assert hasta is None

    marca_vieja = dt.datetime(2026, 12, 8, 10, 0, 0)
    desde_rec, _ = calcular_ventana(marca_vieja, 7, 30, ahora)
    assert desde_rec == marca_vieja - dt.timedelta(days=30)


def test_reloj_adelantado_en_origen_no_invierte_ventana():
    ahora = dt.datetime(2026, 12, 10, 12, 0, 0)
    marca_adelantada = dt.datetime(2026, 12, 11, 15, 0, 0)
    assert not esta_atrasada(marca_adelantada, ahora)
    desde, hasta = calcular_ventana(marca_adelantada, 7, 30, ahora)
    assert desde == dt.datetime(2026, 12, 4, 15, 0, 0)
    assert hasta is None


def test_calcular_marca_agua_ignora_nulos():
    cabs = [{"emitida_en": dt.datetime(2026, 12, 10, 9, 0)}, {"emitida_en": None}]
    lins = [{"fecha_operacion": dt.date(2026, 12, 11)}, {"fecha_operacion": None}]
    assert calcular_marca_agua(cabs, lins) == dt.datetime(2026, 12, 11, 0, 0)
    assert calcular_marca_agua([{"emitida_en": None}], []) is None


def test_calcular_marca_agua_no_retiene_todas_las_fechas():
    fecha = dt.date(2026, 12, 11)
    lineas = ({"fecha_operacion": fecha} for _ in range(100_000))

    tracemalloc.start()
    try:
        marca = calcular_marca_agua((), lineas)
        _, pico_bytes = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    assert marca == dt.datetime(2026, 12, 11)
    assert pico_bytes < 1_000_000


def test_seleccionar_operaciones_ventana_arrastra_lineas_viejas_de_cabecera_nueva():
    cabs = [
        {"id_operacion": 1, "tipo": 11, "emitida_en": dt.datetime(2026, 12, 10, 8, 0)},
        {"id_operacion": 2, "tipo": 11, "emitida_en": dt.datetime(2026, 11, 1, 8, 0)},
    ]
    lins = [
        {"id_linea": 10, "id_operacion": 1, "tipo_operacion": 11, "fecha_operacion": dt.date(2026, 11, 15)},
        {"id_linea": 20, "id_operacion": 2, "tipo_operacion": 11, "fecha_operacion": dt.date(2026, 11, 1)},
    ]
    cabs_sel, lins_sel = seleccionar_operaciones_ventana(
        cabs, lins, dt.datetime(2026, 12, 3, 0, 0)
    )
    assert [c["id_operacion"] for c in cabs_sel] == [1]
    assert [l["id_linea"] for l in lins_sel] == [10]


def test_requiere_reconciliacion():
    ahora = dt.datetime(2026, 12, 10, 12, 0, tzinfo=dt.timezone.utc)
    assert requiere_reconciliacion(None, ahora, 168)
    assert not requiere_reconciliacion(ahora - dt.timedelta(hours=100), ahora, 168)
    assert requiere_reconciliacion(ahora - dt.timedelta(hours=168), ahora, 168)
