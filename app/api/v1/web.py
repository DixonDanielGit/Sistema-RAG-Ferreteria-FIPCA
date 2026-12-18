"""Rutas HTML de la interfaz web (Adenda 1).

Separadas de la API a proposito: ``/api/v1/*`` devuelve JSON para clientes y
estas rutas devuelven plantillas Jinja2 para el navegador. La logica de negocio
sigue viviendo en ``app/services`` y ``app/models``; aqui solo se decide que se
muestra y a donde se redirige.

Ninguna plantilla recibe el JWT: viaja en la cookie ``HttpOnly`` y el navegador
la envia sola. El token CSRF si se expone en el HTML, porque su proposito es
justamente que el JS lo reenvie en la cabecera.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from app.api import deps
from app.config import get_settings
from app.core import sesion
from app.core.security import generar_token_csrf
from app.models import preferencia_tour
from app.services import chat_dbisam

RAIZ_PROYECTO = Path(__file__).resolve().parents[3]
DIRECTORIO_PLANTILLAS = RAIZ_PROYECTO / "templates"
RUTA_MANUAL_USUARIO = (
    RAIZ_PROYECTO
    / "docs"
    / "Manual de Usuario"
    / "Manual de Usuarios FIPCA.pdf"
)

plantillas = Jinja2Templates(directory=str(DIRECTORIO_PLANTILLAS))

router = APIRouter(tags=["Interfaz web"], include_in_schema=False)

# Vigencia de la cookie CSRF: la de la sesion, con un minimo util.
MINUTOS_COOKIE_CSRF = 60


def _contexto(
    request: Request,
    usuario: dict[str, Any] | None = None,
    *,
    tour_global_pendiente: bool = False,
) -> dict[str, Any]:
    """Datos comunes a todas las plantillas."""
    config = get_settings()
    return {
        "request": request,
        "empresa": config.empresa,
        "sistema": config.nombre,
        "version": config.version,
        "expiracion_sesion_minutos": config.jwt_expiracion_minutos,
        "vigencia_sesion_texto": config.vigencia_sesion_texto,
        "usuario": usuario,
        "tour_global_pendiente": tour_global_pendiente,
        "tour_global_version": preferencia_tour.TOUR_GLOBAL_VERSION,
    }


def _html(
    request: Request,
    plantilla: str,
    contexto: dict[str, Any],
    *,
    estado: int = 200,
) -> HTMLResponse:
    """Renderiza y garantiza que exista la cookie CSRF."""
    csrf = sesion.token_csrf(request)
    nueva = not csrf
    if nueva:
        csrf = generar_token_csrf()

    respuesta = plantillas.TemplateResponse(
        request=request,
        name=plantilla,
        context={**contexto, "csrf": csrf},
        status_code=estado,
    )

    if nueva:
        config = get_settings()
        # La cookie CSRF acompana a la sesion: si esta no vence, tampoco la
        # cookie, que se descarta al cerrar el navegador.
        vigencia = (
            {}
            if config.sesion_sin_vencimiento
            else {"max_age": MINUTOS_COOKIE_CSRF * 60}
        )
        respuesta.set_cookie(
            config.cookie_csrf,
            csrf,
            httponly=False,
            secure=config.cookie_segura,
            samesite="lax",
            path="/",
            **vigencia,
        )

    return respuesta


def _redirigir(destino: str, *, estado: int = 303) -> RedirectResponse:
    return RedirectResponse(url=destino, status_code=estado)


def _sesion(request: Request) -> dict[str, Any] | None:
    return deps.usuario_de_cookie(request)


def _debe_cambiar_clave(usuario: dict[str, Any] | None) -> bool:
    """True si la cuenta debe cambiar la contrasena antes de operar."""
    return bool(usuario and usuario.get("debe_cambiar_clave"))


def _redirigir_por_cambio_obligatorio(
    usuario: dict[str, Any] | None,
) -> RedirectResponse | None:
    """Devuelve la redireccion a Seguridad cuando el cambio es obligatorio."""
    if _debe_cambiar_clave(usuario):
        return _redirigir("/configuracion?seccion=seguridad")
    return None


def _tour_global_pendiente(usuario: dict[str, Any]) -> bool:
    """True si la cuenta debe ver el recorrido de bienvenida.

    Si la consulta falla (por ejemplo, porque la migracion 26.0 aun no se
    aplico), no se muestra el tour: es preferible no interrumpir el uso normal
    a bloquear el Dashboard por una preferencia opcional.
    """
    try:
        return preferencia_tour.esta_pendiente(usuario["id"])
    except Exception:
        return False


@router.get("/login", response_class=HTMLResponse, summary="Formulario de acceso")
def login(request: Request) -> HTMLResponse:
    usuario = _sesion(request)
    if usuario is not None:
        return _redirigir(
            "/configuracion?seccion=seguridad"
            if _debe_cambiar_clave(usuario)
            else "/dashboard"
        )
    return _html(request, "login.html", _contexto(request))


@router.get("/dashboard", response_class=HTMLResponse, summary="Panel de estadísticas")
def dashboard(request: Request) -> HTMLResponse:
    usuario = _sesion(request)
    if usuario is None:
        return _redirigir("/login")
    cambio = _redirigir_por_cambio_obligatorio(usuario)
    if cambio is not None:
        return cambio
    return _html(
        request,
        "dashboard.html",
        _contexto(
            request,
            usuario,
            tour_global_pendiente=_tour_global_pendiente(usuario),
        ),
    )


@router.get(
    "/notificaciones",
    response_class=HTMLResponse,
    summary="Centro de notificaciones",
)
def centro_notificaciones(request: Request) -> HTMLResponse:
    usuario = _sesion(request)
    if usuario is None:
        return _redirigir("/login")
    cambio = _redirigir_por_cambio_obligatorio(usuario)
    if cambio is not None:
        return cambio
    if usuario.get("rol") != "admin":
        return _redirigir("/dashboard")
    return _html(request, "notificaciones.html", _contexto(request, usuario))


@router.get(
    "/estadisticas-ventas",
    response_class=HTMLResponse,
    summary="Estadísticas de ventas",
)
def estadisticas_ventas(request: Request) -> HTMLResponse:
    usuario = _sesion(request)
    if usuario is None:
        return _redirigir("/login")
    cambio = _redirigir_por_cambio_obligatorio(usuario)
    if cambio is not None:
        return cambio
    if "estadisticas:ventas:consultar" not in usuario.get("permisos", []):
        return _redirigir("/dashboard")
    return _html(
        request,
        "estadisticas_ventas.html",
        _contexto(request, usuario),
    )


@router.get("/chat", response_class=HTMLResponse, summary="Asistente de ventas")
def chat(request: Request) -> HTMLResponse:
    """Interfaz del chat conectado al espejo PostgreSQL sincronizado desde A2."""
    usuario = _sesion(request)
    if usuario is None:
        return _redirigir("/login")
    cambio = _redirigir_por_cambio_obligatorio(usuario)
    if cambio is not None:
        return cambio
    if "chat:consultar" not in usuario.get("permisos", []):
        return _redirigir("/dashboard")
    contexto_chat: dict[str, Any] = {
        "dbisam_disponible": False,
        "chat_fuente": chat_dbisam.ETIQUETA_FUENTE,
        "chat_error_fuente": None,
        "preguntas_sugeridas": [],
        "chat_puede_administrar": False,
    }
    try:
        contexto_chat["chat_puede_administrar"] = (
            deps.puede_acceder_administrativa(usuario)
        )
        contexto_chat["preguntas_sugeridas"] = chat_dbisam.preguntas_sugeridas(
            incluir_administrativa=contexto_chat["chat_puede_administrar"]
        )
        contexto_chat["chat_corte"] = chat_dbisam.obtener_nota_corte_datos()
        contexto_chat["chat_corte_atrasado"] = "Advertencia:" in contexto_chat[
            "chat_corte"
        ]
        contexto_chat["dbisam_disponible"] = True
    except chat_dbisam.FuenteDBISAMNoDisponible as exc:
        contexto_chat["chat_error_fuente"] = str(exc)
    return _html(
        request,
        "chat.html",
        {**_contexto(request, usuario), **contexto_chat},
    )



@router.get("/search", response_class=HTMLResponse, summary="Buscador comercial")
def buscador(request: Request) -> HTMLResponse:
    """Vista de busqueda de productos (RF-03).

    La consulta en si no viaja aqui: la pagina solo monta la interfaz y el
    JavaScript pregunta a ``/api/v1/inventario/busqueda``, que responde con
    Full-Text Search de PostgreSQL.
    """
    usuario = _sesion(request)
    if usuario is None:
        return _redirigir("/login")
    cambio = _redirigir_por_cambio_obligatorio(usuario)
    if cambio is not None:
        return cambio
    return _html(request, "buscador.html", _contexto(request, usuario))


@router.get(
    "/catalogo/{id_producto}",
    response_class=HTMLResponse,
    summary="Visor del catalogo de origen",
)
def visor_catalogo(request: Request, id_producto: int) -> HTMLResponse:
    """Pagina del visor de Excel, abierta en una pestana nueva.

    Pinta la ventana de filas del catalogo original alrededor del producto.
    Exige la misma capacidad que cargar catalogos; el dato en si lo entrega
    ``/api/v1/inventario/productos/{id}/contexto``, que ademas se audita.
    """
    if id_producto < 1:
        return _redirigir("/dashboard")
    usuario = _sesion(request)
    if usuario is None:
        return _redirigir("/login")
    cambio = _redirigir_por_cambio_obligatorio(usuario)
    if cambio is not None:
        return cambio
    if "catalogos:ingestar" not in usuario.get("permisos", []):
        return _redirigir("/dashboard")
    contexto = {**_contexto(request, usuario), "id_producto": id_producto}
    return _html(request, "visor.html", contexto)


@router.get("/usuarios", response_class=HTMLResponse, summary="Gestion de usuarios")
def usuarios(request: Request) -> HTMLResponse:
    usuario = _sesion(request)
    if usuario is None:
        return _redirigir("/login")
    cambio = _redirigir_por_cambio_obligatorio(usuario)
    if cambio is not None:
        return cambio
    puede_gestionar_usuarios = (
        "usuarios:gestionar" in usuario.get("permisos", [])
    )
    puede_administrar_acceso = deps.es_cuenta_admin(usuario)
    if not puede_gestionar_usuarios and not puede_administrar_acceso:
        return _redirigir("/dashboard")
    return _html(
        request,
        "usuarios.html",
        {
            **_contexto(request, usuario),
            "puede_gestionar_usuarios": puede_gestionar_usuarios,
            "puede_administrar_acceso_administrativo": (
                puede_administrar_acceso
            ),
        },
    )


@router.get("/roles", response_class=HTMLResponse, summary="Gestion de roles")
def gestion_roles(request: Request) -> HTMLResponse:
    usuario = _sesion(request)
    if usuario is None:
        return _redirigir("/login")
    cambio = _redirigir_por_cambio_obligatorio(usuario)
    if cambio is not None:
        return cambio
    if usuario.get("rol") != "admin":
        return _redirigir("/dashboard")
    return _html(request, "roles.html", _contexto(request, usuario))


@router.get("/bitacora", response_class=HTMLResponse, summary="Bitacora de auditoria")
def bitacora(request: Request) -> HTMLResponse:
    usuario = _sesion(request)
    if usuario is None:
        return _redirigir("/login")
    cambio = _redirigir_por_cambio_obligatorio(usuario)
    if cambio is not None:
        return cambio
    if "bitacora:consultar" not in usuario.get("permisos", []):
        return _redirigir("/dashboard")
    return _html(request, "bitacora.html", _contexto(request, usuario))


@router.get(
    "/historial-busquedas",
    response_class=HTMLResponse,
    summary="Historial central de busquedas",
)
def historial_busquedas(request: Request) -> HTMLResponse:
    """Vista de solo lectura de las busquedas de cualquier cuenta."""
    usuario = _sesion(request)
    if usuario is None:
        return _redirigir("/login")
    cambio = _redirigir_por_cambio_obligatorio(usuario)
    if cambio is not None:
        return cambio
    if "consultar_historial_busquedas_global" not in usuario.get("permisos", []):
        return _redirigir("/dashboard")
    return _html(request, "historial_busquedas.html", _contexto(request, usuario))


@router.get("/perfil", response_class=HTMLResponse, summary="Perfil personal")
def perfil(request: Request) -> HTMLResponse:
    usuario = _sesion(request)
    if usuario is None:
        return _redirigir("/login")
    return _redirigir(
        "/configuracion?seccion=seguridad"
        if usuario.get("debe_cambiar_clave")
        else "/configuracion?seccion=perfil"
    )


@router.get("/configuracion", response_class=HTMLResponse, summary="Configuracion del sistema")
def configuracion(request: Request) -> HTMLResponse:
    usuario = _sesion(request)
    if usuario is None:
        return _redirigir("/login")
    if (
        _debe_cambiar_clave(usuario)
        and request.query_params.get("seccion") != "seguridad"
    ):
        return _redirigir("/configuracion?seccion=seguridad")
    return _html(request, "configuracion.html", _contexto(request, usuario))


@router.get(
    "/ayuda/manual",
    response_class=FileResponse,
    response_model=None,
    summary="Descargar manual de usuario",
)
def descargar_manual_usuario(request: Request) -> Response:
    usuario = _sesion(request)
    if usuario is None:
        return _redirigir("/login")
    cambio = _redirigir_por_cambio_obligatorio(usuario)
    if cambio is not None:
        return cambio
    if not RUTA_MANUAL_USUARIO.is_file():
        raise HTTPException(
            status_code=404,
            detail="El manual de usuario no está disponible.",
        )
    return FileResponse(
        RUTA_MANUAL_USUARIO,
        media_type="application/pdf",
        filename="Manual de Usuarios FIPCA.pdf",
        headers={"Cache-Control": "private, no-store"},
    )


@router.get("/favicon.ico", include_in_schema=False)
def favicon() -> HTMLResponse:
    return HTMLResponse(status_code=204)
