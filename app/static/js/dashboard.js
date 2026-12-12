/* Indicadores del catálogo y gráficos del inventario externo. */
(function () {
  "use strict";

  var raiz = document.getElementById("dashboard");
  if (!raiz) return;

  var numero = new Intl.NumberFormat("es-VE");
  var grafica = document.getElementById("dashboard-grafica");
  var graficaActividad = null;
  var graficaExistenciasCategoria = null;
  var graficaContenedor = document.getElementById("dashboard-grafica-contenedor");
  var graficaEstado = document.getElementById("dashboard-grafica-estado");
  var graficaVacia = document.getElementById("dashboard-grafica-vacia");
  var aviso = document.getElementById("dashboard-aviso");
  var inventarioEstado = document.getElementById("dashboard-db-estado");
  var inventarioAviso = document.getElementById("dashboard-db-aviso");
  var inventarioMetricas = document.getElementById("dashboard-db-metricas");
  var inventarioMetadatos = document.getElementById("dashboard-db-metadatos");
  var inventarioGraficas = document.getElementById("dashboard-db-graficas");
  var numeroExistencias = new Intl.NumberFormat("es-VE", {
    maximumFractionDigits: 2,
  });
  var formatoGrafico = new Intl.NumberFormat("es-VE");
  var porcentaje = new Intl.NumberFormat("es-VE", {
    style: "percent",
    maximumFractionDigits: 1,
  });

  function prepararNavegacionParaAyuda(evento) {
    var origen = evento.target instanceof Element ? evento.target : null;
    if (!origen || !origen.closest('[data-tour-start="dashboard"]')) return;

    var botonMenu = document.getElementById("fipca-menu-toggle");
    if (
      botonMenu &&
      window.getComputedStyle(botonMenu).display !== "none" &&
      botonMenu.getAttribute("aria-expanded") !== "true"
    ) {
      botonMenu.click();
    }
  }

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
    var tablaAnterior = graficaContenedor.querySelector(".fipca-grafica-datos");
    if (tablaAnterior) tablaAnterior.remove();
    if (graficaActividad) {
      window.FipcaGraficas.destruir(graficaActividad);
      graficaActividad = null;
    }
    graficaEstado.hidden = true;
    graficaVacia.hidden = true;
    graficaContenedor.hidden = true;

    if (!Array.isArray(cargas) || cargas.length === 0) {
      graficaVacia.hidden = false;
      return;
    }

    var valores = cargas.map(function (carga) {
      return Number(carga.total) || 0;
    });
    if (Math.max.apply(null, valores) === 0) {
      graficaVacia.hidden = false;
      return;
    }

    var etiquetas = cargas.map(function (carga) {
      return mostrarFecha(carga.fecha, false);
    });
    graficaContenedor.hidden = false;
    grafica.setAttribute(
      "aria-label",
      "Catálogos procesados por día durante los últimos 30 días"
    );
    graficaActividad = window.FipcaGraficas.crear(grafica, {
      type: "bar",
      data: {
        labels: etiquetas,
        datasets: [
          {
            label: "Catálogos procesados",
            data: valores,
            backgroundColor: window.FipcaGraficas.color(0),
            borderRadius: 3,
            maxBarThickness: 24,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: "index", intersect: false },
        plugins: {
          legend: { display: false },
          tooltip: {
            callbacks: {
              label: function (contexto) {
                return (
                  formatoGrafico.format(Number(contexto.raw) || 0) +
                  " catálogos"
                );
              },
            },
          },
        },
        scales: {
          x: {
            grid: { display: false },
            ticks: {
              autoSkip: true,
              maxTicksLimit: 7,
              maxRotation: 0,
            },
          },
          y: {
            beginAtZero: true,
            ticks: {
              precision: 0,
              callback: function (valor) {
                return numero.format(valor);
              },
            },
          },
        },
      },
    });
    window.FipcaGraficas.agregarTabla(
      graficaContenedor,
      "Catálogos procesados por día",
      ["Día", "Catálogos"],
      cargas.map(function (carga, indice) {
        return [etiquetas[indice], numero.format(valores[indice])];
      })
    );
    graficaContenedor.hidden = false;
  }

  function dibujarGrafico(
    grafica,
    leyenda,
    vacio,
    datos,
    total,
    unidad,
    titulo
  ) {
    var figura = grafica.closest("figure");
    var centro = grafica.querySelector(".dashboard__pastel-centro");
    var tablaAnterior = figura.querySelector(".fipca-grafica-datos");
    if (tablaAnterior) tablaAnterior.remove();
    grafica.replaceChildren();
    leyenda.replaceChildren();

    if (!Array.isArray(datos) || datos.length === 0 || total <= 0) {
      grafica.parentElement.hidden = true;
      vacio.hidden = false;
      return;
    }

    vacio.hidden = true;
    grafica.parentElement.hidden = false;
    var etiquetas = datos.map(function (dato) {
      return dato.codigo ? dato.nombre + " (" + dato.codigo + ")" : dato.nombre;
    });
    var valores = datos.map(function (dato) {
      return Number(dato.valor);
    });
    var colores = datos.map(function (_dato, indice) {
      return window.FipcaGraficas.color(indice);
    });
    var canvas = document.createElement("canvas");
    canvas.setAttribute("role", "img");
    canvas.setAttribute("aria-label", titulo);
    canvas.textContent = "Consulte los datos tabulados bajo el gráfico.";
    grafica.appendChild(canvas);
    if (centro) grafica.appendChild(centro);

    var esDona = grafica.classList.contains("dashboard__pastel--dona");
    var graficoChart = window.FipcaGraficas.crear(canvas, {
      type: esDona ? "doughnut" : "pie",
      data: {
        labels: etiquetas,
        datasets: [
          {
            data: valores,
            backgroundColor: colores,
            hoverOffset: 8,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        cutout: esDona ? "62%" : 0,
        plugins: {
          legend: { display: false },
          tooltip: {
            callbacks: {
              label: function (contexto) {
                var valor = Number(contexto.raw) || 0;
                return (
                  contexto.label +
                  ": " +
                  (unidad === "productos"
                    ? numero.format(valor)
                    : numeroExistencias.format(valor)) +
                  " " +
                  unidad +
                  " (" +
                  porcentaje.format(total ? valor / total : 0) +
                  ")"
                );
              },
            },
          },
        },
      },
    });

    datos.forEach(function (dato, indice) {
      var elemento = document.createElement("li");
      elemento.className = "dashboard__leyenda-elemento";
      var boton = document.createElement("button");
      boton.className = "dashboard__leyenda-control";
      boton.type = "button";
      boton.disabled = valores[indice] <= 0;
      boton.setAttribute("aria-pressed", String(valores[indice] > 0));
      boton.setAttribute(
        "aria-label",
        "Mostrar u ocultar " + etiquetas[indice] + " en el gráfico"
      );

      var muestra = document.createElement("span");
      muestra.className = "dashboard__leyenda-muestra";
      muestra.style.setProperty("--dashboard-color", colores[indice]);
      muestra.setAttribute("aria-hidden", "true");
      var textos = document.createElement("span");
      textos.className = "dashboard__leyenda-textos";
      var nombre = document.createElement("strong");
      nombre.textContent = etiquetas[indice];
      var valorTexto = document.createElement("span");
      var cantidad =
        unidad === "productos"
          ? numero.format(valores[indice])
          : numeroExistencias.format(valores[indice]);
      valorTexto.textContent =
        cantidad + " " + unidad + " · " + porcentaje.format(valores[indice] / total);
      textos.append(nombre, valorTexto);
      boton.append(muestra, textos);
      boton.addEventListener("click", function () {
        var visible = boton.getAttribute("aria-pressed") === "true";
        graficoChart.toggleDataVisibility(indice);
        graficoChart.update();
        boton.setAttribute("aria-pressed", String(!visible));
      });
      elemento.appendChild(boton);
      leyenda.appendChild(elemento);
    });

    window.FipcaGraficas.agregarTabla(
      figura,
      titulo,
      [unidad === "productos" ? "Producto" : "Referencia", unidad, "Participación"],
      datos.map(function (dato, indice) {
        return [
          etiquetas[indice],
          unidad === "productos"
            ? numero.format(valores[indice])
            : numeroExistencias.format(valores[indice]),
          porcentaje.format(total ? valores[indice] / total : 0),
        ];
      })
    );
  }

  function mostrarGraficasInventario(resumen) {
    var productos = resumen.productos_mayor_existencia.map(function (producto) {
      return {
        nombre: producto.nombre,
        codigo: producto.codigo,
        valor: Number(producto.unidades),
      };
    });
    dibujarGrafico(
      document.getElementById("dashboard-db-stock-pastel"),
      document.getElementById("dashboard-db-stock-leyenda"),
      document.getElementById("dashboard-db-stock-vacio"),
      productos,
      Number(resumen.unidades_positivas_registradas),
      "unidades",
      "Gráfico de existencias por producto"
    );

    mostrarExistenciasPorCategoria(resumen);
  }

  function mostrarExistenciasPorCategoria(resumen) {
    var canvas = document.getElementById("dashboard-db-categorias-grafica");
    var contenedor = document.getElementById(
      "dashboard-db-categorias-contenedor"
    );
    var vacio = document.getElementById("dashboard-db-categorias-vacio");
    var figura = canvas && canvas.closest("figure");
    if (!canvas || !contenedor || !vacio || !figura) {
      throw new Error(
        "La vista de categorías está desactualizada. Recargue la página."
      );
    }

    var tablaAnterior = figura.querySelector(".fipca-grafica-datos");
    if (tablaAnterior) tablaAnterior.remove();
    if (graficaExistenciasCategoria) {
      window.FipcaGraficas.destruir(graficaExistenciasCategoria);
      graficaExistenciasCategoria = null;
    }

    var categorias = resumen.existencias_por_categoria;
    if (!Array.isArray(categorias)) {
      throw new Error(
        "No se recibieron las existencias agrupadas por categoría."
      );
    }
    if (!categorias.length) {
      contenedor.hidden = true;
      vacio.hidden = false;
      return;
    }

    var datos = categorias.map(function (categoria) {
      var unidades = Number(categoria.unidades);
      var referencias = Number(categoria.referencias);
      if (
        !categoria.nombre ||
        !Number.isFinite(unidades) ||
        !Number.isInteger(referencias) ||
        referencias < 0
      ) {
        throw new Error(
          "El desglose de existencias por categoría contiene datos inválidos."
        );
      }
      return {
        nombre: categoria.nombre,
        unidades: unidades,
        referencias: referencias,
      };
    });

    var visibles = datos.slice(0, 7);
    if (datos.length > 7) {
      var otras = datos.slice(7).reduce(
        function (acumulado, categoria) {
          acumulado.unidades += categoria.unidades;
          acumulado.referencias += categoria.referencias;
          return acumulado;
        },
        { nombre: "Otras categorías", unidades: 0, referencias: 0 }
      );
      visibles.push(otras);
    }

    var etiquetas = visibles.map(function (categoria) {
      return categoria.nombre;
    });
    var valores = visibles.map(function (categoria) {
      return categoria.unidades;
    });
    var colores = visibles.map(function (_categoria, indice) {
      return window.FipcaGraficas.color(indice);
    });
    contenedor.hidden = false;
    vacio.hidden = true;
    graficaExistenciasCategoria = window.FipcaGraficas.crear(canvas, {
      type: "bar",
      data: {
        labels: etiquetas,
        datasets: [
          {
            label: "Unidades registradas",
            data: valores,
            backgroundColor: colores,
            borderRadius: 3,
            maxBarThickness: 26,
          },
        ],
      },
      options: {
        indexAxis: "y",
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: "index", intersect: false },
        plugins: {
          legend: { display: false },
          tooltip: {
            callbacks: {
              label: function (contexto) {
                return (
                  numeroExistencias.format(Number(contexto.raw)) +
                  " unidades registradas"
                );
              },
              afterLabel: function (contexto) {
                return (
                  numero.format(visibles[contexto.dataIndex].referencias) +
                  " referencias con existencia"
                );
              },
            },
          },
        },
        scales: {
          x: {
            beginAtZero: true,
            ticks: {
              callback: function (valor) {
                return numeroExistencias.format(Number(valor));
              },
            },
          },
          y: {
            grid: { display: false },
            ticks: {
              callback: function (valor) {
                var etiqueta = this.getLabelForValue(valor);
                return etiqueta.length > 32
                  ? etiqueta.slice(0, 29) + "…"
                  : etiqueta;
              },
            },
          },
        },
      },
    });
    window.FipcaGraficas.agregarTabla(
      figura,
      "Existencias registradas por categoría",
      ["Categoría", "Unidades registradas", "Referencias con existencia"],
      visibles.map(function (categoria) {
        return [
          categoria.nombre,
          numeroExistencias.format(categoria.unidades),
          numero.format(categoria.referencias),
        ];
      })
    );
  }
  async function cargarInventarioDBISAM() {
    try {
      var resumen = await window.Fipca.pedir(
        "/api/v1/inventario/dashboard/dbisam"
      );
      document.getElementById(
        "dashboard-db-con-existencia-positiva"
      ).textContent = numero.format(resumen.productos_con_existencia_positiva);
      document.getElementById("dashboard-db-agotados").textContent =
        numero.format(resumen.productos_agotados);
      document.getElementById("dashboard-db-existencia-negativa").textContent =
        numero.format(resumen.productos_con_existencia_negativa);
      document.getElementById("dashboard-db-sin-fila").textContent =
        numero.format(resumen.productos_sin_fila_existencia);
      document.getElementById("dashboard-db-fuente").textContent =
        resumen.fuente;
      document.getElementById("dashboard-db-corte").textContent =
        resumen.corte;
      document.getElementById("dashboard-db-deposito").textContent =
        resumen.deposito || "No identificado";
      document.getElementById("dashboard-db-actualizacion").textContent =
        resumen.fecha_actualizacion
          ? mostrarFecha(resumen.fecha_actualizacion, true)
          : "No informada por PostgreSQL";
      if (resumen.estado_snapshot === "desactualizada") {
        inventarioEstado.textContent =
          "Advertencia: la sincronización reportó incidencias. Se muestran " +
          "los datos con fecha de carga " +
          mostrarFecha(resumen.fecha_actualizacion, true) +
          ".";
        inventarioEstado.hidden = false;
      } else {
        inventarioEstado.hidden = true;
      }
      inventarioMetricas.hidden = false;
      document.getElementById("dashboard-descarga-inventario").hidden = false;
      inventarioMetadatos.hidden = false;
      inventarioGraficas.hidden = false;
      mostrarGraficasInventario(resumen);
    } catch (error) {
      inventarioEstado.hidden = true;
      inventarioAviso.textContent =
        "No se pudo cargar el inventario externo ni sus gráficas. " +
        error.message;
      inventarioAviso.hidden = false;
    }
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
    } catch (error) {
      aviso.textContent =
        "No se pudieron cargar las estadísticas. " + error.message;
      aviso.hidden = false;
      graficaEstado.textContent = "No se pudo cargar la actividad de cargas.";
    }
  }

  document.addEventListener("click", prepararNavegacionParaAyuda, true);
  async function descargarReporteExcel(evento) {
    var origen = evento.target instanceof Element ? evento.target : null;
    var boton = origen
      ? origen.closest("button[data-descarga-seccion]")
      : null;
    if (!boton || !raiz.contains(boton)) return;
    var estado = boton.parentElement.querySelector("[data-descarga-estado]");
    if (!estado) return;

    var seccion = boton.dataset.descargaSeccion;
    var parametros = new URLSearchParams({ seccion: seccion });
    boton.disabled = true;
    boton.setAttribute("aria-busy", "true");
    estado.hidden = false;
    estado.textContent = "Preparando el archivo Excel…";
    try {
      await window.Fipca.descargarXlsx(
        "/api/v1/inventario/dashboard/xlsx?" + parametros.toString(),
        "reporte-dashboard-" + seccion + ".xlsx"
      );
      estado.textContent = "Descarga iniciada.";
    } catch (error) {
      estado.textContent = "No se pudo descargar. " + error.message;
    } finally {
      boton.disabled = false;
      boton.removeAttribute("aria-busy");
    }
  }

  raiz.addEventListener("click", descargarReporteExcel);
  cargar();
  cargarInventarioDBISAM();
})();
