/* Administracion de cuentas con modal y DataTables Responsive. */
import { inicializarValidacionFormulario } from "/static/js/expresionesRegulares.js";

(function () {
  "use strict";

  var tabla = document.getElementById("tabla-usuarios");
  if (!tabla) return;

  var lista = [];
  var roles = [];
  var pagina = document.querySelector(".cuenta-pagina");
  var usuarioActualId = pagina ? pagina.dataset.usuarioId || "" : "";
  var usuarioActualRol = pagina ? pagina.dataset.usuarioRol || "" : "";
  var rolOriginal = null;
  var conteo = document.getElementById("conteo-usuarios");
  var tablaDatos;
  var errorCarga = false;
  var formulario = document.getElementById("form-usuario");
  var modalElemento = document.getElementById("modal-usuario");
  var modal = modalElemento
    ? window.bootstrap.Modal.getOrCreateInstance(modalElemento)
    : null;
  var campoPassword = document.getElementById("campo-password-inicial");
  var campoPasswordConf = document.getElementById(
    "campo-password-confirmacion"
  );
  var tituloModal = document.getElementById("modal-usuario-titulo");
  var ayudaModal = document.getElementById("modal-usuario-ayuda");
  var etiquetaGuardar = document.getElementById("guardar-usuario-etiqueta");
  var campoImagen = document.getElementById("archivo-imagen-usuario");
  var vistaPreviaImagen = document.getElementById(
    "vista-previa-imagen-usuario"
  );
  var botonQuitarImagen = document.getElementById("quitar-imagen-usuario");
  var notaImagen = document.getElementById("nota-imagen-usuario");
  var avatarPredeterminado = "/static/img/avatar-default.svg";
  var fuenteImagenGuardada = avatarPredeterminado;
  var imagenGuardada = false;
  var quitarImagen = false;
  var archivoImagenSeleccionado = null;
  var urlVistaPrevia = null;
  var validador = formulario
    ? inicializarValidacionFormulario(formulario)
    : null;
  var modalPasswordElemento = document.getElementById(
    "modal-password-temporal"
  );
  var modalPassword = modalPasswordElemento
    ? window.bootstrap.Modal.getOrCreateInstance(modalPasswordElemento)
    : null;
  var campoPasswordTemporal = document.getElementById(
    "password-temporal-valor"
  );
  var botonCopiarPassword = document.getElementById(
    "password-temporal-copiar"
  );
  var estadoPasswordTemporal = document.getElementById(
    "password-temporal-estado"
  );
  var nombrePasswordTemporal = document.getElementById(
    "password-temporal-usuario"
  );

  function escapar(valor) {
    return String(valor == null ? "" : valor).replace(
      /[&<>"']/g,
      function (caracter) {
        return {
          "&": "&amp;",
          "<": "&lt;",
          ">": "&gt;",
          '"': "&quot;",
          "'": "&#39;",
        }[caracter];
      }
    );
  }

  function etiquetaRol(nombre) {
    var conocido = {
      admin: "Administrador",
      ventas: "Ventas",
    };
    if (conocido[nombre]) return conocido[nombre];
    return String(nombre || "")
      .replace(/[_-]+/g, " ")
      .replace(/\b\w/g, function (letra) {
        return letra.toLocaleUpperCase("es-VE");
      });
  }

  function cargarOpcionesRoles() {
    var selector = formulario && formulario.elements.rol;
    if (!selector) return;

    var puedeAsignarAdmin = selector.dataset.puedeAsignarAdmin === "1";
    selector.replaceChildren();
    roles.forEach(function (rol) {
      if (rol.nombre === "admin" && !puedeAsignarAdmin) return;
      var opcion = document.createElement("option");
      opcion.value = rol.nombre;
      opcion.textContent = etiquetaRol(rol.nombre);
      if (rol.descripcion) opcion.title = rol.descripcion;
      selector.appendChild(opcion);
    });
  }

  function plantillaAcciones(usuario) {
    var esPropio = String(usuario.id) === String(usuarioActualId);
    var accionEstado = usuario.activo ? "desactivar" : "activar";
    var textoEstado = usuario.activo ? "Desactivar" : "Activar";
    var tituloEditar = "Editar cuenta de " + escapar(usuario.usuario);
    var tituloEstado =
      textoEstado + " cuenta de " + escapar(usuario.usuario);
    var tituloRestablecer =
      "Generar contraseña temporal para " + escapar(usuario.usuario);
    var iconoEstado = usuario.activo
      ? '<path d="M5 12h14"></path>'
      : '<path d="M12 5v14"></path><path d="M5 12h14"></path>';
    var botones = [
      '<div class="cuenta-tabla__acciones">',
      '<button class="btn-fipca btn-fipca--fantasma" type="button" ',
      'data-accion="editar" data-id="' + usuario.id + '" ',
      'aria-label="' + tituloEditar + '" title="' + tituloEditar + '">',
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" ',
      'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" ',
      'aria-hidden="true" focusable="false">',
      '<path d="M12 20h9"></path>',
      '<path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L8 18l-4 1 1-4Z"></path>',
      "</svg></button>",
    ];

    /* Las acciones destructivas sobre la propia cuenta no se ofrecen: el
       servidor también las rechaza para que no dependa de la interfaz. */
    if (!esPropio) {
      botones.push(
        '<button class="btn-fipca btn-fipca--fantasma" type="button" ',
        'data-accion="restablecer" data-id="' + usuario.id + '" ',
        'aria-label="' + tituloRestablecer + '" title="' + tituloRestablecer + '">',
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" ',
        'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" ',
        'aria-hidden="true" focusable="false">',
        '<circle cx="8" cy="15" r="4"></circle>',
        '<path d="m10.8 12.2 5.7-5.7"></path>',
        '<path d="m16 7 1.5 1.5"></path>',
        '<path d="m13.5 9.5 1.5 1.5"></path>',
        "</svg></button>",
        '<button class="btn-fipca btn-fipca--fantasma" type="button" ',
        'data-accion="' + accionEstado + '" data-id="' + usuario.id + '" ',
        'aria-label="' + tituloEstado + '" title="' + tituloEstado + '">',
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" ',
        'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" ',
        'aria-hidden="true" focusable="false">',
        iconoEstado,
        "</svg></button>"
      );
    }

    botones.push("</div>");
    return botones.join("");
  }

  function columnas() {
    var texto = window.jQuery.fn.dataTable.render.text();
    return [
      {
        data: null,
        render: function (_dato, tipo, usuario) {
          var valor = usuario.nombre + " " + usuario.apellido;
          if (tipo !== "display") return valor;
          return "<strong>" + escapar(valor) + "</strong>";
        },
      },
      {
        data: null,
        render: function (_dato, tipo, usuario) {
          if (tipo !== "display") return usuario.usuario + " " + usuario.cedula;
          return (
            "<strong>" +
            escapar(usuario.usuario) +
            "</strong>" +
            '<span class="cuenta-tabla__secundario">' +
            escapar(usuario.cedula) +
            "</span>"
          );
        },
      },
      {
        data: "rol",
        render: function (valor, tipo) {
          if (tipo !== "display") return valor;
          return escapar(etiquetaRol(valor));
        },
      },
      {
        data: "activo",
        render: function (activo, tipo) {
          if (tipo !== "display") return activo ? "Activa" : "Inactiva";
          return (
            '<span class="cuenta-estado ' +
            (activo ? "cuenta-estado--activo" : "cuenta-estado--inactivo") +
            '">' +
            (activo ? "Activa" : "Inactiva") +
            "</span>"
          );
        },
      },
      {
        data: null,
        orderable: false,
        searchable: false,
        render: function (_dato, tipo, usuario) {
          return tipo === "display" ? plantillaAcciones(usuario) : "";
        },
      },
    ];
  }

  function inicializarTabla() {
    tablaDatos = window.jQuery(tabla).DataTable({
      processing: true,
      ajax: function (_datos, callback) {
        window.Fipca.pedir("/api/v1/auth/usuarios")
          .then(function (usuarios) {
            lista = usuarios;
            errorCarga = false;
            callback({ data: lista });
          })
          .catch(function (error) {
            lista = [];
            errorCarga = true;
            callback({ data: [] });
            conteo.textContent = "No se pudieron cargar las cuentas.";
            window.Fipca.aviso(null, error.message, "error");
          });
      },
      columns: columnas(),
      autoWidth: false,
      deferRender: true,
      createdRow: function (fila) {
        var encabezados = tabla.tHead && tabla.tHead.rows[0];
        if (!encabezados) return;
        Array.prototype.forEach.call(fila.cells, function (celda, indice) {
          var encabezado = encabezados.cells[indice];
          var etiqueta = encabezado ? encabezado.textContent.trim() : "";
          if (etiqueta) celda.setAttribute("data-label", etiqueta);
        });
      },
      order: [[0, "asc"]],
      pageLength: 10,
      lengthMenu: [10, 25, 50],
      language: {
        emptyTable: "Todavía no hay cuentas registradas.",
        info: "Mostrando _START_–_END_ de _TOTAL_ cuentas",
        infoEmpty: "No hay cuentas para mostrar",
        infoFiltered: "(filtradas de _MAX_ cuentas)",
        lengthMenu: "Mostrar _MENU_",
        loadingRecords: "Cargando cuentas…",
        processing: "Procesando…",
        search: "Buscar:",
        zeroRecords: "No hay cuentas que coincidan con la búsqueda.",
        paginate: {
          first: "Primera",
          last: "Última",
          next: "Siguiente",
          previous: "Anterior",
        },
        aria: {
          sortAscending: ": activar para ordenar ascendentemente",
          sortDescending: ": activar para ordenar descendentemente",
        },
      },
      layout: {
        topStart: "pageLength",
        topEnd: "search",
        bottomStart: "info",
        bottomEnd: "paging",
      },
      drawCallback: function () {
        if (errorCarga) {
          conteo.textContent = "No se pudieron cargar las cuentas.";
          return;
        }
        var informacion = this.api().page.info();
        conteo.textContent =
          informacion.recordsDisplay === informacion.recordsTotal
            ? informacion.recordsTotal +
              (informacion.recordsTotal === 1 ? " cuenta" : " cuentas")
            : informacion.recordsDisplay +
              " de " +
              informacion.recordsTotal +
              " cuentas";
      },
    });
  }

  function buscarCuenta(id) {
    return lista.find(function (usuario) {
      return String(usuario.id) === String(id);
    });
  }

  function liberarVistaPrevia() {
    if (urlVistaPrevia) URL.revokeObjectURL(urlVistaPrevia);
    urlVistaPrevia = null;
    archivoImagenSeleccionado = null;
    if (campoImagen) campoImagen.value = "";
  }

  function mostrarImagen(fuente) {
    if (vistaPreviaImagen) vistaPreviaImagen.src = fuente;
  }

  function actualizarModoEdicionTrasAlta(cuenta) {
    formulario.dataset.id = String(cuenta.id);
    if (campoPassword) campoPassword.hidden = true;
    if (campoPasswordConf) campoPasswordConf.hidden = true;
    formulario.elements.password.required = false;
    formulario.elements.passwordConf.required = false;
    if (tituloModal) tituloModal.textContent = "Editar usuario";
    if (ayudaModal) {
      ayudaModal.textContent =
        "La cuenta se creó. Puede completar o reintentar la imagen de perfil.";
    }
    if (etiquetaGuardar) etiquetaGuardar.textContent = "Guardar cambios";
  }

  function configurarModo(edicion, usuario) {
    if (!formulario) return;

    rolOriginal = edicion && usuario ? usuario.rol : null;
    liberarVistaPrevia();
    formulario.reset();
    delete formulario.dataset.id;
    if (validador) validador.limpiar();
    imagenGuardada = Boolean(edicion && usuario && usuario.tiene_imagen);
    quitarImagen = false;
    fuenteImagenGuardada = imagenGuardada
      ? "/api/v1/auth/usuarios/" +
        encodeURIComponent(usuario.id) +
        "/imagen?actualizado=" +
        Date.now()
      : avatarPredeterminado;
    mostrarImagen(fuenteImagenGuardada);
    if (botonQuitarImagen) botonQuitarImagen.hidden = !imagenGuardada;
    if (notaImagen) {
      notaImagen.textContent = imagenGuardada
        ? "La imagen actual se conservará si no selecciona otra."
        : "La imagen se guardará junto con los datos de la cuenta.";
      notaImagen.removeAttribute("data-tipo");
    }

    if (edicion && usuario) {
      formulario.dataset.id = String(usuario.id);
      ["nombre", "apellido", "cedula", "usuario", "rol"].forEach(
        function (campo) {
          if (formulario.elements[campo]) {
            formulario.elements[campo].value = usuario[campo];
          }
        }
      );
    }

    var selectorRol = formulario.elements.rol;
    if (selectorRol) {
      var esPropio =
        Boolean(edicion && usuario) &&
        String(usuario.id) === String(usuarioActualId);
      selectorRol.disabled = esPropio;
      if (esPropio) {
        selectorRol.title = "No puede cambiar su propio rol.";
      } else {
        selectorRol.removeAttribute("title");
      }
    }

    if (campoPassword) campoPassword.hidden = edicion;
    if (campoPasswordConf) campoPasswordConf.hidden = edicion;
    formulario.elements.password.required = !edicion;
    formulario.elements.passwordConf.required = !edicion;

    if (tituloModal) {
      tituloModal.textContent = edicion ? "Editar usuario" : "Registrar usuario";
    }
    if (ayudaModal) {
      ayudaModal.textContent = edicion
        ? "Actualice los datos y el rol de acceso de esta cuenta."
        : "Complete los datos para dar de alta una nueva cuenta en el sistema.";
    }
    if (etiquetaGuardar) {
      etiquetaGuardar.textContent = edicion ? "Guardar cambios" : "Registrar";
    }
  }

  function abrirCreacion() {
    configurarModo(false);
    if (modal) modal.show();
  }

  function abrirEdicion(usuario) {
    configurarModo(true, usuario);
    if (modal) modal.show();
  }

  function mostrarPasswordTemporal(usuario, password) {
    if (!modalPassword || !campoPasswordTemporal) return;

    if (nombrePasswordTemporal) {
      nombrePasswordTemporal.textContent =
        usuario.nombre + " " + usuario.apellido + " (" + usuario.usuario + ")";
    }
    campoPasswordTemporal.value = password;

    if (estadoPasswordTemporal) {
      estadoPasswordTemporal.textContent = "";
    }

    modalPassword.show();
  }

  async function restablecerPassword(usuario, boton) {
    if (String(usuario.id) === String(usuarioActualId)) return;

    var confirmacion = await window.Swal.fire({
      icon: "warning",
      title: "¿Generar una contraseña temporal?",
      html:
        "La contraseña actual de <strong>" +
        escapar(usuario.usuario) +
        "</strong> dejará de funcionar. La persona deberá cambiarla al " +
        "iniciar sesión.",
      showCancelButton: true,
      confirmButtonText: "Generar contraseña",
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

    var passwordConfirmacion = null;
    if (usuario.rol === "admin") {
      passwordConfirmacion = await window.Fipca.confirmarPassword({
        titulo: "Confirme la operación",
        texto:
          "Va a restablecer la contraseña de una cuenta administradora. Ingrese su contraseña actual para continuar.",
        boton: "Restablecer",
      });
      if (!passwordConfirmacion) return;
    }

    boton.disabled = true;
    try {
      var cuerpo = {};
      if (passwordConfirmacion) {
        cuerpo.password_confirmacion = passwordConfirmacion;
      }
      var respuesta = await window.Fipca.pedir(
        "/api/v1/auth/usuarios/" +
          encodeURIComponent(usuario.id) +
          "/restablecer-password",
        { metodo: "POST", cuerpo: cuerpo }
      );
      mostrarPasswordTemporal(usuario, respuesta.password_temporal);
      await cargarUsuarios();
    } catch (error) {
      await window.Fipca.aviso(null, error.message, "error");
    } finally {
      boton.disabled = false;
    }
  }

  function cargarUsuarios() {
    return new Promise(function (resolver) {
      tablaDatos.ajax.reload(function () {
        resolver();
      }, false);
    });
  }

  async function cargarRoles() {
    try {
      roles = await window.Fipca.pedir("/api/v1/auth/roles");
      cargarOpcionesRoles();
    } catch (error) {
      await window.Fipca.aviso(null, error.message, "error");
    }
  }

  var botonAbrir = document.getElementById("abrir-modal-usuario");
  if (botonAbrir) {
    botonAbrir.addEventListener("click", abrirCreacion);
  }

  if (formulario) {
    formulario.addEventListener("submit", async function (evento) {
      evento.preventDefault();

      var esValido = validador ? validador.verificar() : true;
      if (!esValido) {
        await window.Fipca.aviso(
          null,
          window.Fipca.mensajeValidacionFormulario(
            formulario,
            "Revise los campos marcados antes de continuar."
          ),
          "error"
        );
        return;
      }

      var id = formulario.dataset.id;
      var password = formulario.elements.password.value;

      var rolSeleccionado = formulario.elements.rol.value;
      var requiereConfirmacion =
        rolSeleccionado === "admin" ||
        (Boolean(id) && rolOriginal === "admin");
      var passwordConfirmacion = null;
      if (requiereConfirmacion) {
        passwordConfirmacion = await window.Fipca.confirmarPassword({
          titulo: "Confirme la operación",
          texto: id
            ? "Va a modificar una cuenta administradora. Ingrese su contraseña actual para continuar."
            : "Va a crear una cuenta administradora. Ingrese su contraseña actual para continuar.",
          boton: "Continuar",
        });
        if (!passwordConfirmacion) return;
      }

      var boton = formulario.querySelector('button[type="submit"]');
      var giro = boton ? boton.querySelector(".spinner-border") : null;

      var datos = {
        cedula: formulario.elements.cedula.value.trim(),
        nombre: formulario.elements.nombre.value.trim(),
        apellido: formulario.elements.apellido.value.trim(),
        usuario: formulario.elements.usuario.value.trim(),
        rol: rolSeleccionado,
      };
      if (!id) datos.password = password;
      if (passwordConfirmacion) {
        datos.password_confirmacion = passwordConfirmacion;
      }

      if (boton && giro) {
        window.Fipca.cargando(
          boton,
          giro,
          true,
          id ? "Guardando…" : "Registrando…"
        );
      }

      var eraCreacion = !id;
      try {
        var cuentaGuardada = await window.Fipca.pedir(
          id
            ? "/api/v1/auth/usuarios/" + encodeURIComponent(id)
            : "/api/v1/auth/register",
          {
            metodo: id ? "PUT" : "POST",
            cuerpo: datos,
          }
        );

        if (!id) {
          id = cuentaGuardada.id;
          actualizarModoEdicionTrasAlta(cuentaGuardada);
        }

        var rutaImagen =
          "/api/v1/auth/usuarios/" + encodeURIComponent(id) + "/imagen";
        if (archivoImagenSeleccionado) {
          var datosImagen = new FormData();
          datosImagen.append("archivo", archivoImagenSeleccionado);
          if (passwordConfirmacion) {
            datosImagen.append("password_confirmacion", passwordConfirmacion);
          }
          try {
            await window.Fipca.pedir(rutaImagen, {
              metodo: "POST",
              cuerpo: datosImagen,
            });
          } catch (errorImagen) {
            throw new Error(
              "Los datos de la cuenta se guardaron, pero no se pudo actualizar la imagen: " +
                errorImagen.message
            );
          }
          imagenGuardada = true;
          quitarImagen = false;
          fuenteImagenGuardada = rutaImagen + "?actualizado=" + Date.now();
        } else if (quitarImagen && imagenGuardada) {
          try {
            await window.Fipca.pedir(rutaImagen, {
              metodo: "DELETE",
              cuerpo: passwordConfirmacion
                ? { password_confirmacion: passwordConfirmacion }
                : {},
            });
          } catch (errorImagen) {
            throw new Error(
              "Los datos de la cuenta se guardaron, pero no se pudo quitar la imagen: " +
                errorImagen.message
            );
          }
          imagenGuardada = false;
          quitarImagen = false;
          fuenteImagenGuardada = avatarPredeterminado;
        }

        if (modal) modal.hide();

        await window.Fipca.aviso(
          null,
          eraCreacion
            ? "La cuenta se creó correctamente."
            : "Los cambios de la cuenta se guardaron.",
          "exito"
        );
        await cargarUsuarios();
      } catch (error) {
        await window.Fipca.aviso(null, error.message, "error");
      } finally {
        if (boton && giro) {
          window.Fipca.cargando(boton, giro, false);
        }
      }
    });

    if (modalElemento) {
      modalElemento.addEventListener("shown.bs.modal", function () {
        var campoInicial = formulario.querySelector(
          'input:not([type="hidden"]):not([disabled])'
        );
        if (campoInicial) campoInicial.focus();
      });
      modalElemento.addEventListener("hidden.bs.modal", function () {
        configurarModo(false);
      });
    }
  }

  if (campoImagen && vistaPreviaImagen && botonQuitarImagen) {
    vistaPreviaImagen.addEventListener("error", function () {
      vistaPreviaImagen.src = avatarPredeterminado;
    });

    campoImagen.addEventListener("change", function () {
      var archivo = campoImagen.files && campoImagen.files[0];
      archivoImagenSeleccionado = null;
      if (urlVistaPrevia) URL.revokeObjectURL(urlVistaPrevia);
      urlVistaPrevia = null;
      if (!archivo) {
        mostrarImagen(quitarImagen ? avatarPredeterminado : fuenteImagenGuardada);
        return;
      }

      if (archivo.size > 2 * 1024 * 1024) {
        campoImagen.value = "";
        mostrarImagen(quitarImagen ? avatarPredeterminado : fuenteImagenGuardada);
        notaImagen.textContent = "La imagen supera el límite de 2 MB.";
        notaImagen.setAttribute("data-tipo", "error");
        window.Fipca.aviso(null, "La imagen supera el límite de 2 MB.", "error");
        return;
      }

      var tiposPorExtension = {
        jpg: "image/jpeg",
        jpeg: "image/jpeg",
        png: "image/png",
        webp: "image/webp",
      };
      var extension = archivo.name.split(".").pop().toLowerCase();
      var tipoEsperado = tiposPorExtension[extension];
      if (
        !tipoEsperado ||
        (archivo.type && archivo.type !== tipoEsperado)
      ) {
        campoImagen.value = "";
        mostrarImagen(quitarImagen ? avatarPredeterminado : fuenteImagenGuardada);
        notaImagen.textContent = "Seleccione una imagen JPEG, PNG o WebP.";
        notaImagen.setAttribute("data-tipo", "error");
        window.Fipca.aviso(
          null,
          "Seleccione una imagen JPEG, PNG o WebP.",
          "error"
        );
        return;
      }

      archivoImagenSeleccionado = archivo;
      quitarImagen = false;
      botonQuitarImagen.hidden = !imagenGuardada;
      urlVistaPrevia = URL.createObjectURL(archivo);
      mostrarImagen(urlVistaPrevia);
      notaImagen.textContent =
        "Vista previa lista. Confirme para guardar la imagen.";
      notaImagen.setAttribute("data-tipo", "seleccionada");
    });

    botonQuitarImagen.addEventListener("click", function () {
      if (urlVistaPrevia) URL.revokeObjectURL(urlVistaPrevia);
      urlVistaPrevia = null;
      archivoImagenSeleccionado = null;
      campoImagen.value = "";
      quitarImagen = imagenGuardada;
      mostrarImagen(avatarPredeterminado);
      botonQuitarImagen.hidden = true;
      notaImagen.textContent = imagenGuardada
        ? "La imagen se quitará al guardar los cambios."
        : "Se usará el avatar predeterminado.";
      notaImagen.removeAttribute("data-tipo");
    });
  }

  if (botonCopiarPassword && campoPasswordTemporal) {
    botonCopiarPassword.addEventListener("click", async function () {
      if (!campoPasswordTemporal.value) return;

      try {
        if (navigator.clipboard && window.isSecureContext) {
          await navigator.clipboard.writeText(campoPasswordTemporal.value);
        } else {
          campoPasswordTemporal.focus();
          campoPasswordTemporal.select();
          if (!document.execCommand("copy")) {
            throw new Error("No se pudo copiar");
          }
        }
        if (estadoPasswordTemporal) {
          estadoPasswordTemporal.textContent = "Contraseña copiada.";
        }
        botonCopiarPassword.textContent = "Copiada";
        window.setTimeout(function () {
          botonCopiarPassword.textContent = "Copiar";
        }, 1800);
      } catch (error) {
        if (estadoPasswordTemporal) {
          estadoPasswordTemporal.textContent =
            "No se pudo copiar; seleccione el texto manualmente.";
        }
        campoPasswordTemporal.focus();
        campoPasswordTemporal.select();
      }
    });
  }

  if (modalPasswordElemento && campoPasswordTemporal) {
    modalPasswordElemento.addEventListener("hidden.bs.modal", function () {
      campoPasswordTemporal.value = "";
      if (estadoPasswordTemporal) estadoPasswordTemporal.textContent = "";
    });
  }

  tabla.addEventListener("click", async function (evento) {
    var boton = evento.target.closest("button[data-accion]");
    if (!boton) return;

    var cuenta = buscarCuenta(boton.dataset.id);
    if (!cuenta) return;
    if (boton.dataset.accion === "editar") {
      abrirEdicion(cuenta);
      return;
    }
    if (boton.dataset.accion === "restablecer") {
      await restablecerPassword(cuenta, boton);
      return;
    }

    var activar = boton.dataset.accion === "activar";
    if (!activar && String(cuenta.id) === String(usuarioActualId)) return;
    if (!activar) {
      var confirmacion = await window.Swal.fire({
        icon: "warning",
        title: "¿Desactivar esta cuenta?",
        text: "La persona no podrá iniciar sesión. Su historial se conservará.",
        showCancelButton: true,
        confirmButtonText: "Desactivar cuenta",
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
    }

    var passwordConfirmacion = null;
    if (!activar && cuenta.rol === "admin") {
      passwordConfirmacion = await window.Fipca.confirmarPassword({
        titulo: "Confirme la operación",
        texto:
          "Va a desactivar una cuenta administradora. Ingrese su contraseña actual para continuar.",
        boton: "Desactivar cuenta",
      });
      if (!passwordConfirmacion) return;
    }

    boton.disabled = true;
    try {
      var cuerpo = { activo: activar };
      if (passwordConfirmacion) {
        cuerpo.password_confirmacion = passwordConfirmacion;
      }
      await window.Fipca.pedir(
        "/api/v1/auth/usuarios/" + encodeURIComponent(cuenta.id) + "/estado",
        { metodo: "PATCH", cuerpo: cuerpo }
      );
      await window.Fipca.aviso(
        null,
        activar ? "La cuenta se activó." : "La cuenta se desactivó.",
        "exito"
      );
      await cargarUsuarios();
    } catch (error) {
      await window.Fipca.aviso(null, error.message, "error");
    } finally {
      boton.disabled = false;
    }
  });

  inicializarTabla();
  cargarRoles();
})();
