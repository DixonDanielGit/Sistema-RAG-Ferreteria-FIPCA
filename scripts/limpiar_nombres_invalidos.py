"""Limpia nombres y codigos invalidos que ya quedaron guardados en el catalogo.

El ETL ya no produce nombres que son una presentacion ("Tambor 220 Kg"), una
medida ("100 KG"), una cantidad ("12") o un encabezado ("PZA", "Prc:"), ni
codigos con el nombre pegado. Las filas cargadas antes de esa validacion siguen
en la base, por eso este comando las revisa y repara solo lo que es seguro.

Uso:
    ./venv/Scripts/python.exe scripts/limpiar_nombres_invalidos.py
    ./venv/Scripts/python.exe scripts/limpiar_nombres_invalidos.py --aplicar
    ./venv/Scripts/python.exe scripts/limpiar_nombres_invalidos.py --aplicar --eliminar

Sin ``--aplicar`` solo informa (no escribe nada). ``--eliminar`` borra ademas
las filas cuyo nombre no se puede recuperar; sin esa bandera las deja intactas
y las reporta. Nunca toca el stock ni inventa proveedores.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import psycopg2
from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from app.config import get_settings  # noqa: E402  (tras ajustar sys.path)
from app.services.etl.service import (  # noqa: E402
    _limpiar_nombre_producto,
    _quitar_numeros_extra_al_final,
    _separar_codigo_y_nombre,
    motivo_codigo_invalido,
    motivo_nombre_invalido,
    nombre_valido_producto,
)

MUESTRAS = 8


def _leer_productos(cursor) -> list[dict]:
    """Trae las filas del catalogo que podrian necesitar limpieza."""
    cursor.execute(
        """
        SELECT id, codigo, nombre, descripcion, precio
        FROM productos
        ORDER BY id
        """
    )
    return [
        {
            "id": fila[0],
            "codigo": fila[1] or "",
            "nombre": fila[2] or "",
            "descripcion": fila[3],
            "precio": fila[4],
        }
        for fila in cursor.fetchall()
    ]


def _nombre_recuperado(producto: dict) -> str | None:
    """Nombre valido que se puede deducir sin inventar (o ``None``)."""
    candidatos = (
        producto["descripcion"],
        _quitar_numeros_extra_al_final(
            _limpiar_nombre_producto(producto["nombre"]), producto["precio"]
        ),
    )
    for candidato in candidatos:
        if nombre_valido_producto(candidato):
            return " ".join(str(candidato).split())
    return None


def _analizar(productos: list[dict]) -> dict:
    """Clasifica las filas invalidas y arma el plan de cambios."""
    por_codigo = {producto["codigo"]: producto for producto in productos}
    plan: list[dict] = []
    sin_nombre: list[dict] = []
    for producto in productos:
        motivo_codigo = motivo_codigo_invalido(producto["codigo"])
        motivo_nombre = motivo_nombre_invalido(producto["nombre"])
        if motivo_codigo is None and motivo_nombre is None:
            continue
        codigo_limpio, nombre_del_codigo = _separar_codigo_y_nombre(
            producto["codigo"], producto["nombre"]
        )
        accion = {
            "id": producto["id"],
            "codigo": producto["codigo"],
            "nombre": producto["nombre"],
            "codigo_nuevo": codigo_limpio,
            "nombre_nuevo": None,
            "fusionar_con": None,
            "error": None,
        }
        if nombre_del_codigo and nombre_del_codigo != producto["nombre"]:
            accion["nombre_nuevo"] = nombre_del_codigo
        if accion["nombre_nuevo"] is None:
            accion["nombre_nuevo"] = _nombre_recuperado(producto)

        if accion["nombre_nuevo"] == producto["nombre"]:
            accion["nombre_nuevo"] = None
        accion["codigo_nuevo"] = (
            codigo_limpio if codigo_limpio != producto["codigo"] else None
        )

        hermano = por_codigo.get(codigo_limpio)
        if (
            accion["codigo_nuevo"]
            and hermano is not None
            and hermano["id"] != producto["id"]
        ):
            # La ficha buena ya existe: esta solo tiene que desaparecer.
            accion["fusionar_con"] = hermano["id"]
            accion["codigo_nuevo"] = None
        elif not accion["nombre_nuevo"] and motivo_nombre is not None:
            # Ni el codigo ni el nombre se pueden recuperar y no hay hermano:
            # la fila es basura del lector (una presentacion o un precio).
            sin_nombre.append(producto)
        plan.append(accion)
    return {"plan": plan, "sin_nombre": sin_nombre}


def _referencias(cursor, id_producto: int) -> int:
    """Cuantas ofertas apuntan al producto (para no romper la FK)."""
    cursor.execute(
        "SELECT count(*) FROM ofertas WHERE id_producto = %s", (id_producto,)
    )
    return cursor.fetchone()[0]


def _borrar_seguro(cursor, accion: dict, resumen: dict) -> bool:
    """Borra la fila si nada la referencia; avisa y no borra si la usan."""
    if _referencias(cursor, accion["id"]):
        resumen["omitidos"].append(
            f"{accion['codigo']!r}: tiene ofertas asociadas"
        )
        return False
    cursor.execute("DELETE FROM productos WHERE id = %s", (accion["id"],))
    return True


def _aplicar(cursor, analisis: dict, eliminar: bool) -> dict:
    """Aplica el plan. Cada fila va en su propio punto de guardado."""
    resumen = {
        "codigos": 0,
        "fusionados": 0,
        "nombres": 0,
        "eliminados": 0,
        "omitidos": [],
    }
    for indice, accion in enumerate(analisis["plan"]):
        punto = f"limpieza_{indice}"
        cursor.execute(f"SAVEPOINT {punto}")
        try:
            if accion["fusionar_con"] is not None:
                if _borrar_seguro(cursor, accion, resumen):
                    resumen["fusionados"] += 1
                continue
            if accion["codigo_nuevo"]:
                cursor.execute(
                    "UPDATE productos SET codigo = %s WHERE id = %s",
                    (accion["codigo_nuevo"], accion["id"]),
                )
                resumen["codigos"] += 1
            if accion["nombre_nuevo"]:
                cursor.execute(
                    "UPDATE productos SET nombre = %s, descripcion_vectorial = NULL, "
                    "vectorizado_en = NULL WHERE id = %s",
                    (accion["nombre_nuevo"], accion["id"]),
                )
                resumen["nombres"] += 1
                continue
            if eliminar:
                if _borrar_seguro(cursor, accion, resumen):
                    resumen["eliminados"] += 1
        except psycopg2.Error as exc:
            cursor.execute(f"ROLLBACK TO SAVEPOINT {punto}")
            resumen["omitidos"].append(f"{accion['codigo']!r}: {exc}")
    return resumen


def _informe(analisis: dict) -> None:
    plan = analisis["plan"]
    con_codigo = [a for a in plan if a["codigo_nuevo"]]
    con_nombre = [a for a in plan if a["nombre_nuevo"]]
    fusiones = [a for a in plan if a["fusionar_con"] is not None]
    sin_salida = analisis["sin_nombre"]
    print(f"Filas revisadas con problema: {len(plan)}")
    print(f"  codigos reparables:        {len(con_codigo)}")
    print(f"  nombres reparables:        {len(con_nombre)}")
    print(f"  duplicados a fusionar:     {len(fusiones)}")
    print(f"  sin nombre recuperable:    {len(sin_salida)}")
    for etiqueta, lista, campo in (
        ("codigo", con_codigo, "codigo_nuevo"),
        ("nombre", con_nombre, "nombre_nuevo"),
        ("fusion", fusiones, "fusionar_con"),
    ):
        for item in lista[:MUESTRAS]:
            print(f"    [{etiqueta}] {item['codigo']!r} -> {item[campo]!r}")
    for item in sin_salida[:MUESTRAS]:
        print(f"    [sin nombre] {item['codigo']!r} {item['nombre']!r}")


def main() -> int:
    argumentos = argparse.ArgumentParser(description=__doc__)
    argumentos.add_argument(
        "--aplicar",
        action="store_true",
        help="escribe los cambios (por defecto solo informa)",
    )
    argumentos.add_argument(
        "--eliminar",
        action="store_true",
        help="borra las filas cuyo nombre no se puede recuperar",
    )
    opciones = argumentos.parse_args()

    load_dotenv(RAIZ / ".env")
    config = get_settings()
    dsn = config.database_url_rag
    if not dsn.strip():
        print("Falta DATABASE_URL_RAG en .env", file=sys.stderr)
        return 1

    resumen = None
    try:
        with psycopg2.connect(dsn, connect_timeout=5) as conexion:
            conexion.autocommit = False
            with conexion.cursor() as cursor:
                analisis = _analizar(_leer_productos(cursor))
                _informe(analisis)
                if not opciones.aplicar:
                    print("Simulacion: no se escribio nada (use --aplicar).")
                    return 0
                resumen = _aplicar(cursor, analisis, opciones.eliminar)
            conexion.commit()
    except psycopg2.Error as exc:
        print(f"Error limpiando el catalogo: {exc}", file=sys.stderr)
        return 1

    print(
        "Aplicado: "
        f"{resumen['codigos']} codigo(s), {resumen['fusionados']} duplicado(s), "
        f"{resumen['nombres']} nombre(s), {resumen['eliminados']} fila(s) borradas."
    )
    for motivo in resumen["omitidos"][:MUESTRAS]:
        print(f"  omitido: {motivo}")
    if analisis["sin_nombre"] and not opciones.eliminar:
        print(
            f"Quedan {len(analisis['sin_nombre'])} fila(s) sin nombre: "
            "revise el detalle o use --eliminar."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
