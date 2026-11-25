/* Visor central del historial de busquedas.
   La tabla es de solo lectura y se pagina en el servidor: cada cambio de
   pagina o de filtro pide solo la ventana visible. Todo el texto del servidor
   se pinta con el renderizador de texto de DataTables, nunca como HTML. */
(function () {
  "use strict";

  var formulario = document.getElementById("form-filtros-historial-global");
  var tablaElemento = document.getElementById("tabla-historial-global");
  if (!formulario || !tablaElemento) return;

  var aviso = document.getElementById("aviso-historial-global");
  var rol = document.getElementById("filtro-historial-rol");
  var limite = document.getElementById("filtro-historial-limite");
  var columnasOrden = ["fecha", "usuario", "rol", "consulta"];
  var botonLimpiar = document.getElementById("limpiar-filtros-historial");
  var tabla = null;
  var rolesCargados = false;

  function dosDigitos(valor) {
    return valor < 10 ? "0" + valor : String(valor);
  }

  function texto(valor) {
    return valor === null || valor === undefined || valor === "" ? "—" : String(valor);
  }

  function fechaHora(valor) {
    if (!valor) return "—";
    var fecha = new Date(valor);
    if (isNaN(fecha.getTime())) return String(valor);
    return (
      dosDigitos(fecha.getDate()) +
      "/" +
      dosDigitos(fecha.getMonth() + 1) +
      "/" +
      fecha.getFullYear() +
      " " +
      dosDigitos(fecha.getHours()) +
      ":" +
      dosDigitos(fecha.getMinutes()) +
      ":" +
      dosDigitos(fecha.getSeconds())
    );
  }

  function limiteDePagina() {
    return Number(limite && limite.value) || 10;
  }

  function parametros(datos) {
    var params = new URLSearchParams();
    var campos = new FormData(formulario);
    campos.forEach(function (valor, clave) {
      var limpio = String(valor || "").trim();
      if (limpio && clave !== "limite") params.set(clave, limpio);
    });

    var busqueda = datos.search && datos.search.value.trim();
    if (busqueda) params.set("buscar", busqueda);

    var orden = datos.order && datos.order[0];
    var columnaOrden = -1;
    var direccionOrden = "";
    if (Array.isArray(orden)) {
      columnaOrden = Number(orden[0]);
      direccionOrden = orden[1];
    } else if (orden) {
      columnaOrden = Number(orden.column);
      direccionOrden = orden.dir;
    }

    if ((!Number.isInteger(columnaOrden) || !columnasOrden[columnaOrden]) && tabla) {
      var ordenActual = tabla.order()[0];
      if (ordenActual) {
        columnaOrden = Number(ordenActual[0]);
        direccionOrden = ordenActual[1];
      }
    }
    if (Number.isInteger(columnaOrden) && columnasOrden[columnaOrden]) {
      params.set("ordenar_por", columnasOrden[columnaOrden]);
      params.set("direccion", direccionOrden === "asc" ? "asc" : "desc");
    }

    var tamano = Number(datos.length) || limiteDePagina();
    var pagina = Math.floor((Number(datos.start) || 0) / tamano) + 1;
    params.set("pagina", String(pagina));
    params.set("limite", String(Math.max(1, Math.min(tamano, 100))));
    return params;
  }

  function cargarRoles(roles) {
    if (!rol || rolesCargados) return;
    (roles || []).forEach(function (nombre) {
      var opcion = document.createElement("option");
      opcion.value = nombre;
      opcion.textContent = nombre;
      rol.appendChild(opcion);
    });
    rolesCargados = true;
  }

  function columnas() {
    var renderTexto = window.jQuery.fn.dataTable.render.text();
    return [
      {
        data: "consultada_en",
        render: function (valor, tipo) {
          return tipo === "display" ? fechaHora(valor) : valor;
        },
      },
      { data: "usuario", render: renderTexto },
      { data: "rol", render: renderTexto },
      { data: "consulta", render: renderTexto },
    ];
  }

  function inicializarTabla() {
    if (!window.jQuery || !window.jQuery.fn.DataTable) return null;
    return window.jQuery(tablaElemento).DataTable({
      serverSide: true,
      processing: true,
      searching: true,
      ordering: true,
      autoWidth: false,
      deferRender: true,
      pageLength: limiteDePagina(),
      lengthMenu: [10, 25, 50, 100],
      order: [[0, "desc"]],
      initComplete: function () {
        var entradaBusqueda = this.api()
          .table()
          .container()
          .querySelector('input[type="search"]');
        if (entradaBusqueda) entradaBusqueda.maxLength = 200;
      },
      ajax: function (datos, callback) {
        window.Fipca.pedir(
          "/api/v1/historial-busquedas?" + parametros(datos).toString()
        )
          .then(function (respuesta) {
            cargarRoles(respuesta.roles);
            callback({
              draw: datos.draw,
              recordsTotal: respuesta.total,
              recordsFiltered: respuesta.total,
              data: respuesta.eventos || [],
            });
          })
          .catch(function (error) {
            window.Fipca.aviso(aviso, error.message, "error");
            callback({
              draw: datos.draw,
              recordsTotal: 0,
              recordsFiltered: 0,
              data: [],
            });
          });
      },
      columns: columnas(),
      createdRow: function (fila) {
        var encabezados = tablaElemento.tHead && tablaElemento.tHead.rows[0];
        if (!encabezados) return;
        Array.prototype.forEach.call(fila.cells, function (celda, indice) {
          var encabezado = encabezados.cells[indice];
          var etiqueta = encabezado ? encabezado.textContent.trim() : "";
          if (etiqueta) celda.setAttribute("data-label", etiqueta);
        });
      },
      language: {
        emptyTable: "No hay búsquedas para los filtros seleccionados.",
        info: "Mostrando _START_–_END_ de _TOTAL_ búsquedas",
        infoEmpty: "No hay búsquedas para mostrar",
        infoFiltered: "(filtradas de _MAX_ búsquedas)",
        lengthMenu: "Mostrar _MENU_",
        loadingRecords: "Cargando búsquedas…",
        processing: "Procesando…",
        search: "Buscar:",
        zeroRecords: "No hay búsquedas que coincidan con los filtros.",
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

  function recargarDesdeFiltros() {
    if (!tabla) return;
    var tamano = limiteDePagina();
    if (tabla.page.len() !== tamano) {
      tabla.page.len(tamano);
      tabla.page(0);
      tabla.draw(false);
      return;
    }
    tabla.ajax.reload(null, true);
  }

  formulario.addEventListener("submit", function (evento) {
    evento.preventDefault();
    recargarDesdeFiltros();
  });

  if (botonLimpiar) {
    botonLimpiar.addEventListener("click", function () {
      formulario.reset();
      if (tabla) {
        tabla.search("");
        tabla.page.len(limiteDePagina());
        tabla.page(0);
        tabla.draw(false);
      }
    });
  }

  tabla = inicializarTabla();
  if (tabla) {
    tabla.on("length.dt", function (_evento, _configuracion, tamano) {
      if (limite) limite.value = String(tamano);
    });
  }
})();
