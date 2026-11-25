"""Pruebas del formato, programacion y rotacion de respaldos."""

import io
import json
import subprocess
import tarfile
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from app.config import RAIZ_PROYECTO
from app.services import respaldo_service, respaldo_worker
from app.services.respaldo_service import ErrorRespaldos, RespaldosNoConfigurados


ZONA = ZoneInfo("America/Caracas")


def _preparar(tmp_path, monkeypatch):
    respaldos = tmp_path / "Respaldos"
    cargas = tmp_path / "uploads"
    cargas.mkdir()
    ajustes = SimpleNamespace(
        backup_dir=respaldos,
        uploads_dir=cargas,
        backup_host_path="../Respaldos",
    )
    monkeypatch.setattr(respaldo_service, "get_settings", lambda: ajustes)
    monkeypatch.setattr(respaldo_worker, "get_settings", lambda: ajustes)
    monkeypatch.setenv("BACKUP_DB_USER", "admin")
    monkeypatch.setenv("BACKUP_DB_PASSWORD", "secreto-de-prueba")
    monkeypatch.setenv("BACKUP_DB_HOST", "db")
    return respaldos, cargas


def test_programacion_inicial_es_semanal_lunes_a_las_dos(tmp_path, monkeypatch):
    _preparar(tmp_path, monkeypatch)

    programacion = respaldo_service.obtener_programacion()

    assert programacion["automaticos_activos"] is True
    assert programacion["dia_semana"] == 0
    assert programacion["hora"] == "02:00"
    assert programacion["zona_horaria"] == "America/Caracas"
    assert programacion["retencion"] == 1


def test_rechaza_destino_dentro_del_repositorio(monkeypatch):
    ajustes = SimpleNamespace(
        backup_dir=RAIZ_PROYECTO / "respaldos-test",
        uploads_dir=RAIZ_PROYECTO / "uploads",
    )
    monkeypatch.setattr(respaldo_service, "get_settings", lambda: ajustes)

    with pytest.raises(RespaldosNoConfigurados, match="fuera del repositorio"):
        respaldo_service.obtener_directorio()


def test_solicitud_manual_persistida_y_no_acepta_id_de_ruta(tmp_path, monkeypatch):
    _preparar(tmp_path, monkeypatch)

    trabajo = respaldo_service.crear_trabajo_manual(17)

    assert trabajo["estado"] == "pendiente"
    assert respaldo_service.obtener_trabajo(trabajo["id"])["solicitado_por"] == 17
    assert respaldo_service.obtener_trabajo("../programacion") is None


def test_solicitud_restauracion_solo_acepta_archivo_valido_en_carpeta(
    tmp_path, monkeypatch
):
    directorio, _ = _preparar(tmp_path, monkeypatch)
    directorio.mkdir()
    nombre = "ferreteria-respaldo-20261125-135616-aaaaaaaa.tar.gz"
    (directorio / nombre).write_bytes(b"respaldo")

    trabajo = respaldo_service.crear_trabajo_restauracion(17, nombre)

    assert trabajo["tipo"] == "restauracion"
    assert trabajo["archivo"] == nombre
    with pytest.raises(ErrorRespaldos, match="no es valido"):
        respaldo_service.crear_trabajo_restauracion(17, "../respaldo.tar.gz")


def test_programacion_ejecuta_lunes_a_las_dos_hora_caracas():
    programacion = {
        "automaticos_activos": True,
        "dia_semana": 0,
        "hora": "02:00",
        "vigente_desde": datetime(2026, 1, 4, 12, tzinfo=ZONA).isoformat(),
    }

    instante = respaldo_worker._hora_programada(
        programacion,
        datetime(2026, 1, 5, 2, 1, tzinfo=ZONA),
    )

    assert instante == datetime(2026, 1, 5, 2, tzinfo=ZONA)


def test_trabajo_programado_es_idempotente(tmp_path, monkeypatch):
    _preparar(tmp_path, monkeypatch)
    instante = datetime(2026, 1, 5, 2, tzinfo=ZONA)

    primero = respaldo_service.crear_trabajo_programado(instante)
    repetido = respaldo_service.crear_trabajo_programado(instante)

    assert primero is not None
    assert repetido is None


def test_worker_reencola_trabajo_interrumpido(tmp_path, monkeypatch):
    _preparar(tmp_path, monkeypatch)
    trabajo = respaldo_service.crear_trabajo_manual(17)
    trabajo.update({"estado": "ejecutando", "iniciado_en": "2026-01-05T02:00:00-04:00"})
    respaldo_service.actualizar_trabajo(trabajo)

    respaldo_worker._recuperar_trabajos_interrumpidos()

    recuperado = respaldo_service.obtener_trabajo(trabajo["id"])
    assert recuperado["estado"] == "pendiente"
    assert "iniciado_en" not in recuperado


def test_respaldo_incluye_bases_y_archivos_y_conserva_solo_el_nuevo(
    tmp_path, monkeypatch
):
    directorio, cargas = _preparar(tmp_path, monkeypatch)
    (cargas / "catalogo.pdf").write_bytes(b"catalogo")
    directorio.mkdir()
    antiguo = directorio / "ferreteria-respaldo-anterior.tar.gz"
    antiguo.write_bytes(b"respaldo anterior")
    monkeypatch.setattr(respaldo_worker.shutil, "which", lambda _: "pg_dump")

    def exportar(argumentos, **_opciones):
        archivo = next(arg.split("=", 1)[1] for arg in argumentos if arg.startswith("--file="))
        Path(archivo).write_bytes(b"dump")
        return subprocess.CompletedProcess(argumentos, 0, "", "")

    monkeypatch.setattr(respaldo_worker.subprocess, "run", exportar)
    trabajo = {"id": "a" * 32}

    resultado = respaldo_worker._crear_archivo_respaldo(trabajo)
    archivo = directorio / resultado["archivo"]

    assert archivo.is_file()
    with tarfile.open(archivo, "r:gz") as respaldo:
        nombres = set(respaldo.getnames())
    assert "bases/ferreteria_rag.dump" in nombres
    assert "bases/ferreteria_usuarios.dump" in nombres
    assert "uploads/catalogo.pdf" in nombres
    assert "manifiesto.json" in nombres
    assert not antiguo.exists()


def test_fallo_de_dump_no_elimina_respaldo_previo(tmp_path, monkeypatch):
    directorio, _ = _preparar(tmp_path, monkeypatch)
    directorio.mkdir()
    anterior = directorio / "ferreteria-respaldo-anterior.tar.gz"
    anterior.write_bytes(b"respaldo anterior")
    monkeypatch.setattr(respaldo_worker.shutil, "which", lambda _: "pg_dump")
    monkeypatch.setattr(
        respaldo_worker.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(
            args, 1, "", "error de prueba"
        ),
    )

    with pytest.raises(ErrorRespaldos, match="No se pudo exportar"):
        respaldo_worker._crear_archivo_respaldo({"id": "b" * 32})

    assert anterior.is_file()
    assert not list(directorio.glob("*.partial"))


def test_restauracion_reemplaza_catalogos_y_ambas_bases(
    tmp_path, monkeypatch
):
    directorio, cargas = _preparar(tmp_path, monkeypatch)
    directorio.mkdir()
    (cargas / "catalogo-anterior.csv").write_text("anterior", encoding="utf-8")
    nombre = "ferreteria-respaldo-20261125-135616-aaaaaaaa.tar.gz"
    archivo_respaldo = directorio / nombre
    manifiesto = {
        "version_formato": 1,
        "bases": list(respaldo_worker.BASES),
        "incluye_cargas": True,
    }

    with tarfile.open(archivo_respaldo, "w:gz") as respaldo:
        contenido = json.dumps(manifiesto).encode("utf-8")
        entrada = tarfile.TarInfo("manifiesto.json")
        entrada.size = len(contenido)
        respaldo.addfile(entrada, io.BytesIO(contenido))
        for base in respaldo_worker.BASES:
            contenido = b"dump-" + base.encode()
            entrada = tarfile.TarInfo(f"bases/{base}.dump")
            entrada.size = len(contenido)
            respaldo.addfile(entrada, io.BytesIO(contenido))
        carpeta = tarfile.TarInfo("uploads")
        carpeta.type = tarfile.DIRTYPE
        respaldo.addfile(carpeta)
        contenido = b"restaurado"
        entrada = tarfile.TarInfo("uploads/catalogo-nuevo.csv")
        entrada.size = len(contenido)
        respaldo.addfile(entrada, io.BytesIO(contenido))

    restauradas = []
    permisos_restaurados = []
    monkeypatch.setattr(respaldo_worker, "_ambiente_pg", lambda: {})
    monkeypatch.setattr(
        respaldo_worker,
        "_crear_archivo_respaldo",
        lambda *_args, **_kwargs: {"archivo": "ferreteria-respaldo-previo.tar.gz"},
    )
    monkeypatch.setattr(
        respaldo_worker,
        "_restaurar_base",
        lambda base, *_args: restauradas.append(base),
    )
    monkeypatch.setattr(
        respaldo_worker,
        "_restablecer_permisos_aplicacion",
        lambda base, *_args: permisos_restaurados.append(base),
    )
    monkeypatch.setattr(
        respaldo_worker, "_rotar_respaldos", lambda *_args, **_kwargs: []
    )

    resultado = respaldo_worker._restaurar_archivo_respaldo(
        {"id": "b" * 32, "archivo": nombre}
    )

    assert restauradas == list(respaldo_worker.BASES)
    assert permisos_restaurados == list(respaldo_worker.BASES)
    assert resultado["archivo"] == nombre
    assert not (cargas / "catalogo-anterior.csv").exists()
    assert (cargas / "catalogo-nuevo.csv").read_text(encoding="utf-8") == "restaurado"
    assert not list(cargas.glob(".restauracion-*"))


def test_restauracion_rechaza_rutas_inseguras_antes_de_crear_copia(
    tmp_path, monkeypatch
):
    directorio, _ = _preparar(tmp_path, monkeypatch)
    directorio.mkdir()
    nombre = "ferreteria-respaldo-20261125-135616-aaaaaaaa.tar.gz"
    archivo_respaldo = directorio / nombre
    manifiesto = {
        "version_formato": 1,
        "bases": list(respaldo_worker.BASES),
        "incluye_cargas": True,
    }
    with tarfile.open(archivo_respaldo, "w:gz") as respaldo:
        contenido = json.dumps(manifiesto).encode("utf-8")
        entrada = tarfile.TarInfo("manifiesto.json")
        entrada.size = len(contenido)
        respaldo.addfile(entrada, io.BytesIO(contenido))
        for base in respaldo_worker.BASES:
            contenido = b"dump"
            entrada = tarfile.TarInfo(f"bases/{base}.dump")
            entrada.size = len(contenido)
            respaldo.addfile(entrada, io.BytesIO(contenido))
        carpeta = tarfile.TarInfo("uploads")
        carpeta.type = tarfile.DIRTYPE
        respaldo.addfile(carpeta)
        escape = tarfile.TarInfo("uploads/../../escape.txt")
        escape.size = 0
        respaldo.addfile(escape, io.BytesIO(b""))

    monkeypatch.setattr(respaldo_worker, "_ambiente_pg", lambda: {})
    monkeypatch.setattr(
        respaldo_worker,
        "_crear_archivo_respaldo",
        lambda *_args, **_kwargs: pytest.fail("No debe crear una copia previa"),
    )

    with pytest.raises(ErrorRespaldos, match="rutas no validas"):
        respaldo_worker._restaurar_archivo_respaldo(
            {"id": "b" * 32, "archivo": nombre}
        )


def test_restauracion_pg_restore_es_atomica_y_reporta_errores(
    tmp_path, monkeypatch
):
    llamada = {}
    estado = {"retorno": 0}
    monkeypatch.setattr(respaldo_worker.shutil, "which", lambda _: "pg_restore")

    def ejecutar(argumentos, **opciones):
        llamada["argumentos"] = argumentos
        llamada["opciones"] = opciones
        return subprocess.CompletedProcess(
            argumentos, estado["retorno"], "", "error de prueba"
        )

    monkeypatch.setattr(respaldo_worker.subprocess, "run", ejecutar)

    respaldo_worker._restaurar_base(
        "ferreteria_rag", tmp_path / "ferreteria_rag.dump", {}
    )

    argumentos = llamada["argumentos"]
    assert "--clean" in argumentos
    assert "--if-exists" in argumentos
    assert "--single-transaction" in argumentos
    assert "--exit-on-error" in argumentos
    assert llamada["opciones"]["check"] is False

    estado["retorno"] = 1
    with pytest.raises(ErrorRespaldos, match="No se pudo restaurar"):
        respaldo_worker._restaurar_base(
            "ferreteria_rag", tmp_path / "ferreteria_rag.dump", {}
        )


def test_restauracion_reaplica_permisos_minimos_de_la_api(monkeypatch):
    llamada = {}
    monkeypatch.setattr(respaldo_worker.shutil, "which", lambda _: "psql")
    monkeypatch.setattr(
        respaldo_worker.subprocess,
        "run",
        lambda argumentos, **opciones: (
            llamada.update(argumentos=argumentos, opciones=opciones)
            or subprocess.CompletedProcess(argumentos, 0, "", "")
        ),
    )

    respaldo_worker._restablecer_permisos_aplicacion(
        "ferreteria_usuarios", {"PGUSER": "admin"}
    )

    argumentos = llamada["argumentos"]
    assert "--single-transaction" in argumentos
    sql = next(argumento for argumento in argumentos if argumento.startswith("--command="))
    assert "GRANT SELECT, INSERT ON bitacora TO app_ferreteria" in sql
    assert "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES" not in sql
