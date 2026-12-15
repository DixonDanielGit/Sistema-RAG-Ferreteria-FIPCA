from pathlib import Path


RAIZ_PROYECTO = Path(__file__).resolve().parents[2]


def test_alertas_de_sync_usan_el_helper_existente_y_siguen_la_ejecucion_nueva():
    codigo = (
        RAIZ_PROYECTO / "app" / "static" / "js" / "comun.js"
    ).read_text(encoding="utf-8")

    assert "Fipca.notificar(" not in codigo
    assert "Fipca.aviso(null, mensaje, tipos[tipo] || \"info\")" in codigo
    assert 'title: "Sincronizando datos"' in codigo
    assert "allowOutsideClick: false" in codigo
    assert "allowEscapeKey: false" in codigo
    assert "window.Swal.showLoading();" in codigo
    assert "function finalizarSeguimientoSincronizacion()" in codigo
    assert "ultimaEjecucionId" in codigo
    assert "window.sessionStorage.setItem(" in codigo
    assert "window.sessionStorage.removeItem(" in codigo


def test_boton_sync_envia_post_y_reanuda_bloqueo_al_recargar():
    codigo = (
        RAIZ_PROYECTO / "app" / "static" / "js" / "comun.js"
    ).read_text(encoding="utf-8")
    base = (RAIZ_PROYECTO / "templates" / "base.html").read_text(
        encoding="utf-8"
    )

    assert 'metodo: "POST"' in codigo
    assert "var seguimientoPendiente = leerSeguimientoSincronizacion();" in codigo
    assert "if (seguimientoPendiente) {" in codigo
    assert "mostrarCargaSincronizacion();" in codigo
    assert "cerrarCargaSincronizacion();" in codigo
    assert "rev=sync-alertas-4" in base


def test_boton_sync_pide_password_y_la_envia_al_endpoint():
    codigo = (
        RAIZ_PROYECTO / "app" / "static" / "js" / "comun.js"
    ).read_text(encoding="utf-8")

    assert "window.Fipca.confirmarPassword({" in codigo
    assert 'titulo: "Confirmar sincronización"' in codigo
    assert 'boton: "Sincronizar"' in codigo
    assert "cuerpo: { password_confirmacion: passwordConfirmacion }" in codigo
    assert "if (!passwordConfirmacion) {" in codigo


def test_panel_configuracion_sync_es_administrativo_y_muestra_el_estado_real():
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
    assert plantilla.count('<details class="sincronizacion-db__acordeon">') == 2
    assert 'id="sync-actualizado"' in plantilla

    bloque_scripts = plantilla.split("{% block scripts %}", 1)[1]
    bloque_admin = bloque_scripts.split(
        "{% if usuario.rol == 'admin' %}", 1
    )[1].split("{% endif %}", 1)[0]
    assert "sincronizacion-configuracion.js" in bloque_admin
    assert '"/api/v1/sincronizacion/dbisam/estado"' in codigo
    assert "ultima_ejecucion" in codigo
    assert "incidencias_recientes" in codigo
    assert "conjunto.marca_agua" in codigo
    assert "replaceChildren" in codigo
    assert "innerHTML" not in codigo
    assert "if (datos.en_curso) programarConsulta(5000);" in codigo
    assert 'data-tour="config-sync-incidencias"' in plantilla
    assert "config-sync-incidencias" in tour
