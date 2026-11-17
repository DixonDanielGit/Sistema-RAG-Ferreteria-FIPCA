"""Pruebas del mapa local de sinónimos del buscador (sin IA)."""

from __future__ import annotations

import pytest

from app.services.busqueda_service import MAXIMO_VARIANTES, expandir_consulta


def test_la_consulta_original_siempre_es_la_primera_variante():
    assert expandir_consulta("Manguera de riego")[0] == "Manguera de riego"


def test_un_termino_coloquial_agrega_sus_equivalentes():
    variantes = expandir_consulta("foco")

    assert variantes[0] == "foco"
    assert "bombillo" in variantes
    assert "lampara" in variantes


@pytest.mark.parametrize(
    ("consulta", "esperado"),
    [
        ("desarmador", "destornillador"),
        ("tuberia", "tubo"),
        ("alambre electrico", "cable"),
        ("llave de paso", "valvula"),
    ],
)
def test_los_casos_medidos_tienen_equivalencia(consulta, esperado):
    assert esperado in expandir_consulta(consulta)


def test_las_tildes_y_mayusculas_no_impiden_la_expansion():
    variantes = expandir_consulta("Tubería")

    assert "tubo" in variantes
    assert "tuberias" in variantes


def test_una_palabra_dentro_de_otra_no_se_expande():
    # "focos" no es la palabra "foco"; el mapa no debe alterar fragmentos.
    assert expandir_consulta("focos") == ("focos",)


def test_el_numero_de_variantes_esta_limitado():
    variantes = expandir_consulta("foco tuberia desarmador", maximo=3)

    assert len(variantes) == min(3, MAXIMO_VARIANTES)
    assert len(set(variantes)) == len(variantes)


def test_la_expresion_de_prefijo_cubre_cada_variante():
    from app.models.inventario import _expresion_tsquery_prefijo

    expresion = _expresion_tsquery_prefijo(("foco", "bombillo"))

    assert expresion.count("plainto_tsquery('spanish', %s)") == 2
    assert expresion.count("regexp_replace") == 2
    assert "||" in expresion


def test_las_condiciones_envian_el_texto_como_parametro():
    from app.models.inventario import _condiciones_busqueda

    variantes = ("foco", "bombillo")
    condicion, parametros = _condiciones_busqueda(variantes)

    assert variantes[0] not in condicion
    assert variantes[1] not in condicion
    assert condicion.count("%s") == len(variantes) + 6
    assert parametros[: len(variantes)] == variantes
    assert parametros[-1] == "%foco%"

