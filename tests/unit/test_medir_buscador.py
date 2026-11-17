"""Pruebas del medidor de relevancia, sin conectar a PostgreSQL.

Comprueban que el medidor use el límite solicitado, cuente bien los aciertos y
trate las consultas sin resultados como un caso válido.
"""

from __future__ import annotations

import pytest

pytest.importorskip("psycopg2")

from tests.datos_buscador import CONSULTAS_REPRESENTATIVAS, PRODUCTOS_REPRESENTATIVOS
from tests.medir_buscador import _medir_relevancia


def _buscador_determinista(codigo: str):
    llamadas: list[int] = []

    def buscar(_consulta, limite, _desplazamiento, _orden, _direccion):
        llamadas.append(limite)
        return [{"codigo": codigo}], 1

    return buscar, llamadas


def test_el_medidor_usa_el_limite_indicado_en_todas_las_consultas():
    buscar, llamadas = _buscador_determinista(PRODUCTOS_REPRESENTATIVOS[0].codigo)

    resultados = _medir_relevancia(buscar, limite=100)

    assert len(resultados) == len(CONSULTAS_REPRESENTATIVAS)
    assert set(llamadas) == {100}
    assert {resultado["limite"] for resultado in resultados} == {100}


def test_el_medidor_registra_aciertos_y_fallos():
    esperado = PRODUCTOS_REPRESENTATIVOS[0].codigo
    buscar, _ = _buscador_determinista(esperado)

    resultados = _medir_relevancia(buscar, limite=10)
    por_consulta = {resultado["consulta"]: resultado for resultado in resultados}

    assert por_consulta["manguera de riego"]["acierto"] is True
    assert por_consulta["manguera de riego"]["posicion"] == 1
    # Ninguna consulta sin resultados espera un producto; el medidor las
    # considera correctas solo si el total es cero.
    assert por_consulta["helicoptero"]["acierto"] is False
    assert por_consulta["helicoptero"]["estado"] == "devolvio resultados"


def test_el_medidor_acepta_una_busqueda_vacia_como_resultado_correcto():
    def buscar(_consulta, _limite, _desplazamiento, _orden, _direccion):
        return [], 0

    resultados = _medir_relevancia(buscar, limite=10)
    sin_resultados = [
        resultado
        for resultado in resultados
        if resultado["caso"] == "sin_resultados"
    ]

    assert sin_resultados
    assert all(resultado["acierto"] for resultado in sin_resultados)
    assert all(
        resultado["estado"] == "correcto (vacio)"
        for resultado in sin_resultados
    )
