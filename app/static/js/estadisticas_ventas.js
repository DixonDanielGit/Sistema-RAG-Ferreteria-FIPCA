/* Filtros, resumen y gráficos del módulo de estadísticas de ventas. */
import { inicializarValidacionFormulario } from "/static/js/expresionesRegulares.js";

(function () {
  "use strict";

  var raiz = document.getElementById("estadisticas-ventas");
  if (!raiz) return;

  var formulario = document.getElementById("ventas-filtros");
  var periodo = document.getElementById("ventas-periodo");
  var desde = document.getElementById("ventas-desde");
  var hasta = document.getElementById("ventas-hasta");
  var aplicar = document.getElementById("ventas-aplicar");
  var botonesDescargaExcel = Array.prototype.slice.call(
    raiz.querySelectorAll("[data-descarga-seccion]")
  );
  var estado = document.getElementById("ventas-estado");
  var vacio = document.getElementById("ventas-vacio");
  var detallesPreferencia = document.getElementById("ventas-preferencia");
  var formularioPreferencia = document.getElementById(
    "ventas-preferencia-form"
  );
  var periodoPreferencia = document.getElementById(
    "ventas-preferencia-periodo"
  );
  var rangoPreferencia = document.getElementById("ventas-preferencia-rango");
  var desdePreferencia = document.getElementById(
    "ventas-preferencia-desde"
  );
  var hastaPreferencia = document.getElementById(
    "ventas-preferencia-hasta"
  );
  var errorPreferencia = document.getElementById(
    "ventas-preferencia-error"
  );
  var botonGuardarPreferencia = document.getElementById(
    "ventas-preferencia-guardar"
  );
  var botonCancelarPreferencia = document.getElementById(
    "ventas-preferencia-cancelar"
  );
  var validador = inicializarValidacionFormulario(formulario);
  var validadorPreferencia =
    inicializarValidacionFormulario(formularioPreferencia);
  var preferenciaActual = null;
  var descargandoExcel = false;
  var contenedorGrafica = document.getElementById(
    "ventas-grafica-contenedor"
  );
  var lienzo = document.getElementById("ventas-grafica");
  var aviso = document.getElementById("ventas-aviso");
  var grafica = null;
  var graficaMasVendidos = null;
  var graficaMenosVendidos = null;
  var cargandoEstadisticas = false;
  var numero = new Intl.NumberFormat("es-VE", {
    maximumFractionDigits: 2,
  });
  var porcentaje = new Intl.NumberFormat("es-VE", {
    style: "percent",
    maximumFractionDigits: 1,
  });
  var moneda = new Intl.NumberFormat("es-VE", {
    style: "currency",
    currency: "VES",
    maximumFractionDigits: 2,
  });
  var tasa = new Intl.NumberFormat("es-VE", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 4,
  });
  var dolares = new Intl.NumberFormat("es-VE", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 2,
  });

  function claveFecha(fecha) {
    return [
      fecha.getFullYear(),
      String(fecha.getMonth() + 1).padStart(2, "0"),
      String(fecha.getDate()).padStart(2, "0"),
    ].join("-");
  }

  function ajustarPeriodo(valor) {
    if (valor === "personalizado") return;
    var hoy = new Date();
    hoy.setHours(0, 0, 0, 0);
    var inicio = new Date(hoy);
    var fin = new Date(hoy);

    if (valor === "ayer") {
      inicio.setDate(inicio.getDate() - 1);
      fin = new Date(inicio);
    } else if (valor === "semana") {
      inicio.setDate(inicio.getDate() - ((inicio.getDay() + 6) % 7));
    } else if (valor === "mes") {
      inicio.setDate(1);
    } else if (valor === "anio") {
      inicio = new Date(hoy.getFullYear(), 0, 1);
    }

    desde.value = claveFecha(inicio);
    hasta.value = claveFecha(fin);
  }

  function aplicarPreferencia(preferencia) {
    preferenciaActual = preferencia;
    if (preferencia.periodo === "personalizado") {
      periodo.value = "personalizado";
      desde.value = preferencia.desde;
      hasta.value = preferencia.hasta;
      return;
    }

    periodo.value = "mes";
    ajustarPeriodo("mes");
  }

  function prepararEditorPreferencia() {
    if (!preferenciaActual) return;
    periodoPreferencia.value = preferenciaActual.periodo;
    desdePreferencia.value = preferenciaActual.desde || "";
    hastaPreferencia.value = preferenciaActual.hasta || "";
    actualizarRangoPreferencia();
  }

  function actualizarRangoPreferencia() {
    var personalizado = periodoPreferencia.value === "personalizado";
    rangoPreferencia.hidden = !personalizado;
    desdePreferencia.required = personalizado;
    hastaPreferencia.required = personalizado;
  }

  async function guardarPreferencia(evento) {
    evento.preventDefault();
    if (!validadorPreferencia.verificar()) return;

    var periodoGuardado = periodoPreferencia.value;
    errorPreferencia.hidden = true;
    botonGuardarPreferencia.disabled = true;
    try {
      var preferencia = await window.Fipca.pedir(
        "/api/v1/estadisticas-ventas/preferencia",
        {
          metodo: "PUT",
          cuerpo: {
            periodo: periodoGuardado,
            desde:
              periodoGuardado === "personalizado"
                ? desdePreferencia.value
                : null,
            hasta:
              periodoGuardado === "personalizado"
                ? hastaPreferencia.value
                : null,
          },
        }
      );
      aplicarPreferencia(preferencia);
      detallesPreferencia.open = false;
      await cargar();
    } catch (error) {
      errorPreferencia.textContent =
        "No se pudo guardar la preferencia. Revise la conexión e intente de nuevo. " +
        error.message;
      errorPreferencia.hidden = false;
    } finally {
      botonGuardarPreferencia.disabled = false;
    }
  }

  function fechaLocal(valor) {
    var partes = String(valor || "").split("-").map(Number);
    return new Date(partes[0], partes[1] - 1, partes[2]);
  }

  function etiquetaPeriodo(valor, agrupacion) {
    var fecha = fechaLocal(valor);
    if (Number.isNaN(fecha.getTime())) return valor;
    if (agrupacion === "mes") {
      return new Intl.DateTimeFormat("es-VE", {
        month: "short",
        year: "numeric",
      }).format(fecha);
    }
    var etiqueta = new Intl.DateTimeFormat("es-VE", {
      day: "2-digit",
      month: "short",
    }).format(fecha);
    return agrupacion === "semana" ? "Semana del " + etiqueta : etiqueta;
  }

  function limpiarGrafica() {
    var tablaAnterior = contenedorGrafica.querySelector(".fipca-grafica-datos");
    if (tablaAnterior) tablaAnterior.remove();
    if (grafica) {
      window.FipcaGraficas.destruir(grafica);
      grafica = null;
    }
    contenedorGrafica.hidden = true;
    vacio.hidden = true;
  }

  function limpiarRankings() {
    window.FipcaGraficas.destruir(graficaMasVendidos);
    window.FipcaGraficas.destruir(graficaMenosVendidos);
    graficaMasVendidos = null;
    graficaMenosVendidos = null;
  }

  function bloquearDescargas(bloquear) {
    botonesDescargaExcel.forEach(function (boton) {
      boton.disabled = bloquear;
    });
  }

  function mostrarRankingPastel(
    idGrafica,
    idLeyenda,
    idVacio,
    productos,
    titulo
  ) {
    var lienzoPastel = document.getElementById(idGrafica);
    var leyenda = document.getElementById(idLeyenda);
    var vacioPastel = document.getElementById(idVacio);
    if (!lienzoPastel || !leyenda || !vacioPastel) {
      throw new Error(
        "La vista de gráficos está desactualizada. Recargue la página."
      );
    }
    var contenedor = lienzoPastel.closest(".ventas__pastel-contenedor");
    if (!contenedor) {
      throw new Error(
        "No se encontró el contenedor de los gráficos. Recargue la página."
      );
    }
    var productosValidos = Array.isArray(productos)
      ? productos.filter(function (producto) {
          var unidades = Number(producto.unidades_netas);
          return Number.isFinite(unidades) && unidades > 0;
        })
      : [];

    leyenda.replaceChildren();
    if (!productosValidos.length) {
      contenedor.hidden = true;
      vacioPastel.hidden = false;
      return null;
    }

    var valores = productosValidos.map(function (producto) {
      return Number(producto.unidades_netas);
    });
    var total = valores.reduce(function (suma, valor) {
      return suma + valor;
    }, 0);
    var etiquetas = productosValidos.map(function (producto) {
      return producto.nombre + (producto.codigo ? " (" + producto.codigo + ")" : "");
    });
    var colores = productosValidos.map(function (_producto, indice) {
      return window.FipcaGraficas.color(indice);
    });

    vacioPastel.hidden = true;
    contenedor.hidden = false;
    lienzoPastel.setAttribute(
      "aria-label",
      titulo + ": " +
        productosValidos
          .map(function (producto, indice) {
            return (
              etiquetas[indice] +
              ", " +
              numero.format(valores[indice]) +
              " unidades, " +
              porcentaje.format(valores[indice] / total)
            );
          })
          .join("; ")
    );

    productosValidos.forEach(function (producto, indice) {
      var elemento = document.createElement("li");
      var muestra = document.createElement("span");
      muestra.className = "ventas__pastel-muestra";
      muestra.style.backgroundColor = colores[indice];
      muestra.setAttribute("aria-hidden", "true");

      var detalle = document.createElement("span");
      detalle.className = "ventas__pastel-producto";
      var nombre = document.createElement("span");
      nombre.textContent = etiquetas[indice];
      detalle.appendChild(nombre);

      var valor = document.createElement("span");
      valor.className = "ventas__pastel-dato";
      valor.textContent =
        numero.format(valores[indice]) +
        " unidades · " +
        porcentaje.format(valores[indice] / total);
      detalle.appendChild(valor);
      elemento.appendChild(muestra);
      elemento.appendChild(detalle);
      leyenda.appendChild(elemento);
    });

    return window.FipcaGraficas.crear(lienzoPastel, {
      type: "pie",
      data: {
        labels: etiquetas,
        datasets: [
          {
            data: valores,
            backgroundColor: colores,
            hoverOffset: 6,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
          tooltip: {
            callbacks: {
              label: function (contexto) {
                var valor = Number(contexto.raw) || 0;
                return (
                  contexto.label +
                  ": " +
                  numero.format(valor) +
                  " unidades (" +
                  porcentaje.format(total ? valor / total : 0) +
                  ")"
                );
              },
            },
          },
        },
      },
    });
  }

  function mostrarTendencia(datos) {
    limpiarGrafica();
    if (!datos.tendencia.length || datos.resumen.ventas_validas === 0) {
      vacio.hidden = false;
      return;
    }

    var etiquetas = datos.tendencia.map(function (punto) {
      return etiquetaPeriodo(punto.periodo, datos.agrupacion);
    });
    var montos = datos.tendencia.map(function (punto) {
      return Number(punto.total_neto) || 0;
    });
    var unidades = datos.tendencia.map(function (punto) {
      return Number(punto.unidades_netas) || 0;
    });

    grafica = window.FipcaGraficas.crear(lienzo, {
      type: "bar",
      data: {
        labels: etiquetas,
        datasets: [
          {
            type: "line",
            label: "Total neto (Bs.)",
            data: montos,
            yAxisID: "monto",
            borderColor: window.FipcaGraficas.color(0),
            backgroundColor: window.FipcaGraficas.color(0),
            tension: 0.25,
          },
          {
            type: "bar",
            label: "Unidades netas",
            data: unidades,
            yAxisID: "unidades",
            backgroundColor: window.FipcaGraficas.color(1),
            borderRadius: 3,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: "index", intersect: false },
        plugins: {
          tooltip: {
            callbacks: {
              label: function (contexto) {
                var valor = Number(contexto.raw) || 0;
                return contexto.dataset.yAxisID === "monto"
                  ? contexto.dataset.label + ": " + moneda.format(valor)
                  : contexto.dataset.label + ": " + numero.format(valor);
              },
            },
          },
        },
        scales: {
          monto: {
            type: "linear",
            position: "left",
            beginAtZero: true,
            ticks: {
              callback: function (valor) {
                return moneda.format(Number(valor) || 0);
              },
            },
          },
          unidades: {
            type: "linear",
            position: "right",
            beginAtZero: true,
            grid: { drawOnChartArea: false },
            ticks: {
              callback: function (valor) {
                return numero.format(Number(valor) || 0);
              },
            },
          },
        },
      },
    });

    window.FipcaGraficas.agregarTabla(
      contenedorGrafica,
      "Evolución de ventas",
      ["Período", "Total neto (Bs.)", "Unidades netas"],
      datos.tendencia.map(function (punto, indice) {
        return [
          etiquetas[indice],
          moneda.format(punto.total_neto),
          numero.format(punto.unidades_netas),
        ];
      })
    );
    contenedorGrafica.hidden = false;
  }

  function textoTasa(registro) {
    if (!registro || registro.valor === null || registro.valor === undefined) {
      return "Sin datos";
    }
    var valor = Number(registro.valor);
    return Number.isFinite(valor) ? tasa.format(valor) : "Sin datos";
  }

  function detalleTasa(registro) {
    if (!registro) return "Sin datos disponibles.";
    if (registro.valor === null || registro.valor === undefined) {
      return registro.motivo || "Sin datos disponibles.";
    }
    var partes = [registro.fuente || ""];
    if (registro.actualizada) {
      var fecha = new Date(registro.actualizada);
      if (!Number.isNaN(fecha.getTime())) {
        partes.push(
          "actualizada el " +
            new Intl.DateTimeFormat("es-VE", {
              dateStyle: "short",
              timeStyle: "short",
            }).format(fecha)
        );
      }
    }
    if (registro.motivo) partes.push(registro.motivo);
    return partes.filter(Boolean).join(" · ");
  }

  function textoUsd(valorMonto) {
    if (valorMonto === null || valorMonto === undefined) return "Sin datos";
    var valor = Number(valorMonto);
    return Number.isFinite(valor) ? dolares.format(valor) : "Sin datos";
  }

  function detalleUsd(concepto, nombreTasa, valorMonto, registroTasa) {
    if (valorMonto === null || valorMonto === undefined) {
      return (registroTasa && registroTasa.motivo) || "Sin datos disponibles.";
    }
    var valorTasa = registroTasa ? Number(registroTasa.valor) : NaN;
    if (!Number.isFinite(valorTasa)) return "Sin datos disponibles.";
    return (
      concepto +
      " ÷ " +
      nombreTasa +
      " (" +
      tasa.format(valorTasa) +
      " Bs/USD)"
    );
  }

  function mostrarTasas(datos) {
    var elementoBcv = document.getElementById("ventas-tasa-bcv");
    var elementoInterna = document.getElementById("ventas-tasa-interna");
    var totalBcv = document.getElementById("ventas-total-usd-bcv");
    var totalInterna = document.getElementById("ventas-total-usd-interna");
    var promedioUsd = document.getElementById("ventas-promedio-usd");
    var promedioBcv = document.getElementById("ventas-promedio-usd-bcv");
    var promedioInterna = document.getElementById(
      "ventas-promedio-usd-interna"
    );
    var nota = document.getElementById("ventas-tasas-nota");
    if (
      !elementoBcv ||
      !elementoInterna ||
      !totalBcv ||
      !totalInterna ||
      !promedioUsd ||
      !promedioBcv ||
      !promedioInterna ||
      !nota
    ) {
      return;
    }

    var tasas = datos.tasas || {};
    var resumen = datos.resumen || {};
    var conversionBcv = datos.conversion_bcv || {};
    var bcv = tasas.bcv || null;
    var interna = tasas.interna || null;
    var totalMontoBcv = resumen.total_neto_usd_bcv;
    var totalMontoInterna = resumen.total_neto_usd_interna;
    var promedioMontoBcv = resumen.promedio_neto_usd_bcv;
    var promedioMontoInterna = resumen.promedio_neto_usd_interna;
    var sinPuntoFinal = function (texto) {
      return texto.replace(/\.\s*$/, "");
    };

    elementoBcv.textContent = textoTasa(bcv);
    elementoBcv.title = detalleTasa(bcv);
    elementoInterna.textContent = textoTasa(interna);
    elementoInterna.title = detalleTasa(interna);
    totalBcv.textContent = textoUsd(totalMontoBcv);
    totalBcv.title =
      "Suma de los totales netos diarios en bolívares divididos entre " +
      "la tasa BCV aplicable a cada fecha.";
    totalInterna.textContent = textoUsd(totalMontoInterna);
    totalInterna.title = detalleUsd(
      "Total neto registrado",
      "la tasa interna",
      totalMontoInterna,
      interna
    );
    promedioBcv.textContent = "BCV: " + textoUsd(promedioMontoBcv);
    promedioInterna.textContent = "Interna: " + textoUsd(promedioMontoInterna);
    promedioUsd.title =
      "BCV: total convertido con tasas diarias ÷ ventas válidas · " +
      "Interna: " +
      detalleUsd(
        "Promedio neto por venta",
        "la tasa interna",
        promedioMontoInterna,
        interna
      );
    nota.textContent =
      "El total y el promedio en USD con BCV suman la conversión diaria: " +
      "total neto de cada fecha en bolívares ÷ tasa BCV aplicable a esa fecha. " +
      "La tasa BCV mostrada es referencia de la fecha final (" +
      sinPuntoFinal(detalleTasa(bcv)) +
      "). La tasa interna corresponde al valor vigente al consultar (" +
      sinPuntoFinal(detalleTasa(interna)) +
      ").";
    var fechasSinTasa = conversionBcv.fechas_sin_tasa || [];
    if (fechasSinTasa.length) {
      nota.textContent +=
        " Conversión BCV incompleta: faltan tasas para " +
        fechasSinTasa.length +
        " día(s); los importes BCV en USD se muestran como Sin datos.";
      nota.title = "Fechas sin tasa BCV: " + fechasSinTasa.join(", ");
    } else {
      nota.removeAttribute("title");
    }
  }

  function mostrar(datos) {
    var resumen = datos.resumen;
    limpiarRankings();
    document.getElementById("ventas-total-neto").textContent =
      moneda.format(resumen.total_neto);
    document.getElementById("ventas-cantidad").textContent =
      numero.format(resumen.ventas_validas);
    document.getElementById("ventas-unidades").textContent =
      numero.format(resumen.unidades_netas);
    document.getElementById("ventas-promedio").textContent =
      moneda.format(resumen.promedio_neto);
    document.getElementById("ventas-sin-ventas").textContent =
      numero.format(resumen.productos_sin_ventas);
    document.getElementById("ventas-periodo-descripcion").textContent =
      "Del " + etiquetaPeriodo(datos.desde, "dia") + " al " +
      etiquetaPeriodo(datos.hasta, "dia") + ".";
    document.getElementById("ventas-fuente").textContent = datos.fuente;
    mostrarTasas(datos);
    graficaMasVendidos = mostrarRankingPastel(
      "ventas-mas-grafica",
      "ventas-mas-leyenda",
      "ventas-mas-vacio",
      datos.mas_vendidos,
      "Cinco productos más vendidos"
    );
    graficaMenosVendidos = mostrarRankingPastel(
      "ventas-menos-grafica",
      "ventas-menos-leyenda",
      "ventas-menos-vacio",
      datos.menos_vendidos,
      "Cinco productos menos vendidos"
    );
    mostrarTendencia(datos);
  }

  function mensajeFrescura(sincronizacion) {
    if (!sincronizacion || !sincronizacion.fecha_actualizacion) return "";
    var fecha = new Date(sincronizacion.fecha_actualizacion);
    if (Number.isNaN(fecha.getTime())) return "";
    var fechaTexto = new Intl.DateTimeFormat("es-VE", {
      dateStyle: "short",
      timeStyle: "short",
    }).format(fecha);
    return sincronizacion.estado === "desactualizada"
      ? " La sincronización reportó incidencias; la última carga registrada " +
          "fue " + fechaTexto + "."
      : " Espejo sincronizado el " + fechaTexto + ".";
  }

  function prepararAyuda(evento) {
    var origen = evento.target instanceof Element ? evento.target : null;
    if (!origen || !origen.closest('[data-tour-start="estadisticas-ventas"]')) {
      return;
    }
    var botonMenu = document.getElementById("fipca-menu-toggle");
    if (
      botonMenu &&
      window.getComputedStyle(botonMenu).display !== "none" &&
      botonMenu.getAttribute("aria-expanded") !== "true"
    ) {
      botonMenu.click();
    }
  }

  function mostrarAlertaCarga() {
    if (!window.Swal || typeof window.Swal.fire !== "function") return false;
    window.Swal.fire({
      title: "Cargando estadísticas",
      text: "Espere mientras consultamos las ventas del período.",
      allowOutsideClick: false,
      allowEscapeKey: false,
      showConfirmButton: false,
      didOpen: function () {
        window.Swal.showLoading();
      },
    });
    return true;
  }

  async function cargar(evento) {
    if (evento) evento.preventDefault();
    if (
      cargandoEstadisticas ||
      descargandoExcel ||
      !validador.verificar()
    ) {
      return;
    }

    cargandoEstadisticas = true;
    var alertaCargaAbierta = false;
    try {
      aviso.hidden = true;
      limpiarGrafica();
      estado.textContent = "Consultando las ventas del período…";
      aplicar.disabled = true;
      bloquearDescargas(true);
      alertaCargaAbierta = mostrarAlertaCarga();
      var parametros = new URLSearchParams({
        desde: desde.value,
        hasta: hasta.value,
      });
      var datos = await window.Fipca.pedir(
        "/api/v1/estadisticas-ventas?" + parametros.toString()
      );
      mostrar(datos);
      estado.textContent =
        (datos.resumen.ventas_validas
          ? "Estadísticas actualizadas."
          : "No se encontraron ventas para las fechas seleccionadas.") +
        mensajeFrescura(datos.snapshot);
    } catch (error) {
      estado.textContent = "No se pudieron cargar las estadísticas.";
      aviso.textContent =
        "No se pudieron cargar las estadísticas de ventas. " + error.message;
      aviso.hidden = false;
    } finally {
      if (alertaCargaAbierta) window.Swal.close();
      aplicar.disabled = false;
      bloquearDescargas(false);
      cargandoEstadisticas = false;
    }
  }

  async function descargarReporteExcel(evento) {
    var origen = evento.target instanceof Element ? evento.target : null;
    var boton = origen
      ? origen.closest("button[data-descarga-seccion]")
      : null;
    if (!boton || !raiz.contains(boton)) return;
    if (
      cargandoEstadisticas ||
      descargandoExcel ||
      !validador.verificar()
    ) {
      return;
    }

    var estadoDescarga = boton.parentElement.querySelector(
      "[data-descarga-estado]"
    );
    if (!estadoDescarga) return;
    var seccion = boton.dataset.descargaSeccion;
    descargandoExcel = true;
    aplicar.disabled = true;
    bloquearDescargas(true);
    boton.setAttribute("aria-busy", "true");
    estadoDescarga.hidden = false;
    estadoDescarga.textContent = "Preparando el archivo Excel…";
    var parametros = new URLSearchParams({
      desde: desde.value,
      hasta: hasta.value,
      seccion: seccion,
    });
    try {
      await window.Fipca.descargarXlsx(
        "/api/v1/estadisticas-ventas/xlsx?" + parametros.toString(),
        "reporte-ventas-" +
          seccion +
          "_" +
          desde.value +
          "_" +
          hasta.value +
          ".xlsx"
      );
      estadoDescarga.textContent = "Descarga iniciada.";
    } catch (error) {
      estadoDescarga.textContent = "No se pudo descargar. " + error.message;
    } finally {
      aplicar.disabled = false;
      boton.removeAttribute("aria-busy");
      bloquearDescargas(false);
      descargandoExcel = false;
    }
  }

  periodo.addEventListener("change", function () {
    ajustarPeriodo(periodo.value);
  });
  formulario.addEventListener("submit", cargar);
  raiz.addEventListener("click", descargarReporteExcel);
  periodoPreferencia.addEventListener("change", actualizarRangoPreferencia);
  formularioPreferencia.addEventListener("submit", guardarPreferencia);
  detallesPreferencia.addEventListener("toggle", function () {
    if (detallesPreferencia.open) prepararEditorPreferencia();
  });
  botonCancelarPreferencia.addEventListener("click", function () {
    detallesPreferencia.open = false;
    detallesPreferencia.querySelector("summary").focus();
  });
  document.addEventListener("keydown", function (evento) {
    if (evento.key === "Escape" && detallesPreferencia.open) {
      detallesPreferencia.open = false;
      detallesPreferencia.querySelector("summary").focus();
    }
  });
  document.addEventListener("click", prepararAyuda, true);
  (async function iniciar() {
    detallesPreferencia.hidden = false;
    botonGuardarPreferencia.disabled = true;
    ajustarPeriodo(periodo.value);

    try {
      var preferencia = await window.Fipca.pedir(
        "/api/v1/estadisticas-ventas/preferencia"
      );
      aplicarPreferencia(preferencia);
      prepararEditorPreferencia();
      botonGuardarPreferencia.disabled = false;
    } catch (error) {
      errorPreferencia.textContent =
        "No se pudo cargar la preferencia guardada. Recargue la página cuando el servicio esté disponible. " +
        error.message;
      errorPreferencia.hidden = false;
    }

    await cargar();
  })();
})();
