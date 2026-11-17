"""Verificación de que la búsqueda y el ETL no usan IA ni servicios externos.

La Semana 5 exige que ninguna consulta del usuario ni ninguna etapa de la
ingesta invoque un modelo de lenguaje, un servicio de embeddings o una API
externa de IA. Estas pruebas combinan dos comprobaciones:

1. **Estática:** revisan los imports de ``app/``, las dependencias de
   ``requirements.txt`` y los nombres de variables de entorno. Así se detecta
   un SDK de IA aunque el camino no se ejecute en la prueba.
2. **En tiempo de ejecución:** bloquean las conexiones de red y ejecutan la
   expansión de sinónimos del buscador y la extracción completa de un catálogo
   TXT. Si alguna etapa intentara salir a Internet, la prueba fallaría.

No se conecta a PostgreSQL: la consulta SQL se revisa por su código y sus
parámetros, y la latencia real se mide en ``tests/medir_buscador.py``.
"""

from __future__ import annotations

import ast
import socket
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[2]
APP = RAIZ / "app"

# Paquetes que implican un modelo de lenguaje, embeddings o una API de IA.
PAQUETES_IA = frozenset(
    {
        "anthropic",
        "cohere",
        "fastembed",
        "google.generativeai",
        "google.genai",
        "groq",
        "huggingface_hub",
        "langchain",
        "langchain_core",
        "litellm",
        "llama_index",
        "mistralai",
        "ollama",
        "openai",
        "replicate",
        "sentence_transformers",
        "together",
        "transformers",
        "vertexai",
    }
)

# Variables que delatarían una integración con un proveedor de IA.
VARIABLES_IA = frozenset(
    {
        "ANTHROPIC_API_KEY",
        "COHERE_API_KEY",
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
        "GROQ_API_KEY",
        "HUGGINGFACE_API_KEY",
        "MISTRAL_API_KEY",
        "OPENAI_API_KEY",
        "OPENROUTER_API_KEY",
        "REPLICATE_API_TOKEN",
        "TOGETHER_API_KEY",
    }
)


def _modulos_importados(archivo: Path) -> set[str]:
    """Devuelve los módulos importados por un archivo, sin ejecutarlo."""
    arbol = ast.parse(archivo.read_text(encoding="utf-8"), filename=str(archivo))
    modulos: set[str] = set()
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.Import):
            modulos.update(alias.name for alias in nodo.names)
        elif isinstance(nodo, ast.ImportFrom):
            if nodo.module:
                modulos.add(nodo.module)
    return modulos


def _importa_paquete_ia(modulo: str) -> bool:
    """Compara el módulo y sus padres para no confundir ``openai`` con otro."""
    partes = modulo.split(".")
    for indice in range(1, len(partes) + 1):
        if ".".join(partes[:indice]) in PAQUETES_IA:
            return True
    return False


def _archivos_python(directorio: Path) -> list[Path]:
    return sorted(directorio.rglob("*.py"))


def test_el_codigo_de_la_aplicacion_no_importa_sdks_de_ia():
    hallazgos = []
    for archivo in _archivos_python(APP):
        for modulo in _modulos_importados(archivo):
            if _importa_paquete_ia(modulo):
                hallazgos.append(f"{archivo.relative_to(RAIZ)}: {modulo}")

    assert not hallazgos, "La aplicación importa SDK de IA: " + ", ".join(hallazgos)


def test_la_aplicacion_no_importa_pgvector_ni_clientes_http():
    # ``pgvector`` es una dependencia heredada de la Semana 4. La búsqueda
    # actual no la usa; si alguien vuelve a importarla, esta prueba lo avisa.
    prohibidos = {"pgvector", "requests", "httpx", "aiohttp"}
    hallazgos = []
    for archivo in _archivos_python(APP):
        for modulo in _modulos_importados(archivo):
            raiz = modulo.split(".")[0]
            if raiz in prohibidos:
                hallazgos.append(f"{archivo.relative_to(RAIZ)}: {modulo}")

    assert not hallazgos, "Imports prohibidos en app/: " + ", ".join(hallazgos)


def test_las_dependencias_no_incluyen_sdk_de_ia():
    contenido = (RAIZ / "requirements.txt").read_text(encoding="utf-8")
    dependencias = {
        linea.split("#", 1)[0].strip().split("[", 1)[0].split("=", 1)[0].split(">", 1)[0].split("<", 1)[0].lower()
        for linea in contenido.splitlines()
        if linea.split("#", 1)[0].strip()
    }

    assert not (dependencias & PAQUETES_IA), (
        "requirements.txt declara un SDK de IA: "
        + ", ".join(sorted(dependencias & PAQUETES_IA))
    )
    assert "pgvector" in dependencias  # se conserva por compatibilidad, no se importa


def test_no_hay_variables_de_entorno_de_proveedores_de_ia():
    archivos = [
        RAIZ / ".env.example",
        *(_archivos_python(APP)),
    ]
    hallazgos = []
    for archivo in archivos:
        if not archivo.exists():
            continue
        texto = archivo.read_text(encoding="utf-8").upper()
        for variable in VARIABLES_IA:
            if variable in texto:
                hallazgos.append(f"{archivo.relative_to(RAIZ)}: {variable}")

    assert not hallazgos, "Hay claves de IA configuradas: " + ", ".join(hallazgos)


def _bloquear_red(monkeypatch: pytest.MonkeyPatch) -> None:
    """Impide cualquier conexión saliente durante la prueba."""

    def prohibido(*_args, **_kwargs):
        raise AssertionError("La etapa intentó abrir una conexión de red")

    monkeypatch.setattr(socket.socket, "connect", prohibido)
    monkeypatch.setattr(socket.socket, "connect_ex", prohibido)
    monkeypatch.setattr(socket, "create_connection", prohibido)
    monkeypatch.setattr(socket, "getaddrinfo", prohibido)


def test_la_consulta_del_usuario_se_expande_sin_red(monkeypatch):
    from app.models.inventario import _expresion_tsquery_prefijo
    from app.services.busqueda_service import expandir_consulta

    _bloquear_red(monkeypatch)

    variantes = expandir_consulta("foco")
    expresion = _expresion_tsquery_prefijo(variantes)

    assert "bombillo" in variantes
    assert "plainto_tsquery" in expresion
    assert "regexp_replace" in expresion


def test_el_etl_extrae_un_catalogo_sin_red(monkeypatch):
    from decimal import Decimal

    from app.services import etl_service

    _bloquear_red(monkeypatch)

    contenido = (
        "Código;Nombre;Precio;Marca;Descripción\n"
        "SKU-01;Martillo;1.234,50;FIPCA;Acero templado\n"
        "SKU-02;Taladro;85,00;FIPCA;600 W\n"
    ).encode("utf-8")

    resultado = etl_service.extraer_catalogo_en_memoria(
        "catalogo-local.txt", contenido
    )

    assert resultado["estado"] == "ok"
    assert resultado["filas_ok"] == 2
    assert [producto["codigo"] for producto in resultado["productos"]] == [
        "SKU-01",
        "SKU-02",
    ]
    assert resultado["productos"][0]["precio"] == Decimal("1234.50")
