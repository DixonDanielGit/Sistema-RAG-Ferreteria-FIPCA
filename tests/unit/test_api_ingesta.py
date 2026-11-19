"""Pruebas de caja negra de las rutas HTTP de ingesta."""

import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.deps import usuario_actual
from app.api.v1 import inventario
from app.config import get_settings

# La ingesta se autoriza por capacidad, no por rol fijo: una cuenta puede
# tener `catalogos:ingestar` sin ser administradora (modelo de roles de 6_0).
PERMISOS_ADMIN = ("catalogos:ingestar", "catalogos:eliminar")
METADATOS = {
    "proveedor": "Proveedor de prueba",
    "vendedor": "Vendedora de prueba",
    "moneda": "USD",
}


def _datos_metadatos(*registros):
    return {"metadatos_catalogo": json.dumps(list(registros or [METADATOS]))}


def _app(usuario=None):
    aplicacion = FastAPI()
    aplicacion.include_router(inventario.router, prefix="/api/v1")

    def autorizar():
        return usuario or {"id": 9, "rol": "admin", "permisos": list(PERMISOS_ADMIN)}

    aplicacion.dependency_overrides[usuario_actual] = autorizar
    return aplicacion


def test_admin_carga_lote_y_recibe_resultado_por_archivo(monkeypatch):
    llamadas = []

    def procesar(nombre, contenido, id_usuario, selecciones, metadatos):
        llamadas.append((nombre, contenido, id_usuario, metadatos))
        return {
            "id_archivo": len(llamadas),
            "nombre": nombre,
            "tipo": nombre.rsplit(".", 1)[-1],
            "tamano_bytes": len(contenido),
            "estado": "ok" if nombre.endswith(".txt") else "rechazado",
            "filas_ok": 1 if nombre.endswith(".txt") else 0,
            "filas_error": 0,
            "detalle": None,
        }

    monkeypatch.setattr(inventario.etl_service, "procesar_archivo", procesar)
    cliente = TestClient(_app())

    respuesta = cliente.post(
        "/api/v1/inventario/ingesta",
        files=[
            ("archivos", ("catalogo.txt", b"SKU-1;Martillo;1.25", "text/plain")),
            ("archivos", ("datos.csv", b"a,b,c", "text/csv")),
        ],
        data=_datos_metadatos(
            METADATOS,
            {
                "proveedor": "Otro proveedor",
                "vendedor": "Otro vendedor",
                "moneda": "VES",
            },
        ),
    )

    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["total_archivos"] == 2
    assert cuerpo["archivos_ok"] == 1
    assert cuerpo["archivos_rechazados"] == 1
    assert [llamada[2] for llamada in llamadas] == [9, 9]
    assert [llamada[3]["proveedor"] for llamada in llamadas] == [
        "catalogo",
        "datos",
    ]


def test_acepta_nombre_de_proveedor_derivado_del_archivo(monkeypatch):
    recibidos = []

    def procesar(nombre, contenido, id_usuario, selecciones, metadatos):
        recibidos.append(metadatos["proveedor"])
        return {
            "id_archivo": 1,
            "nombre": nombre,
            "tipo": "pdf",
            "tamano_bytes": len(contenido),
            "estado": "ok",
            "filas_ok": 1,
            "filas_error": 0,
            "detalle": None,
        }

    monkeypatch.setattr(inventario.etl_service, "procesar_archivo", procesar)
    cliente = TestClient(_app())

    respuesta = cliente.post(
        "/api/v1/inventario/ingesta",
        files=[
            (
                "archivos",
                (
                    "GLOBAL COMPANY DOLARES $.pdf",
                    b"contenido",
                    "application/pdf",
                ),
            )
        ],
        data=_datos_metadatos(
            {
                "vendedor": "",
                "telefono_vendedor": "",
                "correo_vendedor": "",
                "moneda": "USD",
            }
        ),
    )

    assert respuesta.status_code == 200
    assert recibidos == ["GLOBAL COMPANY DOLARES $"]


def test_rechaza_nombre_de_archivo_no_valido_para_proveedor():
    cliente = TestClient(_app())
    respuesta = cliente.post(
        "/api/v1/inventario/ingesta",
        files=[("archivos", ("Proveedor?.xlsx", b"contenido", "application/octet-stream"))],
        data=_datos_metadatos(
            {
                "vendedor": "",
                "telefono_vendedor": "",
                "correo_vendedor": "",
                "moneda": "USD",
            }
        ),
    )

    assert respuesta.status_code == 400
    assert "nombre de proveedor invalido" in respuesta.json()["detail"]


def test_carga_exige_la_capacidad_de_ingesta(monkeypatch):
    llamada = False

    def procesar(*_):
        nonlocal llamada
        llamada = True

    monkeypatch.setattr(inventario.etl_service, "procesar_archivo", procesar)
    # Puede eliminar catalogos, pero no ingerirlos: la ruta debe rechazarlo.
    cliente = TestClient(
        _app(usuario={"id": 10, "rol": "ventas", "permisos": ["catalogos:eliminar"]})
    )

    respuesta = cliente.post(
        "/api/v1/inventario/ingesta",
        files=[("archivos", ("catalogo.txt", b"data", "text/plain"))],
    )

    assert respuesta.status_code == 403
    assert "permiso" in respuesta.json()["detail"]
    assert not llamada


def test_lote_vacio_y_lote_mayor_a_20_se_rechazan():
    cliente = TestClient(_app())

    vacio = cliente.post("/api/v1/inventario/ingesta")
    demasiados = cliente.post(
        "/api/v1/inventario/ingesta",
        files=[
            ("archivos", (f"{indice}.txt", b"a", "text/plain"))
            for indice in range(21)
        ],
        data=_datos_metadatos(*[METADATOS for _ in range(21)]),
    )

    assert vacio.status_code == 400
    assert demasiados.status_code == 400


def test_cada_archivo_requiere_metadatos_de_proveedor(monkeypatch):
    llamada = False

    def procesar(*_):
        nonlocal llamada
        llamada = True

    monkeypatch.setattr(inventario.etl_service, "procesar_archivo", procesar)
    cliente = TestClient(_app())

    respuesta = cliente.post(
        "/api/v1/inventario/ingesta",
        files=[("archivos", ("catalogo.pdf", b"contenido", "application/pdf"))],
    )

    assert respuesta.status_code == 400
    assert "proveedor" in respuesta.json()["detail"]
    assert not llamada


def test_lista_archivos_consulta_modelo_con_limite(monkeypatch):
    monkeypatch.setattr(inventario.inventario_model, "listar_archivos", lambda limite: [])
    cliente = TestClient(_app(usuario={"id": 10, "rol": "ventas"}))

    respuesta = cliente.get("/api/v1/inventario/archivos?limite=12")

    assert respuesta.status_code == 200
    assert respuesta.json() == []


def test_lista_archivos_admite_tamano_desconocido_en_registros_anteriores(monkeypatch):
    monkeypatch.setattr(
        inventario.inventario_model,
        "listar_archivos",
        lambda limite: [
            {
                "id_archivo": 12,
                "nombre": "catalogo-antiguo.pdf",
                "tipo": "pdf",
                "fecha_de_subida": None,
                "tamano_bytes": None,
                "estado": "error",
                "filas_ok": 0,
                "filas_error": 0,
                "detalle": None,
                "proveedor": None,
                "vendedor": None,
                "moneda": None,
            }
        ],
    )
    cliente = TestClient(_app(usuario={"id": 10, "rol": "ventas"}))

    respuesta = cliente.get("/api/v1/inventario/archivos")

    assert respuesta.status_code == 200
    assert respuesta.json()[0]["tamano_bytes"] is None


def test_previsualizar_archivo_sin_guardarlo(monkeypatch):
    llamada = {}

    def previsualizar(nombre, contenido, selecciones, ruta_json=None):
        llamada.update(nombre=nombre, contenido=contenido, selecciones=selecciones)
        return {
            "productos_detectados": 1,
            "filas_error": 0,
            "muestra": [{"codigo": "SKU-1", "nombre": "Martillo", "precio": "2.50"}],
            "detalle": None,
            "seleccion_pendiente": False,
            "opciones_precio": [],
        }

    monkeypatch.setattr(inventario.etl_service, "previsualizar_archivo", previsualizar)
    monkeypatch.setattr(
        inventario.inventario_model,
        "crear_archivo",
        lambda **_: {"id_archivo": 41},
    )
    cliente = TestClient(_app())

    respuesta = cliente.post(
        "/api/v1/inventario/previsualizacion",
        files=[("archivo", ("catalogo.txt", b"contenido", "text/plain"))],
        data={"selecciones_precio": '{"0": 3}'},
    )

    assert respuesta.status_code == 200
    assert respuesta.json()["productos_detectados"] == 1
    assert llamada == {
        "nombre": "catalogo.txt",
        "contenido": b"contenido",
        "selecciones": {0: 3},
    }


def test_previsualizacion_registra_el_archivo_pendiente_con_su_token(
    monkeypatch,
):
    """La previsualizacion deja un registro pendiente confirmado por token.

    Este registro es el que habilita la ingesta diferida. Sin el token (o sin
    su columna en la base) la carga falla aunque la extraccion sea correcta.
    """
    monkeypatch.setattr(
        inventario.etl_service,
        "previsualizar_archivo",
        lambda nombre, contenido, selecciones, ruta_json: {
            "productos_detectados": 1,
            "filas_error": 0,
            "muestra": [{"codigo": "SKU-1", "nombre": "Martillo", "precio": "2.50"}],
            "detalle": None,
            "seleccion_pendiente": False,
            "opciones_precio": [],
        },
    )
    creado = {}

    def crear_archivo(**datos):
        creado.update(datos)
        return {"id_archivo": 42}

    monkeypatch.setattr(inventario.inventario_model, "crear_archivo", crear_archivo)
    cliente = TestClient(_app())

    respuesta = cliente.post(
        "/api/v1/inventario/previsualizacion",
        files=[("archivo", ("catalogo.txt", b"contenido", "text/plain"))],
    )

    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["id_archivo"] == 42
    assert cuerpo["token"]
    assert creado["token_confirmacion"] == cuerpo["token"]
    assert creado["crear_proveedor"] is False
    assert creado["nombre"] == "catalogo.txt"


def test_previsualizacion_reutiliza_la_fila_pendiente_del_mismo_archivo(monkeypatch):
    """Repetir la previsualizacion de un Excel no crea una segunda fila.

    El catalogo Excel pide elegir la columna de precio y el cliente vuelve a
    previsualizar el mismo archivo. Si se insertara otra fila, el historial
    mostraria el mismo catalogo dos veces (una rechazada y una cargada).
    """
    token_previo = "11111111-1111-1111-1111-111111111111"
    reutilizada = {}

    # El extractor escribe el JSON en modo exclusivo: la previsualizacion
    # repetida debe borrar el anterior para poder reescribirlo.
    directorio = get_settings().uploads_dir.resolve()
    directorio.mkdir(parents=True, exist_ok=True)
    json_anterior = directorio / f"{token_previo}.productos.json"
    json_anterior.write_text("[]", encoding="utf-8")

    def previsualizar(nombre, contenido, selecciones, ruta_json):
        assert not Path(ruta_json).exists()
        Path(ruta_json).write_text('[{"codigo": "SKU-1"}]', encoding="utf-8")
        return {
            "productos_detectados": 1,
            "filas_error": 0,
            "muestra": [{"codigo": "SKU-1", "nombre": "Martillo", "precio": "2.50"}],
            "detalle": None,
            "seleccion_pendiente": False,
            "opciones_precio": [],
        }

    monkeypatch.setattr(
        inventario.etl_service, "previsualizar_archivo", previsualizar
    )
    monkeypatch.setattr(
        inventario.inventario_model,
        "archivo_previsualizacion",
        lambda token, id_usuario: {
            "id_archivo": 77,
            "ruta": "anterior.xlsx",
            "token_confirmacion": token,
        },
    )

    def reutilizar(id_archivo, id_usuario, **datos):
        reutilizada.update(datos, id_archivo=id_archivo, id_usuario=id_usuario)
        return {"id_archivo": id_archivo}

    def no_crear(**_datos):
        raise AssertionError("no debe crear otra fila para el mismo archivo")

    monkeypatch.setattr(
        inventario.inventario_model, "reutilizar_previsualizacion", reutilizar
    )
    monkeypatch.setattr(inventario.inventario_model, "crear_archivo", no_crear)
    cliente = TestClient(_app())

    respuesta = cliente.post(
        "/api/v1/inventario/previsualizacion",
        files=[("archivo", ("catalogo.xlsx", b"contenido", "application/vnd.ms-excel"))],
        data={"token_previo": token_previo, "selecciones_precio": '{"0": 2}'},
    )

    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["id_archivo"] == 77
    assert cuerpo["token"] == token_previo
    assert reutilizada["id_archivo"] == 77
    assert reutilizada["token_confirmacion"] == token_previo
    assert reutilizada["ruta"] == token_previo + ".xlsx"


def test_previsualizacion_ignora_un_token_previo_que_ya_no_esta_pendiente(
    monkeypatch,
):
    """Un token ajeno o ya confirmado no impide registrar la previsualizacion."""
    token_previo = "22222222-2222-2222-2222-222222222222"
    creado = {}

    monkeypatch.setattr(
        inventario.etl_service,
        "previsualizar_archivo",
        lambda nombre, contenido, selecciones, ruta_json: {
            "productos_detectados": 1,
            "filas_error": 0,
            "muestra": [{"codigo": "SKU-1", "nombre": "Martillo", "precio": "2.50"}],
            "detalle": None,
            "seleccion_pendiente": False,
            "opciones_precio": [],
        },
    )
    monkeypatch.setattr(
        inventario.inventario_model,
        "archivo_previsualizacion",
        lambda token, id_usuario: None,
    )

    def crear_archivo(**datos):
        creado.update(datos)
        return {"id_archivo": 88}

    monkeypatch.setattr(inventario.inventario_model, "crear_archivo", crear_archivo)
    cliente = TestClient(_app())

    respuesta = cliente.post(
        "/api/v1/inventario/previsualizacion",
        files=[("archivo", ("catalogo.xlsx", b"contenido", "application/vnd.ms-excel"))],
        data={"token_previo": token_previo},
    )

    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["id_archivo"] == 88
    assert cuerpo["token"] != token_previo
    assert creado["token_confirmacion"] == cuerpo["token"]


def test_ingesta_por_token_reusa_los_productos_pre_extraidos(monkeypatch, tmp_path):
    """La confirmacion no vuelve a extraer ni a subir el archivo original."""
    recibido = {}
    token = "a" * 32
    productos = [{"codigo": "SKU-1", "nombre": "Martillo", "precio": "2.50"}]
    directorio = tmp_path / "uploads-token"
    directorio.mkdir()
    (directorio / f"{token}.productos.json").write_text(
        json.dumps(productos), encoding="utf-8"
    )

    def archivo_por_token(token_buscado):
        recibido["token_buscado"] = token_buscado
        return {
            "id_archivo": 42,
            "nombre": "catalogo.txt",
            "ruta": "abc.txt",
        }

    def procesar(
        nombre,
        contenido,
        id_usuario,
        selecciones,
        metadatos,
        productos_pre_extraidos=None,
        id_archivo_existente=None,
    ):
        recibido.update(
            nombre=nombre,
            contenido=contenido,
            id_usuario=id_usuario,
            selecciones=selecciones,
            metadatos=metadatos,
            productos=productos_pre_extraidos,
            id_archivo=id_archivo_existente,
        )
        return {
            "id_archivo": id_archivo_existente,
            "nombre": nombre,
            "tipo": "txt",
            "tamano_bytes": 0,
            "estado": "ok",
            "filas_ok": 1,
            "filas_error": 0,
            "detalle": None,
        }

    monkeypatch.setattr(
        inventario.inventario_model, "archivo_por_token", archivo_por_token
    )
    monkeypatch.setattr(
        inventario, "_actualizar_archivo_con_proveedor", lambda id_archivo, metadatos: None
    )
    monkeypatch.setattr(inventario.etl_service, "procesar_archivo", procesar)
    monkeypatch.setattr(
        inventario,
        "get_settings",
        lambda: type(
            "Ajustes",
            (),
            {"uploads_dir": directorio},
        )(),
    )
    cliente = TestClient(_app())

    respuesta = cliente.post(
        "/api/v1/inventario/ingesta",
        data={
            "token": token,
            "metadatos_catalogo": json.dumps(
                {
                    "proveedor": "Proveedor de prueba",
                    "vendedor": "Vendedora de prueba",
                    "moneda": "USD",
                }
            ),
        },
    )

    assert respuesta.status_code == 200
    assert respuesta.json()["archivos_ok"] == 1
    assert recibido["token_buscado"] == token
    assert recibido["contenido"] == b""
    assert recibido["productos"] == productos
    assert recibido["id_archivo"] == 42
    assert recibido["metadatos"]["proveedor"] == "Proveedor de prueba"


def test_ingesta_envia_seleccion_de_precio_al_procesador(monkeypatch):
    recibidos = []

    def procesar(nombre, contenido, id_usuario, selecciones, metadatos):
        recibidos.append((nombre, contenido, id_usuario, selecciones, metadatos))
        return {
            "id_archivo": 31,
            "nombre": nombre,
            "tipo": "xlsx",
            "tamano_bytes": len(contenido),
            "estado": "ok",
            "filas_ok": 1,
            "filas_error": 0,
            "detalle": None,
        }

    monkeypatch.setattr(inventario.etl_service, "procesar_archivo", procesar)
    cliente = TestClient(_app())

    respuesta = cliente.post(
        "/api/v1/inventario/ingesta",
        files=[("archivos", ("catalogo.xlsx", b"original", "application/octet-stream"))],
        data={
            "selecciones_precio": '{"0": 7}',
            **_datos_metadatos(),
        },
    )

    assert respuesta.status_code == 200
    assert recibidos == [
        (
            "catalogo.xlsx",
            b"original",
            9,
            {0: 7},
            {
                **METADATOS,
                "proveedor": "catalogo",
                "telefono_vendedor": None,
                "correo_vendedor": None,
                "nota_proveedor": None,
            },
        )
    ]


def test_ingesta_en_proceso_bloquea_otra_con_409(monkeypatch):
    """La subida automatica es una por una: una segunda peticion concurrente
    no debe colarse (409), ni ejecutar un solo archivo."""

    def procesar(*_):
        raise AssertionError("Nada debe procesarse con la cerradura ocupada")

    monkeypatch.setattr(inventario.etl_service, "procesar_archivo", procesar)
    cliente = TestClient(_app())
    cerradura = inventario._cerradura_ingesta
    cerradura.acquire()
    try:
        respuesta = cliente.post(
            "/api/v1/inventario/ingesta",
            files=[("archivos", ("catalogo.txt", b"codigo;nombre;precio", "text/plain"))],
            data=_datos_metadatos(),
        )
    finally:
        cerradura.release()

    assert respuesta.status_code == 409
    assert "carga de catalogo" in respuesta.json()["detail"]


def test_cerradura_se_libera_tras_fallo_del_proceso(monkeypatch):
    def procesar(*_):
        raise ValueError("fallo inesperado")

    monkeypatch.setattr(inventario.etl_service, "procesar_archivo", procesar)
    cliente = TestClient(_app(), raise_server_exceptions=False)

    fallida = cliente.post(
        "/api/v1/inventario/ingesta",
        files=[("archivos", ("malo.txt", b"x", "text/plain"))],
        data=_datos_metadatos(),
    )

    assert fallida.status_code == 500
    assert not inventario._cerradura_ingesta.locked()

    monkeypatch.setattr(
        inventario.etl_service,
        "procesar_archivo",
        lambda nombre, contenido, id_usuario, selecciones, metadatos: {
            "id_archivo": 1,
            "nombre": nombre,
            "tipo": "txt",
            "tamano_bytes": len(contenido),
            "estado": "ok",
            "filas_ok": 1,
            "filas_error": 0,
            "detalle": None,
        },
    )

    posterior = cliente.post(
        "/api/v1/inventario/ingesta",
        files=[("archivos", ("bueno.txt", b"y", "text/plain"))],
        data=_datos_metadatos(),
    )

    assert posterior.status_code == 200
    assert posterior.json()["archivos_ok"] == 1
