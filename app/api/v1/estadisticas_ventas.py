"""API de solo lectura para el módulo de estadísticas de ventas."""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    Request,
    Response,
)

from app.api.deps import requiere_permiso
from app.core.logging import registrar_evento
from app.models import preferencia_estadisticas_ventas
from app.schemas.estadisticas_ventas_schema import RespuestaEstadisticasVentas
from app.schemas.preferencias_ventas_schema import PreferenciaPeriodoVentas
from app.services import (
    chat_dbisam,
    estadisticas_ventas,
    reportes_excel,
    tasas_cambio,
)

router = APIRouter(tags=["Estadísticas de ventas"])
PERMISO_ESTADISTICAS_VENTAS = "estadisticas:ventas:consultar"


@router.get(
    "/estadisticas-ventas/preferencia",
    response_model=PreferenciaPeriodoVentas,
    summary="Consultar preferencia del período inicial de ventas",
)
def consultar_preferencia_periodo_ventas(
    usuario: dict[str, Any] = Depends(requiere_permiso(PERMISO_ESTADISTICAS_VENTAS)),
) -> dict[str, Any]:
    return preferencia_estadisticas_ventas.obtener(usuario["id"])


@router.put(
    "/estadisticas-ventas/preferencia",
    response_model=PreferenciaPeriodoVentas,
    summary="Actualizar preferencia del período inicial de ventas",
)
def actualizar_preferencia_periodo_ventas(
    datos: PreferenciaPeriodoVentas,
    usuario: dict[str, Any] = Depends(requiere_permiso(PERMISO_ESTADISTICAS_VENTAS)),
) -> dict[str, Any]:
    if datos.periodo == "personalizado":
        if datos.desde is None or datos.hasta is None:
            raise HTTPException(
                status_code=422,
                detail="El período personalizado requiere ambas fechas.",
            )
        try:
            estadisticas_ventas.validar_rango(datos.desde, datos.hasta)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    return preferencia_estadisticas_ventas.guardar(
        usuario["id"],
        datos.periodo,
        datos.desde,
        datos.hasta,
    )


@router.get(
    "/estadisticas-ventas",
    response_model=RespuestaEstadisticasVentas,
    summary="Consultar estadísticas de ventas",
)
def consultar_estadisticas_ventas(
    desde: date = Query(..., description="Fecha inicial inclusiva"),
    hasta: date = Query(..., description="Fecha final inclusiva"),
    _: dict[str, Any] = Depends(requiere_permiso(PERMISO_ESTADISTICAS_VENTAS)),
) -> dict[str, Any]:
    try:
        resultado = estadisticas_ventas.obtener_estadisticas(desde, hasta)
    except chat_dbisam.FuenteDBISAMNoDisponible as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    # Las tasas nunca interrumpen la consulta: si falta alguna, se informa
    # en su propio campo y el resto de las estadísticas se entrega igual.
    resultado["tasas"] = tasas_cambio.obtener_tasas(desde=desde, hasta=hasta)
    total_usd_bcv, promedio_usd_bcv, fechas_sin_tasa = (
        tasas_cambio.convertir_totales_diarios_a_usd_bcv(
            resultado["totales_por_dia"],
            resultado["resumen"]["ventas_validas"],
        )
    )
    totales_interna = tasas_cambio.totales_en_usd(
        resultado["resumen"]["total_neto"],
        {"interna": resultado["tasas"]["interna"]},
    )
    promedios_interna = tasas_cambio.promedios_en_usd(
        resultado["resumen"]["promedio_neto"],
        {"interna": resultado["tasas"]["interna"]},
    )
    resultado["resumen"]["total_neto_usd_interna"] = totales_interna["interna"]
    resultado["resumen"]["total_neto_usd_bcv"] = total_usd_bcv
    resultado["resumen"]["promedio_neto_usd_interna"] = promedios_interna[
        "interna"
    ]
    resultado["resumen"]["promedio_neto_usd_bcv"] = promedio_usd_bcv
    resultado["conversion_bcv"] = {
        "metodo": "diaria",
        "fechas_sin_tasa": fechas_sin_tasa,
    }
    return resultado


@router.get(
    "/estadisticas-ventas/xlsx",
    summary="Descargar las estadísticas del período en Excel",
)
def descargar_estadisticas_ventas(
    request: Request,
    desde: date = Query(..., description="Fecha inicial inclusiva"),
    hasta: date = Query(..., description="Fecha final inclusiva"),
    seccion: reportes_excel.TipoReporteVentas = Query(
        ..., description="Sección estadística que se exportará"
    ),
    usuario: dict[str, Any] = Depends(
        requiere_permiso(PERMISO_ESTADISTICAS_VENTAS)
    ),
) -> Response:
    try:
        archivo = reportes_excel.generar_excel_estadisticas(
            desde,
            hasta,
            seccion,
        )
    except chat_dbisam.FuenteDBISAMNoDisponible as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    registrar_evento(
        request,
        "descargo el reporte Excel de estadísticas de ventas",
        id_usuario=usuario["id"],
        detalle={
            "desde": desde.isoformat(),
            "hasta": hasta.isoformat(),
            "seccion": seccion,
            "filas": archivo.filas,
        },
    )
    return Response(
        content=archivo.contenido,
        media_type=reportes_excel.TIPO_XLSX,
        headers={
            "Content-Disposition": f'attachment; filename="{archivo.nombre}"'
        },
    )
