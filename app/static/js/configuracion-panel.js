/* Navegacion lateral de la vista de configuracion. */
(function () {
  "use strict";

  var contenedor = document.querySelector(".configuracion-panel");
  if (!contenedor) return;

  var pestañas = Array.prototype.slice.call(
    contenedor.querySelectorAll(".configuracion-panel__tab")
  );
  var vistas = Array.prototype.slice.call(
    contenedor.querySelectorAll(".configuracion-vista")
  );

  function mostrar(nombre, guardar) {
    pestañas.forEach(function (pestaña) {
      var activa = pestaña.getAttribute("data-panel") === nombre;
      pestaña.classList.toggle("is-active", activa);
      pestaña.setAttribute("aria-selected", activa ? "true" : "false");
      pestaña.tabIndex = activa ? 0 : -1;
    });

    vistas.forEach(function (vista) {
      var activa = vista.getAttribute("data-panel-view") === nombre;
      vista.hidden = !activa;
      vista.classList.toggle("is-active", activa);
    });

    if (guardar) {
      try {
        localStorage.setItem("fipca-configuracion-panel", nombre);
      } catch (error) {
        // La vista sigue funcionando si el navegador bloquea el almacenamiento.
      }
    }
  }

  pestañas.forEach(function (pestaña, indice) {
    pestaña.addEventListener("click", function () {
      mostrar(pestaña.getAttribute("data-panel"), true);
    });

    pestaña.addEventListener("keydown", function (evento) {
      if (!["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home", "End"].includes(evento.key)) {
        return;
      }
      evento.preventDefault();

      var siguiente = indice;
      if (evento.key === "Home") siguiente = 0;
      else if (evento.key === "End") siguiente = pestañas.length - 1;
      else if (evento.key === "ArrowRight" || evento.key === "ArrowDown") {
        siguiente = (indice + 1) % pestañas.length;
      } else {
        siguiente = (indice - 1 + pestañas.length) % pestañas.length;
      }

      pestañas[siguiente].focus();
      pestañas[siguiente].click();
    });
  });

  var nombreGuardado = null;
  var parametros = new URLSearchParams(window.location.search);
  var seccionUrl = parametros.get("seccion");
  var seccionesValidas = pestañas.map(function (pestaña) {
    return pestaña.getAttribute("data-panel");
  });
  if (seccionUrl && seccionesValidas.includes(seccionUrl)) {
    nombreGuardado = seccionUrl;
  }
  if (!nombreGuardado) {
    try {
      nombreGuardado = localStorage.getItem("fipca-configuracion-panel");
    } catch (error) {
      nombreGuardado = null;
    }
  }
  var disponible = pestañas.some(function (pestaña) {
    return pestaña.getAttribute("data-panel") === nombreGuardado;
  });
  mostrar(disponible ? nombreGuardado : "general", false);

  window.FipcaConfiguracion = {
    mostrar: mostrar,
  };
})();
