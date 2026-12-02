"""Medidor reproducible de latencia del chat y los reportes DBISAM.

Lee la copia DBISAM configurada en ``DBISAM_DATA_PATH`` (o ``--datos``) en
modo solo lectura y mide:

- La primera respuesta del chat tras arrancar (catalogo en frio).
- Consultas de inventario del chat sobre la cache de catalogo.
- Consultas de ventas del chat (``SOperacionInv`` + ``SDetalleVenta``).
- El reporte de estadisticas de ventas que usa ``/estadisticas-ventas``.
- Las exportaciones XLSX del chat.

No se conecta a PostgreSQL, no crea esquemas y no escribe en la copia DBISAM.
El medidor solo informa; no modifica datos ni cambia la configuracion de la
aplicacion.

Uso:

    python tests/medir_chat_dbisam.py
    python tests/medir_chat_dbisam.py --datos "C:/copia/Data" --repeticiones 10
    python tests/medir_chat_dbisam.py --json medicion.json --salida informe.md

Si no se indica ``--datos`` se usa ``DBISAM_DATA_PATH`` del entorno o del
archivo ``.env`` del proyecto.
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
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from app.services import (  # noqa: E402
    chat_dbisam,
    chat_exportaciones,
    estadisticas_ventas,
)

TABLAS_MEDIDAS = (
    "Sinventario.dat",
    "SinvDep.dat",
    "Scategoria.dat",
    "SOperacionInv.dat",
    "SDetalleVenta.dat",
    "Anulaciones/SOperacionInv.dat",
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


def _tabla(cabeceras: list[str], filas: list[list[str]]) -> str:
    lineas = [
        "| " + " | ".join(cabeceras) + " |",
        "|" + "|".join("---" for _ in cabeceras) + "|",
    ]
    lineas.extend("| " + " | ".join(fila) + " |" for fila in filas)
    return "\n".join(lineas)


def _ruta_datos(valor: str) -> Path:
    ruta = Path(valor.strip().strip('"').strip("'")).expanduser()
    if not ruta.is_absolute():
        ruta = (RAIZ / ruta).resolve()
    return ruta


def _configurar_ruta(ruta: Path) -> None:
    chat_dbisam.RUTA_DBISAM = ruta
    estadisticas_ventas.RUTA_DBISAM = ruta
    limpiar_cache = getattr(chat_dbisam._cargar_datos, "cache_clear", None)
    if limpiar_cache is not None:
        limpiar_cache()


def _medir(funcion, repeticiones: int, calentamiento: int = 1) -> list[float]:
    for _ in range(calentamiento):
        funcion()
    valores: list[float] = []
    for _ in range(repeticiones):
        inicio = time.perf_counter()
        funcion()
        valores.append((time.perf_counter() - inicio) * 1000)
    return valores


def _consultas_inventario(codigo: str) -> dict[str, str]:
    return {
        "stock_total": "¿Cuánto stock total está registrado?",
        "stock_producto": f"¿Cuánto stock queda del {codigo}?",
        "resumen_inventario": "Dame un resumen del inventario",
        "stock_agotado": "Lista los productos agotados",
        "producto_mas_stock": "Lista los 5 productos con más existencias",
    }


CONSULTAS_VENTAS = {
    "ventas_hoy": "¿Cuánto se vendió hoy?",
    "ventas_ayer": "¿Cuánto se vendió ayer?",
    "producto_mas_vendido_semana": (
        "¿Cuál fue el producto más vendido la última semana?"
    ),
    "productos_mas_vendidos_mes": (
        "Dame los 5 productos más vendidos del mes pasado"
    ),
}

CONSULTAS_EXPORTACION = {
    "exportar_catalogo": (
        "Dame una lista de todos los productos del inventario"
    ),
    "exportar_mas_vendidos": (
        "Dame los 5 productos más vendidos del mes pasado"
    ),
}


def _entorno(ruta: Path, productos: int, desde: date, hasta: date) -> dict[str, str]:
    datos = {
        "Fecha": time.strftime("%Y-%m-%d %H:%M:%S"),
        "Sistema": platform.platform(),
        "Procesador": platform.processor() or "no reportado",
        "Nucleos": str(os.cpu_count() or 0),
        "Python": platform.python_version(),
        "Copia DBISAM": str(ruta),
        "Productos": f"{productos:,}".replace(",", "."),
        "Rango del reporte": f"{desde.isoformat()} a {hasta.isoformat()}",
    }
    for nombre in TABLAS_MEDIDAS:
        archivo = ruta / nombre
        datos[nombre] = (
            f"{archivo.stat().st_size / (1024 * 1024):.1f} MB"
            if archivo.is_file()
            else "no encontrada"
        )
    return datos


def _imprimir_informe(resultado: dict) -> None:
    print(_informe_markdown(resultado))


def main(argv: list[str] | None = None) -> int:
    load_dotenv(RAIZ / ".env")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--datos",
        default=os.getenv("DBISAM_DATA_PATH", ""),
        help="Directorio Data de la copia DBISAM en solo lectura",
    )
    parser.add_argument(
        "--repeticiones",
        type=int,
        default=10,
        help="Ejecuciones por consulta de inventario y reporte",
    )
    parser.add_argument(
        "--repeticiones-ventas",
        type=int,
        default=3,
        help="Ejecuciones por consulta de ventas y exportacion (son mas lentas)",
    )
    parser.add_argument(
        "--desde",
        type=date.fromisoformat,
        default=date(2026, 1, 1),
        help="Fecha inicial del reporte (AAAA-MM-DD)",
    )
    parser.add_argument(
        "--hasta",
        type=date.fromisoformat,
        default=date(2026, 12, 31),
        help="Fecha final del reporte (AAAA-MM-DD)",
    )
    parser.add_argument("--json", default="", help="Ruta para guardar el JSON")
    parser.add_argument(
        "--salida", default="", help="Ruta para guardar el informe Markdown"
    )
    args = parser.parse_args(argv)

    if not args.datos:
        parser.error("Indique --datos o defina DBISAM_DATA_PATH")
    if args.repeticiones <= 0 or args.repeticiones_ventas <= 0:
        parser.error("Las repeticiones deben ser mayores que cero")
    if args.desde > args.hasta:
        parser.error("--desde no puede ser posterior a --hasta")

    ruta = _ruta_datos(args.datos)
    if not ruta.is_dir():
        parser.error(f"No existe el directorio DBISAM: {ruta}")

    _configurar_ruta(ruta)
    try:
        catalogo = chat_dbisam.obtener_catalogo_actual()
    except chat_dbisam.FuenteDBISAMNoDisponible as exc:
        parser.error(str(exc))

    productos = catalogo["productos"]
    codigo = next(
        (producto["codigo"] for producto in productos if producto["stock"] is not None),
        productos[0]["codigo"],
    )

    _configurar_ruta(ruta)
    inicio = time.perf_counter()
    chat_dbisam.responder("¿Cuánto stock total está registrado?")
    catalogo_frio_ms = (time.perf_counter() - inicio) * 1000

    inventario: dict[str, dict] = {}
    for etiqueta, pregunta in _consultas_inventario(codigo).items():
        valores = _medir(
            lambda pregunta=pregunta: chat_dbisam.responder(pregunta),
            args.repeticiones,
        )
        inventario[etiqueta] = {
            "consulta": pregunta,
            "resumen": _resumen_latencias(valores),
        }

    ventas: dict[str, dict] = {}
    for etiqueta, pregunta in CONSULTAS_VENTAS.items():
        valores = _medir(
            lambda pregunta=pregunta: chat_dbisam.responder(pregunta),
            args.repeticiones_ventas,
        )
        ventas[etiqueta] = {
            "consulta": pregunta,
            "resumen": _resumen_latencias(valores),
        }

    valores_reporte = _medir(
        lambda: estadisticas_ventas.obtener_estadisticas(
            args.desde, args.hasta, incluir_productos=True
        ),
        args.repeticiones_ventas,
        calentamiento=0,
    )
    reporte = {
        "reporte_ventas": {
            "consulta": (
                f"obtener_estadisticas({args.desde.isoformat()}, "
                f"{args.hasta.isoformat()}, incluir_productos=True)"
            ),
            "resumen": _resumen_latencias(valores_reporte),
        }
    }

    exportaciones: dict[str, dict] = {}
    for etiqueta, pregunta in CONSULTAS_EXPORTACION.items():
        valores = _medir(
            lambda pregunta=pregunta: chat_exportaciones.generar_excel(pregunta),
            args.repeticiones_ventas,
            calentamiento=0,
        )
        exportaciones[etiqueta] = {
            "consulta": pregunta,
            "resumen": _resumen_latencias(valores),
        }

    resultado = {
        "entorno": _entorno(ruta, len(productos), args.desde, args.hasta),
        "catalogo_frio_ms": catalogo_frio_ms,
        "chat_inventario": inventario,
        "chat_ventas": ventas,
        "reporte_ventas": reporte,
        "exportaciones": exportaciones,
    }

    _imprimir_informe(resultado)

    if args.salida:
        destino = Path(args.salida)
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(
            _informe_markdown(resultado), encoding="utf-8"
        )
        print(f"\nInforme guardado en {destino}", file=sys.stderr)

    if args.json:
        destino = Path(args.json)
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(
            json.dumps(resultado, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"JSON guardado en {destino}", file=sys.stderr)

    return 0


def _informe_markdown(resultado: dict) -> str:
    """Devuelve el mismo informe que se imprime, listo para guardar."""
    lineas = ["# Medicion de latencia del chat y los reportes DBISAM", ""]
    lineas.extend(["## Entorno", ""])
    lineas.append(
        _tabla(
            ["Dato", "Valor"],
            [[clave, valor] for clave, valor in resultado["entorno"].items()],
        )
    )
    lineas.extend(
        [
            "",
            "## Primera respuesta del chat (catalogo en frio)",
            "",
            _tabla(
                ["Escenario", "N", "Min", "p50", "p95", "Max"],
                [
                    [
                        "Primera consulta tras arrancar",
                        "1",
                        f"{resultado['catalogo_frio_ms']:.2f}",
                        f"{resultado['catalogo_frio_ms']:.2f}",
                        f"{resultado['catalogo_frio_ms']:.2f}",
                        f"{resultado['catalogo_frio_ms']:.2f}",
                    ]
                ],
            ),
            "",
            "Incluye la lectura de `Sinventario`, `SinvDep` y `Scategoria`, la "
            "deteccion del intent y la redaccion de la respuesta.",
        ]
    )
    for seccion, titulo in (
        ("chat_inventario", "Consultas de inventario del chat"),
        ("chat_ventas", "Consultas de ventas del chat"),
        ("reporte_ventas", "Reporte de estadisticas de ventas"),
        ("exportaciones", "Exportaciones XLSX del chat"),
    ):
        lineas.extend(["", f"## {titulo}", ""])
        filas = []
        for datos in resultado[seccion].values():
            resumen = datos["resumen"]
            filas.append(
                [
                    datos["consulta"],
                    str(resumen["n"]),
                    f"{resumen['min']:.2f}",
                    f"{resumen['p50']:.2f}",
                    f"{resumen['p95']:.2f}",
                    f"{resumen['p99']:.2f}",
                    f"{resumen['max']:.2f}",
                ]
            )
        lineas.append(
            _tabla(["Consulta", "N", "Min", "p50", "p95", "p99", "Max"], filas)
        )
        lineas.append("")
        lineas.append("Tiempos en milisegundos.")
    lineas.extend(
        [
            "",
            "## Metodo",
            "",
            "- La copia DBISAM se lee en modo solo lectura; no se escribe ni se "
            "crea ningun archivo en ella.",
            "- Cada consulta de inventario y cada reporte tiene una ejecucion de "
            "calentamiento antes de las repeticiones medidas; las consultas de "
            "ventas y las exportaciones tambien.",
            "- La primera respuesta se mide con la cache de catalogo vacia para "
            "representar el arranque de la API.",
            "- Los percentiles se calculan por interpolacion lineal sobre los "
            "tiempos en milisegundos.",
            "",
            "## Alcance",
            "",
            "La medicion se hace sobre el proceso Python del proyecto, con la "
            "copia DBISAM local en solo lectura. No incluye la red ni el login; "
            "el chat real agrega el guardado de los dos mensajes en PostgreSQL y "
            "el reporte real agrega la autorizacion por capacidad y la bitacora. "
            "El buscador Full-Text vive en PostgreSQL y no comparte archivos ni "
            "cache con estas consultas, por lo que la lectura DBISAM no compite "
            "con su indice.",
            "",
        ]
    )
    return "\n".join(lineas)


if __name__ == "__main__":
    raise SystemExit(main())
