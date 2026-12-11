(function () {
  "use strict";

  var POPUP_CLASS = "fipca-tour-popover";
  var SELECTOR_CONTROLES_PERMITIDOS =
    '.modal.show [data-bs-dismiss="modal"], dialog[open] [aria-label^="Cerrar"], dialog[open] [data-tour-dismiss]';
  var controladorActivo = null;
  var elementoTourActivo = null;
  var tourActivo = null;
  var controlesDelPaso = [];
  var pasosTours = window.FIPCA_TOUR_STEPS || {};

  function elementoVisible(elemento) {
    if (!(elemento instanceof HTMLElement) || !elemento.isConnected) return false;

    for (var actual = elemento; actual; actual = actual.parentElement) {
      if (actual.hidden || actual.getAttribute("aria-hidden") === "true") {
        return false;
      }

      var estilo = window.getComputedStyle(actual);
      if (
        estilo.display === "none" ||
        estilo.visibility === "hidden" ||
        estilo.visibility === "collapse"
      ) {
        return false;
      }
    }

    var rectangulo = elemento.getBoundingClientRect();
    return rectangulo.width > 0 && rectangulo.height > 0;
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

  function cerrarPreferenciaVentas() {
    var detalles = document.getElementById("ventas-preferencia");
    if (detalles) detalles.open = false;
  }

  function restaurarControlesDelPaso() {
    controlesDelPaso.forEach(function (estado) {
      if (estado.control.isConnected) {
        estado.control.disabled = estado.deshabilitado;
      }
    });
    controlesDelPaso = [];
    elementoTourActivo = null;
  }

  function prepararControlesDelPaso(elemento) {
    restaurarControlesDelPaso();
    if (!(elemento instanceof Element)) return;

    elementoTourActivo = elemento;
    var selectorBotones =
      "button, input[type='button'], input[type='submit'], input[type='reset']";
    var botones = Array.prototype.slice.call(
      elemento.querySelectorAll(selectorBotones)
    );
    if (elemento.matches(selectorBotones)) botones.unshift(elemento);
    botones.forEach(function (boton) {
      if (boton.matches(SELECTOR_CONTROLES_PERMITIDOS)) return;
      controlesDelPaso.push({
        control: boton,
        deshabilitado: boton.disabled,
      });
      boton.disabled = true;
    });
  }

  function detenerTourActivo() {
    var controlador = controladorActivo;
    controladorActivo = null;
    tourActivo = null;
    restaurarControlesDelPaso();
    if (controlador) controlador.destroy();
  }

  function bloquearInteraccionesDelPaso(evento) {
    if (!tourActivo || !elementoTourActivo) return;
    var origen = evento.target instanceof Element ? evento.target : null;
    if (!origen) return;
    if (!evento.isTrusted && origen.closest('[role="tab"]')) return;

    var enNavegacionDashboard =
      tourActivo === "dashboard" &&
      origen.closest('[data-tour="nav-header"]');
    if (!elementoTourActivo.contains(origen) && !enNavegacionDashboard) return;

    var control = origen.closest(
      "button, input[type='button'], input[type='submit'], " +
        "input[type='reset'], a[href], summary, [role='button'], [role='tab']"
    );
    if (
      !control ||
      !elementoTourActivo.contains(control) ||
      control.matches(SELECTOR_CONTROLES_PERMITIDOS)
    ) {
      return;
    }

    evento.preventDefault();
    evento.stopImmediatePropagation();
  }

  function prepararPasos(pasos) {
    var resultado = pasos.reduce(function (resultado, paso) {
      if (!paso.element) return resultado;

      var elementos = document.querySelectorAll(paso.element);
      var objetivo = Array.prototype.find.call(elementos, elementoVisible);
      if (!objetivo) {
        objetivo = elementos[0];
        if (objetivo) {
          var panel = objetivo.closest("[data-panel-view]");
          if (panel) {
            var pestaña = document.querySelector(
              '[aria-controls="' + panel.id + '"]'
            );
            if (pestaña) pestaña.click();
            objetivo = Array.prototype.find.call(
              document.querySelectorAll(paso.element),
              elementoVisible
            );
          }
        }
      }
      if (!objetivo) return resultado;

      resultado.push(
        Object.assign({}, paso, {
          element: objetivo,
          popover: Object.assign({}, paso.popover, {
            popoverClass: POPUP_CLASS,
          }),
        })
      );
      return resultado;
    }, []);

    if (resultado.length) {
      var primerPanel = resultado[0].element.closest("[data-panel-view]");
      if (primerPanel) {
        var primerTab = document.querySelector(
          '[aria-controls="' + primerPanel.id + '"]'
        );
        if (primerTab) primerTab.click();
      }
    }
    return resultado;
  }

  function iniciarTour(nombre) {
    var pasos = pasosTours[nombre];
    if (!Array.isArray(pasos)) {
      mostrarAviso("No se encontró la ayuda interactiva solicitada.");
      return;
    }

    var pasosVisibles = prepararPasos(pasos);
    if (!pasosVisibles.length) {
      mostrarAviso("No hay elementos visibles para iniciar esta ayuda.");
      return;
    }

    var crearDriver = window.driver && window.driver.js && window.driver.js.driver;
    if (typeof crearDriver !== "function") {
      mostrarAviso("No se pudo cargar la librería de ayuda interactiva.");
      return;
    }

    if (controladorActivo) controladorActivo.destroy();
    restaurarControlesDelPaso();
    tourActivo = null;

    var nuevoControlador;
    nuevoControlador = crearDriver({
      animate: true,
      allowClose: true,
      allowKeyboardControl: true,
      disableActiveInteraction: true,
      allowedElements: function () {
        return document.querySelectorAll(SELECTOR_CONTROLES_PERMITIDOS);
      },
      overlayColor: "rgba(12, 20, 36, 0.72)",
      overlayOpacity: 0.72,
      popoverClass: POPUP_CLASS,
      showProgress: true,
      progressText: "{{current}} de {{total}}",
      nextBtnText: "Siguiente",
      prevBtnText: "Anterior",
      doneBtnText: "Finalizar",
      closeBtnLabel: "Cerrar ayuda",
      steps: pasosVisibles,
      onHighlighted: function (elemento) {
        prepararControlesDelPaso(elemento);
        var detallesPreferencia = document.getElementById("ventas-preferencia");
        if (
          detallesPreferencia &&
          detallesPreferencia.open &&
          (!elemento || !detallesPreferencia.contains(elemento))
        ) {
          detallesPreferencia.open = false;
        }
        if (!elemento) return;
        var panel = elemento.closest("[data-panel-view]");
        if (!panel && elemento.getAttribute("aria-controls")) {
          panel = document.getElementById(
            elemento.getAttribute("aria-controls")
          );
        }
        if (!panel) return;
        var pestaña = document.querySelector(
          '[aria-controls="' + panel.id + '"]'
        );
        if (pestaña) pestaña.click();
      },
      onDestroyed: function () {
        cerrarPreferenciaVentas();
        if (controladorActivo === nuevoControlador) {
          restaurarControlesDelPaso();
          controladorActivo = null;
          tourActivo = null;
        }
      },
    });

    controladorActivo = nuevoControlador;
    tourActivo = nombre;
    nuevoControlador.drive();
  }

  function destruirTourAlCerrar(evento) {
    if (!controladorActivo || !evento.target) return;
    if (
      evento.target.matches(".modal") ||
      evento.target instanceof HTMLDialogElement
    ) {
      detenerTourActivo();
    }
  }

  function destruirTourAntesDeEscape(evento) {
    if (evento.key !== "Escape" || !controladorActivo) return;

    var modalBootstrap = document.querySelector(".modal.show");
    var dialogo = document.querySelector(
      'dialog[open]:not(.driver-popover)'
    );
    if (!modalBootstrap && !dialogo) return;

    detenerTourActivo();

    if (modalBootstrap) {
      var Modal = window.bootstrap && window.bootstrap.Modal;
      var instancia = Modal && Modal.getInstance(modalBootstrap);
      if (instancia) {
        instancia.hide();
        return;
      }

      var botonCerrar = modalBootstrap.querySelector(
        '[data-bs-dismiss="modal"]'
      );
      if (botonCerrar) botonCerrar.click();
      return;
    }

    dialogo.dispatchEvent(new Event("cancel", { cancelable: true }));
    if (dialogo.open) dialogo.close();
  }

  document.addEventListener("click", function (evento) {
    var origen = evento.target instanceof Element ? evento.target : null;
    var boton = origen && origen.closest("[data-tour-start]");
    if (!boton) return;

    evento.preventDefault();
    iniciarTour(boton.getAttribute("data-tour-start"));
  });

  document.addEventListener("hide.bs.modal", destruirTourAlCerrar, true);
  document.addEventListener("cancel", destruirTourAlCerrar, true);
  document.addEventListener("close", destruirTourAlCerrar, true);
  document.addEventListener("keydown", destruirTourAntesDeEscape, true);
  document.addEventListener("click", bloquearInteraccionesDelPaso, true);

  window.FipcaTours = {
    iniciar: iniciarTour,
    detener: detenerTourActivo,
  };
})();
