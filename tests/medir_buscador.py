"""Medidor reproducible de relevancia y latencia del Buscador Comercial.

El medidor crea un esquema temporal en PostgreSQL (``medicion_buscador_*``)
con las mismas columnas e indices que usa la busqueda real, siembra el catalogo
representativo y ejecuta la funcion ``buscar_productos_fulltext`` de la
aplicacion. No toca las tablas de desarrollo ni necesita usuarios ni JWT.

Uso:

    python tests/medir_buscador.py --dsn "postgresql://admin:clave@localhost:5432/ferreteria_rag"
    python tests/medir_buscador.py --usar-catalogos --productos 8000

Si no se indica ``--dsn`` se usa ``PRUEBA_BUSCADOR_DSN`` o ``DATABASE_URL_RAG``.
Al terminar imprime un informe Markdown y elimina el esquema temporal.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import platform
import statistics
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, urlsplit, urlunsplit

import psycopg2
from psycopg2 import sql
from psycopg2.extras import execute_values

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from tests.datos_buscador import (  # noqa: E402
    CONSULTAS_LATENCIA,
    CONSULTAS_REPRESENTATIVAS,
    PRODUCTOS_REPRESENTATIVOS,
    ProductoPrueba,
    construir_catalogo_escala,
)

_ESQUEMA_DDL = """
CREATE TABLE categoria (
    id_categoria SERIAL PRIMARY KEY,
    nombre VARCHAR(100) NOT NULL UNIQUE,
    id_padre INT,
    sinonimos TEXT,
    CONSTRAINT fk_categoria_padre
        FOREIGN KEY (id_padre) REFERENCES categoria(id_categoria)
        ON DELETE SET NULL
);

CREATE TABLE proveedores (
    id_proveedores SERIAL PRIMARY KEY,
    nombre VARCHAR(255) NOT NULL,
    rif VARCHAR(20),
    direccion TEXT,
    telefono VARCHAR(40),
    correo VARCHAR(255),
    vendedor VARCHAR(255),
    telefono_vendedor VARCHAR(40),
    correo_vendedor VARCHAR(255),
    moneda CHAR(3) NOT NULL DEFAULT 'USD',
    plazo_entrega_dias SMALLINT,
    activo BOOLEAN NOT NULL DEFAULT TRUE,
    actualizado_en TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE archivos_subidos (
    id_archivo SERIAL PRIMARY KEY,
    nombre VARCHAR(255) NOT NULL,
    tipo VARCHAR(100) NOT NULL,
    fecha_de_subida TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    ruta TEXT,
    hash_sha256 CHAR(64),
    tamano_bytes BIGINT NOT NULL DEFAULT 0,
    estado VARCHAR(20) NOT NULL DEFAULT 'ok',
    filas_ok INT NOT NULL DEFAULT 0,
    filas_error INT NOT NULL DEFAULT 0,
    detalle TEXT,
    id_usuario INT,
    id_proveedor INT,
    vendedor_nombre VARCHAR(255),
    vendedor_telefono VARCHAR(40),
    vendedor_correo VARCHAR(255),
    moneda CHAR(3) NOT NULL DEFAULT 'USD',
    nota_proveedor TEXT,
    observacion_comercial TEXT,
    terminado_en TIMESTAMPTZ
);

CREATE TABLE productos (
    id SERIAL PRIMARY KEY,
    id_archivo INT,
    id_proveedor INT,
    id_categoria INT,
    codigo VARCHAR(50) UNIQUE,
    codigo_interno VARCHAR(50),
    nombre VARCHAR(255) NOT NULL,
    marca VARCHAR(100),
    precio NUMERIC(10, 2) NOT NULL CHECK (precio >= 0),
    moneda CHAR(3) NOT NULL DEFAULT 'USD',
    IVA NUMERIC(5, 2) NOT NULL DEFAULT 16.00 CHECK (IVA = 16.00),
    descuentos NUMERIC(10, 2) NOT NULL DEFAULT 0.00 CHECK (descuentos >= 0),
    descripcion TEXT,
    unidad_medida VARCHAR(30),
    presentacion VARCHAR(120),
    stock INT NOT NULL DEFAULT 0 CHECK (stock >= 0),
    punto_reorden INT,
    observacion_comercial TEXT,
    ubicacion VARCHAR(80),
    activo BOOLEAN NOT NULL DEFAULT TRUE,
    actualizado_en TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    texto_busqueda tsvector
        GENERATED ALWAYS AS (
            setweight(
                to_tsvector('spanish'::regconfig, coalesce(nombre, '')),
                'A'
            ) ||
            setweight(
                to_tsvector(
                    'spanish'::regconfig,
                    coalesce(codigo, '') || ' ' ||
                    coalesce(codigo_interno, '') || ' ' ||
                    coalesce(marca, '')
                ),
                'B'
            ) ||
            setweight(
                to_tsvector(
                    'spanish'::regconfig,
                    coalesce(presentacion, '') || ' ' ||
                    coalesce(unidad_medida, '')
                ),
                'C'
            ) ||
            setweight(
                to_tsvector(
                    'spanish'::regconfig,
                    coalesce(descripcion, '') || ' ' ||
                    coalesce(ubicacion, '')
                ),
                'D'
            )
        ) STORED,
    CONSTRAINT fk_productos_archivo
        FOREIGN KEY (id_archivo) REFERENCES archivos_subidos(id_archivo)
        ON DELETE SET NULL,
    CONSTRAINT fk_productos_proveedor
        FOREIGN KEY (id_proveedor) REFERENCES proveedores(id_proveedores)
        ON DELETE SET NULL,
    CONSTRAINT fk_productos_categoria
        FOREIGN KEY (id_categoria) REFERENCES categoria(id_categoria)
        ON DELETE SET NULL
);

CREATE INDEX idx_productos_texto_busqueda
    ON productos USING gin (texto_busqueda);
CREATE INDEX idx_productos_codigo_trgm
    ON productos USING gin (codigo gin_trgm_ops);
CREATE INDEX idx_proveedores_nombre_trgm
    ON proveedores USING gin (nombre gin_trgm_ops);
CREATE INDEX idx_categoria_nombre_trgm
    ON categoria USING gin (nombre gin_trgm_ops);
"""


def _dsn_con_esquema(dsn: str, esquema: str) -> str:
    """Devuelve el DSN con ``search_path`` apuntando al esquema temporal."""
    partes = urlsplit(dsn)
    opciones = quote(f"-csearch_path={esquema},public", safe="")
    consulta = f"{partes.query}&options={opciones}" if partes.query else f"options={opciones}"
    return urlunsplit(
        (partes.scheme, partes.netloc, partes.path, consulta, partes.fragment)
    )


def _percentil(valores: list[float], proporcion: float) -> float:
    if not valores:
        return 0.0
    ordenados = sorted(valores)
    posicion = (len(ordenados) - 1) * proporcion
    inferior = math.floor(posicion)
    superior = math.ceil(posicion)
    if inferior == superior:
        return ordenados[inferior]
    peso = posicion - inferior
    return ordenados[inferior] * (1 - peso) + ordenados[superior] * peso


def _resumen_latencias(valores: list[float]) -> dict[str, float]:
    return {
        "n": len(valores),
        "min": min(valores),
        "p50": _percentil(valores, 0.50),
        "p95": _percentil(valores, 0.95),
        "p99": _percentil(valores, 0.99),
        "max": max(valores),
        "media": statistics.fmean(valores),
    }


def _crear_esquema(conexion, esquema: str) -> None:
    with conexion.cursor() as cursor:
        cursor.execute(
            sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                sql.Identifier(esquema)
            )
        )
        cursor.execute(
            sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(esquema))
        )
        cursor.execute(
            sql.SQL("SET search_path TO {}, public").format(
                sql.Identifier(esquema)
            )
        )
        # La extension vive en ``public``: si se instalara en el esquema de
        # medicion, el DROP SCHEMA CASCADE de la proxima corrida la borraria.
        cursor.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm WITH SCHEMA public")
        cursor.execute(_ESQUEMA_DDL)


def _insertar_productos(conexion, esquema: str, productos: list[ProductoPrueba]) -> int:
    """Inserta categorias, proveedores y productos; devuelve cuantas filas creo."""
    with conexion.cursor() as cursor:
        cursor.execute(
            sql.SQL("SET search_path TO {}, public").format(
                sql.Identifier(esquema)
            )
        )
        cursor.execute(
            """
            INSERT INTO archivos_subidos (nombre, tipo, estado, filas_ok)
            VALUES ('medicion-buscador.pdf', 'medicion', 'ok', %s)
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
                    "SELECT id_categoria FROM categoria WHERE nombre = %s",
                    (producto.categoria,),
                )
                fila = cursor.fetchone()
                if fila:
                    categorias[producto.categoria] = fila[0]
                else:
                    cursor.execute(
                        "INSERT INTO categoria (nombre) VALUES (%s) "
                        "RETURNING id_categoria",
                        (producto.categoria,),
                    )
                    categorias[producto.categoria] = cursor.fetchone()[0]
            if producto.proveedor not in proveedores:
                cursor.execute(
                    "SELECT id_proveedores FROM proveedores WHERE LOWER(nombre) = LOWER(%s)",
                    (producto.proveedor,),
                )
                fila = cursor.fetchone()
                if fila:
                    proveedores[producto.proveedor] = fila[0]
                else:
                    cursor.execute(
                        """
                        INSERT INTO proveedores
                            (nombre, telefono, vendedor, telefono_vendedor)
                        VALUES (%s, %s, %s, %s)
                        RETURNING id_proveedores
                        """,
                        (
                            producto.proveedor,
                            "+58-212-555-0101",
                            "Vendedor de prueba",
                            "+58-412-555-0101",
                        ),
                    )
                    proveedores[producto.proveedor] = cursor.fetchone()[0]

        filas = [
            (
                producto.codigo,
                producto.nombre[:255],
                producto.marca[:100] if producto.marca else None,
                producto.precio,
                producto.descripcion or None,
                producto.presentacion[:120] if producto.presentacion else None,
                producto.stock,
                categorias[producto.categoria],
                proveedores[producto.proveedor],
                id_archivo,
            )
            for producto in productos
        ]
        execute_values(
            cursor,
            """
            INSERT INTO productos
                (codigo, nombre, marca, precio, descripcion, presentacion,
                 stock, id_categoria, id_proveedor, id_archivo)
            VALUES %s
            """,
            filas,
            page_size=500,
        )
        return len(productos)


def _cargar_productos_reales() -> list[ProductoPrueba]:
    """Extrae los productos de los catalogos reales con el ETL local."""
    from app.services import etl_service

    catalogo: list[ProductoPrueba] = []
    for archivo in sorted((RAIZ / "catalogos_de_prueba").glob("*.pdf")):
        print(f"  Extrayendo {archivo.name}...", file=sys.stderr, flush=True)
        try:
            resultado = etl_service.extraer_catalogo_en_memoria(
                archivo.name, archivo.read_bytes()
            )
        except Exception as exc:  # noqa: BLE001 - la medicion continua con el resto
            print(f"  Se omite {archivo.name}: {exc}", file=sys.stderr)
            continue
        for producto in resultado.get("productos", []):
            nombre = str(producto.get("nombre") or "").strip()
            try:
                precio = float(producto.get("precio") or 0)
            except (TypeError, ValueError):
                continue
            if len(nombre) < 3 or precio <= 0:
                continue
            catalogo.append(
                ProductoPrueba(
                    codigo=f"REAL-{len(catalogo) + 1:06d}",
                    nombre=nombre,
                    marca=str(producto.get("marca") or archivo.stem),
                    categoria="Catalogo real",
                    proveedor=archivo.stem[:255],
                    precio=producto["precio"],
                    descripcion=str(producto.get("descripcion") or ""),
                    presentacion=str(producto.get("presentacion") or ""),
                )
            )
    return catalogo


def _medir_relevancia(buscar, limite: int | None = None) -> list[dict]:
    resultados = []
    for consulta in CONSULTAS_REPRESENTATIVAS:
        limite_efectivo = limite or consulta.limite
        filas, total = buscar(
            consulta.consulta, limite_efectivo, 0, None, "asc"
        )
        codigos = [fila["codigo"] for fila in filas]
        posicion = next(
            (
                indice + 1
                for indice, codigo in enumerate(codigos)
                if codigo in consulta.esperados
            ),
            None,
        )
        if consulta.caso == "sin_resultados":
            acierto = total == 0
            estado = "correcto (vacio)" if acierto else "devolvio resultados"
        else:
            acierto = posicion is not None
            estado = "acierto" if acierto else "sin coincidencia"
        resultados.append(
            {
                "caso": consulta.caso,
                "consulta": consulta.consulta,
                "esperados": list(consulta.esperados),
                "limite": limite_efectivo,
                "posicion": posicion,
                "total": total,
                "primeros": codigos[:5],
                "acierto": acierto,
                "estado": estado,
                "nota": consulta.nota,
            }
        )
    return resultados


def _medir_latencias(buscar, consultas, repeticiones: int) -> tuple[list[float], dict[str, list[float]]]:
    for consulta in consultas:
        for _ in range(3):
            buscar(consulta, 10, 0, None, "asc")

    todas: list[float] = []
    por_consulta: dict[str, list[float]] = {}
    for consulta in consultas:
        valores = []
        for _ in range(repeticiones):
            inicio = time.perf_counter()
            buscar(consulta, 10, 0, None, "asc")
            valores.append((time.perf_counter() - inicio) * 1000)
        por_consulta[consulta] = valores
        todas.extend(valores)
    return todas, por_consulta


def _crear_cliente_http():
    """Mini aplicacion con la ruta real, sin login ni auditoria."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.api.deps import usuario_actual
    from app.api.v1 import inventario

    aplicacion = FastAPI()
    aplicacion.include_router(inventario.router, prefix="/api/v1")
    aplicacion.dependency_overrides[usuario_actual] = lambda: {
        "id": 1,
        "rol": "admin",
    }
    inventario.registrar_evento = lambda *_args, **_kwargs: None
    return TestClient(aplicacion)


def _medir_endpoint(cliente, consultas, repeticiones: int) -> tuple[list[float], dict[str, list[float]]]:
    for consulta in consultas:
        for _ in range(3):
            respuesta = cliente.get(
                "/api/v1/inventario/busqueda",
                params={"consulta": consulta, "limite": 10},
            )
            assert respuesta.status_code == 200, respuesta.text

    todas: list[float] = []
    por_consulta: dict[str, list[float]] = {}
    for consulta in consultas:
        valores = []
        for _ in range(repeticiones):
            inicio = time.perf_counter()
            respuesta = cliente.get(
                "/api/v1/inventario/busqueda",
                params={"consulta": consulta, "limite": 10},
            )
            valores.append((time.perf_counter() - inicio) * 1000)
            assert respuesta.status_code == 200, respuesta.text
        por_consulta[consulta] = valores
        todas.extend(valores)
    return todas, por_consulta


def _entorno(conexion, total_productos: int) -> dict[str, str]:
    datos = {
        "Fecha": datetime.now().astimezone().isoformat(timespec="seconds"),
        "Sistema": platform.platform(),
        "Procesador": platform.processor() or "no reportado",
        "Nucleos": str(os.cpu_count() or 0),
        "Python": platform.python_version(),
        "Productos medidos": f"{total_productos:,}".replace(",", "."),
    }
    with conexion.cursor() as cursor:
        for etiqueta, consulta in (
            ("PostgreSQL", "SELECT version()"),
            ("shared_buffers", "SHOW shared_buffers"),
            ("work_mem", "SHOW work_mem"),
            ("jit", "SHOW jit"),
            (
                "Tamano productos",
                "SELECT pg_size_pretty(pg_total_relation_size('productos'))",
            ),
            (
                "Indice FTS",
                "SELECT pg_size_pretty(pg_relation_size('idx_productos_texto_busqueda'))",
            ),
        ):
            cursor.execute(consulta)
            datos[etiqueta] = str(cursor.fetchone()[0])
    return datos


def _tabla(cabeceras: list[str], filas: list[list[str]]) -> str:
    lineas = [
        "| " + " | ".join(cabeceras) + " |",
        "|" + "|".join("---" for _ in cabeceras) + "|",
    ]
    lineas.extend("| " + " | ".join(fila) + " |" for fila in filas)
    return "\n".join(lineas)


def _imprimir_informe(
    entorno: dict[str, str],
    relevancia: list[dict],
    latencia_sql: list[float],
    latencia_sql_por_consulta: dict[str, list[float]],
    latencia_http: list[float],
    latencia_http_por_consulta: dict[str, list[float]],
    repeticiones: int,
) -> None:
    print("\n# Medicion del Buscador Comercial\n")
    print("## Entorno\n")
    print(_tabla(["Dato", "Valor"], [[k, v] for k, v in entorno.items()]))

    print("\n## Relevancia\n")
    filas = [
        [
            item["caso"],
            f"`{item['consulta']}`",
            ", ".join(item["esperados"]) or "-",
            str(item["posicion"] or "-"),
            str(item["total"]),
            str(item["limite"]),
            item["estado"],
        ]
        for item in relevancia
    ]
    print(
        _tabla(
            ["Caso", "Consulta", "Esperado", "Posicion", "Total", "Limite", "Estado"],
            filas,
        )
    )
    print(
        "\nLa posicion es 1-based dentro de la ventana consultada; si es mayor "
        "que el limite, el producto existe pero cae fuera de la pagina."
    )

    print("\n### Resumen por caso\n")
    casos: dict[str, list[dict]] = {}
    for item in relevancia:
        casos.setdefault(item["caso"], []).append(item)
    resumen = []
    for caso, items in casos.items():
        aciertos = sum(1 for item in items if item["acierto"])
        resumen.append(
            [caso, str(aciertos), str(len(items)), f"{aciertos / len(items):.0%}"]
        )
    print(_tabla(["Caso", "Aciertos", "Consultas", "Tasa"], resumen))

    print("\n## Latencia de la consulta SQL\n")
    filas = [
        [
            consulta,
            str(repeticiones),
            f"{resumen_consulta['min']:.2f}",
            f"{resumen_consulta['p50']:.2f}",
            f"{resumen_consulta['p95']:.2f}",
            f"{resumen_consulta['p99']:.2f}",
            f"{resumen_consulta['max']:.2f}",
        ]
        for consulta, resumen_consulta in (
            (consulta, _resumen_latencias(valores))
            for consulta, valores in latencia_sql_por_consulta.items()
        )
    ]
    general = _resumen_latencias(latencia_sql)
    filas.append(
        [
            "**Todas**",
            str(general["n"]),
            f"**{general['min']:.2f}**",
            f"**{general['p50']:.2f}**",
            f"**{general['p95']:.2f}**",
            f"**{general['p99']:.2f}**",
            f"**{general['max']:.2f}**",
        ]
    )
    print(_tabla(["Consulta", "N", "Min", "p50", "p95", "p99", "Max"], filas))
    print("\nTiempos en milisegundos.")

    print("\n## Latencia del endpoint en proceso\n")
    filas = []
    for consulta, valores in latencia_http_por_consulta.items():
        resumen_consulta = _resumen_latencias(valores)
        filas.append(
            [
                consulta,
                str(resumen_consulta["n"]),
                f"{resumen_consulta['p50']:.2f}",
                f"{resumen_consulta['p95']:.2f}",
                f"{resumen_consulta['max']:.2f}",
            ]
        )
    general_http = _resumen_latencias(latencia_http)
    filas.append(
        [
            "**Todas**",
            str(general_http["n"]),
            f"**{general_http['p50']:.2f}**",
            f"**{general_http['p95']:.2f}**",
            f"**{general_http['max']:.2f}**",
        ]
    )
    print(_tabla(["Consulta", "N", "p50", "p95", "Max"], filas))
    print(
        "\nEl endpoint se mide con TestClient sobre la ruta real, sin login ni "
        "auditoria; el tiempo incluye validacion, consulta y serializacion."
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dsn",
        default=os.getenv("PRUEBA_BUSCADOR_DSN")
        or os.getenv("DATABASE_URL_RAG")
        or "",
        help="Cadena de conexion a PostgreSQL con permiso para crear un esquema",
    )
    parser.add_argument(
        "--productos",
        type=int,
        default=8_000,
        help="Cantidad total de productos para la medicion de latencia",
    )
    parser.add_argument(
        "--repeticiones",
        type=int,
        default=30,
        help="Ejecuciones por consulta en la medicion de latencia",
    )
    parser.add_argument(
        "--usar-catalogos",
        action="store_true",
        help="Extrae los catalogos reales de catalogos_de_prueba/ antes de medir",
    )
    parser.add_argument(
        "--limite-relevancia",
        type=int,
        default=None,
        help=(
            "Filas que se revisan por consulta de relevancia; por defecto se "
            "usa el limite de cada consulta y se evalua la primera pagina"
        ),
    )
    parser.add_argument(
        "--json",
        default="",
        help="Ruta opcional donde guardar los resultados en JSON",
    )
    args = parser.parse_args(argv)

    if not args.dsn:
        parser.error(
            "Indique --dsn o defina PRUEBA_BUSCADOR_DSN / DATABASE_URL_RAG"
        )
    if args.productos <= 0:
        parser.error("--productos debe ser mayor que cero")
    if args.repeticiones <= 0:
        parser.error("--repeticiones debe ser mayor que cero")
    if args.limite_relevancia is not None and args.limite_relevancia <= 0:
        parser.error("--limite-relevancia debe ser mayor que cero")

    esquema = f"medicion_buscador_{uuid.uuid4().hex[:8]}"
    conexion = psycopg2.connect(args.dsn, connect_timeout=5)
    conexion.autocommit = True
    dsn_medicion = _dsn_con_esquema(args.dsn, esquema)
    os.environ["DATABASE_URL_RAG"] = dsn_medicion
    os.environ.setdefault("DATABASE_URL_USUARIOS", dsn_medicion)
    os.environ.setdefault("JWT_SECRET", "medicion-local-" + "x" * 32)

    try:
        print(f"Preparando esquema {esquema}...", file=sys.stderr)
        _crear_esquema(conexion, esquema)

        base = list(PRODUCTOS_REPRESENTATIVOS)
        if args.usar_catalogos:
            print("Extrayendo productos reales...", file=sys.stderr)
            base = _cargar_productos_reales() or base
            # Se conservan las fichas curadas para que las consultas de
            # relevancia sigan teniendo un resultado esperado conocido.
            codigos = {producto.codigo for producto in base}
            base.extend(
                producto
                for producto in PRODUCTOS_REPRESENTATIVOS
                if producto.codigo not in codigos
            )

        _insertar_productos(conexion, esquema, base)

        from app.db.session import cerrar_pools
        from app.models import inventario as inventario_model

        buscar = inventario_model.buscar_productos_fulltext

        faltan = max(0, args.productos - len(base))
        if faltan:
            print(f"Ampliando la muestra con {faltan} variantes...", file=sys.stderr)
            generado = construir_catalogo_escala(args.productos)
            _insertar_productos(
                conexion,
                esquema,
                generado[len(base): len(base) + faltan],
            )

        with conexion.cursor() as cursor:
            cursor.execute(
                sql.SQL("SET search_path TO {}, public").format(
                    sql.Identifier(esquema)
                )
            )
            cursor.execute("ANALYZE productos")
            cursor.execute("SELECT COUNT(*) FROM productos")
            total_productos = cursor.fetchone()[0]

        # La relevancia se mide despues de cargar la muestra completa para que
        # el ranking compita contra el mismo catalogo que la latencia.
        relevancia = _medir_relevancia(buscar, args.limite_relevancia)

        entorno = _entorno(conexion, total_productos)
        print("Midiendo la consulta SQL...", file=sys.stderr)
        latencia_sql, latencia_sql_por_consulta = _medir_latencias(
            buscar, CONSULTAS_LATENCIA, args.repeticiones
        )

        print("Midiendo el endpoint...", file=sys.stderr)
        cliente = _crear_cliente_http()
        latencia_http, latencia_http_por_consulta = _medir_endpoint(
            cliente, CONSULTAS_LATENCIA, max(5, args.repeticiones // 3)
        )

        _imprimir_informe(
            entorno,
            relevancia,
            latencia_sql,
            latencia_sql_por_consulta,
            latencia_http,
            latencia_http_por_consulta,
            args.repeticiones,
        )

        if args.json:
            salida = {
                "entorno": entorno,
                "limite_relevancia": args.limite_relevancia,
                "relevancia": relevancia,
                "latencia_sql": {
                    "general": _resumen_latencias(latencia_sql),
                    "por_consulta": {
                        consulta: _resumen_latencias(valores)
                        for consulta, valores in latencia_sql_por_consulta.items()
                    },
                },
                "latencia_endpoint": {
                    "general": _resumen_latencias(latencia_http),
                    "por_consulta": {
                        consulta: _resumen_latencias(valores)
                        for consulta, valores in latencia_http_por_consulta.items()
                    },
                },
            }
            Path(args.json).write_text(
                json.dumps(salida, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            print(f"\nJSON guardado en {args.json}", file=sys.stderr)

        cerrar_pools()
    finally:
        try:
            with conexion.cursor() as cursor:
                cursor.execute(
                    sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                        sql.Identifier(esquema)
                    )
                )
        finally:
            conexion.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
