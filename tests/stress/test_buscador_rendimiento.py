"""Medicion opt-in de la latencia del Buscador Comercial con ~8.000 productos.

Ejecucion explicita:

    PowerShell:
    $env:PRUEBA_RENDIMIENTO='1'
    venv\\Scripts\\python.exe -m pytest tests\\stress\\test_buscador_rendimiento.py -q -s

La prueba usa la base desechable de la sesion de pruebas y mide la consulta SQL
real y el endpoint HTTP completo. El objetivo de la Semana 5 es que el p95 de
ambas mediciones quede por debajo de 100 ms.
"""

from __future__ import annotations

import math
import os
import statistics
import time

import pytest
from psycopg2.extras import execute_values

from app.models import inventario as inventario_model
from tests.datos_buscador import CONSULTAS_LATENCIA, construir_catalogo_escala

pytestmark = pytest.mark.skipif(
    os.getenv("PRUEBA_RENDIMIENTO") != "1",
    reason="Defina PRUEBA_RENDIMIENTO=1 para medir la latencia del buscador",
)

PRODUCTOS_MEDICION = 8_000


@pytest.fixture(scope="module")
def catalogo_escala(conexion_rag_limpieza):
    """Carga 8.000 fichas en la base desechable y deja el indice actualizado."""
    productos = construir_catalogo_escala(PRODUCTOS_MEDICION)

    with conexion_rag_limpieza.cursor() as cursor:
        cursor.execute(
            "TRUNCATE productos, archivos_subidos RESTART IDENTITY CASCADE"
        )
        cursor.execute(
            """
            INSERT INTO archivos_subidos (nombre, tipo, estado, filas_ok)
            VALUES ('rendimiento.pdf', 'medicion', 'ok', %s)
            RETURNING id_archivo
            """,
            (len(productos),),
        )
        id_archivo = cursor.fetchone()[0]

        categorias: dict[str, int] = {}
        proveedores: dict[str, int] = {}
        for producto in productos:
            if producto.categoria not in categorias:
                cursor.execute(
                    "INSERT INTO categoria (nombre) VALUES (%s) RETURNING id_categoria",
                    (producto.categoria,),
                )
                categorias[producto.categoria] = cursor.fetchone()[0]
            if producto.proveedor not in proveedores:
                cursor.execute(
                    "INSERT INTO proveedores (nombre) VALUES (%s) RETURNING id_proveedores",
                    (producto.proveedor,),
                )
                proveedores[producto.proveedor] = cursor.fetchone()[0]

        execute_values(
            cursor,
            """
            INSERT INTO productos
                (codigo, nombre, marca, precio, descripcion, presentacion,
                 stock, id_categoria, id_proveedor, id_archivo)
            VALUES %s
            """,
            [
                (
                    producto.codigo,
                    producto.nombre,
                    producto.marca,
                    producto.precio,
                    producto.descripcion or None,
                    producto.presentacion or None,
                    producto.stock,
                    categorias[producto.categoria],
                    proveedores[producto.proveedor],
                    id_archivo,
                )
                for producto in productos
            ],
            page_size=500,
        )
        cursor.execute("ANALYZE productos")

    return productos


def _percentil(valores: list[float], proporcion: float) -> float:
    ordenados = sorted(valores)
    posicion = (len(ordenados) - 1) * proporcion
    inferior = math.floor(posicion)
    superior = math.ceil(posicion)
    if inferior == superior:
        return ordenados[inferior]
    peso = posicion - inferior
    return ordenados[inferior] * (1 - peso) + ordenados[superior] * peso


def _resumen(valores: list[float]) -> dict[str, float]:
    return {
        "n": len(valores),
        "min": min(valores),
        "p50": _percentil(valores, 0.50),
        "p95": _percentil(valores, 0.95),
        "p99": _percentil(valores, 0.99),
        "max": max(valores),
        "media": statistics.fmean(valores),
    }


def _imprimir(titulo: str, por_consulta: dict[str, list[float]], total: list[float]) -> None:
    print(f"\n### {titulo}\n")
    print("| Consulta | N | Min | p50 | p95 | p99 | Max |")
    print("|---|---:|---:|---:|---:|---:|---:|")
    for consulta, valores in por_consulta.items():
        resumen = _resumen(valores)
        print(
            f"| `{consulta}` | {resumen['n']} | {resumen['min']:.2f} | "
            f"{resumen['p50']:.2f} | {resumen['p95']:.2f} | "
            f"{resumen['p99']:.2f} | {resumen['max']:.2f} |"
        )
    resumen = _resumen(total)
    print(
        f"| **Todas** | {resumen['n']} | **{resumen['min']:.2f}** | "
        f"**{resumen['p50']:.2f}** | **{resumen['p95']:.2f}** | "
        f"**{resumen['p99']:.2f}** | **{resumen['max']:.2f}** |"
    )
    print("\nTiempos en milisegundos.")


def test_latencia_del_buscador_por_debajo_de_100ms(
    cliente, crear_cuenta, token_de, catalogo_escala
):
    repeticiones = int(os.getenv("PRUEBA_RENDIMIENTO_REPETICIONES", "20"))
    assert len(catalogo_escala) == PRODUCTOS_MEDICION

    # --- Consulta SQL directa (modelo) ---
    for consulta in CONSULTAS_LATENCIA:
        for _ in range(3):
            inventario_model.buscar_productos_fulltext(
                consulta, 10, 0, None, "asc"
            )

    latencias_sql: dict[str, list[float]] = {}
    todas_sql: list[float] = []
    for consulta in CONSULTAS_LATENCIA:
        valores = []
        for _ in range(repeticiones):
            inicio = time.perf_counter()
            inventario_model.buscar_productos_fulltext(
                consulta, 10, 0, None, "asc"
            )
            valores.append((time.perf_counter() - inicio) * 1000)
        latencias_sql[consulta] = valores
        todas_sql.extend(valores)

    # --- Endpoint HTTP completo (autenticacion, validacion y auditoria) ---
    cuenta = crear_cuenta(usuario="rendimiento")
    token = token_de(cuenta)
    encabezados = {"Authorization": f"Bearer {token}"}
    for consulta in CONSULTAS_LATENCIA:
        for _ in range(3):
            respuesta = cliente.get(
                "/api/v1/inventario/busqueda",
                params={"consulta": consulta, "limite": 10},
                headers=encabezados,
            )
            assert respuesta.status_code == 200, respuesta.text

    latencias_http: dict[str, list[float]] = {}
    todas_http: list[float] = []
    for consulta in CONSULTAS_LATENCIA:
        valores = []
        for _ in range(max(5, repeticiones // 2)):
            inicio = time.perf_counter()
            respuesta = cliente.get(
                "/api/v1/inventario/busqueda",
                params={"consulta": consulta, "limite": 10},
                headers=encabezados,
            )
            valores.append((time.perf_counter() - inicio) * 1000)
            assert respuesta.status_code == 200, respuesta.text
        latencias_http[consulta] = valores
        todas_http.extend(valores)

    print(
        f"\nProductos: {PRODUCTOS_MEDICION}; "
        f"repeticiones SQL: {repeticiones}; "
        f"repeticiones HTTP: {max(5, repeticiones // 2)}"
    )
    _imprimir("Consulta SQL", latencias_sql, todas_sql)
    _imprimir("Endpoint HTTP", latencias_http, todas_http)

    resumen_sql = _resumen(todas_sql)
    resumen_http = _resumen(todas_http)
    assert resumen_sql["p95"] < 100, (
        f"p95 SQL {resumen_sql['p95']:.2f} ms supera el objetivo de 100 ms"
    )
    assert resumen_http["p95"] < 100, (
        f"p95 HTTP {resumen_http['p95']:.2f} ms supera el objetivo de 100 ms"
    )
