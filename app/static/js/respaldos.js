/* Programacion y seguimiento de respaldos, solo para administracion. */
(function () {
  "use strict";

  var ruta = "/api/v1/respaldos";
  var formulario = document.getElementById("form-programacion-respaldos");
  if (!formulario) return;

  var campoAutomaticos = document.getElementById("respaldos-automaticos");
  var campoDia = document.getElementById("respaldos-dia");
  var campoHora = document.getElementById("respaldos-hora");
  var botonGuardar = document.getElementById("guardar-programacion-respaldos");
  var botonManual = document.getElementById("crear-respaldo-manual");
  var giroManual = document.getElementById("giro-respaldo-manual");
  var botonRestaurar = document.getElementById("restaurar-respaldo");
  var giroRestaurar = document.getElementById("giro-restaurar-respaldo");
  var aviso = document.getElementById("aviso-respaldos");
  var destino = document.getElementById("respaldos-destino");
  var estadoWorker = document.getElementById("respaldos-worker");
  var ultimoArchivo = document.getElementById("respaldos-ultimo");
  var temporizadorConsulta = null;
  var trabajoActivo = false;
  var tipoTrabajoActivo = null;
  var cargado = false;
  var workerDisponible = false;
  var programacionDisponible = false;
  var respaldoDisponible = false;

  function actualizarControles() {
    var restaurando = tipoTrabajoActivo === "restauracion";
    window.Fipca.cargando(
      botonManual,
      giroManual,
      trabajoActivo && !restaurando,
      "Creando respaldo..."
    );
    window.Fipca.cargando(
      botonRestaurar,
      giroRestaurar,
      trabajoActivo && restaurando,
      "Restaurando..."
    );
    formulario.setAttribute("aria-busy", trabajoActivo ? "true" : "false");
    botonGuardar.disabled = !cargado || !programacionDisponible || trabajoActivo;
    botonManual.disabled = !cargado || !workerDisponible || trabajoActivo;
    botonRestaurar.disabled =
      !cargado || !workerDisponible || !respaldoDisponible || trabajoActivo;
  }

  function iniciarTrabajo(tipo) {
    trabajoActivo = true;
    tipoTrabajoActivo = tipo;
    actualizarControles();
  }

  function terminarTrabajo() {
    trabajoActivo = false;
    tipoTrabajoActivo = null;
    actualizarControles();
  }

  function mostrarAviso(mensaje, tipo) {
    aviso.textContent = mensaje;
    aviso.dataset.tipo = tipo || "error";
    aviso.hidden = false;
  }

  function ocultarAviso() {
    aviso.textContent = "";
    aviso.hidden = true;
    delete aviso.dataset.tipo;
  }

  function formatoFecha(valor) {
    var fecha = new Date(valor);
    if (Number.isNaN(fecha.getTime())) return "Fecha no disponible";
    return new Intl.DateTimeFormat("es-VE", {
      dateStyle: "medium",
      timeStyle: "short",
      timeZone: "America/Caracas",
    }).format(fecha);
  }

  function formatoTamano(bytes) {
    if (!Number.isFinite(bytes) || bytes < 0) return "";
    return new Intl.NumberFormat("es-VE", {
      style: "unit",
      unit: "megabyte",
      maximumFractionDigits: 1,
    }).format(bytes / (1024 * 1024));
  }

  function estadoTrabajo(trabajo) {
    if (!trabajo) return "Todavía no hay respaldos.";
    if (trabajo.estado === "pendiente") {
      return trabajo.tipo === "restauracion"
        ? "En cola para restaurarse."
        : "En cola para generarse.";
    }
    if (trabajo.estado === "ejecutando") {
      return trabajo.tipo === "restauracion"
        ? "Restaurando los datos…"
        : "Generando el respaldo…";
    }
    if (trabajo.estado === "fallido") {
      return trabajo.error || "No se pudo completar el respaldo.";
    }
    if (trabajo.estado === "completado") {
      return (trabajo.tipo === "restauracion" ? "Restaurado " : "Creado ") +
        formatoFecha(trabajo.terminado_en) +
        (trabajo.archivo ? " · " + trabajo.archivo : "");
    }
    return "Estado del respaldo no disponible.";
  }

  function actualizarResumen(datos) {
    destino.textContent = datos.destino || "No configurada";
    workerDisponible = Boolean(datos.worker_disponible);
    estadoWorker.textContent = workerDisponible
      ? "Disponible"
      : "No disponible";
    if (datos.ultimo_archivo) {
      respaldoDisponible = true;
      ultimoArchivo.textContent =
        datos.ultimo_archivo.nombre + " · " +
        formatoFecha(datos.ultimo_archivo.modificado_en) + " · " +
        formatoTamano(datos.ultimo_archivo.bytes);
    } else {
      respaldoDisponible = false;
      ultimoArchivo.textContent = "Todavía no hay respaldos.";
    }

    var programacion = datos.programacion;
    programacionDisponible = Boolean(programacion);
    if (programacion) {
      campoAutomaticos.checked = programacion.automaticos_activos;
      campoDia.value = String(programacion.dia_semana);
      campoHora.value = programacion.hora;
    }

    cargado = true;
    actualizarControles();
    if (datos.mensaje) mostrarAviso(datos.mensaje, "error");
    if (
      datos.ultimo_trabajo &&
      ["pendiente", "ejecutando"].includes(datos.ultimo_trabajo.estado)
    ) {
      seguimiento(datos.ultimo_trabajo.id, datos.ultimo_trabajo.tipo);
    }
  }

  async function cargarEstado() {
    try {
      var datos = await window.Fipca.pedir(ruta);
      if (!datos.configurado) {
        actualizarResumen(datos);
        return;
      }
      ocultarAviso();
      actualizarResumen(datos);
    } catch (error) {
      cargado = false;
      workerDisponible = false;
      actualizarControles();
      mostrarAviso(error.message, "error");
    }
  }

  function programarConsulta(trabajoId, demora) {
    if (temporizadorConsulta) window.clearTimeout(temporizadorConsulta);
    temporizadorConsulta = window.setTimeout(function () {
      consultarTrabajo(trabajoId);
    }, demora);
  }

  function seguimiento(trabajoId, tipo) {
    iniciarTrabajo(tipo);
    programarConsulta(trabajoId, 1500);
  }

  async function consultarTrabajo(trabajoId) {
    try {
      var respuesta = await window.Fipca.pedir(
        ruta + "/" + encodeURIComponent(trabajoId)
      );
      var trabajo = respuesta.trabajo;
      if (trabajo.estado === "completado") {
        terminarTrabajo();
        await cargarEstado();
        await window.Swal.fire({
          icon: "success",
          title: trabajo.tipo === "restauracion"
            ? "Restauración exitosa"
            : "Respaldo creado",
          text: estadoTrabajo(trabajo),
          confirmButtonText: "Aceptar",
          buttonsStyling: false,
          customClass: {
            popup: "fipca-alerta",
            confirmButton: "btn-fipca",
          },
        });
        return;
      }
      if (trabajo.estado === "fallido") {
        terminarTrabajo();
        mostrarAviso(estadoTrabajo(trabajo), "error");
        return;
      }
      mostrarAviso(
        trabajo.estado === "ejecutando"
          ? trabajo.tipo === "restauracion"
            ? "Restaurando las bases de datos y los catálogos. Puede tardar unos minutos."
            : "Generando el respaldo. Puede tardar unos minutos."
          : trabajo.tipo === "restauracion"
            ? "Restauración solicitada. Comenzará en breve."
            : "Solicitud recibida. El respaldo comenzará en breve.",
        "info"
      );
      programarConsulta(trabajoId, 2500);
    } catch (error) {
      mostrarAviso(
        "La operación sigue en curso, pero no se pudo consultar su estado. " +
          "Se volverá a intentar automáticamente.",
        "info"
      );
      programarConsulta(trabajoId, 10000);
    }
  }

  formulario.addEventListener("submit", async function (evento) {
    evento.preventDefault();
    if (trabajoActivo) return;
    ocultarAviso();
    botonGuardar.disabled = true;
    try {
      await window.Fipca.pedir(ruta + "/programacion", {
        metodo: "PUT",
        cuerpo: {
          automaticos_activos: campoAutomaticos.checked,
          dia_semana: Number(campoDia.value),
          hora: campoHora.value,
        },
      });
      mostrarAviso("Programación guardada.", "exito");
      await cargarEstado();
    } catch (error) {
      mostrarAviso(error.message, "error");
    } finally {
      actualizarControles();
    }
  });

  botonManual.addEventListener("click", async function () {
    if (trabajoActivo) return;
    ocultarAviso();
    var passwordConfirmacion = await window.Fipca.confirmarPassword({
      titulo: "Confirmar creación de respaldo",
      texto: "Ingrese su contraseña actual para crear un respaldo manual.",
      boton: "Crear respaldo",
    });
    if (!passwordConfirmacion) return;

    iniciarTrabajo("manual");
    try {
      var respuesta = await window.Fipca.pedir(ruta, {
        metodo: "POST",
        cuerpo: { password_confirmacion: passwordConfirmacion },
      });
      mostrarAviso("Solicitud recibida. El respaldo comenzará en breve.", "info");
      seguimiento(respuesta.trabajo.id, "manual");
    } catch (error) {
      terminarTrabajo();
      await window.Fipca.aviso(null, error.message, "error");
    }
  });

  botonRestaurar.addEventListener("click", async function () {
    if (trabajoActivo) return;
    var confirmacion = await window.Swal.fire({
      icon: "warning",
      title: "¿Restaurar el último respaldo?",
      text:
        "Se reemplazarán las bases de datos y los catálogos actuales con el último respaldo. " +
        "Antes se creará una copia del estado actual. ¿Desea continuar?",
      showCancelButton: true,
      confirmButtonText: "Continuar",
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

    var passwordConfirmacion = await window.Fipca.confirmarPassword({
      titulo: "Confirmar restauración",
      texto:
        "Ingrese su contraseña actual para autorizar el reemplazo de las bases de datos y los catálogos.",
      boton: "Restaurar",
    });
    if (!passwordConfirmacion) return;

    ocultarAviso();
    iniciarTrabajo("restauracion");
    try {
      var respuesta = await window.Fipca.pedir(ruta + "/restaurar", {
        metodo: "POST",
        cuerpo: { password_confirmacion: passwordConfirmacion },
      });
      mostrarAviso(
        "Restauración solicitada. El sistema guardará una copia antes de reemplazar los datos.",
        "info"
      );
      seguimiento(respuesta.trabajo.id, "restauracion");
    } catch (error) {
      terminarTrabajo();
      await window.Fipca.aviso(null, error.message, "error");
    }
  });

  cargarEstado();
})();
