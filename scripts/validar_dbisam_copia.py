"""Valida la lectura escalar de una copia DBISAM sin mostrar sus registros."""

from __future__ import annotations

import argparse
from pathlib import Path

from app.services import chat_dbisam
from app.services.dbisam_lector import leer_tabla_dbisam

TABLAS_STOCK = {
    "Sinventario": ("FI_CODIGO", "FI_DESCRIPCION", "FI_STATUS", "FI_MARCA"),
    "SinvDep": ("FT_CODIGOPRODUCTO", "FT_CODIGODEPOSITO", "FT_EXISTENCIA"),
    "SFixed": ("FX_TIPO", "FX_CODIGO", "FX_EXISTENCIA", "FX_EXISTENCIAMINIMA"),
}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Comprueba lectura de campos de inventario DBISAM en solo lectura."
    )
    parser.add_argument("directorio", type=Path, help="Carpeta Data de la copia DBISAM")
    args = parser.parse_args()

    chat_dbisam.RUTA_DBISAM = args.directorio
    chat_dbisam._cargar_datos.cache_clear()
    try:
        datos_chat = chat_dbisam._cargar_datos()
    except chat_dbisam.FuenteDBISAMNoDisponible as exc:
        parser.error(str(exc))

    resumen_chat = datos_chat["resumen"]
    print(
        "Relación del chat: "
        f"{resumen_chat['productos_catalogo']} productos; "
        f"{resumen_chat['productos_con_existencia']} con fila en SinvDep; "
        f"{resumen_chat['productos_sin_fila_existencia']} sin fila "
        "(no se interpreta como cero)."
    )

    for tabla, campos in TABLAS_STOCK.items():
        filas = leer_tabla_dbisam(args.directorio / f"{tabla}.dat", campos)
        resumen = ", ".join(
            f"{campo}={sum(fila[campo] is not None for fila in filas)} con valor"
            for campo in campos
        )
        print(f"{tabla}: {len(filas)} filas decodificadas; {resumen}")


if __name__ == "__main__":
    main()
