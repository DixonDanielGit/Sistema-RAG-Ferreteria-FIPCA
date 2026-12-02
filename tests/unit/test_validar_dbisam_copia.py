import struct
from datetime import date

import pytest

from scripts import validar_dbisam_copia


@pytest.fixture
def tablas_copia(monkeypatch, tmp_path):
    nombres = (
        "Sinventario.dat",
        "Scategoria.dat",
        "SinvDep.dat",
        "Sdepositos.dat",
        "SFixed.dat",
        "SOperacionInv.dat",
        "SDetalleVenta.dat",
        "Anulaciones/SOperacionInv.dat",
    )
    for nombre in nombres:
        ruta = tmp_path / nombre
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.touch()
        ruta.with_suffix(".idx").write_bytes(b"index")

    filas = {
        "Sinventario.dat": [
            {
                "FI_CODIGO": "P-1",
                "FI_DESCRIPCION": "Producto",
                "FI_CATEGORIA": "02",
            }
        ],
        "Scategoria.dat": [
            {"FD_CODIGO": "02", "FD_DESCRIPCION": "Categoría"}
        ],
        "SinvDep.dat": [
            {
                "FT_CODIGOPRODUCTO": "P-1",
                "FT_CODIGODEPOSITO": 1,
                "FT_EXISTENCIA": 2.0,
            }
        ],
        "Sdepositos.dat": [{"FDP_CODIGO": 1, "FDP_DESCRIPCION": "Deposito"}],
        "SFixed.dat": [],
        "SOperacionInv.dat": [
            {
                "FTI_AUTOINCREMENT": 7,
                "FTI_DOCUMENTO": "DOC-7",
                "FTI_TIPO": 11,
                "FTI_STATUS": 1,
                "FTI_VISIBLE": True,
                "FTI_TOTALNETO": 12.0,
            }
        ],
        "SDetalleVenta.dat": [
            {
                "FDI_OPERACION_AUTOINCREMENT": 7,
                "FDI_TIPOOPERACION": 11,
                "FDI_DOCUMENTO": "DOC-7",
                "FDI_CODIGO": "P-1",
                "FDI_CANTIDAD": 1.0,
                "FDI_STATUS": 1,
                "FDI_FECHAOPERACION": date(2026, 4, 4),
            },
            {
                "FDI_OPERACION_AUTOINCREMENT": 99,
                "FDI_TIPOOPERACION": 11,
                "FDI_DOCUMENTO": "HIST-99",
                "FDI_CODIGO": "P-1",
                "FDI_CANTIDAD": 1.0,
                "FDI_STATUS": 2,
                "FDI_FECHAOPERACION": date(2026, 4, 4),
            },
        ],
        "Anulaciones/SOperacionInv.dat": [
            {"FTI_AUTOINCREMENT": 88, "FTI_TIPO": 11}
        ],
    }

    def leer_tabla(ruta, _campos):
        return filas[ruta.relative_to(tmp_path).as_posix()]

    monkeypatch.setattr(validar_dbisam_copia, "leer_tabla_dbisam", leer_tabla)
    monkeypatch.setattr(
        validar_dbisam_copia, "_validar_esquema", lambda *_args: None
    )
    return tmp_path, filas


def test_comprueba_tipo_y_longitud_de_campos_en_cabecera(tmp_path):
    ruta = tmp_path / "Tabla.dat"
    cabecera = bytearray(0x200 + 768)
    struct.pack_into("<H", cabecera, 0x2F, 1)
    struct.pack_into("<H", cabecera, 0x200, 1)
    nombre = b"CODIGO"
    cabecera[0x202] = len(nombre)
    cabecera[0x203 : 0x203 + len(nombre)] = nombre
    struct.pack_into("<H", cabecera, 0x200 + 0xA4, 1)
    struct.pack_into("<H", cabecera, 0x200 + 0xA6, 6)
    ruta.write_bytes(cabecera)

    validar_dbisam_copia._validar_esquema(ruta, {"CODIGO": (1, 6)})

    with pytest.raises(
        validar_dbisam_copia.CopiaDBISAMInvalida,
        match="tipos o longitudes",
    ):
        validar_dbisam_copia._validar_esquema(ruta, {"CODIGO": (1, 7)})


def test_valida_relaciones_sin_exponer_registros(tablas_copia):
    directorio, _ = tablas_copia

    resumen = validar_dbisam_copia.validar_directorio(directorio)

    relaciones = resumen["relaciones"]
    assert relaciones["pares_producto_deposito_unicos"] == 1
    assert relaciones["categorias"] == 1
    assert relaciones["productos_con_categoria_huerfana"] == 0
    assert relaciones["productos_con_categoria_sin_descripcion"] == 0
    assert relaciones["productos_huerfanos_en_existencias"] == 0
    assert relaciones["detalles_vigentes_sin_cabecera"] == 0
    assert relaciones["detalles_tipo_11_sin_cabecera"] == 1
    assert relaciones["anulaciones_sin_cabecera"] == 1
    assert "DOC-7" not in repr(resumen)
    assert "Producto" not in repr(resumen)


def test_rechaza_pares_producto_deposito_duplicados(tablas_copia):
    directorio, filas = tablas_copia
    filas["SinvDep.dat"].append(dict(filas["SinvDep.dat"][0]))

    with pytest.raises(
        validar_dbisam_copia.CopiaDBISAMInvalida,
        match="claves repetidas",
    ):
        validar_dbisam_copia.validar_directorio(directorio)


def test_rechaza_categoria_de_producto_sin_maestro(tablas_copia):
    directorio, filas = tablas_copia
    filas["Sinventario.dat"][0]["FI_CATEGORIA"] = "99"

    with pytest.raises(
        validar_dbisam_copia.CopiaDBISAMInvalida,
        match="categorías sin descripción",
    ):
        validar_dbisam_copia.validar_directorio(directorio)


def test_rechaza_detalle_vigente_sin_cabecera(tablas_copia):
    directorio, filas = tablas_copia
    filas["SDetalleVenta.dat"][0]["FDI_OPERACION_AUTOINCREMENT"] = 99
    filas["SDetalleVenta.dat"][0]["FDI_DOCUMENTO"] = "DOC-99"

    with pytest.raises(
        validar_dbisam_copia.CopiaDBISAMInvalida,
        match="líneas vigentes",
    ):
        validar_dbisam_copia.validar_directorio(directorio)
