(function () {
  "use strict";

  var raiz = document.querySelector("[data-centro-notificaciones]");
  if (!raiz || !window.Fipca) return;

  var estado = raiz.querySelector("[data-estado]");
  var lista = raiz.querySelector("[data-lista]");
  var vacio = raiz.querySelector("[data-vacio]");
  var reintentar = raiz.querySelector("[data-reintentar]");
  var cargarMas = raiz.querySelector("[data-cargar-mas]");
  var soloNoLeidas = raiz.querySelector("[data-solo-no-leidas]");
  var seleccionarTodo = raiz.querySelector("[data-seleccionar-todo]");
  var completarSeleccion = raiz.querySelector("[data-completar-seleccion]");
  var leerSeleccion = raiz.querySelector("[data-leer-seleccion]");
  var seleccionadas = new Set();
  var notificaciones = [];
  var vista = "bandeja";
  var motivo = "";
  var desplazamientoSiguiente = null;
  var cargando = false;
  var zonaHoraria = "America/Caracas";
  var limiteProductosReposicion = 5;

  function clave(notificacion) {
    return notificacion.origen + ":" + notificacion.id_notificacion;
  }

  function productosPrioritarios(notificacion) {
    var detalle = notificacion.detalle || {};
    if (!Array.isArray(detalle.productos)) return [];
    return detalle.productos
      .slice()
      .sort(function (primero, segundo) {
        var ventas =
          Number(segundo.unidades_vendidas || 0) -
          Number(primero.unidades_vendidas || 0);
        if (ventas !== 0) return ventas;
        return String(primero.nombre || primero.codigo || "").localeCompare(
          String(segundo.nombre || segundo.codigo || ""),
          "es"
        );
      })
      .slice(0, limiteProductosReposicion);
  }

  function formatoCantidad(valor) {
    if (valor === null || valor === undefined || valor === "") return "—";
    var cantidad = Number(valor);
    if (!Number.isFinite(cantidad)) return "—";
    return new Intl.NumberFormat("es-VE", {
      maximumFractionDigits: 2,
    }).format(cantidad);
  }

  function fechaLocal(valor) {
    var partes = new Intl.DateTimeFormat("en-CA", {
      timeZone: zonaHoraria,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
    }).formatToParts(new Date(valor));
    var campos = {};
    partes.forEach(function (parte) {
      if (parte.type !== "literal") campos[parte.type] = parte.value;
    });
    return campos.year + "-" + campos.month + "-" + campos.day;
  }

  function nombreDia(claveFecha, hoy, ayer) {
    if (claveFecha === hoy) return "Hoy";
    if (claveFecha === ayer) return "Ayer";
    var fecha = new Date(claveFecha + "T12:00:00-04:00");
    return new Intl.DateTimeFormat("es-VE", {
      dateStyle: "long",
      timeZone: zonaHoraria,
    }).format(fecha);
  }

  function formatoHora(valor) {
    return new Intl.DateTimeFormat("es-VE", {
      timeStyle: "short",
      timeZone: zonaHoraria,
    }).format(new Date(valor));
  }

  function elementoRelacionado(notificacion) {
    var detalle = notificacion.detalle || {};
    if (notificacion.origen === "reposicion") {
      var productos = productosPrioritarios(notificacion);
      var nombres = productos
        .slice(0, 2)
        .map(function (producto) {
          return producto.nombre || producto.codigo;
        })
        .filter(Boolean);
      var deposito =
        detalle.deposito && detalle.deposito.descripcion
          ? detalle.deposito.descripcion
          : "";
      var resumen = nombres.join(", ");
      if (productos.length > 2) {
        resumen += (resumen ? " y " : "") + (productos.length - 2) + " más";
      }
      return [deposito, resumen].filter(Boolean).join(" · ") || "Sugerencia de reposición";
    }

    var afectada = detalle.cuenta_afectada;
    var actor = detalle.actor;
    var cuenta = afectada || actor;
    if (cuenta && (cuenta.usuario || cuenta.rol)) {
      return [cuenta.usuario, cuenta.rol].filter(Boolean).join(" · ");
    }
    return "Actividad de seguridad";
  }

  function crearDetalleReposicion(notificacion) {
    var productos = productosPrioritarios(notificacion);
    if (!productos.length) return null;

    var detalle = notificacion.detalle || {};
    var botonId = "detalle-reposicion-toggle-" + notificacion.id_notificacion;
    var panelId = "detalle-reposicion-" + notificacion.id_notificacion;
    var boton = document.createElement("button");
    var panel = document.createElement("div");
    var contexto = [];
    var deposito =
      detalle.deposito && detalle.deposito.descripcion
        ? detalle.deposito.descripcion
        : "";
    var metadatos = document.createElement("p");
    var listaProductos = document.createElement("ul");

    boton.type = "button";
    boton.id = botonId;
    boton.className =
      "centro-notificaciones__boton-fila centro-notificaciones__detalle-toggle";
    boton.dataset.detalleReposicionToggle = "";
    boton.dataset.detalleReposicionTitulo = notificacion.titulo;
    boton.setAttribute("aria-expanded", "false");
    boton.setAttribute("aria-controls", panelId);
    boton.setAttribute("aria-label", "Ver detalles de " + notificacion.titulo);
    boton.textContent = "Ver más";

    panel.id = panelId;
    panel.className = "centro-notificaciones__detalle-reposicion";
    panel.setAttribute("role", "region");
    panel.setAttribute("aria-labelledby", botonId);
    panel.hidden = true;

    if (detalle.desde && detalle.hasta) {
      contexto.push("Período: " + detalle.desde + " a " + detalle.hasta);
    }
    if (deposito) contexto.push("Depósito: " + deposito);
    if (detalle.dias_cobertura) {
      contexto.push("Cobertura: " + detalle.dias_cobertura + " días");
    }
    metadatos.className = "centro-notificaciones__detalle-meta";
    metadatos.textContent = contexto.join(" · ");

    listaProductos.className = "centro-notificaciones__detalle-lista";
    productos.forEach(function (producto) {
      var fila = document.createElement("li");
      var nombre = document.createElement("strong");
      var datos = document.createElement("span");
      var estadoProducto = producto.urgente
        ? "Existencia negativa"
        : Number(producto.existencia_actual) <= 0
          ? "Sin existencias"
          : "Bajo cobertura";

      nombre.textContent =
        (producto.nombre || "Producto") + " · " + (producto.codigo || "—");
      datos.textContent =
        estadoProducto +
        " · existencia: " + formatoCantidad(producto.existencia_actual) +
        " · vendido: " + formatoCantidad(producto.unidades_vendidas) +
        " · promedio diario: " + formatoCantidad(producto.promedio_diario) +
        " · objetivo: " + formatoCantidad(producto.objetivo_cobertura) +
        " · sugerencia: " + formatoCantidad(producto.cantidad_sugerida);
      fila.className = "centro-notificaciones__detalle-producto";
      fila.append(nombre, datos);
      listaProductos.appendChild(fila);
    });

    panel.append(metadatos, listaProductos);
    return { boton: boton, panel: panel };
  }

  function actualizarContadores(totales) {
    Object.keys(totales || {}).forEach(function (nombre) {
      var contador = raiz.querySelector('[data-conteo="' + nombre + '"]');
      if (contador) contador.textContent = String(totales[nombre]);
    });
  }

  function crearBoton(texto, accion, notificacion) {
    var boton = document.createElement("button");
    boton.type = "button";
    boton.className = "centro-notificaciones__boton-fila";
    boton.dataset.accion = accion;
    boton.dataset.origen = notificacion.origen;
    boton.dataset.id = String(notificacion.id_notificacion);
    boton.textContent = texto;
    boton.disabled = cargando;
    return boton;
  }

  function crearBotonDescargarExcel(notificacion) {
    var boton = document.createElement("button");
    boton.type = "button";
    boton.className = "centro-notificaciones__boton-fila";
    boton.dataset.descargarReposicion = String(notificacion.id_notificacion);
    boton.textContent = "Descargar en Excel";
    boton.setAttribute(
      "aria-label",
      "Descargar en Excel todos los productos de " + notificacion.titulo
    );
    boton.disabled = cargando;
    return boton;
  }

  function crearFila(notificacion) {
    var elemento = document.createElement("li");
    var seleccion = document.createElement("label");
    var casilla = document.createElement("input");
    var punto = document.createElement("span");
    var contenido = document.createElement("div");
    var titulo = document.createElement(notificacion.leida_en ? "span" : "strong");
    var resumen = document.createElement("span");
    var referencia = document.createElement("span");
    var etiqueta = document.createElement("span");
    var meta = document.createElement("div");
    var hora = document.createElement("time");
    var accionesFila = document.createElement("div");
    var id = clave(notificacion);
    var noLeida = !notificacion.leida_en;
    var detalleReposicion;

    elemento.className = "centro-notificaciones__fila";
    if (noLeida) elemento.classList.add("centro-notificaciones__fila--no-leida");

    seleccion.className = "centro-notificaciones__seleccion";
    casilla.type = "checkbox";
    casilla.dataset.seleccion = "";
    casilla.dataset.origen = notificacion.origen;
    casilla.dataset.id = String(notificacion.id_notificacion);
    casilla.checked = seleccionadas.has(id);
    casilla.setAttribute("aria-label", "Seleccionar " + notificacion.titulo);
    if (vista === "completadas") {
      seleccion.classList.add("centro-notificaciones__seleccion--oculta");
      seleccion.setAttribute("aria-hidden", "true");
      casilla.disabled = true;
    }
    seleccion.appendChild(casilla);

    punto.className = "centro-notificaciones__punto";
    punto.setAttribute("aria-hidden", "true");
    contenido.className = "centro-notificaciones__contenido";
    titulo.className = "centro-notificaciones__titulo-fila";
    titulo.textContent = notificacion.titulo;
    resumen.className = "centro-notificaciones__resumen";
    resumen.textContent = notificacion.resumen;
    referencia.className = "centro-notificaciones__referencia";
    referencia.textContent = "Se refiere a: " + elementoRelacionado(notificacion);
    etiqueta.className = "centro-notificaciones__etiqueta";
    etiqueta.textContent =
      notificacion.origen === "reposicion" ? "Reposición" : "Seguridad";
    contenido.append(titulo, resumen, referencia, etiqueta);
    if (notificacion.origen === "reposicion") {
      detalleReposicion = crearDetalleReposicion(notificacion);
      if (detalleReposicion) {
        contenido.append(detalleReposicion.boton, detalleReposicion.panel);
      }
    }
    if (noLeida) {
      var textoNoLeida = document.createElement("span");
      textoNoLeida.className = "visually-hidden";
      textoNoLeida.textContent = "Notificación no leída.";
      contenido.appendChild(textoNoLeida);
    }

    meta.className = "centro-notificaciones__meta";
    hora.className = "centro-notificaciones__hora";
    hora.dateTime = notificacion.creada_en;
    hora.textContent = formatoHora(notificacion.creada_en);
    accionesFila.className = "centro-notificaciones__acciones-fila";
    if (vista === "completadas" || vista === "pospuestas") {
      accionesFila.appendChild(
        crearBoton("Volver a la bandeja", "bandeja", notificacion)
      );
    } else {
      accionesFila.append(
        crearBoton("Completar", "completada", notificacion),
        crearBoton("Ver más tarde", "posponer", notificacion)
      );
    }
    if (notificacion.origen === "reposicion") {
      accionesFila.appendChild(crearBotonDescargarExcel(notificacion));
    }
    meta.append(hora, accionesFila);
    elemento.append(seleccion, punto, contenido, meta);
    return elemento;
  }

  function renderizar() {
    lista.replaceChildren();
    var hoy = fechaLocal(new Date());
    var fechaActual = new Date(hoy + "T12:00:00Z");
    fechaActual.setUTCDate(fechaActual.getUTCDate() - 1);
    var ayer = fechaActual.toISOString().slice(0, 10);
    var grupos = new Map();

    notificaciones.forEach(function (notificacion) {
      var dia = fechaLocal(notificacion.creada_en);
      if (!grupos.has(dia)) grupos.set(dia, []);
      grupos.get(dia).push(notificacion);
    });

    grupos.forEach(function (elementos, fecha) {
      var grupo = document.createElement("section");
      var encabezado = document.createElement("h2");
      var listaGrupo = document.createElement("ul");
      grupo.className = "centro-notificaciones__grupo";
      encabezado.textContent = nombreDia(fecha, hoy, ayer);
      listaGrupo.className = "centro-notificaciones__grupo-lista";
      listaGrupo.setAttribute("aria-label", "Notificaciones: " + encabezado.textContent);
      elementos.forEach(function (notificacion) {
        listaGrupo.appendChild(crearFila(notificacion));
      });
      grupo.append(encabezado, listaGrupo);
      lista.appendChild(grupo);
    });

    vacio.hidden = notificaciones.length > 0;
    lista.hidden = notificaciones.length === 0;
    cargarMas.hidden = desplazamientoSiguiente === null;
    cargarMas.disabled = cargando;
    actualizarAcciones();
  }

  function actualizarAcciones() {
    var cantidadSeleccionada = seleccionadas.size;
    var enCompletadas = vista === "completadas";
    seleccionarTodo.hidden = enCompletadas;
    completarSeleccion.hidden = enCompletadas;
    leerSeleccion.hidden = enCompletadas;
    seleccionarTodo.disabled = cargando || notificaciones.length === 0;
    completarSeleccion.disabled = cargando || cantidadSeleccionada === 0;
    leerSeleccion.disabled = cargando || cantidadSeleccionada === 0;
    completarSeleccion.textContent =
      cantidadSeleccionada > 0
        ? "Completar (" + cantidadSeleccionada + ")"
        : "Completar";
    leerSeleccion.textContent =
      cantidadSeleccionada > 0
        ? "Marcar como leídas (" + cantidadSeleccionada + ")"
        : "Marcar como leídas";
    var todasSeleccionadas =
      notificaciones.length > 0 &&
      notificaciones.every(function (notificacion) {
        return seleccionadas.has(clave(notificacion));
      });
    seleccionarTodo.textContent = todasSeleccionadas
      ? "Quitar selección"
      : "Seleccionar todo";
    seleccionarTodo.setAttribute("aria-pressed", String(todasSeleccionadas));
    raiz.querySelectorAll("[data-vista], [data-motivo]").forEach(function (boton) {
      boton.disabled = cargando;
    });
    soloNoLeidas.disabled = cargando;
    lista
      .querySelectorAll(
        "[data-accion], [data-detalle-reposicion-toggle], [data-descargar-reposicion]"
      )
      .forEach(function (boton) {
        boton.disabled = cargando || boton.hasAttribute("data-descargando");
      });
  }

  function actualizarNavegacion() {
    raiz.querySelectorAll("[data-vista]").forEach(function (boton) {
      var activo = boton.dataset.vista === vista;
      boton.classList.toggle(
        "centro-notificaciones__filtro--activo",
        activo
      );
      if (activo) boton.setAttribute("aria-current", "page");
      else boton.removeAttribute("aria-current");
    });
    raiz.querySelectorAll("[data-motivo]").forEach(function (boton) {
      var activo = boton.dataset.motivo === motivo;
      boton.classList.toggle(
        "centro-notificaciones__filtro--activo",
        activo
      );
      if (activo) boton.setAttribute("aria-current", "page");
      else boton.removeAttribute("aria-current");
    });
  }

  async function cargar(reiniciar, forzar) {
    if (cargando && !forzar) return;
    if (reiniciar) {
      notificaciones = [];
      desplazamientoSiguiente = null;
      seleccionadas.clear();
    }
    cargando = true;
    lista.setAttribute("aria-busy", "true");
    cargarMas.disabled = true;
    reintentar.hidden = true;
    estado.textContent = "Cargando notificaciones…";
    actualizarAcciones();

    var parametros = new URLSearchParams({
      vista: vista,
      solo_no_leidas: String(soloNoLeidas.checked),
      limite: "50",
      desplazamiento: String(
        reiniciar ? 0 : desplazamientoSiguiente || 0
      ),
    });
    if (motivo) parametros.set("motivo", motivo);

    try {
      var datos = await window.Fipca.pedir(
        "/api/v1/notificaciones/centro?" + parametros.toString()
      );
      notificaciones = notificaciones.concat(datos.notificaciones || []);
      desplazamientoSiguiente = datos.siguiente_desplazamiento;
      actualizarContadores(datos.totales);
      estado.textContent = notificaciones.length
        ? notificaciones.length + " notificaciones visibles."
        : "";
      reintentar.hidden = true;
      renderizar();
    } catch (error) {
      console.error("No se pudieron cargar las notificaciones.", error);
      estado.textContent =
        error.message ||
        "No se pudieron cargar las notificaciones. Intente de nuevo.";
      vacio.hidden = true;
      lista.hidden = true;
      cargarMas.hidden = true;
      reintentar.hidden = false;
    } finally {
      cargando = false;
      lista.setAttribute("aria-busy", "false");
      actualizarAcciones();
    }
  }

  async function cambiarUna(origen, id, accion, boton) {
    if (cargando) return;
    cargando = true;
    boton.disabled = true;
    actualizarAcciones();
    try {
      await window.Fipca.pedir(
        "/api/v1/notificaciones/centro/" +
          encodeURIComponent(origen) +
          "/" +
          encodeURIComponent(id) +
          "/" +
          accion,
        { metodo: "PATCH" }
      );
      await cargar(true, true);
    } catch (error) {
      console.error("No se pudo actualizar la notificación.", error);
      estado.textContent =
        error.message ||
        "No se pudo actualizar la notificación. Intente de nuevo.";
      reintentar.hidden = false;
    } finally {
      cargando = false;
      actualizarAcciones();
    }
  }

  async function descargarExcelReposicion(boton) {
    if (cargando || boton.disabled) return;
    var id = boton.dataset.descargarReposicion;
    boton.dataset.descargando = "true";
    boton.disabled = true;
    boton.setAttribute("aria-busy", "true");
    boton.textContent = "Preparando Excel…";
    try {
      await window.Fipca.descargarXlsx(
        "/api/v1/alertas-reposicion/notificaciones/" +
          encodeURIComponent(id) +
          "/xlsx",
        "sugerencias-reposicion-" + id + ".xlsx"
      );
    } catch (error) {
      console.error("No se pudo descargar el Excel de reposición.", error);
      await window.Fipca.aviso(
        null,
        error.message || "No se pudo descargar el Excel. Intente de nuevo.",
        "error"
      );
    } finally {
      delete boton.dataset.descargando;
      boton.disabled = cargando;
      boton.removeAttribute("aria-busy");
      boton.textContent = "Descargar en Excel";
    }
  }

  async function cambiarSeleccion(accion) {
    if (cargando || seleccionadas.size === 0) return;
    var referencias = Array.from(seleccionadas).map(function (id) {
      var partes = id.split(":");
      return {
        origen: partes[0],
        id_notificacion: Number(partes[1]),
      };
    });
    cargando = true;
    actualizarAcciones();
    try {
      await window.Fipca.pedir(
        "/api/v1/notificaciones/centro/" +
          (accion === "leer" ? "leidas" : "completadas"),
        {
          metodo: "PATCH",
          cuerpo: { notificaciones: referencias },
        }
      );
      await cargar(true, true);
    } catch (error) {
      console.error("No se pudo actualizar la selección.", error);
      estado.textContent =
        error.message || "No se pudo actualizar la selección. Intente de nuevo.";
      reintentar.hidden = false;
    } finally {
      cargando = false;
      actualizarAcciones();
    }
  }

  raiz.addEventListener("click", function (evento) {
    var objetivo = evento.target;
    if (!(objetivo instanceof Element)) return;

    var botonVista = objetivo.closest("[data-vista]");
    if (botonVista) {
      vista = botonVista.dataset.vista;
      motivo = "";
      actualizarNavegacion();
      cargar(true);
      return;
    }

    var botonMotivo = objetivo.closest("[data-motivo]");
    if (botonMotivo) {
      vista = "bandeja";
      motivo = botonMotivo.dataset.motivo;
      actualizarNavegacion();
      cargar(true);
      return;
    }

    var botonDescargar = objetivo.closest("[data-descargar-reposicion]");
    if (botonDescargar) {
      descargarExcelReposicion(botonDescargar);
      return;
    }

    var botonFila = objetivo.closest("[data-accion]");
    if (botonFila) {
      cambiarUna(
        botonFila.dataset.origen,
        botonFila.dataset.id,
        botonFila.dataset.accion,
        botonFila
      );
      return;
    }

    var botonDetalleReposicion = objetivo.closest(
      "[data-detalle-reposicion-toggle]"
    );
    if (botonDetalleReposicion) {
      var panelDetalle = document.getElementById(
        botonDetalleReposicion.getAttribute("aria-controls")
      );
      if (!panelDetalle) return;
      var expandido =
        botonDetalleReposicion.getAttribute("aria-expanded") === "true";
      botonDetalleReposicion.setAttribute(
        "aria-expanded",
        String(!expandido)
      );
      botonDetalleReposicion.setAttribute(
        "aria-label",
        (expandido ? "Ver detalles de " : "Ocultar detalles de ") +
          botonDetalleReposicion.dataset.detalleReposicionTitulo
      );
      botonDetalleReposicion.textContent = expandido ? "Ver más" : "Ver menos";
      panelDetalle.hidden = expandido;
      return;
    }

    if (objetivo.closest("[data-reintentar]")) {
      cargar(true);
      return;
    }

    if (objetivo.closest("[data-seleccionar-todo]")) {
      var todas = notificaciones.every(function (notificacion) {
        return seleccionadas.has(clave(notificacion));
      });
      notificaciones.forEach(function (notificacion) {
        if (todas) seleccionadas.delete(clave(notificacion));
        else seleccionadas.add(clave(notificacion));
      });
      renderizar();
      return;
    }

    if (objetivo.closest("[data-completar-seleccion]")) {
      cambiarSeleccion("completar");
      return;
    }

    if (objetivo.closest("[data-leer-seleccion]")) {
      cambiarSeleccion("leer");
      return;
    }

    if (objetivo.closest("[data-cargar-mas]")) cargar(false);
  });

  raiz.addEventListener("change", function (evento) {
    var objetivo = evento.target;
    if (!(objetivo instanceof HTMLInputElement)) return;
    if (objetivo.matches("[data-solo-no-leidas]")) {
      cargar(true);
      return;
    }
    if (objetivo.matches("[data-seleccion]")) {
      var id = objetivo.dataset.origen + ":" + objetivo.dataset.id;
      if (objetivo.checked) seleccionadas.add(id);
      else seleccionadas.delete(id);
      actualizarAcciones();
    }
  });

  actualizarNavegacion();
  cargar(true);
})();
