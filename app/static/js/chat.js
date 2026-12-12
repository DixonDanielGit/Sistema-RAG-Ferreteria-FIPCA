(function () {
  "use strict";

  var compositor = document.getElementById("compositor-chat");
  var entrada = document.getElementById("entrada-chat");
  var botonModoAdministrativo = document.getElementById(
    "boton-modo-administrativo"
  );
  var botonEnviar = document.getElementById("boton-enviar-chat");
  var estado = document.getElementById("estado-chat");
  var contador = document.getElementById("contador-chat");
  var panelSesiones = document.getElementById("panel-sesiones");
  var chatInterfaz = panelSesiones
    ? panelSesiones.closest(".chat")
    : null;
  var botonAbrirSesiones = document.getElementById("abrir-sesiones");
  var botonCerrarSesiones = document.getElementById("cerrar-sesiones");
  var veloSesiones = document.querySelector(".chat__sesiones-velo");
  var escritorio = window.matchMedia("(min-width: 901px)");
  var accionesSesiones = document.getElementById("acciones-sesiones");
  var seleccionarTodasSesiones = document.getElementById(
    "seleccionar-todas-sesiones"
  );
  var botonEliminarSeleccionadas = document.getElementById(
    "eliminar-seleccionadas"
  );
  var estadoSesiones = document.getElementById("estado-sesiones");
  var entradaBusquedaSesiones = document.getElementById("buscar-sesiones");
  var busquedaSesiones = document.getElementById("busqueda-sesiones");
  var cuentaSesiones = document.getElementById("cuenta-sesiones");
  var botonNuevaConversacion = document.getElementById(
    "boton-nueva-conversacion"
  );
  var botonVaciarMensajes = document.getElementById(
    "vaciar-mensajes-conversacion"
  );
  var botonSeleccionarMensajes = document.getElementById(
    "seleccionar-mensajes-conversacion"
  );
  var barraSeleccionMensajes = document.getElementById(
    "barra-seleccion-mensajes"
  );
  var cuentaMensajesSeleccionados = document.getElementById(
    "cuenta-mensajes-seleccionados"
  );
  var botonCancelarSeleccionMensajes = document.getElementById(
    "cancelar-seleccion-mensajes"
  );
  var botonEliminarMensajesSeleccionados = document.getElementById(
    "eliminar-mensajes-seleccionados"
  );
  var hilo = document.querySelector(".chat__hilo");
  var botonIrAbajo = document.getElementById("chat-ir-abajo");
  var chatVacio = document.getElementById("chat-vacio");
  var chatMensajes = document.getElementById("chat-mensajes");
  var botonSugerencias = document.getElementById("boton-sugerencias-chat");
  var panelSugerencias = document.getElementById("panel-sugerencias-chat");
  var panelSugerenciasEscritura = document.getElementById(
    "sugerencias-escritura-chat"
  );
  var listaSugerenciasEscritura = document.getElementById(
    "lista-sugerencias-escritura-chat"
  );
  var estadoSugerenciasEscritura = document.getElementById(
    "estado-sugerencias-escritura-chat"
  );
  var chatCargando = document.getElementById("chat-cargando");
  var chatError = document.getElementById("chat-error");
  var conversacionActiva = null;
  var inicializacionChat = null;
  var enviando = false;
  var eliminandoConversaciones = false;
  var eliminandoMensajes = Object.create(null);
  var eliminandoMensajesSeleccionados = false;
  var vaciandoMensajes = false;
  var seleccionandoMensajes = false;
  var modoAdministrativoActivo = false;
  var errorAlRestaurarModoAdministrativo = false;
  var mensajesSeleccionados = Object.create(null);
  var temporizadoresCopiar = new WeakMap();
  var conversacionesHistorial = [];
  var seleccionadasSesiones = Object.create(null);

  if (
    !compositor ||
    !entrada ||
    !botonEnviar ||
    !estado ||
    !contador ||
    !chatMensajes
  ) {
    return;
  }

  function mostrarEstadoMensaje(texto, esError) {
    estado.textContent = texto;
    estado.hidden = !texto;
    estado.classList.toggle("fipca-campo__error", Boolean(esError));
  }

  var palabrasIgnoradasSugerencias = {
    a: true,
    al: true,
    como: true,
    cual: true,
    cuales: true,
    con: true,
    de: true,
    del: true,
    dame: true,
    donde: true,
    el: true,
    en: true,
    es: true,
    esta: true,
    hay: true,
    la: true,
    las: true,
    lo: true,
    los: true,
    me: true,
    mi: true,
    necesito: true,
    para: true,
    por: true,
    que: true,
    se: true,
    su: true,
    un: true,
    una: true,
    y: true,
  };

  function normalizarSugerencia(texto) {
    return texto
      .toLowerCase()
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .replace(/[^a-z0-9]+/g, " ")
      .trim();
  }

  function claveTerminoSugerencia(termino) {
    if (/^(vend|venta)/.test(termino)) return "venta";
    if (/^(producto|articulo)/.test(termino)) return "producto";
    if (/^(existencia|stock)/.test(termino)) return "stock";
    if (/^(precio|cuest)/.test(termino)) return "precio";
    return termino;
  }

  function cerrarSugerenciasEscritura() {
    if (!panelSugerenciasEscritura || !listaSugerenciasEscritura) return;
    panelSugerenciasEscritura.hidden = true;
    entrada.setAttribute("aria-expanded", "false");
    listaSugerenciasEscritura.replaceChildren();
    if (estadoSugerenciasEscritura) {
      estadoSugerenciasEscritura.textContent = "";
    }
  }

  function actualizarSugerenciasEscritura() {
    if (!panelSugerenciasEscritura || !listaSugerenciasEscritura) return;
    var texto = entrada.value.trim();
    if (enviando || texto.length < 3) {
      cerrarSugerenciasEscritura();
      return;
    }
    var palabrasEntrada = normalizarSugerencia(texto)
      .split(/\s+/)
      .filter(function (termino) {
        return termino.length >= 3;
      });
    var terminos = palabrasEntrada
      .filter(function (termino) {
        return !palabrasIgnoradasSugerencias[termino];
      })
      .map(claveTerminoSugerencia);
    if (!terminos.length) {
      var terminoFinal = palabrasEntrada[palabrasEntrada.length - 1];
      if (terminoFinal) {
        terminos = [claveTerminoSugerencia(terminoFinal)];
      } else {
        cerrarSugerenciasEscritura();
        return;
      }
    }

    var coincidencias = [];
    var indice = 0;
    document
      .querySelectorAll("[data-modo-preguntas]")
      .forEach(function (categoria) {
        if (categoria.hidden) return;
        categoria
          .querySelectorAll("[data-chat-sugerencia]")
          .forEach(function (boton) {
            var pregunta = boton.dataset.chatSugerencia || "";
            var palabrasPregunta = new Set(
              normalizarSugerencia(pregunta)
                .split(/\s+/)
                .filter(function (termino) {
                  return termino.length >= 3;
                })
                .map(claveTerminoSugerencia)
            );
            var puntaje = terminos.reduce(function (total, termino) {
              var coincide = Array.from(palabrasPregunta).some(
                function (palabra) {
                  return (
                    palabra === termino ||
                    palabra.startsWith(termino) ||
                    termino.startsWith(palabra)
                  );
                }
              );
              return (
                total +
                (coincide
                  ? termino.length >= 5
                    ? 2
                    : 1
                  : 0)
              );
            }, 0);
            if (puntaje) {
              coincidencias.push({
                pregunta: pregunta,
                puntaje: puntaje,
                indice: indice,
              });
            }
            indice += 1;
          });
      });

    coincidencias.sort(function (a, b) {
      return b.puntaje - a.puntaje || a.indice - b.indice;
    });
    var preguntas = coincidencias.slice(0, 4);
    if (!preguntas.length) {
      cerrarSugerenciasEscritura();
      return;
    }

    listaSugerenciasEscritura.replaceChildren();
    preguntas.forEach(function (coincidencia) {
      var opcion = document.createElement("button");
      opcion.className = "chat__sugerencia-escritura-opcion";
      opcion.type = "button";
      opcion.textContent = coincidencia.pregunta;
      opcion.addEventListener("click", function () {
        entrada.value = coincidencia.pregunta;
        actualizarEntrada();
        cerrarSugerenciasEscritura();
        entrada.focus();
      });
      listaSugerenciasEscritura.appendChild(opcion);
    });
    panelSugerenciasEscritura.hidden = false;
    entrada.setAttribute("aria-expanded", "true");
    if (estadoSugerenciasEscritura) {
      estadoSugerenciasEscritura.textContent =
        preguntas.length +
        (preguntas.length === 1
          ? " pregunta sugerida."
          : " preguntas sugeridas.");
    }
  }

  function leerModoAdministrativoGuardado() {
    if (!botonModoAdministrativo) return false;
    try {
      return (
        window.sessionStorage.getItem("fipca-chat-modo-administrativo") ===
        "true"
      );
    } catch (error) {
      errorAlRestaurarModoAdministrativo = true;
      return false;
    }
  }

  function guardarModoAdministrativo(activo) {
    try {
      if (activo) {
        window.sessionStorage.setItem(
          "fipca-chat-modo-administrativo",
          "true"
        );
      } else {
        window.sessionStorage.removeItem("fipca-chat-modo-administrativo");
      }
    } catch (error) {
      mostrarEstadoMensaje(
        "No se pudo guardar el modo Administrativo; el cambio no se " +
          "mantendrá al recargar.",
        true
      );
    }
  }

  function actualizarEntrada() {
    botonEnviar.disabled = !entrada.value.trim() || enviando;
    if (botonModoAdministrativo) {
      botonModoAdministrativo.disabled = enviando;
    }
    contador.textContent = entrada.value.length + " / 500";
    mostrarEstadoMensaje("", false);
    entrada.style.height = "auto";
    entrada.style.height = Math.min(entrada.scrollHeight, 150) + "px";
    actualizarPosicionControlesFlotantes();
    actualizarSugerenciasEscritura();
  }

  function establecerModoAdministrativo(activo) {
    modoAdministrativoActivo = activo;
    if (botonModoAdministrativo) {
      var descripcion = activo
        ? "Desactivar Modo Administrativo. Las sugerencias y consultas se limitarán a Administración."
        : "Activar Modo Administrativo. Exporta ventas por fecha, mes o año.";
      botonModoAdministrativo.setAttribute("aria-pressed", String(activo));
      botonModoAdministrativo.setAttribute(
        "aria-label",
        activo
          ? "Desactivar Modo Administrativo"
          : "Activar Modo Administrativo"
      );
      botonModoAdministrativo.title = descripcion;
      botonModoAdministrativo.classList.toggle(
        "chat__modo-administrativo-boton--activo",
        activo
      );
    }
    actualizarSugerenciasModo();
  }

  function actualizarSugerenciasModo() {
    if (!panelSugerencias) {
      actualizarSugerenciasEscritura();
      return;
    }
    var modoVisible = modoAdministrativoActivo
      ? "administrativo"
      : "estandar";
    var tieneSugerenciasVisibles = false;
    panelSugerencias
      .querySelectorAll("[data-modo-preguntas]")
      .forEach(function (categoria) {
        var visible = categoria.dataset.modoPreguntas === modoVisible;
        categoria.hidden = !visible;
        if (visible) {
          tieneSugerenciasVisibles = true;
        } else {
          categoria.open = false;
        }
      });
    if (botonSugerencias) {
      botonSugerencias.hidden = !tieneSugerenciasVisibles;
      if (!tieneSugerenciasVisibles) {
        establecerSugerenciasAbiertas(false);
      }
    }
    actualizarSugerenciasEscritura();
  }

  function actualizarPosicionControlesFlotantes() {
    if (!chatInterfaz || !compositor) return;
    var alturaBarra =
      barraSeleccionMensajes && !barraSeleccionMensajes.hidden
        ? barraSeleccionMensajes.offsetHeight
        : 0;
    chatInterfaz.style.setProperty(
      "--chat-flotantes-abajo",
      compositor.offsetHeight + alturaBarra + 12 + "px"
    );
  }

  entrada.addEventListener("input", actualizarEntrada);
  actualizarPosicionControlesFlotantes();

  if (botonModoAdministrativo) {
    botonModoAdministrativo.addEventListener("click", function () {
      var activar =
        botonModoAdministrativo.getAttribute("aria-pressed") !== "true";
      entrada.value = "";
      establecerModoAdministrativo(activar);
      actualizarEntrada();
      guardarModoAdministrativo(activar);
      if (activar) entrada.focus();
    });
  }

  function actualizarBotonSesiones(abierto) {
    if (!botonAbrirSesiones) return;
    var etiqueta = abierto
      ? "Ocultar historial de conversaciones"
      : "Mostrar historial de conversaciones";
    botonAbrirSesiones.setAttribute("aria-expanded", String(abierto));
    botonAbrirSesiones.setAttribute("aria-label", etiqueta);
    botonAbrirSesiones.title = etiqueta;
  }

  function sincronizarPanelSesiones() {
    if (
      !panelSesiones ||
      !chatInterfaz ||
      !botonAbrirSesiones ||
      !veloSesiones
    ) {
      return;
    }
    panelSesiones.dataset.abierto = "false";
    veloSesiones.hidden = true;

    if (escritorio.matches) {
      actualizarBotonSesiones(
        !chatInterfaz.classList.contains("chat--sin-sesiones")
      );
      return;
    }

    chatInterfaz.classList.remove("chat--sin-sesiones");
    actualizarBotonSesiones(false);
  }

  function establecerPanelSesiones(abierto) {
    if (
      !panelSesiones ||
      !chatInterfaz ||
      !botonAbrirSesiones ||
      !veloSesiones
    ) {
      return;
    }

    if (escritorio.matches) {
      chatInterfaz.classList.toggle("chat--sin-sesiones", !abierto);
      panelSesiones.dataset.abierto = "false";
      veloSesiones.hidden = true;
    } else {
      chatInterfaz.classList.remove("chat--sin-sesiones");
      panelSesiones.dataset.abierto = abierto ? "true" : "false";
      veloSesiones.hidden = !abierto;
    }
    actualizarBotonSesiones(abierto);
    if (abierto && !escritorio.matches && botonCerrarSesiones) {
      botonCerrarSesiones.focus();
    }
    if (!abierto) botonAbrirSesiones.focus();
  }

  sincronizarPanelSesiones();
  if (escritorio.addEventListener) {
    escritorio.addEventListener("change", sincronizarPanelSesiones);
  } else if (escritorio.addListener) {
    escritorio.addListener(sincronizarPanelSesiones);
  }

  if (botonAbrirSesiones) {
    botonAbrirSesiones.addEventListener("click", async function () {
      if (!chatInterfaz) return;
      var abrir =
        !escritorio.matches ||
        chatInterfaz.classList.contains("chat--sin-sesiones");
      establecerPanelSesiones(abrir);
      if (!abrir) return;
      if (inicializacionChat) await inicializacionChat;
      cargarConversaciones();
    });
  }

  document.querySelectorAll("[data-cerrar-sesiones]").forEach(function (boton) {
    boton.addEventListener("click", function () {
      establecerPanelSesiones(false);
    });
  });

  document.addEventListener("keydown", function (evento) {
    if (
      evento.key === "Escape" &&
      panelSesiones &&
      panelSesiones.dataset.abierto === "true"
    ) {
      establecerPanelSesiones(false);
    }
  });

  function listaSesiones() {
    return panelSesiones
      ? panelSesiones.querySelector(".chat__sesiones-lista")
      : null;
  }

  function mostrarEstadoSesiones(mensaje, esError) {
    if (!estadoSesiones) return;
    estadoSesiones.textContent = mensaje;
    estadoSesiones.hidden = !mensaje;
    estadoSesiones.classList.toggle("fipca-campo__error", Boolean(esError));
  }

  function normalizarSesion(texto) {
    return String(texto || "")
      .toLowerCase()
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "");
  }

  var formatoHoraMensaje = new Intl.DateTimeFormat("es-VE", {
    hour: "numeric",
    minute: "2-digit",
    hour12: true,
  });

  function claveFechaLocal(fecha) {
    return [
      fecha.getFullYear(),
      String(fecha.getMonth() + 1).padStart(2, "0"),
      String(fecha.getDate()).padStart(2, "0"),
    ].join("-");
  }

  function claveFechaSesion(valor) {
    if (!valor) return "0000-00-00";
    var fecha = new Date(valor);
    if (isNaN(fecha.getTime())) return "0000-00-00";
    return claveFechaLocal(fecha);
  }

  function etiquetaFechaSesion(clave) {
    if (clave === "0000-00-00") return "Fecha desconocida";

    var partes = clave.split("-");
    var fecha = new Date(
      Number(partes[0]),
      Number(partes[1]) - 1,
      Number(partes[2])
    );
    var hoy = new Date();
    hoy.setHours(0, 0, 0, 0);
    var ayer = new Date(hoy);
    ayer.setDate(ayer.getDate() - 1);
    var claveHoy = claveFechaLocal(hoy);
    var claveAyer = claveFechaLocal(ayer);

    if (clave === claveHoy) return "Hoy";
    if (clave === claveAyer) return "Ayer";
    return fecha.toLocaleDateString("es-ES", {
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
    });
  }

  function crearSeparadorFecha(clave) {
    var separador = document.createElement("p");
    separador.className = "chat__separador-dia";
    var etiqueta = document.createElement("span");
    etiqueta.textContent = etiquetaFechaSesion(clave);
    separador.appendChild(etiqueta);
    return separador;
  }

  function limpiarSeparadoresFecha() {
    chatMensajes
      .querySelectorAll(".chat__separador-dia")
      .forEach(function (separador) {
        var siguiente = separador.nextElementSibling;
        if (!siguiente || !siguiente.classList.contains("chat__mensaje")) {
          separador.remove();
        }
      });
  }

  function agregarMensajeLista(texto) {
    var lista = listaSesiones();
    if (!lista) return;
    var mensaje = document.createElement("li");
    mensaje.className = "chat__sesiones-nota";
    mensaje.textContent = texto;
    lista.appendChild(mensaje);
  }

  function actualizarSeleccionLote() {
    var lista = listaSesiones();
    if (!lista) return;

    var casillas = Array.prototype.slice.call(
      lista.querySelectorAll("[data-seleccionar-conversacion]")
    );
    var seleccionadasVisibles = 0;
    casillas.forEach(function (casilla) {
      if (casilla.checked) seleccionadasVisibles += 1;
    });

    if (seleccionarTodasSesiones) {
      seleccionarTodasSesiones.checked =
        casillas.length > 0 && seleccionadasVisibles === casillas.length;
      seleccionarTodasSesiones.indeterminate =
        seleccionadasVisibles > 0 &&
        seleccionadasVisibles < casillas.length;
    }
    if (botonEliminarSeleccionadas) {
      var cantidadSeleccionadas = Object.keys(seleccionadasSesiones).length;
      botonEliminarSeleccionadas.disabled =
        cantidadSeleccionadas === 0 || eliminandoConversaciones;
      botonEliminarSeleccionadas.textContent = cantidadSeleccionadas
        ? "Eliminar seleccionadas (" + cantidadSeleccionadas + ")"
        : "Eliminar seleccionadas";
    }
  }

  function actualizarSesionActiva() {
    var lista = listaSesiones();
    if (!lista) return;
    lista.querySelectorAll(".chat__sesiones-item").forEach(function (item) {
      var boton = item.querySelector(".chat__sesion");
      if (!boton) return;
      if (Number(item.dataset.idConversacion) === Number(conversacionActiva)) {
        boton.setAttribute("aria-current", "true");
      } else {
        boton.removeAttribute("aria-current");
      }
    });
  }

  function pintarConversaciones() {
    var lista = listaSesiones();
    if (!lista) return;
    lista.replaceChildren();

    var total = conversacionesHistorial.length;
    if (cuentaSesiones) {
      cuentaSesiones.textContent =
        total + (total === 1 ? " conversación" : " conversaciones");
    }
    if (busquedaSesiones) busquedaSesiones.hidden = total === 0;
    if (accionesSesiones) accionesSesiones.hidden = total === 0;

    if (!total) {
      if (entradaBusquedaSesiones) entradaBusquedaSesiones.value = "";
      agregarMensajeLista("Aún no hay conversaciones guardadas.");
      actualizarSeleccionLote();
      return;
    }

    var consulta = normalizarSesion(
      entradaBusquedaSesiones ? entradaBusquedaSesiones.value.trim() : ""
    );
    var filtradas = conversacionesHistorial.filter(function (conversacion) {
      return normalizarSesion(conversacion.titulo).indexOf(consulta) !== -1;
    });
    if (!filtradas.length) {
      agregarMensajeLista("No hay conversaciones que coincidan con la búsqueda.");
      actualizarSeleccionLote();
      return;
    }

    var grupos = Object.create(null);
    filtradas.forEach(function (conversacion) {
      var fecha = conversacion.actualizada_en || conversacion.creada_en;
      var clave = claveFechaSesion(fecha);
      if (!grupos[clave]) grupos[clave] = [];
      grupos[clave].push(conversacion);
    });

    var claves = Object.keys(grupos).sort(function (a, b) {
      if (a === "0000-00-00") return 1;
      if (b === "0000-00-00") return -1;
      return b.localeCompare(a);
    });
    var hoy = claveFechaSesion(new Date());
    var ayer = new Date();
    ayer.setDate(ayer.getDate() - 1);
    var claveAyer = claveFechaSesion(ayer);

    claves.forEach(function (clave) {
      var conversaciones = grupos[clave];
      var grupo = document.createElement("li");
      grupo.className = "chat__sesiones-grupo";

      var acordeon = document.createElement("details");
      acordeon.className = "fuentes__grupo";
      acordeon.open = Boolean(
        consulta ||
          clave === hoy ||
          clave === claveAyer ||
          conversaciones.some(function (conversacion) {
            return (
              Number(conversacion.id_conversacion) ===
              Number(conversacionActiva)
            );
          })
      );

      var resumen = document.createElement("summary");
      resumen.className = "fuentes__grupo-titulo";
      resumen.textContent =
        etiquetaFechaSesion(clave) + " (" + conversaciones.length + ")";
      acordeon.appendChild(resumen);

      var listaGrupo = document.createElement("ul");
      listaGrupo.className = "fuentes__lista-grupo";
      conversaciones.forEach(function (conversacion) {
        var item = document.createElement("li");
        item.className = "chat__sesiones-item";
        item.dataset.idConversacion = String(conversacion.id_conversacion);

        var etiquetaSeleccion = document.createElement("label");
        etiquetaSeleccion.className = "chat__sesion-seleccion";
        var casilla = document.createElement("input");
        casilla.type = "checkbox";
        casilla.checked = Boolean(
          seleccionadasSesiones[String(conversacion.id_conversacion)]
        );
        casilla.setAttribute(
          "aria-label",
          "Seleccionar conversación: " + conversacion.titulo
        );
        casilla.setAttribute("data-seleccionar-conversacion", "");
        casilla.addEventListener("change", function () {
          var id = String(conversacion.id_conversacion);
          if (casilla.checked) seleccionadasSesiones[id] = true;
          else delete seleccionadasSesiones[id];
          actualizarSeleccionLote();
        });
        etiquetaSeleccion.appendChild(casilla);

        var boton = document.createElement("button");
        boton.type = "button";
        boton.className = "chat__sesion";
        var tituloCompleto = String(conversacion.titulo || "");
        var caracteresTitulo = Array.from(tituloCompleto);
        boton.textContent =
          caracteresTitulo.length > 20
            ? caracteresTitulo.slice(0, 20).join("") + "..."
            : tituloCompleto;
        boton.title = tituloCompleto;
        boton.setAttribute(
          "aria-label",
          "Abrir conversación: " + tituloCompleto
        );
        boton.addEventListener("click", async function () {
          if (inicializacionChat) await inicializacionChat;
          await cargarConversacion(conversacion.id_conversacion);
        });

        var botonEliminar = document.createElement("button");
        botonEliminar.type = "button";
        botonEliminar.className = "chat__sesion-eliminar";
        botonEliminar.setAttribute(
          "aria-label",
          "Eliminar conversación: " + conversacion.titulo
        );
        botonEliminar.title = "Eliminar conversación";
        var icono = document.createElementNS(
          "http://www.w3.org/2000/svg",
          "svg"
        );
        icono.setAttribute("viewBox", "0 0 24 24");
        icono.setAttribute("fill", "none");
        icono.setAttribute("stroke", "currentColor");
        icono.setAttribute("stroke-width", "1.8");
        icono.setAttribute("stroke-linecap", "round");
        icono.setAttribute("stroke-linejoin", "round");
        icono.setAttribute("aria-hidden", "true");
        var trazo = document.createElementNS(
          "http://www.w3.org/2000/svg",
          "path"
        );
        trazo.setAttribute(
          "d",
          "M4 7h16M10 11v6m4-6v6M5 7l1 14h12l1-14M9 7V4h6v3"
        );
        icono.appendChild(trazo);
        botonEliminar.appendChild(icono);
        botonEliminar.addEventListener("click", function () {
          eliminarConversaciones(
            [conversacion.id_conversacion],
            conversacion.titulo
          );
        });

        item.appendChild(etiquetaSeleccion);
        item.appendChild(boton);
        item.appendChild(botonEliminar);
        listaGrupo.appendChild(item);
      });

      acordeon.appendChild(listaGrupo);
      grupo.appendChild(acordeon);
      lista.appendChild(grupo);
    });

    actualizarSeleccionLote();
    actualizarSesionActiva();
  }

  async function cargarConversaciones() {
    var lista = listaSesiones();
    if (!lista) return null;
    lista.replaceChildren();
    if (cuentaSesiones) cuentaSesiones.textContent = "Cargando…";
    if (busquedaSesiones) busquedaSesiones.hidden = true;
    var indicadorCarga = document.createElement("li");
    indicadorCarga.className = "chat__sesiones-nota";
    indicadorCarga.textContent = "Cargando conversaciones…";
    lista.appendChild(indicadorCarga);
    mostrarEstadoSesiones("", false);
    if (accionesSesiones) accionesSesiones.hidden = true;

    try {
      var datos = await Fipca.pedir("/api/v1/chat/conversaciones");
      if (!Array.isArray(datos.conversaciones)) {
        throw new Error("La respuesta del historial no es valida");
      }
      conversacionesHistorial = datos.conversaciones;
      var idsDisponibles = Object.create(null);
      conversacionesHistorial.forEach(function (conversacion) {
        idsDisponibles[String(conversacion.id_conversacion)] = true;
      });
      Object.keys(seleccionadasSesiones).forEach(function (id) {
        if (!idsDisponibles[id]) delete seleccionadasSesiones[id];
      });
      pintarConversaciones();
      return conversacionesHistorial;
    } catch (error) {
      conversacionesHistorial = [];
      lista.replaceChildren();
      if (cuentaSesiones) cuentaSesiones.textContent = "No disponible";
      if (busquedaSesiones) busquedaSesiones.hidden = true;
      if (accionesSesiones) accionesSesiones.hidden = true;
      var fallo = document.createElement("li");
      fallo.className = "chat__sesiones-nota";
      fallo.textContent = "No se pudo cargar el historial.";
      lista.appendChild(fallo);
      mostrarEstadoSesiones(
        "No se pudo cargar el historial. Intente actualizarlo de nuevo.",
        true
      );
      return null;
    }
  }

  if (entradaBusquedaSesiones) {
    entradaBusquedaSesiones.addEventListener("input", pintarConversaciones);
  }

  function mostrarConversacion() {
    if (chatVacio) chatVacio.hidden = true;
    chatMensajes.hidden = false;
    actualizarAccionesMensajes();
    if (hilo) hilo.scrollTop = hilo.scrollHeight;
    actualizarBotonIrAbajo();
  }

  function actualizarBotonIrAbajo() {
    if (!botonIrAbajo || !hilo) return;
    var distanciaAlFinal = hilo.scrollHeight - hilo.scrollTop - hilo.clientHeight;
    botonIrAbajo.hidden =
      chatMensajes.hidden || distanciaAlFinal <= 120;
  }

  if (hilo) {
    hilo.addEventListener("scroll", actualizarBotonIrAbajo, { passive: true });
    window.addEventListener("resize", function () {
      actualizarBotonIrAbajo();
      actualizarPosicionControlesFlotantes();
    });
  }

  if (botonIrAbajo) {
    botonIrAbajo.addEventListener("click", function () {
      if (!hilo) return;
      hilo.scrollTop = hilo.scrollHeight;
      actualizarBotonIrAbajo();
    });
  }

  function actualizarAccionesMensajes() {
    var hayMensajes = Boolean(chatMensajes.querySelector(".chat__mensaje"));
    var hayMensajesSeleccionables = Boolean(
      chatMensajes.querySelector(".chat__mensaje-seleccion-casilla")
    );
    if (botonVaciarMensajes) {
      botonVaciarMensajes.hidden =
        !conversacionActiva || !hayMensajes || seleccionandoMensajes;
    }
    if (botonSeleccionarMensajes) {
      botonSeleccionarMensajes.hidden =
        !conversacionActiva ||
        !hayMensajesSeleccionables ||
        seleccionandoMensajes;
      botonSeleccionarMensajes.setAttribute(
        "aria-pressed",
        String(seleccionandoMensajes)
      );
    }
  }

  function idsMensajesSeleccionados() {
    return Object.keys(mensajesSeleccionados)
      .map(Number)
      .filter(function (id) {
        return Number.isSafeInteger(id) && id > 0;
      });
  }

  function actualizarEstadoSeleccionMensajes() {
    var cantidad = idsMensajesSeleccionados().length;
    if (cuentaMensajesSeleccionados) {
      cuentaMensajesSeleccionados.textContent =
        cantidad +
        (cantidad === 1
          ? " mensaje seleccionado"
          : " mensajes seleccionados");
    }
    if (botonEliminarMensajesSeleccionados) {
      botonEliminarMensajesSeleccionados.disabled =
        cantidad === 0 || eliminandoMensajesSeleccionados;
    }
    if (botonCancelarSeleccionMensajes) {
      botonCancelarSeleccionMensajes.disabled =
        eliminandoMensajesSeleccionados;
    }
    chatMensajes
      .querySelectorAll(".chat__mensaje-seleccion-casilla")
      .forEach(function (casilla) {
        casilla.disabled = eliminandoMensajesSeleccionados;
      });
  }

  function establecerModoSeleccionMensajes(activar, devolverFoco) {
    if (
      activar &&
      !chatMensajes.querySelector(".chat__mensaje-seleccion-casilla")
    ) {
      return;
    }
    seleccionandoMensajes = Boolean(activar);
    if (!seleccionandoMensajes) {
      mensajesSeleccionados = Object.create(null);
    }
    if (chatInterfaz) {
      chatInterfaz.classList.toggle(
        "chat--seleccionando-mensajes",
        seleccionandoMensajes
      );
    }
    if (barraSeleccionMensajes) {
      barraSeleccionMensajes.hidden = !seleccionandoMensajes;
    }
    actualizarPosicionControlesFlotantes();
    chatMensajes
      .querySelectorAll(".chat__mensaje-seleccion-casilla")
      .forEach(function (casilla) {
        casilla.checked =
          seleccionandoMensajes && mensajesSeleccionados[casilla.value] === true;
        var articulo = casilla.closest(".chat__mensaje");
        if (articulo) {
          articulo.classList.toggle(
            "chat__mensaje--seleccionado",
            casilla.checked
          );
        }
      });
    actualizarAccionesMensajes();
    actualizarEstadoSeleccionMensajes();
    if (seleccionandoMensajes) {
      var primeraCasilla = chatMensajes.querySelector(
        ".chat__mensaje-seleccion-casilla"
      );
      if (primeraCasilla) primeraCasilla.focus();
    } else if (
      devolverFoco &&
      botonSeleccionarMensajes &&
      !botonSeleccionarMensajes.hidden
    ) {
      botonSeleccionarMensajes.focus();
    }
  }

  function establecerSugerenciasAbiertas(abiertas) {
    if (!botonSugerencias || !panelSugerencias) return;
    panelSugerencias.hidden = !abiertas;
    botonSugerencias.setAttribute("aria-expanded", abiertas ? "true" : "false");
  }

  function establecerEstadoExportacion(elemento, texto, esError) {
    elemento.textContent = texto;
    elemento.hidden = !texto;
    elemento.setAttribute("role", esError ? "alert" : "status");
    elemento.setAttribute("aria-live", esError ? "assertive" : "polite");
    elemento.classList.toggle("fipca-campo__error", Boolean(esError));
  }

  var coloresGraficos = window.FipcaGraficas.colores;
  var formatoGrafico = new Intl.NumberFormat("es-VE");
  var formatoPorcentajeGrafico = new Intl.NumberFormat("es-VE", {
    style: "percent",
    maximumFractionDigits: 1,
  });

  function agregarLeyendaGrafico(figura, elementos, alternar) {
    if (!elementos.length) return;
    var leyenda = document.createElement("ul");
    leyenda.className = "chat__grafico-leyenda";
    elementos.forEach(function (elemento, indice) {
      var fila = document.createElement("li");
      var boton = document.createElement("button");
      boton.type = "button";
      boton.className = "chat__grafico-leyenda-control";
      boton.setAttribute("aria-pressed", "true");

      var muestra = document.createElement("span");
      muestra.className = "chat__grafico-muestra";
      muestra.style.backgroundColor = elemento.color;
      muestra.setAttribute("aria-hidden", "true");
      var texto = document.createElement("span");
      texto.textContent = elemento.texto;
      boton.append(muestra, texto);
      boton.addEventListener("click", function () {
        var visible = boton.getAttribute("aria-pressed") === "true";
        alternar(indice, !visible);
        boton.setAttribute("aria-pressed", String(!visible));
      });
      fila.appendChild(boton);
      leyenda.appendChild(fila);
    });
    figura.appendChild(leyenda);
  }

  function etiquetaGraficoAcortada(valor, limite) {
    var texto = String(valor);
    return texto.length > limite ? texto.slice(0, limite - 1) + "…" : texto;
  }

  function crearGrafico(informe) {
    var grafico = informe.grafico;
    if (!grafico || !Array.isArray(grafico.valores) || !grafico.valores.length) {
      return null;
    }

    var figura = document.createElement("figure");
    figura.className = "chat__grafico";
    var titulo = document.createElement("figcaption");
    titulo.className = "chat__grafico-titulo";
    var nombreTipo = {
      barras: "Gráfico de barras",
      circular: "Gráfico circular",
      barras_apiladas: "Gráfico de barras apiladas",
      pareto: "Gráfico de Pareto",
    };
    titulo.textContent =
      (nombreTipo[grafico.tipo] || "Gráfico") + ": " + grafico.titulo;
    figura.appendChild(titulo);

    var descripcion = document.createElement("p");
    descripcion.className = "chat__grafico-descripcion";
    descripcion.textContent = grafico.descripcion;
    figura.appendChild(descripcion);

    var valores = grafico.valores;
    var etiquetas = valores.map(function (punto) {
      return punto.etiqueta;
    });
    var contenedor = document.createElement("div");
    contenedor.className = "chat__grafico-visualizacion";
    var alto =
      grafico.tipo === "circular"
        ? 300
        : grafico.tipo === "pareto"
          ? 340
          : Math.min(540, Math.max(240, valores.length * 32 + 96));
    contenedor.style.height = alto + "px";

    var canvas = document.createElement("canvas");
    canvas.className = "chat__grafico-canvas";
    canvas.setAttribute("role", "img");
    canvas.setAttribute(
      "aria-label",
      titulo.textContent + ". " + grafico.descripcion
    );
    canvas.textContent = "Consulte los datos tabulados bajo el gráfico.";
    contenedor.appendChild(canvas);
    figura.appendChild(contenedor);

    var opciones = {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "nearest", intersect: true },
      plugins: {
        legend: { display: false },
        tooltip: {
          enabled: true,
          callbacks: {
            label: function (contexto) {
              var valor = Number(contexto.raw) || 0;
              if (contexto.dataset.type === "line") {
                return contexto.dataset.label + ": " + valor.toFixed(1) + "%";
              }
              if (grafico.tipo === "circular") {
                var total = contexto.dataset.data.reduce(function (suma, actual) {
                  return suma + Number(actual || 0);
                }, 0);
                return (
                  contexto.label +
                  ": " +
                  formatoGrafico.format(valor) +
                  " unidades (" +
                  formatoPorcentajeGrafico.format(total ? valor / total : 0) +
                  ")"
                );
              }
              return (
                (contexto.dataset.label
                  ? contexto.dataset.label + ": "
                  : "") + formatoGrafico.format(valor)
              );
            },
          },
        },
      },
    };
    var tipoGrafico = "bar";
    var datosChart = { labels: etiquetas, datasets: [] };
    var elementosLeyenda = [];
    var filasTabla = [];
    var encabezadosTabla = ["Producto", "Unidades"];
    var alternarLeyenda;

    if (grafico.tipo === "circular") {
      tipoGrafico = "pie";
      datosChart.datasets.push({
        data: valores.map(function (punto) {
          return punto.valor;
        }),
        backgroundColor: valores.map(function (_punto, indice) {
          return coloresGraficos[indice % coloresGraficos.length];
        }),
        hoverOffset: 8,
      });
      elementosLeyenda = valores.map(function (punto, indice) {
        var total = valores.reduce(function (suma, actual) {
          return suma + Number(actual.valor || 0);
        }, 0);
        return {
          color: coloresGraficos[indice % coloresGraficos.length],
          texto:
            punto.etiqueta +
            ": " +
            formatoGrafico.format(punto.valor) +
            " unidades · " +
            formatoPorcentajeGrafico.format(total ? punto.valor / total : 0),
        };
      });
      filasTabla = valores.map(function (punto) {
        var total = valores.reduce(function (suma, actual) {
          return suma + Number(actual.valor || 0);
        }, 0);
        return [
          punto.etiqueta,
          formatoGrafico.format(punto.valor),
          formatoPorcentajeGrafico.format(total ? punto.valor / total : 0),
        ];
      });
      encabezadosTabla = ["Producto", "Unidades", "Participación"];
      alternarLeyenda = function (indice) {
        instancia.toggleDataVisibility(indice);
        instancia.update();
      };
    } else if (grafico.tipo === "barras_apiladas") {
      var valoresSecundarios = valores.map(function (punto) {
        return punto.valor_secundario || 0;
      });
      datosChart.datasets = [
        {
          label: "Stock actual",
          data: valores.map(function (punto) {
            return punto.valor;
          }),
          backgroundColor: coloresGraficos[0],
          borderRadius: 3,
          maxBarThickness: 24,
        },
        {
          label: "Faltante para el mínimo",
          data: valoresSecundarios,
          backgroundColor: coloresGraficos[2],
          borderRadius: 3,
          maxBarThickness: 24,
        },
      ];
      opciones.indexAxis = "y";
      opciones.scales = {
        x: {
          beginAtZero: true,
          stacked: true,
          ticks: { precision: 0 },
        },
        y: {
          stacked: true,
          grid: { display: false },
          ticks: {
            callback: function (indice) {
              return etiquetaGraficoAcortada(etiquetas[indice] || "", 28);
            },
          },
        },
      };
      elementosLeyenda = [
        { color: coloresGraficos[0], texto: "Stock actual" },
        { color: coloresGraficos[2], texto: "Faltante para el mínimo" },
      ];
      filasTabla = valores.map(function (punto, indice) {
        return [
          punto.etiqueta,
          formatoGrafico.format(punto.valor),
          formatoGrafico.format(valoresSecundarios[indice]),
        ];
      });
      encabezadosTabla = ["Producto", "Stock actual", "Faltante para el mínimo"];
      alternarLeyenda = function (indice, visible) {
        instancia.setDatasetVisibility(indice, visible);
        instancia.update();
      };
    } else if (grafico.tipo === "pareto") {
      datosChart.datasets = [
        {
          type: "bar",
          label: "Unidades vendidas",
          data: valores.map(function (punto) {
            return punto.valor;
          }),
          backgroundColor: valores.map(function (_punto, indice) {
            return coloresGraficos[indice % coloresGraficos.length];
          }),
          borderRadius: 3,
          maxBarThickness: 32,
          yAxisID: "y",
          order: 2,
        },
        {
          type: "line",
          label: "Porcentaje acumulado",
          data: valores.map(function (punto) {
            return Number(punto.acumulado || 0) * 100;
          }),
          borderColor: coloresGraficos[2],
          backgroundColor: coloresGraficos[2],
          pointRadius: 3,
          pointHoverRadius: 5,
          tension: 0.15,
          yAxisID: "porcentaje",
          order: 1,
        },
      ];
      opciones.interaction = { mode: "index", intersect: false };
      opciones.scales = {
        x: {
          ticks: {
            autoSkip: true,
            maxTicksLimit: 10,
            callback: function (indice) {
              return etiquetaGraficoAcortada(etiquetas[indice] || "", 18);
            },
          },
          grid: { display: false },
        },
        y: {
          beginAtZero: true,
          ticks: { precision: 0 },
          title: { display: true, text: "Unidades vendidas" },
        },
        porcentaje: {
          position: "right",
          min: 0,
          max: 100,
          ticks: {
            callback: function (valor) {
              return valor + "%";
            },
          },
          grid: { drawOnChartArea: false },
          title: { display: true, text: "Acumulado" },
        },
      };
      elementosLeyenda = [
        { color: coloresGraficos[0], texto: "Unidades vendidas" },
        { color: coloresGraficos[2], texto: "Porcentaje acumulado" },
      ];
      filasTabla = valores.map(function (punto) {
        return [
          punto.etiqueta,
          formatoGrafico.format(punto.valor),
          formatoPorcentajeGrafico.format(Number(punto.acumulado || 0)),
        ];
      });
      encabezadosTabla = ["Producto", "Unidades vendidas", "Acumulado"];
      alternarLeyenda = function (indice, visible) {
        instancia.setDatasetVisibility(indice, visible);
        instancia.update();
      };
    } else {
      datosChart.datasets = [
        {
          label: "Unidades",
          data: valores.map(function (punto) {
            return punto.valor;
          }),
          backgroundColor: valores.map(function (_punto, indice) {
            return coloresGraficos[indice % coloresGraficos.length];
          }),
          borderRadius: 3,
          maxBarThickness: 24,
        },
      ];
      opciones.indexAxis = "y";
      opciones.scales = {
        x: {
          beginAtZero: true,
          ticks: { precision: 0 },
        },
        y: {
          grid: { display: false },
          ticks: {
            callback: function (indice) {
              return etiquetaGraficoAcortada(etiquetas[indice] || "", 28);
            },
          },
        },
      };
      elementosLeyenda = valores.map(function (punto, indice) {
        return {
          color: coloresGraficos[indice % coloresGraficos.length],
          texto:
            punto.etiqueta +
            ": " +
            formatoGrafico.format(punto.valor) +
            " unidades",
        };
      });
      filasTabla = valores.map(function (punto) {
        return [punto.etiqueta, formatoGrafico.format(punto.valor)];
      });
      alternarLeyenda = function (indice, visible) {
        if (visible) instancia.show(0, indice);
        else instancia.hide(0, indice);
        instancia.update();
      };
    }

    var instancia = window.FipcaGraficas.crear(canvas, {
      type: tipoGrafico,
      data: datosChart,
      options: opciones,
    });
    agregarLeyendaGrafico(figura, elementosLeyenda, alternarLeyenda);
    window.FipcaGraficas.agregarTabla(
      figura,
      grafico.titulo,
      encabezadosTabla,
      filasTabla
    );
    return figura;
  }
  async function descargarExportacionExcel(
    pregunta,
    modoAdministrativo,
    boton,
    estadoDescarga
  ) {
    boton.disabled = true;
    boton.textContent = "Preparando Excel…";
    establecerEstadoExportacion(
      estadoDescarga,
      "Generando el archivo Excel…",
      false
    );

    try {
      var archivo = await Fipca.pedir(
        "/api/v1/chat/exportaciones/xlsx",
        {
          metodo: "POST",
          cuerpo: {
            pregunta: pregunta,
            modo_administrativo: Boolean(modoAdministrativo),
          },
          cabeceras: {
            Accept:
              "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
          },
          tipoRespuesta: "blob",
        }
      );
      if (
        !(archivo instanceof Blob) ||
        !archivo.size ||
        archivo.type !==
          "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
      ) {
        throw new Error("El servidor no devolvió un archivo Excel válido.");
      }

      var url = URL.createObjectURL(archivo);
      var enlace = document.createElement("a");
      enlace.href = url;
      enlace.download = "reporte-chat.xlsx";
      document.body.appendChild(enlace);
      enlace.click();
      enlace.remove();
      window.setTimeout(function () {
        URL.revokeObjectURL(url);
      }, 1000);
      establecerEstadoExportacion(
        estadoDescarga,
        "Descarga iniciada.",
        false
      );
    } catch (error) {
      establecerEstadoExportacion(
        estadoDescarga,
        "No se pudo descargar el Excel. " +
          (error.message || "Intente de nuevo."),
        true
      );
    } finally {
      boton.disabled = false;
      boton.textContent = "Descargar Excel";
    }
  }

  function agregarControlExportacion(
    contenido,
    pregunta,
    modoAdministrativo
  ) {
    var estadoDescarga = document.createElement("p");
    estadoDescarga.className = "chat__exportacion-estado";
    estadoDescarga.hidden = true;
    contenido.appendChild(estadoDescarga);

    var boton = document.createElement("button");
    boton.type = "button";
    boton.className =
      "btn-fipca btn-fipca--fantasma chat__exportacion-accion";
    boton.textContent = "Descargar Excel";
    boton.addEventListener("click", function () {
      descargarExportacionExcel(
        pregunta,
        modoAdministrativo,
        boton,
        estadoDescarga
      );
    });
    contenido.appendChild(boton);
  }

  function crearIconoAccion(tipo) {
    var espacioSvg = "http://www.w3.org/2000/svg";
    var icono = document.createElementNS(espacioSvg, "svg");
    icono.setAttribute("viewBox", "0 0 24 24");
    icono.setAttribute("fill", "none");
    icono.setAttribute("stroke", "currentColor");
    icono.setAttribute("stroke-width", "1.8");
    icono.setAttribute("stroke-linecap", "round");
    icono.setAttribute("stroke-linejoin", "round");
    icono.setAttribute("aria-hidden", "true");
    icono.setAttribute("focusable", "false");

    if (tipo === "copiar") {
      var copiaPosterior = document.createElementNS(espacioSvg, "rect");
      copiaPosterior.setAttribute("x", "3");
      copiaPosterior.setAttribute("y", "3");
      copiaPosterior.setAttribute("width", "13");
      copiaPosterior.setAttribute("height", "13");
      copiaPosterior.setAttribute("rx", "2");
      icono.appendChild(copiaPosterior);
      var copiaFrontal = document.createElementNS(espacioSvg, "rect");
      copiaFrontal.setAttribute("x", "8");
      copiaFrontal.setAttribute("y", "8");
      copiaFrontal.setAttribute("width", "13");
      copiaFrontal.setAttribute("height", "13");
      copiaFrontal.setAttribute("rx", "2");
      icono.appendChild(copiaFrontal);
    } else {
      var trazo = document.createElementNS(espacioSvg, "path");
      trazo.setAttribute(
        "d",
        tipo === "eliminar"
          ? "M4 7h16M10 11v6M14 11v6M5 7l1 13h12l1-13M9 7V4h6v3"
          : "m5 12 4 4L19 6"
      );
      icono.appendChild(trazo);
    }

    return icono;
  }

  function reemplazarIconoAccion(boton, tipo) {
    var iconoActual = boton.querySelector("svg");
    if (iconoActual) {
      iconoActual.replaceWith(crearIconoAccion(tipo));
    }
  }

  async function escribirPortapapeles(texto) {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(texto);
      return;
    }

    var elementoActivo = document.activeElement;
    var campoTemporal = document.createElement("textarea");
    campoTemporal.value = texto;
    campoTemporal.setAttribute("readonly", "");
    campoTemporal.style.position = "fixed";
    campoTemporal.style.left = "-9999px";
    document.body.appendChild(campoTemporal);
    campoTemporal.select();
    try {
      if (!document.execCommand("copy")) {
        throw new Error("No se pudo copiar");
      }
    } finally {
      campoTemporal.remove();
      if (elementoActivo && typeof elementoActivo.focus === "function") {
        elementoActivo.focus();
      }
    }
  }

  async function copiarMensaje(
    texto,
    boton,
    etiqueta,
    etiquetaOriginal
  ) {
    var temporizadorAnterior = temporizadoresCopiar.get(boton);
    if (temporizadorAnterior) window.clearTimeout(temporizadorAnterior);
    temporizadoresCopiar.delete(boton);
    boton.disabled = true;
    reemplazarIconoAccion(boton, "copiar");
    boton.removeAttribute("data-copiado");
    etiqueta.textContent = etiquetaOriginal;
    boton.title = etiquetaOriginal;

    try {
      await escribirPortapapeles(texto);
      reemplazarIconoAccion(boton, "copiado");
      boton.setAttribute("data-copiado", "true");
      etiqueta.textContent = "Copiado al portapapeles";
      boton.title = "Copiado al portapapeles";
      var temporizador = window.setTimeout(function () {
        reemplazarIconoAccion(boton, "copiar");
        boton.removeAttribute("data-copiado");
        etiqueta.textContent = etiquetaOriginal;
        boton.title = etiquetaOriginal;
        temporizadoresCopiar.delete(boton);
      }, 5000);
      temporizadoresCopiar.set(boton, temporizador);
    } catch (error) {
      mostrarEstadoMensaje(
        "No se pudo copiar el mensaje. Selecciónelo y cópielo manualmente.",
        true
      );
      boton.focus();
    } finally {
      boton.disabled = false;
    }
  }

  async function eliminarMensaje(idConversacion, mensaje, articulo, boton) {
    var idMensaje = Number(mensaje.id_mensaje);
    if (
      !Number.isSafeInteger(idConversacion) ||
      idConversacion < 1 ||
      !Number.isSafeInteger(idMensaje) ||
      idMensaje < 1
    ) {
      mostrarEstadoMensaje("No se pudo identificar el mensaje.", true);
      return;
    }

    var clave = idConversacion + ":" + idMensaje;
    if (eliminandoMensajes[clave]) return;
    if (!window.Swal || typeof window.Swal.fire !== "function") {
      mostrarEstadoMensaje(
        "No se pudo cargar la confirmación para eliminar el mensaje.",
        true
      );
      return;
    }
    eliminandoMensajes[clave] = true;

    var confirmacion;
    try {
      confirmacion = await window.Swal.fire({
        icon: "warning",
        title: "¿Eliminar este mensaje?",
        text:
          "Se eliminará solo " +
          (mensaje.rol === "usuario" ? "tu mensaje" : "la respuesta del chatbot") +
          " de esta conversación. Esta acción no se puede deshacer.",
        showCancelButton: true,
        confirmButtonText: "Eliminar mensaje",
        cancelButtonText: "Conservar",
        reverseButtons: true,
        focusCancel: true,
        buttonsStyling: false,
        customClass: {
          popup: "fipca-alerta",
          confirmButton: "btn-fipca",
          cancelButton: "btn-fipca btn-fipca--fantasma",
          actions: "fipca-alerta__acciones",
        },
      });
    } catch (error) {
      delete eliminandoMensajes[clave];
      mostrarEstadoMensaje(
        "No se pudo abrir la confirmación. " +
          (error.message || "Intente de nuevo."),
        true
      );
      return;
    }
    if (!confirmacion.isConfirmed) {
      delete eliminandoMensajes[clave];
      return;
    }

    boton.disabled = true;
    try {
      await Fipca.pedir(
        "/api/v1/chat/conversaciones/" +
          encodeURIComponent(idConversacion) +
          "/mensajes/" +
          encodeURIComponent(idMensaje),
        { metodo: "DELETE" }
      );
      articulo.remove();
      limpiarSeparadoresFecha();
      actualizarAccionesMensajes();
      actualizarBotonIrAbajo();
      if (!chatMensajes.querySelector(".chat__mensaje")) {
        chatMensajes.hidden = true;
        if (chatVacio) chatVacio.hidden = false;
        actualizarBotonIrAbajo();
      }
      var conversaciones = await cargarConversaciones();
      mostrarEstadoMensaje(
        conversaciones === null
          ? "Mensaje eliminado, pero no se pudo actualizar el historial."
          : "Mensaje eliminado.",
        conversaciones === null
      );
      entrada.focus();
    } catch (error) {
      mostrarEstadoMensaje(
        "No se pudo eliminar el mensaje. " +
          (error.message || "Actualice la conversación e inténtelo de nuevo."),
        true
      );
    } finally {
      boton.disabled = false;
      delete eliminandoMensajes[clave];
    }
  }

  async function eliminarMensajesSeleccionados() {
    if (!seleccionandoMensajes || eliminandoMensajesSeleccionados) return;
    try {
      if (inicializacionChat) await inicializacionChat;
      var idConversacion = Number(conversacionActiva);
      var ids = idsMensajesSeleccionados();
      if (
        !Number.isSafeInteger(idConversacion) ||
        idConversacion < 1 ||
        !ids.length
      ) {
        return;
      }
      if (!window.Swal || typeof window.Swal.fire !== "function") {
        mostrarEstadoMensaje(
          "No se pudo cargar la confirmación para eliminar los mensajes.",
          true
        );
        return;
      }

      var confirmacion;
      try {
        confirmacion = await window.Swal.fire({
          icon: "warning",
          title: "¿Eliminar los mensajes seleccionados?",
          text:
            "Se eliminarán permanentemente " +
            ids.length +
            (ids.length === 1 ? " mensaje." : " mensajes.") +
            " La conversación seguirá en el historial. Esta acción no se puede deshacer.",
          showCancelButton: true,
          confirmButtonText: "Eliminar seleccionados",
          cancelButtonText: "Conservar",
          reverseButtons: true,
          focusCancel: true,
          buttonsStyling: false,
          customClass: {
            popup: "fipca-alerta",
            confirmButton: "btn-fipca",
            cancelButton: "btn-fipca btn-fipca--fantasma",
            actions: "fipca-alerta__acciones",
          },
        });
      } catch (error) {
        mostrarEstadoMensaje(
          "No se pudo abrir la confirmación. " +
            (error.message || "Intente de nuevo."),
          true
        );
        return;
      }
      if (!confirmacion.isConfirmed) return;

      eliminandoMensajesSeleccionados = true;
      actualizarEstadoSeleccionMensajes();
      await Fipca.pedir(
        "/api/v1/chat/conversaciones/" +
          encodeURIComponent(idConversacion) +
          "/mensajes/seleccionados",
        { metodo: "DELETE", cuerpo: { ids: ids } }
      );
      if (Number(conversacionActiva) === idConversacion) {
        var idsEliminados = Object.create(null);
        ids.forEach(function (id) {
          idsEliminados[String(id)] = true;
        });
        chatMensajes
          .querySelectorAll(".chat__mensaje[data-id-mensaje]")
          .forEach(function (articulo) {
            if (idsEliminados[articulo.dataset.idMensaje]) {
              articulo.remove();
            }
          });
        limpiarSeparadoresFecha();
        actualizarBotonIrAbajo();
        establecerModoSeleccionMensajes(false);
        if (!chatMensajes.querySelector(".chat__mensaje")) {
          chatMensajes.hidden = true;
          if (chatVacio) chatVacio.hidden = false;
          actualizarBotonIrAbajo();
        }
      }
      var conversaciones = await cargarConversaciones();
      mostrarEstadoMensaje(
        conversaciones === null
          ? "Se eliminaron los mensajes, pero no se pudo actualizar el historial."
          : ids.length === 1
            ? "Se eliminó 1 mensaje seleccionado."
            : "Se eliminaron " + ids.length + " mensajes seleccionados.",
        conversaciones === null
      );
      entrada.focus();
    } catch (error) {
      mostrarEstadoMensaje(
        "No se pudieron eliminar los mensajes seleccionados. " +
          (error.message || "Intente de nuevo."),
        true
      );
    } finally {
      eliminandoMensajesSeleccionados = false;
      actualizarEstadoSeleccionMensajes();
    }
  }

  if (botonSeleccionarMensajes) {
    botonSeleccionarMensajes.addEventListener("click", function () {
      establecerModoSeleccionMensajes(true);
    });
  }

  if (botonCancelarSeleccionMensajes) {
    botonCancelarSeleccionMensajes.addEventListener("click", function () {
      establecerModoSeleccionMensajes(false, true);
    });
  }

  if (botonEliminarMensajesSeleccionados) {
    botonEliminarMensajesSeleccionados.addEventListener(
      "click",
      eliminarMensajesSeleccionados
    );
  }

  async function vaciarMensajes() {
    if (!botonVaciarMensajes || vaciandoMensajes) return;
    vaciandoMensajes = true;
    botonVaciarMensajes.disabled = true;

    try {
      if (inicializacionChat) await inicializacionChat;
      var idConversacion = Number(conversacionActiva);
      var cantidadMensajes =
        chatMensajes.querySelectorAll(".chat__mensaje").length;
      if (
        !Number.isSafeInteger(idConversacion) ||
        idConversacion < 1 ||
        cantidadMensajes === 0
      ) {
        actualizarAccionesMensajes();
        return;
      }
      if (!window.Swal || typeof window.Swal.fire !== "function") {
        mostrarEstadoMensaje(
          "No se pudo cargar la confirmación para vaciar la conversación.",
          true
        );
        return;
      }

      var confirmacion = await window.Swal.fire({
        icon: "warning",
        title: "¿Vaciar esta conversación?",
        text:
          "Se eliminarán permanentemente " +
          cantidadMensajes +
          (cantidadMensajes === 1 ? " mensaje." : " mensajes.") +
          " La conversación seguirá en el historial. Esta acción no se puede deshacer.",
        showCancelButton: true,
        confirmButtonText: "Vaciar mensajes",
        cancelButtonText: "Conservar",
        reverseButtons: true,
        focusCancel: true,
        buttonsStyling: false,
        customClass: {
          popup: "fipca-alerta",
          confirmButton: "btn-fipca",
          cancelButton: "btn-fipca btn-fipca--fantasma",
          actions: "fipca-alerta__acciones",
        },
      });
      if (!confirmacion.isConfirmed) return;

      await Fipca.pedir(
        "/api/v1/chat/conversaciones/" +
          encodeURIComponent(idConversacion) +
          "/mensajes",
        { metodo: "DELETE" }
      );
      if (Number(conversacionActiva) === idConversacion) {
        chatMensajes.replaceChildren();
        establecerModoSeleccionMensajes(false);
        chatMensajes.hidden = true;
        if (chatVacio) chatVacio.hidden = false;
        actualizarAccionesMensajes();
        actualizarBotonIrAbajo();
      }
      var conversaciones = await cargarConversaciones();
      mostrarEstadoMensaje(
        conversaciones === null
          ? "Se vaciaron los mensajes, pero no se pudo actualizar el historial."
          : "Se eliminaron los mensajes de la conversación.",
        conversaciones === null
      );
      entrada.focus();
    } catch (error) {
      mostrarEstadoMensaje(
        "No se pudieron vaciar los mensajes. " +
          (error.message || "Intente de nuevo."),
        true
      );
    } finally {
      vaciandoMensajes = false;
      botonVaciarMensajes.disabled = false;
    }
  }

  if (botonVaciarMensajes) {
    botonVaciarMensajes.addEventListener("click", vaciarMensajes);
  }

  function renderizarMensaje(mensaje, preguntaAsociada, fuenteRespuesta) {
    var esUsuario = mensaje.rol === "usuario";
    var claveDia = claveFechaSesion(mensaje.creado_en);
    var ultimoMensaje = chatMensajes.querySelector(
      ".chat__mensaje:last-of-type"
    );
    var separadorDia =
      ultimoMensaje && ultimoMensaje.dataset.fecha === claveDia
        ? null
        : crearSeparadorFecha(claveDia);
    var articulo = document.createElement("article");
    articulo.className =
      "chat__mensaje" + (esUsuario ? " chat__mensaje--usuario" : "");
    articulo.dataset.fecha = claveDia;

    var avatar = document.createElement("span");
    avatar.className = "chat__avatar";
    avatar.setAttribute("aria-hidden", "true");
    avatar.textContent = esUsuario ? "Tú" : "F";

    var burbuja = document.createElement("div");
    burbuja.className = "chat__burbuja";
    burbuja.textContent = mensaje.contenido;
    if (!esUsuario) {
      var fuente = document.createElement("div");
      fuente.className = "chat__nota";
      fuente.textContent =
        fuenteRespuesta || "Fuente no registrada en el historial";
      burbuja.appendChild(fuente);
    }
    var fechaCreacion = new Date(mensaje.creado_en);
    var horaMensaje = document.createElement("time");
    horaMensaje.className = "chat__mensaje-hora";
    horaMensaje.textContent = isNaN(fechaCreacion.getTime())
      ? "Hora no disponible"
      : formatoHoraMensaje.format(fechaCreacion);
    horaMensaje.setAttribute(
      "aria-label",
      "Enviado a las " + horaMensaje.textContent
    );
    if (!isNaN(fechaCreacion.getTime())) {
      horaMensaje.dateTime = fechaCreacion.toISOString();
    }
    burbuja.appendChild(horaMensaje);

    var contenido = document.createElement("div");
    contenido.className = "chat__mensaje-contenido";
    var filaMensaje = document.createElement("div");
    filaMensaje.className = "chat__mensaje-fila";
    filaMensaje.appendChild(burbuja);
    var idMensaje = Number(mensaje.id_mensaje);
    var idConversacion = Number(conversacionActiva);
    if (
      (mensaje.rol === "usuario" || mensaje.rol === "asistente") &&
      Number.isSafeInteger(idMensaje) &&
      idMensaje > 0 &&
      Number.isSafeInteger(idConversacion) &&
      idConversacion > 0
    ) {
      articulo.dataset.idMensaje = String(idMensaje);
      var controlSeleccion = document.createElement("label");
      controlSeleccion.className = "chat__mensaje-seleccion";
      var casillaSeleccion = document.createElement("input");
      casillaSeleccion.className = "chat__mensaje-seleccion-casilla";
      casillaSeleccion.type = "checkbox";
      casillaSeleccion.value = String(idMensaje);
      casillaSeleccion.setAttribute(
        "aria-label",
        esUsuario ? "Seleccionar mi mensaje" : "Seleccionar respuesta del chatbot"
      );
      casillaSeleccion.addEventListener("change", function () {
        if (!seleccionandoMensajes) return;
        if (casillaSeleccion.checked) {
          mensajesSeleccionados[casillaSeleccion.value] = true;
        } else {
          delete mensajesSeleccionados[casillaSeleccion.value];
        }
        articulo.classList.toggle(
          "chat__mensaje--seleccionado",
          casillaSeleccion.checked
        );
        actualizarEstadoSeleccionMensajes();
      });
      controlSeleccion.appendChild(casillaSeleccion);
      articulo.appendChild(controlSeleccion);

      var acciones = document.createElement("div");
      acciones.className = "chat__mensaje-acciones";

      var etiquetaCopiarOriginal = esUsuario
        ? "Copiar mi mensaje"
        : "Copiar respuesta del chatbot";
      var botonCopiar = document.createElement("button");
      botonCopiar.className =
        "chat__mensaje-accion chat__mensaje-accion--copiar";
      botonCopiar.type = "button";
      botonCopiar.title = etiquetaCopiarOriginal;
      var iconoCopiar = crearIconoAccion("copiar");
      var etiquetaCopiar = document.createElement("span");
      etiquetaCopiar.className = "visually-hidden";
      etiquetaCopiar.setAttribute("aria-live", "polite");
      etiquetaCopiar.setAttribute("aria-atomic", "true");
      etiquetaCopiar.textContent = etiquetaCopiarOriginal;
      botonCopiar.append(iconoCopiar, etiquetaCopiar);
      botonCopiar.addEventListener("click", function () {
        copiarMensaje(
          mensaje.contenido,
          botonCopiar,
          etiquetaCopiar,
          etiquetaCopiarOriginal
        );
      });

      var botonEliminar = document.createElement("button");
      botonEliminar.className =
        "chat__mensaje-accion chat__mensaje-accion--eliminar";
      botonEliminar.type = "button";
      var etiquetaEliminar = document.createElement("span");
      etiquetaEliminar.className = "visually-hidden";
      etiquetaEliminar.textContent = esUsuario
        ? "Eliminar mi mensaje"
        : "Eliminar respuesta del chatbot";
      botonEliminar.title = etiquetaEliminar.textContent;
      botonEliminar.append(
        crearIconoAccion("eliminar"),
        etiquetaEliminar
      );
      botonEliminar.addEventListener("click", function () {
        eliminarMensaje(idConversacion, mensaje, articulo, botonEliminar);
      });
      acciones.append(botonCopiar, botonEliminar);
      filaMensaje.appendChild(acciones);
    } else {
      filaMensaje.classList.add("chat__mensaje-fila--sin-acciones");
    }
    contenido.appendChild(filaMensaje);
    if (!esUsuario && mensaje.exportacion_disponible && preguntaAsociada) {
      agregarControlExportacion(
        contenido,
        preguntaAsociada,
        mensaje.modo_administrativo
      );
    }

    articulo.appendChild(avatar);
    articulo.appendChild(contenido);
    if (separadorDia) chatMensajes.appendChild(separadorDia);
    chatMensajes.appendChild(articulo);
    mostrarConversacion();
  }

  async function cargarConversacion(id, opciones) {
    opciones = opciones || {};
    establecerModoSeleccionMensajes(false);
    try {
      var detalle = await Fipca.pedir(
        "/api/v1/chat/conversaciones/" + encodeURIComponent(id),
        { timeoutMs: 30000 }
      );
      establecerModoSeleccionMensajes(false);
      conversacionActiva = detalle.id_conversacion;
      actualizarSesionActiva();
      chatMensajes.replaceChildren();
      actualizarAccionesMensajes();
      var preguntaAsociada = null;
      (detalle.mensajes || []).forEach(function (mensaje) {
        if (mensaje.rol === "usuario") {
          preguntaAsociada = mensaje.contenido;
        }
        renderizarMensaje(mensaje, preguntaAsociada);
        if (mensaje.rol === "asistente") preguntaAsociada = null;
      });
      if (!detalle.mensajes || !detalle.mensajes.length) {
        chatMensajes.hidden = true;
        if (chatVacio) chatVacio.hidden = false;
        actualizarBotonIrAbajo();
      }
      if (opciones.cerrarPanel !== false && !escritorio.matches) {
        establecerPanelSesiones(false);
      }
      if (opciones.enfocarEntrada !== false) entrada.focus();
      return true;
    } catch (error) {
      mostrarError(error);
      return false;
    }
  }

  function limpiarConversacionActiva() {
    conversacionActiva = null;
    establecerModoSeleccionMensajes(false);
    chatMensajes.replaceChildren();
    actualizarAccionesMensajes();
    chatMensajes.hidden = true;
    if (chatVacio) chatVacio.hidden = false;
    actualizarBotonIrAbajo();
  }

  function idsSeleccionadas() {
    return Object.keys(seleccionadasSesiones)
      .map(Number)
      .filter(function (id) {
        return Number.isInteger(id) && id > 0;
      });
  }

  async function eliminarConversaciones(ids, titulo) {
    if (!ids.length || eliminandoConversaciones) return;
    if (inicializacionChat) await inicializacionChat;
    if (eliminandoConversaciones) return;
    var mensajeConfirmacion =
      ids.length === 1
        ? "Se eliminará la conversación" +
          (titulo ? " «" + titulo + "»." : " seleccionada.") +
          " Esta acción no se puede deshacer."
        : "Se eliminarán las " +
          ids.length +
          " conversaciones seleccionadas. Esta acción no se puede deshacer.";
    if (!window.Swal || typeof window.Swal.fire !== "function") {
      mostrarEstadoSesiones(
        "No se pudo cargar la confirmación para eliminar conversaciones.",
        true
      );
      return;
    }

    var confirmacion = await window.Swal.fire({
      icon: "warning",
      title:
        ids.length === 1
          ? "¿Eliminar la conversación?"
          : "¿Eliminar las conversaciones seleccionadas?",
      text: mensajeConfirmacion,
      showCancelButton: true,
      confirmButtonText:
        ids.length === 1 ? "Eliminar conversación" : "Eliminar conversaciones",
      cancelButtonText: "Conservar",
      reverseButtons: true,
      focusCancel: true,
      buttonsStyling: false,
      customClass: {
        popup: "fipca-alerta",
        confirmButton: "btn-fipca",
        cancelButton: "btn-fipca btn-fipca--fantasma",
        actions: "fipca-alerta__acciones",
      },
    });
    if (!confirmacion.isConfirmed) return;

    eliminandoConversaciones = true;
    actualizarSeleccionLote();
    var estabaActiva =
      conversacionActiva !== null &&
      ids.indexOf(Number(conversacionActiva)) !== -1;

    try {
      if (ids.length === 1) {
        await Fipca.pedir(
          "/api/v1/chat/conversaciones/" + encodeURIComponent(ids[0]),
          { metodo: "DELETE" }
        );
      } else {
        await Fipca.pedir("/api/v1/chat/conversaciones", {
          metodo: "DELETE",
          cuerpo: { ids: ids },
        });
      }

      if (estabaActiva) limpiarConversacionActiva();
      var conversaciones = await cargarConversaciones();
      if (conversaciones === null) {
        mostrarEstadoSesiones(
          "La eliminación se realizó, pero no se pudo actualizar el historial.",
          true
        );
        return;
      }
      if (
        estabaActiva &&
        conversaciones.length &&
        !(await cargarConversacion(conversaciones[0].id_conversacion, {
          cerrarPanel: false,
          enfocarEntrada: false,
        }))
      ) {
        mostrarEstadoSesiones(
          "Se eliminó la conversación, pero no se pudo abrir la siguiente.",
          true
        );
        return;
      }
      mostrarEstadoSesiones(
        ids.length === 1
          ? "Conversación eliminada."
          : "Se eliminaron " + ids.length + " conversaciones.",
        false
      );
    } catch (error) {
      mostrarEstadoSesiones(
        "No se pudieron eliminar las conversaciones. Actualice el historial e inténtelo de nuevo.",
        true
      );
    } finally {
      eliminandoConversaciones = false;
      actualizarSeleccionLote();
    }
  }

  if (seleccionarTodasSesiones) {
    seleccionarTodasSesiones.addEventListener("change", function () {
      var lista = listaSesiones();
      if (!lista) return;
      lista
        .querySelectorAll("[data-seleccionar-conversacion]")
        .forEach(function (casilla) {
          casilla.checked = seleccionarTodasSesiones.checked;
          var item = casilla.closest(".chat__sesiones-item");
          if (!item) return;
          var id = item.dataset.idConversacion;
          if (casilla.checked) seleccionadasSesiones[id] = true;
          else delete seleccionadasSesiones[id];
        });
      actualizarSeleccionLote();
    });
  }

  if (botonEliminarSeleccionadas) {
    botonEliminarSeleccionadas.addEventListener("click", function () {
      eliminarConversaciones(idsSeleccionadas());
    });
  }

  async function crearConversacion(titulo) {
    var creada = await Fipca.pedir("/api/v1/chat/conversaciones", {
      metodo: "POST",
      cuerpo: { titulo: titulo || "Nueva conversacion" },
    });
    conversacionActiva = creada.id_conversacion;
    chatMensajes.replaceChildren();
    establecerModoSeleccionMensajes(false);
    actualizarAccionesMensajes();
    chatMensajes.hidden = true;
    if (chatVacio) chatVacio.hidden = false;
    actualizarBotonIrAbajo();
    if (entradaBusquedaSesiones) entradaBusquedaSesiones.value = "";
    await cargarConversaciones();
    return creada;
  }

  if (botonNuevaConversacion) {
    botonNuevaConversacion.addEventListener("click", async function () {
      try {
        if (inicializacionChat) await inicializacionChat;
        await crearConversacion("Nueva conversacion");
        if (!escritorio.matches) establecerPanelSesiones(false);
        entrada.value = "";
        actualizarEntrada();
        entrada.focus();
      } catch (error) {
        mostrarError();
      }
    });
  }

  function mostrarError(error) {
    if (chatCargando) chatCargando.hidden = true;
    if (chatError) {
      chatError.textContent =
        "No se pudo completar la consulta. " +
        ((error && error.message) ||
          "Verifique que el espejo PostgreSQL esté disponible e intente de nuevo.");
      chatError.hidden = false;
    }
  }

  async function enviarPregunta() {
    var pregunta = entrada.value.trim();
    if (!pregunta || enviando) return;

    establecerModoSeleccionMensajes(false);
    enviando = true;
    establecerSugerenciasAbiertas(false);
    actualizarEntrada();
    if (chatError) chatError.hidden = true;

    try {
      if (inicializacionChat) await inicializacionChat;
      if (chatCargando) chatCargando.hidden = false;
      if (!conversacionActiva) {
        await crearConversacion(pregunta.slice(0, 120));
      }
      var resultado = await Fipca.pedir(
        "/api/v1/chat/conversaciones/" +
          encodeURIComponent(conversacionActiva) +
          "/consultar",
        {
          metodo: "POST",
          cuerpo: {
            pregunta: pregunta,
            modo_administrativo: modoAdministrativoActivo,
          },
          timeoutMs: 120000,
        }
      );
      if (chatCargando) chatCargando.hidden = true;
      (resultado.mensajes || []).forEach(function (mensaje) {
        renderizarMensaje(mensaje, pregunta, resultado.fuente);
      });
      entrada.value = "";
      actualizarEntrada();
      entrada.focus();
      cargarConversaciones();
    } catch (error) {
      mostrarError(error);
    } finally {
      enviando = false;
      actualizarEntrada();
    }
  }

  entrada.addEventListener("keydown", function (evento) {
    if (
      evento.key === "Escape" &&
      panelSugerenciasEscritura &&
      !panelSugerenciasEscritura.hidden
    ) {
      evento.preventDefault();
      cerrarSugerenciasEscritura();
      return;
    }
    if (evento.key !== "Enter" || evento.shiftKey) return;
    evento.preventDefault();
    enviarPregunta();
  });

  botonEnviar.addEventListener("click", enviarPregunta);

  if (botonSugerencias) {
    botonSugerencias.addEventListener("click", function () {
      var abrir = botonSugerencias.getAttribute("aria-expanded") !== "true";
      establecerSugerenciasAbiertas(abrir);
    });
  }

  document.querySelectorAll("[data-chat-sugerencia]").forEach(function (boton) {
    boton.addEventListener("click", function () {
      entrada.value = boton.getAttribute("data-chat-sugerencia") || "";
      actualizarEntrada();
      establecerSugerenciasAbiertas(false);
      cerrarSugerenciasEscritura();
      entrada.focus();
    });
  });

  establecerModoAdministrativo(leerModoAdministrativoGuardado());

  async function iniciarChat() {
    var conversaciones = await cargarConversaciones();
    if (conversaciones && conversaciones.length) {
      await cargarConversacion(conversaciones[0].id_conversacion, {
        cerrarPanel: false,
        enfocarEntrada: false,
      });
    }
  }

  inicializacionChat = iniciarChat();
  actualizarEntrada();
  if (errorAlRestaurarModoAdministrativo) {
    mostrarEstadoMensaje(
      "No se pudo restaurar el modo Administrativo guardado; actívalo " +
        "manualmente si lo necesitas.",
      true
    );
  }
})();
