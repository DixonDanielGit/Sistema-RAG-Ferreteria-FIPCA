"""Filtros deterministas de porcentajes para consultas administrativas."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

from app.services.chat_intents import normalizar

MetricaVentas = Literal["recargo_sobre_costo", "descuento"]
OperadorPorcentaje = Literal[
    "negativo",
    "positivo",
    "cero",
    "mayor",
    "mayor_igual",
    "menor",
    "menor_igual",
    "igual",
    "entre",
]

_NUMERO = r"(-?\d+(?:[,.]\d+)?)"
_PATRON_UTILIDAD = (
    r"\b(?:utilidad(?:es)?|margen(?:es)?|rentabilidad|"
    r"ganancia(?:s)?|beneficio(?:s)?)\b"
)
_PATRONES_OPERADOR: tuple[
    tuple[OperadorPorcentaje, str], ...
] = (
    (
        "mayor_igual",
        r"\b(?:al menos|min[ií]mo|mayor o igual(?: a| que)?)\s*"
        r"(-?\d+(?:[,.]\d+)?)\s*%?",
    ),
    (
        "menor_igual",
        r"\b(?:como m[aá]ximo|menor o igual(?: a| que)?)\s*"
        r"(-?\d+(?:[,.]\d+)?)\s*%?",
    ),
    (
        "mayor",
        r"\b(?:mayor(?:es)?(?: a| que)?|superior(?:es)?(?: a| que)?|"
        r"m[aá]s de|por encima de)\s*(-?\d+(?:[,.]\d+)?)\s*%?",
    ),
    (
        "menor",
        r"\b(?:menor(?:es)?(?: a| que)?|inferior(?:es)?(?: a| que)?|"
        r"menos de|por debajo de)\s*(-?\d+(?:[,.]\d+)?)\s*%?",
    ),
    (
        "igual",
        r"\b(?:igual(?:es)? a|exactamente)\s*"
        r"(-?\d+(?:[,.]\d+)?)\s*%?",
    ),
)


@dataclass(frozen=True)
class ConsultaPorcentajeVentas:
    metrica: MetricaVentas
    operador: OperadorPorcentaje | None = None
    valor: float | None = None
    valor_maximo: float | None = None
    error: str | None = None


@dataclass(frozen=True)
class ResultadoPorcentajeVentas:
    consulta: ConsultaPorcentajeVentas
    desde: date
    hasta: date
    periodo: str
    lineas: tuple[dict[str, Any], ...]
    cantidad_calculable: int
    cantidad_no_calculable: int
    negativos: int
    ceros: int
    positivos: int
    promedio: float | None
    minimo: float | None
    maximo: float | None


def _numero_porcentaje(valor: str) -> float:
    numero = float(valor.replace(",", "."))
    if not math.isfinite(numero):
        raise ValueError("El porcentaje indicado no es válido.")
    return numero


def detectar_consulta(pregunta: str) -> ConsultaPorcentajeVentas | None:
    consulta = normalizar(pregunta)
    debajo_de_costo = re.search(
        r"\b(?:por\s+debajo|debajo|inferior)\s+(?:del?\s+)?costo\b",
        consulta,
    ) is not None
    menciona_recargo = (
        re.search(r"\brecarg\w*\b", consulta) is not None
        or debajo_de_costo
    )
    menciona_utilidad = re.search(
        _PATRON_UTILIDAD,
        consulta,
    ) is not None
    menciona_descuento = re.search(r"\bdescuent\w*\b", consulta) is not None

    if (menciona_recargo or menciona_utilidad) and not menciona_descuento:
        metrica: MetricaVentas = "recargo_sobre_costo"
    elif menciona_descuento and not menciona_recargo:
        metrica = "descuento"
    else:
        return None

    consulta_cruda = pregunta.casefold()
    patron_numero = rf"{_NUMERO}\s*%?"
    rango = re.search(
        rf"\bentre\s+{patron_numero}\s+(?:y|a)\s+{patron_numero}\b",
        consulta_cruda,
    )
    if rango is not None:
        minimo = _numero_porcentaje(rango.group(1))
        maximo = _numero_porcentaje(rango.group(2))
        if minimo > maximo:
            return ConsultaPorcentajeVentas(
                metrica,
                "entre",
                minimo,
                maximo,
                "El límite inicial del porcentaje no puede superar el final.",
            )
        return ConsultaPorcentajeVentas(
            metrica, "entre", minimo, maximo
        )

    for operador, patron in _PATRONES_OPERADOR:
        coincidencia = re.search(patron, consulta_cruda)
        if coincidencia is None:
            continue
        return ConsultaPorcentajeVentas(
            metrica,
            operador,
            _numero_porcentaje(coincidencia.group(1)),
        )

    operador_simbolo = re.search(
        rf"(>=|<=|>|<|=)\s*{patron_numero}",
        consulta_cruda,
    )
    if operador_simbolo is not None:
        operador: OperadorPorcentaje = {
            ">": "mayor",
            ">=": "mayor_igual",
            "<": "menor",
            "<=": "menor_igual",
            "=": "igual",
        }[operador_simbolo.group(1)]
        return ConsultaPorcentajeVentas(
            metrica,
            operador,
            _numero_porcentaje(operador_simbolo.group(2)),
        )

    if menciona_utilidad:
        consulta_sin_comillas = pregunta.casefold().replace('"', " ").replace(
            "'", " "
        )
        valor_utilidad = re.search(
            rf"{_PATRON_UTILIDAD}"
            r"(?:\s+(?:de|del|igual|a|exactamente)){0,2}\s*"
            r"(-?\d+(?:[,.]\d+)?)\s*%?",
            consulta_sin_comillas,
        )
        if valor_utilidad is not None:
            return ConsultaPorcentajeVentas(
                metrica,
                "igual",
                _numero_porcentaje(valor_utilidad.group(1)),
            )

    signos: list[OperadorPorcentaje] = []
    if re.search(
        r"\bnegativ\w*\b|\bpor debajo de cero\b|"
        r"\b(menor|inferior)\b.*\bcero\b|"
        r"\b(?:por\s+debajo|debajo|inferior)\s+(?:del?\s+)?costo\b|"
        r"\b(?:a|con)\s+perdida\b",
        consulta,
    ):
        signos.append("negativo")
    if re.search(
        r"\bpositiv\w*\b|\bpor encima de cero\b|"
        r"\b(mayor|superior)\b.*\bcero\b",
        consulta,
    ):
        signos.append("positivo")
    if re.search(
        r"\bcero\b|\bsin descuento\b|\bsin recargo\b",
        consulta,
    ) and not signos:
        signos.append("cero")
    if len(signos) == 1:
        return ConsultaPorcentajeVentas(metrica, signos[0])
    if len(signos) > 1:
        return ConsultaPorcentajeVentas(
            metrica,
            error="Indica si buscas porcentajes negativos, iguales a cero o positivos.",
        )

    return ConsultaPorcentajeVentas(metrica)


def es_consulta_utilidad_cero(pregunta: str) -> bool:
    consulta = detectar_consulta(pregunta)
    if (
        consulta is None
        or consulta.metrica != "recargo_sobre_costo"
        or re.search(_PATRON_UTILIDAD, normalizar(pregunta)) is None
    ):
        return False
    return consulta.operador == "cero" or (
        consulta.operador == "igual" and consulta.valor == 0
    )


def porcentaje_linea(
    linea: dict[str, Any], metrica: MetricaVentas
) -> float | None:
    campo = (
        "recargo_sobre_costo_historico"
        if metrica == "recargo_sobre_costo"
        else "porcentaje_descuento_historico"
    )
    valor = linea.get(campo)
    if valor is None:
        return None
    porcentaje = float(valor)
    return porcentaje if math.isfinite(porcentaje) else None


def coincide_porcentaje(
    porcentaje: float, consulta: ConsultaPorcentajeVentas
) -> bool:
    operador = consulta.operador
    valor = consulta.valor
    if operador is None:
        return True
    if operador == "negativo":
        return porcentaje < 0
    if operador == "positivo":
        return porcentaje > 0
    if operador == "cero":
        return porcentaje == 0
    if valor is None:
        return False
    if operador == "mayor":
        return porcentaje > valor
    if operador == "mayor_igual":
        return porcentaje >= valor
    if operador == "menor":
        return porcentaje < valor
    if operador == "menor_igual":
        return porcentaje <= valor
    if operador == "igual":
        return math.isclose(porcentaje, valor, abs_tol=1e-9)
    return (
        consulta.valor_maximo is not None
        and valor <= porcentaje <= consulta.valor_maximo
    )


def analizar_lineas(
    consulta: ConsultaPorcentajeVentas,
    lineas: list[dict[str, Any]],
    desde: date,
    hasta: date,
    periodo: str,
) -> ResultadoPorcentajeVentas:
    porcentajes = [
        (linea, porcentaje_linea(linea, consulta.metrica))
        for linea in lineas
    ]
    calculables = [
        (linea, porcentaje)
        for linea, porcentaje in porcentajes
        if porcentaje is not None
    ]
    valores = [porcentaje for _, porcentaje in calculables]
    filtradas = tuple(
        linea
        for linea, porcentaje in calculables
        if coincide_porcentaje(porcentaje, consulta)
    )
    return ResultadoPorcentajeVentas(
        consulta=consulta,
        desde=desde,
        hasta=hasta,
        periodo=periodo,
        lineas=filtradas,
        cantidad_calculable=len(calculables),
        cantidad_no_calculable=len(porcentajes) - len(calculables),
        negativos=sum(valor < 0 for valor in valores),
        ceros=sum(valor == 0 for valor in valores),
        positivos=sum(valor > 0 for valor in valores),
        promedio=sum(valores) / len(valores) if valores else None,
        minimo=min(valores) if valores else None,
        maximo=max(valores) if valores else None,
    )
