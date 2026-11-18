"""Pruebas del visor: confinamiento de rutas y ventana de Excel.

El boton "Ver en el catalogo" sirve el original sin exponer ``UPLOADS_DIR`` y,
para Excel, arma una ventana de filas en HTML. Aqui se comprueba que la ruta
del original no pueda salir del directorio de cargas y que la ventana acote
filas, incluya la cabecera y marque la fila objetivo.
"""

from __future__ import annotations

import pytest
from openpyxl import Workbook

from app.services import visor_service


def _guardar_libro(ruta, filas):
    libro = Workbook()
    hoja = libro.active
    for fila in filas:
        hoja.append(fila)
    libro.save(ruta)
    return ruta


# ---------------------------------------------------------------------
# Confinamiento de la ruta del original
# ---------------------------------------------------------------------

def test_resolver_original_rechaza_rutas_fuera_del_directorio():
    for ruta in ("../fuera.xlsx", "sub/carpeta.xlsx", "..\\fuera.pdf"):
        with pytest.raises(visor_service.ErrorVisor):
            visor_service.resolver_original(ruta)


def test_resolver_original_rechaza_ruta_vacia():
    for ruta in (None, "", "   "):
        with pytest.raises(visor_service.ErrorVisor):
            visor_service.resolver_original(ruta)


def test_resolver_original_acepta_un_nombre_simple():
    ruta = visor_service.resolver_original("archivo-uuid.xlsx")
    assert ruta.name == "archivo-uuid.xlsx"


def test_nombre_descarga_limpia_caracteres_peligrosos():
    assert visor_service.nombre_descarga('mal"o\r\n.xlsx') == "malo.xlsx"
    assert visor_service.nombre_descarga("ruta/Catalogo.xlsx") == "Catalogo.xlsx"
    assert visor_service.nombre_descarga("") == "catalogo"


# ---------------------------------------------------------------------
# Ventana del XLSX
# ---------------------------------------------------------------------

def test_ventana_xlsx_acota_las_filas_y_marca_el_objetivo(tmp_path):
    ruta = _guardar_libro(
        tmp_path / "catalogo.xlsx",
        [["Numero", "Producto"]]
        + [[numero, "Producto %d" % numero] for numero in range(2, 80)],
    )

    ventana = visor_service.ventana_xlsx(ruta, hoja_indice=0, fila=50)

    numeros = [fila["numero"] for fila in ventana["filas"]]
    assert ventana["fila_objetivo"] == 50
    assert numeros == sorted(numeros)
    assert 50 in numeros
    assert len(numeros) <= 2 * visor_service.VENTANA_FILAS_MARGEN + 1
    objetivo = [fila for fila in ventana["filas"] if fila["objetivo"]]
    assert len(objetivo) == 1
    assert objetivo[0]["celdas"][0] == "50"


def test_ventana_xlsx_incluye_la_cabecera_cuando_queda_arriba(tmp_path):
    ruta = _guardar_libro(
        tmp_path / "catalogo.xlsx",
        [["Codigo", "Nombre"]]
        + [["A-%d" % numero, "Producto %d" % numero] for numero in range(2, 80)],
    )

    ventana = visor_service.ventana_xlsx(ruta, hoja_indice=0, fila=60, cabecera=1)

    numeros = [fila["numero"] for fila in ventana["filas"]]
    assert 1 in numeros
    assert 60 in numeros
    assert numeros == sorted(numeros)


def test_ventana_xlsx_hoja_inexistente_falla(tmp_path):
    ruta = _guardar_libro(tmp_path / "catalogo.xlsx", [["Codigo"], ["A-1"]])

    with pytest.raises(visor_service.ErrorVisor):
        visor_service.ventana_xlsx(ruta, hoja_indice=5, fila=1)


def test_ventana_xlsx_ubicacion_invalida_falla(tmp_path):
    ruta = _guardar_libro(tmp_path / "catalogo.xlsx", [["Codigo"], ["A-1"]])

    with pytest.raises(visor_service.ErrorVisor):
        visor_service.ventana_xlsx(ruta, hoja_indice=0, fila=0)
