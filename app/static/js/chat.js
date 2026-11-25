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

  if (botonNuevaConversacion) {
    botonNuevaConversacion.addEventListener("click", crearConversacion);
  }

  function listaSesiones() {
    return panelSesiones
      ? panelSesiones.querySelector(".chat__sesiones-lista")
      : null;
  }

  function textoSeguro(texto) {
    var nodo = document.createElement("span");
    nodo.textContent = texto || "";
    return nodo.textContent;
  }

  async function cargarConversaciones() {
    var lista = listaSesiones();
    if (!lista) return;
    lista.replaceChildren();
    try {
      var respuesta = await Fipca.pedir("/api/v1/chat/conversaciones");
      var datos = await respuesta.json();
      var conversaciones = respuesta.ok
        ? (datos.conversaciones || [])
        : [];

      if (!conversaciones.length) {
        var vacia = document.createElement("li");
        vacia.className = "chat__sesiones-nota";
        vacia.textContent = "Aún no hay conversaciones guardadas.";
        lista.appendChild(vacia);
        return;
      }

      conversaciones.forEach(function (conversacion) {
        var item = document.createElement("li");
        var boton = document.createElement("button");
        boton.type = "button";
        boton.className = "chat__sesion";
        boton.textContent = textoSeguro(conversacion.titulo);
        boton.addEventListener("click", function () {
          establecerPanelSesiones(false);
          entrada.focus();
        });
        item.appendChild(boton);
        lista.appendChild(item);
      });
    } catch (error) {
      var fallo = document.createElement("li");
      fallo.className = "chat__sesiones-nota";
      fallo.textContent = "No se pudo cargar el historial.";
      lista.appendChild(fallo);
    }
  }

  async function crearConversacion() {
    try {
      await Fipca.pedir("/api/v1/chat/conversaciones", {
        metodo: "POST",
        cuerpo: { titulo: "Nueva conversacion" },
      });
      entrada.value = "";
      actualizarEntrada();
      establecerPanelSesiones(false);
      await cargarConversaciones();
      entrada.focus();
    } catch (error) {
      estado.textContent = "No se pudo crear la conversacion.";
      estado.hidden = false;
    }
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
