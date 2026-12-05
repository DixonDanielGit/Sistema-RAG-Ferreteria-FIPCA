"""Persistencia de configuración y notificaciones de reposición."""

from __future__ import annotations

from typing import Any

from psycopg2.extras import Json

from app.db.session import cursor_usuarios

CONFIGURACION_PREDETERMINADA: dict[str, Any] = {
    "periodo_ventas": "mensual",
    "dias_cobertura": 14,
    "frecuencia": "diaria_1",
    "deposito_codigo": None,
    "habilitada": False,
    "ultimo_slot_ejecutado": None,
}


def obtener_configuracion() -> dict[str, Any]:
    with cursor_usuarios(commit=False) as cur:
        cur.execute(
            """
            SELECT periodo_ventas, dias_cobertura, frecuencia,
                   deposito_codigo, habilitada, ultimo_slot_ejecutado
              FROM configuracion_alertas_reposicion
             WHERE id = 1
            """
        )
        fila = cur.fetchone()
    if fila is None:
        return dict(CONFIGURACION_PREDETERMINADA)
    return dict(fila)


def guardar_configuracion(
    datos: dict[str, Any], id_administrador: int
) -> dict[str, Any]:
    with cursor_usuarios() as cur:
        cur.execute(
            """
            INSERT INTO configuracion_alertas_reposicion
                (id, periodo_ventas, dias_cobertura, frecuencia,
                 deposito_codigo, habilitada, actualizado_por, actualizado_en)
            VALUES (1, %s, %s, %s, %s, %s, %s, CURRENT_TIMESTAMP)
            ON CONFLICT (id) DO UPDATE SET
                periodo_ventas = EXCLUDED.periodo_ventas,
                dias_cobertura = EXCLUDED.dias_cobertura,
                frecuencia = EXCLUDED.frecuencia,
                deposito_codigo = EXCLUDED.deposito_codigo,
                habilitada = EXCLUDED.habilitada,
                actualizado_por = EXCLUDED.actualizado_por,
                actualizado_en = CURRENT_TIMESTAMP
            RETURNING periodo_ventas, dias_cobertura, frecuencia,
                      deposito_codigo, habilitada, ultimo_slot_ejecutado
            """,
            (
                datos["periodo_ventas"],
                datos["dias_cobertura"],
                datos["frecuencia"],
                datos["deposito_codigo"],
                datos["habilitada"],
                id_administrador,
            ),
        )
        return dict(cur.fetchone())


def ultimo_slot_ejecutado() -> str | None:
    with cursor_usuarios(commit=False) as cur:
        cur.execute(
            "SELECT ultimo_slot_ejecutado "
            "FROM configuracion_alertas_reposicion WHERE id = 1"
        )
        fila = cur.fetchone()
    return str(fila["ultimo_slot_ejecutado"]) if fila else None


def marcar_slot_ejecutado(slot: str) -> None:
    with cursor_usuarios() as cur:
        cur.execute(
            """
            UPDATE configuracion_alertas_reposicion
               SET ultimo_slot_ejecutado = %s,
                   actualizado_en = CURRENT_TIMESTAMP
             WHERE id = 1
            """,
            (slot,),
        )


def preparar_estado(
    deposito_codigo: int,
    recomendaciones: list[dict[str, Any]],
    slot: str,
    codigos_evaluados: set[str],
) -> list[dict[str, Any]]:
    """Desactiva recuperados y marca qué productos ameritan aviso en este slot."""
    codigos_actuales = {str(item["codigo"]) for item in recomendaciones}
    notificables: list[dict[str, Any]] = []
    with cursor_usuarios() as cur:
        cur.execute(
            """
            SELECT codigo_producto, activa, ultimo_slot_notificado
              FROM estado_alertas_reposicion
             WHERE deposito_codigo = %s
             FOR UPDATE
            """,
            (deposito_codigo,),
        )
        anteriores = {str(row["codigo_producto"]): dict(row) for row in cur.fetchall()}

        for codigo, fila in anteriores.items():
            if (
                codigo in codigos_evaluados
                and codigo not in codigos_actuales
                and fila["activa"]
            ):
                cur.execute(
                    """
                    UPDATE estado_alertas_reposicion
                       SET activa = FALSE,
                           ultimo_slot_notificado = NULL,
                           actualizado_en = CURRENT_TIMESTAMP
                     WHERE codigo_producto = %s AND deposito_codigo = %s
                    """,
                    (codigo, deposito_codigo),
                )

        for item in recomendaciones:
            codigo = str(item["codigo"])
            fila = anteriores.get(codigo)
            nuevo_episodio = fila is None or not fila["activa"]
            if nuevo_episodio or fila["ultimo_slot_notificado"] != slot:
                notificables.append(item)
            cur.execute(
                """
                INSERT INTO estado_alertas_reposicion
                    (codigo_producto, deposito_codigo, activa,
                     ultimo_slot_notificado, actualizado_en)
                VALUES (%s, %s, TRUE, NULL, CURRENT_TIMESTAMP)
                ON CONFLICT (codigo_producto, deposito_codigo) DO UPDATE SET
                    activa = TRUE,
                    actualizado_en = CURRENT_TIMESTAMP
                """,
                (codigo, deposito_codigo),
            )
    return notificables


def marcar_productos_notificados(
    deposito_codigo: int, productos: list[dict[str, Any]], slot: str
) -> None:
    if not productos:
        return
    with cursor_usuarios() as cur:
        cur.executemany(
            """
            UPDATE estado_alertas_reposicion
               SET ultimo_slot_notificado = %s,
                   actualizado_en = CURRENT_TIMESTAMP
             WHERE codigo_producto = %s AND deposito_codigo = %s
            """,
            [(slot, str(item["codigo"]), deposito_codigo) for item in productos],
        )


def crear_para_destinatarios(
    destinatarios: list[int],
    *,
    slot: str,
    titulo: str,
    resumen: str,
    detalle: dict[str, Any],
) -> list[dict[str, Any]]:
    filas: list[dict[str, Any]] = []
    if not destinatarios:
        return filas
    with cursor_usuarios() as cur:
        for id_destinatario in destinatarios:
            cur.execute(
                """
                INSERT INTO notificaciones_reposicion
                    (id_destinatario, slot_ejecucion, titulo, resumen, detalle)
                SELECT u.id, %s, %s, %s, %s
                  FROM usuarios u
                  JOIN rol r ON r.id_rol = u.id_rol
                 WHERE u.id = %s AND u.activo
                   AND LOWER(r.nombre) = 'admin'
                ON CONFLICT (id_destinatario, slot_ejecucion) DO NOTHING
                RETURNING id_notificacion, id_destinatario
                """,
                (slot, titulo, resumen, Json(detalle), id_destinatario),
            )
            fila = cur.fetchone()
            if fila:
                filas.append(dict(fila))
    return filas


def obtener_detalle_exportacion(
    id_destinatario: int, id_notificacion: int
) -> dict[str, Any] | None:
    with cursor_usuarios(commit=False) as cur:
        cur.execute(
            """
            SELECT detalle
              FROM notificaciones_reposicion
             WHERE id_destinatario = %s
               AND id_notificacion = %s
            """,
            (id_destinatario, id_notificacion),
        )
        fila = cur.fetchone()
    if fila is None:
        return None
    detalle = fila["detalle"]
    return dict(detalle) if isinstance(detalle, dict) else {}


def listar(
    id_destinatario: int,
    limite: int = 50,
    antes_de: int | None = None,
    *,
    solo_activas: bool = False,
) -> dict[str, Any]:
    limite = max(1, min(int(limite), 100))
    condicion_activa = (
        "AND completada_en IS NULL "
        "AND (pospuesta_hasta IS NULL OR pospuesta_hasta <= CURRENT_TIMESTAMP)"
        if solo_activas
        else ""
    )
    condicion_pendientes = (
        "AND completada_en IS NULL "
        "AND (pospuesta_hasta IS NULL OR pospuesta_hasta <= CURRENT_TIMESTAMP)"
        if solo_activas
        else ""
    )
    with cursor_usuarios(commit=False) as cur:
        cur.execute(
            f"""
            SELECT id_notificacion, titulo, resumen,
                   detalle - 'productos_exportacion' AS detalle,
                   creada_en, leida_en
              FROM notificaciones_reposicion
             WHERE id_destinatario = %s
               AND (%s IS NULL OR id_notificacion < %s)
               {condicion_activa}
             ORDER BY id_notificacion DESC
             LIMIT %s
            """,
            (id_destinatario, antes_de, antes_de, limite + 1),
        )
        filas = [dict(fila) for fila in cur.fetchall()]
        cur.execute(
            f"""
            SELECT COUNT(*) AS pendientes
              FROM notificaciones_reposicion
             WHERE id_destinatario = %s
               AND leida_en IS NULL
               {condicion_pendientes}
            """,
            (id_destinatario,),
        )
        conteo = cur.fetchone()
    hay_mas = len(filas) > limite
    notificaciones = filas[:limite]
    return {
        "notificaciones": notificaciones,
        "pendientes": int(conteo["pendientes"]) if conteo else 0,
        "siguiente_cursor": (
            int(notificaciones[-1]["id_notificacion"])
            if hay_mas and notificaciones
            else None
        ),
    }


def marcar_todas_leidas(
    id_destinatario: int,
    *,
    solo_activas: bool = False,
) -> int:
    condicion_activa = (
        "AND completada_en IS NULL "
        "AND (pospuesta_hasta IS NULL OR pospuesta_hasta <= CURRENT_TIMESTAMP)"
        if solo_activas
        else ""
    )
    with cursor_usuarios() as cur:
        cur.execute(
            f"""
            UPDATE notificaciones_reposicion
               SET leida_en = CURRENT_TIMESTAMP
             WHERE id_destinatario = %s
               AND leida_en IS NULL
               {condicion_activa}
            """,
            (id_destinatario,),
        )
        return cur.rowcount


def eliminar(id_destinatario: int, id_notificacion: int) -> bool:
    with cursor_usuarios() as cur:
        cur.execute(
            """
            DELETE FROM notificaciones_reposicion
             WHERE id_notificacion = %s
               AND id_destinatario = %s
            RETURNING id_notificacion
            """,
            (id_notificacion, id_destinatario),
        )
        return cur.fetchone() is not None
