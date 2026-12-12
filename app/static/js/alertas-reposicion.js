(function () {
  "use strict";

  var formulario = document.getElementById("form-alertas-reposicion");
  if (!formulario || !window.Fipca) return;

  var aviso = document.getElementById("aviso-alertas-reposicion");
  var periodo = document.getElementById("reposicion-periodo");
  var cobertura = document.getElementById("reposicion-cobertura");
  var frecuencia = document.getElementById("reposicion-frecuencia");
  var deposito = document.getElementById("reposicion-deposito");
  var habilitada = document.getElementById("reposicion-habilitada");
  var botonGuardar = document.getElementById("guardar-alertas-reposicion");

  function mostrarAviso(mensaje, tipo) {
    aviso.hidden = !mensaje;
    aviso.textContent = mensaje || "";
    if (tipo) aviso.dataset.tipo = tipo;
    else delete aviso.dataset.tipo;
  }

  function mostrarDepositos(depositos, codigoSeleccionado) {
    deposito.replaceChildren();
    var opcionInicial = document.createElement("option");
    opcionInicial.value = "";
    opcionInicial.textContent = "Seleccione un depósito";
    deposito.appendChild(opcionInicial);
    depositos.forEach(function (item) {
      var opcion = document.createElement("option");
      opcion.value = String(item.codigo);
      opcion.textContent = item.descripcion;
      deposito.appendChild(opcion);
    });
    if (
      codigoSeleccionado !== null &&
      !depositos.some(function (item) {
        return item.codigo === codigoSeleccionado;
      })
    ) {
      var opcionActual = document.createElement("option");
      opcionActual.value = String(codigoSeleccionado);
      opcionActual.textContent =
        "Depósito " + codigoSeleccionado + " (no disponible en la copia)";
      deposito.appendChild(opcionActual);
    }
    deposito.value =
      codigoSeleccionado === null ? "" : String(codigoSeleccionado);
  }

  async function cargarConfiguracion() {
    formulario.setAttribute("aria-busy", "true");
    botonGuardar.disabled = true;
    botonGuardar.textContent = "Cargando…";
    try {
      var datos = await window.Fipca.pedir(
        "/api/v1/alertas-reposicion/configuracion"
      );
      mostrarDepositos([], datos.deposito_codigo);
      try {
        var depositos = await window.Fipca.pedir(
          "/api/v1/alertas-reposicion/depositos"
        );
        mostrarDepositos(depositos, datos.deposito_codigo);
        mostrarAviso(
          depositos.length
            ? ""
            : "El espejo PostgreSQL no contiene depósitos disponibles.",
          depositos.length ? null : "error"
        );
      } catch (errorDepositos) {
        mostrarAviso(
          errorDepositos.message ||
            "No se pudieron consultar los depósitos del espejo PostgreSQL.",
          "error"
        );
      }
      periodo.value = datos.periodo_ventas;
      cobertura.value = String(datos.dias_cobertura);
      frecuencia.value = datos.frecuencia;
      habilitada.checked = datos.habilitada;
    } catch (error) {
      mostrarAviso(
        error.message || "No se pudo cargar la configuración de reposición.",
        "error"
      );
    } finally {
      formulario.setAttribute("aria-busy", "false");
      botonGuardar.disabled = false;
      botonGuardar.textContent = "Guardar configuración";
    }
  }

  formulario.addEventListener("submit", async function (evento) {
    evento.preventDefault();
    mostrarAviso("", null);
    botonGuardar.disabled = true;
    botonGuardar.textContent = "Guardando…";
    formulario.setAttribute("aria-busy", "true");
    try {
      await window.Fipca.pedir(
        "/api/v1/alertas-reposicion/configuracion",
        {
          metodo: "PUT",
          cuerpo: {
            periodo_ventas: periodo.value,
            dias_cobertura: Number(cobertura.value),
            frecuencia: frecuencia.value,
            deposito_codigo: deposito.value ? Number(deposito.value) : null,
            habilitada: habilitada.checked,
          },
        }
      );
      mostrarAviso("Configuración guardada.", "exito");
    } catch (error) {
      mostrarAviso(
        error.message || "No se pudo guardar la configuración.",
        "error"
      );
    } finally {
      botonGuardar.disabled = false;
      botonGuardar.textContent = "Guardar configuración";
      formulario.setAttribute("aria-busy", "false");
    }
  });

  cargarConfiguracion();
})();
