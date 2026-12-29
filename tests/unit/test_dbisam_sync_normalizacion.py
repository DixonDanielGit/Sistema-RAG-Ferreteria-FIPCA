import datetime as dt
import math
from decimal import Decimal

from app.services.dbisam_sync_normalizacion import (
    normalizar_existencia,
    normalizar_tasa,
    normalizar_venta_cabecera,
    normalizar_venta_linea,
)


def test_normalizar_cabecera_1899_y_visible_nulo():
    reg, incs = normalizar_venta_cabecera(
        {
            "FTI_AUTOINCREMENT": 100,
            "FTI_TIPO": 11,
            "FTI_DOCUMENTO": "  00001234  ",
            "FTI_STATUS": 1,
            "FTI_VISIBLE": None,
            "FTI_TOTALNETO": 25.5,
            "FTI_FACTORREFERENCIA": 1100.0,
            "FTI_FECHAEMISION": dt.datetime(2026, 12, 10, 0, 0),
            "FTI_HORA": None,
            "FTI_FECHAFACTURA": dt.date(1899, 12, 30),
            "FTI_DEPOSITOSOURCE": 1,
            "FTI_USER": 42,
        }
    )
    assert incs == []
    assert reg is not None
    assert reg["visible"] is False
    assert reg["documento"] == "00001234"
    assert reg["fecha_factura"] is None
    assert reg["emitida_en"] == dt.datetime(2026, 12, 10, 0, 0)
    assert reg["total_neto"] == Decimal("25.5")
    assert reg["id_usuario"] == 42


def test_normalizar_cabecera_limpia_nul_del_contacto_y_registra_incidencia():
    reg, incs = normalizar_venta_cabecera(
        {
            "FTI_AUTOINCREMENT": 101,
            "FTI_TIPO": 11,
            "FTI_PERSONACONTACTO": "María\x00   Pérez",
        }
    )

    assert reg is not None
    assert reg["cliente"] == "María Pérez"
    assert incs == [
        {
            "tabla": "dbisam_venta",
            "clave": "101:11",
            "motivo": "caracter_nul_normalizado",
            "datos": {
                "campo": "FTI_PERSONACONTACTO",
                "ocurrencias": 1,
            },
        }
    ]


def test_normalizar_linea_nan_y_sin_id():
    reg_none, incs_none = normalizar_venta_linea({"FDI_AUTOINCREMENT": None})
    assert reg_none is None
    assert incs_none[0]["motivo"] == "linea_sin_id"

    reg, incs = normalizar_venta_linea(
        {
            "FDI_AUTOINCREMENT": 5,
            "FDI_OPERACION_AUTOINCREMENT": 10,
            "FDI_TIPOOPERACION": 11,
            "FDI_CANTIDAD": math.nan,
            "FDI_FECHAOPERACION": dt.date(2026, 12, 9),
        }
    )
    assert reg is not None
    assert reg["cantidad"] is None
    assert any(i["motivo"] == "cantidad_invalida" for i in incs)


def test_normalizar_existencia_lote_nulo_y_tasa_invalida():
    ex, incs = normalizar_existencia(
        {
            "FT_CODIGOPRODUCTO": "P-01",
            "FT_CODIGODEPOSITO": 1,
            "FT_LOTE": None,
            "FT_EXISTENCIA": math.inf,
        }
    )
    assert ex is not None
    assert ex["lote"] == ""
    assert ex["existencia"] is None
    assert incs[0]["motivo"] == "cantidad_invalida"

    tasa, incs_t = normalizar_tasa({"FM_CODE": "ABC", "FM_DESCRIPCION": "Dolares", "FM_FACTOR": 100})
    assert tasa is None
    assert incs_t[0]["motivo"] == "clave_invalida"
