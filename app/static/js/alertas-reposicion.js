/* Configuración y bandeja de sugerencias de reposición para administradores. */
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
  var estadoLista = document.getElementById("estado-alertas-reposicion");
  var lista = document.getElementById("lista-alertas-reposicion");
  var botonMas = document.getElementById("cargar-mas-alertas-reposicion");
  var botonLeidas = document.getElementById("marcar-leidas-reposicion");
  var cursorNotificaciones = null;
  var cargandoNotificaciones = false;
  var marcandoLeidas = false;
  var pendientesReposicion = 0;
  var refrescoPendiente = false;
  var eliminando = false;
  var alertaObjetivo = new URLSearchParams(window.location.search).get("alerta");

  function actualizarBotonLeidas(pendientes) {
    if (!botonLeidas) return;
    botonLeidas.disabled = !pendientes;
    botonLeidas.textContent = pendientes
      ? "Marcar como leídas (" + pendientes + ")"
      : "Marcar como leídas";
  }

  async function marcarLeidas() {
    if (marcandoLeidas) return;
    marcandoLeidas = true;
    if (botonLeidas) botonLeidas.disabled = true;
    try {
      await window.Fipca.pedir(
        "/api/v1/alertas-reposicion/notificaciones/leidas",
        { metodo: "PATCH" }
      );
      window.dispatchEvent(new CustomEvent("fipca:alertas-reposicion-leidas"));
    } catch (error) {
      if (error.message !== "Sesion expirada") {
        console.error("Error al marcar sugerencias como leídas:", error);
      }
      actualizarBotonLeidas(pendientesReposicion);
    } finally {
      marcandoLeidas = false;
    }
  }

  function mostrarAviso(mensaje, tipo) {
    aviso.hidden = !mensaje;
    aviso.textContent = mensaje || "";
    if (tipo) aviso.dataset.tipo = tipo;
    else delete aviso.dataset.tipo;
  }

  function formatoFecha(valor) {
    var fecha = new Date(valor);
    if (Number.isNaN(fecha.getTime())) return "";
    return new Intl.DateTimeFormat("es-VE", {
      dateStyle: "short",
      timeStyle: "short",
    }).format(fecha);
  }

  function formatearCantidad(valor) {
    if (valor === null || valor === undefined || valor === "") return "—";
    var cantidad = Number(valor);
    if (!Number.isFinite(cantidad)) return "—";
    return new Intl.NumberFormat("es-VE", {
      maximumFractionDigits: 2,
    }).format(cantidad);
  }

  function agregarFilaProducto(cuerpo, producto) {
    var fila = document.createElement("tr");
    var nombre = document.createElement("td");
    var identificacion = document.createElement("div");
    var nombreProducto = document.createElement("strong");
    var codigo = document.createElement("span");
    var existencia = document.createElement("td");
    var vendidos = document.createElement("td");
    var promedio = document.createElement("td");
    var objetivo = document.createElement("td");
    var sugerencia = document.createElement("td");
    var estadoProducto = document.createElement("td");
    var indicador = document.createElement("span");

    nombreProducto.textContent = producto.nombre || "Producto sin nombre";
    codigo.textContent = producto.codigo || "—";
    codigo.className = "alertas-reposicion__codigo";
    identificacion.className = "alertas-reposicion__producto";
    identificacion.append(nombreProducto, codigo);
    nombre.appendChild(identificacion);
    existencia.textContent = formatearCantidad(producto.existencia_actual);
    vendidos.textContent = formatearCantidad(producto.unidades_vendidas);
    promedio.textContent = formatearCantidad(producto.promedio_diario);
    objetivo.textContent = formatearCantidad(producto.objetivo_cobertura);
    sugerencia.textContent = formatearCantidad(producto.cantidad_sugerida);
    [existencia, vendidos, promedio, objetivo, sugerencia].forEach(function (celda) {
      celda.className = "alertas-reposicion__numero";
    });

    indicador.textContent = producto.urgente
      ? "Existencia negativa"
      : "Bajo cobertura";
    indicador.className = producto.urgente
      ? "alertas-reposicion__estado-producto alertas-reposicion__estado-producto--urgente"
      : "alertas-reposicion__estado-producto";
    estadoProducto.appendChild(indicador);
    fila.append(nombre, existencia, vendidos, promedio, objetivo, sugerencia, estadoProducto);
    cuerpo.appendChild(fila);
  }

  function agregarDetalle(contenedor, detalle, idAlerta) {
    if (!detalle || !Array.isArray(detalle.productos)) return;
    var detalles = document.createElement("details");
    var panel = document.createElement("div");
    var resumen = document.createElement("summary");
    var metadatos = document.createElement("p");
    var nombreDeposito =
      detalle.deposito && detalle.deposito.descripcion
        ? detalle.deposito.descripcion
        : "sin identificar";
    var cantidadProductos = detalle.productos.length;
    var controles = document.createElement("div");
    var etiquetaBusqueda = document.createElement("label");
    var busqueda = document.createElement("input");
    var etiquetaFilas = document.createElement("label");
    var filasPorPagina = document.createElement("select");
    var tablaContenedor = document.createElement("div");
    var tabla = document.createElement("table");
    var caption = document.createElement("caption");
    var cabeza = document.createElement("thead");
    var filaCabecera = document.createElement("tr");
    var cuerpo = document.createElement("tbody");
    var estado = document.createElement("p");
    var paginacion = document.createElement("nav");
    var anterior = document.createElement("button");
    var paginaActual = document.createElement("span");
    var siguiente = document.createElement("button");
    var numeroPagina = 1;
    var idSufijo = String(idAlerta);

    detalles.className = "alertas-reposicion__detalle";
    resumen.textContent = "Ver " + cantidadProductos + " productos";
    detalles.appendChild(resumen);

    panel.className = "alertas-reposicion__contenido";
    metadatos.className = "alertas-reposicion__metadatos";
    metadatos.textContent =
      "Período: " + detalle.desde + " a " + detalle.hasta +
      " · Depósito: " + nombreDeposito +
      " · Cobertura: " + detalle.dias_cobertura + " días.";
    panel.appendChild(metadatos);

    controles.className = "alertas-reposicion__controles-tabla";
    etiquetaBusqueda.htmlFor = "reposicion-busqueda-" + idSufijo;
    etiquetaBusqueda.textContent = "Buscar producto";
    busqueda.id = etiquetaBusqueda.htmlFor;
    busqueda.type = "search";
    busqueda.className = "form-control input-custom";
    busqueda.maxLength = 100;
    busqueda.placeholder = "Nombre o código";
    busqueda.autocomplete = "off";
    etiquetaBusqueda.appendChild(busqueda);

    etiquetaFilas.htmlFor = "reposicion-filas-" + idSufijo;
    etiquetaFilas.textContent = "Filas por página";
    filasPorPagina.id = etiquetaFilas.htmlFor;
    filasPorPagina.className = "form-control input-custom";
    [10, 20, 50, 100].forEach(function (cantidad) {
      var opcion = document.createElement("option");
      opcion.value = String(cantidad);
      opcion.textContent = String(cantidad);
      filasPorPagina.appendChild(opcion);
    });
    filasPorPagina.value = "10";
    etiquetaFilas.appendChild(filasPorPagina);
    controles.append(etiquetaBusqueda, etiquetaFilas);
    panel.appendChild(controles);

    tablaContenedor.className = "alertas-reposicion__tabla-scroll";
    tablaContenedor.tabIndex = 0;
    tablaContenedor.setAttribute("role", "region");
    tablaContenedor.setAttribute("aria-label", "Tabla de productos sugeridos");
    tabla.className = "alertas-reposicion__tabla";
    caption.className = "visually-hidden";
    caption.textContent = "Sugerencias de reposición para " + nombreDeposito;
    [
      "Producto",
      "Existencia",
      "Vendido",
      "Promedio diario",
      "Objetivo",
      "Sugerencia",
      "Estado",
    ].forEach(function (titulo) {
      var encabezado = document.createElement("th");
      encabezado.scope = "col";
      encabezado.textContent = titulo;
      filaCabecera.appendChild(encabezado);
    });
    cabeza.appendChild(filaCabecera);
    tabla.append(caption, cabeza, cuerpo);
    tablaContenedor.appendChild(tabla);
    panel.appendChild(tablaContenedor);

    estado.className = "alertas-reposicion__estado-pagina";
    estado.setAttribute("role", "status");
    estado.setAttribute("aria-live", "polite");
    paginacion.className = "alertas-reposicion__paginacion";
    paginacion.setAttribute("aria-label", "Paginación de productos");
    anterior.type = "button";
    anterior.className = "btn-fipca btn-fipca--fantasma";
    anterior.textContent = "Anterior";
    paginaActual.setAttribute("aria-live", "polite");
    siguiente.type = "button";
    siguiente.className = "btn-fipca btn-fipca--fantasma";
    siguiente.textContent = "Siguiente";
    paginacion.append(anterior, paginaActual, siguiente);
    panel.append(estado, paginacion);
    detalles.appendChild(panel);

    function productosFiltrados() {
      var termino = busqueda.value.trim().toLocaleLowerCase("es");
      return detalle.productos.filter(function (producto) {
        return [
          producto.nombre,
          producto.codigo,
          producto.existencia_actual,
          producto.unidades_vendidas,
        ]
          .map(function (valor) {
            return valor === null || valor === undefined ? "" : String(valor);
          })
          .join(" ")
          .toLocaleLowerCase("es")
          .includes(termino);
      });
    }

    function renderizarPagina() {
      var resultados = productosFiltrados();
      var termino = busqueda.value.trim();
      var filas = Number(filasPorPagina.value);
      var totalPaginas = Math.max(1, Math.ceil(resultados.length / filas));
      numeroPagina = Math.min(numeroPagina, totalPaginas);
      var inicio = (numeroPagina - 1) * filas;
      var visibles = resultados.slice(inicio, inicio + filas);
      cuerpo.replaceChildren();

      if (visibles.length) {
        visibles.forEach(function (producto) {
          agregarFilaProducto(cuerpo, producto);
        });
        estado.textContent =
          "Mostrando " + (inicio + 1) + "–" +
          Math.min(inicio + visibles.length, resultados.length) +
          " de " + resultados.length + " productos.";
      } else {
        var filaVacia = document.createElement("tr");
        var celdaVacia = document.createElement("td");
        celdaVacia.colSpan = 7;
        celdaVacia.textContent = termino
          ? "No hay productos que coincidan con la búsqueda."
          : "Esta sugerencia no contiene productos.";
        filaVacia.appendChild(celdaVacia);
        cuerpo.appendChild(filaVacia);
        estado.textContent = "No hay productos para mostrar.";
      }

      paginaActual.textContent =
        "Página " + numeroPagina + " de " + totalPaginas;
      anterior.disabled = numeroPagina <= 1;
      siguiente.disabled = numeroPagina >= totalPaginas;
    }

    busqueda.addEventListener("input", function () {
      numeroPagina = 1;
      renderizarPagina();
    });
    filasPorPagina.addEventListener("change", function () {
      numeroPagina = 1;
      renderizarPagina();
    });
    anterior.addEventListener("click", function () {
      if (numeroPagina > 1) {
        numeroPagina -= 1;
        renderizarPagina();
      }
    });
    siguiente.addEventListener("click", function () {
      var total = Math.ceil(
        productosFiltrados().length / Number(filasPorPagina.value)
      );
      if (numeroPagina < total) {
        numeroPagina += 1;
        renderizarPagina();
      }
    });
    detalles.addEventListener("toggle", function () {
      if (detalles.open && !detalles.dataset.renderizada) {
        detalles.dataset.renderizada = "true";
        renderizarPagina();
      }
    });

    contenedor.appendChild(detalles);
  }

  function mostrarNotificaciones(notificaciones) {
    if (!notificaciones.length) {
      estadoLista.textContent = lista.childElementCount
        ? "Se muestran todas las sugerencias disponibles."
        : "No hay sugerencias.";
      return;
    }

    notificaciones.forEach(function (notificacion) {
      var elemento = document.createElement("li");
      var titulo = document.createElement("strong");
      var resumen = document.createElement("p");
      var fecha = document.createElement("time");
      var eliminar = document.createElement("button");

      elemento.className = "alertas-reposicion__elemento";
      elemento.dataset.alertaId = String(notificacion.id_notificacion);
      titulo.textContent = notificacion.titulo;
      resumen.textContent = notificacion.resumen;
      resumen.className = "alertas-reposicion__resumen";
      fecha.dateTime = notificacion.creada_en;
      fecha.className = "alertas-reposicion__fecha";
      fecha.textContent = formatoFecha(notificacion.creada_en);
      eliminar.type = "button";
      eliminar.className = "btn-fipca btn-fipca--fantasma";
      eliminar.classList.add("alertas-reposicion__eliminar");
      eliminar.dataset.eliminarAlertaId = String(notificacion.id_notificacion);
      eliminar.textContent = "Eliminar de mi bandeja";

      elemento.append(titulo, resumen, fecha);
      agregarDetalle(
        elemento,
        notificacion.detalle,
        notificacion.id_notificacion
      );
      elemento.appendChild(eliminar);
      lista.appendChild(elemento);
    });
    estadoLista.textContent =
      "Se cargaron " + lista.childElementCount +
      " avisos. Abra uno para consultar sus productos.";
    abrirAlertaObjetivo();
  }

  function abrirAlertaObjetivo() {
    if (!alertaObjetivo) return;
    var elementos = lista.querySelectorAll("[data-alerta-id]");
    for (var indice = 0; indice < elementos.length; indice += 1) {
      if (elementos[indice].dataset.alertaId !== alertaObjetivo) continue;
      var detalle = elementos[indice].querySelector("details");
      if (detalle) {
        detalle.open = true;
        elementos[indice].scrollIntoView({ block: "start" });
      }
      alertaObjetivo = null;
      return;
    }
  }

  async function cargarNotificaciones() {
    if (cargandoNotificaciones) return;
    cargandoNotificaciones = true;
    botonMas.disabled = true;
    var textoBotonMas = botonMas.textContent;
    botonMas.textContent = "Cargando…";
    var cursor = cursorNotificaciones;
    var parametros = new URLSearchParams({ limite: "50" });
    if (cursor !== null) parametros.set("antes_de", String(cursor));
    try {
      var datos = await window.Fipca.pedir(
        "/api/v1/alertas-reposicion/notificaciones?" + parametros.toString()
      );
      mostrarNotificaciones(datos.notificaciones);
      cursorNotificaciones = datos.siguiente_cursor;
      botonMas.hidden = cursorNotificaciones === null;
      pendientesReposicion = Number(datos.pendientes) || 0;
      actualizarBotonLeidas(pendientesReposicion);
    } catch (error) {
      estadoLista.textContent =
        "No se pudieron cargar todas las sugerencias. Intente de nuevo.";
      if (error.message !== "Sesion expirada") {
        console.error("Error al cargar alertas de reposición:", error);
      }
    } finally {
      cargandoNotificaciones = false;
      botonMas.disabled = false;
      botonMas.textContent = textoBotonMas;
      if (refrescoPendiente) {
        refrescoPendiente = false;
        await cargarPrimeraPagina();
      }
    }
  }

  async function cargarPrimeraPagina() {
    if (cargandoNotificaciones) {
      refrescoPendiente = true;
      return;
    }
    cursorNotificaciones = null;
    lista.replaceChildren();
    await cargarNotificaciones();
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
      var respuesta = await window.Fipca.pedir(
        "/api/v1/alertas-reposicion/configuracion"
      );
      mostrarDepositos([], respuesta.deposito_codigo);
      try {
        var depositos = await window.Fipca.pedir(
          "/api/v1/alertas-reposicion/depositos"
        );
        mostrarDepositos(depositos, respuesta.deposito_codigo);
        if (!depositos.length) {
          mostrarAviso(
            "La copia DBISAM no contiene depósitos disponibles.",
            "error"
          );
        } else {
          mostrarAviso("", null);
        }
      } catch (errorDepositos) {
        mostrarAviso(
          errorDepositos.message ||
            "No se pudieron consultar los depósitos de la copia DBISAM.",
          "error"
        );
      }
      var datos = respuesta;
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

  lista.addEventListener("click", async function (evento) {
    var boton = evento.target instanceof Element
      ? evento.target.closest("[data-eliminar-alerta-id]")
      : null;
    if (!boton || eliminando) return;

    var confirmacion = await window.Swal.fire({
      icon: "warning",
      title: "¿Eliminar esta sugerencia?",
      text: "Se quitará de su bandeja. No se borrarán los avisos de seguridad.",
      showCancelButton: true,
      confirmButtonText: "Eliminar",
      cancelButtonText: "Cancelar",
      buttonsStyling: false,
      customClass: {
        popup: "fipca-alerta",
        confirmButton: "btn-fipca btn-fipca--danger",
        cancelButton: "btn-fipca btn-fipca--fantasma",
      },
    });
    if (!confirmacion.isConfirmed) return;

    eliminando = true;
    boton.disabled = true;
    boton.textContent = "Eliminando…";
    try {
      await window.Fipca.pedir(
        "/api/v1/alertas-reposicion/notificaciones/" +
          encodeURIComponent(boton.dataset.eliminarAlertaId),
        { metodo: "DELETE" }
      );
      await cargarPrimeraPagina();
    } catch (error) {
      mostrarAviso(error.message || "No se pudo eliminar la sugerencia.", "error");
    } finally {
      eliminando = false;
      boton.disabled = false;
      boton.textContent = "Eliminar de mi bandeja";
    }
  });

  botonMas.addEventListener("click", cargarNotificaciones);
  if (botonLeidas) {
    botonLeidas.addEventListener("click", marcarLeidas);
  }
  window.addEventListener(
    "fipca:alerta-reposicion-nueva",
    cargarPrimeraPagina
  );
  window.addEventListener(
    "fipca:alertas-reposicion-leidas",
    cargarPrimeraPagina
  );
  cargarConfiguracion();
  cargarNotificaciones();
})();
