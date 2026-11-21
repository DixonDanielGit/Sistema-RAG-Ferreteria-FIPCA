"""Excepciones estables del proceso ETL."""


from typing import Any


class ErrorIngesta(ValueError):
    """Error de formato o contenido aislado a un archivo."""


class CabeceraIngestaAusente(ErrorIngesta):
    """La hoja o tabla no contiene una cabecera reconocible."""


class ArchivoSinFilasValidas(ErrorIngesta):
    """Todas las filas del catalogo fallaron la validacion."""

    def __init__(self, cantidad: int, detalle: str) -> None:
        self.filas_error = cantidad
        super().__init__(detalle)


class SeleccionPrecioRequerida(ErrorIngesta):
    """El catalogo tiene varias columnas de precio y requiere confirmacion."""

    def __init__(self, opciones: list[dict[str, Any]]) -> None:
        self.opciones = opciones
        super().__init__("Seleccione la columna de precio que desea importar")
