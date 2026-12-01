"""Pruebas de la API de conversaciones conectada a DBISAM."""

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


def test_consulta_dbisam_responde_y_persiste_los_dos_mensajes(monkeypatch):
    momento = datetime(2026, 11, 25, tzinfo=timezone.utc)
    persistidos = []
    auditoria = {}
    monkeypatch.setattr(chat_api.chat_model, "obtener", lambda *_args: {})
    monkeypatch.setattr(
        chat_api.chat_dbisam,
        "responder",
        lambda _pregunta: {
            "intencion": "stock_total",
            "respuesta": "SinvDep registra 7 unidades.",
            "fuente": chat_api.chat_dbisam.ETIQUETA_FUENTE,
            "estadisticas_disponibles": True,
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

    def registrar_evento(_request, accion, *, id_usuario, detalle):
        auditoria.update(
            accion=accion,
            id_usuario=id_usuario,
            detalle=detalle,
        )

    monkeypatch.setattr(chat_api, "registrar_evento", registrar_evento)

    respuesta = _cliente().post(
        "/api/v1/chat/conversaciones/8/consultar",
        json={"pregunta": "¿Cuánto stock total está registrado?"},
    )

    assert respuesta.status_code == 200
    assert respuesta.json()["intencion"] == "stock_total"
    assert respuesta.json()["estadisticas_disponibles"] is True
    assert respuesta.json()["fuente"] == chat_api.chat_dbisam.ETIQUETA_FUENTE
    assert [mensaje["rol"] for mensaje in respuesta.json()["mensajes"]] == [
        "usuario",
        "asistente",
    ]
    assert persistidos == [
        17,
        8,
        "¿Cuánto stock total está registrado?",
        "SinvDep registra 7 unidades.",
    ]
    assert auditoria["accion"] == (
        'Se le preguntó al chatbot "¿Cuánto stock total está registrado?"'
    )
    assert "respuesta" not in auditoria["detalle"]


def test_no_consulta_una_conversacion_de_otro_usuario(monkeypatch):
    monkeypatch.setattr(
        chat_api.chat_model,
        "obtener",
        lambda *_args: None,
    )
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


def test_eliminar_mensaje_usa_usuario_autenticado(monkeypatch):
    llamada = {}

    def eliminar_mensaje(id_usuario, id_conversacion, id_mensaje):
        llamada.update(
            id_usuario=id_usuario,
            id_conversacion=id_conversacion,
            id_mensaje=id_mensaje,
        )
        return {"id_mensaje": id_mensaje, "rol": "usuario"}

    monkeypatch.setattr(chat_api.chat_model, "eliminar_mensaje", eliminar_mensaje)

    respuesta = _cliente().delete(
        "/api/v1/chat/conversaciones/8/mensajes/42"
    )

    assert respuesta.status_code == 204
    assert llamada == {
        "id_usuario": 17,
        "id_conversacion": 8,
        "id_mensaje": 42,
    }


def test_eliminar_mensajes_seleccionados_usa_usuario_autenticado(monkeypatch):
    llamada = {}

    def eliminar_mensajes_seleccionados(id_usuario, id_conversacion, ids):
        llamada.update(
            id_usuario=id_usuario,
            id_conversacion=id_conversacion,
            ids=ids,
        )
        return ids

    monkeypatch.setattr(
        chat_api.chat_model,
        "eliminar_mensajes_seleccionados",
        eliminar_mensajes_seleccionados,
    )

    respuesta = _cliente().request(
        "DELETE",
        "/api/v1/chat/conversaciones/8/mensajes/seleccionados",
        json={"ids": [42, 43]},
    )

    assert respuesta.status_code == 204
    assert llamada == {
        "id_usuario": 17,
        "id_conversacion": 8,
        "ids": [42, 43],
    }


def test_eliminar_mensajes_seleccionados_rechaza_seleccion_incompleta(monkeypatch):
    monkeypatch.setattr(
        chat_api.chat_model,
        "eliminar_mensajes_seleccionados",
        lambda *_args: None,
    )

    respuesta = _cliente().request(
        "DELETE",
        "/api/v1/chat/conversaciones/8/mensajes/seleccionados",
        json={"ids": [42, 999]},
    )

    assert respuesta.status_code == 404
    assert "todos los mensajes" in respuesta.json()["detail"]


def test_eliminar_mensajes_seleccionados_rechaza_ids_repetidos():
    respuesta = _cliente().request(
        "DELETE",
        "/api/v1/chat/conversaciones/8/mensajes/seleccionados",
        json={"ids": [42, 42]},
    )

    assert respuesta.status_code == 422


def test_eliminar_mensaje_no_permite_mensajes_ajenos(monkeypatch):
    monkeypatch.setattr(
        chat_api.chat_model,
        "eliminar_mensaje",
        lambda *_args: None,
    )

    respuesta = _cliente().delete(
        "/api/v1/chat/conversaciones/8/mensajes/42"
    )

    assert respuesta.status_code == 404
    assert respuesta.json()["detail"] == "Mensaje no encontrado"


def test_eliminar_mensaje_rechaza_ids_no_positivos():
    respuesta = _cliente().delete(
        "/api/v1/chat/conversaciones/8/mensajes/0"
    )

    assert respuesta.status_code == 400


def test_vaciar_mensajes_usa_usuario_autenticado(monkeypatch):
    llamada = {}

    def vaciar_mensajes(id_usuario, id_conversacion):
        llamada.update(
            id_usuario=id_usuario,
            id_conversacion=id_conversacion,
        )
        return 3

    monkeypatch.setattr(chat_api.chat_model, "vaciar_mensajes", vaciar_mensajes)

    respuesta = _cliente().delete(
        "/api/v1/chat/conversaciones/8/mensajes"
    )

    assert respuesta.status_code == 204
    assert llamada == {"id_usuario": 17, "id_conversacion": 8}


def test_vaciar_mensajes_no_permite_conversaciones_ajenas(monkeypatch):
    monkeypatch.setattr(chat_api.chat_model, "vaciar_mensajes", lambda *_args: None)

    respuesta = _cliente().delete(
        "/api/v1/chat/conversaciones/8/mensajes"
    )

    assert respuesta.status_code == 404
    assert respuesta.json()["detail"] == "Conversacion no encontrada"


def test_vaciar_mensajes_rechaza_ids_no_positivos():
    respuesta = _cliente().delete(
        "/api/v1/chat/conversaciones/0/mensajes"
    )

    assert respuesta.status_code == 400


def test_estadisticas_usa_existencias_dbisam(datos_chat_dbisam):
    respuesta = _cliente().post(
        "/api/v1/chat/estadisticas",
        json={"pregunta": "¿Cuánto stock total está registrado?"},
    )

    assert respuesta.status_code == 200
    assert respuesta.json()["intencion"] == "stock_total"
    assert respuesta.json()["fuente"] == chat_api.chat_dbisam.ETIQUETA_FUENTE
    assert respuesta.json()["grafico"]["tipo"] == "barras"
    assert any(
        indicador["etiqueta"] == "Unidades registradas"
        for indicador in respuesta.json()["indicadores"]
    )


def test_chat_sin_copia_dbisam_responde_503(monkeypatch):
    monkeypatch.setattr(chat_api.chat_model, "obtener", lambda *_args: {})

    def fuente_ausente(_pregunta):
        raise chat_api.chat_dbisam.FuenteDBISAMNoDisponible(
            "No está montada la copia DBISAM."
        )

    monkeypatch.setattr(chat_api.chat_dbisam, "responder", fuente_ausente)
    respuesta = _cliente().post(
        "/api/v1/chat/conversaciones/8/consultar",
        json={"pregunta": "¿Cuánto stock total está registrado?"},
    )

    assert respuesta.status_code == 503
    assert "No está montada la copia DBISAM" in respuesta.json()["detail"]


def test_estadisticas_sin_copia_dbisam_responde_503(monkeypatch):
    def fuente_ausente(_pregunta):
        raise chat_api.chat_dbisam.FuenteDBISAMNoDisponible(
            "No está montada la copia DBISAM."
        )

    monkeypatch.setattr(
        chat_api.chat_estadisticas,
        "generar_estadisticas",
        fuente_ausente,
    )
    respuesta = _cliente().post(
        "/api/v1/chat/estadisticas",
        json={"pregunta": "¿Cuánto stock total está registrado?"},
    )

    assert respuesta.status_code == 503
    assert "No está montada la copia DBISAM" in respuesta.json()["detail"]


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
