from pathlib import Path


RAIZ_PROYECTO = Path(__file__).resolve().parents[2]


def test_alertas_de_sync_son_no_bloqueantes_y_avisan_al_terminar():
    codigo = (
        RAIZ_PROYECTO / "app" / "static" / "js" / "comun.js"
    ).read_text(encoding="utf-8")

    assert "Fipca.notificar(" not in codigo
    assert "Fipca.aviso(null, mensaje, tipos[tipo] || \"info\")" in codigo
    assert 'title: "Sincronizando datos"' not in codigo
    assert "allowOutsideClick: false" not in codigo
    assert "allowEscapeKey: false" not in codigo
    assert "window.Swal.showLoading();" not in codigo
    assert 'id = "sync-barra-estado"' in codigo
    assert 'data-cancelar-sincronizacion' in codigo
    assert "function finalizarSeguimientoSincronizacion()" in codigo
    assert "ultimaEjecucionId" in codigo
    assert "window.sessionStorage.setItem(" in codigo
    assert "window.sessionStorage.removeItem(" in codigo
    assert 'ejecucion.resultado === "cancelada"' in codigo
    assert '"/api/v1/sincronizacion/dbisam/cancelar"' in codigo


def test_boton_sync_envia_post_y_reanuda_seguimiento_al_recargar():
    codigo = (
        RAIZ_PROYECTO / "app" / "static" / "js" / "comun.js"
    ).read_text(encoding="utf-8")
    base = (RAIZ_PROYECTO / "templates" / "base.html").read_text(
        encoding="utf-8"
    )

    assert 'metodo: "POST"' in codigo
    assert "var seguimientoPendiente = leerSeguimientoSincronizacion();" in codigo
    assert "if (seguimientoPendiente) {" in codigo
    assert "mostrarBarraSincronizacion();" in codigo
    assert "cerrarBarraSincronizacion();" in codigo
    assert "rev=sync-alertas-7" in base


def test_boton_sync_pide_password_y_la_envia_al_endpoint():
    codigo = (
        RAIZ_PROYECTO / "app" / "static" / "js" / "comun.js"
    ).read_text(encoding="utf-8")

    assert "window.Fipca.confirmarPassword({" in codigo
    assert 'titulo: "Confirmar sincronización"' in codigo
    assert 'boton: "Sincronizar"' in codigo
    assert "cuerpo: { password_confirmacion: passwordConfirmacion }" in codigo
    assert "if (!passwordConfirmacion) {" in codigo


def test_panel_configuracion_sync_es_administrativo_y_permite_cancelar():
    plantilla = (RAIZ_PROYECTO / "templates" / "configuracion.html").read_text(
        encoding="utf-8"
    )
    codigo = (
        RAIZ_PROYECTO
        / "app"
        / "static"
        / "js"
        / "sincronizacion-configuracion.js"
    ).read_text(encoding="utf-8")
    tour = (RAIZ_PROYECTO / "app" / "static" / "js" / "tour-steps.js").read_text(
        encoding="utf-8"
    )

    for selector in ('id="tab-sincronizacion"', 'id="panel-sincronizacion"'):
        posicion = plantilla.index(selector)
        inicio_admin = plantilla.rfind("{% if usuario.rol == 'admin' %}", 0, posicion)
        fin_previo = plantilla.rfind("{% endif %}", 0, posicion)
        assert inicio_admin > fin_previo

    assert plantilla.index('id="sync-actualizar"') < plantilla.index('id="sync-estado"')
    assert 'id="sync-cancelar"' in plantilla
    assert plantilla.count('<details class="sincronizacion-db__acordeon">') == 2
    assert 'id="sync-actualizado"' in plantilla

    bloque_scripts = plantilla.split("{% block scripts %}", 1)[1]
    bloque_admin = bloque_scripts.split(
        "{% if usuario.rol == 'admin' %}", 1
    )[1].split("{% endif %}", 1)[0]
    assert "sincronizacion-configuracion.js" in bloque_admin
    assert '"/api/v1/sincronizacion/dbisam/estado"' in codigo
    assert '"/api/v1/sincronizacion/dbisam/cancelar"' in codigo
    assert 'cancelada: "Cancelada"' in codigo
    assert "cancelarEl.hidden = !datos.en_curso;" in codigo
    assert "ultima_ejecucion" in codigo
    assert "incidencias_recientes" in codigo
    assert "conjunto.marca_agua" in codigo
    assert "replaceChildren" in codigo
    assert "innerHTML" not in codigo
    assert "if (datos.en_curso) programarConsulta(5000);" in codigo
    assert 'data-tour="config-sync-incidencias"' in plantilla
    assert "config-sync-incidencias" in tour


def test_mensajes_de_sincronizacion_indican_estado_y_siguiente_paso():
    comun = (
        RAIZ_PROYECTO / "app" / "static" / "js" / "comun.js"
    ).read_text(encoding="utf-8")
    configuracion = (
        RAIZ_PROYECTO
        / "app"
        / "static"
        / "js"
        / "sincronizacion-configuracion.js"
    ).read_text(encoding="utf-8")

    for texto in (
        "Ya hay una sincronización en curso.",
        "No se pudo comprobar la fuente de datos o iniciar la sincronización.",
        "La sincronización terminó parcialmente.",
        "Los datos podrían estar parcialmente actualizados.",
        "No se pudo acceder a los archivos de origen.",
    ):
        assert texto in comun

    assert "algunos conjuntos podrían haberse actualizado antes del error" in configuracion
    assert "Revisa las incidencias" in configuracion
    assert "error.message + " not in configuracion
    assert 'return etiquetas[motivo] || "Dato que requiere revisión."' in configuracion
    assert "El importe o la cantidad no es válida" in configuracion
    assert "mensajeErrorAccion(error)" in configuracion


def test_menu_muestra_la_fecha_de_la_ultima_sincronizacion():
    navbar = (RAIZ_PROYECTO / "templates" / "_navbar.html").read_text(
        encoding="utf-8"
    )
    base = (RAIZ_PROYECTO / "templates" / "base.html").read_text(
        encoding="utf-8"
    )
    codigo = (
        RAIZ_PROYECTO
        / "app"
        / "static"
        / "js"
        / "sincronizacion-navbar.js"
    ).read_text(encoding="utf-8")

    assert "data-ultima-sincronizacion" in navbar
    assert "sincronizacion-navbar.js" in base
    assert '"/api/v1/sincronizacion/dbisam/ultima"' in codigo
    assert 'new Intl.DateTimeFormat("es-VE"' in codigo
    assert "fipca:sincronizacion-finalizada" in codigo
