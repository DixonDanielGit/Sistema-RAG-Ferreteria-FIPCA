"""Logica comun de cabeceras y conversion de filas de catalogo."""

from __future__ import annotations

import csv
import io
import itertools
import re
import zipfile
from decimal import Decimal
from typing import Any, Iterable

from app.services.etl.config import (
    MAX_DESCOMPRIMIDO_ZIP,
    MAX_ENTRADAS_ZIP,
    MAX_ERRORES_DETALLE,
    MAX_FILAS_ARCHIVO,
    MAX_LINEAS_TEXTO_ARCHIVO,
    MAX_RAZON_COMPRESION,
    TXT_COLUMNAS_POSICIONALES,
)
from app.services.etl.domain import clave, leer_precio, normalizar_texto, texto
from app.services.etl.errors import (
    ArchivoSinFilasValidas,
    CabeceraIngestaAusente,
    ErrorIngesta,
)


SINONIMOS = {
    "codigo": {"codigo", "cod", "sku", "referencia", "ref", "item", "itemnumber", "productcode", "code"},
    "nombre": {"nombre", "producto", "articulo", "product", "name"},
    "precio": {"precio", "preciounitario", "precioventa", "pvp", "costo", "cost", "price", "unitprice"},
    "marca": {"marca", "fabricante", "brand", "manufacturer"},
    "descripcion": {"descripcion", "description", "detalle", "observacion", "notes"},
    "presentacion": {"presentacion", "empaque", "undpemp", "pemp", "ndpemp", "unidadesporem", "unidadesporempaque", "porempaque"},
    "descuentos": {"descuento", "descuentos", "discount", "discounts"},
    "iva": {"iva", "impuesto", "porcentajeiva", "tasaiva", "tax"},
    "iva_incluido": {"ivaincluido", "incluyeiva", "precioconiva"},
    "cantidad_disponible_proveedor": {"cantidaddisponibleproveedor", "cantidaddisp", "cantidaddisponible", "disponibilidadproveedor", "qtyavailable"},
    "politica_ventas": {"politicaventas", "condicionesventa", "politicacomercial"},
    "proveedor": {"proveedor", "supplier", "vendor", "distribuidor"},
    "telefono": {"telefono", "telefono_proveedor", "phone", "contacto"},
    "correo": {"correo", "correo_proveedor", "email", "e_mail", "mail"},
    "moneda": {"moneda", "currency", "divisa"},
}
POR_SINONIMO = {sinonimo: campo for campo, valores in SINONIMOS.items() for sinonimo in valores}


def validar_paquete(contenido: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(contenido)) as archivo:
            entradas = archivo.infolist()
    except (zipfile.BadZipFile, OSError) as exc:
        raise ErrorIngesta("El archivo comprimido esta danado") from exc
    if len(entradas) > MAX_ENTRADAS_ZIP:
        raise ErrorIngesta("El archivo contiene demasiados elementos comprimidos")
    total = sum(entrada.file_size for entrada in entradas)
    if total > MAX_DESCOMPRIMIDO_ZIP:
        raise ErrorIngesta("El contenido descomprimido supera el limite permitido")
    for entrada in entradas:
        if entrada.file_size > 1024 * 1024 and entrada.file_size / max(entrada.compress_size, 1) > MAX_RAZON_COMPRESION:
            raise ErrorIngesta("El archivo excede el limite de compresion seguro")


def es_fila_de_cabecera(fila: Iterable[Any]) -> bool:
    exactas = {"codigo", "cod", "sku", "referencia", "nombre", "producto", "articulo", "descripcion", "detalle", "precio", "pvp", "marca"}
    prefijos = ("codigo ", "nombre ", "producto ", "articulo ", "descripcion ", "detalle ", "precio ", "pvp ")
    for valor in fila:
        valor_clave = clave(valor)
        if valor_clave in exactas or valor_clave.startswith(prefijos):
            return True
    return False


def cabecera_ref_tabla(claves: list[str]) -> dict[str, int] | None:
    if not any(valor.startswith("ref") for valor in claves):
        return None
    if not any("preciounit" in valor for valor in claves):
        return None
    if "codigo" in claves and "descripcion" in claves:
        return {"codigo": 0, "nombre": 1, "precio": 2, "presentacion": 3, "precio_unitario": 4}
    if "codigo" in claves and "medida" in claves:
        return {"codigo": 0, "nombre": 1, "precio_unitario": 2, "precio": 3}
    return None


def campos_de_cabecera(fila: Iterable[Any]) -> dict[str, int]:
    valores = list(fila)
    claves = [clave(valor) for valor in valores]
    familia_ref = cabecera_ref_tabla(claves)
    if familia_ref is not None:
        return familia_ref
    columnas: dict[str, int] = {}
    precios: list[int] = []
    for indice, valor in enumerate(valores):
        valor_clave = claves[indice]
        campo = POR_SINONIMO.get(valor_clave)
        if campo is None:
            if valor_clave.startswith(("codigo", "cod", "sku", "referencia")):
                campo = "codigo"
            elif valor_clave.startswith(("nombre", "producto", "articulo")):
                campo = "nombre"
            elif valor_clave.startswith(("descripcion", "description", "detalle")):
                campo = "descripcion"
        if campo is None and (valor_clave.startswith("precio") or valor_clave.startswith("pvp") or valor_clave.startswith("bsf")):
            campo = "precio"
        if campo:
            if campo == "precio":
                precios.append(indice)
            elif campo not in columnas:
                columnas[campo] = indice
    if "nombre" not in columnas and "descripcion" in columnas:
        columnas["nombre"] = columnas["descripcion"]
    if precios:
        columnas["precio"] = precios[0]
    return columnas


def mapear_cabecera(fila: Iterable[Any]) -> dict[str, int] | None:
    columnas = campos_de_cabecera(fila)
    if {"codigo", "nombre", "precio"}.issubset(columnas):
        return columnas
    return None


def separador(valor: str) -> str | None:
    for candidato in ("\t", ";", "|"):
        if candidato in valor:
            return candidato
    return None


def filas_delimitadas(valor: str) -> list[list[str]]:
    lineas: list[str] = []
    for numero, linea in enumerate(io.StringIO(valor), start=1):
        if numero > MAX_LINEAS_TEXTO_ARCHIVO:
            raise ErrorIngesta(f"El archivo supera el maximo de {MAX_LINEAS_TEXTO_ARCHIVO} lineas de texto")
        if linea.strip():
            lineas.append(linea.rstrip("\r\n"))
    if not lineas:
        return []
    delimitador = separador(lineas[0])
    if delimitador is None:
        delimitador = max(("\t", ";", "|", ","), key=lambda candidato: sum(linea.count(candidato) for linea in lineas[:10]))
        if not any(delimitador in linea for linea in lineas):
            return [[linea.strip()] for linea in lineas]
    return [next(csv.reader([linea], delimiter=delimitador, skipinitialspace=True)) for linea in lineas]


def producto_desde_fila(fila: Iterable[Any], columnas: dict[str, int], numero_fila: int, *, origen: dict[str, Any] | None = None) -> dict[str, Any]:
    valores = list(fila)
    def obtener(campo: str) -> Any:
        indice = columnas.get(campo)
        return valores[indice] if indice is not None and indice < len(valores) else None
    try:
        codigo = normalizar_texto(obtener("codigo")).upper()
        nombre = normalizar_texto(obtener("nombre"))
        marca = normalizar_texto(obtener("marca")) or None
        descripcion = normalizar_texto(obtener("descripcion")) or None
        presentacion = normalizar_texto(obtener("presentacion")) or None
        precio_unitario = normalizar_texto(obtener("precio_unitario"))
    except ErrorIngesta as exc:
        raise ErrorIngesta(f"Fila {numero_fila}: {exc}") from exc
    if not codigo or not nombre:
        raise ErrorIngesta(f"Fila {numero_fila}: codigo y nombre son obligatorios")
    if len(codigo) > 50 or len(nombre) > 255:
        raise ErrorIngesta(f"Fila {numero_fila}: codigo o nombre excede el limite")
    if marca and len(marca) > 100:
        raise ErrorIngesta(f"Fila {numero_fila}: marca excede 100 caracteres")
    descuento = obtener("descuentos")
    try:
        precio = leer_precio(obtener("precio"))
        descuentos = leer_precio(descuento, campo="descuento") if texto(descuento) else Decimal("0.00")
    except ErrorIngesta as exc:
        raise ErrorIngesta(f"Fila {numero_fila}: {exc}") from exc
    producto = {
        "codigo": codigo,
        "nombre": nombre,
        "marca": marca,
        "precio": precio,
        "descuentos": descuentos,
        "descripcion": descripcion,
        **({"presentacion": presentacion} if presentacion else {}),
        **({"descuento_oferta": descuentos} if texto(descuento) else {}),
    }
    if precio_unitario and not producto["descripcion"]:
        producto["descripcion"] = f"Precio unitario: {precio_unitario}"
    cantidad_disponible = obtener("cantidad_disponible_proveedor")
    if texto(cantidad_disponible):
        try:
            cantidad = leer_precio(cantidad_disponible, campo="cantidad disponible")
        except ErrorIngesta as exc:
            raise ErrorIngesta(f"Fila {numero_fila}: {exc}") from exc
        if cantidad != cantidad.to_integral_value():
            raise ErrorIngesta(f"Fila {numero_fila}: cantidad disponible no entera")
        producto["cantidad_disponible_proveedor"] = int(cantidad)
    politica = normalizar_texto(obtener("politica_ventas"))
    if politica:
        producto["politica_ventas"] = politica[:4000]
    proveedor = normalizar_texto(obtener("proveedor"))
    if proveedor:
        if len(proveedor) > 255:
            raise ErrorIngesta(f"Fila {numero_fila}: proveedor excede 255 caracteres")
        producto["proveedor"] = proveedor
    telefono = normalizar_texto(obtener("telefono"))
    if telefono:
        if len(telefono) > 40:
            raise ErrorIngesta(f"Fila {numero_fila}: telefono excede 40 caracteres")
        producto["telefono"] = telefono
    correo = normalizar_texto(obtener("correo"))
    if correo:
        if len(correo) > 255:
            raise ErrorIngesta(f"Fila {numero_fila}: correo excede 255 caracteres")
        producto["correo"] = correo
    moneda = normalizar_texto(obtener("moneda")).upper()
    if moneda:
        if moneda not in {"USD", "VES"}:
            raise ErrorIngesta(f"Fila {numero_fila}: moneda invalida; use USD o VES")
        producto["moneda"] = moneda
    iva = obtener("iva")
    if texto(iva):
        try:
            porcentaje_iva = leer_precio(str(iva).replace("%", ""), campo="IVA")
        except ErrorIngesta as exc:
            raise ErrorIngesta(f"Fila {numero_fila}: {exc}") from exc
        if porcentaje_iva > 100:
            raise ErrorIngesta(f"Fila {numero_fila}: porcentaje de IVA invalido")
        producto["iva_oferta"] = porcentaje_iva
    iva_incluido = obtener("iva_incluido")
    if texto(iva_incluido):
        valor_iva = clave(iva_incluido)
        if valor_iva in {"si", "yes", "true", "1", "incluido", "incluida"}:
            producto["iva_incluido"] = True
        elif valor_iva in {"no", "false", "0", "noincluido", "noincluida"}:
            producto["iva_incluido"] = False
        else:
            raise ErrorIngesta(f"Fila {numero_fila}: indique si el precio incluye IVA")
    if origen:
        producto["origen_ubicacion"] = {clave: valor for clave, valor in origen.items() if valor is not None}
    return producto


def extraer_filas(filas: Iterable[Iterable[Any]], *, permitir_posicional: bool = False, desplazamiento: int = 0, precio_indice: int | None = None, columnas_forzadas: dict[str, int] | None = None, indice_cabecera_forzado: int | None = None, origen_base: dict[str, Any] | None = None) -> tuple[list[dict[str, Any]], int, list[str]]:
    try:
        from app.services import etl_service
        limite_filas = etl_service.MAX_FILAS_ARCHIVO
    except (ImportError, AttributeError):
        limite_filas = MAX_FILAS_ARCHIVO
    iterador = iter(filas)
    prefijo: list[list[Any]] = []
    indice_cabecera: int | None = indice_cabecera_forzado
    columnas: dict[str, int] | None = columnas_forzadas
    if columnas is not None and indice_cabecera is not None:
        iterador = itertools.islice(iter(filas), indice_cabecera + 1, None)
    else:
        for indice in range(100):
            try:
                fila = list(next(iterador))
            except StopIteration:
                break
            columnas = mapear_cabecera(fila)
            if columnas is not None:
                indice_cabecera = indice
                break
            prefijo.append(fila)
    if columnas is not None and precio_indice is not None:
        columnas = {**columnas, "precio": precio_indice}
    if columnas is None:
        if not permitir_posicional:
            raise CabeceraIngestaAusente("No se encontro una cabecera reconocible de codigo, nombre y precio")
        if prefijo and es_fila_de_cabecera(prefijo[0]):
            parcial = campos_de_cabecera(prefijo[0])
            faltan = [campo for campo in ("codigo", "nombre", "precio") if campo not in parcial]
            if set(parcial) & {"codigo", "nombre", "precio"} and faltan:
                raise CabeceraIngestaAusente("La cabecera no contiene las columnas obligatorias: " + ", ".join(faltan))
        columnas = {campo: indice for indice, campo in enumerate(TXT_COLUMNAS_POSICIONALES)}
        indice_cabecera = -1
    filas_datos = iterador if indice_cabecera >= 0 else itertools.chain(prefijo, iterador)
    numero_inicio = indice_cabecera + 2 + desplazamiento if indice_cabecera >= 0 else 1 + desplazamiento
    productos: list[dict[str, Any]] = []
    errores: list[str] = []
    cantidad_errores = 0
    cantidad_con_datos = 0
    cantidad_filas_leidas = 0
    for indice, fila in enumerate(filas_datos, start=numero_inicio):
        cantidad_filas_leidas += 1
        if cantidad_filas_leidas > MAX_LINEAS_TEXTO_ARCHIVO:
            raise ErrorIngesta(f"El archivo supera el maximo de {MAX_LINEAS_TEXTO_ARCHIVO} lineas de texto")
        fila = list(fila)
        if not any(texto(valor) for valor in fila):
            continue
        cantidad_con_datos += 1
        if cantidad_con_datos > limite_filas:
            raise ErrorIngesta(f"El archivo supera el maximo de {limite_filas} filas")
        try:
            if indice_cabecera == -1 and len(fila) > len(TXT_COLUMNAS_POSICIONALES):
                raise ErrorIngesta(f"Fila {indice}: el orden posicional admite maximo {len(TXT_COLUMNAS_POSICIONALES)} columnas")
            origen = {**origen_base, "fila": indice} if origen_base is not None else None
            productos.append(producto_desde_fila(fila, columnas, indice, origen=origen))
        except ErrorIngesta as exc:
            cantidad_errores += 1
            if len(errores) < MAX_ERRORES_DETALLE:
                errores.append(str(exc))
    if not productos and not cantidad_errores:
        raise ErrorIngesta("El archivo no contiene productos")
    if not productos:
        raise ArchivoSinFilasValidas(cantidad_errores, "No se encontro ninguna fila valida: " + "; ".join(errores))
    return productos, cantidad_errores, errores
