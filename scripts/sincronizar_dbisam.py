"""CLI para ejecutar la sincronizacion DBISAM -> PostgreSQL."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from app.services.dbisam_sync import CONJUNTOS_VALIDOS, MODOS_VALIDOS, sincronizar  # noqa: E402


def _parsear_fecha(texto: str | None) -> dt.date | None:
    if not texto:
        return None
    return dt.date.fromisoformat(texto)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sincroniza tablas DBISAM hacia PostgreSQL.")
    parser.add_argument(
        "--modo",
        choices=sorted(MODOS_VALIDOS),
        default="auto",
        help="Modo de ejecucion (por defecto: auto)",
    )
    parser.add_argument("--desde", help="Fecha inicial AAAA-MM-DD para ventana de ventas")
    parser.add_argument("--hasta", help="Fecha final AAAA-MM-DD para ventana de ventas")
    parser.add_argument("--dry-run", action="store_true", help="Valida sin escribir en PostgreSQL")
    parser.add_argument("--json", action="store_true", help="Imprime el resumen en JSON")
    parser.add_argument(
        "--tabla",
        choices=sorted(CONJUNTOS_VALIDOS),
        help="Limita la corrida a un conjunto concreto",
    )
    args = parser.parse_args(argv)

    load_dotenv(RAIZ / ".env")
    res = sincronizar(
        modo=args.modo,
        desde=_parsear_fecha(args.desde),
        hasta=_parsear_fecha(args.hasta),
        dry_run=args.dry_run,
        tabla=args.tabla,
    )

    if args.json:
        print(json.dumps(res.a_dict(), ensure_ascii=False, indent=2))
    else:
        print(f"[{res.resultado}] modo={res.modo} dry_run={res.dry_run} {res.mensaje}".strip())
        for nombre, c in res.conjuntos.items():
            detalle = f" - {c.mensaje}" if c.mensaje else ""
            print(
                f"  - {nombre}: {c.resultado} leidas={c.filas_leidas} "
                f"escritas={c.filas_escritas} incidencias={c.filas_incidencia} ({c.duracion_ms} ms){detalle}"
            )

    if res.resultado in {"ok", "parcial", "en_curso", "no_disponible"}:
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
