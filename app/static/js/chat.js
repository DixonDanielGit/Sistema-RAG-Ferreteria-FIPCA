(function () {
  "use strict";

  var compositor = document.getElementById("compositor-chat");
  var entrada = document.getElementById("entrada-chat");
  var botonEnviar = document.getElementById("boton-enviar-chat");
  var estado = document.getElementById("estado-chat");
  var contador = document.getElementById("contador-chat");
  var panelSesiones = document.getElementById("panel-sesiones");
  var botonAbrirSesiones = document.getElementById("abrir-sesiones");
  var botonCerrarSesiones = document.getElementById("cerrar-sesiones");
  var veloSesiones = document.querySelector(".chat__sesiones-velo");
  var botonNuevaConversacion = document.getElementById(
    "boton-nueva-conversacion"
  );

  if (!compositor || !entrada || !botonEnviar || !estado || !contador) return;

  function actualizarEntrada() {
    botonEnviar.disabled = !entrada.value.trim();
    contador.textContent = entrada.value.length + " / 500";
    estado.hidden = true;
    estado.textContent = "";
    entrada.style.height = "auto";
    entrada.style.height = Math.min(entrada.scrollHeight, 150) + "px";
  }

  entrada.addEventListener("input", actualizarEntrada);

  function establecerPanelSesiones(abierto) {
    if (!panelSesiones || !botonAbrirSesiones || !veloSesiones) return;

    panelSesiones.dataset.abierto = abierto ? "true" : "false";
    botonAbrirSesiones.setAttribute("aria-expanded", String(abierto));
    veloSesiones.hidden = !abierto;
    if (abierto && botonCerrarSesiones) botonCerrarSesiones.focus();
    if (!abierto) botonAbrirSesiones.focus();
  }

  if (botonAbrirSesiones) {
    botonAbrirSesiones.addEventListener("click", function () {
      establecerPanelSesiones(true);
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

  if (botonNuevaConversacion) {
    botonNuevaConversacion.addEventListener("click", function () {
      entrada.value = "";
      actualizarEntrada();
      establecerPanelSesiones(false);
      entrada.focus();
    });
  }

  entrada.addEventListener("keydown", function (evento) {
    if (evento.key !== "Enter" || evento.shiftKey) return;
    evento.preventDefault();
    informarNoConectado();
  });

  function informarNoConectado() {
    if (!entrada.value.trim()) return;

    estado.textContent =
      "No se envió la consulta: el chat aún no está conectado al sistema de ventas.";
    estado.hidden = false;
  }

  botonEnviar.addEventListener("click", informarNoConectado);

  document.querySelectorAll("[data-chat-sugerencia]").forEach(function (boton) {
    boton.addEventListener("click", function () {
      entrada.value = boton.getAttribute("data-chat-sugerencia") || "";
      actualizarEntrada();
      entrada.focus();
    });
  });

  actualizarEntrada();
})();
