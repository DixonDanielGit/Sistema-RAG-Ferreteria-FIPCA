/* Indicadores del catalogo y actividad reciente de las cargas. */
(function () {
  "use strict";

  var raiz = document.getElementById("dashboard");
  if (!raiz) return;

  var numero = new Intl.NumberFormat("es-VE");
  var grafica = document.getElementById("dashboard-grafica");
  var graficaContenedor = document.getElementById("dashboard-grafica-contenedor");
  var graficaEstado = document.getElementById("dashboard-grafica-estado");
  var graficaVacia = document.getElementById("dashboard-grafica-vacia");
  var tabla = document.getElementById("dashboard-recientes");
  var tablaContenedor = document.getElementById("dashboard-recientes-contenedor");
  var tablaEstado = document.getElementById("dashboard-recientes-estado");
  var tablaVacia = document.getElementById("dashboard-recientes-vacio");
  var aviso = document.getElementById("dashboard-aviso");

  function mostrarFecha(valor, incluirHora) {
    if (!valor) return "—";
    var valorTexto = String(valor);
    var fechaDia = /^(\d{4})-(\d{2})-(\d{2})$/.exec(valorTexto);
    var fecha = fechaDia
      ? new Date(
          Number(fechaDia[1]),
          Number(fechaDia[2]) - 1,
          Number(fechaDia[3])
        )
      : new Date(valorTexto);
    if (Number.isNaN(fecha.getTime())) return "—";
    var opciones = incluirHora
      ? {
          day: "2-digit",
          month: "2-digit",
          year: "numeric",
          hour: "2-digit",
          minute: "2-digit",
        }
      : { day: "2-digit", month: "short" };
    return new Intl.DateTimeFormat("es-VE", opciones).format(fecha);
  }

  function mostrarCargasPorDia(cargas) {
    grafica.replaceChildren();
    graficaEstado.hidden = true;
    graficaVacia.hidden = true;

    if (!Array.isArray(cargas) || cargas.length === 0) {
      graficaVacia.hidden = false;
      return;
    }

    var maximo = Math.max.apply(
      null,
      cargas.map(function (carga) {
        return Number(carga.total) || 0;
      })
    );
    if (maximo === 0) {
      graficaVacia.hidden = false;
      return;
    }

    cargas.forEach(function (carga, indice) {
      var total = Number(carga.total) || 0;
      var fecha = mostrarFecha(carga.fecha, false);
      var elemento = document.createElement("li");
      elemento.className = "dashboard__dia";

      var area = document.createElement("span");
      area.className = "dashboard__barra-area";
      var barra = document.createElement("span");
      barra.className = "dashboard__barra";
      barra.style.height =
        total === 0 ? "2px" : Math.max(6, (total / maximo) * 100) + "%";
      area.appendChild(barra);

      var etiqueta = document.createElement("span");
      etiqueta.className = "dashboard__fecha";
      etiqueta.textContent =
        indice % 5 === 0 || indice === cargas.length - 1 ? fecha : "";

      var accesible = document.createElement("span");
      accesible.className = "visually-hidden";
      accesible.textContent =
        fecha +
        ": " +
        numero.format(total) +
        (total === 1 ? " catálogo" : " catálogos");

      elemento.append(area, etiqueta, accesible);
      grafica.appendChild(elemento);
    });

    graficaContenedor.hidden = false;
  }

  function textoEstado(estado) {
    var etiquetas = {
      ok: "Correcto",
      parcial: "Parcial",
      error: "Con errores",
      rechazado: "Rechazado",
      procesando: "Procesando",
    };
    return etiquetas[estado] || "Sin estado";
  }

  function agregarCelda(fila, texto, etiqueta) {
    var celda = document.createElement("td");
    celda.dataset.label = etiqueta;
    celda.textContent =
      texto === null || texto === undefined || texto === ""
        ? "—"
        : String(texto);
    fila.appendChild(celda);
    return celda;
  }

  function mostrarCargasRecientes(cargas) {
    tabla.replaceChildren();
    tablaEstado.hidden = true;
    tablaVacia.hidden = true;

    if (!Array.isArray(cargas) || cargas.length === 0) {
      tablaVacia.hidden = false;
      return;
    }

    cargas.forEach(function (carga) {
      var fila = document.createElement("tr");
      agregarCelda(fila, carga.nombre, "Archivo");
      agregarCelda(fila, carga.proveedor, "Proveedor");
      agregarCelda(fila, mostrarFecha(carga.fecha_de_subida, true), "Fecha");

      var estado = agregarCelda(fila, textoEstado(carga.estado), "Estado");
      estado.classList.add("dashboard__estado-celda");
      estado.dataset.estado = carga.estado || "";

      agregarCelda(
        fila,
        numero.format(Number(carga.filas_ok) || 0),
        "Filas OK"
      );
      agregarCelda(
        fila,
        numero.format(Number(carga.filas_error) || 0),
        "Filas con error"
      );
      tabla.appendChild(fila);
    });

    tablaContenedor.hidden = false;
  }

  async function cargar() {
    try {
      var resumen = await window.Fipca.pedir(
        "/api/v1/inventario/dashboard/resumen"
      );
      document.getElementById("dashboard-productos").textContent =
        numero.format(resumen.total_productos_activos);
      document.getElementById("dashboard-proveedores").textContent =
        numero.format(resumen.total_proveedores);
      document.getElementById("dashboard-catalogos").textContent =
        numero.format(resumen.total_catalogos);
      mostrarCargasPorDia(resumen.cargas_por_dia);
      mostrarCargasRecientes(resumen.cargas_recientes);
    } catch (error) {
      aviso.textContent =
        "No se pudieron cargar las estadísticas. " + error.message;
      aviso.hidden = false;
      graficaEstado.textContent = "No se pudo cargar la actividad de cargas.";
      tablaEstado.textContent = "No se pudieron cargar los catálogos recientes.";
    }
  }

  cargar();
})();
