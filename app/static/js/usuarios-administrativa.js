(function () {
  "use strict";

  var panel = document.getElementById("panel-acceso-administrativo");
  if (!panel) return;

  var tablaElemento = document.getElementById("tabla-acceso-administrativo");
  var estado = document.getElementById("estado-acceso-administrativo");
  var tablaDatos;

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

  function columnas() {
    var renderTexto = window.jQuery.fn.dataTable.render.text();
    return [
      { data: "usuario", render: renderTexto },
      {
        data: null,
        render: function (_valor, tipo, cuenta) {
          var persona = cuenta.nombre + " " + cuenta.apellido;
          return tipo === "display" ? escapar(persona) : persona;
        },
      },
      {
        data: "activo",
        render: function (activo, tipo) {
          var texto = activo ? "Activa" : "Inactiva";
          if (tipo !== "display") return texto;
          return (
            '<span class="cuenta-estado ' +
            (activo ? "cuenta-estado--activo" : "cuenta-estado--inactivo") +
            '">' +
            texto +
            "</span>"
          );
        },
      },
      {
        data: "acceso",
        orderable: false,
        render: function (acceso, tipo, cuenta) {
          if (String(cuenta.usuario).toLowerCase() === "admin") {
            return tipo === "display"
              ? '<span class="cuenta-estado cuenta-estado--activo">Acceso reservado</span>'
              : "Acceso reservado";
          }
          var texto = acceso ? "Concedido" : "Sin acceso";
          if (tipo !== "display") return texto;
          var accion = acceso ? "Revocar" : "Conceder";
          return (
            '<label class="acceso-administrativo__control">' +
            '<input class="form-check-input" type="checkbox" ' +
            'data-acceso-administrativo aria-label="' +
            accion +
            " acceso Administrativo a " +
            escapar(cuenta.usuario) +
            '"' +
            (acceso ? " checked" : "") +
            ">" +
            "<span>" +
            texto +
            "</span></label>"
          );
        },
      },
    ];
  }

  function inicializarTabla() {
    tablaDatos = window.jQuery(tablaElemento).DataTable({
      processing: true,
      ajax: function (_datos, callback) {
        estado.textContent = "Cargando cuentas…";
        window.Fipca.pedir("/api/v1/auth/usuarios/acceso-administrativo")
          .then(function (cuentas) {
            callback({ data: cuentas });
            estado.textContent =
              cuentas.length === 1
                ? "1 cuenta registrada."
                : cuentas.length + " cuentas registradas.";
          })
          .catch(function (error) {
            callback({ data: [] });
            estado.textContent = "No se pudieron cargar los permisos.";
            window.Fipca.aviso(null, error.message, "error");
          });
      },
      columns: columnas(),
      autoWidth: false,
      deferRender: true,
      createdRow: function (fila) {
        var encabezados = tablaElemento.tHead && tablaElemento.tHead.rows[0];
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
        emptyTable: "No hay otras cuentas registradas.",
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
    });
  }

  function actualizarAcceso(evento) {
    var control = evento.target;
    if (
      !(control instanceof HTMLInputElement) ||
      !control.hasAttribute("data-acceso-administrativo")
    ) {
      return;
    }

    var fila = control.closest("tr");
    var filaDatos = fila && tablaDatos.row(fila);
    var cuenta = filaDatos && filaDatos.data();
    if (!cuenta) return;

    var solicitado = control.checked;
    control.disabled = true;
    estado.textContent = "Guardando el acceso de " + cuenta.usuario + "…";
    window.Fipca.pedir(
      "/api/v1/auth/usuarios/" +
        encodeURIComponent(cuenta.id) +
        "/acceso-administrativo",
      {
        metodo: "PUT",
        cuerpo: { acceso: solicitado },
      }
    )
      .then(function (respuesta) {
        cuenta.acceso = respuesta.acceso;
        filaDatos.data(cuenta).draw(false);
        estado.textContent = respuesta.acceso
          ? "Acceso concedido a " + cuenta.usuario + "."
          : "Acceso revocado a " + cuenta.usuario + ".";
      })
      .catch(async function (error) {
        control.checked = !solicitado;
        estado.textContent = "No se pudo guardar el permiso.";
        await window.Fipca.aviso(null, error.message, "error");
      })
      .finally(function () {
        if (control.isConnected) control.disabled = false;
      });
  }

  var pestanas = Array.prototype.slice.call(
    document.querySelectorAll("[data-usuarios-tab]")
  );

  function seleccionarPestana(pestana, enfocar) {
    var panelId = pestana.getAttribute("aria-controls");
    pestanas.forEach(function (elemento) {
      var seleccionada = elemento === pestana;
      elemento.setAttribute("aria-selected", String(seleccionada));
      elemento.tabIndex = seleccionada ? 0 : -1;
      elemento.classList.toggle("is-active", seleccionada);
    });
    pestanas.forEach(function (elemento) {
      var panelRelacionado = document.getElementById(
        elemento.getAttribute("aria-controls")
      );
      if (panelRelacionado) panelRelacionado.hidden = elemento !== pestana;
    });
    if (enfocar) pestana.focus();

    window.requestAnimationFrame(function () {
      var panelVisible = document.getElementById(panelId);
      var tablaVisible =
        panelVisible && panelVisible.querySelector("table.dataTable");
      if (
        tablaVisible &&
        window.jQuery.fn.DataTable.isDataTable(tablaVisible)
      ) {
        window.jQuery(tablaVisible).DataTable().columns.adjust().draw(false);
      }
    });
  }

  pestanas.forEach(function (pestana, indice) {
    pestana.addEventListener("click", function () {
      seleccionarPestana(pestana, false);
    });
    pestana.addEventListener("keydown", function (evento) {
      var siguiente;
      if (evento.key === "ArrowRight") {
        siguiente = (indice + 1) % pestanas.length;
      } else if (evento.key === "ArrowLeft") {
        siguiente = (indice - 1 + pestanas.length) % pestanas.length;
      } else if (evento.key === "Home") {
        siguiente = 0;
      } else if (evento.key === "End") {
        siguiente = pestanas.length - 1;
      } else {
        return;
      }
      evento.preventDefault();
      seleccionarPestana(pestanas[siguiente], true);
    });
  });

  if (tablaElemento) {
    inicializarTabla();
    panel.addEventListener("change", actualizarAcceso);
  }
})();
