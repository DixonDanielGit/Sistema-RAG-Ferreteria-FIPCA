"""Pruebas de persistencia, aislamiento y WebSocket de notificaciones."""

from __future__ import annotations

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from starlette.websockets import WebSocketDisconnect

from app.config import get_settings
from app.db.session import cursor_usuarios
from app.models import alertas_reposicion as alertas_reposicion_model
from app.models import usuario as usuario_model
from app.services import notificaciones_service


def _cabecera(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_admins_reciben_notificaciones_independientes_y_pueden_leerlas(
    cliente, crear_cuenta, token_de
):
    primero = crear_cuenta(usuario="admin.primero")
    segundo = crear_cuenta(usuario="admin.segundo")
    vendedor = crear_cuenta(usuario="vendedor", rol="ventas")

    assert notificaciones_service.crear_para_admins(
        "cambio de rol de una cuenta",
        actor={"usuario": primero["usuario"], "rol": "admin"},
        objetivo={"usuario": vendedor["usuario"], "rol": "ventas"},
        ip="10.0.0.8",
    ) == 2

    token_primero = token_de(primero)
    token_segundo = token_de(segundo)
    token_vendedor = token_de(vendedor)
    respuesta_primero = cliente.get(
        "/api/v1/notificaciones", headers=_cabecera(token_primero)
    )
    respuesta_segundo = cliente.get(
        "/api/v1/notificaciones", headers=_cabecera(token_segundo)
    )

    assert respuesta_primero.status_code == 200
    assert respuesta_segundo.status_code == 200
    assert respuesta_primero.json()["pendientes"] == 1
    assert respuesta_segundo.json()["pendientes"] == 1
    id_primero = respuesta_primero.json()["notificaciones"][0]["id_notificacion"]
    id_segundo = respuesta_segundo.json()["notificaciones"][0]["id_notificacion"]

    detalle = cliente.get(
        f"/api/v1/notificaciones/{id_primero}",
        headers=_cabecera(token_primero),
    )
    marcar = cliente.patch(
        f"/api/v1/notificaciones/{id_primero}/leida",
        headers=_cabecera(token_primero),
    )
    ajena = cliente.get(
        f"/api/v1/notificaciones/{id_primero}",
        headers=_cabecera(token_segundo),
    )
    sin_permiso = cliente.get(
        "/api/v1/notificaciones", headers=_cabecera(token_vendedor)
    )

    assert detalle.status_code == 200
    assert detalle.json()["detalle"]["ip"] == "10.0.0.8"
    assert marcar.status_code == 200
    assert ajena.status_code == 404
    assert sin_permiso.status_code == 403
    assert cliente.get(
        "/api/v1/notificaciones", headers=_cabecera(token_primero)
    ).json()["pendientes"] == 0
    assert cliente.get(
        "/api/v1/notificaciones", headers=_cabecera(token_segundo)
    ).json()["pendientes"] == 1
    assert id_segundo != id_primero


def test_marcar_todas_leidas_actualiza_solo_la_bandeja_del_admin(
    cliente, crear_cuenta, token_de
):
    primero = crear_cuenta(usuario="admin.primero")
    segundo = crear_cuenta(usuario="admin.segundo")
    for _ in range(2):
        notificaciones_service.crear_para_admins("cierre de todas las sesiones")

    token_primero = token_de(primero)
    token_segundo = token_de(segundo)
    respuesta = cliente.patch(
        "/api/v1/notificaciones/leidas",
        headers=_cabecera(token_primero),
    )

    assert respuesta.status_code == 200
    assert respuesta.json()["actualizadas"] == 2
    assert cliente.get(
        "/api/v1/notificaciones", headers=_cabecera(token_primero)
    ).json()["pendientes"] == 0
    assert cliente.get(
        "/api/v1/notificaciones", headers=_cabecera(token_segundo)
    ).json()["pendientes"] == 2


def test_websocket_entrega_solo_el_id_de_la_nueva_notificacion(
    cliente, crear_cuenta, token_de
):
    admin = crear_cuenta()
    token = token_de(admin)
    settings = get_settings()

    with cliente.websocket_connect(
        "/api/v1/notificaciones/ws",
        headers={
            "origin": settings.url_base,
            "cookie": f"{settings.cookie_nombre}={token}",
        },
    ) as websocket:
        notificaciones_service.crear_para_admins(
            "cambio de rol de una cuenta",
            objetivo={"usuario": "ventas"},
        )
        mensaje = websocket.receive_json()

    assert mensaje["evento"] == "notificacion_nueva"
    assert isinstance(mensaje["id"], int)
    assert set(mensaje) == {"evento", "id"}


def test_websocket_rechaza_origen_no_permitido(cliente):
    with pytest.raises(WebSocketDisconnect):
        with cliente.websocket_connect(
            "/api/v1/notificaciones/ws",
            headers={"origin": "https://sitio-ajeno.example"},
        ):
            pytest.fail("No debe aceptar un origen no permitido")


def test_websocket_rechaza_sesion_ausente_revocada_o_cuenta_inactiva(
    cliente, crear_cuenta, token_de
):
    settings = get_settings()
    admin = crear_cuenta()
    vendedor = crear_cuenta(usuario="vendedor", rol="ventas")
    token = token_de(admin)
    cliente.cookies.clear()
    headers = {"origin": settings.url_base}

    with pytest.raises(WebSocketDisconnect):
        with cliente.websocket_connect(
            "/api/v1/notificaciones/ws", headers=headers
        ):
            pytest.fail("No debe aceptar una conexión sin sesión")

    token_vendedor = token_de(vendedor)
    cliente.cookies.clear()
    with pytest.raises(WebSocketDisconnect):
        with cliente.websocket_connect(
            "/api/v1/notificaciones/ws",
            headers={
                **headers,
                "cookie": f"{settings.cookie_nombre}={token_vendedor}",
            },
        ):
            pytest.fail("No debe aceptar una cuenta sin rol administrador")

    usuario_model.incrementar_token_version(admin["id"])
    with pytest.raises(WebSocketDisconnect):
        with cliente.websocket_connect(
            "/api/v1/notificaciones/ws",
            headers={
                **headers,
                "cookie": f"{settings.cookie_nombre}={token}",
            },
        ):
            pytest.fail("No debe aceptar una sesión revocada")

    nuevo_token = token_de(admin)
    cliente.cookies.clear()
    usuario_model.cambiar_estado(admin["id"], False)
    with pytest.raises(WebSocketDisconnect):
        with cliente.websocket_connect(
            "/api/v1/notificaciones/ws",
            headers={
                **headers,
                "cookie": f"{settings.cookie_nombre}={nuevo_token}",
            },
        ):
            pytest.fail("No debe aceptar una cuenta inactiva")


def test_la_bandeja_elimina_notificaciones_mayores_a_180_dias(
    cliente, crear_cuenta, token_de
):
    admin = crear_cuenta()
    notificaciones_service.crear_para_admins("cambio de rol de una cuenta")
    token = token_de(admin)
    listado = cliente.get("/api/v1/notificaciones", headers=_cabecera(token))
    id_notificacion = listado.json()["notificaciones"][0]["id_notificacion"]

    with cursor_usuarios() as cur:
        cur.execute(
            """
            UPDATE notificaciones_seguridad
               SET creada_en = CURRENT_TIMESTAMP - INTERVAL '181 days'
             WHERE id_notificacion = %s
            """,
            (id_notificacion,),
        )

    actualizado = cliente.get(
        "/api/v1/notificaciones", headers=_cabecera(token)
    )

    assert actualizado.status_code == 200
    assert actualizado.json()["notificaciones"] == []
    assert actualizado.json()["pendientes"] == 0


def test_centro_separa_lectura_completado_y_restauracion(
    cliente, crear_cuenta, token_de
):
    admin = crear_cuenta(usuario="admin.centro.estados")
    otro_admin = crear_cuenta(usuario="admin.centro.ajeno")
    vendedor = crear_cuenta(usuario="ventas.centro.estados", rol="ventas")
    notificaciones_service.crear_para_admins("cambio de rol de una cuenta")
    reposicion = alertas_reposicion_model.crear_para_destinatarios(
        [admin["id"], otro_admin["id"]],
        slot="centro:estados:2026-12-03",
        titulo="Sugerencias de reposición · 1 producto",
        resumen="1 producto requiere revisión en Depósito principal.",
        detalle={"productos": [{"codigo": "P-1", "nombre": "Producto"}]},
    )
    id_reposicion = next(
        fila["id_notificacion"]
        for fila in reposicion
        if fila["id_destinatario"] == admin["id"]
    )
    cabeceras = _cabecera(token_de(admin))
    inicial = cliente.get(
        "/api/v1/notificaciones/centro", headers=cabeceras
    )
    ids = {
        fila["origen"]: fila["id_notificacion"]
        for fila in inicial.json()["notificaciones"]
    }

    marcadas = cliente.patch(
        "/api/v1/notificaciones/centro/leidas",
        json={
            "notificaciones": [
                {"origen": "seguridad", "id_notificacion": ids["seguridad"]},
                {"origen": "reposicion", "id_notificacion": id_reposicion},
            ]
        },
        headers=cabeceras,
    )
    leidas = cliente.get(
        "/api/v1/notificaciones/centro?solo_no_leidas=true",
        headers=cabeceras,
    )
    completadas = cliente.patch(
        "/api/v1/notificaciones/centro/completadas",
        json={
            "notificaciones": [
                {"origen": "seguridad", "id_notificacion": ids["seguridad"]},
                {"origen": "reposicion", "id_notificacion": id_reposicion},
            ]
        },
        headers=cabeceras,
    )
    historial = cliente.get(
        "/api/v1/notificaciones/centro?vista=completadas",
        headers=cabeceras,
    )

    assert inicial.status_code == 200
    assert inicial.json()["totales"]["bandeja"] == 2
    assert marcadas.status_code == 200
    assert marcadas.json()["actualizadas"] == 2
    assert leidas.json()["notificaciones"] == []
    assert completadas.status_code == 200
    assert completadas.json()["actualizadas"] == 2
    assert historial.json()["totales"]["completadas"] == 2
    assert all(fila["leida_en"] for fila in historial.json()["notificaciones"])
    assert cliente.get(
        "/api/v1/notificaciones", headers=cabeceras
    ).json()["notificaciones"] == []
    assert cliente.get(
        "/api/v1/alertas-reposicion/notificaciones?solo_activas=true",
        headers=cabeceras,
    ).json()["notificaciones"] == []

    restaurada = cliente.patch(
        f"/api/v1/notificaciones/centro/seguridad/{ids['seguridad']}/bandeja",
        headers=cabeceras,
    )
    ajena = cliente.patch(
        f"/api/v1/notificaciones/centro/reposicion/{id_reposicion}/bandeja",
        headers=_cabecera(token_de(otro_admin)),
    )
    sin_permiso = cliente.get(
        "/api/v1/notificaciones/centro",
        headers=_cabecera(token_de(vendedor)),
    )

    assert restaurada.status_code == 200
    assert ajena.status_code == 404
    assert sin_permiso.status_code == 403
    assert cliente.get(
        "/api/v1/notificaciones/centro", headers=cabeceras
    ).json()["totales"]["bandeja"] == 1


def test_posponer_reaparece_a_medianoche_de_caracas(
    cliente, crear_cuenta, token_de
):
    admin = crear_cuenta(usuario="admin.centro.posponer")
    notificaciones_service.crear_para_admins("cambio de rol de una cuenta")
    alertas_reposicion_model.crear_para_destinatarios(
        [admin["id"]],
        slot="centro:posponer:2026-12-03",
        titulo="Sugerencias de reposición · 1 producto",
        resumen="1 producto requiere revisión en Depósito principal.",
        detalle={"productos": []},
    )
    cabeceras = _cabecera(token_de(admin))
    inicial = cliente.get(
        "/api/v1/notificaciones/centro", headers=cabeceras
    ).json()["notificaciones"]

    for fila in inicial:
        respuesta = cliente.patch(
            f"/api/v1/notificaciones/centro/{fila['origen']}/"
            f"{fila['id_notificacion']}/posponer",
            headers=cabeceras,
        )
        assert respuesta.status_code == 200

    pospuestas = cliente.get(
        "/api/v1/notificaciones/centro?vista=pospuestas",
        headers=cabeceras,
    )
    zona = ZoneInfo("America/Caracas")
    manana = datetime.combine(
        datetime.now(zona).date() + timedelta(days=1),
        time.min,
        tzinfo=zona,
    )
    assert pospuestas.status_code == 200
    assert len(pospuestas.json()["notificaciones"]) == 2
    for fila in pospuestas.json()["notificaciones"]:
        fecha_pospuesta = datetime.fromisoformat(
            fila["pospuesta_hasta"].replace("Z", "+00:00")
        ).astimezone(zona)
        assert fecha_pospuesta == manana

    with cursor_usuarios() as cur:
        cur.execute(
            """
            UPDATE notificaciones_seguridad
               SET pospuesta_hasta = CURRENT_TIMESTAMP - INTERVAL '1 minute'
             WHERE id_destinatario = %s
            """,
            (admin["id"],),
        )
        cur.execute(
            """
            UPDATE notificaciones_reposicion
               SET pospuesta_hasta = CURRENT_TIMESTAMP - INTERVAL '1 minute'
             WHERE id_destinatario = %s
            """,
            (admin["id"],),
        )
    bandeja = cliente.get(
        "/api/v1/notificaciones/centro", headers=cabeceras
    )

    assert bandeja.status_code == 200
    assert bandeja.json()["totales"]["bandeja"] == 2
    assert bandeja.json()["totales"]["pospuestas"] == 0
