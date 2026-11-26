(function () {
  "use strict";

  var instancias = new Set();
  var colores = [
    "#2563eb",
    "#2cb6c8",
    "#6b46c1",
    "#b45309",
    "#2f6b4f",
    "#d946ef",
    "#e11d48",
    "#0891b2",
    "#65a30d",
    "#ea580c",
  ];

  function colorCss(nombre, respaldo) {
    return (
      window
        .getComputedStyle(document.documentElement)
        .getPropertyValue(nombre)
        .trim() || respaldo
    );
  }

  function aplicarTema(grafico) {
    var texto = colorCss("--texto", "#172338");
    var textoSuave = colorCss("--texto-suave", "#4a5568");
    var borde = colorCss("--borde", "#d9e2ec");
    var superficie = colorCss("--superficie", "#ffffff");
    var opciones = grafico.options;

    opciones.color = texto;

    var complementos = opciones.plugins || {};
    var leyenda = complementos.legend;
    if (leyenda && leyenda.labels) leyenda.labels.color = texto;

    var tooltip = complementos.tooltip;
    if (tooltip && typeof tooltip === "object") {
      tooltip.backgroundColor = superficie;
      tooltip.titleColor = texto;
      tooltip.bodyColor = texto;
      tooltip.borderColor = borde;
      tooltip.borderWidth = 1;
    }

    var escalas = opciones.scales || {};
    Object.keys(escalas).forEach(function (nombre) {
      var escala = escalas[nombre];
      if (escala.ticks) escala.ticks.color = textoSuave;
      if (escala.grid) escala.grid.color = borde;
      if (escala.title) escala.title.color = texto;
    });

    if (grafico.config.type === "pie" || grafico.config.type === "doughnut") {
      grafico.data.datasets.forEach(function (dataset) {
        dataset.borderColor = superficie;
      });
    }

    grafico.update("none");
  }

  function crear(canvas, configuracion) {
    if (!window.Chart) {
      throw new Error("No se pudo cargar Chart.js.");
    }
    if (
      window.matchMedia &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches
    ) {
      configuracion.options = configuracion.options || {};
      configuracion.options.animation = false;
    }
    configuracion.options = configuracion.options || {};
    configuracion.options.font = Object.assign({}, configuracion.options.font, {
      family: window.getComputedStyle(document.body).fontFamily,
    });
    var grafico = new window.Chart(canvas, configuracion);
    instancias.add(grafico);
    aplicarTema(grafico);
    window.requestAnimationFrame(function () {
      if (grafico.canvas && grafico.canvas.isConnected) grafico.resize();
    });
    return grafico;
  }

  function destruir(grafico) {
    if (!grafico) return;
    grafico.destroy();
    instancias.delete(grafico);
  }

  function agregarTabla(figura, titulo, encabezados, filas) {
    var detalles = document.createElement("details");
    detalles.className = "fipca-grafica-datos";

    var resumen = document.createElement("summary");
    resumen.textContent = "Consultar los datos en una tabla";
    detalles.appendChild(resumen);

    var contenedor = document.createElement("div");
    contenedor.className = "fipca-grafica-tabla-contenedor";
    var tabla = document.createElement("table");
    tabla.className = "fipca-grafica-tabla";

    var tituloTabla = document.createElement("caption");
    tituloTabla.textContent = titulo;
    tabla.appendChild(tituloTabla);

    var encabezado = document.createElement("thead");
    var filaEncabezados = document.createElement("tr");
    encabezados.forEach(function (texto) {
      var celda = document.createElement("th");
      celda.scope = "col";
      celda.textContent = texto;
      filaEncabezados.appendChild(celda);
    });
    encabezado.appendChild(filaEncabezados);
    tabla.appendChild(encabezado);

    var cuerpo = document.createElement("tbody");
    filas.forEach(function (fila) {
      var elemento = document.createElement("tr");
      fila.forEach(function (texto, indice) {
        var celda = document.createElement(indice === 0 ? "th" : "td");
        if (indice === 0) celda.scope = "row";
        celda.textContent = String(texto);
        elemento.appendChild(celda);
      });
      cuerpo.appendChild(elemento);
    });
    tabla.appendChild(cuerpo);
    contenedor.appendChild(tabla);
    detalles.appendChild(contenedor);
    figura.appendChild(detalles);
    return detalles;
  }

  function actualizarInstancias() {
    instancias.forEach(function (grafico) {
      if (!grafico.canvas || !grafico.canvas.isConnected) {
        destruir(grafico);
        return;
      }
      aplicarTema(grafico);
    });
  }

  function limpiarInstanciasDesconectadas() {
    instancias.forEach(function (grafico) {
      if (!grafico.canvas || !grafico.canvas.isConnected) {
        destruir(grafico);
      }
    });
  }

  var observadorTema = new MutationObserver(actualizarInstancias);
  observadorTema.observe(document.documentElement, {
    attributes: true,
    attributeFilter: ["data-bs-theme"],
  });
  var observadorDom = new MutationObserver(limpiarInstanciasDesconectadas);
  observadorDom.observe(document.body, { childList: true, subtree: true });

  window.addEventListener("pagehide", function () {
    instancias.forEach(function (grafico) {
      grafico.destroy();
    });
    instancias.clear();
  });

  window.FipcaGraficas = {
    agregarTabla: agregarTabla,
    color: function (indice) {
      return colores[indice % colores.length];
    },
    crear: crear,
    colores: colores.slice(),
    colorCss: colorCss,
    destruir: destruir,
  };
})();
