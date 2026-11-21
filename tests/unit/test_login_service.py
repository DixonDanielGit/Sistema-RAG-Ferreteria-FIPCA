"""Pruebas unitarias del bloqueo progresivo del login (Fase 4)."""

from __future__ import annotations

from app.services import login_service


def test_bloquea_al_alcanzar_el_maximo():
    limitador = login_service.LimitadorLogin()
    claves = ("cuenta:ana", "ip:10.0.0.1")

    assert limitador.permitir(claves, 2, 15)
    assert limitador.permitir(claves, 2, 15)
    assert not limitador.permitir(claves, 2, 15)
    assert limitador.segundos_restantes(claves) == 60


def test_solo_marca_nuevo_el_inicio_del_episodio_de_bloqueo():
    limitador = login_service.LimitadorLogin()
    claves = ("cuenta:ana",)

    assert limitador.evaluar(claves, 1, 15).permitido
    nuevo = limitador.evaluar(claves, 1, 15)
    repetido = limitador.evaluar(claves, 1, 15)

    assert nuevo.bloqueo_nuevo
    assert not repetido.permitido
    assert not repetido.bloqueo_nuevo


def test_el_exito_libera_el_contador():
    limitador = login_service.LimitadorLogin()
    claves = ("cuenta:ana", "ip:10.0.0.1")

    assert limitador.permitir(claves, 2, 15)
    assert limitador.permitir(claves, 2, 15)
    assert not limitador.permitir(claves, 2, 15)

    limitador.reiniciar_claves(claves)

    assert limitador.permitir(claves, 2, 15)


def test_aplica_bloqueos_progresivos_con_tope_de_quince_minutos(monkeypatch):
    limitador = login_service.LimitadorLogin()
    claves = ("cuenta:ana",)
    ahora = {"valor": 1000.0}
    monkeypatch.setattr(login_service.time, "monotonic", lambda: ahora["valor"])

    for duracion in (60, 300, 900, 900):
        assert limitador.permitir(claves, 2, 15)
        assert limitador.permitir(claves, 2, 15)
        assert not limitador.permitir(claves, 2, 15)
        assert limitador.segundos_restantes(claves) == duracion
        ahora["valor"] += 10
        assert not limitador.permitir(claves, 2, 15)
        assert limitador.segundos_restantes(claves) == duracion - 10
        ahora["valor"] += duracion - 10


def test_intentos_se_reinician_tras_cada_bloqueo(monkeypatch):
    limitador = login_service.LimitadorLogin()
    claves = ("cuenta:ana",)
    ahora = {"valor": 1000.0}
    monkeypatch.setattr(login_service.time, "monotonic", lambda: ahora["valor"])

    assert limitador.permitir(claves, 2, 15)
    assert limitador.permitir(claves, 2, 15)
    assert not limitador.permitir(claves, 2, 15)
    ahora["valor"] += 60

    assert limitador.permitir(claves, 2, 15)
    assert limitador.permitir(claves, 2, 15)
    assert not limitador.permitir(claves, 2, 15)
    assert limitador.segundos_restantes(claves) == 300


def test_tiempo_restante_considera_la_clave_mas_lenta(monkeypatch):
    limitador = login_service.LimitadorLogin()
    ahora = {"valor": 1000.0}
    monkeypatch.setattr(login_service.time, "monotonic", lambda: ahora["valor"])

    assert limitador.permitir(("cuenta:ana",), 1, 15)
    assert not limitador.permitir(("cuenta:ana",), 1, 15)
    ahora["valor"] += 10
    assert limitador.permitir(("ip:10.0.0.1",), 1, 15)
    assert not limitador.permitir(("ip:10.0.0.1",), 1, 15)

    assert limitador.segundos_restantes(("cuenta:ana", "ip:10.0.0.1")) == 60


def test_el_exito_reinicia_tambien_el_nivel_progresivo(monkeypatch):
    limitador = login_service.LimitadorLogin()
    claves = ("cuenta:ana",)
    ahora = {"valor": 1000.0}
    monkeypatch.setattr(login_service.time, "monotonic", lambda: ahora["valor"])

    for duracion in (60, 300):
        assert limitador.permitir(claves, 1, 15)
        assert not limitador.permitir(claves, 1, 15)
        ahora["valor"] += duracion

    limitador.reiniciar_claves(claves)

    assert limitador.permitir(claves, 1, 15)
    assert not limitador.permitir(claves, 1, 15)
    assert limitador.segundos_restantes(claves) == 60


def test_una_cuenta_bloqueada_no_bloquea_a_otra():
    limitador = login_service.LimitadorLogin()

    assert limitador.permitir(("cuenta:ana",), 1, 15)
    assert not limitador.permitir(("cuenta:ana",), 1, 15)
    assert limitador.permitir(("cuenta:luis",), 1, 15)


def test_la_ventana_deja_de_contar_al_pasar_el_tiempo(monkeypatch):
    limitador = login_service.LimitadorLogin()
    ahora = {"valor": 1000.0}
    monkeypatch.setattr(login_service.time, "monotonic", lambda: ahora["valor"])

    assert limitador.permitir(("cuenta:ana",), 1, 1)
    assert not limitador.permitir(("cuenta:ana",), 1, 1)
    assert limitador.segundos_restantes(("cuenta:ana",)) == 60

    ahora["valor"] += 61
    assert limitador.permitir(("cuenta:ana",), 1, 1)


def test_las_claves_normalizan_la_cuenta():
    claves = login_service.claves_de_intento("  Ana.Perez  ", "10.0.0.1")

    assert claves == ("cuenta:ana.perez", "ip:10.0.0.1")
