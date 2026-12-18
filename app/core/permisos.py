"""Capacidades conocidas por la aplicacion y validacion de asignaciones."""

from __future__ import annotations

CAPACIDADES: tuple[dict[str, str | int], ...] = (
    {
        "clave": "usuarios:gestionar",
        "nombre": "Gestionar usuarios",
        "descripcion": "Consultar y administrar cuentas del sistema.",
        "orden": 10,
    },
    {
        "clave": "catalogos:ingestar",
        "nombre": "Cargar catalogos",
        "descripcion": "Cargar catalogos de productos y consultar su procesamiento.",
        "orden": 20,
    },
    {
        "clave": "catalogos:eliminar",
        "nombre": "Eliminar catalogos",
        "descripcion": "Eliminar catalogos y los productos que contienen.",
        "orden": 30,
    },
    {
        "clave": "configuracion:diagnostico",
        "nombre": "Consultar diagnostico",
        "descripcion": "Consultar estado de bases de datos y limites tecnicos.",
        "orden": 40,
    },
    {
        "clave": "bitacora:consultar",
        "nombre": "Consultar bitacora",
        "descripcion": "Consultar el historial de auditoria del sistema.",
        "orden": 50,
    },
    {
        "clave": "consultar_historial_busquedas_global",
        "nombre": "Consultar historial global de busquedas",
        "descripcion": (
            "Consultar las busquedas realizadas por cualquier cuenta del sistema."
        ),
        "orden": 60,
    },
    {
        "clave": "estadisticas:ventas:consultar",
        "nombre": "Consultar estadisticas de ventas",
        "descripcion": (
            "Consultar totales, tendencias y rankings del historial de ventas."
        ),
        "orden": 70,
    },
    {
        "clave": "chat:consultar",
        "nombre": "Consultar chatbot",
        "descripcion": (
            "Usar el asistente de chat comercial para consultar catalogo, ventas e inventario."
        ),
        "orden": 80,
    },
)

CLAVES_CAPACIDADES = frozenset(str(item["clave"]) for item in CAPACIDADES)


def validar_capacidades(valores: list[str]) -> list[str]:
    """Rechaza permisos desconocidos y elimina repeticiones."""
    resultado = list(dict.fromkeys(valores))
    desconocidos = sorted(set(resultado) - CLAVES_CAPACIDADES)
    if desconocidos:
        raise ValueError(f"Capacidades no admitidas: {', '.join(desconocidos)}")
    return resultado
