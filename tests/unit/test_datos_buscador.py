"""Pruebas de integridad del catalogo representativo del buscador.

No tocan PostgreSQL: comprueban que la muestra de productos y consultas sea
coherente antes de usarla para medir relevancia o latencia.
"""

from __future__ import annotations

import pytest

from tests.datos_buscador import (
    CASOS_RELEVANCIA,
    CONSULTAS_LATENCIA,
    CONSULTAS_REPRESENTATIVAS,
    PRODUCTOS_REPRESENTATIVOS,
    construir_catalogo_escala,
)


def test_el_catalogo_base_tiene_fichas_unicas_y_completas():
    codigos = [producto.codigo for producto in PRODUCTOS_REPRESENTATIVOS]

    assert len(PRODUCTOS_REPRESENTATIVOS) >= 60
    assert len(codigos) == len(set(codigos))
    for producto in PRODUCTOS_REPRESENTATIVOS:
        assert producto.codigo.strip()
        assert len(producto.nombre.strip()) >= 3
        assert producto.marca.strip()
        assert producto.categoria.strip()
        assert producto.proveedor.strip()
        assert producto.precio >= 0


def test_las_consultas_cubren_todos_los_casos_previstos():
    casos = {consulta.caso for consulta in CONSULTAS_REPRESENTATIVAS}

    assert casos == set(CASOS_RELEVANCIA)
    assert len(CONSULTAS_REPRESENTATIVAS) >= 30


def test_las_consultas_son_validas_para_el_endpoint():
    for consulta in CONSULTAS_REPRESENTATIVAS:
        limpia = " ".join(consulta.consulta.split())
        assert limpia == consulta.consulta
        assert 1 <= len(consulta.consulta) <= 200
        assert 1 <= consulta.limite <= 100


def test_los_codigos_esperados_existen_en_el_catalogo():
    codigos = {producto.codigo for producto in PRODUCTOS_REPRESENTATIVOS}
    faltantes = {
        esperado
        for consulta in CONSULTAS_REPRESENTATIVAS
        for esperado in consulta.esperados
        if esperado not in codigos
    }

    assert faltantes == set()


def test_las_consultas_sin_resultados_no_esperan_productos():
    for consulta in CONSULTAS_REPRESENTATIVAS:
        if consulta.caso == "sin_resultados":
            assert consulta.esperados == ()


def test_las_consultas_de_latencia_son_representativas():
    assert len(CONSULTAS_LATENCIA) >= 8
    assert "a" in CONSULTAS_LATENCIA
    assert any(" " in consulta for consulta in CONSULTAS_LATENCIA)
    assert any(
        consulta.startswith("helicoptero") for consulta in CONSULTAS_LATENCIA
    )


def test_la_escala_es_determinista_y_sin_codigos_repetidos():
    primera = construir_catalogo_escala(8_000)
    segunda = construir_catalogo_escala(8_000)

    assert primera == segunda
    assert len(primera) == 8_000
    assert len({producto.codigo for producto in primera}) == 8_000
    assert len({producto.nombre for producto in primera}) == 8_000


def test_la_escala_conserva_el_vocabulario_y_las_categorias():
    escala = construir_catalogo_escala(8_000)
    original = PRODUCTOS_REPRESENTATIVOS[0]

    assert escala[0].nombre == original.nombre
    assert escala[0].categoria == original.categoria
    assert escala[0].proveedor == original.proveedor
    assert len({producto.categoria for producto in escala}) > 5
    assert any("MANGUERA" in producto.nombre for producto in escala)
    assert any('1/2"' in producto.nombre for producto in escala)


def test_un_total_invalido_se_rechaza():
    with pytest.raises(ValueError):
        construir_catalogo_escala(0)
    with pytest.raises(ValueError):
        construir_catalogo_escala(-1)
