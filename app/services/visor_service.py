"""Visor de catalogos: resolver el original y leer ventanas de un XLSX.

Concentra lo que necesita el boton "Ver en el catalogo" del buscador:

* localizar el archivo original en ``UPLOADS_DIR`` de forma segura (la ruta
  viene de la base y se confina al directorio de cargas, nunca del cliente);
* leer una ventana de filas de un XLSX sin cargar el libro completo en
  memoria, para pintarla en HTML cuando el navegador no puede abrir el
  original posicionado.

En PDF no se genera ninguna ventana: el buscador abre el original en el visor
PDF.js incluido en ``app/static/vendor/pdfjs`` (``#page=N&search=codigo``),
que funciona igual en todos los navegadores.
"""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

from app.config import get_settings

logger = logging.getLogger("ferreteria.visor")

# Tipos MIME de los originales que sirve el visor.
TIPOS_MIME = {
    ".pdf": "application/pdf",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}

# Limites de la ventana HTML del XLSX: acotan la respuesta y el trabajo del
# servidor sin depender del tamano del archivo.
VENTANA_FILAS_MARGEN = 20
VENTANA_COLUMNAS_MAXIMO = 60
VENTANA_CELDA_CARACTERES = 250
# Guardarrail de tiempo: si abrir el libro tarda mas, se aborta la ventana y
# el buscador ofrece solo la descarga.
TIEMPO_MAXIMO_XLSX_SEGUNDOS = 5.0


class ErrorVisor(ValueError):
    """El original no se puede mostrar o posicionar."""


def tipo_mime(nombre_o_ruta: str) -> str:
    """Tipo MIME del original segun su extension."""
    return TIPOS_MIME.get(Path(nombre_o_ruta).suffix.lower(), "application/octet-stream")


def nombre_descarga(nombre: str | None) -> str:
    """Nombre seguro para ``Content-Disposition``.

    El nombre proviene del archivo que subio el usuario: se quitan controles,
    comillas y saltos de linea para no inyectar cabeceras.
    """
    base = (nombre or "catalogo").replace("\\", "/").rsplit("/", 1)[-1]
    base = "".join(caracter for caracter in base if caracter.isprintable() and caracter not in '"\r\n')
    base = base.strip() or "catalogo"
    return base[:200]


def resolver_original(ruta_relativa: str | None) -> Path:
    """Ruta absoluta del original, confinada a ``UPLOADS_DIR``.

    La ruta guardada en la base es un nombre generado con UUID. Se exige que
    siga siendo hijo directo de ``UPLOADS_DIR``: cualquier otra ruta (o un
    intento de traversal) se rechaza. El llamador comprueba que el archivo
    exista.
    """
    if not ruta_relativa or not ruta_relativa.strip():
        raise ErrorVisor("El catalogo no tiene un archivo original asociado")
    directorio = get_settings().uploads_dir.resolve()
    ruta = (directorio / ruta_relativa).resolve()
    if ruta.parent != directorio:
        raise ErrorVisor("La ruta del original no es segura")
    return ruta


def _texto_celda(valor: Any) -> str:
    """Convierte el valor de una celda en texto acotado para la tabla HTML."""
    if valor is None:
        return ""
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    texto = str(valor).strip()
    if len(texto) > VENTANA_CELDA_CARACTERES:
        texto = texto[: VENTANA_CELDA_CARACTERES - 1] + "…"
    return texto


def ventana_xlsx(
    ruta: Path,
    *,
    hoja_indice: int,
    fila: int,
    cabecera: int | None = None,
) -> dict[str, Any]:
    """Filas del XLSX alrededor de ``fila`` (1-based), sin leer todo el libro.

    Se abre en modo solo lectura y se detiene apenas se pasa la ultima fila
    necesaria. La hoja de cabecera se incluye aparte cuando queda por encima de
    la ventana. Devuelve ``{"hoja", "hoja_indice", "cabecera",
    "fila_objetivo", "filas"}``; lanza :class:`ErrorVisor` si no se puede.
    """
    if not isinstance(hoja_indice, int) or isinstance(hoja_indice, bool) or hoja_indice < 0:
        raise ErrorVisor("La ubicacion no indica una hoja valida")
    if not isinstance(fila, int) or isinstance(fila, bool) or fila < 1:
        raise ErrorVisor("La ubicacion no indica una fila valida")

    margen = VENTANA_FILAS_MARGEN
    fila_inicio = max(1, fila - margen)
    fila_fin = fila + margen
    objetivo: set[int] = set(range(fila_inicio, fila_fin + 1))
    if isinstance(cabecera, int) and not isinstance(cabecera, bool) and 1 <= cabecera < fila_inicio:
        objetivo.add(cabecera)
    tope = max(objetivo)

    inicio = time.monotonic()
    try:
        libro = load_workbook(ruta, read_only=True, data_only=True, keep_links=False)
    except Exception as exc:  # noqa: BLE001 - se traduce a un error del visor
        raise ErrorVisor("No se pudo abrir el catalogo Excel") from exc

    try:
        hojas = libro.worksheets
        if hoja_indice >= len(hojas):
            raise ErrorVisor("La hoja indicada ya no existe en el catalogo")
        hoja = hojas[hoja_indice]
        titulo_hoja = hoja.title
        recogidas: list[tuple[int, list[Any]]] = []
        for numero, valores in enumerate(hoja.iter_rows(values_only=True), start=1):
            if numero in objetivo:
                recogidas.append((numero, list(valores)))
            if numero >= tope:
                break
            if time.monotonic() - inicio > TIEMPO_MAXIMO_XLSX_SEGUNDOS:
                raise ErrorVisor("El catalogo tarda demasiado en abrirse")
    finally:
        libro.close()

    ancho = min(
        max((len(celdas) for _numero, celdas in recogidas), default=0),
        VENTANA_COLUMNAS_MAXIMO,
    )
    filas_salida = [
        {
            "numero": numero,
            "objetivo": numero == fila,
            "celdas": [_texto_celda(valor) for valor in celdas[:ancho]],
        }
        for numero, celdas in recogidas
    ]
    cabecera_valida = (
        cabecera
        if isinstance(cabecera, int) and not isinstance(cabecera, bool) and cabecera >= 1
        else None
    )
    return {
        "hoja": titulo_hoja,
        "hoja_indice": hoja_indice,
        "cabecera": cabecera_valida,
        "fila_objetivo": fila,
        "filas": filas_salida,
    }
