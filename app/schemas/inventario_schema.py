"""Esquemas de productos e ingesta de catalogos."""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.usuario_schema import PATRON_NOMBRE

EstadoArchivo = Literal["pendiente", "procesando", "ok", "parcial", "error", "rechazado"]

# Limites de consulta del Buscador Comercial (RF-03.1 / RNF-01.2).
LONGITUD_MINIMA_BUSQUEDA = 1
LONGITUD_MAXIMA_BUSQUEDA = 200
LIMITE_DEFECTO_BUSQUEDA = 50
LIMITE_MAXIMO_BUSQUEDA = 100

PATRON_PROVEEDOR = re.compile(
    r"[^\W_](?:[^\W_]|[\u0300-\u036f]|[ .,'’&()/#+_$-])*",
    re.UNICODE,
)
PATRON_CORREO = re.compile(
    r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+)*"
    r"@(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}"
)
PATRON_TELEFONO = re.compile(
    r"(?=(?:[^0-9]*[0-9]){7,15}[^0-9]*$)\+?[0-9][0-9\s().-]*"
)


def precios_con_iva(
    precio: float, iva: float | None, iva_incluido: bool | None
) -> tuple[float, float | None]:
    """Precio sin IVA y precio con IVA a partir del precio del catalogo.

    El catalogo aclara si su precio ya incluye IVA (``iva_incluido``):

    - ``True``: el precio del catalogo es el final; el sin IVA se despeja.
    - ``False``: el catalogo dice que NO incluye IVA; solo se muestra el
      precio sin IVA (el de catalogo).
    - ``None`` (no lo menciona): se muestran los dos, con IVA = precio + tasa.

    Nunca se inventa el IVA: si el producto no tiene tasa, no hay precio con
    IVA que mostrar.
    """
    valor = float(precio)
    tasa = 1.0 + (float(iva or 0) / 100.0)
    if tasa <= 1.0:
        return round(valor, 2), None
    if iva_incluido is True:
        return round(valor / tasa, 2), round(valor, 2)
    if iva_incluido is False:
        return round(valor, 2), None
    return round(valor, 2), round(valor * tasa, 2)


class MetadatosCatalogo(BaseModel):
    """Proveedor, contacto y condiciones generales de una cotizacion."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    proveedor: str | None = Field(default=None, min_length=2, max_length=255)
    vendedor: str | None = Field(default=None, max_length=255)
    telefono_vendedor: str | None = Field(default=None, max_length=40)
    correo_vendedor: str | None = Field(default=None, max_length=255)
    moneda: Literal["USD", "VES"] = "USD"
    nota_proveedor: str | None = Field(default=None, max_length=4000)

    @field_validator("proveedor")
    @classmethod
    def validar_proveedor(cls, valor: str | None) -> str | None:
        if valor and not PATRON_PROVEEDOR.fullmatch(valor):
            raise ValueError(
                "El proveedor admite letras, numeros y signos comunes de razon social"
            )
        return valor

    @field_validator("vendedor")
    @classmethod
    def validar_vendedor(cls, valor: str | None) -> str | None:
        if valor and not PATRON_NOMBRE.fullmatch(valor):
            raise ValueError(
                "El vendedor admite letras, espacios, apostrofes, puntos y guiones"
            )
        return valor

    @field_validator(
        "proveedor",
        "vendedor",
        "telefono_vendedor",
        "correo_vendedor",
        "nota_proveedor",
    )
    @classmethod
    def vacio_a_nulo(cls, valor: str | None) -> str | None:
        if valor is None:
            return None
        valor = valor.strip()
        return valor or None

    @field_validator("telefono_vendedor")
    @classmethod
    def validar_telefono(cls, valor: str | None) -> str | None:
        if valor and not PATRON_TELEFONO.fullmatch(valor):
            raise ValueError(
                "El telefono debe tener entre 7 y 15 digitos; puede usar +, "
                "espacios, parentesis, puntos o guiones"
            )
        return valor

    @field_validator("correo_vendedor")
    @classmethod
    def validar_correo(cls, valor: str | None) -> str | None:
        if valor and not PATRON_CORREO.fullmatch(valor):
            raise ValueError("El correo del vendedor no tiene un formato valido")
        return valor.lower() if valor else None


class ArchivoIngesta(BaseModel):
    """Resultado persistido o rechazado de un archivo del lote."""

    model_config = ConfigDict(from_attributes=True)

    id_archivo: int | None = None
    nombre: str
    tipo: str
    fecha_de_subida: datetime | None = None
    tamano_bytes: int | None = Field(default=None, ge=0)
    estado: EstadoArchivo
    filas_ok: int = Field(default=0, ge=0)
    filas_error: int = Field(default=0, ge=0)
    detalle: str | None = None
    proveedor: str | None = None
    vendedor: str | None = None
    moneda: str | None = None


class CargasDashboardPorDia(BaseModel):
    fecha: date
    total: int = Field(ge=0)


class ResumenDashboard(BaseModel):
    total_productos_activos: int = Field(ge=0)
    total_proveedores: int = Field(ge=0)
    total_catalogos: int = Field(ge=0)
    cargas_por_dia: list[CargasDashboardPorDia]
    cargas_recientes: list[ArchivoIngesta]


class SegmentoExistenciasDashboard(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nombre: str
    codigo: str | None = None
    unidades: float = Field(ge=0)


class CategoriaExistenciasDashboard(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nombre: str
    unidades: float
    referencias: int = Field(ge=0)


class ResumenDashboardDBISAM(BaseModel):
    model_config = ConfigDict(extra="forbid")

    productos_catalogo: int = Field(ge=0)
    productos_con_existencia: int = Field(ge=0)
    productos_sin_fila_existencia: int = Field(ge=0)
    productos_con_existencia_positiva: int = Field(ge=0)
    productos_agotados: int = Field(ge=0)
    productos_con_existencia_negativa: int = Field(ge=0)
    unidades_registradas: float
    unidades_positivas_registradas: float = Field(ge=0)
    productos_mayor_existencia: list[SegmentoExistenciasDashboard]
    existencias_por_categoria: list[CategoriaExistenciasDashboard]
    deposito: str | None
    fuente: str
    corte: str
    fecha_actualizacion: datetime | None
    estado_snapshot: Literal["disponible", "desactualizada", "no_disponible"]
    antiguedad_snapshot_segundos: int | None = Field(ge=0)


class ProductoBusqueda(BaseModel):
    """Coincidencia del catalogo devuelta por el Buscador Comercial (RF-03)."""

    model_config = ConfigDict(extra="ignore")

    id: int
    codigo: str | None = None
    nombre: str
    marca: str | None = None
    categoria: str | None = None
    proveedor: str | None = None
    proveedor_telefono: str | None = None
    proveedor_correo: str | None = None
    proveedor_vendedor: str | None = None
    proveedor_telefono_vendedor: str | None = None
    proveedor_correo_vendedor: str | None = None
    descripcion: str | None = None
    presentacion: str | None = None
    precio: float
    iva: float
    descuentos: float = 0.0
    stock: int = 0
    moneda: str = "USD"
    iva_incluido: bool | None = None
    precio_sin_iva: float | None = None
    precio_con_iva: float | None = None
    relevancia: float | None = Field(
        default=None, description="ts_rank de PostgreSQL; no es un puntaje de IA"
    )

    @model_validator(mode="after")
    def _derivar_precios(self) -> "ProductoBusqueda":
        self.precio_sin_iva, self.precio_con_iva = precios_con_iva(
            self.precio, self.iva, self.iva_incluido
        )
        return self


class ResultadoBusqueda(BaseModel):
    """Respuesta de una consulta del Buscador Comercial.

    Solo devuelve productos reales de la base: si no hay coincidencias,
    `productos` queda vacio y `total` en cero; el buscador nunca inventa
    filas ni inventa una respuesta en lenguaje natural.
    """

    consulta: str
    total: int = Field(ge=0, description="Coincidencias encontradas")
    pagina: int = Field(ge=1)
    limite: int = Field(ge=1)
    productos: list[ProductoBusqueda] = Field(default_factory=list)
    historial_guardado: bool = True


class ResultadoCatalogo(BaseModel):
    """Pagina del catalogo activo para la vista completa del buscador."""

    total: int = Field(ge=0, description="Productos activos del catalogo")
    pagina: int = Field(ge=1)
    limite: int = Field(ge=1)
    productos: list[ProductoBusqueda] = Field(default_factory=list)


class ProductoDetalle(BaseModel):
    """Ficha completa de un producto consultada desde el buscador."""

    id: int
    codigo: str | None = None
    codigo_interno: str | None = None
    nombre: str
    marca: str | None = None
    categoria: str | None = None
    descripcion: str | None = None
    unidad_medida: str | None = None
    presentacion: str | None = None
    precio: float
    moneda: str
    iva: float
    descuentos: float
    stock: int
    punto_reorden: int | None = None
    observacion_comercial: str | None = None
    ubicacion: str | None = None
    actualizado_en: datetime | None = None
    iva_incluido: bool | None = None
    precio_sin_iva: float | None = None
    precio_con_iva: float | None = None
    origen_ubicacion: dict[str, Any] | None = None

    @model_validator(mode="after")
    def _derivar_precios(self) -> "ProductoDetalle":
        self.precio_sin_iva, self.precio_con_iva = precios_con_iva(
            self.precio, self.iva, self.iva_incluido
        )
        return self


class ProveedorProductoDetalle(BaseModel):
    """Datos registrados del proveedor asociado al producto."""

    id: int
    nombre: str
    rif: str | None = None
    direccion: str | None = None
    telefono: str | None = None
    correo: str | None = None
    vendedor: str | None = None
    telefono_vendedor: str | None = None
    correo_vendedor: str | None = None
    moneda: str | None = None


class CatalogoProductoDetalle(BaseModel):
    """Archivo de origen y datos de su carga."""

    id: int
    nombre: str
    tipo: str
    fecha_de_subida: datetime
    estado: EstadoArchivo
    filas_ok: int = Field(ge=0)
    filas_error: int = Field(ge=0)
    moneda: str
    nota_proveedor: str | None = None
    observacion: str | None = None
    vendedor: str | None = None
    telefono_vendedor: str | None = None
    correo_vendedor: str | None = None
    original_disponible: bool = False


class OfertaProductoDetalle(BaseModel):
    """Cotizacion de un proveedor para el producto."""

    id: int
    proveedor: str
    codigo_proveedor: str
    precio: float
    moneda: str
    iva: float
    iva_incluido: bool | None = None
    descuento: float | None = None
    cantidad_disponible_proveedor: int | None = None
    politica_ventas: str | None = None
    plazo_entrega_dias: int | None = None
    cantidad_minima: int
    disponible: bool | None = None
    fecha_cotizacion: date
    catalogo: str | None = None


class DetalleProducto(BaseModel):
    """Detalle comercial y trazabilidad del catálogo de origen."""

    producto: ProductoDetalle
    proveedor: ProveedorProductoDetalle | None = None
    catalogo: CatalogoProductoDetalle | None = None
    ofertas: list[OfertaProductoDetalle] = Field(default_factory=list)


class FilaContextoCatalogo(BaseModel):
    """Fila del catálogo original mostrada por el visor."""

    numero: int = Field(ge=1)
    objetivo: bool = False
    celdas: list[str] = Field(default_factory=list)


class ContextoProducto(BaseModel):
    """Ventana del catálogo original alrededor de un producto.

    ``disponible`` es ``False`` cuando no hay ubicación registrada, el archivo
    no es Excel o el original ya no está; ``motivo`` lo explica para la
    interfaz. El buscador cae entonces a la descarga simple.
    """

    disponible: bool
    motivo: str | None = None
    id_archivo: int | None = None
    tipo: str | None = None
    hoja: str | None = None
    hoja_indice: int | None = None
    cabecera: int | None = None
    fila_objetivo: int | None = None
    catalogo: str | None = None
    filas: list[FilaContextoCatalogo] = Field(default_factory=list)


EstadoExtraccion = Literal["ok", "parcial", "error", "pendiente", "rechazado"]


class OpcionPrecioArchivo(BaseModel):
    """Columna de precio del archivo que exige confirmar cual importar."""

    hoja: str
    hoja_indice: int = Field(ge=0)
    columna: str
    columna_indice: int = Field(ge=0)


class ProductoExtraido(BaseModel):
    """Ficha leida por las librerias locales antes de guardar nada.

    Todos los campos son opcionales: cuando el catalogo del proveedor no trae
    la columna, el valor se devuelve en ``null`` para que se distinga "no viene
    en el archivo" de "se perdio en la lectura".
    """

    model_config = ConfigDict(extra="ignore")

    codigo: str | None = None
    nombre: str | None = None
    marca: str | None = None
    precio: float | None = None
    descuentos: float | None = None
    descripcion: str | None = None
    descuento_oferta: float | None = None
    cantidad_disponible_proveedor: int | None = None
    politica_ventas: str | None = None
    proveedor: str | None = None
    telefono: str | None = None
    correo: str | None = None
    moneda: str | None = None
    iva_oferta: float | None = None
    iva_incluido: bool | None = None


EstadoExtraccion = Literal["ok", "parcial", "error", "pendiente", "rechazado"]


class ResultadoExtraccionArchivo(BaseModel):
    """Producto extraido de un archivo en memoria, sin tocar la base de datos."""

    nombre: str
    tipo: str
    tamano_bytes: int = Field(ge=0)
    estado: EstadoExtraccion
    productos: list[ProductoExtraido] = Field(default_factory=list)
    filas_ok: int = Field(default=0, ge=0)
    filas_error: int = Field(default=0, ge=0)
    filas_duplicadas: int = Field(default=0, ge=0)
    detalle: str | None = None
    seleccion_pendiente: bool = False
    opciones_precio: list[OpcionPrecioArchivo] = Field(default_factory=list)


class RespuestaExtraccion(BaseModel):
    """Resumen del lote analizado solo en memoria."""

    resultados: list[ResultadoExtraccionArchivo]
    total_archivos: int = Field(ge=0)
    archivos_ok: int = Field(ge=0)
    archivos_parciales: int = Field(ge=0)
    archivos_error: int = Field(ge=0)
    archivos_pendientes: int = Field(ge=0)
    archivos_rechazados: int = Field(ge=0)
    productos_extraidos: int = Field(ge=0)
    persistido: bool = False
    aviso: str


class SolicitudObservacionProducto(BaseModel):
    """Texto de la observacion comercial propia de un producto."""

    model_config = ConfigDict(str_strip_whitespace=True)

    observacion: str = Field(min_length=1, max_length=4000)


class SolicitudObservacionCatalogo(BaseModel):
    """Observacion comercial compartida por los productos de un catalogo."""

    model_config = ConfigDict(str_strip_whitespace=True)

    observacion: str | None = Field(max_length=4000)

    @field_validator("observacion")
    @classmethod
    def vacio_a_nulo(cls, valor: str | None) -> str | None:
        return valor or None


class RespuestaObservacion(BaseModel):
    """Observacion guardada o limpiada."""

    observacion: str | None


class RespuestaEliminacionArchivo(BaseModel):
    """Resultado de retirar un catalogo y sus datos asociados."""

    id_archivo: int
    nombre: str
    productos_eliminados: int = Field(ge=0)
    archivo_original_eliminado: bool


class SolicitudEliminacionCatalogos(BaseModel):
    """IDs de catalogos seleccionados para eliminacion en lote."""

    model_config = ConfigDict(extra="forbid")

    ids_archivos: list[Annotated[int, Field(ge=1)]] = Field(
        min_length=2,
        max_length=100,
    )

    @field_validator("ids_archivos")
    @classmethod
    def validar_ids_unicos(cls, ids: list[int]) -> list[int]:
        if len(set(ids)) != len(ids):
            raise ValueError("Los catalogos seleccionados no pueden repetirse")
        return ids


class RespuestaEliminacionCatalogos(BaseModel):
    """Resultados del borrado y IDs que ya no existian."""

    eliminados: list[RespuestaEliminacionArchivo]
    ids_no_encontrados: list[int]


class RespuestaIngesta(BaseModel):
    """Resumen de un lote de archivos de catalogo."""

    resultados: list[ArchivoIngesta]
    total_archivos: int = Field(ge=0)
    archivos_ok: int = Field(ge=0)
    archivos_parciales: int = Field(ge=0)
    archivos_error: int = Field(ge=0)
    archivos_rechazados: int = Field(ge=0)