/* Campana de avisos de seguridad y reposición para administradores. */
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
  var estadoReposicion = raiz.querySelector(
    "[data-notificaciones-reposicion-estado]"
  );
  var listaReposicion = raiz.querySelector(
    "[data-notificaciones-reposicion-lista]"
  );
  var leerReposicion = raiz.querySelector(
    "[data-notificaciones-reposicion-leer]"
  );
  var intervaloSincronizacion;
  var intervaloLatido;
  var temporizadorReconexion;
  var socket;
  var intentosReconexion = 0;
  var cargando = false;
  var cargandoReposicion = false;
  var sincronizacionPendiente = false;
  var reposicionPendiente = false;
  var pendientesSeguridad = 0;
  var pendientesReposicion = 0;
  var activa = true;

  function fechaCorta(valor) {
    var fecha = new Date(valor);
    if (Number.isNaN(fecha.getTime())) return "";
    return new Intl.DateTimeFormat("es-VE", {
      dateStyle: "short",
      timeStyle: "short",
    }).format(fecha);
  }

  function actualizarContador() {
    var cantidad = pendientesSeguridad + pendientesReposicion;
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
    leerTodas.disabled = pendientesSeguridad === 0;
    if (leerReposicion) {
      leerReposicion.disabled = pendientesReposicion === 0;
    }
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
    pendientesSeguridad = Number(datos.pendientes) || 0;
    actualizarContador();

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

  function formatoCantidad(valor) {
    if (valor === null || valor === undefined || valor === "") return "—";
    var cantidad = Number(valor);
    if (!Number.isFinite(cantidad)) return "—";
    return new Intl.NumberFormat("es-VE", {
      maximumFractionDigits: 2,
    }).format(cantidad);
  }

  function mostrarReposicion(datos) {
    listaReposicion.replaceChildren();
    pendientesReposicion = Number(datos.pendientes) || 0;
    actualizarContador();

    var notificacion =
      datos.notificaciones && datos.notificaciones.length
        ? datos.notificaciones[0]
        : null;
    if (!notificacion) {
      estadoReposicion.textContent = "No hay sugerencias de reposición.";
      return;
    }

    var productos =
      notificacion.detalle &&
      Array.isArray(notificacion.detalle.productos)
        ? notificacion.detalle.productos
            .slice()
            .sort(function (primero, segundo) {
              var ventas = Number(segundo.unidades_vendidas || 0) -
                Number(primero.unidades_vendidas || 0);
              if (ventas !== 0) return ventas;
              return String(primero.nombre || primero.codigo || "").localeCompare(
                String(segundo.nombre || segundo.codigo || ""),
                "es"
              );
            })
            .slice(0, 5)
        : [];
    estadoReposicion.textContent = notificacion.resumen;
    productos.forEach(function (producto) {
      var fila = document.createElement("li");
      var nombre = document.createElement("strong");
      var existencias = document.createElement("span");
      nombre.textContent =
        (producto.nombre || "Producto") + " · " + (producto.codigo || "—");
      existencias.textContent =
        "Existencia " + formatoCantidad(producto.existencia_actual) +
        " · ventas " + formatoCantidad(producto.unidades_vendidas);
      fila.className = "fipca-nav__reposicion-producto";
      fila.append(nombre, existencias);
      listaReposicion.appendChild(fila);
    });
  }

  async function sincronizarReposicion() {
    if (cargandoReposicion) {
      reposicionPendiente = true;
      return;
    }
    cargandoReposicion = true;
    try {
      var datos = await window.Fipca.pedir(
        "/api/v1/alertas-reposicion/notificaciones?limite=1&solo_activas=true"
      );
      mostrarReposicion(datos);
    } catch (error) {
      estadoReposicion.textContent =
        "No se pudieron cargar las sugerencias de reposición.";
      if (error.message !== "Sesion expirada") {
        console.error("Error al cargar alertas de reposición:", error);
      }
    } finally {
      cargandoReposicion = false;
      if (reposicionPendiente) {
        reposicionPendiente = false;
        sincronizarReposicion();
      }
    }
  }

  async function marcarReposicionLeidas() {
    if (!leerReposicion || leerReposicion.disabled) return;
    leerReposicion.disabled = true;
    try {
      await window.Fipca.pedir(
        "/api/v1/alertas-reposicion/notificaciones/leidas?solo_activas=true",
        { metodo: "PATCH" }
      );
      window.dispatchEvent(
        new CustomEvent("fipca:alertas-reposicion-leidas")
      );
    } catch (error) {
      if (error.message !== "Sesion expirada") {
        await window.Fipca.aviso(null, error.message, "error");
      }
      actualizarContador();
    }
  }

  async function sincronizar() {
    if (!activa) return;
    sincronizarReposicion();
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
      await window.Fipca.pedir(
        "/api/v1/notificaciones/leidas?solo_activas=true",
        {
          metodo: "PATCH",
        }
      );
      await sincronizar();
    } catch (error) {
      if (error.message !== "Sesion expirada") {
        await window.Fipca.aviso(null, error.message, "error");
      }
    } finally {
      actualizarContador();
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
      } else if (mensaje.evento === "alerta_reposicion_nueva") {
        sincronizarReposicion();
        window.dispatchEvent(new CustomEvent("fipca:alerta-reposicion-nueva"));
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
  if (leerReposicion) {
    leerReposicion.addEventListener("click", marcarReposicionLeidas);
  }

  window.addEventListener(
    "fipca:alertas-reposicion-leidas",
    sincronizarReposicion
  );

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

  actualizarContador();
  sincronizar();
  conectar();
  intervaloSincronizacion = window.setInterval(sincronizar, 60000);
})();
