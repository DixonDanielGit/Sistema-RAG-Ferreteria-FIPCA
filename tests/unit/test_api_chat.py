"""Pruebas de la API de conversaciones conectada a DBISAM."""

from datetime import datetime, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.deps import usuario_actual
from app.api.v1 import chat as chat_api
from app.services import chat_exportaciones


def _cliente(usuario=None):
    aplicacion = FastAPI()
    aplicacion.include_router(chat_api.router, prefix="/api/v1")
    aplicacion.dependency_overrides[usuario_actual] = lambda: usuario or {
        "id": 17,
        "usuario": "ventas",
        "rol": "ventas",
        "permisos": [chat_api.PERMISO_CHAT],
    }
    return TestClient(aplicacion)


def test_consulta_dbisam_exige_permiso_chat():
    respuesta = _cliente(
        usuario={
            "id": 17,
            "usuario": "ventas",
            "rol": "ventas",
            "permisos": [],
        }
    ).get("/api/v1/chat/conversaciones")

    assert respuesta.status_code == 403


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
            "estadisticas_disponibles": False,
            "exportacion_disponible": True,
        },
    )

    def guardar(
        id_usuario,
        id_conversacion,
        pregunta,
        respuesta,
        *,
        exportacion_disponible,
        modo_administrativo,
    ):
        persistidos.extend(
            [
                id_usuario,
                id_conversacion,
                pregunta,
                respuesta,
                exportacion_disponible,
                modo_administrativo,
            ]
        )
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
                "exportacion_disponible": exportacion_disponible,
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
    assert respuesta.json()["estadisticas_disponibles"] is False
    assert respuesta.json()["exportacion_disponible"] is True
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
        True,
        False,
    ]
    assert auditoria["accion"] == (
        'Se le preguntó al chatbot "¿Cuánto stock total está registrado?"'
    )
    assert "respuesta" not in auditoria["detalle"]
    assert auditoria["detalle"]["modo_administrativo"] is False


def test_chat_estandar_no_usa_mensajes_administrativos_como_contexto(monkeypatch):
    contexto = {}
    monkeypatch.setattr(
        chat_api.chat_model,
        "obtener",
        lambda *_args: {
            "mensajes": [
                {
                    "id_mensaje": 1,
                    "rol": "usuario",
                    "contenido": "Dame ventas de ayer",
                    "modo_administrativo": True,
                },
                {
                    "id_mensaje": 2,
                    "rol": "asistente",
                    "contenido": "Respuesta administrativa",
                    "modo_administrativo": True,
                },
                {
                    "id_mensaje": 3,
                    "rol": "usuario",
                    "contenido": "¿Cuánto stock hay del A-1?",
                    "modo_administrativo": False,
                },
            ]
        },
    )

    def responder(_pregunta, *, historial):
        contexto["historial"] = historial
        return {
            "intencion": "stock_producto",
            "respuesta": "A-1 tiene 7 unidades.",
            "fuente": chat_api.chat_dbisam.ETIQUETA_FUENTE,
            "estadisticas_disponibles": False,
            "exportacion_disponible": False,
        }

    monkeypatch.setattr(chat_api.chat_dbisam, "responder", responder)
    monkeypatch.setattr(chat_api.chat_model, "guardar_interaccion", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(chat_api, "registrar_evento", lambda *_args, **_kwargs: None)

    respuesta = _cliente().post(
        "/api/v1/chat/conversaciones/8/consultar",
        json={"pregunta": "¿Y el precio?"},
    )

    assert respuesta.status_code == 200
    assert [mensaje["contenido"] for mensaje in contexto["historial"]] == [
        "¿Cuánto stock hay del A-1?"
    ]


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


def test_chat_ya_no_expone_endpoints_de_estadisticas():
    respuesta = _cliente().post(
        "/api/v1/chat/estadisticas",
        json={"pregunta": "¿Cuánto stock total está registrado?"},
    )

    assert respuesta.status_code == 404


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


def test_chat_ya_no_expone_descarga_pdf_de_estadisticas():
    respuesta = _cliente().post(
        "/api/v1/chat/estadisticas/pdf",
        json={"pregunta": "¿Cuánto se vendió hoy?"},
    )

    assert respuesta.status_code == 404


def test_descarga_xlsx_usa_usuario_autenticado_y_audita(monkeypatch):
    momento = datetime(2026, 11, 25, tzinfo=timezone.utc)
    auditoria = {}
    monkeypatch.setattr(
        chat_api.chat_exportaciones,
        "generar_excel",
        lambda _pregunta, **_kwargs: chat_exportaciones.ArchivoExcelChat(
            contenido=b"xlsx-content",
            nombre="reporte-chat-stock_total-2026-11-25.xlsx",
            desde=None,
            hasta=None,
            filas=2,
            intencion="stock_total",
        ),
    )
    monkeypatch.setattr(
        chat_api,
        "registrar_evento",
        lambda _request, accion, *, id_usuario, detalle: auditoria.update(
            accion=accion,
            id_usuario=id_usuario,
            detalle=detalle,
        ),
    )

    respuesta = _cliente().post(
        "/api/v1/chat/exportaciones/xlsx",
        json={
            "pregunta": "¿Cuánto stock total está registrado?"
        },
    )

    assert respuesta.status_code == 200
    assert respuesta.headers["content-type"] == chat_exportaciones.TIPO_XLSX
    assert "reporte-chat-stock_total-2026-11-25.xlsx" in (
        respuesta.headers["content-disposition"]
    )
    assert respuesta.content == b"xlsx-content"
    assert auditoria["id_usuario"] == 17
    assert auditoria["detalle"]["intencion"] == "stock_total"
    assert auditoria["detalle"]["filas"] == 2


def test_pregunta_administrativa_requiere_acceso_directo(monkeypatch):
    monkeypatch.setattr(chat_api, "puede_acceder_administrativa", lambda _u: False)
    monkeypatch.setattr(chat_api.chat_model, "obtener", lambda *_args: {})
    monkeypatch.setattr(
        chat_api.chat_dbisam,
        "responder",
        lambda _pregunta: pytest.fail("No debe consultar DBISAM sin permiso"),
    )

    respuesta = _cliente().post(
        "/api/v1/chat/conversaciones/8/consultar",
        json={
            "pregunta": "Dame una lista de productos que se vendieron ayer"
        },
    )

    assert respuesta.status_code == 403
    assert "sección Administrativa" in respuesta.json()["detail"]


def test_modo_administrativo_requiere_acceso_aunque_la_pregunta_no_sea_admin(
    monkeypatch,
):
    monkeypatch.setattr(chat_api, "puede_acceder_administrativa", lambda _u: False)
    monkeypatch.setattr(chat_api.chat_model, "obtener", lambda *_args: {})
    monkeypatch.setattr(
        chat_api.chat_dbisam,
        "responder",
        lambda _pregunta: pytest.fail("No debe consultar DBISAM sin permiso"),
    )

    respuesta = _cliente().post(
        "/api/v1/chat/conversaciones/8/consultar",
        json={
            "pregunta": "¿Cuánto stock total está registrado?",
            "modo_administrativo": True,
        },
    )

    assert respuesta.status_code == 403
    assert "sección Administrativa" in respuesta.json()["detail"]


def test_auditoria_cambiaria_requiere_permiso_administrativo(monkeypatch):
    monkeypatch.setattr(chat_api, "puede_acceder_administrativa", lambda _u: False)
    monkeypatch.setattr(chat_api.chat_model, "obtener", lambda *_args: {})
    monkeypatch.setattr(
        chat_api.chat_dbisam,
        "responder_ventas_administrativas",
        lambda _pregunta: pytest.fail("No debe calcular la brecha sin permiso"),
    )

    respuesta = _cliente().post(
        "/api/v1/chat/conversaciones/8/consultar",
        json={
            "pregunta": "Venta en Bs; Monto Sistema USD: 100",
            "modo_administrativo": True,
        },
    )

    assert respuesta.status_code == 403
    assert "sección Administrativa" in respuesta.json()["detail"]


def test_descarga_auditoria_cambiaria_requiere_permiso(monkeypatch):
    monkeypatch.setattr(chat_api, "puede_acceder_administrativa", lambda _u: False)
    monkeypatch.setattr(
        chat_api.chat_exportaciones,
        "generar_excel",
        lambda *_args, **_kwargs: pytest.fail(
            "No debe generar el Excel cambiario sin permiso"
        ),
    )

    respuesta = _cliente().post(
        "/api/v1/chat/exportaciones/xlsx",
        json={
            "pregunta": "Venta en Bs; Monto Sistema USD: 100",
            "modo_administrativo": True,
        },
    )

    assert respuesta.status_code == 403
    assert "permiso para descargar el reporte Administrativo" in (
        respuesta.json()["detail"]
    )


def test_auditoria_cambiaria_autorizada_responde_y_marca_modo_admin(
    monkeypatch,
):
    momento = datetime(2026, 12, 5, tzinfo=timezone.utc)
    auditoria = {}
    monkeypatch.setattr(chat_api, "puede_acceder_administrativa", lambda _u: True)
    monkeypatch.setattr(chat_api.chat_model, "obtener", lambda *_args: {})
    monkeypatch.setattr(
        chat_api.chat_dbisam,
        "responder_ventas_administrativas",
        lambda pregunta: {
            "intencion": chat_api.chat_dbisam.INTENT_AUDITORIA_CAMBIARIA,
            "respuesta": "Auditoría cambiaria calculada.",
            "fuente": chat_api.chat_dbisam.ETIQUETA_FUENTE,
            "estadisticas_disponibles": False,
            "exportacion_disponible": True,
        },
    )
    monkeypatch.setattr(
        chat_api.chat_model,
        "guardar_interaccion",
        lambda _usuario, _conversacion, pregunta, respuesta, **_kwargs: [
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
        ],
    )
    monkeypatch.setattr(
        chat_api,
        "registrar_evento",
        lambda _request, _accion, *, id_usuario, detalle: auditoria.update(
            id_usuario=id_usuario, detalle=detalle
        ),
    )

    respuesta = _cliente().post(
        "/api/v1/chat/conversaciones/8/consultar",
        json={
            "pregunta": "Venta en Bs; Monto Sistema USD: 100",
            "modo_administrativo": True,
        },
    )

    assert respuesta.status_code == 200
    assert respuesta.json()["intencion"] == (
        chat_api.chat_dbisam.INTENT_AUDITORIA_CAMBIARIA
    )
    assert respuesta.json()["exportacion_disponible"] is True
    assert auditoria["detalle"]["modo_administrativo"] is True


def test_auditoria_cambiaria_sin_tasa_autorizada_responde_503(monkeypatch):
    def responder(_pregunta):
        raise chat_api.chat_dbisam.auditoria_cambiaria.TasaCambioNoDisponible(
            "No se pudo consultar la tasa BCV en DolarAPI."
        )

    monkeypatch.setattr(chat_api, "puede_acceder_administrativa", lambda _u: True)
    monkeypatch.setattr(chat_api.chat_model, "obtener", lambda *_args: {})
    monkeypatch.setattr(
        chat_api.chat_dbisam,
        "responder_ventas_administrativas",
        responder,
    )

    respuesta = _cliente().post(
        "/api/v1/chat/conversaciones/8/consultar",
        json={
            "pregunta": "Venta en Bs; Monto Sistema USD: 100",
            "modo_administrativo": True,
        },
    )

    assert respuesta.status_code == 503
    assert "tasa BCV" in respuesta.json()["detail"]


def test_descarga_auditoria_cambiaria_sin_tasa_responde_503(monkeypatch):
    def generar(*_args, **_kwargs):
        raise chat_api.chat_dbisam.auditoria_cambiaria.TasaCambioNoDisponible(
            "No se pudo leer la tasa Paralelo desde Smoneda."
        )

    monkeypatch.setattr(chat_api, "puede_acceder_administrativa", lambda _u: True)
    monkeypatch.setattr(
        chat_api.chat_exportaciones,
        "generar_excel",
        generar,
    )

    respuesta = _cliente().post(
        "/api/v1/chat/exportaciones/xlsx",
        json={
            "pregunta": "Venta en Bs; Monto Sistema USD: 100",
            "modo_administrativo": True,
        },
    )

    assert respuesta.status_code == 503
    assert "tasa Paralelo" in respuesta.json()["detail"]


def test_modo_administrativo_avisa_y_registra_consulta_no_reconocida(
    monkeypatch,
):
    momento = datetime(2026, 12, 5, tzinfo=timezone.utc)
    auditoria = {}
    monkeypatch.setattr(chat_api, "puede_acceder_administrativa", lambda _u: True)
    monkeypatch.setattr(chat_api.chat_model, "obtener", lambda *_args: {})
    monkeypatch.setattr(
        chat_api.chat_dbisam,
        "responder_ventas_administrativas",
        lambda _pregunta: {
            "intencion": "ventas_periodo_administrativa_no_reconocido",
            "respuesta": "No pude reconocer la consulta administrativa.",
            "fuente": chat_api.chat_dbisam.ETIQUETA_FUENTE,
            "estadisticas_disponibles": False,
            "exportacion_disponible": False,
        },
    )
    monkeypatch.setattr(
        chat_api.chat_model,
        "guardar_interaccion",
        lambda _usuario, _conversacion, pregunta, respuesta, **_kwargs: [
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
        ],
    )
    monkeypatch.setattr(
        chat_api,
        "registrar_evento",
        lambda _request, _accion, *, id_usuario, detalle: auditoria.update(
            id_usuario=id_usuario, detalle=detalle
        ),
    )

    respuesta = _cliente().post(
        "/api/v1/chat/conversaciones/8/consultar",
        json={
            "pregunta": "¿Cuánto stock total está registrado?",
            "modo_administrativo": True,
        },
    )

    assert respuesta.status_code == 200
    assert "No pude reconocer" in respuesta.json()["respuesta"]
    assert respuesta.json()["exportacion_disponible"] is False
    assert auditoria["detalle"]["modo_administrativo"] is True
    assert auditoria["detalle"]["intencion"] == (
        "ventas_periodo_administrativa_no_reconocido"
    )


def test_descarga_modo_administrativo_pasa_el_modo_al_exportador(monkeypatch):
    monkeypatch.setattr(chat_api, "puede_acceder_administrativa", lambda _u: True)

    def generar(_pregunta, *, modo_administrativo):
        assert modo_administrativo is True
        raise ValueError("No se pudo resolver el período de ventas.")

    monkeypatch.setattr(
        chat_api.chat_exportaciones,
        "generar_excel",
        generar,
    )

    respuesta = _cliente().post(
        "/api/v1/chat/exportaciones/xlsx",
        json={
            "pregunta": "¿Cuánto stock total está registrado?",
            "modo_administrativo": True,
        },
    )

    assert respuesta.status_code == 422
    assert "período de ventas" in respuesta.json()["detail"]


def test_consulta_de_descuento_en_modo_estandar_guia_al_modo_admin(monkeypatch):
    monkeypatch.setattr(chat_api, "puede_acceder_administrativa", lambda _u: True)
    monkeypatch.setattr(chat_api.chat_model, "obtener", lambda *_args: {})
    monkeypatch.setattr(
        chat_api.chat_dbisam,
        "responder",
        lambda *_args, **_kwargs: pytest.fail(
            "El modo estándar no debe responder análisis financieros"
        ),
    )
    monkeypatch.setattr(
        chat_api.chat_model,
        "guardar_interaccion",
        lambda *_args, **_kwargs: [],
    )
    monkeypatch.setattr(chat_api, "registrar_evento", lambda *_args, **_kwargs: None)

    respuesta = _cliente().post(
        "/api/v1/chat/conversaciones/8/consultar",
        json={"pregunta": "¿Qué ventas tienen descuento negativo?"},
    )

    assert respuesta.status_code == 200
    assert respuesta.json()["intencion"] == "administrativo_requiere_modo"
    assert "Actívalo" in respuesta.json()["respuesta"]


def test_exportacion_financiera_requiere_modo_administrativo(monkeypatch):
    monkeypatch.setattr(chat_api, "puede_acceder_administrativa", lambda _u: True)
    monkeypatch.setattr(
        chat_api.chat_exportaciones,
        "generar_excel",
        lambda *_args, **_kwargs: pytest.fail(
            "No debe exportar análisis financiero con el modo apagado"
        ),
    )

    respuesta = _cliente().post(
        "/api/v1/chat/exportaciones/xlsx",
        json={"pregunta": "Ventas con recargo sobre costo negativo"},
    )

    assert respuesta.status_code == 422
    assert "Activa el Modo Administrativo" in respuesta.json()["detail"]


def test_descarga_administrativa_requiere_acceso_directo(monkeypatch):
    monkeypatch.setattr(chat_api, "puede_acceder_administrativa", lambda _u: False)
    monkeypatch.setattr(
        chat_api.chat_exportaciones,
        "generar_excel",
        lambda _pregunta: pytest.fail("No debe generar el Excel sin permiso"),
    )

    respuesta = _cliente().post(
        "/api/v1/chat/exportaciones/xlsx",
        json={
            "pregunta": "Dame una lista de productos que se vendieron ayer"
        },
    )

    assert respuesta.status_code == 403
    assert "No tiene permiso" in respuesta.json()["detail"]


def test_historial_oculta_descarga_administrativa_al_perder_acceso(monkeypatch):
    momento = datetime(2026, 12, 5, tzinfo=timezone.utc)
    detalle = {
        "id_conversacion": 8,
        "titulo": "Reporte administrativo",
        "creada_en": momento,
        "actualizada_en": momento,
        "mensajes": [
            {
                "id_mensaje": 10,
                "rol": "usuario",
                "contenido": "Dame una lista de productos que se vendieron ayer",
                "creado_en": momento,
            },
            {
                "id_mensaje": 11,
                "rol": "asistente",
                "contenido": "Se preparó el Excel.",
                "creado_en": momento,
                "exportacion_disponible": True,
            },
        ],
    }
    monkeypatch.setattr(
        chat_api, "puede_acceder_administrativa", lambda _usuario: False
    )
    monkeypatch.setattr(chat_api.chat_model, "obtener", lambda *_args: detalle)
    monkeypatch.setattr(chat_api, "registrar_evento", lambda *_args, **_kwargs: None)

    respuesta = _cliente().get("/api/v1/chat/conversaciones/8")

    assert respuesta.status_code == 200
    assert respuesta.json()["mensajes"][1]["exportacion_disponible"] is False


def test_historial_oculta_descarga_administrativa_por_periodo_al_revocar(
    monkeypatch,
):
    momento = datetime(2026, 12, 5, tzinfo=timezone.utc)
    detalle = {
        "id_conversacion": 8,
        "titulo": "Ventas de noviembre",
        "creada_en": momento,
        "actualizada_en": momento,
        "mensajes": [
            {
                "id_mensaje": 10,
                "rol": "usuario",
                "contenido": (
                    "Dame una lista de productos que se vendieron "
                    "en noviembre 2026"
                ),
                "creado_en": momento,
                "modo_administrativo": True,
            },
            {
                "id_mensaje": 11,
                "rol": "asistente",
                "contenido": "Se preparó el Excel.",
                "creado_en": momento,
                "exportacion_disponible": True,
                "modo_administrativo": True,
            },
        ],
    }
    monkeypatch.setattr(
        chat_api, "puede_acceder_administrativa", lambda _usuario: False
    )
    monkeypatch.setattr(chat_api.chat_model, "obtener", lambda *_args: detalle)
    monkeypatch.setattr(
        chat_api, "registrar_evento", lambda *_args, **_kwargs: None
    )

    respuesta = _cliente().get("/api/v1/chat/conversaciones/8")

    assert respuesta.status_code == 200
    assert respuesta.json()["mensajes"][1]["exportacion_disponible"] is False


def test_consulta_lista_exportable_no_muestra_estadisticas(monkeypatch):
    momento = datetime(2026, 11, 25, tzinfo=timezone.utc)
    monkeypatch.setattr(chat_api.chat_model, "obtener", lambda *_args: {})
    monkeypatch.setattr(
        chat_api.chat_dbisam,
        "responder",
        lambda _pregunta: {
            "intencion": "productos_vendidos_stock_bajo_semana_anterior",
            "respuesta": "Encontré 2 productos.",
            "fuente": chat_api.chat_dbisam.ETIQUETA_FUENTE,
            "estadisticas_disponibles": False,
            "exportacion_disponible": True,
        },
    )

    def guardar(
        _usuario,
        _conversacion,
        pregunta,
        respuesta,
        *,
        exportacion_disponible,
        modo_administrativo,
    ):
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
                "exportacion_disponible": exportacion_disponible,
                "modo_administrativo": modo_administrativo,
            },
        ]

    monkeypatch.setattr(chat_api.chat_model, "guardar_interaccion", guardar)
    monkeypatch.setattr(chat_api, "registrar_evento", lambda *_args, **_kwargs: None)

    respuesta = _cliente().post(
        "/api/v1/chat/conversaciones/8/consultar",
        json={
            "pregunta": (
                "Lista los productos vendidos la semana pasada con stock "
                "entre 0 y 15"
            )
        },
    )

    assert respuesta.status_code == 200
    assert respuesta.json()["estadisticas_disponibles"] is False
    assert respuesta.json()["exportacion_disponible"] is True
    assert respuesta.json()["mensajes"][1]["exportacion_disponible"] is True


def test_pregunta_administrativa_se_marca_en_la_bitacora(monkeypatch):
    momento = datetime(2026, 12, 5, tzinfo=timezone.utc)
    auditoria = {}
    monkeypatch.setattr(chat_api, "puede_acceder_administrativa", lambda _u: True)
    monkeypatch.setattr(chat_api.chat_model, "obtener", lambda *_args: {})
    monkeypatch.setattr(
        chat_api.chat_dbisam,
        "responder_ventas_administrativas",
        lambda _pregunta: {
            "intencion": chat_api.chat_dbisam.INTENT_EXPORTACION_ADMIN_VENTAS_AYER,
            "respuesta": "Reporte preparado.",
            "fuente": chat_api.chat_dbisam.ETIQUETA_FUENTE,
            "estadisticas_disponibles": False,
            "exportacion_disponible": True,
        },
    )
    monkeypatch.setattr(
        chat_api.chat_model,
        "guardar_interaccion",
        lambda _usuario, _conversacion, pregunta, respuesta, **_kwargs: [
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
                "exportacion_disponible": True,
            },
        ],
    )

    def registrar(_request, accion, *, id_usuario, detalle):
        auditoria.update(accion=accion, id_usuario=id_usuario, detalle=detalle)

    monkeypatch.setattr(chat_api, "registrar_evento", registrar)

    respuesta = _cliente().post(
        "/api/v1/chat/conversaciones/8/consultar",
        json={
            "pregunta": "Dame una lista de productos que se vendieron ayer",
            "modo_administrativo": True,
        },
    )

    assert respuesta.status_code == 200
    assert auditoria["detalle"]["modo_administrativo"] is True
    assert (
        auditoria["detalle"]["intencion"]
        == chat_api.chat_dbisam.INTENT_EXPORTACION_ADMIN_VENTAS_AYER
    )


def test_modo_administrativo_responde_consulta_por_fecha_y_persiste_marca(
    monkeypatch,
):
    momento = datetime(2026, 12, 1, tzinfo=timezone.utc)
    auditoria = {}
    guardado = {}
    monkeypatch.setattr(chat_api, "puede_acceder_administrativa", lambda _u: True)
    monkeypatch.setattr(chat_api.chat_model, "obtener", lambda *_args: {})
    monkeypatch.setattr(
        chat_api.chat_dbisam,
        "responder_ventas_administrativas",
        lambda pregunta: {
            "intencion": (
                chat_api.chat_dbisam.INTENT_EXPORTACION_ADMIN_VENTAS_PERIODO
            ),
            "respuesta": f"Excel preparado para {pregunta}.",
            "fuente": chat_api.chat_dbisam.ETIQUETA_FUENTE,
            "estadisticas_disponibles": False,
            "exportacion_disponible": True,
        },
    )

    def guardar(_usuario, _conversacion, pregunta, respuesta, **kwargs):
        guardado.update(kwargs)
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
                "exportacion_disponible": kwargs["exportacion_disponible"],
                "modo_administrativo": kwargs["modo_administrativo"],
            },
        ]

    monkeypatch.setattr(chat_api.chat_model, "guardar_interaccion", guardar)
    monkeypatch.setattr(
        chat_api,
        "registrar_evento",
        lambda _request, _accion, *, id_usuario, detalle: auditoria.update(
            id_usuario=id_usuario, detalle=detalle
        ),
    )

    respuesta = _cliente().post(
        "/api/v1/chat/conversaciones/8/consultar",
        json={
            "pregunta": "Dame una lista de productos que se vendieron el 30/11/26",
            "modo_administrativo": True,
        },
    )

    assert respuesta.status_code == 200
    assert respuesta.json()["exportacion_disponible"] is True
    assert respuesta.json()["mensajes"][1]["modo_administrativo"] is True
    assert guardado["modo_administrativo"] is True
    assert auditoria["detalle"]["modo_administrativo"] is True
    assert auditoria["detalle"]["intencion"] == (
        chat_api.chat_dbisam.INTENT_EXPORTACION_ADMIN_VENTAS_PERIODO
    )


def test_descarga_administrativa_por_periodo_se_audita(monkeypatch):
    auditoria = {}
    pregunta = "Dame una lista de productos que se vendieron en noviembre 2026"
    monkeypatch.setattr(chat_api, "puede_acceder_administrativa", lambda _u: True)

    def generar(pregunta_recibida, *, modo_administrativo):
        assert pregunta_recibida == pregunta
        assert modo_administrativo is True
        return chat_exportaciones.ArchivoExcelChat(
            contenido=b"xlsx",
            nombre="ventas-administrativas-2026-11.xlsx",
            desde=None,
            hasta=None,
            filas=2,
            intencion=(
                chat_api.chat_dbisam.INTENT_EXPORTACION_ADMIN_VENTAS_PERIODO
            ),
        )

    monkeypatch.setattr(chat_api.chat_exportaciones, "generar_excel", generar)
    monkeypatch.setattr(
        chat_api,
        "registrar_evento",
        lambda _request, _accion, *, id_usuario, detalle: auditoria.update(
            id_usuario=id_usuario, detalle=detalle
        ),
    )

    respuesta = _cliente().post(
        "/api/v1/chat/exportaciones/xlsx",
        json={"pregunta": pregunta, "modo_administrativo": True},
    )

    assert respuesta.status_code == 200
    assert respuesta.content == b"xlsx"
    assert auditoria["detalle"]["modo_administrativo"] is True


def test_descarga_excel_vacio_es_rechazada(monkeypatch):
    monkeypatch.setattr(chat_api, "puede_acceder_administrativa", lambda _u: True)
    monkeypatch.setattr(
        chat_api.chat_exportaciones,
        "generar_excel",
        lambda *_args, **_kwargs: chat_exportaciones.ArchivoExcelChat(
            contenido=b"xlsx",
            nombre="vacio.xlsx",
            desde=None,
            hasta=None,
            filas=0,
            intencion=(
                chat_api.chat_dbisam.INTENT_EXPORTACION_ADMIN_VENTAS_PERIODO
            ),
        ),
    )

    respuesta = _cliente().post(
        "/api/v1/chat/exportaciones/xlsx",
        json={
            "pregunta": "Dame una lista de productos vendidos el 01/12/2026",
            "modo_administrativo": True,
        },
    )

    assert respuesta.status_code == 422
    assert "No hay datos" in respuesta.json()["detail"]


def test_conversacion_restaurada_recupera_marcador_de_exportacion(monkeypatch):
    momento = datetime(2026, 11, 25, tzinfo=timezone.utc)
    monkeypatch.setattr(
        chat_api.chat_model,
        "obtener",
        lambda *_args: {
            "id_conversacion": 8,
            "titulo": "Ventas",
            "creada_en": momento,
            "actualizada_en": momento,
            "mensajes": [
                {
                    "id_mensaje": 10,
                    "rol": "usuario",
                    "contenido": (
                        "Lista los productos vendidos la semana pasada con "
                        "stock entre 0 y 15"
                    ),
                    "creado_en": momento,
                },
                {
                    "id_mensaje": 11,
                    "rol": "asistente",
                    "contenido": "Encontré 2 productos.",
                    "creado_en": momento,
                    "exportacion_disponible": True,
                },
            ],
        },
    )
    def no_debe_recalcular(_pregunta):
        raise AssertionError(
            "El historial no debe analizar la pregunta en DBISAM"
        )

    monkeypatch.setattr(
        chat_api.chat_dbisam, "exportacion_disponible", no_debe_recalcular
    )
    monkeypatch.setattr(chat_api, "registrar_evento", lambda *_args, **_kwargs: None)

    respuesta = _cliente().get("/api/v1/chat/conversaciones/8")

    assert respuesta.status_code == 200
    assert respuesta.json()["mensajes"][1]["exportacion_disponible"] is True
