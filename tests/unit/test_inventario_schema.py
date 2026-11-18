"""Validaciones de los datos de contacto de una cotizacion."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.schemas.inventario_schema import (
    MetadatosCatalogo,
    ProductoBusqueda,
    ProductoDetalle,
    precios_con_iva,
)


def metadatos(**cambios):
    datos = {
        "proveedor": "Ferre-Inversiones Pérez C.A.",
        "vendedor": "María José Pérez",
    }
    datos.update(cambios)
    return MetadatosCatalogo(**datos)


@pytest.mark.parametrize(
    "proveedor",
    [
        "Ferre-Inversiones Pérez C.A.",
        "3M",
        "3JGT CONEXIONES DE RIEGO 2026",
        "Distribuidora_Gomez",
        "GLOBAL COMPANY DOLARES $",
        "Casa & Hogar (Centro)",
        "Acme/Sur #2",
    ],
)
def test_acepta_nombres_comerciales_comunes(proveedor):
    assert metadatos(proveedor=proveedor).proveedor == proveedor


@pytest.mark.parametrize("proveedor", ["", "  ", "_Proveedor", "Proveedor!?"])
def test_rechaza_nombre_de_proveedor_con_formato_invalido(proveedor):
    with pytest.raises(ValidationError):
        metadatos(proveedor=proveedor)


def test_acepta_metadatos_sin_datos_de_contacto():
    datos = MetadatosCatalogo.model_validate(
        {
            "proveedor": "Ferre-Inversiones Pérez C.A.",
            "vendedor": "",
            "telefono_vendedor": "",
            "correo_vendedor": "",
        }
    )

    assert datos.vendedor is None
    assert datos.telefono_vendedor is None
    assert datos.correo_vendedor is None


@pytest.mark.parametrize("vendedor", ["María José Pérez", "Jean-Luc O'Neil", "J. Pérez"])
def test_acepta_nombre_de_vendedor_segun_regla_del_sistema(vendedor):
    assert metadatos(vendedor=vendedor).vendedor == vendedor


@pytest.mark.parametrize("vendedor", ["Vendedor2", "123", "Ana_"])
def test_rechaza_nombre_de_vendedor_con_formato_invalido(vendedor):
    with pytest.raises(ValidationError):
        metadatos(vendedor=vendedor)


def test_rechaza_vendedor_invalido_solo_cuando_se_indica():
    with pytest.raises(ValidationError):
        metadatos(vendedor="Vendedor2")


@pytest.mark.parametrize(
    "telefono",
    ["0412-1234567", "+58 (412) 123.4567", "2125551234"],
)
def test_acepta_telefonos_con_formato_comun(telefono):
    assert metadatos(telefono_vendedor=telefono).telefono_vendedor == telefono


@pytest.mark.parametrize("telefono", ["12345", "+58 ABC 1234567", "1234567890123456"])
def test_rechaza_telefono_con_formato_invalido(telefono):
    with pytest.raises(ValidationError):
        metadatos(telefono_vendedor=telefono)


def test_acepta_correo_con_patron_del_sistema():
    assert (
        metadatos(correo_vendedor="Compras+Catalogos@ferreteria.test")
        .correo_vendedor
        == "compras+catalogos@ferreteria.test"
    )


@pytest.mark.parametrize("correo", ["ventas@-empresa.com", "nombre..apellido@empresa.com"])
def test_rechaza_correo_que_no_cumple_patron_del_sistema(correo):
    with pytest.raises(ValidationError):
        metadatos(correo_vendedor=correo)


@pytest.mark.parametrize(
    ("precio", "iva_incluido", "esperado"),
    [
        # No lo menciona: se muestran los dos, con IVA = precio + 16 %.
        (10.0, None, (10.0, 11.6)),
        # El catalogo ya incluye IVA: el precio es el final.
        (11.6, True, (10.0, 11.6)),
        # El catalogo aclara que NO incluye IVA: solo el precio sin IVA.
        (10.0, False, (10.0, None)),
        # Sin tasa no hay precio con IVA que inventar.
        (10.0, None, (10.0, 11.6)),
    ],
)
def test_precios_con_iva_deriva_los_dos_precios(precio, iva_incluido, esperado):
    assert precios_con_iva(precio, 16.0, iva_incluido) == esperado


def test_precios_con_iva_sin_tasa_no_inventa_el_impuesto():
    assert precios_con_iva(10.0, 0.0, None) == (10.0, None)


def test_producto_busqueda_deriva_precios_con_iva():
    producto = ProductoBusqueda(
        id=1, nombre="Martillo", precio=10.0, iva=16.0, iva_incluido=None
    )
    assert producto.precio_sin_iva == 10.0
    assert producto.precio_con_iva == 11.6


def test_producto_detalle_solo_sin_iva_cuando_el_catalogo_no_lo_incluye():
    producto = ProductoDetalle(
        id=1,
        nombre="Martillo",
        precio=10.0,
        moneda="USD",
        iva=16.0,
        descuentos=0.0,
        stock=0,
        iva_incluido=False,
    )
    assert producto.precio_sin_iva == 10.0
    assert producto.precio_con_iva is None
