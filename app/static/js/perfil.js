/* Edicion del perfil y de la fotografia de la cuenta actual. */
import { inicializarValidacionFormulario } from "/static/js/expresionesRegulares.js";

(function () {
  "use strict";

  var form = document.getElementById("form-perfil");
  if (!form) return;
  var validador = inicializarValidacionFormulario(form);

  var modalElemento = document.getElementById("modal-perfil");
  var modal = window.bootstrap.Modal.getOrCreateInstance(modalElemento);
  var imagenes = [
    document.getElementById("imagen-perfil"),
    document.getElementById("vista-previa-imagen"),
  ];
  var campoArchivo = document.getElementById("archivo-perfil");
  var botonQuitar = document.getElementById("quitar-imagen");
  var notaImagen = document.getElementById("nota-imagen-perfil");
  var campoPasswordConfirmacion = document.getElementById(
    "perfil-password-confirmacion"
  );
  var correoInicial = form.elements["correo"]
    ? form.elements["correo"].value
    : "";
  var avatarPredeterminado = "/static/img/avatar-default.svg";
  var urlTemporal = null;
  var archivoSeleccionado = null;
  var fuenteGuardada = imagenes[0].getAttribute("src");

  function mostrarImagen(fuente) {
    imagenes.forEach(function (elemento) {
      elemento.src = fuente;
    });
  }

  function liberarVistaPrevia() {
    if (urlTemporal) URL.revokeObjectURL(urlTemporal);
    urlTemporal = null;
    archivoSeleccionado = null;
    campoArchivo.value = "";
    mostrarImagen(fuenteGuardada);
    notaImagen.textContent = "La imagen seleccionada se guarda al confirmar los cambios.";
    notaImagen.removeAttribute("data-tipo");
  }

  imagenes.forEach(function (elemento) {
    elemento.addEventListener("error", function () {
      elemento.src = avatarPredeterminado;
    });
  });

  document.getElementById("abrir-modal-perfil").addEventListener("click", function () {
    modal.show();
  });

  form.addEventListener("submit", async function (evento) {
    evento.preventDefault();
    if (!validador.verificar()) {
      await window.Fipca.aviso(
        null,
        window.Fipca.mensajeValidacionFormulario(
          form,
          "Revise los campos marcados antes de guardar."
        ),
        "error"
      );
      return;
    }

    var boton = form.querySelector('button[type="submit"]');
    var giro = boton.querySelector(".spinner-border");

    var correoNuevo = (form.elements["correo"].value || "").trim().toLowerCase();
    var cambioCorreo = correoNuevo !== correoInicial.trim().toLowerCase();
    if (cambioCorreo && !campoPasswordConfirmacion.value) {
      await window.Fipca.aviso(
        null,
        "Para cambiar el correo electrónico confirme su contraseña actual.",
        "error"
      );
      campoPasswordConfirmacion.focus();
      return;
    }

    var datos = {};
    new FormData(form).forEach(function (valor, clave) {
      datos[clave] = valor;
    });

    window.Fipca.cargando(boton, giro, true, "Guardando…");
    try {
      var usuario = await window.Fipca.pedir("/api/v1/auth/me", {
        metodo: "PUT",
        cuerpo: datos,
      });

      ["nombre", "apellido", "cedula", "usuario", "correo"].forEach(function (campo) {
        form.elements[campo].value = usuario[campo];
      });
      document.getElementById("perfil-resumen-titulo").textContent =
        usuario.nombre + " " + usuario.apellido;
      document.getElementById("perfil-resumen-usuario").textContent = usuario.usuario;
      document.getElementById("perfil-resumen-cedula").textContent = usuario.cedula;
      document.getElementById("perfil-resumen-correo").textContent = usuario.correo;
      correoInicial = usuario.correo;
      campoPasswordConfirmacion.value = "";

      var nombreNav = document.querySelector(".fipca-nav__usuario strong");
      if (nombreNav) nombreNav.textContent = usuario.nombre + " " + usuario.apellido;

      if (archivoSeleccionado) {
        var datosImagen = new FormData();
        datosImagen.append("archivo", archivoSeleccionado);
        try {
          await window.Fipca.pedir("/api/v1/auth/me/imagen", {
            metodo: "POST",
            cuerpo: datosImagen,
          });
        } catch (errorImagen) {
          throw new Error(
            "Sus datos personales se guardaron, pero no se pudo actualizar la imagen: " +
              errorImagen.message
          );
        }
        fuenteGuardada = "/api/v1/auth/me/imagen?actualizado=" + Date.now();
        botonQuitar.hidden = false;
      }

      liberarVistaPrevia();
      validador.limpiar();
      modal.hide();
      await window.Fipca.aviso(null, "Los cambios del perfil se guardaron.", "exito");
    } catch (error) {
      await window.Fipca.aviso(null, error.message, "error");
    } finally {
      window.Fipca.cargando(boton, giro, false);
    }
  });

  campoArchivo.addEventListener("change", function () {
    archivoSeleccionado = campoArchivo.files && campoArchivo.files[0];
    if (urlTemporal) URL.revokeObjectURL(urlTemporal);
    urlTemporal = null;
    if (!archivoSeleccionado) {
      mostrarImagen(fuenteGuardada);
      notaImagen.textContent = "La imagen seleccionada se guarda al confirmar los cambios.";
      notaImagen.removeAttribute("data-tipo");
      return;
    }
    if (archivoSeleccionado.size > 2 * 1024 * 1024) {
      archivoSeleccionado = null;
      campoArchivo.value = "";
      mostrarImagen(fuenteGuardada);
      notaImagen.textContent = "La imagen supera el límite de 2 MB.";
      notaImagen.setAttribute("data-tipo", "error");
      window.Fipca.aviso(null, "La imagen supera el límite de 2 MB.", "error");
      return;
    }
    var extensionesPorTipo = {
      jpg: "image/jpeg",
      jpeg: "image/jpeg",
      png: "image/png",
      webp: "image/webp",
    };
    var extensionImagen = archivoSeleccionado.name.split(".").pop().toLowerCase();
    var tipoEsperado = extensionesPorTipo[extensionImagen];
    if (
      !tipoEsperado ||
      (archivoSeleccionado.type && archivoSeleccionado.type !== tipoEsperado)
    ) {
      archivoSeleccionado = null;
      campoArchivo.value = "";
      mostrarImagen(fuenteGuardada);
      notaImagen.textContent = "Seleccione una imagen JPEG, PNG o WebP.";
      notaImagen.setAttribute("data-tipo", "error");
      window.Fipca.aviso(null, "Seleccione una imagen JPEG, PNG o WebP.", "error");
      return;
    }

    urlTemporal = URL.createObjectURL(archivoSeleccionado);
    mostrarImagen(urlTemporal);
    notaImagen.textContent = "Vista previa lista. Confirme para guardar la imagen.";
    notaImagen.setAttribute("data-tipo", "seleccionada");
  });

  botonQuitar.addEventListener("click", async function () {
    var confirmacion = await window.Swal.fire({
      icon: "warning",
      title: "¿Quitar la imagen de perfil?",
      text: "Se mostrará el avatar predeterminado.",
      showCancelButton: true,
      confirmButtonText: "Quitar imagen",
      cancelButtonText: "Cancelar",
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

    botonQuitar.disabled = true;
    try {
      await window.Fipca.pedir("/api/v1/auth/me/imagen", {
        metodo: "DELETE",
        cuerpo: {},
      });
      if (urlTemporal) URL.revokeObjectURL(urlTemporal);
      urlTemporal = null;
      archivoSeleccionado = null;
      campoArchivo.value = "";
      fuenteGuardada = avatarPredeterminado;
      mostrarImagen(fuenteGuardada);
      botonQuitar.hidden = true;
      notaImagen.textContent = "Se usará el avatar predeterminado.";
      await window.Fipca.aviso(null, "Se quitó la imagen de perfil.", "exito");
    } catch (error) {
      await window.Fipca.aviso(null, error.message, "error");
    } finally {
      botonQuitar.disabled = false;
    }
  });

  modalElemento.addEventListener("shown.bs.modal", function () {
    var campoInicial = form.querySelector("input");
    if (campoInicial) campoInicial.focus();
  });

  modalElemento.addEventListener("hidden.bs.modal", function () {
    liberarVistaPrevia();
    validador.limpiar();
  });

  window.addEventListener("beforeunload", function () {
    if (urlTemporal) URL.revokeObjectURL(urlTemporal);
  });

  /* --------------------- Cierre de todas las sesiones ------------------- */
  var botonCerrarSesiones = document.getElementById("btn-cerrar-sesiones");
  if (botonCerrarSesiones) {
    botonCerrarSesiones.addEventListener("click", async function () {
      var confirmacion = await window.Swal.fire({
        icon: "warning",
        title: "¿Cerrar todas las sesiones?",
        text: "Se cerrará la sesión en todos los dispositivos, incluido este.",
        showCancelButton: true,
        confirmButtonText: "Cerrar sesiones",
        cancelButtonText: "Cancelar",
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

      botonCerrarSesiones.disabled = true;
      try {
        await window.Fipca.pedir("/api/v1/auth/logout-todos", {
          metodo: "POST",
          cuerpo: {},
        });
        window.location.assign("/login");
      } catch (error) {
        await window.Fipca.aviso(null, error.message, "error");
        botonCerrarSesiones.disabled = false;
      }
    });
  }

  /* ------------------------- Cambio de contrasena ------------------------ */
  var formPassword = document.getElementById("form-password");
  if (formPassword) {
    var campoActual = document.getElementById("password-actual");
    var campoNueva = document.getElementById("password-nueva");
    var campoConfirmacion = document.getElementById("password-confirmacion");

    formPassword.addEventListener("submit", async function (evento) {
      evento.preventDefault();

      var actual = campoActual.value;
      var nueva = campoNueva.value;
      var confirmacion = campoConfirmacion.value;
      var error = "";

      if (!actual) {
        error = "Escriba su contraseña actual.";
      } else if (nueva.length < 8) {
        error = "La contraseña nueva debe tener al menos 8 caracteres.";
      } else if (nueva.length > 128) {
        error = "La contraseña nueva no puede superar 128 caracteres.";
      } else if (!/[A-Za-z]/.test(nueva) || !/[0-9]/.test(nueva)) {
        error = "La contraseña nueva debe combinar letras y números.";
      } else if (nueva !== confirmacion) {
        error = "La confirmación no coincide con la contraseña nueva.";
      } else if (nueva === actual) {
        error = "La contraseña nueva debe ser distinta de la actual.";
      }

      if (error) {
        await window.Fipca.aviso(null, error, "error");
        return;
      }

      var boton = formPassword.querySelector('button[type="submit"]');
      var giro = boton ? boton.querySelector(".spinner-border") : null;
      if (boton && giro) {
        window.Fipca.cargando(boton, giro, true, "Actualizando…");
      }

      try {
        await window.Fipca.pedir("/api/v1/auth/me/password", {
          metodo: "PATCH",
          cuerpo: {
            password_actual: actual,
            password_nueva: nueva,
            password_confirmacion: confirmacion,
          },
        });

        formPassword.reset();
        var avisoObligatorio = document.getElementById(
          "aviso-cambio-obligatorio"
        );
        if (avisoObligatorio) avisoObligatorio.hidden = true;

        window.Fipca.aviso(
          null,
          "Contraseña actualizada correctamente.",
          "exito"
        );

        if (avisoObligatorio) {
          window.setTimeout(function () {
            window.location.assign("/dashboard");
          }, 1200);
        }
      } catch (fallo) {
        await window.Fipca.aviso(null, fallo.message, "error");
      } finally {
        if (boton && giro) {
          window.Fipca.cargando(boton, giro, false);
        }
      }
    });
  }
})();
