from datetime import datetime, timezone

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.deps import usuario_actual
from app.api.v1 import chat as chat_api


def _cliente():
    aplicacion = FastAPI()
    aplicacion.include_router(chat_api.router, prefix="/api/v1")
    aplicacion.dependency_overrides[usuario_actual] = lambda: {"id": 17}
    return TestClient(aplicacion)


def test_consulta_demo_responde_y_persiste_los_dos_mensajes(monkeypatch):
    momento = datetime(2026, 11, 25, tzinfo=timezone.utc)
    persistidos = []
    monkeypatch.setattr(
        chat_api.chat_demo,
        "responder",
        lambda _pregunta: {
            "intencion": "stock_bajo",
            "respuesta": "Hay productos que requieren reposicion.",
            "fuente": "Datos ficticios de demostracion",
        },
    )

    def guardar(id_usuario, id_conversacion, pregunta, respuesta):
        persistidos.extend([id_usuario, id_conversacion, pregunta, respuesta])
        return [
            {
                "id_mensaje": 10,
                "rol": "usuario",
                "contenido": pregunta,
                "creado_en": momento,
            },
            {
                "id_mensaje": 11,
                "rol": "asistente",
                "contenido": respuesta,
                "creado_en": momento,
            },
        ]

    monkeypatch.setattr(chat_api.chat_model, "guardar_interaccion", guardar)

    respuesta = _cliente().post(
        "/api/v1/chat/conversaciones/8/consultar",
        json={"pregunta": "¿Qué productos tienen poco stock?"},
    )

    assert respuesta.status_code == 200
    assert respuesta.json()["intencion"] == "stock_bajo"
    assert respuesta.json()["estadisticas_disponibles"] is False
    assert respuesta.json()["fuente"] == "Datos ficticios de demostracion"
    assert [mensaje["rol"] for mensaje in respuesta.json()["mensajes"]] == [
        "usuario",
        "asistente",
    ]
    assert persistidos == [
        17,
        8,
        "¿Qué productos tienen poco stock?",
        "Hay productos que requieren reposicion.",
    ]


def test_no_consulta_una_conversacion_de_otro_usuario(monkeypatch):
    monkeypatch.setattr(
        chat_api.chat_model,
        "guardar_interaccion",
        lambda *_args: None,
    )

    respuesta = _cliente().post(
        "/api/v1/chat/conversaciones/999/consultar",
        json={"pregunta": "¿Cuánto se vendió hoy?"},
    )

    assert respuesta.status_code == 404
    assert respuesta.json()["detail"] == "Conversacion no encontrada"


def test_eliminar_lote_usa_el_usuario_autenticado(monkeypatch):
    llamada = {}

    def eliminar_varias(id_usuario, ids):
        llamada["id_usuario"] = id_usuario
        llamada["ids"] = ids
        return ids

    monkeypatch.setattr(chat_api.chat_model, "eliminar_varias", eliminar_varias)

    respuesta = _cliente().request(
        "DELETE",
        "/api/v1/chat/conversaciones",
        json={"ids": [8, 9]},
    )

    assert respuesta.status_code == 204
    assert llamada == {"id_usuario": 17, "ids": [8, 9]}


def test_eliminar_lote_falla_si_no_todas_las_conversaciones_son_propias(
    monkeypatch,
):
    monkeypatch.setattr(
        chat_api.chat_model,
        "eliminar_varias",
        lambda *_args: None,
    )

    respuesta = _cliente().request(
        "DELETE",
        "/api/v1/chat/conversaciones",
        json={"ids": [8, 999]},
    )

    assert respuesta.status_code == 404
    assert "todas las conversaciones" in respuesta.json()["detail"]


def test_eliminar_lote_rechaza_ids_repetidos():
    respuesta = _cliente().request(
        "DELETE",
        "/api/v1/chat/conversaciones",
        json={"ids": [8, 8]},
    )

    assert respuesta.status_code == 422


def test_estadisticas_usa_el_catalogo_ficticio():
    respuesta = _cliente().post(
        "/api/v1/chat/estadisticas",
        json={"pregunta": "¿Cuánto se vendió hoy?"},
    )

    assert respuesta.status_code == 200
    assert respuesta.json()["intencion"] == "ventas_hoy"
    assert respuesta.json()["fuente"] == "Datos ficticios de demostracion"
    assert respuesta.json()["grafico"]["tipo"] == "circular"
    assert any(
        indicador["etiqueta"] == "Promedio por transacción"
        for indicador in respuesta.json()["indicadores"]
    )


def test_estadisticas_pdf_descarga_un_archivo_pdf(monkeypatch):
    monkeypatch.setattr(
        chat_api.chat_estadisticas,
        "generar_estadisticas",
        lambda _pregunta: {"intencion": "ventas_hoy"},
    )
    monkeypatch.setattr(
        chat_api.chat_estadisticas,
        "generar_pdf",
        lambda _informe: b"%PDF-1.7 ejemplo",
    )

    respuesta = _cliente().post(
        "/api/v1/chat/estadisticas/pdf",
        json={"pregunta": "¿Cuánto se vendió hoy?"},
    )

    assert respuesta.status_code == 200
    assert respuesta.headers["content-type"] == "application/pdf"
    assert 'filename="estadisticas-chat.pdf"' in respuesta.headers[
        "content-disposition"
    ]
    assert respuesta.content.startswith(b"%PDF-")
