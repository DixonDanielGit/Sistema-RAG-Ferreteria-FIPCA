/* Indicadores del catálogo y gráficos del inventario externo. */
(function () {
  "use strict";

  var raiz = document.getElementById("dashboard");
  if (!raiz) return;

  var numero = new Intl.NumberFormat("es-VE");
  var grafica = document.getElementById("dashboard-grafica");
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
  var porcentaje = new Intl.NumberFormat("es-VE", {
    style: "percent",
    maximumFractionDigits: 1,
  });
  var coloresGrafica = [
    "var(--fipca-azul-acento)",
    "var(--fipca-violeta)",
    "var(--fipca-cian)",
    "var(--fipca-azul)",
    "var(--fipca-violeta-claro)",
    "var(--fipca-azul-acento-claro)",
  ];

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

  function rutaSegmento(inicio, fin, radioInterior) {
    var radioExterior = 96;
    var centro = 100;
    var giro = fin - inicio;

    function punto(radio, angulo) {
      return {
        x: centro + radio * Math.cos(angulo),
        y: centro + radio * Math.sin(angulo),
      };
    }

    function coordenadas(puntoActual) {
      return puntoActual.x.toFixed(3) + " " + puntoActual.y.toFixed(3);
    }

    if (giro >= 2 * Math.PI - 0.000001) {
      var externoArriba = punto(radioExterior, inicio);
      var externoAbajo = punto(radioExterior, inicio + Math.PI);
      var rutaCompleta =
        "M " +
        coordenadas(externoArriba) +
        " A 96 96 0 1 1 " +
        coordenadas(externoAbajo) +
        " A 96 96 0 1 1 " +
        coordenadas(externoArriba) +
        " Z";

      if (radioInterior <= 0) return rutaCompleta;

      var internoArriba = punto(radioInterior, inicio);
      var internoAbajo = punto(radioInterior, inicio + Math.PI);
      return (
        rutaCompleta +
        " M " +
        coordenadas(internoArriba) +
        " A " +
        radioInterior +
        " " +
        radioInterior +
        " 0 1 0 " +
        coordenadas(internoAbajo) +
        " A " +
        radioInterior +
        " " +
        radioInterior +
        " 0 1 0 " +
        coordenadas(internoArriba) +
        " Z"
      );
    }

    var inicioExterior = punto(radioExterior, inicio);
    var finExterior = punto(radioExterior, fin);
    var arcoGrande = giro > Math.PI ? 1 : 0;
    if (radioInterior <= 0) {
      return (
        "M " +
        centro +
        " " +
        centro +
        " L " +
        coordenadas(inicioExterior) +
        " A 96 96 0 " +
        arcoGrande +
        " 1 " +
        coordenadas(finExterior) +
        " Z"
      );
    }

    var inicioInterior = punto(radioInterior, inicio);
    var finInterior = punto(radioInterior, fin);
    return (
      "M " +
      coordenadas(inicioExterior) +
      " A 96 96 0 " +
      arcoGrande +
      " 1 " +
      coordenadas(finExterior) +
      " L " +
      coordenadas(finInterior) +
      " A " +
      radioInterior +
      " " +
      radioInterior +
      " 0 " +
      arcoGrande +
      " 0 " +
      coordenadas(inicioInterior) +
      " Z"
    );
  }

  function dibujarGrafico(
    grafica,
    leyenda,
    detalle,
    vacio,
    datos,
    total,
    unidad,
    titulo
  ) {
    var centro = grafica.querySelector(".dashboard__pastel-centro");
    grafica.replaceChildren();
    leyenda.replaceChildren();
    if (centro) grafica.appendChild(centro);
    detalle.hidden = true;

    if (!Array.isArray(datos) || datos.length === 0 || total <= 0) {
      grafica.parentElement.hidden = true;
      vacio.hidden = false;
      return;
    }

    vacio.hidden = true;
    grafica.parentElement.hidden = false;
    detalle.hidden = false;
    detalle.textContent =
      "Pasa el cursor, enfoca o selecciona un segmento o su leyenda para resaltarlo.";

    var svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("class", "dashboard__pastel-svg");
    svg.setAttribute("viewBox", "0 0 200 200");
    svg.setAttribute("role", "group");
    svg.setAttribute("aria-label", titulo);
    grafica.insertBefore(svg, centro);

    var segmentosSvg = [];
    var controles = [];
    var cursor = -Math.PI / 2;
    var datosPositivos = datos.filter(function (dato) {
      return Number(dato.valor) > 0;
    });
    var radioInterior = grafica.classList.contains("dashboard__pastel--dona")
      ? 58
      : 0;
    var seleccionado = null;
    var enfocado = null;
    var bajoPuntero = null;

    function actualizarInteraccion() {
      var activo =
        seleccionado !== null
          ? seleccionado
          : enfocado !== null
            ? enfocado
            : bajoPuntero;

      segmentosSvg.forEach(function (segmento) {
        var esActivo = segmento.indice === activo;
        var esSeleccionado = segmento.indice === seleccionado;
        segmento.elemento.classList.toggle("is-active", esActivo);
        segmento.elemento.classList.toggle(
          "is-dimmed",
          activo !== null && !esActivo
        );
        segmento.elemento.setAttribute(
          "aria-pressed",
          String(esSeleccionado)
        );
      });

      controles.forEach(function (control) {
        var esActivo = control.indice === activo;
        var esSeleccionado = control.indice === seleccionado;
        control.elemento.classList.toggle("is-active", esActivo);
        control.elemento.setAttribute("aria-pressed", String(esSeleccionado));
      });

      var indiceDetalle =
        seleccionado !== null
          ? seleccionado
          : enfocado !== null
            ? enfocado
            : bajoPuntero;
      if (indiceDetalle === null) {
        detalle.textContent =
          "Pasa el cursor, enfoca o selecciona un segmento o su leyenda para resaltarlo.";
        return;
      }

      var dato = datos[indiceDetalle];
      var nombre = dato.codigo
        ? dato.nombre + " (" + dato.codigo + ")"
        : dato.nombre;
      var valor = Number(dato.valor);
      var cantidad =
        unidad === "productos"
          ? numero.format(valor)
          : numeroExistencias.format(valor);
      detalle.textContent =
        nombre +
        ": " +
        cantidad +
        " " +
        unidad +
        " (" +
        porcentaje.format(valor / total) +
        ").";
    }

    function enlazarInteraccion(elemento, indice, esSvg) {
      elemento.addEventListener("pointerenter", function () {
        bajoPuntero = indice;
        actualizarInteraccion();
      });
      elemento.addEventListener("pointerleave", function () {
        if (bajoPuntero === indice) bajoPuntero = null;
        actualizarInteraccion();
      });
      elemento.addEventListener("focus", function () {
        enfocado = indice;
        actualizarInteraccion();
      });
      elemento.addEventListener("blur", function () {
        if (enfocado === indice) enfocado = null;
        actualizarInteraccion();
      });
      elemento.addEventListener("click", function () {
        seleccionado = seleccionado === indice ? null : indice;
        actualizarInteraccion();
      });
      if (esSvg) {
        elemento.addEventListener("keydown", function (evento) {
          if (evento.key !== "Enter" && evento.key !== " ") return;
          evento.preventDefault();
          seleccionado = seleccionado === indice ? null : indice;
          actualizarInteraccion();
        });
      }
    }

    datos.forEach(function (dato, indice) {
      var valor = Number(dato.valor);
      var color = coloresGrafica[indice % coloresGrafica.length];

      var elemento = document.createElement("li");
      elemento.className = "dashboard__leyenda-elemento";
      var control = document.createElement("button");
      control.className = "dashboard__leyenda-control";
      control.type = "button";
      control.disabled = valor <= 0;
      control.setAttribute("aria-pressed", "false");
      var muestra = document.createElement("span");
      muestra.className = "dashboard__leyenda-muestra";
      muestra.style.setProperty("--dashboard-color", color);
      muestra.setAttribute("aria-hidden", "true");

      var textos = document.createElement("span");
      textos.className = "dashboard__leyenda-textos";
      var nombre = document.createElement("strong");
      nombre.textContent = dato.codigo
        ? dato.nombre + " (" + dato.codigo + ")"
        : dato.nombre;
      var valorTexto = document.createElement("span");
      var cantidad = unidad === "productos"
        ? numero.format(valor)
        : numeroExistencias.format(valor);
      valorTexto.textContent =
        cantidad + " " + unidad + " · " + porcentaje.format(valor / total);

      textos.append(nombre, valorTexto);
      control.append(muestra, textos);
      elemento.appendChild(control);
      leyenda.appendChild(elemento);

      if (valor > 0) {
        control.setAttribute(
          "aria-label",
          "Resaltar " +
            (dato.codigo ? dato.nombre + " (" + dato.codigo + ")" : dato.nombre) +
            ": " +
            cantidad +
            " " +
            unidad +
            ", " +
            porcentaje.format(valor / total)
        );
        controles.push({ elemento: control, indice: indice });
        enlazarInteraccion(control, indice, false);
      }
    });

    datosPositivos.forEach(function (dato, indicePositivo) {
      var indice = datos.indexOf(dato);
      var inicio = cursor;
      var fin =
        indicePositivo === datosPositivos.length - 1
          ? -Math.PI / 2 + 2 * Math.PI
          : inicio + (Number(dato.valor) / total) * 2 * Math.PI;
      var cantidad =
        unidad === "productos"
          ? numero.format(Number(dato.valor))
          : numeroExistencias.format(Number(dato.valor));
      var nombre = dato.codigo
        ? dato.nombre + " (" + dato.codigo + ")"
        : dato.nombre;
      var segmento = document.createElementNS(
        "http://www.w3.org/2000/svg",
        "path"
      );
      segmento.setAttribute(
        "d",
        rutaSegmento(inicio, fin, radioInterior)
      );
      segmento.setAttribute("class", "dashboard__segmento");
      segmento.setAttribute("role", "button");
      segmento.setAttribute("tabindex", "0");
      segmento.setAttribute("focusable", "true");
      segmento.setAttribute("aria-pressed", "false");
      segmento.setAttribute(
        "aria-label",
        nombre +
          ": " +
          cantidad +
          " " +
          unidad +
          ", " +
          porcentaje.format(Number(dato.valor) / total) +
          ". Seleccionar para resaltar."
      );
      segmento.style.setProperty(
        "--dashboard-color",
        coloresGrafica[indice % coloresGrafica.length]
      );
      svg.appendChild(segmento);
      segmentosSvg.push({ elemento: segmento, indice: indice });
      enlazarInteraccion(segmento, indice, true);
      cursor = fin;
    });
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
      document.getElementById("dashboard-db-stock-detalle"),
      document.getElementById("dashboard-db-stock-vacio"),
      productos,
      Number(resumen.unidades_positivas_registradas),
      "unidades",
      "Gráfico de existencias por producto"
    );

    var cobertura = [
      {
        nombre: "Con fila de existencia",
        valor: Number(resumen.productos_con_existencia),
      },
      {
        nombre: "Sin fila de existencia",
        valor: Number(resumen.productos_sin_fila_existencia),
      },
    ];
    var totalProductos = Number(resumen.productos_catalogo);
    document.getElementById("dashboard-db-cobertura-centro").textContent =
      numero.format(totalProductos);
    dibujarGrafico(
      document.getElementById("dashboard-db-cobertura-pastel"),
      document.getElementById("dashboard-db-cobertura-leyenda"),
      document.getElementById("dashboard-db-cobertura-detalle"),
      document.getElementById("dashboard-db-cobertura-vacio"),
      cobertura,
      totalProductos,
      "productos",
      "Gráfico de cobertura del registro"
    );
  }

  async function cargarInventarioDBISAM() {
    try {
      var resumen = await window.Fipca.pedir(
        "/api/v1/inventario/dashboard/dbisam"
      );
      document.getElementById("dashboard-db-productos").textContent =
        numero.format(resumen.productos_catalogo);
      document.getElementById("dashboard-db-unidades").textContent =
        numeroExistencias.format(resumen.unidades_registradas);
      document.getElementById("dashboard-db-con-existencia").textContent =
        numero.format(resumen.productos_con_existencia);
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
          : "No informada por la copia DBISAM";
      mostrarGraficasInventario(resumen);
      inventarioMetricas.hidden = false;
      inventarioMetadatos.hidden = false;
      inventarioGraficas.hidden = false;
      inventarioEstado.hidden = true;
    } catch (error) {
      inventarioEstado.hidden = true;
      inventarioAviso.textContent =
        "No se pudo cargar el inventario externo. " + error.message;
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
  cargar();
  cargarInventarioDBISAM();
})();
