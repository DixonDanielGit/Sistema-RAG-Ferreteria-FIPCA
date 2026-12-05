(function () {
  "use strict";

  var panel = document.getElementById("panel-acceso-administrativo");
  if (!panel) return;

  var filas = document.getElementById("filas-acceso-administrativo");
  var estado = document.getElementById("estado-acceso-administrativo");

  function celda(texto, etiqueta) {
    var td = document.createElement("td");
    td.textContent = texto;
    if (etiqueta) td.setAttribute("data-label", etiqueta);
    return td;
  }

  function filaVacia(mensaje) {
    var tr = document.createElement("tr");
    var td = celda(mensaje);
    td.className = "cuenta-tabla__estado";
    td.colSpan = 4;
    tr.appendChild(td);
    filas.replaceChildren(tr);
  }

  function filaUsuario(cuenta) {
    var tr = document.createElement("tr");
    tr.appendChild(celda(cuenta.usuario, "Usuario"));
    tr.appendChild(
      celda(cuenta.nombre + " " + cuenta.apellido, "Persona")
    );
    tr.appendChild(
      celda(cuenta.activo ? "Activa" : "Inactiva", "Estado")
    );

    var tdAcceso = document.createElement("td");
    tdAcceso.setAttribute("data-label", "Acceso Administrativo");
    if (cuenta.usuario.toLowerCase() === "admin") {
      var reservado = document.createElement("span");
      reservado.className = "cuenta-estado cuenta-estado--activo";
      reservado.textContent = "Acceso reservado";
      tdAcceso.appendChild(reservado);
    } else {
      var etiqueta = document.createElement("label");
      etiqueta.className = "acceso-administrativo__control";
      var control = document.createElement("input");
      control.className = "form-check-input";
      control.type = "checkbox";
      control.checked = cuenta.acceso;
      control.setAttribute(
        "aria-label",
        (cuenta.acceso ? "Revocar" : "Conceder") +
          " acceso Administrativo a " +
          cuenta.usuario
      );
      var texto = document.createElement("span");
      texto.textContent = cuenta.acceso ? "Concedido" : "Sin acceso";
      control.addEventListener("change", async function () {
        var solicitado = control.checked;
        control.disabled = true;
        estado.textContent = "Guardando el acceso de " + cuenta.usuario + "…";
        try {
          var respuesta = await window.Fipca.pedir(
            "/api/v1/auth/usuarios/" +
              encodeURIComponent(cuenta.id) +
              "/acceso-administrativo",
            {
              metodo: "PUT",
              cuerpo: { acceso: solicitado },
            }
          );
          control.checked = respuesta.acceso;
          texto.textContent = respuesta.acceso ? "Concedido" : "Sin acceso";
          control.setAttribute(
            "aria-label",
            (respuesta.acceso ? "Revocar" : "Conceder") +
              " acceso Administrativo a " +
              cuenta.usuario
          );
          estado.textContent = respuesta.acceso
            ? "Acceso concedido a " + cuenta.usuario + "."
            : "Acceso revocado a " + cuenta.usuario + ".";
        } catch (error) {
          control.checked = !solicitado;
          texto.textContent = control.checked ? "Concedido" : "Sin acceso";
          estado.textContent = "No se pudo guardar el permiso.";
          await window.Fipca.aviso(null, error.message, "error");
        } finally {
          control.disabled = false;
        }
      });
      etiqueta.append(control, texto);
      tdAcceso.appendChild(etiqueta);
    }
    tr.appendChild(tdAcceso);
    return tr;
  }

  async function cargarAccesos() {
    estado.textContent = "Cargando cuentas…";
    try {
      var cuentas = await window.Fipca.pedir(
        "/api/v1/auth/usuarios/acceso-administrativo"
      );
      filas.replaceChildren();
      if (!cuentas.length) {
        filaVacia("No hay otras cuentas registradas.");
      } else {
        cuentas.forEach(function (cuenta) {
          filas.appendChild(filaUsuario(cuenta));
        });
      }
      estado.textContent =
        cuentas.length === 1
          ? "1 cuenta registrada."
          : cuentas.length + " cuentas registradas.";
    } catch (error) {
      filaVacia("No se pudieron cargar las cuentas.");
      estado.textContent = "No se pudieron cargar los permisos.";
      await window.Fipca.aviso(null, error.message, "error");
    }
  }

  cargarAccesos();
})();
