from pathlib import Path
from types import SimpleNamespace

import pytest

from app.config import Settings
from app.services import dbisam_snapshot


def _preparar_tabla(monkeypatch, tmp_path: Path, lector):
    ruta = tmp_path / "Tabla.dat"
    ruta.write_bytes(b"tabla")
    monkeypatch.setattr(
        dbisam_snapshot,
        "_TABLAS",
        (dbisam_snapshot._DefinicionTabla("Tabla.dat", ("CODIGO", "VALOR")),),
    )
    monkeypatch.setattr(
        dbisam_snapshot, "_leer_tabla_dbisam_directo", lector
    )
    monkeypatch.setattr(
        dbisam_snapshot, "_validar_relaciones", lambda _filas, _ausentes: None
    )
    monkeypatch.setattr(
        dbisam_snapshot,
        "_estado",
        dbisam_snapshot.EstadoSnapshotDBISAM(snapshot=None),
    )
    return ruta


def test_publica_snapshot_inmutable_y_atiende_proyecciones(
    monkeypatch, tmp_path
):
    ruta = _preparar_tabla(
        monkeypatch,
        tmp_path,
        lambda _ruta, _campos: [
            {"CODIGO": "A-1", "VALOR": 12},
            {"CODIGO": "A-2", "VALOR": 8},
        ],
    )

    snapshot = dbisam_snapshot.refrescar_snapshot(tmp_path)
    monkeypatch.setattr(
        dbisam_snapshot,
        "_leer_tabla_dbisam_directo",
        lambda *_args: pytest.fail("la consulta no debe volver a leer el archivo"),
    )

    assert dbisam_snapshot.leer_tabla_dbisam(ruta, ("CODIGO",)) == [
        {"CODIGO": "A-1"},
        {"CODIGO": "A-2"},
    ]
    assert dbisam_snapshot.obtener_estado().snapshot is snapshot
    assert dbisam_snapshot.obtener_metadatos()["estado"] == "disponible"
    with pytest.raises(TypeError):
        snapshot.filas["Tabla.dat"][0]["VALOR"] = 20


def test_refresco_usa_la_ruta_configurada_si_no_se_indica_raiz(
    monkeypatch, tmp_path
):
    _preparar_tabla(
        monkeypatch,
        tmp_path,
        lambda _ruta, _campos: [{"CODIGO": "A-1", "VALOR": 12}],
    )
    monkeypatch.setattr(
        dbisam_snapshot,
        "get_settings",
        lambda: SimpleNamespace(dbisam_data_path=tmp_path),
    )

    snapshot = dbisam_snapshot.refrescar_snapshot()

    assert snapshot.raiz == tmp_path.resolve()


def test_settings_admite_ruta_unc_de_dbisam(monkeypatch):
    ruta = "//servidor/a2_app_soft_b&s_$/a2_FIPCA_SE/Empre001/Data"
    monkeypatch.setenv("DBISAM_DATA_PATH", ruta)

    assert Settings().dbisam_data_path.as_posix() == ruta


def test_refresco_fallido_conserva_ultimo_snapshot_y_marca_estado(
    monkeypatch, tmp_path
):
    ruta = _preparar_tabla(
        monkeypatch,
        tmp_path,
        lambda _ruta, _campos: [{"CODIGO": "A-1", "VALOR": 12}],
    )
    snapshot = dbisam_snapshot.refrescar_snapshot(tmp_path)
    monkeypatch.setattr(
        dbisam_snapshot,
        "_leer_tabla_dbisam_directo",
        lambda *_args: (_ for _ in ()).throw(OSError("lectura interrumpida")),
    )

    with pytest.raises(OSError, match="lectura interrumpida"):
        dbisam_snapshot.refrescar_snapshot(tmp_path)

    assert dbisam_snapshot.obtener_estado().snapshot is snapshot
    assert dbisam_snapshot.obtener_metadatos()["estado"] == "desactualizada"
    assert dbisam_snapshot.leer_tabla_dbisam(ruta, ("VALOR",)) == [
        {"VALOR": 12}
    ]


def test_descarta_captura_si_el_archivo_cambia_durante_lectura(
    monkeypatch, tmp_path
):
    ruta = _preparar_tabla(
        monkeypatch,
        tmp_path,
        lambda ruta, _campos: (
            ruta.write_bytes(b"cambio"),
            [{"CODIGO": "A-1", "VALOR": 12}],
        )[1],
    )

    with pytest.raises(OSError, match="cambiaron durante la captura"):
        dbisam_snapshot.refrescar_snapshot(tmp_path)

    assert dbisam_snapshot.obtener_estado().snapshot is None
    with pytest.raises(dbisam_snapshot.SnapshotDBISAMNoDisponible):
        dbisam_snapshot.leer_tabla_dbisam(ruta, ("CODIGO",))


def test_solicitud_conserva_la_version_fijada_durante_un_refresco(
    monkeypatch, tmp_path
):
    filas = [{"CODIGO": "A-1", "VALOR": 1}]
    ruta = _preparar_tabla(
        monkeypatch, tmp_path, lambda _ruta, _campos: filas
    )
    dbisam_snapshot.refrescar_snapshot(tmp_path)

    with dbisam_snapshot.usar_snapshot():
        filas[0]["VALOR"] = 2
        dbisam_snapshot.refrescar_snapshot(tmp_path)
        assert dbisam_snapshot.leer_tabla_dbisam(ruta, ("VALOR",)) == [
            {"VALOR": 1}
        ]

    assert dbisam_snapshot.leer_tabla_dbisam(ruta, ("VALOR",)) == [
        {"VALOR": 2}
    ]


def test_validacion_descarta_catalogo_con_codigos_duplicados():
    filas = {
        "Sinventario.dat": (
            {"FI_CODIGO": "A-1"},
            {"FI_CODIGO": "A-1"},
        ),
        "SinvDep.dat": (),
        "Scategoria.dat": (),
        "Sdepositos.dat": (),
        "Anulaciones/SOperacionInv.dat": (),
        "SOperacionInv.dat": (),
        "SDetalleVenta.dat": (),
    }

    with pytest.raises(ValueError, match="vacíos o duplicados"):
        dbisam_snapshot._validar_relaciones(filas, frozenset())


def test_validacion_descarta_existencias_con_deposito_sin_catalogo():
    filas = {
        "Sinventario.dat": ({"FI_CODIGO": "A-1"},),
        "SinvDep.dat": (
            {
                "FT_CODIGOPRODUCTO": "A-1",
                "FT_CODIGODEPOSITO": 1,
                "FT_EXISTENCIA": 2,
            },
        ),
        "Scategoria.dat": (),
        "Sdepositos.dat": ({"FDP_CODIGO": 2},),
        "Anulaciones/SOperacionInv.dat": (),
        "SOperacionInv.dat": (),
        "SDetalleVenta.dat": (),
    }

    with pytest.raises(ValueError, match="depósitos ausentes"):
        dbisam_snapshot._validar_relaciones(filas, frozenset())


def test_inconsistencia_de_compras_no_bloquea_snapshot_de_ventas():
    filas = {
        "Sinventario.dat": ({"FI_CODIGO": "A-1"},),
        "SinvDep.dat": (),
        "Scategoria.dat": (),
        "Sdepositos.dat": (),
        "Anulaciones/SOperacionInv.dat": (),
        "SOperacionInv.dat": (
            {
                "FTI_AUTOINCREMENT": 1,
                "FTI_DOCUMENTO": "COMPRA-1",
                "FTI_TIPO": 6,
                "FTI_STATUS": 1,
                "FTI_VISIBLE": True,
                "FTI_TOTALNETO": 10.0,
            },
        ),
        "SDetalleVenta.dat": (),
        "SDetalleCompra.dat": (
            {
                "FDI_OPERACION_AUTOINCREMENT": 1,
                "FDI_DOCUMENTO": "DOCUMENTO-HISTORICO",
                "FDI_TIPOOPERACION": 6,
                "FDI_STATUS": 1,
            },
        ),
    }

    dbisam_snapshot._validar_relaciones(filas, frozenset())
