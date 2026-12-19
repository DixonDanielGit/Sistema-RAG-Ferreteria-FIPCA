import re
from pathlib import Path

from starlette.requests import Request

from app.api.v1 import web
from app.services import chat_dbisam
from app.services.chat_intents import detectar


def _peticion(ruta: str = "/chat") -> Request:
    return Request(
        {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": ruta,
            "raw_path": ruta.encode("ascii"),
            "query_string": b"",
            "headers": [],
            "server": ("testserver", 80),
            "client": ("testclient", 50000),
        }
    )


def _usuario():
    return {
        "id": 1,
        "usuario": "vendedor",
        "rol": "ventas",
        "nombre": "Ada",
        "apellido": "Lovelace",
        "permisos": ["chat:consultar"],
        "debe_cambiar_clave": False,
    }


def test_chat_sin_sesion_redirige_al_login(monkeypatch):
    monkeypatch.setattr(web, "_sesion", lambda _request: None)

    respuesta = web.chat(_peticion())

    assert respuesta.status_code == 303
    assert respuesta.headers["location"] == "/login"


def test_chat_sin_permiso_redirige_al_dashboard(monkeypatch):
    usuario = _usuario()
    usuario["permisos"] = []
    monkeypatch.setattr(web, "_sesion", lambda _request: usuario)

    respuesta = web.chat(_peticion())

    assert respuesta.status_code == 303
    assert respuesta.headers["location"] == "/dashboard"


def test_chat_muestra_origen_dbisam_y_sugerencias_de_la_copia(
    monkeypatch, datos_chat_dbisam
):
    monkeypatch.setattr(web, "_sesion", lambda _request: _usuario())
    monkeypatch.setattr(
        web.deps, "puede_acceder_administrativa", lambda _usuario: False
    )

    respuesta = web.chat(_peticion())
    html = respuesta.body.decode("utf-8")

    assert respuesta.status_code == 200
    assert 'id="compositor-chat"' in html
    assert 'id="boton-modo-administrativo"' not in html
    assert "Consulta catálogo, existencias y ventas de la copia DBISAM." in html
    assert "Corte de la copia DBISAM:" in html
    assert "los productos agotados sí se pueden consultar" in html
    assert 'id="chat-mensajes"' in html
    assert 'id="chat-cargando"' in html
    assert 'id="chat-sin-resultados"' in html
    assert 'id="chat-error"' in html
    assert 'id="sugerencias-escritura-chat"' in html
    assert 'id="lista-sugerencias-escritura-chat"' in html
    assert 'aria-autocomplete="list"' in html
    assert "Preguntas que podrían ayudarte" in html
    assert 'id="panel-sesiones"' in html
    assert html.index('id="panel-sesiones"') < html.index(
        'class="chat__principal"'
    )
    assert 'id="abrir-sesiones"' in html
    assert 'aria-expanded="true"' in html
    assert 'aria-label="Ocultar historial de conversaciones"' in html
    assert 'id="boton-nueva-conversacion"' in html
    assert 'id="cuenta-sesiones"' in html
    assert 'id="busqueda-sesiones"' in html
    assert 'id="buscar-sesiones"' in html
    assert 'placeholder="Buscar conversación…"' in html
    assert "Seleccionar visibles" in html
    assert "Seleccionar todas las conversaciones visibles" in html
    assert 'class="chat__sesiones-nueva"' in html
    assert '<path d="M12 5v14M5 12h14" />' in html
    assert 'data-tour-start="chat"' in html
    assert "Copia DBISAM · solo lectura" in html
    assert "no como cero" in html
    assert "operaciones vigentes con detalle" in html
    assert re.search(r"no equivale al\s+dinero cobrado", html)
    assert "Ventas" in html
    assert "Ventas y mínimos aún no están habilitados" not in html
    assert "Preguntas sugeridas" in html
    assert 'id="boton-sugerencias-chat"' in html
    assert 'aria-expanded="false"' in html
    assert 'aria-controls="panel-sugerencias-chat"' in html
    assert 'id="chat-ir-abajo"' in html
    assert 'aria-label="Ir al mensaje más reciente"' in html
    assert re.search(
        r'<button\b[^>]*id="chat-ir-abajo"[^>]*\shidden(?:\s|>)',
        html,
        re.DOTALL,
    )
    assert re.search(
        r'<div\b[^>]*id="panel-sugerencias-chat"[^>]*\shidden(?:\s|>)',
        html,
        re.DOTALL,
    )
    assert html.index('id="chat-mensajes"') < html.index(
        'class="chat__sugerencias-pie"'
    )
    assert re.search(
        r"Puede eliminar mensajes individuales, seleccionar varios para eliminarlos"
        r"\s+o vaciar todos los mensajes de la conversación.",
        html,
    )
    assert 'id="seleccionar-mensajes-conversacion"' in html
    assert 'aria-controls="chat-mensajes"' in html
    assert 'id="barra-seleccion-mensajes"' in html
    assert 'id="cuenta-mensajes-seleccionados"' in html
    assert 'id="cancelar-seleccion-mensajes"' in html
    assert 'id="eliminar-mensajes-seleccionados"' in html
    assert re.search(
        r'<div\b[^>]*id="barra-seleccion-mensajes"[^>]*\shidden(?:\s|>)',
        html,
        re.DOTALL,
    )
    assert 'id="vaciar-mensajes-conversacion"' in html
    assert re.search(
        r'<button\b[^>]*id="vaciar-mensajes-conversacion"[^>]*\shidden(?:\s|>)',
        html,
        re.DOTALL,
    )
    assert "/static/vendor/chart.umd.min.js" in html
    assert "/static/js/graficas.js" in html
    assert "/static/js/chat.js" in html
    assert html.index("/static/vendor/chart.umd.min.js") < html.index(
        "/static/js/graficas.js"
    ) < html.index("/static/js/chat.js")
    assert "No se envió la consulta" not in html

    sugerencias = re.findall(r'data-chat-sugerencia="([^"]+)"', html)
    esperadas = chat_dbisam.preguntas_sugeridas()
    planas = [
        pregunta
        for categoria in esperadas
        for pregunta in categoria["preguntas"]
    ]
    assert sugerencias == planas
    assert len(sugerencias) == 46
    assert len(set(sugerencias)) == len(sugerencias)
    assert [categoria["nombre"] for categoria in esperadas] == [
        "Inventario",
        "Ventas",
        "Compras",
        "Por producto",
    ]
    assert [len(categoria["preguntas"]) for categoria in esperadas] == [
        9,
        15,
        14,
        8,
    ]
    assert "¿Cuánto se vendió el pasado mes?" in sugerencias
    assert "¿Cuánto se vendió los últimos 3 meses?" in sugerencias
    assert (
        "Necesito las ventas de tubos laminados del día 25/11/26"
        in sugerencias
    )
    assert html.count('class="chat__sugerencias-categoria"') == 4
    assert all(
        detectar(pregunta, datos_chat_dbisam["productos"])
        for pregunta in sugerencias
    )
    assert any("A-1" in pregunta for pregunta in sugerencias)
    assert any("vend" in pregunta.casefold() for pregunta in sugerencias)
    assert "agotados" not in " ".join(sugerencias).casefold()


def test_chat_muestra_error_claro_si_falta_la_copia(monkeypatch):
    monkeypatch.setattr(web, "_sesion", lambda _request: _usuario())
    monkeypatch.setattr(
        web.deps, "puede_acceder_administrativa", lambda _usuario: False
    )

    def sin_copia(**_kwargs):
        raise chat_dbisam.FuenteDBISAMNoDisponible(
            "Configure DBISAM_DATA_PATH y monte la copia."
        )

    monkeypatch.setattr(chat_dbisam, "preguntas_sugeridas", sin_copia)

    respuesta = web.chat(_peticion())
    html = respuesta.body.decode("utf-8")

    assert respuesta.status_code == 200
    assert "DBISAM no disponible" in html
    assert "No se pudo cargar la copia DBISAM" in html
    assert "Configure DBISAM_DATA_PATH" in html
    assert 'id="boton-sugerencias-chat"' not in html
    assert 'data-chat-sugerencia="' not in html


def test_chat_muestra_sugerencias_de_escritura(monkeypatch, datos_chat_dbisam):
    monkeypatch.setattr(web, "_sesion", lambda _request: _usuario())
    monkeypatch.setattr(
        web.deps, "puede_acceder_administrativa", lambda _usuario: False
    )

    respuesta = web.chat(_peticion())
    html = respuesta.body.decode("utf-8")

    assert respuesta.status_code == 200
    assert 'id="sugerencias-escritura-chat"' in html
    assert 'id="lista-sugerencias-escritura-chat"' in html
    assert 'aria-autocomplete="list"' in html
    assert "Escriba 3 caracteres para ver sugerencias" in html


def test_chat_incluye_categoria_administrativa_solo_con_permiso(
    monkeypatch, datos_chat_dbisam
):
    monkeypatch.setattr(web, "_sesion", lambda _request: _usuario())
    monkeypatch.setattr(
        web.deps, "puede_acceder_administrativa", lambda _usuario: True
    )

    respuesta = web.chat(_peticion())
    html = respuesta.body.decode("utf-8")

    assert respuesta.status_code == 200
    assert "Dame una lista de productos que se vendieron ayer" in html
    assert (
        "Dame una lista de productos que se vendieron entre ayer y hoy"
        in html
    )
    assert "Dame una lista de productos que se vendieron hoy" in html
    assert "Dame una lista de productos que se vendieron esta semana" in html
    assert "Dame una lista de productos que se vendieron este mes" in html
    assert "Dame una lista de productos que se vendieron el mes pasado" in html
    assert (
        "Dame una lista de productos que se vendieron los últimos 3 meses"
        in html
    )
    assert "Dame una lista de productos que se vendieron el año pasado" in html
    assert "8 ejemplos" in html
    assert html.count('class="chat__sugerencias-categoria"') == 5
    assert re.search(
        r'data-modo-preguntas="administrativo"[^>]*hidden',
        html,
    )
    assert 'data-modo-preguntas="estandar"' in html
    assert 'id="boton-modo-administrativo"' in html
    assert 'aria-label="Activar Modo Administrativo"' in html
    assert re.search(
        r'id="boton-modo-administrativo"[^>]*>\s*<svg',
        html,
    )
    assert 'aria-pressed="false"' in html


def test_chat_js_envia_estado_del_modo_administrativo():
    raiz = Path(__file__).resolve().parents[2]
    script = (raiz / "app" / "static" / "js" / "chat.js").read_text(
        encoding="utf-8"
    )

    assert 'id="boton-modo-administrativo"' in (
        (raiz / "templates" / "chat.html").read_text(encoding="utf-8")
    )
    assert "modo_administrativo: modoAdministrativoActivo" in script
    assert "modo_administrativo: Boolean(modoAdministrativo)" in script
    assert "establecerModoAdministrativo(activar)" in script
    assert "categoria.dataset.modoPreguntas" in script
    assert "categoria.hidden = !visible" in script


def test_chat_js_sugiere_preguntas_mientras_se_escribe():
    raiz = Path(__file__).resolve().parents[2]
    script = (raiz / "app" / "static" / "js" / "chat.js").read_text(
        encoding="utf-8"
    )

    assert "texto.length < 3" in script
    assert "coincidencias.slice(0, 4)" in script
    assert "if (categoria.hidden) return" in script
    assert "palabra.startsWith(termino)" in script
    assert "entrada.value = coincidencia.pregunta" in script
    assert "cerrarSugerenciasEscritura();" in script


def test_chat_js_vacia_entrada_al_cambiar_modo_administrativo():
    raiz = Path(__file__).resolve().parents[2]
    script = (raiz / "app" / "static" / "js" / "chat.js").read_text(
        encoding="utf-8"
    )
    manejador = script.split(
        'if (botonModoAdministrativo) {', 1
    )[1].split("function actualizarBotonSesiones", 1)[0]

    assert 'entrada.value = "";' in manejador
    assert "actualizarEntrada();" in manejador
    assert "preguntaAdministrativaPrecargada" not in script


def test_chat_js_conserva_modo_administrativo_al_recargar():
    raiz = Path(__file__).resolve().parents[2]
    script = (raiz / "app" / "static" / "js" / "chat.js").read_text(
        encoding="utf-8"
    )

    assert '"fipca-chat-modo-administrativo"' in script
    assert (
        'window.sessionStorage.getItem("fipca-chat-modo-administrativo")'
        in script
    )
    assert (
        "establecerModoAdministrativo(leerModoAdministrativoGuardado())"
        in script
    )
    assert "window.sessionStorage.setItem(" in script
    assert "window.sessionStorage.removeItem(" in script


def test_chat_redirige_al_perfil_si_el_cambio_de_clave_es_obligatorio(
    monkeypatch,
):
    monkeypatch.setattr(
        web,
        "_sesion",
        lambda _request: {"id": 1, "debe_cambiar_clave": True},
    )

    respuesta = web.chat(_peticion())

    assert respuesta.status_code == 303
    assert respuesta.headers["location"] == "/configuracion?seccion=seguridad"


def test_chat_js_solo_ofrece_excel_en_respuestas_exportables():
    raiz = Path(__file__).resolve().parents[2]
    script = (raiz / "app" / "static" / "js" / "chat.js").read_text(
        encoding="utf-8"
    )

    assert 'mensaje.exportacion_disponible && preguntaAsociada' in script
    assert '"/api/v1/chat/exportaciones/xlsx"' in script
    assert 'boton.textContent = "Descargar Excel"' in script
    assert 'enlace.download = "reporte-chat.xlsx"' in script
    assert 'mensaje.estadisticas_disponibles && preguntaAsociada' not in script
    assert "/api/v1/chat/estadisticas" not in script
    assert "Generar estadísticas" not in script


def test_chat_cierra_sugerencias_al_seleccionar_y_enviar():
    raiz = Path(__file__).resolve().parents[2]
    script = (raiz / "app" / "static" / "js" / "chat.js").read_text(
        encoding="utf-8"
    )
    seleccion = script.split(
        'document.querySelectorAll("[data-chat-sugerencia]")', 1
    )[1].split("async function iniciarChat()", 1)[0]
    envio = script.split("async function enviarPregunta()", 1)[1].split(
        "entrada.addEventListener", 1
    )[0]

    assert "establecerSugerenciasAbiertas(false)" in seleccion
    assert "establecerSugerenciasAbiertas(false)" in envio


def test_chat_cancelara_la_espera_si_la_consulta_no_responde():
    raiz = Path(__file__).resolve().parents[2]
    script_chat = (raiz / "app" / "static" / "js" / "chat.js").read_text(
        encoding="utf-8"
    )
    script_comun = (raiz / "app" / "static" / "js" / "comun.js").read_text(
        encoding="utf-8"
    )

    assert "timeoutMs: 120000" in script_chat
    assert "new window.AbortController()" in script_comun
    assert "controlador.abort()" in script_comun
    assert "controlador.signal.aborted" in script_comun
    assert "actualice la conversación" in script_comun
