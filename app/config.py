"""Configuracion central del sistema.

Toda la configuracion se lee de variables de entorno (.env en desarrollo).
Ningun secreto se escribe en el codigo ni en el repositorio.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

RAIZ_PROYECTO = Path(__file__).resolve().parent.parent

# No sobrescribe variables ya presentes en el entorno: en pruebas se puede
# apuntar a otras bases definiendo las variables antes de importar el modulo.
load_dotenv(RAIZ_PROYECTO / ".env")


def _entero(nombre: str, defecto: int) -> int:
    valor = os.getenv(nombre)
    if valor is None or not valor.strip():
        return defecto
    try:
        return int(valor)
    except ValueError as exc:
        raise ValueError(f"{nombre} debe ser un numero entero, no '{valor}'") from exc


def _booleano(nombre: str, defecto: bool = False) -> bool:
    valor = os.getenv(nombre)
    if valor is None:
        return defecto
    return valor.strip().lower() in {"1", "true", "si", "yes", "on"}


def _booleano_opcional(nombre: str) -> bool | None:
    """Como ``_booleano`` pero distingue "sin definir" de "false"."""
    valor = os.getenv(nombre)
    if valor is None or not valor.strip():
        return None
    return valor.strip().lower() in {"1", "true", "si", "yes", "on"}


def _directorio_cargas() -> Path:
    valor = os.getenv("UPLOADS_DIR", "").strip()
    ruta = Path(valor).expanduser() if valor else Path("uploads")
    return ruta if ruta.is_absolute() else RAIZ_PROYECTO / ruta


def _directorio_respaldos() -> Path | None:
    valor = os.getenv("BACKUP_DIR", "").strip()
    if not valor:
        valor = os.getenv("BACKUP_HOST_PATH", "").strip()
    if not valor:
        return None
    ruta = Path(valor).expanduser()
    return ruta if ruta.is_absolute() else RAIZ_PROYECTO / ruta


def _directorio_dbisam() -> Path:
    valor = os.getenv("DBISAM_DATA_PATH", "").strip()
    return Path(valor).expanduser() if valor else Path("/dbisam")


@dataclass(frozen=True)
class Settings:
    """Valores de configuracion inmutables de la aplicacion."""

    nombre: str = "Sistema de Inventario y Buscador Comercial"
    empresa: str = "FERRE-INVERSIONES PEREZ C.A."
    version: str = "1.4.1"
    desarrollador: str = "Dixon Bastias"
    desarrollador_github: str = "DixonDanielGit"
    entorno: str = field(default_factory=lambda: os.getenv("ENTORNO", "Produccion").strip().lower())

    # Base de datos. ``repr=False`` evita que las cadenas con contrasena
    # terminen en un log si alguien imprime la configuracion.
    database_url_rag: str = field(
        default_factory=lambda: os.getenv("DATABASE_URL_RAG", ""), repr=False
    )
    database_url_usuarios: str = field(
        default_factory=lambda: os.getenv("DATABASE_URL_USUARIOS", ""), repr=False
    )
    admin_database_url: str = field(
        default_factory=lambda: os.getenv("ADMIN_DATABASE_URL", ""), repr=False
    )
    db_pool_minimo: int = field(default_factory=lambda: _entero("DB_POOL_MINIMO", 1))
    db_pool_maximo: int = field(default_factory=lambda: _entero("DB_POOL_MAXIMO", 10))
    uploads_dir: Path = field(default_factory=_directorio_cargas)
    backup_dir: Path | None = field(default_factory=_directorio_respaldos)
    dbisam_data_path: Path = field(default_factory=_directorio_dbisam)
    backup_host_path: str = field(
        default_factory=lambda: os.getenv("BACKUP_HOST_PATH", "").strip()
    )

    # JWT
    jwt_secret: str = field(
        default_factory=lambda: os.getenv("JWT_SECRET", ""), repr=False
    )
    jwt_algoritmo: str = field(default_factory=lambda: os.getenv("JWT_ALGORITHM", "HS256"))
    # 0 = la sesion no vence por tiempo: solo termina al cerrar sesion o al
    # cerrar el navegador. Un valor mayor fija la vigencia en minutos (RF-01.3).
    # El valor por defecto es finito: una sesion robada no debe servir para
    # siempre. Se puede volver a 0 de forma explicita, aunque no se recomienda.
    jwt_expiracion_minutos: int = field(
        default_factory=lambda: _entero("JWT_EXPIRACION_MINUTOS", 480)
    )
    jwt_emisor: str = field(default_factory=lambda: os.getenv("JWT_EMISOR", "ferreteria-fipca"))

    # Red
    cors_origenes: tuple[str, ...] = field(
        default_factory=lambda: tuple(
            origen.strip()
            for origen in os.getenv("CORS_ORIGENES", "").split(",")
            if origen.strip()
        )
    )
    confiar_en_proxy: bool = field(default_factory=lambda: _booleano("CONFIAR_EN_PROXY", False))

    # Interfaz web (Adenda 1): la sesion viaja en cookie HttpOnly y los POST
    # exigen un token CSRF adicional.
    url_base: str = field(
        default_factory=lambda: os.getenv("URL_BASE", "http://localhost:8000").strip().rstrip("/")
    )
    cookie_nombre: str = field(
        default_factory=lambda: os.getenv("COOKIE_NOMBRE", "access_token").strip()
    )
    cookie_csrf: str = field(
        default_factory=lambda: os.getenv("COOKIE_CSRF", "csrf_token").strip()
    )
    cookie_segura_env: bool | None = field(
        default_factory=lambda: _booleano_opcional("COOKIE_SEGURA")
    )

    # Previsualizacion diferida (Fase 1)
    preview_expiracion_minutos: int = field(
        default_factory=lambda: _entero("PREVIEW_EXPIRACION_MINUTOS", 60)
    )

    # Proteccion del login: ventana deslizante por cuenta y por IP.
    login_max_intentos: int = field(
        default_factory=lambda: _entero("LOGIN_MAX_INTENTOS", 5)
    )
    login_ventana_minutos: int = field(
        default_factory=lambda: _entero("LOGIN_VENTANA_MINUTOS", 15)
    )

    # Sincronizacion DBISAM -> PostgreSQL
    dbisam_sync_habilitado: bool = field(
        default_factory=lambda: _booleano("DBISAM_SYNC_HABILITADO", False)
    )
    dbisam_sync_intervalo_minutos: int = field(
        default_factory=lambda: _entero("DBISAM_SYNC_INTERVALO_MINUTOS", 15)
    )
    dbisam_sync_solape_dias: int = field(
        default_factory=lambda: _entero("DBISAM_SYNC_SOLAPE_DIAS", 7)
    )
    dbisam_sync_recuperacion_dias: int = field(
        default_factory=lambda: _entero("DBISAM_SYNC_RECUPERACION_DIAS", 30)
    )
    dbisam_sync_reconciliacion_horas: int = field(
        default_factory=lambda: _entero("DBISAM_SYNC_RECONCILIACION_HORAS", 168)
    )
    dbisam_sync_lote: int = field(
        default_factory=lambda: _entero("DBISAM_SYNC_LOTE", 2000)
    )
    dbisam_sync_timeout_segundos: int = field(
        default_factory=lambda: _entero("DBISAM_SYNC_TIMEOUT_SEGUNDOS", 1800)
    )
    dbisam_sync_preflight_segundos: int = field(
        default_factory=lambda: _entero("DBISAM_SYNC_PREFLIGHT_SEGUNDOS", 10)
    )
    fuente_ventas: str = field(
        default_factory=lambda: os.getenv("FUENTE_VENTAS", "postgres").strip().lower()
    )
    fuente_catalogo: str = field(
        default_factory=lambda: os.getenv("FUENTE_CATALOGO", "postgres").strip().lower()
    )

    @property
    def es_produccion(self) -> bool:
        return self.entorno == "produccion"

    @property
    def sesion_sin_vencimiento(self) -> bool:
        """True cuando la sesion no vence por tiempo.

        Con este valor la cookie es una cookie de sesion del navegador: vive
        hasta que se cierre el navegador o el usuario cierre sesion.
        """
        return self.jwt_expiracion_minutos <= 0

    @property
    def vigencia_sesion_texto(self) -> str:
        """Duracion visible de la sesion, expresada en horas o minutos."""
        minutos = self.jwt_expiracion_minutos
        if minutos <= 0:
            return "Sin vencimiento"
        if minutos % 60 == 0:
            horas = minutos // 60
            return f"{horas} {'hora' if horas == 1 else 'horas'}"
        return f"{minutos} minutos"

    @property
    def cookie_segura(self) -> bool:
        """En produccion la cookie solo viaja por HTTPS.

        Se puede forzar con COOKIE_SEGURA=true/false para escenarios concretos
        (por ejemplo, una prueba local con proxy TLS).
        """
        if self.cookie_segura_env is not None:
            return self.cookie_segura_env
        return self.es_produccion

    def validar(self) -> None:
        """Comprueba que la configuracion critica este completa.

        En produccion los valores de ejemplo o vacios son un error fatal:
        arrancar con una clave JWT por defecto permitiria falsificar tokens.
        """
        problemas: list[str] = []

        if not self.database_url_usuarios.strip():
            problemas.append("Falta DATABASE_URL_USUARIOS")
        if not self.database_url_rag.strip():
            problemas.append("Falta DATABASE_URL_RAG")

        secreto = self.jwt_secret.strip()
        if not secreto:
            problemas.append("Falta JWT_SECRET")
        elif len(secreto) < 32:
            problemas.append("JWT_SECRET debe tener al menos 32 caracteres")
        elif self.es_produccion and secreto.startswith("cambia_esta_clave"):
            problemas.append("JWT_SECRET sigue siendo el valor de ejemplo")

        if self.jwt_expiracion_minutos < 0:
            problemas.append(
                "JWT_EXPIRACION_MINUTOS no puede ser negativo "
                "(0 = sesion sin vencimiento)"
            )

        if self.login_max_intentos <= 0:
            problemas.append("LOGIN_MAX_INTENTOS debe ser mayor que cero")
        if self.login_ventana_minutos <= 0:
            problemas.append("LOGIN_VENTANA_MINUTOS debe ser mayor que cero")

        if self.jwt_algoritmo not in {"HS256", "HS384", "HS512"}:
            problemas.append(
                f"JWT_ALGORITHM '{self.jwt_algoritmo}' no permitido; use HS256/HS384/HS512"
            )

        if not self.url_base.startswith(("http://", "https://")):
            problemas.append("URL_BASE debe empezar por http:// o https://")

        if not self.cookie_nombre.strip():
            problemas.append("COOKIE_NOMBRE no puede estar vacio")

        if self.dbisam_sync_intervalo_minutos < 1:
            problemas.append("DBISAM_SYNC_INTERVALO_MINUTOS debe ser >= 1")
        if self.dbisam_sync_solape_dias < 2:
            problemas.append("DBISAM_SYNC_SOLAPE_DIAS debe ser >= 2")
        if self.dbisam_sync_recuperacion_dias < self.dbisam_sync_solape_dias:
            problemas.append(
                "DBISAM_SYNC_RECUPERACION_DIAS debe ser >= DBISAM_SYNC_SOLAPE_DIAS"
            )
        if self.dbisam_sync_reconciliacion_horas < 1:
            problemas.append("DBISAM_SYNC_RECONCILIACION_HORAS debe ser >= 1")
        if self.dbisam_sync_lote < 1:
            problemas.append("DBISAM_SYNC_LOTE debe ser >= 1")
        if self.dbisam_sync_timeout_segundos < 30:
            problemas.append("DBISAM_SYNC_TIMEOUT_SEGUNDOS debe ser >= 30")
        if self.dbisam_sync_preflight_segundos < 1:
            problemas.append("DBISAM_SYNC_PREFLIGHT_SEGUNDOS debe ser >= 1")
        if self.fuente_ventas != "postgres":
            problemas.append(
                "FUENTE_VENTAS debe ser 'postgres'; "
                "DBISAM solo es origen de sincronizacion"
            )
        if self.fuente_catalogo != "postgres":
            problemas.append(
                "FUENTE_CATALOGO debe ser 'postgres'; "
                "DBISAM solo es origen de sincronizacion"
            )

        if problemas:
            raise ValueError("Configuracion invalida: " + "; ".join(problemas))


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Devuelve la configuracion (cacheada) de la aplicacion."""
    return Settings()
