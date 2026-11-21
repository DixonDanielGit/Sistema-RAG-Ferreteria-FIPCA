/* Carga y estado de los catalogos que alimentan el buscador. */
(function () {
  "use strict";

  var MAX_ARCHIVOS = 50;
  var MAX_BYTES = 100 * 1024 * 1024;
  var EXTENSIONES = ["pdf", "xlsx", "docx", "txt"];
  /* La prueba de extraccion devuelve todo el catalogo leido. Un PDF grande
     pasa del medio millon de caracteres y volcarlo completo en el DOM
     congela la pestana: se corta el bloque y el JSON integro se sigue
     viendo en la consola de red del navegador. */
  var MAX_CARACTERES_SALIDA = 300000;
  /* El analisis local puede tardar en catalogos muy grandes. Se corta la
     espera a los 10 minutos para no dejar la pantalla colgada sin respuesta. */
  var ESPERA_MAXIMA_MS = 3 * 60 * 1000;  /* 3 min — la ingesta diferida solo inserta */
  var AVISO_ESPERA_MS = 20 * 1000;
  var REGEX_CONTACTO = {
    vendedor: /^[\p{L}\p{M}](?:[\p{L}\p{M} .'-])*$/u,
    telefono_vendedor:
      /^(?=(?:[^0-9]*[0-9]){7,15}[^0-9]*$)\+?[0-9][0-9\s().-]*$/,
    correo_vendedor:
      /^[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+)*@(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}$/,
  };
  var ETIQUETAS_ESTADO = {
    pendiente: "Pendiente",
    procesando: "Procesando",
    ok: "Cargado",
    parcial: "Cargado con errores",
    error: "No procesado",
    rechazado: "Rechazado",
    cancelado: "Cancelado",
  };

  function extension(nombre) {
    var punto = nombre.lastIndexOf(".");
    return punto === -1 ? "" : nombre.slice(punto + 1).toLowerCase();
  }

  function nombreProveedor(nombreArchivo) {
    var nombre = String(nombreArchivo || "")
      .replace(/\\/g, "/")
      .split("/")
      .pop();
    var punto = nombre.lastIndexOf(".");
    return punto > 0 ? nombre.slice(0, punto) : nombre;
  }

  function formatear(bytes) {
    if (bytes === null || bytes === undefined) return "Tamaño desconocido";
    if (!bytes) return "0 KB";
    if (bytes < 1024 * 1024) {
      return Math.max(1, Math.round(bytes / 1024)) + " KB";
    }
    return (bytes / (1024 * 1024)).toFixed(1).replace(".", ",") + " MB";
  }

  /* El servidor devuelve el detalle fila por fila de lo que no pudo importar
     (fichas sin descripcion, codigos repetidos). Al operador no le sirve para
     decidir y lo alarma, asi que ese texto no se pinta en pantalla: se manda a
     la consola del navegador, que es donde el tecnico lo revisa junto con la
     pestana de Red. En pantalla queda solo el resumen en lenguaje llano. */
  var detallesRegistrados = Object.create(null);

  function detalleTecnico(contexto, texto, clave) {
    if (!texto) return;
    if (!window.console || !console.warn) return;
    var marca = clave || contexto;
    if (marca && detallesRegistrados[marca] === texto) return;
    if (marca) detallesRegistrados[marca] = texto;
    console.warn("[fuentes] " + contexto, texto);
  }

  /* Resumen corto de un archivo del historial: el detalle largo solo tiene
     sentido para el tecnico, no para quien carga catalogos. */
  function resumenDeArchivo(archivo) {
    if (archivo.estado !== "parcial" && archivo.estado !== "ok") {
      return archivo.detalle || "";
    }
    detalleTecnico(
      archivo.nombre,
      archivo.detalle,
      "historial:" + (archivo.id_archivo || archivo.nombre)
    );
    var omitidas = Number(archivo.filas_error) || 0;
    if (!omitidas) return "";
    return omitidas + (omitidas === 1 ? " ficha omitida" : " fichas omitidas") +
      "; el detalle está en la consola del navegador";
  }

  /* Resumen de un archivo recien procesado, para el aviso del final. */
  function resumenDeCarga(nombre, resultado) {
    var partes = [];
    var cargadas = Number(resultado.filas_ok) || 0;
    var omitidas = Number(resultado.filas_error) || 0;
    if (cargadas) {
      partes.push(cargadas + (cargadas === 1 ? " producto" : " productos"));
    }
    if (omitidas) {
      partes.push(
        omitidas + (omitidas === 1 ? " ficha omitida" : " fichas omitidas")
      );
    }
    return nombre + (partes.length ? ": " + partes.join(", ") : "");
  }

  /* Icono de quitar, creado con DOM para no usar innerHTML con datos. */
  function iconoQuitar() {
    return iconoTrazado("M6 6l12 12M18 6L6 18");
  }

  /* Icono de bote de basura para eliminar catalogos guardados. */
  function iconoEliminar() {
    return iconoTrazado(
      "M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V5a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"
    );
  }

  function iconoTrazado(trazo) {
    var svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "2");
    svg.setAttribute("stroke-linecap", "round");
    svg.setAttribute("aria-hidden", "true");

    var camino = document.createElementNS("http://www.w3.org/2000/svg", "path");
    camino.setAttribute("d", trazo);
    svg.appendChild(camino);
    return svg;
  }

  document.addEventListener("DOMContentLoaded", function () {
    var panel = document.getElementById("panel-fuentes");
    if (!panel) return;

    var entrada = document.getElementById("archivos");
    var lista = document.getElementById("lista-fuentes");
    var vacio = document.getElementById("fuentes-vacio");
    var cuenta = document.getElementById("cuenta-fuentes");
    var cuentaMovil = document.getElementById("cuenta-fuentes-movil");
    var error = document.getElementById("error-fuentes");
    var estadoSubida = document.getElementById("estado-fuentes");
    var textoEstado = document.getElementById("texto-estado-fuentes");
    var botonCancelar = document.getElementById("cancelar-fuentes");
    var entradaBusqueda = document.getElementById("buscar-fuentes");
    var busqueda = document.getElementById("busqueda-fuentes");
    var sinCoincidencias = document.getElementById("fuentes-sin-coincidencias");
    var accionesLote = document.getElementById("acciones-lote");
    var seleccionarVisibles = document.getElementById("seleccionar-visibles");
    var contadorSeleccion = document.getElementById("contador-seleccion");
    var eliminarSeleccionados = document.getElementById("eliminar-seleccionados");
    var zona = document.getElementById("zona-archivos");
    var botonExtraccion = document.getElementById("boton-extraccion");
    var estadoExtraccion = document.getElementById("estado-extraccion");
    var textoEstadoExtraccion = document.getElementById("texto-estado-extraccion");
    var salidaExtraccion = document.getElementById("salida-extraccion");
    var entradaExtraccion = document.getElementById("archivos-extraccion");
    var cuentaExtraccion = document.getElementById("cuenta-extraccion");
    var archivosExtraccion = [];
    var boton = document.getElementById("boton-archivos");
    var abrir = document.getElementById("abrir-fuentes");
    var cerrar = document.getElementById("cerrar-fuentes");
    var alternarFuentesPc = document.getElementById("alternar-fuentes-pc");
    var alternarSesionesPc = document.getElementById("alternar-sesiones-pc");
    var abrirSesiones = document.getElementById("abrir-sesiones");
    var cerrarSesiones = document.getElementById("cerrar-sesiones");
    var panelSesiones = document.getElementById("panel-sesiones");
    var veloSesiones = document.getElementById("velo-sesiones");
    var chat = panel.closest(".chat");
    var velo = document.getElementById("velo-fuentes");
    var principal = document.querySelector(".chat__principal");
    var dialogoRevision = document.getElementById("dialogo-revision-fuentes");
    var tituloRevision = document.getElementById("titulo-revision-fuentes");
    var seleccionPrecios = document.getElementById("seleccion-precios-fuentes");
    var cancelarRevision = document.getElementById("cancelar-revision-fuentes");
    var cerrarRevision = document.getElementById("cerrar-revision-fuentes");
    var confirmarRevision = document.getElementById("confirmar-revision-fuentes");
    var datosCotizacion = document.getElementById("datos-cotizacion-fuentes");
    var camposCotizacion = {
      vendedor: document.getElementById("vendedor-fuente"),
      telefono_vendedor: document.getElementById("telefono-vendedor-fuente"),
      correo_vendedor: document.getElementById("correo-vendedor-fuente"),
      moneda: document.getElementById("moneda-fuente"),
    };
    var ayudasCamposCotizacion = Object.create(null);

    Object.keys(camposCotizacion).forEach(function (campo) {
      var control = camposCotizacion[campo];
      var idAyuda = control.getAttribute("aria-describedby");
      var ayuda = idAyuda && document.getElementById(idAyuda);
      if (!ayuda) return;
      ayuda.dataset.textoInicial = ayuda.textContent.trim();
      ayudasCamposCotizacion[campo] = ayuda;
      control.dataset.tocado = "false";
      control.addEventListener("input", function () {
        if (control.dataset.tocado === "true") {
          actualizarValidacionCampo(control, true);
        }
      });
      control.addEventListener("blur", function () {
        control.dataset.tocado = "true";
        actualizarValidacionCampo(control, true);
      });
    });

    function actualizarValidacionCampo(control, mostrar) {
      control.setCustomValidity("");
      var mensaje = "";
      if (control.validity.valueMissing) {
        mensaje = control.dataset.mensajeRequerido || "Este campo es obligatorio.";
      } else if (control.validity.typeMismatch) {
        mensaje = control.dataset.mensajePattern ||
          "Revise el formato de este campo.";
      } else if (
        control.value.trim() &&
        REGEX_CONTACTO[control.name] &&
        !REGEX_CONTACTO[control.name].test(control.value.trim())
      ) {
        mensaje = control.dataset.mensajePattern ||
          "Revise el formato de este campo.";
      } else if (control.validity.tooLong) {
        mensaje = "El contenido supera la longitud permitida.";
      }
      control.setCustomValidity(mensaje);
      var ayuda = ayudasCamposCotizacion[control.name];
      if (!ayuda) return;
      if (mostrar && mensaje) {
        control.setAttribute("aria-invalid", "true");
        ayuda.textContent = mensaje;
        ayuda.dataset.error = "true";
        ayuda.hidden = false;
      } else {
        control.removeAttribute("aria-invalid");
        ayuda.textContent = ayuda.dataset.textoInicial;
        delete ayuda.dataset.error;
        ayuda.hidden = true;
      }
    }

    function restablecerValidacionCampo(control) {
      control.setCustomValidity("");
      control.removeAttribute("aria-invalid");
      control.dataset.tocado = "false";
      var ayuda = ayudasCamposCotizacion[control.name];
      if (ayuda) {
        ayuda.textContent = ayuda.dataset.textoInicial;
        delete ayuda.dataset.error;
        ayuda.hidden = true;
      }
    }

    var archivos = [];
    var historial = [];
    var datosProveedorPrevios = null;
    var subiendo = false;
    var eliminando = false;
    var extrayendo = false;
    var cancelarSolicitud = null;
    var temporizadorEspera = null;
    var seleccionados = Object.create(null);
    var arrastre = 0;
    var consulta = "";
    var puedeEliminar = Boolean(lista && lista.dataset.puedeEliminar);
    var movil = window.matchMedia("(max-width: 900px)");
    var escritorio = window.matchMedia("(min-width: 1200px)");

    function actualizarPanelesEscritorio() {
      if (!chat) return;
      var fuentesVisibles = !panel.hidden;
      var sesionesVisibles = panelSesiones &&
        (escritorio.matches
          ? !panelSesiones.hidden
          : panelSesiones.getAttribute("data-abierto") === "true");
      chat.classList.toggle("chat--sin-fuentes", !fuentesVisibles);
      chat.classList.toggle("chat--sin-sesiones", !sesionesVisibles);
      if (alternarFuentesPc) {
        alternarFuentesPc.setAttribute("aria-expanded", String(fuentesVisibles));
        alternarFuentesPc.setAttribute(
          "aria-label",
          (fuentesVisibles ? "Ocultar" : "Mostrar") + " panel de fuentes"
        );
      }
      if (alternarSesionesPc) {
        alternarSesionesPc.setAttribute("aria-expanded", String(sesionesVisibles));
        alternarSesionesPc.setAttribute(
          "aria-label",
          (sesionesVisibles ? "Ocultar" : "Mostrar") + " panel de sesiones"
        );
      }
    }

    if (alternarFuentesPc) {
      alternarFuentesPc.addEventListener("click", function () {
        if (!escritorio.matches) return;
        panel.hidden = !panel.hidden;
        actualizarPanelesEscritorio();
      });
    }

    if (alternarSesionesPc && panelSesiones) {
      alternarSesionesPc.addEventListener("click", function () {
        if (!escritorio.matches) return;
        panelSesiones.hidden = !panelSesiones.hidden;
        actualizarPanelesEscritorio();
      });
    }

    function abrirPanelSesiones() {
      if (!movil.matches || !panelSesiones) return;
      panelSesiones.hidden = false;
      panelSesiones.inert = false;
      panelSesiones.setAttribute("data-abierto", "true");
      if (veloSesiones) veloSesiones.hidden = false;
      if (abrirSesiones) abrirSesiones.setAttribute("aria-expanded", "true");
      void panelSesiones.offsetWidth;
      if (cerrarSesiones) cerrarSesiones.focus();
      if (principal) principal.inert = true;
      actualizarPanelesEscritorio();
    }

    function cerrarPanelSesiones(devolverFoco) {
      if (
        !panelSesiones ||
        panelSesiones.getAttribute("data-abierto") !== "true"
      ) return;
      panelSesiones.removeAttribute("data-abierto");
      panelSesiones.inert = true;
      if (veloSesiones) veloSesiones.hidden = true;
      if (principal) principal.inert = false;
      if (abrirSesiones) {
        abrirSesiones.setAttribute("aria-expanded", "false");
        if (devolverFoco) abrirSesiones.focus();
      }
      actualizarPanelesEscritorio();
    }

    if (abrirSesiones) {
      abrirSesiones.addEventListener("click", abrirPanelSesiones);
    }
    if (cerrarSesiones) {
      cerrarSesiones.addEventListener("click", function () {
        cerrarPanelSesiones(true);
      });
    }
    if (veloSesiones) {
      veloSesiones.addEventListener("click", function () {
        cerrarPanelSesiones(true);
      });
    }

    document.addEventListener("keydown", function (evento) {
      if (evento.key === "Escape") cerrarPanelSesiones(true);
    });

    function adaptarEscritorio(evento) {
      cerrarPanelSesiones(false);
      if (panelSesiones) {
        panelSesiones.removeAttribute("data-abierto");
        panelSesiones.inert = !evento.matches;
      }
      if (veloSesiones) veloSesiones.hidden = true;
      if (abrirSesiones) abrirSesiones.setAttribute("aria-expanded", "false");
      if (principal) principal.inert = false;
      if (evento.matches) {
        actualizarPanelesEscritorio();
        return;
      }
      panel.hidden = false;
      actualizarPanelesEscritorio();
    }

    if (escritorio.addEventListener) {
      escritorio.addEventListener("change", adaptarEscritorio);
    } else {
      escritorio.addListener(adaptarEscritorio);
    }
    actualizarPanelesEscritorio();

    /* La busqueda ignora mayusculas y tildes: "martillo" encuentra
       "Martínez", y "excel" encuentra archivos XLSX que lleven "Excel". */
    function normalizar(texto) {
      return String(texto || "")
        .toLowerCase()
        .normalize("NFD")
        .replace(/[\u0300-\u036f]/g, "");
    }

    function esVisible(archivo) {
      if (!consulta) return true;
      return normalizar(archivo.nombre).indexOf(consulta) !== -1;
    }

    function ocupacion() {
      return subiendo || eliminando;
    }

    function actualizarLote() {
      if (!accionesLote || !lista) return;
      var selectores = Array.prototype.slice.call(
        lista.querySelectorAll("[data-seleccionar-id]")
      );
      var seleccionadosVisibles = selectores.filter(function (selector) {
        return selector.checked;
      }).length;
      var totalSeleccionados = Object.keys(seleccionados).length;

      accionesLote.hidden = historial.length === 0;
      if (seleccionarVisibles) {
        seleccionarVisibles.disabled = ocupacion() || selectores.length === 0;
        seleccionarVisibles.checked =
          selectores.length > 0 && seleccionadosVisibles === selectores.length;
        seleccionarVisibles.indeterminate =
          seleccionadosVisibles > 0 &&
          seleccionadosVisibles < selectores.length;
      }
      if (contadorSeleccion) {
        contadorSeleccion.textContent = totalSeleccionados + " seleccionados";
      }
      if (eliminarSeleccionados) {
        eliminarSeleccionados.disabled =
          ocupacion() || totalSeleccionados < 2;
        eliminarSeleccionados.setAttribute(
          "aria-label",
          "Eliminar " + totalSeleccionados + " catálogos seleccionados"
        );
      }
    }

    function aviso(texto, tipo) {
      if (!error) return;
      error.textContent = texto;
      if (texto) error.setAttribute("data-tipo", tipo || "error");
      else error.removeAttribute("data-tipo");
    }

    /* Estado global de la carga: texto con spinner mientras la cola sube.
       Avanza uno a uno para no saturar el servidor (estilo Notebook). */
    function mensajeEstado(texto) {
      if (!estadoSubida) return;
      if (texto) {
        if (textoEstado) textoEstado.textContent = texto;
        estadoSubida.hidden = false;
      } else {
        estadoSubida.hidden = true;
        if (textoEstado) textoEstado.textContent = "";
      }
    }

    /* El analisis local de un catalogo grande tarda sin progreso visible.
       Se avisa a los 20 s para que nadie cierre la pagina creyendo que se
       colgo, y el boton permite cancelar la espera. */
    function registrarCancelacion(cancelar) {
      cancelarSolicitud = cancelar;
      if (botonCancelar) botonCancelar.hidden = false;
    }

    function mostrarEspera(nombre) {
      if (temporizadorEspera) clearTimeout(temporizadorEspera);
      temporizadorEspera = setTimeout(function () {
        temporizadorEspera = null;
        mensajeEstado(
          "Analizando " + nombre + " de forma local. " +
            "Un catalogo grande puede tardar varios minutos; no cierre la pagina."
        );
      }, AVISO_ESPERA_MS);
    }

    function ocultarEspera() {
      if (temporizadorEspera) {
        clearTimeout(temporizadorEspera);
        temporizadorEspera = null;
      }
      cancelarSolicitud = null;
      if (botonCancelar) botonCancelar.hidden = true;
    }

    function cancelarEspera() {
      if (!cancelarSolicitud) return;
      var cancelar = cancelarSolicitud;
      cancelarSolicitud = null;
      mensajeEstado("Cancelando el analisis del archivo…");
      cancelar();
    }

    function mostrarRevision(archivo, resultado, seleccionarPrecio) {
      if (!dialogoRevision) return Promise.resolve(null);
      seleccionPrecios.replaceChildren();
      datosCotizacion.hidden = seleccionarPrecio || !resultado.productos_detectados;
      confirmarRevision.hidden = !seleccionarPrecio && !resultado.productos_detectados;
      confirmarRevision.textContent = seleccionarPrecio
        ? "Usar selección"
        : "Confirmar e importar";
      tituloRevision.textContent =
        seleccionarPrecio ? "Seleccione la columna de precio" : "Revise el catálogo";

      if (!seleccionarPrecio && resultado.productos_detectados) {
        Object.keys(camposCotizacion).forEach(function (campo) {
          var control = camposCotizacion[campo];
          control.value = datosProveedorPrevios && datosProveedorPrevios[campo]
            ? datosProveedorPrevios[campo]
            : campo === "moneda"
              ? "USD"
              : "";
          restablecerValidacionCampo(control);
        });
      }

      if (seleccionarPrecio) {
        var gruposPrecio = Object.create(null);
        resultado.opciones_precio.forEach(function (opcion) {
          var indice = String(opcion.hoja_indice);
          if (!gruposPrecio[indice]) {
            gruposPrecio[indice] = { hoja: opcion.hoja, opciones: [] };
          }
          gruposPrecio[indice].opciones.push(opcion);
        });
        Object.keys(gruposPrecio).forEach(function (indiceHoja) {
          var grupo = gruposPrecio[indiceHoja];
          var etiqueta = document.createElement("label");
          etiqueta.className = "fuentes__precio-campo";
          etiqueta.appendChild(document.createTextNode(grupo.hoja));

          var selector = document.createElement("select");
          selector.className = "fuentes__precio-selector";
          selector.dataset.hojaIndice = indiceHoja;
          selector.setAttribute(
            "aria-label",
            "Precio para la hoja " + grupo.hoja
          );
          var vacioPrecio = document.createElement("option");
          vacioPrecio.value = "";
          vacioPrecio.textContent = "Seleccione una columna de precio";
          vacioPrecio.disabled = true;
          vacioPrecio.selected = true;
          selector.appendChild(vacioPrecio);
          grupo.opciones.forEach(function (candidata) {
            var opcionHtml = document.createElement("option");
            opcionHtml.value = String(candidata.columna_indice);
            opcionHtml.textContent = candidata.columna;
            selector.appendChild(opcionHtml);
          });
          etiqueta.appendChild(selector);
          seleccionPrecios.appendChild(etiqueta);
        });
      }

      dialogoRevision.showModal();
      return new Promise(function (resolver) {
        var completado = false;
        function terminar(valor) {
          if (completado) return;
          completado = true;
          dialogoRevision.removeEventListener("cancel", cancelar);
          cancelarRevision.removeEventListener("click", cancelarClick);
          cerrarRevision.removeEventListener("click", cancelarClick);
          confirmarRevision.removeEventListener("click", confirmar);
          dialogoRevision.close();
          resolver(valor);
        }
        function cancelar(evento) {
          evento.preventDefault();
          terminar(null);
        }
        function confirmar() {
          if (!seleccionarPrecio) {
            if (!resultado.productos_detectados) {
              terminar(null);
              return;
            }
            var datos = { proveedor: nombreProveedor(archivo.nombre) };
            var nombres = Object.keys(camposCotizacion);
            for (var campoIndice = 0; campoIndice < nombres.length; campoIndice++) {
              var nombreCampo = nombres[campoIndice];
              var control = camposCotizacion[nombreCampo];
              control.value = control.value.trim();
              control.dataset.tocado = "true";
              actualizarValidacionCampo(control, true);
              if (!control.reportValidity()) return;
              datos[nombreCampo] = control.value;
            }
            datosProveedorPrevios = Object.assign({}, datos);
            terminar(datos);
            return;
          }
          var seleccion = {};
          var selectores = seleccionPrecios.querySelectorAll("select");
          for (var i = 0; i < selectores.length; i++) {
            if (!selectores[i].value) {
              selectores[i].focus();
              return;
            }
            seleccion[selectores[i].dataset.hojaIndice] =
              Number(selectores[i].value);
          }
          terminar(seleccion);
        }
        function cancelarClick() {
          terminar(null);
        }
        cancelarRevision.addEventListener("click", cancelarClick);
        cerrarRevision.addEventListener("click", cancelarClick);
        confirmarRevision.addEventListener("click", confirmar);
        dialogoRevision.addEventListener("cancel", cancelar, { once: true });
      });
    }

    async function previsualizar(archivo, selecciones) {
      var formulario = new FormData();
      /* La previsualizacion de un Excel puede repetirse cuando hay que elegir
         la columna de precio. Se manda el token anterior para que el servidor
         reutilice esa fila pendiente en vez de crear un registro nuevo: asi
         el historial no muestra el mismo catalogo dos veces. */
      formulario.append("archivo", archivo.archivo, archivo.nombre);
      formulario.append("selecciones_precio", JSON.stringify(selecciones));
      if (archivo.tokenPrevisualizacion) {
        formulario.append("token_previo", archivo.tokenPrevisualizacion);
      }
      var respuesta = await Fipca.pedir("/api/v1/inventario/previsualizacion", {
        metodo: "POST",
        cuerpo: formulario,
        alProgreso: archivo.alProgreso,
        alIniciar: registrarCancelacion,
        timeoutMs: ESPERA_MAXIMA_MS,
      });
      if (respuesta.token) {
        archivo.tokenPrevisualizacion = respuesta.token;
        archivo.idArchivoPreview = respuesta.id_archivo;
      }
      return respuesta;
    }

    async function prepararImportacion(archivo, alProgreso) {
      archivo.alProgreso = alProgreso;
      var selecciones = {};
      var resultado;
      for (var intentos = 0; intentos < 20; intentos++) {
        mostrarEspera(archivo.nombre);
        try {
          resultado = await previsualizar(archivo, selecciones);
        } finally {
          ocultarEspera();
        }
        if (!resultado.seleccion_pendiente) break;
        var nuevas = await mostrarRevision(archivo, resultado, true);
        if (!nuevas) return null;
        Object.assign(selecciones, nuevas);
      }
      if (!resultado || resultado.seleccion_pendiente) {
        throw new Error("No se completó la selección de precios del catálogo.");
      }
      if (!resultado.productos_detectados) {
        return { selecciones: selecciones, confirmado: false, resultado: resultado };
      }
      var metadatos = await mostrarRevision(archivo, resultado, false);
      return {
        selecciones: selecciones,
        confirmado: Boolean(metadatos),
        metadatos: metadatos,
        resultado: resultado,
      };
    }

    function actualizar() {
      var total = archivos.length + historial.length;
      if (cuenta) {
        cuenta.textContent = total + (total === 1 ? " archivo" : " archivos");
      }
      if (cuentaMovil) cuentaMovil.textContent = String(total);
      if (vacio) vacio.hidden = total > 0;
      /* El buscador solo tiene sentido con archivos que filtrar; sin ellos
         se oculta y se limpia para no dejar un filtro dormido. */
      if (busqueda) {
        if (total === 0) {
          busqueda.hidden = true;
          consulta = "";
          if (entradaBusqueda && entradaBusqueda.value) entradaBusqueda.value = "";
        } else {
          busqueda.hidden = false;
        }
      }
      if (boton) boton.disabled = ocupacion();
      if (zona) zona.disabled = ocupacion();
      if (entrada) entrada.disabled = ocupacion();
      /* La prueba usa su propio selector, asi que no depende de la cola de
         carga: solo se bloquea mientras ella misma esta esperando. */
      if (botonExtraccion) botonExtraccion.disabled = extrayendo;
      if (entradaExtraccion) entradaExtraccion.disabled = extrayendo;
      if (lista) {
        lista.querySelectorAll(".fuentes__eliminar").forEach(function (nodo) {
          nodo.disabled = ocupacion();
        });
        lista.querySelectorAll("[data-seleccionar-id]").forEach(function (nodo) {
          nodo.disabled = ocupacion();
        });
      }
      actualizarLote();
    }

    function formatearFecha(iso) {
      /* Convierte ISO a objeto Date */
      if (!iso) return null;
      var partes = iso.split(/[T ]/);
      if (!partes[0]) return null;
      var f = new Date(partes[0] + (partes[0].indexOf("-") === -1 ? "" : "T12:00:00"));
      return f;
    }

    function claveFecha(fecha) {
      if (!fecha) return "9999-99-99";
      return fecha.toISOString().slice(0, 10);
    }

    function etiquetaFecha(fecha) {
      if (!fecha) return "Fecha desconocida";
      var hoy = new Date();
      hoy.setHours(0, 0, 0, 0);
      var ayer = new Date(hoy);
      ayer.setDate(ayer.getDate() - 1);
      var f = new Date(fecha);
      f.setHours(0, 0, 0, 0);
      if (f.getTime() === hoy.getTime()) return "Hoy";
      if (f.getTime() === ayer.getTime()) return "Ayer";
      var dd = String(f.getDate()).padStart(2, "0");
      var mm = String(f.getMonth() + 1).padStart(2, "0");
      var aa = f.getFullYear();
      return dd + "/" + mm + "/" + aa;
    }

    function pintar() {
      if (!lista) return;
      lista.querySelectorAll(".fuentes__archivo, .fuentes__grupo").forEach(function (nodo) {
        nodo.remove();
      });

      function agregarFila(archivo, indice, esLocal, contenedor) {
        var fila = document.createElement("li");
        fila.className = "fuentes__archivo";
        if (esLocal && archivo.estado === "subiendo") {
          fila.dataset.progresoIndice = String(indice);
        }

        var icono = document.createElement("span");
        icono.className = "fuentes__icono";
        icono.setAttribute("aria-hidden", "true");
        icono.textContent = String(archivo.ext || archivo.tipo || "").toUpperCase();

        var datos = document.createElement("span");
        datos.className = "fuentes__datos";

        var nombre = document.createElement("span");
        nombre.className = "fuentes__nombre";
        nombre.textContent = archivo.nombre;
        nombre.title = archivo.nombre;

        var meta = document.createElement("span");
        meta.className = "fuentes__meta";
        var tamano = archivo.tamano === undefined
          ? archivo.tamano_bytes
          : archivo.tamano;
        var detalles = [
          String(archivo.ext || archivo.tipo || "").toUpperCase(),
          formatear(tamano),
        ];
        if (esLocal) {
          var etiqueta = { cola: "En cola", subiendo: "Subiendo…" }[archivo.estado];
          detalles.push(etiqueta || ETIQUETAS_ESTADO[archivo.estado]);
        } else {
          detalles.push(ETIQUETAS_ESTADO[archivo.estado] || "Estado desconocido");
          if (archivo.proveedor) {
            detalles.push(
              archivo.proveedor +
                (archivo.vendedor ? " · Vendedor: " + archivo.vendedor : "")
            );
          }
          if (archivo.moneda) detalles.push(archivo.moneda);
          if (archivo.filas_ok || archivo.filas_error) {
            detalles.push(
              archivo.filas_ok + " correctas, " + archivo.filas_error + " con error"
            );
          }
        }
        meta.textContent = detalles.filter(Boolean).join(" · ");

        datos.appendChild(nombre);
        datos.appendChild(meta);
        if (esLocal && archivo.estado === "subiendo") {
          var progreso = document.createElement("span");
          progreso.className = "fuentes__progreso";

          var barraProgreso = document.createElement("span");
          barraProgreso.className = "fuentes__progreso-barra";
          barraProgreso.setAttribute("role", "progressbar");
          barraProgreso.setAttribute("aria-label", "Carga de " + archivo.nombre);
          barraProgreso.setAttribute("aria-valuemin", "0");
          barraProgreso.setAttribute("aria-valuemax", "100");
          barraProgreso.setAttribute(
            "aria-valuenow",
            String(archivo.progreso || 0)
          );
          barraProgreso.setAttribute(
            "aria-valuetext",
            (archivo.progreso || 0) + " %"
          );

          var valorProgreso = document.createElement("span");
          valorProgreso.className = "fuentes__progreso-valor";
          valorProgreso.style.width = (archivo.progreso || 0) + "%";
          barraProgreso.appendChild(valorProgreso);

          var textoProgreso = document.createElement("span");
          textoProgreso.className = "fuentes__progreso-porcentaje";
          textoProgreso.textContent = (archivo.progreso || 0) + " %";
          progreso.appendChild(barraProgreso);
          progreso.appendChild(textoProgreso);
          datos.appendChild(progreso);
        }
        fila.appendChild(icono);
        fila.appendChild(datos);
        if (esLocal) {
          if (!subiendo) {
            var quitar = document.createElement("button");
            quitar.type = "button";
            quitar.className = "fuentes__quitar";
            quitar.dataset.indice = String(indice);
            quitar.setAttribute("aria-label", "Quitar " + archivo.nombre);
            quitar.appendChild(iconoQuitar());
            fila.appendChild(quitar);
          } else if (archivo.estado === "subiendo") {
            var giro = document.createElement("span");
            giro.className = "fuentes__cargando";
            giro.setAttribute("aria-hidden", "true");
            fila.appendChild(giro);
          }
        } else {
          if (archivo.detalle) {
            var textoResumen = resumenDeArchivo(archivo);
            if (textoResumen) {
              var detalle = document.createElement("span");
              detalle.className = "fuentes__meta";
              detalle.textContent = textoResumen.slice(0, 180);
              datos.appendChild(detalle);
            }
          }
          if (puedeEliminar && archivo.id_archivo) {
            var acciones = document.createElement("span");
            acciones.className = "fuentes__acciones-archivo";
            var contenedorSelector = document.createElement("label");
            contenedorSelector.className = "fuentes__selector-contenedor";
            var selector = document.createElement("input");
            selector.type = "checkbox";
            selector.className = "fuentes__selector";
            selector.dataset.seleccionarId = String(archivo.id_archivo);
            selector.checked = Boolean(seleccionados[String(archivo.id_archivo)]);
            selector.disabled = ocupacion();
            selector.setAttribute(
              "aria-label",
              "Seleccionar catálogo " + archivo.nombre
            );
            contenedorSelector.appendChild(selector);
            acciones.appendChild(contenedorSelector);

            var eliminar = document.createElement("button");
            eliminar.type = "button";
            eliminar.className = "fuentes__eliminar";
            eliminar.dataset.idArchivo = String(archivo.id_archivo);
            eliminar.disabled = ocupacion();
            eliminar.setAttribute(
              "aria-label",
              "Eliminar el catálogo " + archivo.nombre +
                " y sus productos asociados"
            );
            eliminar.appendChild(iconoEliminar());
            acciones.appendChild(eliminar);
            fila.appendChild(acciones);
          }
        }
        (contenedor || lista).appendChild(fila);
      }

      /* Agrupar historial por fecha */
      var grupos = {};
      historial.forEach(function (archivo) {
        if (!esVisible(archivo)) return;
        var fecha = formatearFecha(archivo.fecha_de_subida);
        var clave = claveFecha(fecha);
        if (!grupos[clave]) grupos[clave] = { fecha: fecha, archivos: [] };
        grupos[clave].archivos.push(archivo);
      });

      var hoy = new Date(); hoy.setHours(0, 0, 0, 0);
      var claves = Object.keys(grupos).sort().reverse();

      /* Los archivos locales (cola) siempre van primero */
      archivos.forEach(function (archivo, indice) {
        if (!esVisible(archivo)) return;
        agregarFila(archivo, indice, true, lista);
      });

      /* Historial agrupado por fecha */
      claves.forEach(function (clave) {
        var grupo = grupos[clave];
        var etiqueta = etiquetaFecha(grupo.fecha);
        var total = grupo.archivos.length;

        var detalle = document.createElement("details");
        detalle.className = "fuentes__grupo";
        detalle.open = (clave === claveFecha(hoy) || clave === claveFecha(new Date(hoy.getTime() - 86400000)));
        var resumen = document.createElement("summary");
        resumen.className = "fuentes__grupo-titulo";
        resumen.textContent = etiqueta + " (" + total + ")";
        detalle.appendChild(resumen);

        var listaGrupo = document.createElement("ul");
        listaGrupo.className = "fuentes__lista-grupo";
        grupo.archivos.forEach(function (archivo, indice) {
          agregarFila(archivo, indice, false, listaGrupo);
        });
        detalle.appendChild(listaGrupo);
        lista.appendChild(detalle);
      });

      /* Si no hay grupos ni archivos locales, mostrar vacio */
      var visibles = 0;
      if (archivos.length) visibles += archivos.length;
      Object.keys(grupos).forEach(function (k) { visibles += grupos[k].archivos.length; });
      if (sinCoincidencias) {
        sinCoincidencias.hidden = !(consulta && visibles === 0);
      }
      actualizarLote();
    }

    function agregar(seleccion) {
      /* Notebook-style: hasta que la cola no termina no se aceptan mas
         archivos, para no colapsar la API con cargas en paralelo. */
      if (subiendo) {
        aviso(
          "Espere a que terminen de subirse los archivos en cola " +
            "antes de agregar más."
        );
        return;
      }
      if (!archivos.length) datosProveedorPrevios = null;
      var extensionesInvalidas = 0;
      var archivosVacios = 0;
      var archivosGrandes = 0;
      var repetidos = 0;
      var sobrantes = 0;
      var agregados = 0;

      Array.prototype.forEach.call(seleccion, function (archivo) {
        var ext = extension(archivo.name);
        if (EXTENSIONES.indexOf(ext) === -1) {
          extensionesInvalidas += 1;
          return;
        }
        if (archivo.size === 0) {
          archivosVacios += 1;
          return;
        }
        if (archivo.size > MAX_BYTES) {
          archivosGrandes += 1;
          return;
        }
        var yaEsta = archivos.some(function (guardado) {
          return guardado.nombre === archivo.name && guardado.tamano === archivo.size;
        });
        if (yaEsta) {
          repetidos += 1;
          return;
        }
        if (archivos.length >= MAX_ARCHIVOS) {
          sobrantes += 1;
          return;
        }
        archivos.push({
          nombre: archivo.name,
          tamano: archivo.size,
          ext: ext,
          estado: "cola",
          archivo: archivo,
        });
        agregados += 1;
      });

      var mensajes = [];
      if (extensionesInvalidas) {
        mensajes.push("Solo se aceptan archivos PDF, XLSX, DOCX o TXT.");
      }
      if (archivosVacios) {
        mensajes.push("No se pueden agregar archivos vacíos.");
      }
      if (archivosGrandes) {
        mensajes.push("Cada archivo debe pesar como máximo 100 MB.");
      }
      if (sobrantes) {
        mensajes.push("La lista admite como máximo " + MAX_ARCHIVOS + " archivos.");
      }
      if (repetidos) {
        mensajes.push("Uno de los archivos ya estaba en la lista.");
      }
      aviso(mensajes.join(" "));

      pintar();
      actualizar();
      /* Subida automatica: nada de botones, se procesa apenas se agrega
         un archivo valido (aunque el lote tenga que revisar otros). */
      if (agregados) subirCola();
    }

    async function subirCola() {
      if (subiendo || !archivos.length) return;
      subiendo = true;
      aviso("");
      pintar();
      actualizar();

      var cargados = 0;
      var cancelados = 0;
      var incidencias = [];
      var detallesTecnicos = [];
      try {
        for (var i = 0; i < archivos.length; i++) {
          var item = archivos[i];
          item.estado = "subiendo";
          item.progreso = 0;
          var actualizarPorcentaje = function (porcentaje) {
            item.progreso = Math.max(0, Math.min(100, Math.floor(porcentaje)));
            var indice = archivos.indexOf(item);
            var fila = lista && lista.querySelector(
              '[data-progreso-indice="' + indice + '"]'
            );
            if (!fila) return;
            var barraProgreso = fila.querySelector('[role="progressbar"]');
            var valorProgreso = fila.querySelector(".fuentes__progreso-valor");
            var textoProgreso = fila.querySelector(
              ".fuentes__progreso-porcentaje"
            );
            if (barraProgreso) {
              barraProgreso.setAttribute("aria-valuenow", String(item.progreso));
              barraProgreso.setAttribute(
                "aria-valuetext",
                item.progreso + " %"
              );
            }
            if (valorProgreso) valorProgreso.style.width = item.progreso + "%";
            if (textoProgreso) textoProgreso.textContent = item.progreso + " %";
            mensajeEstado(
              "Subiendo archivo " + (i + 1) + " de " +
                archivos.length + ": " + item.progreso + " %"
            );
          };
          pintar();
          mensajeEstado(
            "Preparando catálogo " + (i + 1) + " de " +
              archivos.length + "…"
          );

          try {
            var revision = await prepararImportacion(item, actualizarPorcentaje);
            if (!revision) {
              item.estado = "cancelado";
              item.detalle = "Importación cancelada; no se guardó ni se modificó el inventario.";
              cancelados += 1;
              /* Limpiar recursos de la previsualizacion en el servidor */
              if (item.tokenPrevisualizacion) {
                Fipca.pedir("/api/v1/inventario/previsualizacion/" + item.tokenPrevisualizacion, {
                  metodo: "DELETE",
                }).catch(function () {});
              }
              continue;
            }
            if (!revision.confirmado) {
              item.estado = "error";
              item.detalle = revision.resultado.detalle ||
                "No se detectaron productos para importar.";
              incidencias.push(
                item.nombre + ": no se detectaron productos para importar"
              );
              detallesTecnicos.push({
                nombre: item.nombre,
                detalle: item.detalle,
              });
              continue;
            }

            item.progreso = 0;
            actualizarPorcentaje(0);
            var respuesta;
            if (item.tokenPrevisualizacion) {
              /* Ingesta diferida: usar token en vez de re-subir el archivo */
              var cuerpoToken = new FormData();
              cuerpoToken.append("token", item.tokenPrevisualizacion);
              cuerpoToken.append(
                "metadatos_catalogo",
                JSON.stringify(revision.metadatos)
              );
              respuesta = await Fipca.pedir("/api/v1/inventario/ingesta", {
                metodo: "POST",
                cuerpo: cuerpoToken,
              });
            } else {
              var formulario = new FormData();
              formulario.append("archivos", item.archivo, item.nombre);
              formulario.append(
                "selecciones_precio",
                JSON.stringify(revision.selecciones)
              );
              formulario.append(
                "metadatos_catalogo",
                JSON.stringify([revision.metadatos])
              );
              respuesta = await Fipca.pedir("/api/v1/inventario/ingesta", {
                metodo: "POST",
                cuerpo: formulario,
                alProgreso: actualizarPorcentaje,
              });
            }
            var resultado = respuesta.resultados[0];
            item.estado = resultado.estado;
            item.detalle = resultado.detalle || "";
            cargados += respuesta.archivos_ok + respuesta.archivos_parciales;
            if (resultado.estado !== "ok") {
              incidencias.push(resumenDeCarga(resultado.nombre, resultado));
              detallesTecnicos.push({
                nombre: resultado.nombre,
                detalle: resultado.detalle || "sin detalle",
              });
            }
          } catch (fallo) {
            if (fallo.cancelado && !fallo.agotadoTiempo) {
              /* Cancelado por el usuario: no es un fallo del catalogo y no se
                 repite en el resumen de incidencias. */
              item.estado = "cancelado";
              item.detalle = "Analisis cancelado; no se guardo ni se modifico el inventario.";
              cancelados += 1;
              continue;
            }
            item.estado = "error";
            item.detalle = fallo.message || "No se pudo subir el archivo.";
            incidencias.push(item.nombre + ": no se pudo procesar el archivo");
            detallesTecnicos.push({
              nombre: item.nombre,
              detalle: item.detalle,
            });
          }
        }

        if (incidencias.length) {
          /* El detalle fila por fila va a la consola: en pantalla se resumen
             los productos importados y, si los hubo, las fichas omitidas. */
          detallesTecnicos.forEach(function (entrada) {
            detalleTecnico(
              entrada.nombre,
              entrada.detalle,
              "carga:" + entrada.nombre
            );
          });
          aviso(
            cargados + " archivo(s) cargado(s)." +
              (cancelados ? " " + cancelados + " cancelado(s)." : "") +
              " " + incidencias.join("; ") +
              ". El detalle está en la consola del navegador.",
            cargados ? "exito" : "error"
          );
        } else if (cancelados && !cargados) {
          aviso("No se importó ningún catálogo.", "error");
        } else if (cancelados) {
          aviso(
            cargados + " catálogo(s) cargado(s). " +
              cancelados + " importación(es) cancelada(s).",
            "exito"
          );
        } else {
          aviso(
            cargados + " archivo(s) cargado(s) y procesado(s) correctamente.",
            "exito"
          );
        }
      } finally {
        subiendo = false;
        mensajeEstado("");
        archivos = [];
        await cargarHistorial();
        pintar();
        actualizar();
        /* Avisa a la tabla del buscador de que hay productos nuevos, para que
           se refresque sola (la escucha esta en buscador.js). Solo cuando la
           ingesta sumo algo: al cancelar o fallar todos los archivos no hay
           nada nuevo que mostrar. */
        if (cargados) {
          window.dispatchEvent(new CustomEvent("catalogoIngresado"));
        }
      }
    }

    function abrirSelector() {
      if (entrada) entrada.click();
    }

    if (boton) boton.addEventListener("click", abrirSelector);
    if (zona) zona.addEventListener("click", abrirSelector);
    if (botonCancelar) {
      botonCancelar.addEventListener("click", cancelarEspera);
    }

    if (entrada) {
      entrada.addEventListener("change", function () {
        agregar(entrada.files);
        entrada.value = "";
      });
    }

    /* Prueba de extraccion (solo desarrollo): usa su propio selector y llama
       al endpoint que lee los archivos en memoria sin guardar nada. La
       peticion queda visible en la pestana de Red del navegador. No comparte
       la cola del panel porque esa se sube a /ingesta al instante. */
    function actualizarCuentaExtraccion() {
      if (!cuentaExtraccion) return;
      var total = archivosExtraccion.length;
      cuentaExtraccion.textContent = total
        ? total + (total === 1 ? " archivo elegido" : " archivos elegidos")
        : "Sin archivos elegidos";
    }

    function mensajeEstadoExtraccion(texto) {
      if (!estadoExtraccion) return;
      if (texto) {
        if (textoEstadoExtraccion) textoEstadoExtraccion.textContent = texto;
        estadoExtraccion.hidden = false;
      } else {
        estadoExtraccion.hidden = true;
        if (textoEstadoExtraccion) textoEstadoExtraccion.textContent = "";
      }
    }

    function pintarSalidaExtraccion(texto) {
      if (!salidaExtraccion) return;
      if (!texto) {
        salidaExtraccion.hidden = true;
        salidaExtraccion.textContent = "";
        return;
      }
      var cortado =
        texto.length > MAX_CARACTERES_SALIDA
          ? texto.slice(0, MAX_CARACTERES_SALIDA) +
            "\n… salida truncada: el JSON completo esta en la pestana de Red " +
            "del navegador (" + texto.length.toLocaleString("es-VE") +
            " caracteres)."
          : texto;
      salidaExtraccion.textContent = cortado;
      salidaExtraccion.hidden = false;
      salidaExtraccion.scrollTop = 0;
    }

    async function probarExtraccion() {
      if (extrayendo) return;
      var candidatos = archivosExtraccion.slice();
      if (!candidatos.length) {
        mensajeEstadoExtraccion(
          "Elija al menos un archivo antes de probar la extracción."
        );
        return;
      }
      if (candidatos.length > MAX_ARCHIVOS) {
        mensajeEstadoExtraccion(
          "La prueba admite hasta " + MAX_ARCHIVOS + " archivos por lote."
        );
        return;
      }

      var formulario = new FormData();
      candidatos.forEach(function (archivo) {
        formulario.append("archivos", archivo, archivo.name);
      });

      extrayendo = true;
      if (botonExtraccion) botonExtraccion.disabled = true;
      aviso("");
      pintarSalidaExtraccion("");
      mensajeEstadoExtraccion(
        "Extrayendo " + candidatos.length +
          (candidatos.length === 1 ? " archivo…" : " archivos…")
      );

      try {
        var respuesta = await Fipca.pedir(
          "/api/v1/inventario/extraccion-prueba",
          {
            metodo: "POST",
            cuerpo: formulario,
            timeoutMs: ESPERA_MAXIMA_MS,
            noRedirigir: true,
          }
        );
        mensajeEstadoExtraccion(
          "Extraídos " + respuesta.productos_extraidos +
          (respuesta.productos_extraidos === 1 ? " producto" : " productos") +
          " de " + respuesta.total_archivos +
          (respuesta.total_archivos === 1 ? " archivo" : " archivos") +
          " (nada se guardó)."
        );
        pintarSalidaExtraccion(JSON.stringify(respuesta, null, 2));
      } catch (fallo) {
        if (fallo.estado === 401) {
          Fipca.navegar("/login?expirada=1");
          return;
        }
        var detalle =
          fallo.datos && fallo.datos.detail
            ? JSON.stringify(fallo.datos, null, 2)
            : fallo.message || "No se pudo probar la extracción.";
        mensajeEstadoExtraccion(fallo.message || "No se pudo probar la extracción.");
        pintarSalidaExtraccion(detalle);
      } finally {
        extrayendo = false;
        actualizar();
      }
    }

    if (botonExtraccion) {
      botonExtraccion.addEventListener("click", probarExtraccion);
    }

    if (entradaExtraccion) {
      entradaExtraccion.addEventListener("change", function () {
        if (extrayendo) return;
        archivosExtraccion = Array.prototype.slice.call(entradaExtraccion.files);
        actualizarCuentaExtraccion();
        if (salidaExtraccion) salidaExtraccion.hidden = true;
        mensajeEstadoExtraccion("");
        entradaExtraccion.value = "";
      });
      actualizarCuentaExtraccion();
    }

    /* Buscador del panel: filtra sin recargar ni volver a pedir el
       historial, igual que lo hace la lista de resultados. */
    if (entradaBusqueda) {
      entradaBusqueda.addEventListener("input", function () {
        consulta = normalizar(entradaBusqueda.value).trim();
        pintar();
      });
    }

    if (seleccionarVisibles) {
      seleccionarVisibles.addEventListener("change", function () {
        lista.querySelectorAll("[data-seleccionar-id]").forEach(function (selector) {
          var idArchivo = selector.dataset.seleccionarId;
          if (seleccionarVisibles.checked) seleccionados[idArchivo] = true;
          else delete seleccionados[idArchivo];
        });
        pintar();
        actualizar();
      });
    }

    /* Arrastrar y soltar sobre la zona punteada. El contador evita que el
       resaltado parpadee al pasar sobre los elementos hijos. */
    if (zona) {
      zona.addEventListener("dragenter", function (evento) {
        evento.preventDefault();
        arrastre += 1;
        zona.setAttribute("data-activa", "true");
      });
      zona.addEventListener("dragover", function (evento) {
        evento.preventDefault();
      });
      zona.addEventListener("dragleave", function () {
        arrastre = Math.max(0, arrastre - 1);
        if (arrastre === 0) zona.removeAttribute("data-activa");
      });
      zona.addEventListener("drop", function (evento) {
        evento.preventDefault();
        arrastre = 0;
        zona.removeAttribute("data-activa");
        agregar(evento.dataTransfer.files);
      });
    }

    /* Si se suelta un archivo fuera de la zona, el navegador lo abriria y se
       perderia la conversacion: se anula solo para arrastres de archivos. */
    function evitarNavegacion(evento) {
      if (
        evento.dataTransfer &&
        Array.prototype.indexOf.call(evento.dataTransfer.types, "Files") !== -1
      ) {
        evento.preventDefault();
      }
    }
    document.addEventListener("dragover", evitarNavegacion);
    document.addEventListener("drop", evitarNavegacion);

    if (lista) {
      /* dataset.idArchivo crea el atributo data-id-archivo: el selector CSS
         debe ir con guiones o nunca coincidira con el boton. */
      lista.addEventListener("click", function (evento) {
        var eliminar = evento.target.closest("[data-id-archivo]");
        if (eliminar) {
          eliminarCatalogo(eliminar);
          return;
        }
        var quitar = evento.target.closest("[data-indice]");
        if (!quitar) return;
        var indice = Number(quitar.dataset.indice);
        archivos.splice(indice, 1);
        aviso("");
        pintar();
        actualizar();

        /* Al reconstruir la lista se pierde el foco: se devuelve al boton
           equivalente o, si ya no quedan archivos, al de agregar. */
        var restantes = lista.querySelectorAll(".fuentes__quitar");
        if (restantes.length) {
          restantes[Math.min(indice, restantes.length - 1)].focus();
        } else if (boton) {
          boton.focus();
        }
      });
      lista.addEventListener("change", function (evento) {
        var selector = evento.target.closest("[data-seleccionar-id]");
        if (!selector) return;
        var idArchivo = selector.dataset.seleccionarId;
        if (selector.checked) seleccionados[idArchivo] = true;
        else delete seleccionados[idArchivo];
        actualizarLote();
      });
    }

    /* Solicitud del cliente: un catalogo se puede eliminar incluso cuando ya
       fue procesado; la API tambien quita sus productos de la base y borra el
       original del disco. Se pide confirmacion porque no hay deshacer. */
    async function eliminarCatalogo(botonEliminar) {
      if (ocupacion()) return;
      var idArchivo = Number(botonEliminar.dataset.idArchivo);
      if (!idArchivo) return;

      var fila = botonEliminar.closest(".fuentes__archivo");
      var nodoNombre = fila ? fila.querySelector(".fuentes__nombre") : null;
      var nombre = nodoNombre && nodoNombre.textContent
        ? nodoNombre.textContent.trim()
        : "";
      var cargadas = 0;
      var historialEncontrado = historial.find(function (archivo) {
        return Number(archivo.id_archivo) === idArchivo;
      });
      if (historialEncontrado) cargadas = Number(historialEncontrado.filas_ok || 0);

      var descripcion = nombre
        ? "Se eliminará el catálogo «" + nombre + "»"
        : "Se eliminará el catálogo";
      if (cargadas > 0) {
        descripcion +=
          " junto con " + cargadas + " producto" + (cargadas === 1 ? "" : "s") +
          " que provienen de él";
      }
      descripcion +=
        ", incluso si ya fue procesado. Esta acción no se puede deshacer.";

      var proseguir = false;
      if (window.Swal && window.Swal.fire) {
        var confirmacion = await window.Swal.fire({
          icon: "warning",
          title: "¿Eliminar el catálogo?",
          text: descripcion,
          showCancelButton: true,
          confirmButtonText: "Eliminar catálogo",
          cancelButtonText: "Conservar",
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
        proseguir = confirmacion.isConfirmed;
      } else if (window.confirm) {
        proseguir = window.confirm(descripcion);
      }
      if (!proseguir) return;

      eliminando = true;
      aviso("");
      actualizar();
      botonEliminar.disabled = true;

      try {
        var resultado = await Fipca.pedir(
          "/api/v1/inventario/archivos/" + idArchivo,
          { metodo: "DELETE" }
        );
        delete seleccionados[String(idArchivo)];
        var unidad =
          resultado.productos_eliminados === 1 ? " producto" : " productos";
        await Fipca.aviso(
          null,
          "Catálogo eliminado junto con " +
            resultado.productos_eliminados + unidad + ".",
          "exito"
        );
      } catch (error) {
        aviso(error.message || "No se pudo eliminar el catálogo.");
      } finally {
        eliminando = false;
        await cargarHistorial();
        actualizar();
        var restantes = lista.querySelectorAll(".fuentes__eliminar");
        if (restantes.length) restantes[0].focus();
        else if (boton && !boton.disabled) boton.focus();
        window.dispatchEvent(new CustomEvent("catalogoEliminado"));
      }
    }

    async function eliminarCatalogosSeleccionados() {
      if (ocupacion()) return;
      var ids = Object.keys(seleccionados).map(Number);
      if (ids.length < 2) return;

      var catalogosSeleccionados = historial.filter(function (archivo) {
        return seleccionados[String(archivo.id_archivo)];
      });
      var nombres = catalogosSeleccionados.map(function (archivo) {
        return archivo.nombre;
      });
      var nombresVisibles = nombres.slice(0, 4).join(", ");
      if (nombres.length > 4) {
        nombresVisibles += " y " + (nombres.length - 4) + " más";
      }
      var descripcion =
        "Se eliminarán " + ids.length + " catálogos" +
        (nombresVisibles ? ": " + nombresVisibles : "") +
        ". También se retirarán sus productos asociados" +
        " y los archivos originales. Esta acción no se puede deshacer.";

      var proseguir = false;
      if (window.Swal && window.Swal.fire) {
        var confirmacion = await window.Swal.fire({
          icon: "warning",
          title: "¿Eliminar los catálogos seleccionados?",
          text: descripcion,
          showCancelButton: true,
          confirmButtonText: "Eliminar catálogos",
          cancelButtonText: "Conservar",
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
        proseguir = confirmacion.isConfirmed;
      } else if (window.confirm) {
        proseguir = window.confirm(descripcion);
      }
      if (!proseguir) return;

      eliminando = true;
      aviso("");
      actualizar();
      eliminarSeleccionados.disabled = true;

      try {
        var resultado = await Fipca.pedir(
          "/api/v1/inventario/archivos/eliminacion-multiple",
          {
            metodo: "POST",
            cuerpo: { ids_archivos: ids },
          }
        );
        ids.forEach(function (idArchivo) {
          delete seleccionados[String(idArchivo)];
        });
        var cantidad = resultado.eliminados.length;
        var productos = resultado.eliminados.reduce(function (total, archivo) {
          return total + archivo.productos_eliminados;
        }, 0);
        var mensaje = cantidad
          ? "Se eliminaron " + cantidad +
            (cantidad === 1 ? " catálogo y " : " catálogos y ") +
            productos + (productos === 1 ? " producto." : " productos.")
          : "No se eliminó ningún catálogo.";
        if (resultado.ids_no_encontrados.length) {
          var faltantes = resultado.ids_no_encontrados.map(function (idArchivo) {
            var archivo = catalogosSeleccionados.find(function (item) {
              return Number(item.id_archivo) === idArchivo;
            });
            return archivo ? archivo.nombre : "ID " + idArchivo;
          });
          mensaje += " No se encontraron: " + faltantes.join(", ") + ".";
        }
        aviso(
          mensaje,
          resultado.ids_no_encontrados.length ? "error" : "exito"
        );
      } catch (fallo) {
        aviso(fallo.message || "No se pudieron eliminar los catálogos.");
      } finally {
        eliminando = false;
        await cargarHistorial();
        actualizar();
        var restantes = lista.querySelectorAll(".fuentes__eliminar");
        if (restantes.length) restantes[0].focus();
        else if (boton && !boton.disabled) boton.focus();
        window.dispatchEvent(new CustomEvent("catalogoEliminado"));
      }
    }

    if (eliminarSeleccionados) {
      eliminarSeleccionados.addEventListener(
        "click",
        eliminarCatalogosSeleccionados
      );
    }

    async function cargarHistorial() {
      try {
        var nuevosArchivos = await Fipca.pedir("/api/v1/inventario/archivos");
        /* Defensa para registros creados antes del arreglo: las filas de una
           previsualizacion (pendiente o rechazada) no son catalogos y no se
           pintan, para no duplicar el mismo archivo en el panel. */
        nuevosArchivos = nuevosArchivos.filter(function (archivo) {
          return archivo.estado !== "pendiente" && archivo.estado !== "rechazado";
        });
        var idsDisponibles = Object.create(null);
        nuevosArchivos.forEach(function (archivo) {
          idsDisponibles[String(archivo.id_archivo)] = true;
        });
        Object.keys(seleccionados).forEach(function (idArchivo) {
          if (!idsDisponibles[idArchivo]) delete seleccionados[idArchivo];
        });
        historial = nuevosArchivos;
        pintar();
        actualizar();
      } catch (fallo) {
        aviso("No se pudo consultar el historial de catálogos.");
      }
    }

    /* Cajon del telefono: se abre sobre la conversacion y se cierra con la
       aspa, el velo o la tecla Escape. */
    function abrirPanel() {
      if (!movil.matches) return;
      panel.hidden = false;
      panel.setAttribute("data-abierto", "true");
      if (velo) velo.hidden = false;
      if (abrir) abrir.setAttribute("aria-expanded", "true");
      /* Se lee el ancho para forzar el recalculo: sin el, el panel aun esta
         oculto y el boton de cierre no admite foco. */
      void panel.offsetWidth;
      if (cerrar) cerrar.focus();
      /* Despues de mover el foco, el resto de la vista deja de ser navegable
         mientras el cajon esta abierto. */
      if (principal) principal.inert = true;
    }

    function cerrarPanel() {
      if (panel.getAttribute("data-abierto") !== "true") return;
      panel.removeAttribute("data-abierto");
      if (velo) velo.hidden = true;
      if (principal) principal.inert = false;
      if (abrir) {
        abrir.setAttribute("aria-expanded", "false");
        abrir.focus();
      }
    }

    if (abrir) abrir.addEventListener("click", abrirPanel);
    if (cerrar) cerrar.addEventListener("click", cerrarPanel);
    if (velo) velo.addEventListener("click", cerrarPanel);

    document.addEventListener("keydown", function (evento) {
      if (evento.key === "Escape") cerrarPanel();
    });

    if (movil.addEventListener) {
      movil.addEventListener("change", function (evento) {
        if (evento.matches) {
          cerrarPanelSesiones(false);
          if (panelSesiones) {
            panelSesiones.inert = !escritorio.matches;
          }
          if (veloSesiones) veloSesiones.hidden = true;
          if (abrirSesiones) {
            abrirSesiones.setAttribute("aria-expanded", "false");
          }
          actualizarPanelesEscritorio();
          return;
        }
        panel.removeAttribute("data-abierto");
        panel.hidden = false;
        if (velo) velo.hidden = true;
        if (principal) principal.inert = false;
        if (abrir) abrir.setAttribute("aria-expanded", "false");
        if (panelSesiones) {
          panelSesiones.removeAttribute("data-abierto");
          panelSesiones.inert = !escritorio.matches;
          if (veloSesiones) veloSesiones.hidden = true;
        }
        if (abrirSesiones) abrirSesiones.setAttribute("aria-expanded", "false");
        actualizarPanelesEscritorio();
      });
    }

    if (panelSesiones) panelSesiones.inert = escritorio.matches ? false : true;
    actualizarPanelesEscritorio();

    cargarHistorial();
    actualizar();
  });
})();
