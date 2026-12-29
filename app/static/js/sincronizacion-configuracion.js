(function () {
  "use strict";

  var panel = document.getElementById("panel-sincronizacion");
  if (!panel || !window.Fipca || typeof window.Fipca.pedir !== "function") return;

  var estadoEl = document.getElementById("sync-estado");
  var tituloEl = document.getElementById("sync-estado-titulo");
  var detalleEl = document.getElementById("sync-estado-detalle");
  var errorEl = document.getElementById("sync-error");
  var actualizarEl = document.getElementById("sync-actualizar");
  var textoActualizarEl = actualizarEl.querySelector("span");
  var cancelarEl = document.getElementById("sync-cancelar");
  var conjuntosEl = document.getElementById("sync-conjuntos");
  var incidenciasEl = document.getElementById("sync-incidencias");
  var ultimaActualizacionEl = document.getElementById("sync-actualizado");
  var temporizador = null;
  var solicitudEnCurso = false;

  var zonaHoraria = "America/Caracas";
  var formatoFecha = new Intl.DateTimeFormat("es-VE", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    timeZone: zonaHoraria,
  });
  var formatoNumero = new Intl.NumberFormat("es-VE");

  function texto(id, valor) {
    var elemento = document.getElementById(id);
    if (elemento) elemento.textContent = valor;
  }

  function formatearFecha(valor) {
    if (!valor) return "No disponible";
    var fecha = new Date(valor);
    if (Number.isNaN(fecha.getTime())) return "Fecha no válida";
    return formatoFecha.format(fecha);
  }

  function formatearNumero(valor) {
    return typeof valor === "number" && Number.isFinite(valor)
      ? formatoNumero.format(valor)
      : "—";
  }

  function formatearDuracion(valor) {
    if (typeof valor !== "number" || !Number.isFinite(valor) || valor < 0) {
      return "No disponible";
    }
    if (valor < 1000) return formatoNumero.format(valor) + " ms";
    if (valor < 60000) {
      return new Intl.NumberFormat("es-VE", {
        maximumFractionDigits: 1,
      }).format(valor / 1000) + " s";
    }
    var minutos = Math.floor(valor / 60000);
    var segundos = Math.floor((valor % 60000) / 1000);
    return minutos + " min " + segundos + " s";
  }

  function etiquetaResultado(resultado) {
    var etiquetas = {
      ok: "Correcta",
      parcial: "Parcial",
      error: "Error",
      en_curso: "En curso",
      cancelada: "Cancelada",
      no_disponible: "No disponible",
    };
    if (!resultado) return "Sin ejecución";
    return etiquetas[resultado] || resultado.replace(/_/g, " ");
  }

  function claseResultado(resultado) {
    if (resultado === "ok") return "ok";
    if (
      resultado === "parcial" ||
      resultado === "en_curso" ||
      resultado === "cancelada"
    ) {
      return "aviso";
    }
    if (resultado === "error") return "error";
    return "neutro";
  }

  function agregarCelda(fila, valor, encabezado) {
    var celda = document.createElement(encabezado ? "th" : "td");
    if (encabezado) celda.scope = "row";
    celda.textContent = valor === null || valor === undefined || valor === ""
      ? "—"
      : String(valor);
    fila.appendChild(celda);
    return celda;
  }

  function mostrarMensajeTabla(contenedor, columnas, mensaje) {
    var fila = document.createElement("tr");
    var celda = document.createElement("td");
    celda.colSpan = columnas;
    celda.textContent = mensaje;
    fila.appendChild(celda);
    contenedor.replaceChildren(fila);
  }

  function renderizarConjuntos(conjuntos) {
    if (conjuntos.length === 0) {
      mostrarMensajeTabla(conjuntosEl, 9, "No hay conjuntos de sincronización registrados.");
      return;
    }

    var fragmento = document.createDocumentFragment();
    conjuntos.forEach(function (conjunto) {
      var fila = document.createElement("tr");
      agregarCelda(fila, conjunto.tabla, true);

      var celdaResultado = document.createElement("td");
      var etiqueta = document.createElement("span");
      etiqueta.className =
        "sincronizacion-db__resultado sincronizacion-db__resultado--" +
        claseResultado(conjunto.ultimo_resultado);
      etiqueta.textContent = etiquetaResultado(conjunto.ultimo_resultado);
      celdaResultado.appendChild(etiqueta);
      fila.appendChild(celdaResultado);

      agregarCelda(fila, formatearNumero(conjunto.filas_leidas));
      agregarCelda(fila, formatearNumero(conjunto.filas_escritas));
      agregarCelda(fila, formatearNumero(conjunto.filas_incidencia));
      agregarCelda(fila, formatearDuracion(conjunto.duracion_ms));
      agregarCelda(fila, formatearFecha(conjunto.ultima_carga));
      agregarCelda(fila, formatearFecha(conjunto.ultima_reconciliacion));
      agregarCelda(
        fila,
        conjunto.marca_agua ? formatearFecha(conjunto.marca_agua) : "—"
      );
      fragmento.appendChild(fila);
    });
    conjuntosEl.replaceChildren(fragmento);
  }

  function renderizarIncidencias(incidencias) {
    if (incidencias.length === 0) {
      mostrarMensajeTabla(incidenciasEl, 5, "No hay incidencias recientes.");
      return;
    }

    var fragmento = document.createDocumentFragment();
    incidencias.forEach(function (incidencia) {
      var fila = document.createElement("tr");
      agregarCelda(fila, formatearNumero(incidencia.id_ejecucion));
      agregarCelda(fila, formatearFecha(incidencia.detectada_en));
      agregarCelda(fila, incidencia.tabla);
      agregarCelda(fila, incidencia.clave);
      agregarCelda(fila, incidencia.motivo);
      fragmento.appendChild(fila);
    });
    incidenciasEl.replaceChildren(fragmento);
  }

  function validarRespuesta(datos) {
    if (
      !datos ||
      typeof datos !== "object" ||
      typeof datos.en_curso !== "boolean" ||
      !Array.isArray(datos.conjuntos) ||
      !Array.isArray(datos.incidencias_recientes)
    ) {
      throw new Error("El servidor devolvió un estado de sincronización incompleto.");
    }
  }

  function renderizarEstado(datos) {
    var ultima = datos.ultima_ejecucion;
    var ejecucionActiva = datos.ejecucion_en_curso;
    var resultado = ultima ? ultima.resultado : null;

    if (cancelarEl) cancelarEl.hidden = !datos.en_curso;

    if (datos.en_curso) {
      estadoEl.dataset.estado = "en_curso";
      tituloEl.textContent = "Sincronización en curso";
      detalleEl.textContent = ejecucionActiva
        ? "Ejecución " + formatearNumero(ejecucionActiva.id_ejecucion) +
          " · iniciada " + formatearFecha(ejecucionActiva.inicio) +
          " · el estado se actualizará automáticamente."
        : "El servidor informa una ejecución activa; el estado se actualizará automáticamente.";
    } else if (!ultima) {
      estadoEl.dataset.estado = "sin_datos";
      tituloEl.textContent = "No hay ejecuciones registradas";
      detalleEl.textContent = "Todavía no hay resultados de sincronización para mostrar.";
    } else {
      estadoEl.dataset.estado = claseResultado(resultado);
      tituloEl.textContent = "Última ejecución: " + etiquetaResultado(resultado);
      detalleEl.textContent =
        "Ejecución " + formatearNumero(ultima.id_ejecucion) +
        " · modo " + (ultima.modo || "no disponible") +
        " · inicio " + formatearFecha(ultima.inicio) +
        " · fin " + formatearFecha(ultima.fin);
    }

    var automatica = datos.habilitado;
    texto("sync-automatico", typeof automatica === "boolean"
      ? automatica ? "Activada" : "Desactivada"
      : "No disponible");
    texto("sync-intervalo", typeof datos.intervalo_minutos === "number"
      ? formatearNumero(datos.intervalo_minutos) + " minutos"
      : "No disponible");
    texto("sync-fuente-ventas", datos.fuente_ventas || "No disponible");
    texto("sync-fuente-catalogo", datos.fuente_catalogo || "No disponible");

    texto(
      "sync-inicio",
      ultima ? "Inicio: " + formatearFecha(ultima.inicio) : "Sin ejecuciones registradas"
    );
    texto(
      "sync-fin",
      ultima ? "Fin: " + formatearFecha(ultima.fin) : ""
    );
    texto(
      "sync-duracion",
      ultima ? formatearDuracion(ultima.duracion_ms) : "No disponible"
    );
    texto("sync-leidas", ultima ? formatearNumero(ultima.filas_leidas) : "—");
    texto("sync-escritas", ultima ? formatearNumero(ultima.filas_escritas) : "—");
    texto(
      "sync-incidencias-total",
      ultima ? formatearNumero(ultima.filas_incidencia) : "—"
    );

    renderizarConjuntos(datos.conjuntos);
    renderizarIncidencias(datos.incidencias_recientes);
    ultimaActualizacionEl.textContent =
      "Estado consultado: " + formatearFecha(new Date().toISOString());
  }

  function programarConsulta(retraso) {
    window.clearTimeout(temporizador);
    temporizador = window.setTimeout(cargarEstado, retraso);
  }

  async function cargarEstado() {
    if (solicitudEnCurso) return;
    solicitudEnCurso = true;
    window.clearTimeout(temporizador);
    actualizarEl.disabled = true;
    actualizarEl.setAttribute("aria-busy", "true");
    textoActualizarEl.textContent = "Actualizando…";

    try {
      var datos = await window.Fipca.pedir("/api/v1/sincronizacion/dbisam/estado");
      validarRespuesta(datos);
      renderizarEstado(datos);
      errorEl.hidden = true;
      if (datos.en_curso) programarConsulta(5000);
    } catch (error) {
      console.error("No se pudo actualizar el estado de sincronización DBISAM.", error);
      errorEl.textContent =
        "No se pudo consultar la sincronización. " +
        (error && error.message ? error.message + " " : "") +
        "Revisa tu conexión y vuelve a actualizar; se conservarán los últimos datos cargados.";
      errorEl.hidden = false;
      programarConsulta(15000);
    } finally {
      solicitudEnCurso = false;
      actualizarEl.disabled = false;
      actualizarEl.removeAttribute("aria-busy");
      textoActualizarEl.textContent = "Actualizar estado";
    }
  }

  function notificarCancelacion(mensaje, tipo) {
    if (typeof window.Fipca.aviso === "function") {
      window.Fipca.aviso(null, mensaje, tipo).catch(function (error) {
        console.error("No se pudo mostrar el aviso de cancelación.", error);
      });
    }
  }

  async function cancelarSincronizacion() {
    if (!cancelarEl) return;
    var passwordConfirmacion = null;
    try {
      passwordConfirmacion = await window.Fipca.confirmarPassword({
        titulo: "Cancelar sincronización",
        texto: "Ingrese su contraseña actual para detener la sincronización en curso.",
        boton: "Cancelar sincronización",
      });
    } catch (error) {
      notificarCancelacion("No se pudo pedir la confirmación de contraseña.", "error");
      return;
    }
    if (!passwordConfirmacion) return;

    cancelarEl.disabled = true;
    try {
      var respuesta = await window.Fipca.pedir(
        "/api/v1/sincronizacion/dbisam/cancelar",
        {
          metodo: "POST",
          cuerpo: { password_confirmacion: passwordConfirmacion },
        }
      );
      notificarCancelacion(
        (respuesta && respuesta.mensaje) || "Sincronización cancelada.",
        "info"
      );
      await cargarEstado();
    } catch (error) {
      notificarCancelacion(
        (error && error.message) || "No se pudo cancelar la sincronización.",
        "error"
      );
    } finally {
      cancelarEl.disabled = false;
    }
  }

  actualizarEl.addEventListener("click", cargarEstado);
  if (cancelarEl) cancelarEl.addEventListener("click", cancelarSincronizacion);
  cargarEstado();
})();
