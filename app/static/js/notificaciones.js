/* Campana de notificaciones de seguridad para las cuentas administradoras. */
(function () {
  "use strict";

  var raiz = document.querySelector("[data-notificaciones]");
  if (!raiz || !window.Fipca) return;

  var boton = raiz.querySelector("[data-notificaciones-toggle]");
  var contador = raiz.querySelector("[data-notificaciones-contador]");
  var panel = raiz.querySelector("[data-notificaciones-panel]");
  var estado = raiz.querySelector("[data-notificaciones-estado]");
  var lista = raiz.querySelector("[data-notificaciones-lista]");
  var leerTodas = raiz.querySelector("[data-notificaciones-leer-todas]");
  var intervaloSincronizacion;
  var intervaloLatido;
  var temporizadorReconexion;
  var socket;
  var intentosReconexion = 0;
  var cargando = false;
  var sincronizacionPendiente = false;
  var cantidadPendiente = 0;
  var activa = true;

  function fechaCorta(valor) {
    var fecha = new Date(valor);
    if (Number.isNaN(fecha.getTime())) return "";
    return new Intl.DateTimeFormat("es-VE", {
      dateStyle: "short",
      timeStyle: "short",
    }).format(fecha);
  }

  function actualizarContador(cantidad) {
    cantidad = Number.isFinite(cantidad) ? Math.max(0, cantidad) : 0;
    cantidadPendiente = cantidad;
    contador.hidden = cantidad === 0;
    contador.textContent = cantidad > 99 ? "99+" : String(cantidad);
    boton.setAttribute(
      "aria-label",
      cantidad
        ? "Notificaciones, " + cantidad + " sin leer"
        : "Notificaciones"
    );
    boton.title = cantidad
      ? cantidad + " notificaciones sin leer"
      : "Notificaciones";
    leerTodas.disabled = cantidad === 0;
  }

  function cuentaComoTexto(cuenta) {
    if (!cuenta) return "No identificada";
    return [cuenta.usuario, cuenta.rol].filter(Boolean).join(" · ") || "No identificada";
  }

  function mostrarDetalle(detalle) {
    var informacion = [
      detalle.resumen,
      "Actor: " + cuentaComoTexto(detalle.detalle.actor),
      "Cuenta afectada: " + cuentaComoTexto(detalle.detalle.cuenta_afectada),
      detalle.detalle.ip ? "IP de origen: " + detalle.detalle.ip : "",
      "Fecha: " + fechaCorta(detalle.creada_en),
    ].filter(Boolean);

    return window.Swal.fire({
      icon: "info",
      title: detalle.titulo,
      text: informacion.join("\n"),
      confirmButtonText: "Cerrar",
      buttonsStyling: false,
      customClass: {
        popup: "fipca-alerta",
        htmlContainer: "fipca-notificacion-detalle",
        confirmButton: "btn-fipca",
      },
    });
  }

  function mostrarNotificaciones(datos) {
    lista.replaceChildren();
    actualizarContador(datos.pendientes);

    if (!datos.notificaciones.length) {
      estado.textContent = "No hay notificaciones recientes.";
      return;
    }

    estado.textContent = "Avisos recientes";
    datos.notificaciones.forEach(function (notificacion) {
      var elemento = document.createElement("li");
      var accion = document.createElement("button");
      var titulo = document.createElement("strong");
      var resumen = document.createElement("span");
      var fecha = document.createElement("time");

      accion.type = "button";
      accion.className = "fipca-nav__notificaciones-item";
      accion.dataset.notificacionId = String(notificacion.id_notificacion);
      if (!notificacion.leida_en) {
        accion.classList.add("fipca-nav__notificaciones-item--pendiente");
        accion.setAttribute("aria-label", "Sin leer: " + notificacion.titulo);
      }

      titulo.className = "fipca-nav__notificaciones-titulo";
      titulo.textContent = notificacion.titulo;
      resumen.className = "fipca-nav__notificaciones-resumen";
      resumen.textContent = notificacion.resumen;
      fecha.className = "fipca-nav__notificaciones-fecha";
      fecha.dateTime = notificacion.creada_en;
      fecha.textContent = fechaCorta(notificacion.creada_en);

      accion.append(titulo, resumen, fecha);
      elemento.appendChild(accion);
      lista.appendChild(elemento);
    });
  }

  async function sincronizar() {
    if (!activa) return;
    if (cargando) {
      sincronizacionPendiente = true;
      return;
    }
    cargando = true;
    try {
      var datos = await window.Fipca.pedir("/api/v1/notificaciones?limite=10");
      mostrarNotificaciones(datos);
    } catch (error) {
      if (error.message !== "Sesion expirada") {
        estado.textContent = "No se pudieron actualizar las notificaciones.";
        console.error("Error al sincronizar notificaciones:", error);
      }
    } finally {
      cargando = false;
      if (sincronizacionPendiente) {
        sincronizacionPendiente = false;
        sincronizar();
      }
    }
  }

  async function abrirDetalle(id) {
    try {
      var detalle = await window.Fipca.pedir(
        "/api/v1/notificaciones/" + encodeURIComponent(id)
      );
      await mostrarDetalle(detalle);
      await window.Fipca.pedir(
        "/api/v1/notificaciones/" + encodeURIComponent(id) + "/leida",
        { metodo: "PATCH" }
      );
      await sincronizar();
    } catch (error) {
      if (error.message !== "Sesion expirada") {
        await window.Fipca.aviso(
          null,
          error.message || "No se pudo abrir la notificación.",
          "error"
        );
      }
    }
  }

  async function marcarTodasLeidas() {
    if (leerTodas.disabled) return;
    leerTodas.disabled = true;
    try {
      await window.Fipca.pedir("/api/v1/notificaciones/leidas", {
        metodo: "PATCH",
      });
      await sincronizar();
    } catch (error) {
      if (error.message !== "Sesion expirada") {
        await window.Fipca.aviso(null, error.message, "error");
      }
    } finally {
      actualizarContador(cantidadPendiente);
    }
  }

  function cambiarPanel(abrir) {
    panel.hidden = !abrir;
    boton.setAttribute("aria-expanded", String(abrir));
    if (abrir) sincronizar();
  }

  function limpiarLatido() {
    if (intervaloLatido) window.clearInterval(intervaloLatido);
    intervaloLatido = null;
  }

  function programarReconexion() {
    if (!activa || temporizadorReconexion) return;
    var espera = Math.min(30000, 1000 * Math.pow(2, Math.min(intentosReconexion, 5)));
    intentosReconexion += 1;
    temporizadorReconexion = window.setTimeout(function () {
      temporizadorReconexion = null;
      conectar();
    }, espera);
  }

  function conectar() {
    if (!activa || socket) return;
    var protocolo = window.location.protocol === "https:" ? "wss:" : "ws:";
    try {
      socket = new WebSocket(
        protocolo + "//" + window.location.host + "/api/v1/notificaciones/ws"
      );
    } catch (error) {
      socket = null;
      estado.textContent = "Sin conexión en tiempo real; se sincronizará por intervalos.";
      programarReconexion();
      return;
    }

    socket.addEventListener("open", function () {
      intentosReconexion = 0;
      estado.textContent = "Conectada. Sincronizando avisos…";
      sincronizar();
      limpiarLatido();
      intervaloLatido = window.setInterval(function () {
        if (socket && socket.readyState === WebSocket.OPEN) {
          socket.send("ping");
        }
      }, 20000);
    });

    socket.addEventListener("message", function (evento) {
      var mensaje;
      try {
        mensaje = JSON.parse(evento.data);
      } catch (error) {
        console.error("El servidor envió un aviso WebSocket inválido.", error);
        return;
      }
      if (mensaje.evento === "notificacion_nueva") {
        estado.textContent = "Llegó una nueva notificación.";
        sincronizar();
      }
    });

    socket.addEventListener("close", function (evento) {
      limpiarLatido();
      socket = null;
      if (evento.code === 4403) {
        activa = false;
        if (intervaloSincronizacion) {
          window.clearInterval(intervaloSincronizacion);
        }
        if (temporizadorReconexion) {
          window.clearTimeout(temporizadorReconexion);
          temporizadorReconexion = null;
        }
        raiz.hidden = true;
        return;
      }
      estado.textContent = "Sin conexión en tiempo real; se sincronizará por intervalos.";
      programarReconexion();
    });

    socket.addEventListener("error", function () {
      if (socket && socket.readyState < WebSocket.CLOSING) socket.close();
    });
  }

  boton.addEventListener("click", function () {
    cambiarPanel(panel.hidden);
  });

  leerTodas.addEventListener("click", marcarTodasLeidas);

  lista.addEventListener("click", function (evento) {
    var objetivo = evento.target instanceof Element
      ? evento.target.closest("[data-notificacion-id]")
      : null;
    if (!objetivo) return;
    cambiarPanel(false);
    abrirDetalle(objetivo.dataset.notificacionId);
  });

  document.addEventListener("click", function (evento) {
    if (!raiz.contains(evento.target) && !panel.hidden) cambiarPanel(false);
  });

  document.addEventListener("keydown", function (evento) {
    if (evento.key === "Escape" && !panel.hidden) {
      cambiarPanel(false);
      boton.focus();
    }
  });

  window.addEventListener("pagehide", function () {
    activa = false;
    limpiarLatido();
    if (intervaloSincronizacion) window.clearInterval(intervaloSincronizacion);
    if (temporizadorReconexion) window.clearTimeout(temporizadorReconexion);
    if (socket) socket.close();
  }, { once: true });

  actualizarContador(0);
  sincronizar();
  conectar();
  intervaloSincronizacion = window.setInterval(sincronizar, 60000);
})();
