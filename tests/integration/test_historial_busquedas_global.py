"""Pruebas del historial central de busquedas.

Cubren autorizacion por capacidad, identidad tomada de la sesion, filtros y
paginacion en el servidor, ausencia de duplicados al paginar o reordenar, y el
aislamiento respecto del historial privado de 50 terminos por cuenta.
"""

from __future__ import annotations

import uuid
from datetime import datetime

import pytest

CAPACIDAD = "consultar_historial_busquedas_global"
BUSQUEDA = "/api/v1/inventario/busqueda"
HISTORIAL_GLOBAL = "/api/v1/historial-busquedas"
HISTORIAL_PERSONAL = "/api/v1/inventario/busqueda/historial"


def _token(cuenta, token_de):
    return {"Authorization": f"Bearer {token_de(cuenta)}"}


def _login_cookie(cliente, cuenta):
    cliente.cookies.clear()
    respuesta = cliente.post(
        "/api/v1/auth/login",
        json={"identificador": cuenta["usuario"], "password": cuenta["password"]},
    )
    assert respuesta.status_code == 200, respuesta.text


def _insertar(conexion, id_usuario, consulta, cuando=None):
    with conexion.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO bitacora_busquedas (id_usuario, consulta, consultada_en)
            VALUES (%s, %s, COALESCE(%s, CURRENT_TIMESTAMP))
            RETURNING id_evento
            """,
            (id_usuario, consulta, cuando),
        )
        return cursor.fetchone()[0]


def _contar(conexion, id_usuario):
    with conexion.cursor() as cursor:
        cursor.execute(
            "SELECT COUNT(*) FROM bitacora_busquedas WHERE id_usuario = %s",
            (id_usuario,),
        )
        return cursor.fetchone()[0]


@pytest.fixture
def rol_auditor(conexion_limpieza):
    """Crea un rol nuevo con la capacidad global, sin tocar los roles base."""
    nombre = f"auditor_{uuid.uuid4().hex[:10]}"
    with conexion_limpieza.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO rol (nombre, descripcion)
            VALUES (%s, 'Consulta del historial global de busquedas')
            RETURNING id_rol
            """,
            (nombre,),
        )
        id_rol = cursor.fetchone()[0]
        cursor.execute(
            """
            INSERT INTO rol_permiso (id_rol, id_permiso)
            SELECT %s, id_permiso FROM permiso WHERE clave = %s
            """,
            (id_rol, CAPACIDAD),
        )
    return nombre


@pytest.fixture
def auditor(rol_auditor, crear_cuenta):
    return crear_cuenta(
        usuario=f"auditor_{uuid.uuid4().hex[:8]}",
        rol=rol_auditor,
    )


class TestAutorizacion:
    def test_sin_sesion_responde_401(self, cliente):
        assert cliente.get(HISTORIAL_GLOBAL).status_code == 401

    def test_sin_permiso_responde_403(self, cliente, crear_cuenta, token_de):
        ventas = crear_cuenta(usuario="ventas_hist", rol="ventas")

        respuesta = cliente.get(
            HISTORIAL_GLOBAL, headers=_token(ventas, token_de)
        )

        assert respuesta.status_code == 403

    def test_pagina_redirige_si_no_tiene_permiso(
        self, cliente, crear_cuenta
    ):
        ventas = crear_cuenta(usuario="ventas_hist", rol="ventas")
        _login_cookie(cliente, ventas)

        respuesta = cliente.get("/historial-busquedas", follow_redirects=False)

        assert respuesta.status_code == 303
        assert respuesta.headers["location"] == "/dashboard"
        pagina_dashboard = cliente.get("/dashboard")
        assert 'href="/historial-busquedas"' not in pagina_dashboard.text
        assert 'id="submenu-actividad"' not in pagina_dashboard.text

    def test_pagina_visible_para_autorizado(self, cliente, auditor):
        _login_cookie(cliente, auditor)

        respuesta = cliente.get("/historial-busquedas")

        assert respuesta.status_code == 200
        assert "Historial de búsquedas" in respuesta.text
        assert 'id="submenu-actividad"' in respuesta.text
        assert 'href="/bitacora"' not in respuesta.text
        assert 'id="tabla-historial-global"' in respuesta.text
        assert 'data-tour="historial-global-eventos"' in respuesta.text
        tramo = respuesta.text.split('href="/historial-busquedas"', 1)[1][:180]
        assert 'aria-current="page"' in tramo

    def test_admin_conserva_el_acceso(self, cliente, crear_cuenta):
        admin = crear_cuenta(usuario="admin_hist", rol="admin")
        _login_cookie(cliente, admin)

        assert cliente.get("/historial-busquedas").status_code == 200


class TestConsulta:
    def test_autorizado_ve_busquedas_de_otros_incluido_admin(
        self, cliente, crear_cuenta, auditor, token_de, conexion_limpieza
    ):
        admin = crear_cuenta(usuario="admin_hist", rol="admin")
        ventas = crear_cuenta(usuario="ventas_hist", rol="ventas")
        token = uuid.uuid4().hex[:8]
        _insertar(conexion_limpieza, admin["id"], f"taladro admin {token}")
        _insertar(conexion_limpieza, ventas["id"], f"manguera ventas {token}")

        respuesta = cliente.get(
            HISTORIAL_GLOBAL, headers=_token(auditor, token_de)
        )

        assert respuesta.status_code == 200, respuesta.text
        datos = respuesta.json()
        assert datos["total"] == 2
        assert {evento["usuario"] for evento in datos["eventos"]} == {
            admin["usuario"],
            ventas["usuario"],
        }
        assert {evento["consulta"] for evento in datos["eventos"]} == {
            f"taladro admin {token}",
            f"manguera ventas {token}",
        }

    def test_filtros_y_paginacion_en_servidor(
        self, cliente, crear_cuenta, auditor, token_de, conexion_limpieza
    ):
        admin = crear_cuenta(usuario="admin_hist", rol="admin")
        ventas = crear_cuenta(usuario="ventas_hist", rol="ventas")
        token = uuid.uuid4().hex[:8]
        for indice in range(30):
            _insertar(
                conexion_limpieza,
                admin["id"],
                f"taladro admin {token} {indice}",
                datetime(2020, 1, 1, 10, 0, 0) if indice == 0 else None,
            )
        for indice in range(30):
            _insertar(
                conexion_limpieza,
                ventas["id"],
                f"manguera ventas {token} {indice}",
            )

        headers = _token(auditor, token_de)
        primera = cliente.get(
            HISTORIAL_GLOBAL, params={"limite": 50}, headers=headers
        )
        segunda = cliente.get(
            HISTORIAL_GLOBAL,
            params={"limite": 50, "pagina": 2},
            headers=headers,
        )

        assert primera.status_code == 200, primera.text
        assert primera.json()["total"] == 60
        assert len(primera.json()["eventos"]) == 50
        assert len(segunda.json()["eventos"]) == 10

        por_usuario = cliente.get(
            HISTORIAL_GLOBAL,
            params={"usuario": admin["usuario"]},
            headers=headers,
        ).json()
        assert por_usuario["total"] == 30

        por_rol = cliente.get(
            HISTORIAL_GLOBAL, params={"rol": "ventas"}, headers=headers
        ).json()
        assert por_rol["total"] == 30

        por_texto = cliente.get(
            HISTORIAL_GLOBAL, params={"texto": "taladro"}, headers=headers
        ).json()
        assert por_texto["total"] == 30

        por_fecha = cliente.get(
            HISTORIAL_GLOBAL,
            params={"desde": "2020-01-01", "hasta": "2020-01-01"},
            headers=headers,
        ).json()
        assert por_fecha["total"] == 1

        assert "admin" in por_fecha["roles"]
        assert "ventas" in por_fecha["roles"]

    def test_busqueda_general_y_ordenamiento_de_columnas(
        self, cliente, crear_cuenta, auditor, token_de, conexion_limpieza
    ):
        admin = crear_cuenta(usuario="admin_hist", rol="admin")
        ventas = crear_cuenta(usuario="ventas_hist", rol="ventas")
        token = uuid.uuid4().hex[:8]
        fecha_antigua = datetime(2020, 1, 1, 10, 0, 0)
        fecha_reciente = datetime(2021, 1, 1, 10, 0, 0)
        _insertar(conexion_limpieza, admin["id"], f"taladro {token}", fecha_antigua)
        _insertar(
            conexion_limpieza,
            ventas["id"],
            f"manguera {token}",
            fecha_reciente,
        )
        headers = _token(auditor, token_de)

        por_consulta = cliente.get(
            HISTORIAL_GLOBAL,
            params={
                "buscar": token,
                "ordenar_por": "consulta",
                "direccion": "asc",
            },
            headers=headers,
        )
        por_fecha = cliente.get(
            HISTORIAL_GLOBAL,
            params={
                "buscar": token,
                "ordenar_por": "fecha",
                "direccion": "asc",
            },
            headers=headers,
        )

        assert por_consulta.status_code == 200, por_consulta.text
        assert por_fecha.status_code == 200, por_fecha.text
        assert por_consulta.json()["total"] == 2
        assert por_consulta.json()["limite"] == 10
        assert [evento["consulta"] for evento in por_consulta.json()["eventos"]] == [
            f"manguera {token}",
            f"taladro {token}",
        ]
        assert [evento["consulta"] for evento in por_fecha.json()["eventos"]] == [
            f"taladro {token}",
            f"manguera {token}",
        ]

    def test_rechaza_rango_invertido_y_limite_mayor(
        self, cliente, auditor, token_de
    ):
        headers = _token(auditor, token_de)

        invertido = cliente.get(
            HISTORIAL_GLOBAL,
            params={"desde": "2020-01-02", "hasta": "2020-01-01"},
            headers=headers,
        )
        excesivo = cliente.get(
            HISTORIAL_GLOBAL, params={"limite": 101}, headers=headers
        )

        assert invertido.status_code == 400
        assert excesivo.status_code == 422

    def test_identidad_sale_de_la_sesion_y_no_del_cliente(
        self, cliente, crear_cuenta, token_de, conexion_limpieza
    ):
        admin = crear_cuenta(usuario="admin_hist", rol="admin")
        ventas = crear_cuenta(usuario="ventas_hist", rol="ventas")
        consulta = f"identidad {uuid.uuid4().hex[:10]}"

        respuesta = cliente.get(
            BUSQUEDA,
            params={"consulta": consulta, "id_usuario": admin["id"]},
            headers=_token(ventas, token_de),
        )

        assert respuesta.status_code == 200, respuesta.text
        with conexion_limpieza.cursor() as cursor:
            cursor.execute(
                "SELECT id_usuario FROM bitacora_busquedas WHERE consulta = %s",
                (consulta,),
            )
            filas = cursor.fetchall()
        assert filas == [(ventas["id"],)]
        assert _contar(conexion_limpieza, admin["id"]) == 0

    def test_paginar_y_reordenar_no_duplican_eventos(
        self, cliente, crear_cuenta, token_de, conexion_limpieza
    ):
        ventas = crear_cuenta(usuario="ventas_hist", rol="ventas")
        headers = _token(ventas, token_de)
        consulta = f"duplicados {uuid.uuid4().hex[:10]}"

        cliente.get(
            BUSQUEDA,
            params={"consulta": consulta, "registrar_historial_global": 1},
            headers=headers,
        )
        assert _contar(conexion_limpieza, ventas["id"]) == 1

        cliente.get(
            BUSQUEDA,
            params={
                "consulta": consulta,
                "pagina": 2,
                "registrar_historial_global": 0,
            },
            headers=headers,
        )
        cliente.get(
            BUSQUEDA,
            params={
                "consulta": consulta,
                "ordenar_por": "nombre",
                "registrar_historial_global": 0,
            },
            headers=headers,
        )
        assert _contar(conexion_limpieza, ventas["id"]) == 1

        # Sin el parametro, la inferencia tambien evita duplicados.
        cliente.get(
            BUSQUEDA, params={"consulta": consulta, "pagina": 2}, headers=headers
        )
        cliente.get(
            BUSQUEDA,
            params={"consulta": consulta, "ordenar_por": "nombre"},
            headers=headers,
        )
        assert _contar(conexion_limpieza, ventas["id"]) == 1

        # Una repeticion deliberada si cuenta como un evento nuevo.
        cliente.get(
            BUSQUEDA,
            params={"consulta": consulta, "registrar_historial_global": 1},
            headers=headers,
        )
        assert _contar(conexion_limpieza, ventas["id"]) == 2

    def test_historial_personal_es_aislado_y_su_borrado_no_toca_el_central(
        self, cliente, crear_cuenta, token_de, conexion_limpieza
    ):
        ventas = crear_cuenta(usuario="ventas_hist", rol="ventas")
        headers = _token(ventas, token_de)
        consulta = f"privado {uuid.uuid4().hex[:10]}"

        cliente.get(
            BUSQUEDA,
            params={"consulta": consulta, "registrar_historial_global": 1},
            headers=headers,
        )

        personal = cliente.get(HISTORIAL_PERSONAL, headers=headers).json()
        assert consulta in personal
        assert _contar(conexion_limpieza, ventas["id"]) == 1

        borrado = cliente.delete(HISTORIAL_PERSONAL, headers=headers)

        assert borrado.status_code == 204
        assert cliente.get(HISTORIAL_PERSONAL, headers=headers).json() == []
        assert _contar(conexion_limpieza, ventas["id"]) == 1

    def test_fallo_del_historial_central_no_bloquea_resultados(
        self, cliente, crear_cuenta, token_de, monkeypatch, caplog
    ):
        from app.api.v1 import inventario

        ventas = crear_cuenta(usuario="ventas_hist", rol="ventas")
        consulta = f"fallo {uuid.uuid4().hex[:10]}"

        def _falla(*_args, **_kwargs):
            raise RuntimeError("fallo simulado del historial central")

        monkeypatch.setattr(
            inventario.bitacora_busquedas_model, "registrar", _falla
        )

        with caplog.at_level("ERROR", logger="ferreteria.api.inventario"):
            respuesta = cliente.get(
                BUSQUEDA,
                params={"consulta": consulta},
                headers=_token(ventas, token_de),
            )

        assert respuesta.status_code == 200, respuesta.text
        assert "historial global" in caplog.text
