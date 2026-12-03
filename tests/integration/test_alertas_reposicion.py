"""Pruebas de permisos y aislamiento de alertas de reposición."""

from __future__ import annotations

from app.models import alertas_reposicion as alertas_model


def _cabecera(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_sugerencia_solo_puede_eliminarse_de_la_bandeja_propia(
    cliente, crear_cuenta, token_de
):
    primero = crear_cuenta(usuario="admin.reposicion.1")
    segundo = crear_cuenta(usuario="admin.reposicion.2")
    vendedor = crear_cuenta(usuario="ventas.reposicion", rol="ventas")
    filas = alertas_model.crear_para_destinatarios(
        [primero["id"], segundo["id"]],
        slot="prueba:2026-12-03",
        titulo="Sugerencias de reposición · 1 producto",
        resumen="Revisar el depósito principal.",
        detalle={
            "productos": [
                {"codigo": "A1", "nombre": "Producto de prueba"}
            ]
        },
    )
    id_primero = next(
        fila["id_notificacion"]
        for fila in filas
        if fila["id_destinatario"] == primero["id"]
    )

    eliminada = cliente.delete(
        f"/api/v1/alertas-reposicion/notificaciones/{id_primero}",
        headers=_cabecera(token_de(primero)),
    )
    ajena = cliente.delete(
        f"/api/v1/alertas-reposicion/notificaciones/{id_primero}",
        headers=_cabecera(token_de(segundo)),
    )
    sin_permiso = cliente.get(
        "/api/v1/alertas-reposicion/notificaciones",
        headers=_cabecera(token_de(vendedor)),
    )

    assert eliminada.status_code == 200
    assert eliminada.json()["eliminadas"] == 1
    assert ajena.status_code == 404
    assert sin_permiso.status_code == 403
    assert alertas_model.listar(primero["id"])["notificaciones"] == []
    assert len(alertas_model.listar(segundo["id"])["notificaciones"]) == 1


def test_configuracion_de_alertas_solo_es_administrable_por_admin(
    cliente, crear_cuenta, token_de
):
    admin = crear_cuenta(usuario="admin.config.reposicion")
    vendedor = crear_cuenta(usuario="ventas.config.reposicion", rol="ventas")
    cuerpo = {
        "periodo_ventas": "mensual",
        "dias_cobertura": 14,
        "frecuencia": "diaria_1",
        "deposito_codigo": None,
        "habilitada": False,
    }

    guardada = cliente.put(
        "/api/v1/alertas-reposicion/configuracion",
        json=cuerpo,
        headers=_cabecera(token_de(admin)),
    )
    sin_permiso = cliente.put(
        "/api/v1/alertas-reposicion/configuracion",
        json=cuerpo,
        headers=_cabecera(token_de(vendedor)),
    )

    assert guardada.status_code == 200
    assert guardada.json()["periodo_ventas"] == "mensual"
    assert guardada.json()["dias_cobertura"] == 14
    assert sin_permiso.status_code == 403


def test_pendientes_y_lectura_se_calculan_por_destinatario(
    cliente, crear_cuenta, token_de
):
    primero = crear_cuenta(usuario="admin.pendientes.reposicion.1")
    segundo = crear_cuenta(usuario="admin.pendientes.reposicion.2")
    alertas_model.crear_para_destinatarios(
        [primero["id"], segundo["id"]],
        slot="lectura:2026-12-03",
        titulo="Sugerencias de reposición · 1 producto",
        resumen="Revisar el depósito principal.",
        detalle={"productos": [{"codigo": "A1", "nombre": "Producto"}]},
    )
    cabeceras = _cabecera(token_de(primero))

    pendientes = cliente.get(
        "/api/v1/alertas-reposicion/notificaciones",
        headers=cabeceras,
    )
    marcadas = cliente.patch(
        "/api/v1/alertas-reposicion/notificaciones/leidas",
        headers=cabeceras,
    )
    despues = cliente.get(
        "/api/v1/alertas-reposicion/notificaciones",
        headers=cabeceras,
    )

    assert pendientes.status_code == 200
    assert pendientes.json()["pendientes"] == 1
    assert pendientes.json()["notificaciones"][0]["leida_en"] is None
    assert marcadas.status_code == 200
    assert marcadas.json()["actualizadas"] == 1
    assert despues.json()["pendientes"] == 0
    assert despues.json()["notificaciones"][0]["leida_en"] is not None
    assert alertas_model.listar(segundo["id"])["pendientes"] == 1


def test_historial_puede_recorrerse_completo_con_cursor(
    cliente, crear_cuenta, token_de
):
    admin = crear_cuenta(usuario="admin.historial.reposicion")
    for slot in ("paginacion:1", "paginacion:2"):
        alertas_model.crear_para_destinatarios(
            [admin["id"]],
            slot=slot,
            titulo="Sugerencia de reposición",
            resumen="Revisar el depósito principal.",
            detalle={"productos": []},
        )
    cabeceras = _cabecera(token_de(admin))

    primera = cliente.get(
        "/api/v1/alertas-reposicion/notificaciones?limite=1",
        headers=cabeceras,
    )
    cursor = primera.json()["siguiente_cursor"]
    segunda = cliente.get(
        f"/api/v1/alertas-reposicion/notificaciones?limite=1&antes_de={cursor}",
        headers=cabeceras,
    )

    assert primera.status_code == 200
    assert len(primera.json()["notificaciones"]) == 1
    assert cursor is not None
    assert segunda.status_code == 200
    assert len(segunda.json()["notificaciones"]) == 1
    assert segunda.json()["siguiente_cursor"] is None
