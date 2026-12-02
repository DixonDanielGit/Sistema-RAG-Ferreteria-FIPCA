/* Recorrido de bienvenida que se abre solo en el Dashboard la primera vez que
   cada cuenta inicia sesion. Es independiente del boton de ayuda de cada
   modulo: ese boton sigue mostrando la guia completa del modulo. */
(function () {
  "use strict";

  var CLAVE_ESTADO = "fipca-tour-global";
  var POPUP_CLASS = "fipca-tour-popover";
  var CONFIG = window.FIPCA_TOUR_GLOBAL || {};
  var MODULOS = Array.isArray(CONFIG.modulos) ? CONFIG.modulos : [];
  var USUARIO = document.body.getAttribute("data-tour-global-usuario") || "";

  var controlador = null;
  var iniciado = false;
  var avanzando = false;
  var finalizado = false;

  function leerEstado() {
    try {
      var guardado = sessionStorage.getItem(CLAVE_ESTADO);
      if (!guardado) return null;
      var estado = JSON.parse(guardado);
      if (!estado || estado.usuario !== USUARIO) {
        sessionStorage.removeItem(CLAVE_ESTADO);
        return null;
      }
      return estado;
    } catch (error) {
      return null;
    }
  }

  function guardarEstado(estado) {
    try {
      estado.usuario = USUARIO;
      sessionStorage.setItem(CLAVE_ESTADO, JSON.stringify(estado));
    } catch (error) {
      /* Sin sessionStorage el recorrido funciona, pero no se reanuda. */
    }
  }

  function limpiarEstado() {
    try {
      sessionStorage.removeItem(CLAVE_ESTADO);
    } catch (error) {
      /* Nada que limpiar. */
    }
  }

  function mostrarAviso(mensaje) {
    if (window.Fipca && typeof window.Fipca.aviso === "function") {
      window.Fipca.aviso(null, mensaje, "info").catch(function (error) {
        console.error("No se pudo mostrar el aviso del tour.", error);
      });
      return;
    }
    console.error(mensaje);
  }

  function respetaMovimientoReducido() {
    return Boolean(
      window.matchMedia &&
        window.matchMedia("(prefers-reduced-motion: reduce)").matches
    );
  }

  function moduloPermitido(modulo) {
    if (!modulo.ancla) return true;
    return Boolean(document.querySelector(modulo.ancla));
  }

  function modulosDisponibles() {
    return MODULOS.filter(moduloPermitido);
  }

  function indiceDeModulo(id, disponibles) {
    for (var i = 0; i < disponibles.length; i += 1) {
      if (disponibles[i].id === id) return i;
    }
    return -1;
  }

  function buscarPaso(tour, selector) {
    var pasos = (window.FIPCA_TOUR_STEPS || {})[tour] || [];
    for (var i = 0; i < pasos.length; i += 1) {
      if (pasos[i].element === selector) return pasos[i];
    }
    return null;
  }

  function pasosDeModulo(modulo) {
    var seleccionados = (modulo.pasos || [])
      .map(function (selector) {
        return buscarPaso(modulo.tour, selector);
      })
      .filter(Boolean);

    if (!seleccionados.length) return [];
    if (
      window.FipcaTours &&
      typeof window.FipcaTours.prepararPasos === "function"
    ) {
      return window.FipcaTours.prepararPasos(seleccionados);
    }
    return seleccionados;
  }

  function pasoBienvenida() {
    return {
      popover: {
        title: "Bienvenido al sistema",
        description:
          "Le mostraremos rápidamente los módulos principales. Puede avanzar con Siguiente o dejar el recorrido con «Saltar tour»; esta guía no volverá a abrirse sola si la salta.",
      },
    };
  }

  function pasoTransicion(siguiente) {
    return {
      popover: {
        title: "Continuemos",
        description: siguiente
          ? "A continuación veremos " + siguiente.nombre + "."
          : "Para terminar, volveremos al Dashboard.",
      },
    };
  }

  function pasoCierre() {
    return {
      popover: {
        title: "Guía completada",
        description:
          "Ya conoce los módulos principales. Puede abrir la ayuda detallada de cada módulo con el botón de interrogación o repetir este recorrido desde Configuración → General.",
      },
    };
  }

  function marcarVisto() {
    if (!window.Fipca || typeof window.Fipca.pedir !== "function") {
      return Promise.resolve();
    }
    return window.Fipca.pedir("/api/v1/preferencias/tour-global", {
      metodo: "PUT",
      cuerpo: { visto: true },
    }).catch(function (error) {
      console.error("No se pudo guardar el tour como visto.", error);
    });
  }

  function destruir() {
    if (controlador) {
      try {
        controlador.destroy();
      } catch (error) {
        console.error("No se pudo cerrar el tour.", error);
      }
      controlador = null;
    }
  }

  function pausar() {
    limpiarEstado();
    destruir();
  }

  function terminar(mensaje) {
    finalizado = true;
    limpiarEstado();
    marcarVisto().then(function () {
      destruir();
      mostrarAviso(mensaje);
    });
  }

  function saltarTour() {
    finalizado = true;
    limpiarEstado();
    marcarVisto().then(function () {
      destruir();
      mostrarAviso(
        "Puede volver a ver la guía en Configuración → General."
      );
    });
  }

  function irAlSiguiente(modulo) {
    var disponibles = modulosDisponibles();
    var indice = indiceDeModulo(modulo.id, disponibles);
    var siguiente = indice >= 0 ? disponibles[indice + 1] : null;

    avanzando = true;
    if (siguiente) {
      guardarEstado({
        fase: "modulos",
        modulo: siguiente.id,
        ruta: siguiente.ruta,
      });
      window.location.href = siguiente.ruta;
      return;
    }

    guardarEstado({ fase: "cierre", ruta: "/dashboard" });
    window.location.href = "/dashboard";
  }

  function inyectarSaltar(popover) {
    var footer = popover.footer;
    if (!footer || footer.querySelector(".fipca-tour-skip")) return;

    var boton = document.createElement("button");
    boton.type = "button";
    boton.className = "fipca-tour-skip";
    boton.textContent = "Saltar tour";
    boton.addEventListener("click", function (evento) {
      evento.preventDefault();
      evento.stopPropagation();
      boton.disabled = true;
      saltarTour();
    });

    var navegacion =
      popover.nextButton && popover.nextButton.parentElement;
    if (navegacion && navegacion.parentElement === footer) {
      footer.insertBefore(boton, navegacion);
    } else {
      footer.appendChild(boton);
    }
  }

  function revelarPanel(elemento) {
    if (!elemento) return;
    var panel = elemento.closest("[data-panel-view]");
    if (!panel && elemento.getAttribute("aria-controls")) {
      panel = document.getElementById(elemento.getAttribute("aria-controls"));
    }
    if (!panel) return;
    var pestaña = document.querySelector(
      '[aria-controls="' + panel.id + '"]'
    );
    if (pestaña) pestaña.click();
  }

  function crearDriver(pasos, textoFinal) {
    var crearDriver =
      window.driver && window.driver.js && window.driver.js.driver;
    if (typeof crearDriver !== "function") {
      mostrarAviso("No se pudo cargar la librería de ayuda interactiva.");
      return;
    }

    destruir();

    var nuevo;
    nuevo = crearDriver({
      animate: !respetaMovimientoReducido(),
      allowClose: true,
      allowKeyboardControl: true,
      disableActiveInteraction: false,
      allowedElements: function () {
        return document.querySelectorAll(
          '.modal.show [data-bs-dismiss="modal"], dialog[open] [aria-label^="Cerrar"], dialog[open] [data-tour-dismiss]'
        );
      },
      overlayColor: "rgba(12, 20, 36, 0.72)",
      overlayOpacity: 0.72,
      popoverClass: POPUP_CLASS,
      showProgress: true,
      progressText: "{{current}} de {{total}}",
      nextBtnText: "Siguiente",
      prevBtnText: "Anterior",
      doneBtnText: textoFinal || "Continuar",
      closeBtnLabel: "Cerrar guía",
      steps: pasos,
      onHighlighted: function (elemento) {
        revelarPanel(elemento);
      },
      onPopoverRender: function (popover) {
        inyectarSaltar(popover);
      },
      onDestroyed: function () {
        if (controlador === nuevo) controlador = null;
        /* X, Escape o clic fuera solo pausan esta sesión: el tour volverá a
           aparecer en el próximo inicio de sesión. */
        if (!finalizado && !avanzando) limpiarEstado();
      },
    });

    controlador = nuevo;
    nuevo.drive();
  }

  function iniciarModulo(modulo, disponibles) {
    if (location.pathname !== modulo.ruta) {
      guardarEstado({
        fase: "modulos",
        modulo: modulo.id,
        ruta: modulo.ruta,
      });
      window.location.href = modulo.ruta;
      return;
    }

    var contenido = pasosDeModulo(modulo);
    if (!contenido.length) {
      irAlSiguiente(modulo);
      return;
    }

    var pasos = [];
    if (modulo.id === "dashboard") pasos.push(pasoBienvenida());
    pasos = pasos.concat(contenido);

    var indice = indiceDeModulo(modulo.id, disponibles);
    var siguiente = indice >= 0 ? disponibles[indice + 1] : null;
    var transicion = pasoTransicion(siguiente);
    transicion.popover.onDoneClick = function () {
      irAlSiguiente(modulo);
    };
    pasos.push(transicion);

    crearDriver(pasos, "Continuar");
  }

  function iniciarCierre() {
    if (location.pathname !== "/dashboard") {
      guardarEstado({ fase: "cierre", ruta: "/dashboard" });
      window.location.href = "/dashboard";
      return;
    }

    var paso = pasoCierre();
    paso.popover.onDoneClick = function () {
      terminar("Guía completada. Puede repetirla desde Configuración → General.");
    };
    crearDriver([paso], "Finalizar");
  }

  function iniciarDesdeCero(disponibles) {
    if (!disponibles.length) return;
    var indice = indiceDeModulo("dashboard", disponibles);
    if (indice < 0) indice = 0;
    guardarEstado({
      fase: "modulos",
      modulo: disponibles[indice].id,
      ruta: disponibles[indice].ruta,
    });
    iniciarModulo(disponibles[indice], disponibles);
  }

  function arrancar() {
    if (iniciado) return;
    iniciado = true;

    var estado = leerEstado();
    var pendiente = document.body.getAttribute("data-tour-global") === "pendiente";
    var disponibles = modulosDisponibles();

    if (estado && estado.fase === "cierre") {
      if (location.pathname === "/dashboard") {
        iniciarCierre();
        return;
      }
      limpiarEstado();
      if (pendiente) iniciarDesdeCero(disponibles);
      return;
    }

    if (estado && estado.fase === "modulos") {
      var indice = indiceDeModulo(estado.modulo, disponibles);
      if (indice >= 0 && location.pathname === estado.ruta) {
        iniciarModulo(disponibles[indice], disponibles);
        return;
      }
      /* El usuario navegó por su cuenta: se cancela y no se marca como visto. */
      limpiarEstado();
      if (pendiente) iniciarDesdeCero(disponibles);
      return;
    }

    if (pendiente) iniciarDesdeCero(disponibles);
  }

  function prepararBotonReinicio() {
    var boton = document.getElementById("reiniciar-tour-global");
    if (!boton) return;
    var aviso = document.getElementById("aviso-tour-global");

    boton.addEventListener("click", function () {
      boton.disabled = true;
      if (aviso) {
        aviso.hidden = true;
        aviso.textContent = "";
      }

      if (!window.Fipca || typeof window.Fipca.pedir !== "function") {
        boton.disabled = false;
        return;
      }

      window.Fipca.pedir("/api/v1/preferencias/tour-global", {
        metodo: "PUT",
        cuerpo: { visto: false },
      })
        .then(function () {
          limpiarEstado();
          window.location.href = "/dashboard";
        })
        .catch(function (error) {
          if (aviso) {
            aviso.textContent =
              "No se pudo reiniciar la guía. Revise la conexión e intente de nuevo. " +
              error.message;
            aviso.hidden = false;
          }
        })
        .then(function () {
          boton.disabled = false;
        });
    });
  }

  function programarArranque() {
    if (document.readyState === "complete") {
      window.setTimeout(arrancar, 200);
      return;
    }
    window.addEventListener(
      "load",
      function () {
        window.setTimeout(arrancar, 200);
      },
      { once: true }
    );
  }

  prepararBotonReinicio();
  programarArranque();

  window.FipcaTourGlobal = {
    detener: pausar,
    saltar: saltarTour,
  };
})();
