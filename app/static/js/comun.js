/* Utilidades comunes de la interfaz web (Adenda 1).
   Sin dependencias: fetch + DOM del navegador. */
(function () {
  "use strict";

  var Fipca = {};
  var loaderVistas = document.getElementById("loader-vista");
  var alertaToast = window.Swal
    ? window.Swal.mixin({
        toast: true,
        position: "top-end",
        showConfirmButton: false,
        timer: 3600,
        timerProgressBar: true,
      })
    : null;

  /* Bootstrap atrapa el foco dentro del modal abierto y lo devuelve ahi en
     cada `focusin`. Las alertas de SweetAlert2 se dibujan fuera del modal, de
     modo que al abrir una alerta desde un modal el foco vuelve al formulario y
     no se puede escribir en sus campos. Se libera esa trampa mientras la
     alerta esta visible y se restaura al cerrarla. */
  function liberarFocoDeModales() {
    var trampas = [];
    if (!window.bootstrap || !window.bootstrap.Modal) {
      return function () {};
    }

    document.querySelectorAll(".modal.show").forEach(function (elemento) {
      var instancia = window.bootstrap.Modal.getInstance(elemento);
      var trampa = instancia && instancia._focustrap;
      if (!trampa || typeof trampa.deactivate !== "function") return;
      trampa.deactivate();
      trampas.push({ trampa: trampa, elemento: elemento });
    });

    return function restaurar() {
      trampas.forEach(function (registro) {
        // Si el modal se cerro mientras la alerta estaba abierta, no se
        // reactiva: la trampa devolveria el foco a un formulario invisible.
        if (!registro.elemento.classList.contains("show")) return;
        if (typeof registro.trampa.activate === "function") {
          registro.trampa.activate();
        }
      });
    };
  }

  if (
    window.Swal &&
    typeof window.Swal.fire === "function" &&
    !window.Swal.__fipcaFoco
  ) {
    var fuegoOriginal = window.Swal.fire;
    window.Swal.fire = function () {
      var restaurar = liberarFocoDeModales();
      var pendiente;
      try {
        pendiente = fuegoOriginal.apply(this, arguments);
      } catch (error) {
        restaurar();
        throw error;
      }
      if (!pendiente || typeof pendiente.then !== "function") {
        restaurar();
        return pendiente;
      }
      return pendiente.then(
        function (resultado) {
          restaurar();
          return resultado;
        },
        function (error) {
          restaurar();
          throw error;
        }
      );
    };
    window.Swal.__fipcaFoco = true;
  }

  Fipca.mostrarLoaderVista = function () {
    if (!loaderVistas) return;
    loaderVistas.hidden = false;
    document.body.setAttribute("aria-busy", "true");
  };

  function ocultarLoaderVista() {
    if (loaderVistas) loaderVistas.hidden = true;
    document.body.removeAttribute("aria-busy");
  }

  Fipca.navegar = function (destino, reemplazar) {
    Fipca.mostrarLoaderVista();
    if (reemplazar) {
      window.location.replace(destino);
    } else {
      window.location.assign(destino);
    }
  };

  if (loaderVistas && document.readyState !== "complete") {
    window.addEventListener("load", ocultarLoaderVista, { once: true });
  }

  window.addEventListener("pageshow", ocultarLoaderVista);

  var menu = document.getElementById("fipca-menu-enlaces");
  var botonMenu = document.getElementById("fipca-menu-toggle");
  if (menu && botonMenu) {
    var barraNavegacion = botonMenu.closest(".fipca-nav");
    var puntoQuiebreMenu = window.matchMedia("(max-width: 1150px)");

    function cerrarMenu() {
      menu.hidden = true;
      botonMenu.setAttribute("aria-expanded", "false");
      botonMenu.setAttribute("aria-label", "Abrir navegación");
      botonMenu.title = "Abrir navegación";
      if (barraNavegacion) barraNavegacion.classList.remove("fipca-nav--menu-abierto");
    }

    function actualizarMenuPorAncho() {
      if (puntoQuiebreMenu.matches) {
        botonMenu.hidden = false;
        cerrarMenu();
      } else {
        botonMenu.hidden = true;
        menu.hidden = false;
        if (barraNavegacion) {
          barraNavegacion.classList.remove("fipca-nav--menu-abierto");
        }
      }
    }

    botonMenu.addEventListener("click", function () {
      var abierto = botonMenu.getAttribute("aria-expanded") === "true";
      if (abierto) {
        cerrarMenu();
      } else {
        menu.hidden = false;
        botonMenu.setAttribute("aria-expanded", "true");
        botonMenu.setAttribute("aria-label", "Cerrar navegación");
        botonMenu.title = "Cerrar navegación";
        if (barraNavegacion) barraNavegacion.classList.add("fipca-nav--menu-abierto");
        var primerEnlace = menu.querySelector("a[href]");
        if (primerEnlace) primerEnlace.focus();
      }
    });

    menu.addEventListener("click", function (evento) {
      if (evento.target.closest("a[href]") && puntoQuiebreMenu.matches) {
        cerrarMenu();
      }
    });

    document.addEventListener("click", function (evento) {
      if (puntoQuiebreMenu.matches &&
          !botonMenu.contains(evento.target) &&
          !menu.contains(evento.target)) {
        cerrarMenu();
      }
    });

    document.addEventListener("keydown", function (evento) {
      if (evento.key === "Escape" && botonMenu.getAttribute("aria-expanded") === "true") {
        cerrarMenu();
        botonMenu.focus();
      }
    });

    if (puntoQuiebreMenu.addEventListener) {
      puntoQuiebreMenu.addEventListener("change", actualizarMenuPorAncho);
    } else {
      puntoQuiebreMenu.addListener(actualizarMenuPorAncho);
    }
    actualizarMenuPorAncho();
  }

  /** Token CSRF publicado en el <head> por la plantilla. */
  Fipca.csrf = function () {
    var meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") || "" : "";
  };

  /**
   * Peticion JSON a la API.
   * - Adjunta la cookie de sesion (misma origen) y la cabecera CSRF.
   * - Si la sesion expiro (401) manda al login, salvo que se pida lo contrario.
   */
  Fipca.pedir = async function (ruta, opciones) {
    opciones = opciones || {};
    var cabeceras = Object.assign(
      { Accept: "application/json" },
      opciones.cabeceras || {}
    );
    var configuracion = {
      method: opciones.metodo || "GET",
      headers: cabeceras,
      credentials: "same-origin",
      cache: "no-store",
    };

    if (opciones.cuerpo !== undefined) {
      if (opciones.cuerpo instanceof FormData) {
        configuracion.body = opciones.cuerpo;
      } else {
        cabeceras["Content-Type"] = "application/json";
        configuracion.body = JSON.stringify(opciones.cuerpo);
      }
    }

    /* El servidor exige CSRF en todo metodo que cambia estado, con o sin
       cuerpo: los DELETE sin cuerpo tambien necesitan la cabecera. */
    var metodosSeguros = { GET: true, HEAD: true, OPTIONS: true, TRACE: true };
    var metodo = (opciones.metodo || "GET").toUpperCase();
    if (!metodosSeguros[metodo]) {
      cabeceras["X-CSRF-Token"] = Fipca.csrf();
    }

    var respuesta;
    /* Las solicitudes largas (analisis de un catalogo con IA) pueden
       cancelarse desde la interfaz: alIniciar entrega la funcion de cancelar y
       timeoutMs corta la espera si el servidor no responde. */
    if (typeof opciones.alProgreso === "function" &&
        opciones.cuerpo instanceof FormData) {
      respuesta = await new Promise(function (resolver, rechazar) {
        var solicitud = new XMLHttpRequest();
        var falloDeCierre = function (mensaje, agotadoTiempo) {
          var error = new Error(mensaje);
          error.cancelado = true;
          error.agotadoTiempo = Boolean(agotadoTiempo);
          return error;
        };
        if (opciones.timeoutMs) solicitud.timeout = opciones.timeoutMs;
        if (typeof opciones.alIniciar === "function") {
          opciones.alIniciar(function () {
            solicitud.abort();
          });
        }
        solicitud.open(configuracion.method, ruta, true);
        solicitud.withCredentials = true;
        Object.keys(cabeceras).forEach(function (nombre) {
          solicitud.setRequestHeader(nombre, cabeceras[nombre]);
        });
        solicitud.upload.addEventListener("progress", function (evento) {
          if (!evento.lengthComputable) return;
          opciones.alProgreso(
            Math.min(100, (evento.loaded / evento.total) * 100)
          );
        });
        solicitud.upload.addEventListener("load", function () {
          opciones.alProgreso(100);
        });
        solicitud.onload = function () {
          var datosRespuesta = {};
          try {
            datosRespuesta = JSON.parse(solicitud.responseText);
          } catch (error) {
            datosRespuesta = {};
          }
          resolver({
            status: solicitud.status,
            ok: solicitud.status >= 200 && solicitud.status < 300,
            json: function () {
              return Promise.resolve(datosRespuesta);
            },
          });
        };
        solicitud.onerror = function () {
          rechazar(
            new Error("No se pudo contactar con el servidor. Verifique su conexion.")
          );
        };
        solicitud.ontimeout = function () {
          rechazar(
            falloDeCierre(
              "El servidor tardo demasiado en responder. Intente de nuevo con " +
                "un archivo mas pequeno.",
              true
            )
          );
        };
        solicitud.onabort = function () {
          rechazar(falloDeCierre("La carga del archivo fue interrumpida."));
        };
        solicitud.send(configuracion.body);
      });
    } else {
      var controlador = null;
      var temporizador = null;
      if (opciones.timeoutMs && typeof window.AbortController === "function") {
        controlador = new window.AbortController();
        configuracion.signal = controlador.signal;
        temporizador = window.setTimeout(function () {
          controlador.abort();
        }, opciones.timeoutMs);
      }
      try {
        respuesta = await fetch(ruta, configuracion);
      } catch (error) {
        if (controlador && controlador.signal.aborted) {
          var errorTiempo = new Error(
            "La consulta superó el límite de espera. El servidor podría " +
              "completarla y guardarla de todos modos; actualice la conversación " +
              "antes de repetirla."
          );
          errorTiempo.agotadoTiempo = true;
          throw errorTiempo;
        }
        throw new Error("No se pudo contactar con el servidor. Verifique su conexion.");
      } finally {
        if (temporizador !== null) window.clearTimeout(temporizador);
      }
    }

    var datos = {};
    if (opciones.tipoRespuesta === "blob" && respuesta.ok) {
      datos = await respuesta.blob();
    } else {
      try {
        datos = await respuesta.json();
      } catch (error) {
        datos = {};
      }
    }

    if (respuesta.status === 401 && !opciones.noRedirigir) {
      Fipca.navegar("/login?expirada=1");
      throw new Error("Sesion expirada");
    }

    if (!respuesta.ok) {
      var errores = Array.isArray(datos.errores) ? datos.errores : [];
      var detalle;
      if (errores.length) {
        detalle = errores
          .map(function (item) {
            var etiqueta = item.etiqueta || item.campo || "Dato";
            var mensaje = item.mensaje || item.msg || "Revise este dato.";
            return etiqueta + ": " + mensaje;
          })
          .join("; ");
        if (errores.length > 1) {
          detalle = "Revise los siguientes datos: " + detalle;
        }
      } else {
        detalle = datos.mensaje || datos.detail;
      }
      if (Array.isArray(detalle)) {
        detalle = detalle
          .map(function (item) {
            return item.msg || "Dato invalido";
          })
          .join(". ");
      }
      var fallo = new Error(detalle || "Ocurrio un error inesperado.");
      fallo.estado = respuesta.status;
      fallo.datos = datos;
      throw fallo;
    }

    return datos;
  };

  Fipca.descargarXlsx = async function (ruta, nombre) {
    var tipoXlsx =
      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
    var archivo = await Fipca.pedir(ruta, {
      cabeceras: { Accept: tipoXlsx },
      tipoRespuesta: "blob",
    });
    if (
      !(archivo instanceof Blob) ||
      !archivo.size ||
      archivo.type !== tipoXlsx
    ) {
      throw new Error("El servidor no devolvió un archivo Excel válido.");
    }

    var url = URL.createObjectURL(archivo);
    var enlace = document.createElement("a");
    enlace.href = url;
    enlace.download = nombre;
    document.body.appendChild(enlace);
    enlace.click();
    enlace.remove();
    window.setTimeout(function () {
      URL.revokeObjectURL(url);
    }, 1000);
  };

  /**
   * Pide la contraseña actual para una operación sensible (step-up).
   * Devuelve la clave escrita o null si la persona cancela.
   */
  Fipca.confirmarPassword = async function (opciones) {
    opciones = opciones || {};
    if (!window.Swal) {
      console.error("SweetAlert2 no esta disponible; no se pudo pedir la confirmacion.");
      return null;
    }

    var resultado = await window.Swal.fire({
      icon: "warning",
      title: opciones.titulo || "Confirme la operación",
      text:
        opciones.texto ||
        "Ingrese su contraseña actual para continuar con esta operación.",
      input: "password",
      inputPlaceholder: "Contraseña actual",
      inputAttributes: {
        autocomplete: "current-password",
        autocapitalize: "off",
        spellcheck: "false",
      },
      showCancelButton: true,
      confirmButtonText: opciones.boton || "Confirmar",
      cancelButtonText: "Cancelar",
      reverseButtons: true,
      buttonsStyling: false,
      customClass: {
        popup: "fipca-alerta",
        confirmButton: "btn-fipca",
        cancelButton: "btn-fipca btn-fipca--fantasma",
        actions: "fipca-alerta__acciones",
      },
      // Sin `focusCancel` el cursor debe quedar en el campo, no en "Cancelar".
      didOpen: function () {
        var entrada = window.Swal.getInput();
        if (entrada) entrada.focus();
      },
      inputValidator: function (valor) {
        if (!valor) return "Ingrese su contraseña actual.";
        return undefined;
      },
    });

    if (!resultado.isConfirmed) return null;
    return resultado.value;
  };

  /** Muestra u oculta el bloque de aviso. */
  Fipca.aviso = function (elemento, mensaje, tipo) {
    if (!mensaje) {
      if (elemento) {
        elemento.hidden = true;
        elemento.textContent = "";
      }
      return Promise.resolve();
    }
    if (!window.Swal || !alertaToast) {
      console.error("SweetAlert2 no esta disponible; no se pudo mostrar el aviso.");
      return Promise.reject(new Error("No se pudo cargar el sistema de alertas."));
    }

    var clase =
      tipo === "exito"
        ? "success"
        : tipo === "info"
          ? "info"
          : tipo === "advertencia"
            ? "warning"
            : "error";
    if (clase === "error") {
      return window.Swal.fire({
        icon: clase,
        title: "No se pudo completar",
        text: mensaje,
        confirmButtonText: "Entendido",
        buttonsStyling: false,
        customClass: {
          popup: "fipca-alerta",
          confirmButton: "btn-fipca",
        },
      });
    }
    return alertaToast.fire({
      icon: clase,
      title: mensaje,
      customClass: { popup: "fipca-alerta fipca-alerta--toast" },
    });
  };

  Fipca.mensajeValidacionFormulario = function (formulario, mensajePredeterminado) {
    if (!formulario) return mensajePredeterminado || "Revise los campos e intente de nuevo.";

    var mensajes = Array.prototype.map
      .call(
        formulario.querySelectorAll(".p-error-validaciones:not(.d-none)"),
        function (elemento) {
          var mensaje = elemento.textContent.trim();
          var campo = elemento.closest(".campo-custom, .cuenta-campo");
          var etiqueta = campo && campo.querySelector("label");
          return mensaje
            ? (etiqueta ? etiqueta.textContent.trim() + ": " : "") + mensaje
            : "";
        }
      )
      .filter(Boolean);

    return mensajes.length
      ? "Revise estos datos: " + mensajes.join("; ")
      : mensajePredeterminado || "Revise los campos e intente de nuevo.";
  };

  /** Marca o limpia el error de un campo. */
  Fipca.errorCampo = function (entrada, texto) {
    if (!entrada) return;
    var identificador = entrada.getAttribute("aria-describedby") || "";
    var parrafo = document.getElementById(
      identificador.split(" ").filter(function (id) {
        return id.indexOf("error-") === 0;
      })[0] || ""
    );
    if (texto) {
      entrada.setAttribute("aria-invalid", "true");
      if (parrafo) parrafo.textContent = texto;
    } else {
      entrada.removeAttribute("aria-invalid");
      if (parrafo) parrafo.textContent = "";
    }
  };

  /** Alterna el estado de carga de un boton con spinner. */
  Fipca.cargando = function (boton, giro, activo, textoOcupado) {
    if (!boton) return;
    boton.disabled = activo;
    if (giro) giro.hidden = !activo;
    if (textoOcupado) {
      var etiqueta = boton.querySelector("span:last-child");
      if (!boton.dataset.textoOriginal) {
        boton.dataset.textoOriginal = etiqueta ? etiqueta.textContent : "";
      }
      if (etiqueta) {
        etiqueta.textContent = activo ? textoOcupado : boton.dataset.textoOriginal;
      }
    }
  };

  /** Confirma el cierre de sesion, la registra y vuelve al login. */
  Fipca.cerrarSesion = async function (boton) {
    if (boton) boton.disabled = true;
    var confirmacion = await window.Swal.fire({
      icon: "question",
      title: "¿Desea cerrar la sesión?",
      text: "Tendrá que ingresar nuevamente para volver al sistema.",
      showCancelButton: true,
      confirmButtonText: "Cerrar sesión",
      cancelButtonText: "Seguir aquí",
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
    if (!confirmacion.isConfirmed) {
      if (boton) boton.disabled = false;
      return;
    }

    try {
      await Fipca.pedir("/api/v1/auth/logout", { metodo: "POST", cuerpo: {} });
    } catch (error) {
      if (error.estado === 401) {
        Fipca.navegar("/login?expirada=1", true);
        return;
      }
      if (boton) boton.disabled = false;
      await Fipca.aviso(null, error.message, "error");
      return;
    }
    Fipca.navegar("/login?salida=1");
  };

  /* ---------------------------- Inicializacion ---------------------------- */

  document.addEventListener("click", function (evento) {
    if (evento.defaultPrevented || evento.button !== 0 ||
        evento.metaKey || evento.ctrlKey || evento.shiftKey || evento.altKey) {
      return;
    }

    var origen = evento.target;
    if (!(origen instanceof Element)) return;
    var enlace = origen.closest("a[href]");
    if (!enlace || enlace.hasAttribute("download") ||
        (enlace.target && enlace.target.toLowerCase() !== "_self") ||
        enlace.relList.contains("external")) {
      return;
    }

    var destino = new URL(enlace.href, window.location.href);
    if (destino.origin !== window.location.origin ||
        !["http:", "https:"].includes(destino.protocol) ||
        (destino.hash && destino.pathname === window.location.pathname &&
          destino.search === window.location.search)) {
      return;
    }

    Fipca.mostrarLoaderVista();
  });

  document.addEventListener("click", function (evento) {
    var salir = evento.target.closest("[data-cerrar-sesion]");
    if (salir) {
      evento.preventDefault();
      Fipca.cerrarSesion(salir);
      return;
    }

    var botonSync = evento.target.closest("[data-sincronizar]");
    if (botonSync) {
      evento.preventDefault();
      if (botonSync.disabled) return;
      solicitarSincronizacion(botonSync);
      return;
    }

    var ver = evento.target.closest("[data-ver-password]");
    if (ver) {
      var campo = ver.parentElement.querySelector("input");
      if (!campo) return;
      var oculto = campo.type === "password";
      campo.type = oculto ? "text" : "password";
      ver.setAttribute("aria-pressed", String(oculto));
      ver.setAttribute(
        "aria-label",
        oculto ? "Ocultar contrasena" : "Mostrar contrasena"
      );
    }
  });

  var CLAVE_SEGUIMIENTO_SYNC = "fipca:sincronizacion-dbisam:seguimiento";
  var seguimientoSyncActivo = false;
  var barraSincronizacion = null;
  var cancelacionEnCurso = false;

  function obtenerBarraSincronizacion() {
    if (barraSincronizacion && barraSincronizacion.isConnected) {
      return barraSincronizacion;
    }

    var barra = document.createElement("div");
    barra.id = "sync-barra-estado";
    barra.className = "fipca-sync-bar";
    barra.setAttribute("role", "status");
    barra.setAttribute("aria-live", "polite");

    var texto = document.createElement("span");
    texto.className = "fipca-sync-bar__texto";
    texto.textContent =
      "Sincronización DBISAM en curso. Puede seguir usando el sistema o cancelarla en cualquier momento.";

    var cancelar = document.createElement("button");
    cancelar.type = "button";
    cancelar.className = "btn-fipca btn-fipca--fantasma fipca-sync-bar__cancelar";
    cancelar.setAttribute("data-cancelar-sincronizacion", "");
    cancelar.textContent = "Cancelar sincronización";
    cancelar.addEventListener("click", solicitarCancelacionSincronizacion);

    barra.appendChild(texto);
    barra.appendChild(cancelar);
    document.body.appendChild(barra);
    barraSincronizacion = barra;
    return barra;
  }

  function mostrarBarraSincronizacion(estado) {
    var barra = obtenerBarraSincronizacion();
    var activa = estado && estado.ejecucion_en_curso;
    if (activa && activa.inicio) {
      var fecha = new Date(activa.inicio);
      if (!Number.isNaN(fecha.getTime())) {
        barra.querySelector(".fipca-sync-bar__texto").textContent =
          "Sincronización DBISAM en curso (iniciada " +
          fecha.toLocaleTimeString("es-VE", {
            hour: "2-digit",
            minute: "2-digit",
            timeZone: "America/Caracas",
          }) +
          "). Puede seguir usando el sistema o cancelarla en cualquier momento.";
      }
    }
    barra.hidden = false;
  }

  function cerrarBarraSincronizacion() {
    if (barraSincronizacion) barraSincronizacion.hidden = true;
  }

  function notificarSincronizacion(mensaje, tipo) {
    var tipos = {
      success: "exito",
      info: "info",
      warning: "advertencia",
      error: "error",
    };
    Fipca.aviso(null, mensaje, tipos[tipo] || "info").catch(function (error) {
      console.error("No se pudo mostrar el aviso de sincronización.", error);
    });
  }

  function leerSeguimientoSincronizacion() {
    try {
      var guardado = window.sessionStorage.getItem(CLAVE_SEGUIMIENTO_SYNC);
      return guardado ? JSON.parse(guardado) : null;
    } catch (error) {
      console.error("No se pudo recuperar el seguimiento de sincronización.", error);
      return null;
    }
  }

  function guardarSeguimientoSincronizacion(seguimiento) {
    try {
      window.sessionStorage.setItem(
        CLAVE_SEGUIMIENTO_SYNC,
        JSON.stringify(seguimiento)
      );
    } catch (error) {
      console.error("No se pudo guardar el seguimiento de sincronización.", error);
    }
  }

  function limpiarSeguimientoSincronizacion() {
    try {
      window.sessionStorage.removeItem(CLAVE_SEGUIMIENTO_SYNC);
    } catch (error) {
      console.error("No se pudo limpiar el seguimiento de sincronización.", error);
    }
  }

  function finalizarSeguimientoSincronizacion() {
    seguimientoSyncActivo = false;
    limpiarSeguimientoSincronizacion();
    cerrarBarraSincronizacion();
  }

  function mensajeAmigableErrorSincronizacion(error, accion) {
    if (error && error.estado === 409) {
      return "Ya hay una sincronización en curso. Espera a que termine antes de iniciar otra.";
    }
    if (error && error.estado === 503) {
      return (
        "No se pudo comprobar la fuente de datos o iniciar la sincronización. " +
        "Verifica que la carpeta de datos esté disponible y vuelve a intentarlo. " +
        "Si continúa, contacta al administrador."
      );
    }
    if (error && error.estado === 403) {
      return "No se pudo confirmar la acción. Verifica tu contraseña y que tengas permiso para sincronizar.";
    }
    if (error && error.estado === 401) {
      return "Tu sesión venció. Inicia sesión de nuevo antes de continuar.";
    }
    if (
      error &&
      error.message === "Ya hay una sincronización en curso."
    ) {
      return "Ya hay una sincronización en curso. Espera a que termine antes de iniciar otra.";
    }
    if (error && error.message === "No se pudo contactar con el servidor. Verifique su conexion.") {
      return "No se pudo contactar con el servidor. Verifica tu conexión y vuelve a intentarlo.";
    }
    return accion === "cancelar"
      ? "No se pudo cancelar la sincronización. Actualiza el estado antes de volver a intentarlo."
      : "No se pudo iniciar la sincronización. Verifica la conexión y vuelve a intentarlo.";
  }

  async function solicitarCancelacionSincronizacion() {
    if (cancelacionEnCurso) return;
    var passwordConfirmacion;
    try {
      passwordConfirmacion = await window.Fipca.confirmarPassword({
        titulo: "Cancelar sincronización",
        texto: "Ingrese su contraseña actual para detener la sincronización en curso.",
        boton: "Cancelar sincronización",
      });
    } catch (error) {
      notificarSincronizacion(
        "No se pudo pedir la confirmación de contraseña.",
        "error"
      );
      return;
    }
    if (!passwordConfirmacion) return;

    cancelacionEnCurso = true;
    var boton = barraSincronizacion
      ? barraSincronizacion.querySelector("[data-cancelar-sincronizacion]")
      : null;
    if (boton) boton.disabled = true;
    try {
      var respuesta = await window.Fipca.pedir(
        "/api/v1/sincronizacion/dbisam/cancelar",
        {
          metodo: "POST",
          cuerpo: { password_confirmacion: passwordConfirmacion },
        }
      );
      if (respuesta && respuesta.cancelada) {
        finalizarSeguimientoSincronizacion();
        notificarSincronizacion(
          "Sincronización cancelada. Es posible que algunos datos no se hayan actualizado.",
          "info"
        );
      } else {
        notificarSincronizacion(
          "No había una sincronización en curso.",
          "info"
        );
      }
    } catch (error) {
      console.error("No se pudo cancelar la sincronización.", error);
      notificarSincronizacion(
        mensajeAmigableErrorSincronizacion(error, "cancelar"),
        "error"
      );
    } finally {
      cancelacionEnCurso = false;
      if (boton) boton.disabled = false;
    }
  }

  async function solicitarSincronizacion(botonSync) {
    botonSync.disabled = true;
    var passwordConfirmacion = null;
    try {
      passwordConfirmacion = await window.Fipca.confirmarPassword({
        titulo: "Confirmar sincronización",
        texto:
          "Ingrese su contraseña actual para sincronizar los datos desde A2.",
        boton: "Sincronizar",
      });
    } catch (error) {
      botonSync.disabled = false;
      notificarSincronizacion(
        "No se pudo pedir la confirmación de contraseña.",
        "error"
      );
      return;
    }
    if (!passwordConfirmacion) {
      botonSync.disabled = false;
      return;
    }

    prepararSincronizacion(passwordConfirmacion)
      .then(function (seguimiento) {
        vigilarSincronizacion(seguimiento);
      })
      .catch(function (error) {
        botonSync.disabled = false;
        notificarSincronizacion(
          mensajeAmigableErrorSincronizacion(error, "iniciar"),
          "error"
        );
      });
  }

  function prepararSincronizacion(passwordConfirmacion) {
    return Fipca.pedir("/api/v1/sincronizacion/dbisam/estado").then(function (estado) {
      if (estado.en_curso) {
        throw new Error("Ya hay una sincronización en curso.");
      }

      var ultima = estado.ultima_ejecucion;
      var seguimiento = {
        ultimaEjecucionId: ultima ? ultima.id_ejecucion : null,
        iniciadoEn: Date.now(),
      };
      guardarSeguimientoSincronizacion(seguimiento);
      return Fipca.pedir("/api/v1/sincronizacion/dbisam", {
        metodo: "POST",
        cuerpo: { password_confirmacion: passwordConfirmacion },
      }).then(function () {
        return seguimiento;
      }, function (error) {
        limpiarSeguimientoSincronizacion();
        throw error;
      });
    });
  }

  function notificarResultadoSincronizacion(ejecucion) {
    if (ejecucion.resultado === "ok") {
      var escritas = ejecucion.filas_escritas || 0;
      notificarSincronizacion(
        escritas > 0
          ? "Sincronización completada. Se actualizaron " +
            escritas +
            " registros."
          : "Sincronización completada. Los datos ya estaban actualizados.",
        "success"
      );
    } else if (ejecucion.resultado === "parcial") {
      notificarSincronizacion(
        "La sincronización terminó parcialmente. Algunos datos se actualizaron y otros requieren revisión. Consulta Configuración > Sincronización antes de volver a intentarlo.",
        "warning"
      );
    } else if (ejecucion.resultado === "cancelada") {
      notificarSincronizacion(
        "Sincronización cancelada. Es posible que algunos datos no se hayan actualizado.",
        "info"
      );
    } else if (ejecucion.resultado === "no_disponible") {
      notificarSincronizacion(
        "No se pudo acceder a los archivos de origen. Verifica que la carpeta de datos esté disponible e inténtalo de nuevo.",
        "warning"
      );
    } else {
      notificarSincronizacion(
        "No se pudo completar la sincronización. Los datos podrían estar parcialmente actualizados. Revisa Configuración > Sincronización o contacta al administrador.",
        "error"
      );
    }
    window.dispatchEvent(new CustomEvent("fipca:sincronizacion-finalizada"));
  }

  function vigilarSincronizacion(seguimiento) {
    if (seguimientoSyncActivo) return;
    seguimientoSyncActivo = true;
    mostrarBarraSincronizacion();

    function consultarEstado() {
      if (!seguimientoSyncActivo) return;
      Fipca.pedir("/api/v1/sincronizacion/dbisam/estado", {
        noRedirigir: true,
      })
        .then(function (estado) {
          if (!seguimientoSyncActivo) return;
          var ultima = estado.ultima_ejecucion;
          var ejecucionNueva =
            ultima &&
            (seguimiento.ultimaEjecucionId === null ||
              Number(ultima.id_ejecucion) > Number(seguimiento.ultimaEjecucionId));

          if (estado.en_curso) {
            mostrarBarraSincronizacion(estado);
          }

          if (ejecucionNueva && ultima.resultado !== "en_curso" && ultima.fin) {
            finalizarSeguimientoSincronizacion();
            notificarResultadoSincronizacion(ultima);
            return;
          }

          if (
            !ejecucionNueva &&
            !estado.en_curso &&
            Date.now() - seguimiento.iniciadoEn >= 60000
          ) {
            finalizarSeguimientoSincronizacion();
            notificarSincronizacion(
              "La petición fue aceptada, pero no se registró una nueva ejecución. Revisa el log del servidor y la ruta DBISAM antes de reintentar.",
              "error"
            );
            return;
          }

          window.setTimeout(consultarEstado, 3000);
        })
        .catch(function (error) {
          if (error.estado === 401) {
            finalizarSeguimientoSincronizacion();
            notificarSincronizacion(
              "La sesión expiró. Inicia sesión de nuevo para consultar el resultado de la sincronización.",
              "warning"
            );
            return;
          }
          console.error("No se pudo consultar el estado de sincronización.", error);
          window.setTimeout(consultarEstado, 10000);
        });
    }

    consultarEstado();
  }

  var seguimientoPendiente = leerSeguimientoSincronizacion();
  if (seguimientoPendiente) {
    vigilarSincronizacion(seguimientoPendiente);
  } else {
    Fipca.pedir("/api/v1/sincronizacion/dbisam/estado", { noRedirigir: true })
      .then(function (estado) {
        if (estado.en_curso && estado.ejecucion_en_curso) {
          guardarSeguimientoSincronizacion({
            ultimaEjecucionId: estado.ejecucion_en_curso.id_ejecucion,
            iniciadoEn: Date.now(),
          });
          vigilarSincronizacion({
            ultimaEjecucionId: estado.ejecucion_en_curso.id_ejecucion,
            iniciadoEn: Date.now(),
          });
        }
      })
      .catch(function (error) {
        console.error("No se pudo comprobar si hay una sincronización en curso.", error);
      });
  }

  window.Fipca = Fipca;
})();
