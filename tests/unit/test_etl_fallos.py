"""Pruebas de fallos del ETL local (tarea 6 de la Semana 5).

Cada archivo se procesa con ``extraer_catalogo_en_memoria``, que recorre la
misma extracción que la ingesta real pero sin escribir en PostgreSQL ni en
disco. Se comprueba que el rechazo sea por archivo, con un mensaje claro y sin
perder las filas válidas del mismo catálogo.
"""

from __future__ import annotations

import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.deps import usuario_actual
from app.api.v1 import inventario
from app.services import etl_service

METADATOS = {
    "proveedor": "Proveedor de prueba",
    "vendedor": "Vendedora de prueba",
    "moneda": "USD",
}


def _procesar_dos_archivos(monkeypatch) -> TestClient:
    """Cliente HTTP con la ingesta real de extracción, sin persistencia."""

    def procesar(nombre, contenido, id_usuario, selecciones, metadatos):
        resultado = etl_service.extraer_catalogo_en_memoria(nombre, contenido)
        return {**resultado, "id_archivo": None}

    monkeypatch.setattr(inventario.etl_service, "procesar_archivo", procesar)
    aplicacion = FastAPI()
    aplicacion.include_router(inventario.router, prefix="/api/v1")
    aplicacion.dependency_overrides[usuario_actual] = lambda: {
        "id": 9,
        "rol": "admin",
        "permisos": ["catalogos:ingestar"],
    }
    return TestClient(aplicacion)


@pytest.mark.parametrize(
    ("nombre", "contenido", "fragmento"),
    [
        ("roto.pdf", b"%PDF-1.4 basura", "No se pudo abrir el PDF"),
        ("roto.xlsx", b"no es un zip", "danado"),
        ("roto.docx", b"no es un zip", "danado"),
        ("roto.txt", b"\xff\xfeCodigo;Nombre;Precio", "UTF-8"),
    ],
)
def test_archivos_corruptos_se_rechazan_con_mensaje_claro(nombre, contenido, fragmento):
    resultado = etl_service.extraer_catalogo_en_memoria(nombre, contenido)

    assert resultado["estado"] == "error"
    assert resultado["filas_ok"] == 0
    assert fragmento in resultado["detalle"]


def test_un_formato_no_permitido_se_rechaza_sin_leer_el_contenido():
    resultado = etl_service.extraer_catalogo_en_memoria(
        "precios.csv", b"codigo,nombre,precio\nSKU-1,Martillo,10\n"
    )

    assert resultado["estado"] == "rechazado"
    assert "Formato no permitido" in resultado["detalle"]


@pytest.mark.parametrize(
    ("cabecera", "faltante"),
    [
        ("Codigo;Precio", "nombre"),
        ("Nombre;Precio", "codigo"),
        ("Codigo;Nombre", "precio"),
    ],
)
def test_una_cabecera_incompleta_indica_la_columna_que_falta(cabecera, faltante):
    contenido = f"{cabecera}\nSKU-1;Martillo;12,50\n".encode()

    resultado = etl_service.extraer_catalogo_en_memoria("incompleto.txt", contenido)

    assert resultado["estado"] == "error"
    assert "columnas obligatorias" in resultado["detalle"]
    assert faltante in resultado["detalle"]


def test_un_precio_ilegible_no_borra_las_filas_validas():
    contenido = (
        "Codigo;Nombre;Precio\n"
        "SKU-1;Martillo;12,50\n"
        "SKU-2;Taladro;NO_ES_PRECIO\n"
    ).encode()

    resultado = etl_service.extraer_catalogo_en_memoria("mixto.txt", contenido)

    assert resultado["estado"] == "parcial"
    assert resultado["filas_ok"] == 1
    assert resultado["filas_error"] == 1
    assert [producto["codigo"] for producto in resultado["productos"]] == ["SKU-1"]
    assert "Fila 3: Precio invalido" in resultado["detalle"]


def test_un_archivo_que_supera_el_limite_de_filas_se_rechaza(monkeypatch):
    monkeypatch.setattr(etl_service, "MAX_FILAS_ARCHIVO", 2)
    contenido = (
        "Codigo;Nombre;Precio\n"
        "SKU-1;Martillo;12,50\n"
        "SKU-2;Taladro;85,00\n"
        "SKU-3;Sierra;45,00\n"
    ).encode()

    resultado = etl_service.extraer_catalogo_en_memoria("largo.txt", contenido)

    assert resultado["estado"] == "error"
    assert "maximo de 2 filas" in resultado["detalle"]


def test_un_archivo_que_supera_el_limite_de_tamano_se_rechaza(monkeypatch):
    monkeypatch.setattr(etl_service, "MAX_ARCHIVO_BYTES", 10)

    resultado = etl_service.extraer_catalogo_en_memoria(
        "grande.txt", b"Codigo;Nombre;Precio\nSKU-1;Martillo;12,50\n"
    )

    assert resultado["estado"] == "rechazado"
    assert "supera el limite" in resultado["detalle"]


def test_un_archivo_vacio_se_rechaza():
    resultado = etl_service.extraer_catalogo_en_memoria("vacio.txt", b"")

    assert resultado["estado"] == "error"
    assert "vacio" in resultado["detalle"].lower()


def test_el_lote_continua_cuando_un_archivo_falla(monkeypatch):
    cliente = _procesar_dos_archivos(monkeypatch)

    respuesta = cliente.post(
        "/api/v1/inventario/ingesta",
        files=[
            ("archivos", ("roto.csv", b"a,b,c", "text/csv")),
            (
                "archivos",
                (
                    "bueno.txt",
                    "Codigo;Nombre;Precio\nSKU-1;Martillo;12,50\n".encode(),
                    "text/plain",
                ),
            ),
        ],
        data={
            "metadatos_catalogo": json.dumps(
                [
                    METADATOS,
                    {
                        "proveedor": "Otro proveedor",
                        "vendedor": "Otro vendedor",
                        "moneda": "VES",
                    },
                ]
            )
        },
    )

    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["total_archivos"] == 2
    assert cuerpo["archivos_rechazados"] == 1
    assert cuerpo["archivos_ok"] == 1
    assert [resultado["estado"] for resultado in cuerpo["resultados"]] == [
        "rechazado",
        "ok",
    ]
    assert cuerpo["resultados"][0]["detalle"]
    assert cuerpo["resultados"][1]["filas_ok"] == 1
