"""Endpoints de autenticacion (RF-01).

Rutas:

* ``POST /api/v1/auth/login``      -> entrega un JWT (con o sin expiracion).
* ``POST /api/v1/auth/register``   -> alta de cuentas (administrador).
* ``GET  /api/v1/auth/me``         -> datos de la cuenta autenticada.
* ``POST /api/v1/auth/logout``     -> revoca todas las sesiones de la cuenta.
* ``GET  /api/v1/auth/roles``      -> catalogo de roles (administrador).
* ``POST /api/v1/auth/recuperar``  -> enlace de recuperacion por correo (Adenda 1).
* ``POST /api/v1/auth/restablecer``-> nueva contrasena con el token del correo.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Request,
    Response,
    UploadFile,
    status,
)
from psycopg2 import Error as ErrorPostgres
from psycopg2.errors import UniqueViolation
from starlette.responses import Response as StarletteResponse

from app.api.deps import puede_registrar, requiere_admin, requiere_permiso, usuario_actual
from app.core import sesion
from app.core.jwt import crear_token
from app.core.logging import ip_de_peticion, registrar_evento
from app.core.security import (
    gastar_tiempo_como_si_existiera,
    generar_password_temporal,
    hash_password,
    necesita_rehash,
    verify_password,
)
from app.models import usuario as usuario_model
from app.db.session import BaseDeDatosNoDisponible, consultar_uno
from app.schemas.usuario_schema import (
    CambioPasswordRequest,
    ConfirmacionPasswordRequest,
    EstadoCuentaActualizar,
    LoginRequest,
    MensajeRespuesta,
    PasswordTemporalRespuesta,
    PerfilActualizar,
    PermisoSalida,
    RecuperarPasswordRequest,
    RestablecerPasswordAdminRequest,
    RestablecerPasswordRequest,
    RolActualizar,
    RolCrear,
    RolConfiguracionActualizar,
    RolEliminarRequest,
    RolSalida,
    TokenRespuesta,
    UsuarioAdminActualizar,
    UsuarioRegistro,
    UsuarioSalida,
)
from app.services import (
    alertas_service,
    etl_service,
    login_service,
    perfil_service,
    recuperacion_service,
)

logger = logging.getLogger("ferreteria.auth")

router = APIRouter(prefix="/auth", tags=["Autenticacion"])

# Mensaje unico para no revelar si el usuario existe (evita enumeracion).
MENSAJE_CREDENCIALES = "Usuario o contrasena incorrectos"

MENSAJE_CONFIRMACION_AUSENTE = "Confirme la operación con su contraseña actual"
MENSAJE_CONFIRMACION_INVALIDA = "La contraseña de confirmación no es correcta"


def _resumen_cuenta(cuenta: dict[str, Any] | None) -> dict[str, Any] | None:
    """Instantanea publica de una cuenta para la auditoria (sin secretos)."""
    if cuenta is None:
        return None
    return {
        "id": cuenta.get("id"),
        "usuario": cuenta.get("usuario"),
        "correo": cuenta.get("correo"),
        "cedula": cuenta.get("cedula"),
        "rol": cuenta.get("rol"),
        "activo": cuenta.get("activo"),
    }


def _resumen_rol(rol: dict[str, Any] | None) -> dict[str, Any] | None:
    """Instantanea de un rol y sus capacidades, sin datos de cuentas."""
    if rol is None:
        return None
    return {
        "id_rol": rol.get("id_rol"),
        "nombre": rol.get("nombre"),
        "descripcion": rol.get("descripcion"),
        "protegido": rol.get("protegido"),
        "permisos": list(rol.get("permisos") or []),
    }


def _cuenta_objetivo(id_usuario: int) -> dict[str, Any]:
    cuenta = usuario_model.buscar_por_id(id_usuario)
    if cuenta is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    return cuenta


def _rol_objetivo(nombre_rol: str) -> None:
    if usuario_model.id_de_rol(nombre_rol) is None:
        raise HTTPException(status_code=400, detail="El rol indicado no existe")


def _confirmar_identidad(
    request: Request,
    actor: dict[str, Any] | None,
    password_confirmacion: str | None,
    *,
    obligatorio: bool,
    accion: str,
    objetivo: Any = None,
) -> None:
    """Exige la clave actual del actor para una operación sensible.

    Se responde 403 (no 401) para que la interfaz no confunda un fallo de
    confirmación con una sesión expirada. La clave nunca se registra.
    """
    if not obligatorio:
        return
    if actor is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=MENSAJE_CONFIRMACION_AUSENTE,
        )

    if password_confirmacion is None or password_confirmacion == "":
        registrar_evento(
            request,
            f"confirmacion rechazada: clave ausente ({accion})",
            id_usuario=actor["id"],
            detalle={
                "motivo": "password_confirmacion_ausente",
                "accion": accion,
                "objetivo": objetivo,
            },
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=MENSAJE_CONFIRMACION_AUSENTE,
        )

    hash_actual = usuario_model.buscar_hash_password(actor["id"])
    if not hash_actual or not verify_password(password_confirmacion, hash_actual):
        registrar_evento(
            request,
            f"confirmacion rechazada: clave incorrecta ({accion})",
            id_usuario=actor["id"],
            detalle={
                "motivo": "password_confirmacion_invalida",
                "accion": accion,
                "objetivo": objetivo,
            },
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=MENSAJE_CONFIRMACION_INVALIDA,
        )


def _exigir_capacidades_asignables(
    request: Request, actor: dict[str, Any], rol: str
) -> None:
    """Impide que un gestor delegue capacidades que él mismo no tiene."""
    if actor["rol"] == "admin":
        return

    faltantes = sorted(
        set(usuario_model.permisos_de_rol(rol)) - set(actor.get("permisos", []))
    )
    if faltantes:
        registrar_evento(
            request,
            f"asignacion de rol rechazada: capacidades no delegables ({rol})",
            id_usuario=actor["id"],
            detalle={
                "motivo": "capacidades_no_delegables",
                "rol": rol,
                "faltantes": faltantes,
            },
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No puede asignar un rol con capacidades que usted no tiene",
        )


@router.post(
    "/login",
    response_model=TokenRespuesta,
    summary="Iniciar sesion",
    responses={
        401: {"description": "Credenciales invalidas"},
        403: {"description": "Cuenta inactiva"},
        429: {"description": "Demasiados intentos fallidos"},
    },
)
def login(datos: LoginRequest, request: Request, respuesta: Response) -> TokenRespuesta:
    """Valida las credenciales y emite un token de acceso."""
    ip = ip_de_peticion(request)

    # Freno a la fuerza bruta: se controla la cuenta y la IP de origen. Los
    # bloqueos progresivos se limpian en cuanto el acceso es correcto.
    resultado_limite = login_service.evaluar_intento(datos.identificador, ip)
    if not resultado_limite.permitido:
        registrar_evento(
            request,
            f"login bloqueado: demasiados intentos ({datos.identificador[:80]})",
        )
        if resultado_limite.bloqueo_nuevo:
            alertas_service.notificar(
                "bloqueo de login por intentos fallidos",
                objetivo=datos.identificador[:80],
                ip=ip,
            )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=(
                "Demasiados intentos fallidos. Espere unos minutos e intente "
                "de nuevo"
            ),
            headers={
                "Retry-After": str(
                    login_service.segundos_de_espera(datos.identificador, ip)
                )
            },
        )

    usuario = usuario_model.buscar_por_identificador(datos.identificador)

    if usuario is None:
        # Se verifica igual contra un hash ficticio para que la respuesta
        # tarde lo mismo que con una cuenta real.
        gastar_tiempo_como_si_existiera(datos.password)
        registrar_evento(
            request,
            f"login fallido: identificador inexistente ({datos.identificador[:80]})",
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=MENSAJE_CREDENCIALES,
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not usuario["activo"]:
        registrar_evento(
            request,
            f"login rechazado: cuenta inactiva ({usuario['usuario']})",
            id_usuario=usuario["id"],
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="La cuenta esta inactiva; contacte al administrador",
        )

    if not verify_password(datos.password, usuario["password"]):
        registrar_evento(
            request,
            f"login fallido: contrasena incorrecta ({usuario['usuario']})",
            id_usuario=usuario["id"],
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=MENSAJE_CREDENCIALES,
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Si el hash se genero con parametros antiguos, se actualiza sin que el
    # usuario lo note (migracion transparente del costo de hashing).
    if necesita_rehash(usuario["password"]):
        try:
            usuario_model.actualizar_password(usuario["id"], hash_password(datos.password))
        except ErrorPostgres as exc:
            logger.warning("No se pudo actualizar el hash de %s: %s", usuario["usuario"], exc)

    login_service.registrar_exito(datos.identificador, ip)

    token = crear_token(
        id_usuario=usuario["id"],
        usuario=usuario["usuario"],
        rol=usuario["rol"],
        token_version=int(usuario.get("token_version") or 0),
    )

    registrar_evento(request, f"login exitoso ({usuario['usuario']})", id_usuario=usuario["id"])

    # Adenda 1: la interfaz web usa la cookie; el cuerpo con el token se
    # mantiene intacto para los clientes de API.
    sesion.publicar_cookies_sesion(respuesta, token.token, token.segundos_restantes)

    return TokenRespuesta(
        access_token=token.token,
        expira_en=token.segundos_restantes,
        expira_en_utc=token.expira_en,
        usuario=UsuarioSalida(**usuario),
    )


@router.post(
    "/register",
    response_model=UsuarioSalida,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar usuario",
    responses={
        403: {"description": "Requiere rol administrador"},
        409: {"description": "Usuario, correo o cedula ya registrados"},
    },
)
def register(
    datos: UsuarioRegistro,
    request: Request,
    autorizador: dict[str, Any] | None = Depends(puede_registrar),
) -> UsuarioSalida:
    """Da de alta una cuenta nueva."""
    es_primera_cuenta = autorizador is None

    if es_primera_cuenta and datos.rol != "admin":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La primera cuenta del sistema debe tener rol administrador",
        )
    if autorizador and autorizador["rol"] != "admin" and datos.rol == "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo un administrador puede asignar el rol admin",
        )

    _rol_objetivo(datos.rol)
    if autorizador and autorizador["rol"] != "admin":
        _exigir_capacidades_asignables(request, autorizador, datos.rol)

    # Dar de alta otra cuenta administradora es una operación sensible: exige
    # la clave actual de quien la autoriza. La primera cuenta del sistema se
    # crea sin sesión y, por tanto, sin confirmación posible.
    _confirmar_identidad(
        request,
        autorizador,
        datos.password_confirmacion,
        obligatorio=bool(autorizador and datos.rol == "admin"),
        accion="alta de administrador",
        objetivo=datos.usuario,
    )

    duplicados = usuario_model.conflictos(datos.usuario, datos.correo, datos.cedula)
    if duplicados:
        registrar_evento(
            request,
            f"alta rechazada: datos duplicados en {', '.join(duplicados)}",
            id_usuario=autorizador["id"] if autorizador else None,
        )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Ya existe una cuenta con ese {', '.join(duplicados)}",
        )

    id_rol = usuario_model.id_de_rol(datos.rol)
    if id_rol is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El rol indicado no existe",
        )

    try:
        creado = usuario_model.crear(
            id_rol=id_rol,
            cedula=datos.cedula,
            nombre=datos.nombre,
            apellido=datos.apellido,
            usuario=datos.usuario,
            password_hash=hash_password(datos.password),
            correo=datos.correo,
        )
    except UniqueViolation as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Usuario, correo o cedula ya registrados",
        ) from exc

    registrar_evento(
        request,
        f"alta de usuario ({datos.usuario}) con rol {datos.rol}",
        id_usuario=autorizador["id"] if autorizador else creado["id"],
        detalle={
            "operacion": "alta_cuenta",
            "rol": datos.rol,
            "cuenta": _resumen_cuenta(creado),
        },
    )
    if datos.rol == "admin":
        alertas_service.notificar(
            "alta de una cuenta administradora",
            actor=autorizador,
            objetivo=creado,
            ip=ip_de_peticion(request),
        )

    return UsuarioSalida(**creado)


@router.get(
    "/me",
    response_model=UsuarioSalida,
    summary="Datos de la cuenta autenticada",
)
def me(usuario: dict[str, Any] = Depends(usuario_actual)) -> UsuarioSalida:
    return UsuarioSalida(**usuario)


@router.patch(
    "/me/password",
    response_model=MensajeRespuesta,
    summary="Cambiar la contrasena de la cuenta autenticada",
    responses={
        400: {"description": "Clave actual incorrecta, confirmacion distinta o clave repetida"},
    },
)
def cambiar_password(
    datos: CambioPasswordRequest,
    request: Request,
    respuesta: Response,
    usuario: dict[str, Any] = Depends(usuario_actual),
) -> MensajeRespuesta:
    """Cambio voluntario: exige la clave actual y limpia el cambio obligatorio."""
    if datos.password_nueva != datos.password_confirmacion:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La confirmacion no coincide con la contrasena nueva",
        )

    hash_actual = usuario_model.buscar_hash_password(usuario["id"])
    if not hash_actual or not verify_password(datos.password_actual, hash_actual):
        registrar_evento(
            request,
            f"cambio de contrasena rechazado: clave actual incorrecta ({usuario['usuario']})",
            id_usuario=usuario["id"],
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La contrasena actual no es correcta",
        )

    if verify_password(datos.password_nueva, hash_actual):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La contrasena nueva debe ser distinta de la actual",
        )

    usuario_model.actualizar_password(
        usuario["id"],
        hash_password(datos.password_nueva),
        debe_cambiar_clave=False,
        revocar_sesiones=True,
    )
    registrar_evento(
        request,
        f"contrasena actualizada por el usuario ({usuario['usuario']})",
        id_usuario=usuario["id"],
    )
    alertas_service.notificar(
        "cambio de contrasena de una cuenta",
        actor=usuario,
        ip=ip_de_peticion(request),
    )

    # La clave nueva revoca los tokens anteriores. Se entrega uno nuevo al
    # cliente actual para no expulsarlo de la sesion que acaba de usar.
    actualizado = usuario_model.buscar_por_id(usuario["id"]) or usuario
    token = crear_token(
        id_usuario=actualizado["id"],
        usuario=actualizado["usuario"],
        rol=actualizado["rol"],
        token_version=int(actualizado.get("token_version") or 0),
    )
    sesion.publicar_cookies_sesion(respuesta, token.token, token.segundos_restantes)

    return MensajeRespuesta(
        mensaje="Contrasena actualizada correctamente",
        access_token=token.token,
        expira_en=token.segundos_restantes,
        expira_en_utc=token.expira_en,
        usuario=UsuarioSalida(**actualizado),
    )


@router.get(
    "/usuarios",
    response_model=list[UsuarioSalida],
    summary="Listar usuarios (administrador)",
)
def listar_usuarios(
    usuario: dict[str, Any] = Depends(requiere_permiso("usuarios:gestionar")),
) -> list[UsuarioSalida]:
    return [UsuarioSalida(**fila) for fila in usuario_model.listar_usuarios()]


@router.put(
    "/usuarios/{id_usuario}",
    response_model=UsuarioSalida,
    summary="Actualizar datos y rol de una cuenta (administrador)",
    responses={
        403: {"description": "Requiere rol administrador"},
        409: {"description": "Datos duplicados o ultimo administrador activo"},
    },
)
def actualizar_usuario_admin(
    id_usuario: int,
    datos: UsuarioAdminActualizar,
    request: Request,
    administrador: dict[str, Any] = Depends(requiere_permiso("usuarios:gestionar")),
) -> UsuarioSalida:
    objetivo = _cuenta_objetivo(id_usuario)
    actor_es_admin = administrador["rol"] == "admin"

    if not actor_es_admin and objetivo["rol"] == "admin":
        registrar_evento(
            request,
            f"edicion rechazada: cuenta admin protegida ({id_usuario})",
            id_usuario=administrador["id"],
            detalle={
                "motivo": "admin_protegido",
                "objetivo": _resumen_cuenta(objetivo),
            },
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo un administrador puede modificar una cuenta admin",
        )
    if not actor_es_admin and datos.rol == "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo un administrador puede asignar el rol admin",
        )

    _rol_objetivo(datos.rol)
    if not actor_es_admin:
        _exigir_capacidades_asignables(request, administrador, datos.rol)

    if id_usuario == administrador["id"] and datos.rol != objetivo["rol"]:
        registrar_evento(
            request,
            f"cambio de rol propio rechazado ({id_usuario})",
            id_usuario=administrador["id"],
            detalle={
                "motivo": "auto_protegido",
                "rol_actual": objetivo["rol"],
                "rol_solicitado": datos.rol,
            },
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No puede cambiar su propio rol",
        )

    duplicados = usuario_model.conflictos(
        datos.usuario,
        datos.correo,
        datos.cedula,
        id_excluir=id_usuario,
    )
    if duplicados:
        raise HTTPException(
            status_code=409,
            detail=f"Ya existe otra cuenta con ese {', '.join(duplicados)}",
        )

    _confirmar_identidad(
        request,
        administrador,
        datos.password_confirmacion,
        obligatorio=objetivo["rol"] == "admin" or datos.rol == "admin",
        accion=f"editar cuenta {id_usuario}",
        objetivo=id_usuario,
    )

    try:
        resultado = usuario_model.actualizar_usuario_admin(
            id_usuario,
            cedula=datos.cedula,
            nombre=datos.nombre,
            apellido=datos.apellido,
            usuario=datos.usuario,
            correo=datos.correo,
            rol=datos.rol,
            id_actor=administrador["id"],
            actor_admin=actor_es_admin,
        )
    except UniqueViolation as exc:
        raise HTTPException(
            status_code=409,
            detail="Usuario, correo o cedula ya registrados",
        ) from exc

    if resultado == "no_encontrado":
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    if resultado == "rol_invalido":
        raise HTTPException(status_code=400, detail="El rol indicado no existe")
    if resultado == "admin_protegido":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo un administrador puede modificar una cuenta admin",
        )
    if resultado == "auto_protegido":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No puede cambiar su propio rol",
        )
    if resultado == "ultimo_admin":
        raise HTTPException(
            status_code=409,
            detail="No se puede retirar el rol al ultimo administrador activo",
        )

    actualizado = usuario_model.buscar_por_id(id_usuario)
    if actualizado is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    registrar_evento(
        request,
        f"datos y rol de usuario {id_usuario} actualizados por administrador",
        id_usuario=administrador["id"],
        detalle={
            "operacion": "editar_cuenta",
            "antes": _resumen_cuenta(objetivo),
            "despues": _resumen_cuenta(actualizado),
        },
    )

    cambio_rol = (objetivo.get("rol") or "").lower() != (actualizado.get("rol") or "").lower()
    cambio_correo = (
        (objetivo.get("correo") or "").strip().lower()
        != (actualizado.get("correo") or "").strip().lower()
    )

    if cambio_rol or cambio_correo:
        motivo = (
            "cambio de rol de una cuenta"
            if cambio_rol
            else "cambio de correo de una cuenta"
        )
        alertas_service.notificar(
            motivo,
            actor=administrador,
            objetivo=actualizado,
            ip=ip_de_peticion(request),
        )
        # El rol se relee en cada peticion, pero revocar las sesiones obliga a
        # la persona afectada a entrar de nuevo con las condiciones nuevas.
        if id_usuario != administrador["id"]:
            usuario_model.incrementar_token_version(id_usuario)

    return UsuarioSalida(**actualizado)


@router.post(
    "/usuarios/{id_usuario}/restablecer-password",
    response_model=PasswordTemporalRespuesta,
    summary="Restablecer la contrasena de una cuenta con una clave temporal",
    responses={
        403: {"description": "Sin permiso o intento de restablecer una cuenta admin"},
        404: {"description": "Usuario no encontrado"},
    },
)
def restablecer_password_admin(
    id_usuario: int,
    request: Request,
    datos: RestablecerPasswordAdminRequest | None = None,
    administrador: dict[str, Any] = Depends(requiere_permiso("usuarios:gestionar")),
) -> PasswordTemporalRespuesta:
    """Genera una clave temporal y obliga a cambiarla en el proximo acceso.

    Un usuario con la capacidad ``usuarios:gestionar`` que no sea administrador
    no puede restablecer la clave de una cuenta con rol ``admin``: de lo
    contrario podria tomar control de la administracion del sistema.
    """
    objetivo = _cuenta_objetivo(id_usuario)
    actor_es_admin = administrador["rol"] == "admin"

    if objetivo["rol"] == "admin":
        if not actor_es_admin:
            registrar_evento(
                request,
                f"restablecimiento de contrasena rechazado para cuenta admin {id_usuario}",
                id_usuario=administrador["id"],
                detalle={
                    "motivo": "admin_protegido",
                    "objetivo": _resumen_cuenta(objetivo),
                },
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Solo un administrador puede restablecer la contrasena de una cuenta admin",
            )
        _confirmar_identidad(
            request,
            administrador,
            datos.password_confirmacion if datos else None,
            obligatorio=True,
            accion=f"restablecer contrasena de admin {id_usuario}",
            objetivo=id_usuario,
        )

    password_temporal = (
        datos.password_temporal if datos and datos.password_temporal else None
    )
    if password_temporal is None:
        password_temporal = generar_password_temporal()

    resultado = usuario_model.restablecer_password_admin(
        id_usuario,
        hash_password(password_temporal),
        permitir_admin=administrador["rol"] == "admin",
    )

    if resultado == "no_encontrado":
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    if resultado == "admin_protegido":
        registrar_evento(
            request,
            f"restablecimiento de contrasena rechazado para cuenta admin {id_usuario}",
            id_usuario=administrador["id"],
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo un administrador puede restablecer la contrasena de una cuenta admin",
        )

    actualizado = usuario_model.buscar_por_id(id_usuario)
    if actualizado is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")

    registrar_evento(
        request,
        f"contrasena temporal asignada al usuario {id_usuario} por administrador",
        id_usuario=administrador["id"],
        detalle={
            "operacion": "restablecer_password",
            "objetivo": _resumen_cuenta(objetivo),
            "debe_cambiar_clave": True,
        },
    )
    alertas_service.notificar(
        "restablecimiento de contrasena por un administrador",
        actor=administrador,
        objetivo=actualizado,
        ip=ip_de_peticion(request),
    )

    return PasswordTemporalRespuesta(
        mensaje=(
            "Contrasena temporal generada. Entreguela por un canal seguro: "
            "no se volvera a mostrar."
        ),
        password_temporal=password_temporal,
        usuario=UsuarioSalida(**actualizado),
    )


async def _normalizar_archivo_imagen(archivo: UploadFile) -> bytes:
    try:
        contenido = await archivo.read(perfil_service.MAX_IMAGEN_PERFIL_BYTES + 1)
    finally:
        await archivo.close()

    if len(contenido) > perfil_service.MAX_IMAGEN_PERFIL_BYTES:
        raise HTTPException(status_code=413, detail="La imagen supera el limite de 2 MB")

    try:
        return perfil_service.normalizar_imagen_perfil(contenido)
    except perfil_service.ImagenPerfilInvalida as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _autorizar_imagen_cuenta(
    request: Request,
    id_usuario: int,
    administrador: dict[str, Any],
    password_confirmacion: str | None,
) -> dict[str, Any]:
    """Valida el objetivo y, si es admin, exige actor admin y confirmación."""
    objetivo = _cuenta_objetivo(id_usuario)
    if objetivo["rol"] == "admin":
        if administrador["rol"] != "admin":
            registrar_evento(
                request,
                f"cambio de imagen rechazado: cuenta admin protegida ({id_usuario})",
                id_usuario=administrador["id"],
                detalle={
                    "motivo": "admin_protegido",
                    "objetivo": _resumen_cuenta(objetivo),
                },
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Solo un administrador puede modificar la imagen de una cuenta admin",
            )
        _confirmar_identidad(
            request,
            administrador,
            password_confirmacion,
            obligatorio=True,
            accion=f"imagen de admin {id_usuario}",
            objetivo=id_usuario,
        )
    return objetivo


def _respuesta_imagen_usuario(
    id_usuario: int, detalle_si_no_existe: str = "El usuario no tiene una imagen"
) -> StarletteResponse:
    imagen = usuario_model.obtener_imagen(id_usuario)
    if imagen is None:
        raise HTTPException(status_code=404, detail=detalle_si_no_existe)
    return StarletteResponse(
        content=imagen,
        media_type="image/webp",
        headers={"Cache-Control": "private, no-store"},
    )


@router.get(
    "/usuarios/{id_usuario}/imagen",
    summary="Obtener la imagen de una cuenta (administrador)",
)
def obtener_imagen_usuario_admin(
    id_usuario: int,
    administrador: dict[str, Any] = Depends(requiere_permiso("usuarios:gestionar")),
) -> StarletteResponse:
    return _respuesta_imagen_usuario(id_usuario)


@router.post(
    "/usuarios/{id_usuario}/imagen",
    response_model=MensajeRespuesta,
    summary="Actualizar la imagen de una cuenta (administrador)",
)
async def actualizar_imagen_usuario_admin(
    id_usuario: int,
    request: Request,
    archivo: UploadFile = File(...),
    password_confirmacion: str | None = Form(default=None),
    administrador: dict[str, Any] = Depends(requiere_permiso("usuarios:gestionar")),
) -> MensajeRespuesta:
    objetivo = _autorizar_imagen_cuenta(
        request, id_usuario, administrador, password_confirmacion
    )
    imagen = await _normalizar_archivo_imagen(archivo)
    if not usuario_model.guardar_imagen(id_usuario, imagen):
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    registrar_evento(
        request,
        f"imagen de usuario {id_usuario} actualizada por administrador",
        id_usuario=administrador["id"],
        detalle={"operacion": "actualizar_imagen", "objetivo": _resumen_cuenta(objetivo)},
    )
    return MensajeRespuesta(mensaje="Imagen de usuario actualizada")


@router.delete(
    "/usuarios/{id_usuario}/imagen",
    response_model=MensajeRespuesta,
    summary="Eliminar la imagen de una cuenta (administrador)",
)
def eliminar_imagen_usuario_admin(
    id_usuario: int,
    request: Request,
    datos: ConfirmacionPasswordRequest | None = None,
    administrador: dict[str, Any] = Depends(requiere_permiso("usuarios:gestionar")),
) -> MensajeRespuesta:
    objetivo = _autorizar_imagen_cuenta(
        request,
        id_usuario,
        administrador,
        datos.password_confirmacion if datos else None,
    )
    if not usuario_model.eliminar_imagen(id_usuario):
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    registrar_evento(
        request,
        f"imagen de usuario {id_usuario} eliminada por administrador",
        id_usuario=administrador["id"],
        detalle={"operacion": "eliminar_imagen", "objetivo": _resumen_cuenta(objetivo)},
    )
    return MensajeRespuesta(mensaje="Imagen de usuario eliminada")


@router.delete(
    "/usuarios/{id_usuario}",
    response_model=MensajeRespuesta,
    status_code=status.HTTP_405_METHOD_NOT_ALLOWED,
    summary="No se permiten eliminaciones fisicas de cuentas",
    responses={403: {"description": "Requiere rol administrador"}},
)
def eliminar_usuario_no_permitido(
    id_usuario: int,
    request: Request,
    administrador: dict[str, Any] = Depends(requiere_permiso("usuarios:gestionar")),
) -> MensajeRespuesta:
    """Mantiene la regla de negocio: las cuentas se desactivan, no se borran."""
    registrar_evento(
        request,
        f"se intento eliminar la cuenta {id_usuario} mediante DELETE",
        id_usuario=administrador["id"],
    )
    raise HTTPException(
        status_code=status.HTTP_405_METHOD_NOT_ALLOWED,
        detail="Las cuentas no se eliminan fisicamente; desactivalas en su lugar",
    )


@router.patch(
    "/usuarios/{id_usuario}/rol",
    response_model=UsuarioSalida,
    summary="Cambiar el rol de una cuenta",
    responses={403: {"description": "Requiere rol administrador"}, 409: {"description": "Ultimo administrador activo"}},
)
def cambiar_rol(
    id_usuario: int,
    datos: RolActualizar,
    request: Request,
    administrador: dict[str, Any] = Depends(requiere_permiso("usuarios:gestionar")),
) -> UsuarioSalida:
    objetivo = _cuenta_objetivo(id_usuario)
    actor_es_admin = administrador["rol"] == "admin"

    if not actor_es_admin and objetivo["rol"] == "admin":
        registrar_evento(
            request,
            f"cambio de rol rechazado: cuenta admin protegida ({id_usuario})",
            id_usuario=administrador["id"],
            detalle={"motivo": "admin_protegido", "objetivo": _resumen_cuenta(objetivo)},
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo un administrador puede cambiar el rol de una cuenta admin",
        )
    if not actor_es_admin and datos.rol == "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo un administrador puede asignar el rol admin",
        )

    _rol_objetivo(datos.rol)
    if not actor_es_admin:
        _exigir_capacidades_asignables(request, administrador, datos.rol)

    if id_usuario == administrador["id"] and datos.rol != objetivo["rol"]:
        registrar_evento(
            request,
            f"cambio de rol propio rechazado ({id_usuario})",
            id_usuario=administrador["id"],
            detalle={
                "motivo": "auto_protegido",
                "rol_actual": objetivo["rol"],
                "rol_solicitado": datos.rol,
            },
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No puede cambiar su propio rol",
        )

    _confirmar_identidad(
        request,
        administrador,
        datos.password_confirmacion,
        obligatorio=objetivo["rol"] == "admin" or datos.rol == "admin",
        accion=f"cambiar rol de {id_usuario}",
        objetivo=id_usuario,
    )

    resultado = usuario_model.actualizar_rol_admin(
        id_usuario,
        datos.rol,
        id_actor=administrador["id"],
        actor_admin=actor_es_admin,
    )
    if resultado == "no_encontrado":
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    if resultado == "rol_invalido":
        raise HTTPException(status_code=400, detail="El rol indicado no existe")
    if resultado == "admin_protegido":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo un administrador puede cambiar el rol de una cuenta admin",
        )
    if resultado == "auto_protegido":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No puede cambiar su propio rol",
        )
    if resultado == "ultimo_admin":
        raise HTTPException(
            status_code=409,
            detail="No se puede retirar el rol al ultimo administrador activo",
        )

    actualizado = usuario_model.buscar_por_id(id_usuario)
    if actualizado is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    registrar_evento(
        request,
        f"rol de usuario {id_usuario} actualizado a {datos.rol}",
        id_usuario=administrador["id"],
        detalle={
            "operacion": "cambiar_rol",
            "antes": _resumen_cuenta(objetivo),
            "despues": _resumen_cuenta(actualizado),
        },
    )
    alertas_service.notificar(
        "cambio de rol de una cuenta",
        actor=administrador,
        objetivo=actualizado,
        ip=ip_de_peticion(request),
    )
    if id_usuario != administrador["id"]:
        usuario_model.incrementar_token_version(id_usuario)
    return UsuarioSalida(**actualizado)


@router.patch(
    "/usuarios/{id_usuario}/estado",
    response_model=UsuarioSalida,
    summary="Activar o desactivar una cuenta",
    responses={403: {"description": "Requiere rol administrador"}, 409: {"description": "Ultimo administrador activo"}},
)
def cambiar_estado_usuario(
    id_usuario: int,
    datos: EstadoCuentaActualizar,
    request: Request,
    administrador: dict[str, Any] = Depends(requiere_permiso("usuarios:gestionar")),
) -> UsuarioSalida:
    objetivo = _cuenta_objetivo(id_usuario)
    actor_es_admin = administrador["rol"] == "admin"

    if not actor_es_admin and objetivo["rol"] == "admin":
        registrar_evento(
            request,
            f"cambio de estado rechazado: cuenta admin protegida ({id_usuario})",
            id_usuario=administrador["id"],
            detalle={"motivo": "admin_protegido", "objetivo": _resumen_cuenta(objetivo)},
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo un administrador puede cambiar el estado de una cuenta admin",
        )
    if id_usuario == administrador["id"] and not datos.activo:
        registrar_evento(
            request,
            f"desactivacion propia rechazada ({id_usuario})",
            id_usuario=administrador["id"],
            detalle={"motivo": "auto_protegido", "objetivo": _resumen_cuenta(objetivo)},
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No puede desactivar su propia cuenta",
        )

    _confirmar_identidad(
        request,
        administrador,
        datos.password_confirmacion,
        obligatorio=objetivo["rol"] == "admin" and not datos.activo,
        accion=f"desactivar cuenta {id_usuario}",
        objetivo=id_usuario,
    )

    resultado = usuario_model.actualizar_estado_admin(
        id_usuario,
        datos.activo,
        id_actor=administrador["id"],
        actor_admin=actor_es_admin,
    )
    if resultado == "no_encontrado":
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    if resultado == "admin_protegido":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo un administrador puede cambiar el estado de una cuenta admin",
        )
    if resultado == "auto_protegido":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No puede desactivar su propia cuenta",
        )
    if resultado == "ultimo_admin":
        raise HTTPException(
            status_code=409,
            detail="No se puede desactivar al ultimo administrador activo",
        )

    actualizado = usuario_model.buscar_por_id(id_usuario)
    if actualizado is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    registrar_evento(
        request,
        f"usuario {id_usuario} {'activado' if datos.activo else 'desactivado'}",
        id_usuario=administrador["id"],
        detalle={
            "operacion": "cambiar_estado",
            "antes": _resumen_cuenta(objetivo),
            "despues": _resumen_cuenta(actualizado),
        },
    )
    if not datos.activo:
        alertas_service.notificar(
            "desactivacion de una cuenta",
            actor=administrador,
            objetivo=actualizado,
            ip=ip_de_peticion(request),
        )
        # Al reactivar la cuenta no deben resucitar los tokens anteriores.
        if id_usuario != administrador["id"]:
            usuario_model.incrementar_token_version(id_usuario)
    return UsuarioSalida(**actualizado)


@router.put(
    "/me",
    response_model=UsuarioSalida,
    summary="Actualizar el perfil de la cuenta autenticada",
    responses={409: {"description": "Usuario, correo o cedula ya registrados"}},
)
def actualizar_perfil(
    datos: PerfilActualizar,
    request: Request,
    respuesta: Response,
    usuario: dict[str, Any] = Depends(usuario_actual),
) -> UsuarioSalida:
    cambio_correo = (
        datos.correo.strip().lower() != (usuario.get("correo") or "").strip().lower()
    )

    # Cambiar el correo permite redirigir la recuperacion de la cuenta. Se
    # exige la clave actual aunque la sesion ya este autenticada.
    _confirmar_identidad(
        request,
        usuario,
        datos.password_confirmacion,
        obligatorio=cambio_correo,
        accion="cambio de correo propio",
        objetivo=datos.correo,
    )

    duplicados = usuario_model.conflictos(
        datos.usuario,
        datos.correo,
        datos.cedula,
        id_excluir=usuario["id"],
    )
    if duplicados:
        raise HTTPException(
            status_code=409,
            detail=f"Ya existe otra cuenta con ese {', '.join(duplicados)}",
        )

    try:
        actualizado = usuario_model.actualizar_perfil(
            usuario["id"],
            cedula=datos.cedula,
            nombre=datos.nombre,
            apellido=datos.apellido,
            usuario=datos.usuario,
            correo=datos.correo,
        )
    except UniqueViolation as exc:
        raise HTTPException(
            status_code=409,
            detail="Usuario, correo o cedula ya registrados",
        ) from exc

    if actualizado is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")

    registrar_evento(request, f"perfil actualizado ({usuario['id']})", id_usuario=usuario["id"])

    if cambio_correo:
        alertas_service.notificar(
            "cambio de correo de una cuenta",
            actor=usuario,
            objetivo=actualizado,
            ip=ip_de_peticion(request),
        )
        # Un correo nuevo cambia el destino de la recuperacion: se revocan las
        # sesiones anteriores y se entrega una nueva al navegador actual.
        version = usuario_model.incrementar_token_version(usuario["id"])
        actualizado = usuario_model.buscar_por_id(usuario["id"]) or actualizado
        token = crear_token(
            id_usuario=actualizado["id"],
            usuario=actualizado["usuario"],
            rol=actualizado["rol"],
            token_version=int(version if version is not None else 0),
        )
        sesion.publicar_cookies_sesion(
            respuesta, token.token, token.segundos_restantes
        )

    return UsuarioSalida(**actualizado)


@router.get("/me/imagen", summary="Obtener la imagen de perfil")
def obtener_imagen_perfil(
    usuario: dict[str, Any] = Depends(usuario_actual),
) -> StarletteResponse:
    return _respuesta_imagen_usuario(
        usuario["id"], detalle_si_no_existe="El perfil no tiene una imagen"
    )


@router.post(
    "/me/imagen",
    response_model=MensajeRespuesta,
    summary="Actualizar la imagen de perfil",
)
async def actualizar_imagen_perfil(
    request: Request,
    archivo: UploadFile = File(...),
    usuario: dict[str, Any] = Depends(usuario_actual),
) -> MensajeRespuesta:
    imagen = await _normalizar_archivo_imagen(archivo)
    if not usuario_model.guardar_imagen(usuario["id"], imagen):
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    registrar_evento(request, f"imagen de perfil actualizada ({usuario['id']})", id_usuario=usuario["id"])
    return MensajeRespuesta(mensaje="Imagen de perfil actualizada")


@router.delete(
    "/me/imagen",
    response_model=MensajeRespuesta,
    summary="Eliminar la imagen de perfil",
)
def eliminar_imagen_perfil(
    request: Request,
    usuario: dict[str, Any] = Depends(usuario_actual),
) -> MensajeRespuesta:
    if not usuario_model.eliminar_imagen(usuario["id"]):
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    registrar_evento(request, f"imagen de perfil eliminada ({usuario['id']})", id_usuario=usuario["id"])
    return MensajeRespuesta(mensaje="Imagen de perfil eliminada")


@router.get(
    "/configuracion/admin",
    summary="Consultar estado de servicios y limites (administrador)",
)
def configuracion_admin(
    usuario: dict[str, Any] = Depends(requiere_permiso("configuracion:diagnostico")),
) -> dict[str, Any]:
    """Reporta el estado de las bases y los limites de la ingesta local.

    La busqueda usa exclusivamente PostgreSQL; no hay servicios de IA externos
    que diagnosticar.
    """
    estados: dict[str, str] = {}
    for nombre, es_rag in (("ferreteria_rag", True), ("ferreteria_usuarios", False)):
        try:
            consultar_uno("SELECT 1 AS ok", rag=es_rag)
            estados[nombre] = "operativa"
        except (BaseDeDatosNoDisponible, ErrorPostgres) as exc:
            logger.warning("Estado no disponible para %s: %s", nombre, exc)
            estados[nombre] = "no disponible"

    return {
        "bases": estados,
        "ingesta": {
            "formatos": sorted(etl_service.EXTENSIONES_PERMITIDAS),
            "max_archivo_mb": etl_service.MAX_ARCHIVO_MB,
            "max_archivos": etl_service.MAX_ARCHIVOS_INGESTA,
            "max_filas_archivo": etl_service.MAX_FILAS_ARCHIVO,
            "max_lineas_texto_archivo": etl_service.MAX_LINEAS_TEXTO_ARCHIVO,
            "max_paginas_pdf": etl_service.MAX_PAGINAS_PDF,
            "max_paginas_docx": etl_service.MAX_PAGINAS_DOCX,
        },
        "imagen_perfil_max_mb": perfil_service.MAX_IMAGEN_PERFIL_BYTES // (1024 * 1024),
    }


@router.post(
    "/logout",
    response_model=MensajeRespuesta,
    summary="Cerrar sesion en todos los dispositivos",
)
def logout(
    request: Request,
    respuesta: Response,
    usuario: dict[str, Any] = Depends(usuario_actual),
) -> MensajeRespuesta:
    """Revoca todas las sesiones de la cuenta y borra las cookies actuales."""
    usuario_model.incrementar_token_version(usuario["id"])
    sesion.borrar_cookies_sesion(respuesta)
    registrar_evento(
        request,
        f"cierre de todas las sesiones ({usuario['usuario']})",
        id_usuario=usuario["id"],
    )
    return MensajeRespuesta(mensaje="Sesion cerrada correctamente")


@router.post(
    "/logout-todos",
    response_model=MensajeRespuesta,
    summary="Cerrar todas las sesiones de la cuenta",
)
def logout_todos(
    request: Request,
    respuesta: Response,
    usuario: dict[str, Any] = Depends(usuario_actual),
) -> MensajeRespuesta:
    """Revoca todos los JWT de la cuenta, incluido el de esta peticion."""
    usuario_model.incrementar_token_version(usuario["id"])
    sesion.borrar_cookies_sesion(respuesta)
    registrar_evento(
        request,
        f"cierre de todas las sesiones ({usuario['usuario']})",
        id_usuario=usuario["id"],
    )
    alertas_service.notificar(
        "cierre de todas las sesiones de una cuenta",
        actor=usuario,
        ip=ip_de_peticion(request),
    )
    return MensajeRespuesta(mensaje="Todas las sesiones fueron cerradas")


@router.get(
    "/roles",
    response_model=list[RolSalida],
    summary="Listar roles disponibles para administracion de cuentas",
)
def roles(usuario: dict[str, Any] = Depends(requiere_permiso("usuarios:gestionar"))) -> list[RolSalida]:
    return [RolSalida(**fila) for fila in usuario_model.listar_roles()]


@router.get(
    "/roles/permisos",
    response_model=list[PermisoSalida],
    summary="Listar capacidades configurables (administrador)",
)
def capacidades(
    usuario: dict[str, Any] = Depends(requiere_admin),
) -> list[PermisoSalida]:
    return [PermisoSalida(**fila) for fila in usuario_model.listar_permisos()]


@router.post(
    "/roles",
    response_model=RolSalida,
    status_code=status.HTTP_201_CREATED,
    summary="Crear un rol (administrador)",
)
def crear_rol(
    datos: RolCrear,
    request: Request,
    administrador: dict[str, Any] = Depends(requiere_admin),
) -> RolSalida:
    _confirmar_identidad(
        request,
        administrador,
        datos.password_confirmacion,
        obligatorio=True,
        accion="crear rol",
        objetivo=datos.nombre,
    )
    try:
        id_rol = usuario_model.crear_rol(datos.nombre, datos.descripcion, datos.permisos)
    except UniqueViolation as exc:
        raise HTTPException(status_code=409, detail="Ya existe un rol con ese nombre") from exc

    creado = usuario_model.obtener_rol(id_rol)
    if creado is None:
        logger.error("No se pudo recuperar el rol recien creado: %s", id_rol)
        raise HTTPException(status_code=500, detail="No se pudo recuperar el rol creado")

    registrar_evento(
        request,
        f"rol {datos.nombre} creado con {len(datos.permisos)} capacidades",
        id_usuario=administrador["id"],
        detalle={
            "operacion": "crear_rol",
            "despues": _resumen_rol(creado),
        },
    )
    return RolSalida(**creado)


@router.put(
    "/roles/{id_rol}",
    response_model=RolSalida,
    summary="Actualizar un rol (administrador)",
)
def actualizar_rol(
    id_rol: int,
    datos: RolConfiguracionActualizar,
    request: Request,
    administrador: dict[str, Any] = Depends(requiere_admin),
) -> RolSalida:
    antes = usuario_model.obtener_rol(id_rol)
    if antes is None:
        raise HTTPException(status_code=404, detail="Rol no encontrado")

    _confirmar_identidad(
        request,
        administrador,
        datos.password_confirmacion,
        obligatorio=True,
        accion=f"actualizar rol {id_rol}",
        objetivo=id_rol,
    )

    try:
        resultado = usuario_model.actualizar_rol(
            id_rol, datos.nombre, datos.descripcion, datos.permisos
        )
    except UniqueViolation as exc:
        raise HTTPException(status_code=409, detail="Ya existe un rol con ese nombre") from exc

    if resultado == "no_encontrado":
        raise HTTPException(status_code=404, detail="Rol no encontrado")
    if resultado == "protegido":
        raise HTTPException(status_code=409, detail="El rol admin esta protegido")

    actualizado = usuario_model.obtener_rol(id_rol)
    if actualizado is None:
        logger.error("No se pudo recuperar el rol actualizado: %s", id_rol)
        raise HTTPException(status_code=500, detail="No se pudo recuperar el rol actualizado")

    registrar_evento(
        request,
        f"rol {id_rol} actualizado con {len(datos.permisos)} capacidades",
        id_usuario=administrador["id"],
        detalle={
            "operacion": "actualizar_rol",
            "antes": _resumen_rol(antes),
            "despues": _resumen_rol(actualizado),
        },
    )
    return RolSalida(**actualizado)


@router.delete(
    "/roles/{id_rol}",
    response_model=MensajeRespuesta,
    summary="Eliminar un rol sin cuentas asignadas (administrador)",
)
def eliminar_rol(
    id_rol: int,
    request: Request,
    datos: RolEliminarRequest | None = None,
    administrador: dict[str, Any] = Depends(requiere_admin),
) -> MensajeRespuesta:
    antes = usuario_model.obtener_rol(id_rol)
    if antes is None:
        raise HTTPException(status_code=404, detail="Rol no encontrado")

    _confirmar_identidad(
        request,
        administrador,
        datos.password_confirmacion if datos else None,
        obligatorio=True,
        accion=f"eliminar rol {id_rol}",
        objetivo=id_rol,
    )

    resultado = usuario_model.eliminar_rol(id_rol)
    if resultado == "no_encontrado":
        raise HTTPException(status_code=404, detail="Rol no encontrado")
    if resultado == "protegido":
        raise HTTPException(status_code=409, detail="El rol admin esta protegido")
    if resultado == "asignado":
        raise HTTPException(status_code=409, detail="No se puede eliminar un rol con cuentas asignadas")

    registrar_evento(
        request,
        f"rol {id_rol} eliminado",
        id_usuario=administrador["id"],
        detalle={
            "operacion": "eliminar_rol",
            "antes": _resumen_rol(antes),
        },
    )
    return MensajeRespuesta(mensaje="Rol eliminado")


@router.post(
    "/recuperar",
    response_model=MensajeRespuesta,
    summary="Solicitar enlace de recuperacion de contrasena",
    responses={429: {"description": "Demasiadas solicitudes desde esta IP"}},
)
def recuperar(
    datos: RecuperarPasswordRequest,
    request: Request,
) -> MensajeRespuesta:
    """Envia un enlace de un solo uso, exista o no la cuenta.

    La respuesta es identica en todos los casos para no revelar que correos
    estan registrados.
    """
    try:
        resultado = recuperacion_service.solicitar(
            datos.correo,
            ip=ip_de_peticion(request),
        )
    except recuperacion_service.DemasiadosIntentos as exc:
        registrar_evento(request, "recuperacion bloqueada: demasiados intentos")
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Demasiadas solicitudes. Espere unos minutos antes de reintentar.",
            headers={"Retry-After": "900"},
        ) from exc

    if resultado.modo == "omitido":
        registrar_evento(request, "solicitud de recuperacion sin cuenta asociada")
    else:
        registrar_evento(request, f"solicitud de recuperacion enviada ({resultado.modo})")

    return MensajeRespuesta(mensaje=resultado.mensaje)


@router.post(
    "/restablecer",
    response_model=MensajeRespuesta,
    summary="Restablecer contrasena con el token del correo",
    responses={400: {"description": "Enlace invalido, vencido o ya utilizado"}},
)
def restablecer(
    datos: RestablecerPasswordRequest,
    request: Request,
    respuesta: Response,
) -> MensajeRespuesta:
    """Consume el token y guarda la contrasena nueva."""
    try:
        cuenta = recuperacion_service.restablecer(datos.token, datos.password)
    except recuperacion_service.RecuperacionInvalida as exc:
        registrar_evento(request, "restablecimiento rechazado: enlace invalido")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    # Cualquier sesion abierta con la contrasena anterior deja de servir en el
    # navegador: se borran las cookies de este equipo.
    sesion.borrar_cookies_sesion(respuesta)
    registrar_evento(
        request,
        f"contrasena restablecida por enlace ({cuenta['usuario']})",
        id_usuario=cuenta["id"],
    )
    alertas_service.notificar(
        "restablecimiento de contrasena por enlace de recuperacion",
        objetivo=cuenta,
        ip=ip_de_peticion(request),
    )
    return MensajeRespuesta(
        mensaje="Contrasena actualizada. Ya puede iniciar sesion con su nueva clave."
    )
