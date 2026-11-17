"""Pruebas unitarias de validacion de entrada para cuentas y autenticacion."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.schemas.usuario_schema import (
    CambioPasswordRequest,
    ConfirmacionPasswordRequest,
    EstadoCuentaActualizar,
    LoginRequest,
    PerfilActualizar,
    RecuperarPasswordRequest,
    RestablecerPasswordAdminRequest,
    RestablecerPasswordRequest,
    RolActualizar,
    RolCrear,
    RolEliminarRequest,
    UsuarioAdminActualizar,
    UsuarioRegistro,
)


def datos_registro(**cambios) -> dict[str, str]:
    datos = {
        "cedula": "V-12345678",
        "nombre": "Ana Maria",
        "apellido": "Perez",
        "usuario": "ana.perez",
        "correo": "ana.perez@ferreteria.test",
        "password": "ClaveSegura123",
    }
    datos.update(cambios)
    return datos


def datos_perfil(**cambios) -> dict[str, str]:
    datos = {
        "cedula": "V-12345678",
        "nombre": "Ana Maria",
        "apellido": "Perez",
        "usuario": "ana.perez",
        "correo": "ana.perez@ferreteria.test",
    }
    datos.update(cambios)
    return datos


class TestEsquemaRegistro:
    def test_login_normaliza_y_valida_usuario_o_correo(self):
        usuario = LoginRequest(identificador=" Ana.Perez ", password="x")
        correo = LoginRequest(
            identificador=" Ana.Perez@Ferreteria.Test ",
            password="x",
        )

        assert usuario.identificador == "ana.perez"
        assert correo.identificador == "ana.perez@ferreteria.test"

    @pytest.mark.parametrize(
        "identificador",
        ["uno", " ana ", "ana@-ferreteria.test", "ana..perez@ferreteria.test"],
    )
    def test_login_rechaza_identificadores_invalidos(self, identificador):
        with pytest.raises(ValidationError):
            LoginRequest(identificador=identificador, password="ClaveSegura123")

    def test_normaliza_identificadores_y_rol(self):
        datos = UsuarioRegistro(
            **datos_registro(
                cedula=" v-12345678 ",
                usuario=" Ana.Perez ",
                correo=" Ana.Perez+Ventas@Sub.Ferreteria.Test ",
                rol=" ADMIN ",
            )
        )

        assert datos.cedula == "V-12345678"
        assert datos.usuario == "ana.perez"
        assert datos.correo == "ana.perez+ventas@sub.ferreteria.test"
        assert datos.rol == "admin"

    @pytest.mark.parametrize(
        "cambio",
        [
            {"cedula": "V-١٢٣٤٥٦٧٨"},
            {"cedula": "V-1234567890"},
            {"nombre": "Ana2"},
            {"usuario": ".ana"},
            {"usuario": "ana."},
            {"usuario": "ana perez"},
            {"correo": "ana..perez@ferreteria.test"},
            {"correo": "ana@-ferreteria.test"},
            {"correo": "ana@ferreteria-.test"},
            {"correo": "ana@ferreteria.c"},
            {"rol": "supervisor de turno"},
            {"password": "Clave1"},
            {"password": "12345678"},
        ],
    )
    def test_rechaza_datos_que_no_cumplen_las_reglas(self, cambio):
        with pytest.raises(ValidationError):
            UsuarioRegistro(**datos_registro(**cambio))

    @pytest.mark.parametrize(
        "rol", ["admin", "ventas", "supervisor", "jefe_almacen", "ventas-2"]
    )
    def test_acepta_roles_configurables_con_formato_valido(self, rol):
        """Desde la migracion 6_0 el rol es una clave configurable en la base.

        El esquema solo comprueba el formato; que el rol exista lo valida la
        ruta con el modelo (400 "El rol indicado no existe").
        """
        assert UsuarioRegistro(**datos_registro(rol=rol)).rol == rol

    def test_rechaza_campos_no_declarados(self):
        with pytest.raises(ValidationError):
            UsuarioRegistro(**datos_registro(es_admin=True))

    def test_login_no_aplica_politica_de_alta_a_contrasenas_legacy(self):
        datos = LoginRequest(identificador="ana.perez", password="x")

        assert datos.password == "x"


class TestEsquemasDePerfilYRoles:
    def test_perfil_normaliza_y_comparte_validadores_del_registro(self):
        datos = PerfilActualizar(
            **datos_perfil(correo=" ANA.PEREZ+PERFIL@Ferreteria.Test ")
        )

        assert datos.correo == "ana.perez+perfil@ferreteria.test"

    @pytest.mark.parametrize(
        "esquema, datos",
        [
            (PerfilActualizar, datos_perfil(correo="ana@-ferreteria.test")),
            (
                UsuarioAdminActualizar,
                {**datos_perfil(), "rol": "supervisor de turno"},
            ),
            (RolActualizar, {"rol": "supervisor de turno"}),
        ],
    )
    def test_rechaza_reglas_invalidas_en_cada_operacion(self, esquema, datos):
        with pytest.raises(ValidationError):
            esquema(**datos)

    def test_normaliza_rol_de_actualizacion(self):
        assert RolActualizar(rol=" ADMIN ").rol == "admin"

    def test_perfil_no_permite_editar_campos_administrativos(self):
        with pytest.raises(ValidationError):
            PerfilActualizar(**datos_perfil(rol="admin"))


class TestEsquemasDeCambioDePassword:
    def test_cambio_acepta_las_tres_claves(self):
        datos = CambioPasswordRequest(
            password_actual="ClaveActual123",
            password_nueva="ClaveNueva2026",
            password_confirmacion="ClaveNueva2026",
        )

        assert datos.password_nueva == "ClaveNueva2026"

    @pytest.mark.parametrize(
        "cambio",
        [
            {"password_nueva": "Clave1"},
            {"password_nueva": "12345678"},
            {"password_actual": ""},
            {"password_extra": "no-permitido"},
        ],
    )
    def test_cambio_rechaza_datos_invalidos(self, cambio):
        datos = {
            "password_actual": "ClaveActual123",
            "password_nueva": "ClaveNueva2026",
            "password_confirmacion": "ClaveNueva2026",
        }
        datos.update(cambio)

        with pytest.raises(ValidationError):
            CambioPasswordRequest(**datos)

    def test_restablecimiento_admin_sin_password_genera_una(self):
        assert RestablecerPasswordAdminRequest().password_temporal is None
        assert (
            RestablecerPasswordAdminRequest(password_temporal="   ").password_temporal
            is None
        )

    def test_restablecimiento_admin_valida_la_password_opcional(self):
        datos = RestablecerPasswordAdminRequest(password_temporal=" Temporal2026 ")
        assert datos.password_temporal == "Temporal2026"

        with pytest.raises(ValidationError):
            RestablecerPasswordAdminRequest(password_temporal="Clave1")

    def test_restablecimiento_admin_rechaza_campos_extra(self):
        with pytest.raises(ValidationError):
            RestablecerPasswordAdminRequest(password_temporal="Temporal2026", rol="admin")


class TestEsquemasDeRecuperacion:
    def test_normaliza_correo_de_recuperacion(self):
        datos = RecuperarPasswordRequest(correo=" Ana.Perez@Ferreteria.Test ")

        assert datos.correo == "ana.perez@ferreteria.test"
    @pytest.mark.parametrize(
        "correo",
        [
            "ana..perez@ferreteria.test",
            "ana@-ferreteria.test",
            "ana@ferreteria-.test",
            "ana@ferreteria.c",
        ],
    )
    def test_rechaza_correo_malformado(self, correo):
        with pytest.raises(ValidationError):
            RecuperarPasswordRequest(correo=correo)

    def test_restablecer_password_aplica_longitud_y_fortaleza(self):
        with pytest.raises(ValidationError):
            RestablecerPasswordRequest(token="a" * 32, password="Clave1")

        datos = RestablecerPasswordRequest(
            token="a" * 32,
            password="ClaveSegura123",
        )
        assert datos.password == "ClaveSegura123"


class TestConfirmacionDeOperacionesSensibles:
    """La clave de confirmacion es opcional en el esquema y la exige la ruta.

    Estos esquemas no aplican la politica de fortaleza: la clave se compara
    contra la vigente del actor, por lo que una cuenta heredada puede tener una
    contrasena que no cumpliria las reglas de una clave nueva.
    """

    @pytest.mark.parametrize(
        "esquema, datos",
        [
            (UsuarioRegistro, datos_registro()),
            (UsuarioAdminActualizar, {**datos_perfil(), "rol": "ventas"}),
            (RolActualizar, {"rol": "ventas"}),
            (EstadoCuentaActualizar, {"activo": False}),
            (RestablecerPasswordAdminRequest, {}),
            (RolCrear, {"nombre": "equipo", "permisos": []}),
        ],
    )
    def test_los_esquemas_aceptan_la_confirmacion_opcional(self, esquema, datos):
        assert esquema(**datos).password_confirmacion is None
        assert (
            esquema(**datos, password_confirmacion="ClaveActual123").password_confirmacion
            == "ClaveActual123"
        )

    def test_los_esquemas_rechazan_campos_extra(self):
        with pytest.raises(ValidationError):
            UsuarioRegistro(**datos_registro(password_confirmacion="x", rol_admin=True))

    def test_confirmacion_password_request_es_un_cuerpo_minimo(self):
        assert ConfirmacionPasswordRequest().password_confirmacion is None
        assert (
            ConfirmacionPasswordRequest(password_confirmacion="ClaveActual123")
            .password_confirmacion
            == "ClaveActual123"
        )
        with pytest.raises(ValidationError):
            ConfirmacionPasswordRequest(password_confirmacion="x", activo=False)

    def test_rol_eliminar_request_solo_admite_la_confirmacion(self):
        assert RolEliminarRequest().password_confirmacion is None
        assert (
            RolEliminarRequest(password_confirmacion="ClaveActual123")
            .password_confirmacion
            == "ClaveActual123"
        )
        with pytest.raises(ValidationError):
            RolEliminarRequest(nombre="equipo")

    def test_la_confirmacion_respeta_la_longitud_maxima(self):
        from app.core.security import LONGITUD_MAXIMA

        with pytest.raises(ValidationError):
            RolEliminarRequest(password_confirmacion="x" * (LONGITUD_MAXIMA + 1))
