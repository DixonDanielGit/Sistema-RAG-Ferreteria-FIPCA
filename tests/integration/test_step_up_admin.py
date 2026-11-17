"""Pruebas de seguridad reforzada para cuentas administradoras (step-up).

Cubren:

* la confirmacion con la clave actual para operaciones sensibles;
* la convivencia de varios administradores y la proteccion del ultimo;
* los limites de un gestor con ``usuarios:gestionar`` frente a cuentas admin;
* la delegacion de capacidades;
* la auditoria estructurada, que nunca guarda secretos.
"""

from __future__ import annotations

from io import BytesIO
from uuid import uuid4

from PIL import Image

from app.models import bitacora
from app.models import usuario as usuario_model

MENSAJE_AUSENTE = "Confirme la operación con su contraseña actual"
MENSAJE_INVALIDA = "La contraseña de confirmación no es correcta"
CLAVE_ERRONEA = "ClaveEquivocada123"


def _token(cuenta, token_de):
    return {"Authorization": f"Bearer {token_de(cuenta)}"}


def _png() -> bytes:
    salida = BytesIO()
    Image.new("RGB", (20, 20), color=(36, 99, 235)).save(salida, format="PNG")
    return salida.getvalue()


def _nombre_rol() -> str:
    return f"equipo_{uuid4().hex[:10]}"


def _datos_rol(nombre, permisos=(), password=None):
    datos = {
        "nombre": nombre,
        "descripcion": "Rol de prueba",
        "permisos": list(permisos),
    }
    if password is not None:
        datos["password_confirmacion"] = password
    return datos


def _datos_cuenta(usuario, rol, *, password="ClaveSegura123", confirmacion=None):
    sufijo = uuid4().hex[:10]
    datos = {
        "cedula": f"V-{10000000 + uuid4().int % 89999999}",
        "nombre": "Nuevo",
        "apellido": "Admin",
        "usuario": usuario,
        "correo": f"{usuario}.{sufijo}@ferreteria.test",
        "password": password,
        "rol": rol,
    }
    if confirmacion is not None:
        datos["password_confirmacion"] = confirmacion
    return datos


def _crear_admin_extra(cliente, admin, token_de, usuario="admin.dos"):
    respuesta = cliente.post(
        "/api/v1/auth/register",
        json=_datos_cuenta(usuario, "admin", confirmacion=admin["password"]),
        headers=_token(admin, token_de),
    )
    assert respuesta.status_code == 201, respuesta.text
    return respuesta.json()


def _gestor_con_permiso(cliente, crear_cuenta, token_de):
    """Crea un rol con ``usuarios:gestionar`` y una cuenta que lo usa."""
    admin = crear_cuenta()
    nombre = _nombre_rol()
    creado = cliente.post(
        "/api/v1/auth/roles",
        json=_datos_rol(nombre, ["usuarios:gestionar"], admin["password"]),
        headers=_token(admin, token_de),
    )
    assert creado.status_code == 201, creado.text
    gestor = crear_cuenta(usuario="gestor", rol=nombre)
    return admin, gestor, nombre


class TestConfirmacionDeClave:
    def test_alta_de_admin_sin_confirmacion_devuelve_403(
        self, cliente, crear_cuenta, token_de
    ):
        admin = crear_cuenta()

        respuesta = cliente.post(
            "/api/v1/auth/register",
            json=_datos_cuenta("admin.nuevo", "admin"),
            headers=_token(admin, token_de),
        )

        assert respuesta.status_code == 403
        assert respuesta.json()["detail"] == MENSAJE_AUSENTE
        assert usuario_model.contar() == 1

    def test_alta_de_admin_con_clave_incorrecta_devuelve_403(
        self, cliente, crear_cuenta, token_de
    ):
        admin = crear_cuenta()

        respuesta = cliente.post(
            "/api/v1/auth/register",
            json=_datos_cuenta(
                "admin.nuevo", "admin", confirmacion=CLAVE_ERRONEA
            ),
            headers=_token(admin, token_de),
        )

        assert respuesta.status_code == 403
        assert respuesta.json()["detail"] == MENSAJE_INVALIDA
        assert usuario_model.contar() == 1

    def test_alta_de_admin_con_clave_correcta_permite_varios_admins(
        self, cliente, crear_cuenta, token_de
    ):
        admin = crear_cuenta()

        respuesta = cliente.post(
            "/api/v1/auth/register",
            json=_datos_cuenta(
                "admin.nuevo", "admin", confirmacion=admin["password"]
            ),
            headers=_token(admin, token_de),
        )

        assert respuesta.status_code == 201
        assert respuesta.json()["rol"] == "admin"
        assert respuesta.json()["activo"] is True
        assert usuario_model.contar() == 2

    def test_la_primera_cuenta_admin_no_exige_confirmacion(
        self, cliente, usuarios_limpios
    ):
        respuesta = cliente.post(
            "/api/v1/auth/register",
            json=_datos_cuenta("primer.admin", "admin"),
        )

        assert respuesta.status_code == 201
        assert respuesta.json()["rol"] == "admin"


class TestMultiplesAdmins:
    def test_un_admin_puede_retirar_el_rol_a_otro_admin(
        self, cliente, crear_cuenta, token_de
    ):
        admin = crear_cuenta()
        otro = _crear_admin_extra(cliente, admin, token_de)

        respuesta = cliente.patch(
            f"/api/v1/auth/usuarios/{otro['id']}/rol",
            json={
                "rol": "ventas",
                "password_confirmacion": admin["password"],
            },
            headers=_token(admin, token_de),
        )

        assert respuesta.status_code == 200
        assert respuesta.json()["rol"] == "ventas"

    def test_el_modelo_protege_al_ultimo_admin_para_un_actor_sistema(
        self, crear_cuenta
    ):
        admin = crear_cuenta()

        assert (
            usuario_model.actualizar_rol_admin(
                admin["id"], "ventas", id_actor=None, actor_admin=True
            )
            == "ultimo_admin"
        )
        assert (
            usuario_model.actualizar_estado_admin(
                admin["id"], False, id_actor=None, actor_admin=True
            )
            == "ultimo_admin"
        )

    def test_el_modelo_protege_el_autocambio_de_rol_y_estado(self, crear_cuenta):
        admin = crear_cuenta()

        assert (
            usuario_model.actualizar_rol_admin(
                admin["id"], "ventas", id_actor=admin["id"], actor_admin=True
            )
            == "auto_protegido"
        )
        assert (
            usuario_model.actualizar_estado_admin(
                admin["id"], False, id_actor=admin["id"], actor_admin=True
            )
            == "auto_protegido"
        )


class TestGestorSinRolAdmin:
    def test_no_puede_crear_otro_administrador(
        self, cliente, crear_cuenta, token_de
    ):
        _admin, gestor, _nombre = _gestor_con_permiso(
            cliente, crear_cuenta, token_de
        )

        respuesta = cliente.post(
            "/api/v1/auth/register",
            json=_datos_cuenta(
                "admin.tercero", "admin", confirmacion=gestor["password"]
            ),
            headers=_token(gestor, token_de),
        )

        assert respuesta.status_code == 403
        assert "rol admin" in respuesta.json()["detail"]

    def test_no_puede_operar_sobre_una_cuenta_admin(
        self, cliente, crear_cuenta, token_de
    ):
        admin, gestor, _nombre = _gestor_con_permiso(
            cliente, crear_cuenta, token_de
        )
        headers = _token(gestor, token_de)
        ruta = f"/api/v1/auth/usuarios/{admin['id']}"

        edicion = cliente.put(
            ruta,
            json={
                "cedula": "V-22334455",
                "nombre": "Ana",
                "apellido": "Perez",
                "usuario": "admin.editado",
                "correo": "admin.editado@ferreteria.test",
                "rol": "ventas",
            },
            headers=headers,
        )
        cambio_rol = cliente.patch(
            f"{ruta}/rol", json={"rol": "ventas"}, headers=headers
        )
        cambio_estado = cliente.patch(
            f"{ruta}/estado", json={"activo": False}, headers=headers
        )
        restablecer = cliente.post(
            f"{ruta}/restablecer-password", json={}, headers=headers
        )
        subir_imagen = cliente.post(
            f"{ruta}/imagen",
            files={"archivo": ("foto.png", _png(), "image/png")},
            headers=headers,
        )
        quitar_imagen = cliente.delete(f"{ruta}/imagen", headers=headers)

        for respuesta in (
            edicion,
            cambio_rol,
            cambio_estado,
            restablecer,
            subir_imagen,
            quitar_imagen,
        ):
            assert respuesta.status_code == 403, respuesta.text
            assert "administrador" in respuesta.json()["detail"]

        # La cuenta admin sigue intacta.
        actual = usuario_model.buscar_por_id(admin["id"])
        assert actual["rol"] == "admin"
        assert actual["activo"] is True

    def test_si_puede_gestionar_cuentas_que_no_son_admin(
        self, cliente, crear_cuenta, token_de
    ):
        _admin, gestor, _nombre = _gestor_con_permiso(
            cliente, crear_cuenta, token_de
        )

        respuesta = cliente.post(
            "/api/v1/auth/register",
            json=_datos_cuenta("vendedor.nuevo", "ventas"),
            headers=_token(gestor, token_de),
        )

        assert respuesta.status_code == 201
        assert respuesta.json()["rol"] == "ventas"

    def test_no_puede_delegar_capacidades_que_no_tiene(
        self, cliente, crear_cuenta, token_de
    ):
        admin, gestor, _nombre = _gestor_con_permiso(
            cliente, crear_cuenta, token_de
        )
        nombre = _nombre_rol()
        creado = cliente.post(
            "/api/v1/auth/roles",
            json=_datos_rol(nombre, ["catalogos:ingestar"], admin["password"]),
            headers=_token(admin, token_de),
        )
        assert creado.status_code == 201, creado.text
        objetivo = crear_cuenta(usuario="objetivo", rol="ventas")
        headers = _token(gestor, token_de)

        alta = cliente.post(
            "/api/v1/auth/register",
            json=_datos_cuenta("operador.nuevo", nombre),
            headers=headers,
        )
        cambio = cliente.patch(
            f"/api/v1/auth/usuarios/{objetivo['id']}/rol",
            json={"rol": nombre},
            headers=headers,
        )

        for respuesta in (alta, cambio):
            assert respuesta.status_code == 403, respuesta.text
            assert "capacidades" in respuesta.json()["detail"]


class TestAutoproteccion:
    def test_un_admin_no_cambia_su_rol_ni_desactiva_su_cuenta(
        self, cliente, crear_cuenta, token_de
    ):
        admin = crear_cuenta()
        headers = _token(admin, token_de)
        ruta = f"/api/v1/auth/usuarios/{admin['id']}"

        cambio_rol = cliente.patch(
            f"{ruta}/rol",
            json={"rol": "ventas", "password_confirmacion": admin["password"]},
            headers=headers,
        )
        desactivar = cliente.patch(
            f"{ruta}/estado",
            json={"activo": False, "password_confirmacion": admin["password"]},
            headers=headers,
        )

        assert cambio_rol.status_code == 403
        assert "propio rol" in cambio_rol.json()["detail"]
        assert desactivar.status_code == 403
        assert "propia cuenta" in desactivar.json()["detail"]

        actual = usuario_model.buscar_por_id(admin["id"])
        assert actual["rol"] == "admin"
        assert actual["activo"] is True


class TestImagenesDeAdmin:
    def test_imagen_de_otra_cuenta_admin_exige_confirmacion(
        self, cliente, crear_cuenta, token_de
    ):
        admin = crear_cuenta()
        otro = _crear_admin_extra(cliente, admin, token_de)
        ruta = f"/api/v1/auth/usuarios/{otro['id']}/imagen"
        headers = _token(admin, token_de)

        sin_clave = cliente.post(
            ruta,
            files={"archivo": ("foto.png", _png(), "image/png")},
            headers=headers,
        )
        assert sin_clave.status_code == 403
        assert sin_clave.json()["detail"] == MENSAJE_AUSENTE

        con_clave = cliente.post(
            ruta,
            files={"archivo": ("foto.png", _png(), "image/png")},
            data={"password_confirmacion": admin["password"]},
            headers=headers,
        )
        assert con_clave.status_code == 200

        sin_borrar = cliente.request("DELETE", ruta, json={}, headers=headers)
        assert sin_borrar.status_code == 403
        assert sin_borrar.json()["detail"] == MENSAJE_AUSENTE

        con_borrar = cliente.request(
            "DELETE",
            ruta,
            json={"password_confirmacion": admin["password"]},
            headers=headers,
        )
        assert con_borrar.status_code == 200
        assert cliente.get(ruta, headers=headers).status_code == 404

    def test_imagen_de_una_cuenta_no_admin_no_exige_confirmacion(
        self, cliente, crear_cuenta, token_de
    ):
        admin = crear_cuenta()
        ventas = crear_cuenta(usuario="vendedor", rol="ventas")
        ruta = f"/api/v1/auth/usuarios/{ventas['id']}/imagen"

        subida = cliente.post(
            ruta,
            files={"archivo": ("foto.png", _png(), "image/png")},
            headers=_token(admin, token_de),
        )

        assert subida.status_code == 200


class TestRolesConConfirmacion:
    def test_crud_de_roles_exige_confirmacion(
        self, cliente, crear_cuenta, token_de
    ):
        admin = crear_cuenta()
        headers = _token(admin, token_de)
        nombre = _nombre_rol()

        sin_clave = cliente.post(
            "/api/v1/auth/roles",
            json=_datos_rol(nombre),
            headers=headers,
        )
        assert sin_clave.status_code == 403
        assert sin_clave.json()["detail"] == MENSAJE_AUSENTE
        assert not any(
            rol["nombre"] == nombre
            for rol in cliente.get("/api/v1/auth/roles", headers=headers).json()
        )

        mal_clave = cliente.post(
            "/api/v1/auth/roles",
            json=_datos_rol(nombre, password=CLAVE_ERRONEA),
            headers=headers,
        )
        assert mal_clave.status_code == 403
        assert mal_clave.json()["detail"] == MENSAJE_INVALIDA

        creado = cliente.post(
            "/api/v1/auth/roles",
            json=_datos_rol(nombre, ["catalogos:ingestar"], admin["password"]),
            headers=headers,
        )
        assert creado.status_code == 201
        id_rol = creado.json()["id_rol"]

        sin_actualizar = cliente.put(
            f"/api/v1/auth/roles/{id_rol}",
            json=_datos_rol(nombre, ["catalogos:eliminar"]),
            headers=headers,
        )
        assert sin_actualizar.status_code == 403
        actual = next(
            rol
            for rol in cliente.get("/api/v1/auth/roles", headers=headers).json()
            if rol["id_rol"] == id_rol
        )
        assert set(actual["permisos"]) == {"catalogos:ingestar"}

        actualizado = cliente.put(
            f"/api/v1/auth/roles/{id_rol}",
            json=_datos_rol(
                nombre, ["catalogos:eliminar"], admin["password"]
            ),
            headers=headers,
        )
        assert actualizado.status_code == 200
        assert set(actualizado.json()["permisos"]) == {"catalogos:eliminar"}

        sin_eliminar = cliente.request(
            "DELETE", f"/api/v1/auth/roles/{id_rol}", json={}, headers=headers
        )
        assert sin_eliminar.status_code == 403
        assert any(
            rol["id_rol"] == id_rol
            for rol in cliente.get("/api/v1/auth/roles", headers=headers).json()
        )

        eliminado = cliente.request(
            "DELETE",
            f"/api/v1/auth/roles/{id_rol}",
            json={"password_confirmacion": admin["password"]},
            headers=headers,
        )
        assert eliminado.status_code == 200


class TestRestablecimientoDeAdmin:
    def test_restablecer_la_clave_de_un_admin_exige_confirmacion(
        self, cliente, crear_cuenta, token_de
    ):
        admin = crear_cuenta()
        otro = _crear_admin_extra(cliente, admin, token_de)
        ruta = f"/api/v1/auth/usuarios/{otro['id']}/restablecer-password"
        headers = _token(admin, token_de)

        sin_clave = cliente.post(ruta, json={}, headers=headers)
        assert sin_clave.status_code == 403
        assert sin_clave.json()["detail"] == MENSAJE_AUSENTE

        mal_clave = cliente.post(
            ruta,
            json={"password_confirmacion": CLAVE_ERRONEA},
            headers=headers,
        )
        assert mal_clave.status_code == 403
        assert mal_clave.json()["detail"] == MENSAJE_INVALIDA

        correcto = cliente.post(
            ruta,
            json={"password_confirmacion": admin["password"]},
            headers=headers,
        )
        assert correcto.status_code == 200
        assert correcto.json()["password_temporal"]
        assert correcto.json()["usuario"]["debe_cambiar_clave"] is True

    def test_restablecer_la_clave_de_un_no_admin_no_exige_confirmacion(
        self, cliente, crear_cuenta, token_de
    ):
        admin = crear_cuenta()
        ventas = crear_cuenta(usuario="vendedor", rol="ventas")

        respuesta = cliente.post(
            f"/api/v1/auth/usuarios/{ventas['id']}/restablecer-password",
            json={},
            headers=_token(admin, token_de),
        )

        assert respuesta.status_code == 200
        assert respuesta.json()["password_temporal"]


class TestAuditoriaEstructurada:
    def test_registra_estado_anterior_y_posterior_sin_secretos(
        self, cliente, crear_cuenta, token_de
    ):
        admin = crear_cuenta()
        otro = _crear_admin_extra(cliente, admin, token_de)
        headers = _token(admin, token_de)

        respuesta = cliente.patch(
            f"/api/v1/auth/usuarios/{otro['id']}/rol",
            json={"rol": "ventas", "password_confirmacion": admin["password"]},
            headers=headers,
        )
        assert respuesta.status_code == 200

        evento = bitacora.listar(limite=1)[0]
        detalle = evento["detalle"]
        assert detalle["operacion"] == "cambiar_rol"
        assert detalle["antes"]["rol"] == "admin"
        assert detalle["despues"]["rol"] == "ventas"
        assert "password" not in str(detalle)
        assert admin["password"] not in str(detalle)

    def test_una_confirmacion_fallida_queda_auditada_sin_la_clave(
        self, cliente, crear_cuenta, token_de
    ):
        admin = crear_cuenta()
        nombre = _nombre_rol()

        respuesta = cliente.post(
            "/api/v1/auth/roles",
            json=_datos_rol(nombre, password=CLAVE_ERRONEA),
            headers=_token(admin, token_de),
        )
        assert respuesta.status_code == 403

        evento = bitacora.listar(limite=1)[0]
        detalle = evento["detalle"]
        assert detalle["motivo"] == "password_confirmacion_invalida"
        assert detalle["accion"] == "crear rol"
        assert CLAVE_ERRONEA not in str(detalle)

    def test_el_evento_de_alta_guarda_la_cuenta_sin_hash(
        self, cliente, crear_cuenta, token_de
    ):
        admin = crear_cuenta()
        _crear_admin_extra(cliente, admin, token_de)

        evento = bitacora.listar(limite=1)[0]
        detalle = evento["detalle"]
        assert detalle["operacion"] == "alta_cuenta"
        assert detalle["rol"] == "admin"
        assert detalle["cuenta"]["rol"] == "admin"
        assert "password" not in str(detalle)
        assert "scrypt" not in str(detalle)
