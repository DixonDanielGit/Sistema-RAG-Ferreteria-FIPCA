/* Buscador comercial (RF-03): consulta local a PostgreSQL.
   No hay IA en esta vista: el servidor responde con Full-Text Search y aqui
   solo se pintan los productos con textContent, nunca con HTML, para que un
   nombre raro del catalogo se muestre como texto y jamas se ejecute. */
(function () {
  "use strict";

  var MINIMO_BUSQUEDA = 1;
  var RETRASO_MS = 350;
  var LIMITE = 10;

  var formulario = document.getElementById("form-buscador");
  var entrada = document.getElementById("consulta-buscador");
  var entradaProveedor = document.getElementById("proveedor-buscador");
  var botonLimpiar = document.getElementById("boton-limpiar-filtros");
  if (!formulario || !entrada || !entradaProveedor) return;

  var contenedorHistorial = document.getElementById("contenedor-historial-buscador");
  var panelHistorialProducto = document.getElementById(
    "panel-historial-producto"
  );
  var panelHistorialProveedor = document.getElementById(
    "panel-historial-proveedor"
  );
  var listaHistorialProducto = document.getElementById(
    "lista-historial-producto"
  );
  var listaHistorialProveedor = document.getElementById(
    "lista-historial-proveedor"
  );
  var vacioHistorialProducto = document.getElementById(
    "vacio-historial-producto"
  );
  var vacioHistorialProveedor = document.getElementById(
    "vacio-historial-proveedor"
  );
  var estadoHistorial = document.getElementById("estado-historial-buscador");
  var botonesBorrarHistorial = document.querySelectorAll(
    "[data-borrar-historial]"
  );
  var error = document.getElementById("error-buscador");
  var resumen = document.getElementById("resumen-buscador");
  var contenedor = document.getElementById("contenedor-resultados");
  var filas = document.getElementById("filas-buscador");
  var tarjetas = document.getElementById("tarjetas-buscador");
  var ordenMovil = document.getElementById("orden-movil-buscador");
  var vacio = document.getElementById("buscador-vacio");
  var tituloVacio = document.getElementById("titulo-vacio-buscador");
  var textoVacio = document.getElementById("texto-vacio-buscador");
  var cargando = document.getElementById("cargando-buscador");
  var botonCatalogo = document.getElementById("boton-ver-catalogo");
  var paginacion = document.getElementById("paginacion-catalogo");
  var anteriorCatalogo = document.getElementById("pagina-anterior-catalogo");
  var siguienteCatalogo = document.getElementById("pagina-siguiente-catalogo");
  var estadoPaginacion = document.getElementById("estado-paginacion-catalogo");
  var limiteResultados = document.getElementById("limite-resultados-buscador");
  if (limiteResultados) {
    LIMITE = Number(limiteResultados.value) || LIMITE;
  }
  var dialogoDetalle = document.getElementById("dialogo-detalle-producto");
  var cerrarDetalle = document.getElementById("cerrar-detalle-producto");
  var estadoDetalle = document.getElementById("estado-detalle-producto");
  var errorDetalle = document.getElementById("error-detalle-producto");
  var contenidoDetalle = document.getElementById("contenido-detalle-producto");
  var tituloDetalle = document.getElementById("titulo-detalle-producto");
  var datosProducto = document.getElementById("datos-detalle-producto");
  var datosProveedor = document.getElementById("datos-detalle-proveedor");
  var datosCatalogo = document.getElementById("datos-detalle-catalogo");
  var ofertasProducto = document.getElementById("ofertas-detalle-producto");
  var observacionProducto = document.getElementById("observacion-producto");
  var observacionCatalogo = document.getElementById("observacion-catalogo");
  var ayudaObservacionCatalogo = document.getElementById(
    "ayuda-observacion-catalogo"
  );
  var origenCatalogo = document.getElementById("origen-catalogo");
  var botonVerOrigen = document.getElementById("boton-ver-origen");
  var descargarOrigen = document.getElementById("descargar-origen");
  var origenAviso = document.getElementById("origen-aviso");

  var tituloInicial = tituloVacio ? tituloVacio.textContent.trim() : "";
  var textoInicial = textoVacio ? textoVacio.textContent.trim() : "";

  var temporizador = null;
  var paginaActual = 1;
  var totalActual = 0;
  var modoCatalogo = false;
  var ordenarPor = null;
  var direccionOrden = "asc";
  var solicitudDetalle = 0;
  var detalleActual = null;
  var historialBusquedas = [];
  var historialCargado = false;
  var historialActivo = null;
  var revisionHistorial = 0;
  /* Tipo del catalogo de origen que se va a abrir (pdf/xlsx). */
  var origenTipo = null;
  /* Numero de peticion: si llega una respuesta de una consulta que ya no es
     la vigente, se descarta y no pisa los resultados actuales. */
  var peticion = 0;

  function mostrar(nodo) {
    if (nodo) nodo.hidden = false;
  }

  function ocultar(nodo) {
    if (nodo) nodo.hidden = true;
  }

  function claveHistorial(consulta) {
    return String(consulta || "")
      .normalize("NFC")
      .trim()
      .replace(/\s+/g, " ")
      .toLocaleLowerCase();
  }

  function etiquetaFiltros(producto, proveedor) {
    if (producto && proveedor) {
      return "Producto: " + producto + " | Proveedor: " + proveedor;
    }
    if (producto) return "Producto: " + producto;
    return "Proveedor: " + proveedor;
  }

  function filtrosDeHistorial(consulta) {
    var prefijoProducto = "Producto: ";
    var prefijoProveedor = "Proveedor: ";
    var separador = " | Proveedor: ";
    if (consulta.indexOf(prefijoProducto) === 0) {
      var texto = consulta.slice(prefijoProducto.length);
      var posicionProveedor = texto.lastIndexOf(separador);
      if (posicionProveedor >= 0) {
        return {
          producto: texto.slice(0, posicionProveedor),
          proveedor: texto.slice(posicionProveedor + separador.length),
        };
      }
      return { producto: texto, proveedor: "" };
    }
    if (consulta.indexOf(prefijoProveedor) === 0) {
      return {
        producto: "",
        proveedor: consulta.slice(prefijoProveedor.length),
      };
    }
    return { producto: consulta, proveedor: "" };
  }

  function mostrarEstadoHistorial(mensaje, tipo) {
    if (!estadoHistorial) return;
    estadoHistorial.textContent = mensaje || "";
    estadoHistorial.dataset.tipo = tipo || "";
    estadoHistorial.hidden = !mensaje;
  }

  function obtenerEntradasHistorial(tipo) {
    var entradaActiva = tipo === "producto" ? entrada : entradaProveedor;
    var filtro = claveHistorial(entradaActiva.value);
    var coincidencias = [];
    var claves = Object.create(null);
    var total = 0;

    historialBusquedas.forEach(function (consulta) {
      var filtros = filtrosDeHistorial(consulta);
      var valor = tipo === "producto" ? filtros.producto : filtros.proveedor;
      var clave = claveHistorial(valor);
      if (!clave) return;
      total += 1;
      if (filtro && !clave.includes(filtro)) return;
      if (claves[clave]) return;
      claves[clave] = true;
      coincidencias.push({ consulta: consulta, valor: valor });
    });

    return { total: total, coincidencias: coincidencias };
  }

  function renderizarHistorial(tipo, panel, lista, vacio) {
    if (!panel || !lista) return false;

    var datos = obtenerEntradasHistorial(tipo);
    lista.replaceChildren();
    datos.coincidencias.forEach(function (entradaHistorial) {
      var fila = document.createElement("li");
      var opcion = document.createElement("button");
      opcion.className = "buscador__historial-opcion";
      opcion.type = "button";
      opcion.dataset.busquedaHistorial = entradaHistorial.consulta;
      opcion.dataset.filtroHistorial = tipo;
      opcion.textContent = entradaHistorial.valor;
      opcion.setAttribute(
        "aria-label",
        "Usar " +
          entradaHistorial.valor +
          " como filtro de " +
          (tipo === "producto" ? "producto" : "proveedor")
      );
      fila.appendChild(opcion);
      lista.appendChild(fila);
    });

    if (vacio) {
      vacio.textContent =
        "No hay búsquedas de " +
        (tipo === "producto" ? "productos" : "proveedores") +
        " que coincidan.";
      vacio.hidden = datos.coincidencias.length > 0;
    }

    var visible =
      historialActivo === tipo && historialCargado && datos.total > 0;
    panel.hidden = !visible;
    return visible;
  }

  function actualizarPanelHistorial() {
    var productoVisible = renderizarHistorial(
      "producto",
      panelHistorialProducto,
      listaHistorialProducto,
      vacioHistorialProducto
    );
    var proveedorVisible = renderizarHistorial(
      "proveedor",
      panelHistorialProveedor,
      listaHistorialProveedor,
      vacioHistorialProveedor
    );
    entrada.setAttribute("aria-expanded", productoVisible ? "true" : "false");
    entradaProveedor.setAttribute(
      "aria-expanded",
      proveedorVisible ? "true" : "false"
    );
  }

  function actualizarHistorialLocal(consulta, guardado) {
    if (guardado === false) {
      mostrarEstadoHistorial(
        "La búsqueda se completó, pero no se pudo guardar en el historial.",
        "error"
      );
      return;
    }

    var texto = String(consulta || "")
      .trim()
      .replace(/\s+/g, " ");
    var clave = claveHistorial(texto);
    if (!clave) return;

    historialBusquedas = historialBusquedas.filter(function (anterior) {
      return claveHistorial(anterior) !== clave;
    });
    historialBusquedas.unshift(texto);
    historialBusquedas = historialBusquedas.slice(0, 50);
    revisionHistorial += 1;
    historialCargado = true;
    mostrarEstadoHistorial("");
    actualizarPanelHistorial();
  }

  function cargarHistorial() {
    var revision = revisionHistorial;
    Fipca.pedir("/api/v1/inventario/busqueda/historial")
      .then(function (consultas) {
        if (revision !== revisionHistorial) return;
        if (
          !Array.isArray(consultas) ||
          consultas.some(function (consulta) {
            return typeof consulta !== "string";
          })
        ) {
          throw new Error("El servidor devolvió un historial inválido.");
        }
        historialBusquedas = consultas.slice(0, 50);
        historialCargado = true;
        actualizarPanelHistorial();
      })
      .catch(function (falla) {
        if (revision !== revisionHistorial) return;
        historialCargado = true;
        mostrarEstadoHistorial(
          "No se pudo cargar el historial. " + falla.message,
          "error"
        );
        actualizarPanelHistorial();
      });
  }

  async function borrarHistorial() {
    var entradaRetorno =
      historialActivo === "proveedor" ? entradaProveedor : entrada;
    if (!window.Swal || typeof window.Swal.fire !== "function") {
      mostrarEstadoHistorial(
        "No se pudo cargar la confirmación para borrar el historial.",
        "error"
      );
      return;
    }

    var confirmacion = await window.Swal.fire({
      icon: "warning",
      title: "¿Borrar el historial?",
      text: "Se eliminarán las búsquedas recientes guardadas en tu cuenta.",
      showCancelButton: true,
      confirmButtonText: "Borrar historial",
      cancelButtonText: "Cancelar",
      reverseButtons: true,
      buttonsStyling: false,
      customClass: {
        popup: "fipca-alerta",
        confirmButton: "btn-fipca",
        cancelButton: "btn-fipca btn-fipca--fantasma",
        actions: "fipca-alerta__acciones",
      },
    });
    if (!confirmacion.isConfirmed) return;

    botonesBorrarHistorial.forEach(function (boton) {
      boton.disabled = true;
    });
    try {
      await Fipca.pedir("/api/v1/inventario/busqueda/historial", {
        metodo: "DELETE",
      });
      historialBusquedas = [];
      historialCargado = true;
      revisionHistorial += 1;
      historialActivo = null;
      actualizarPanelHistorial();
      mostrarEstadoHistorial("Se borró el historial de búsquedas.", "exito");
      entradaRetorno.focus();
    } catch (falla) {
      mostrarEstadoHistorial(
        "No se pudo borrar el historial. " + falla.message,
        "error"
      );
    } finally {
      botonesBorrarHistorial.forEach(function (boton) {
        boton.disabled = false;
      });
    }
  }

  function mostrarError(mensaje) {
    if (!error) return;
    if (!mensaje) {
      error.textContent = "";
      error.hidden = true;
      return;
    }
    error.textContent = mensaje;
    error.hidden = false;
  }

  /* Traduce los estados tecnicos a instrucciones utiles; los mensajes que
     llegan del servidor se muestran tal cual, como en el resto del sistema. */
  function motivoDeFallo(falla) {
    if (falla && falla.estado === 403) {
      return "La sesión cambió o la página quedó desactualizada. Recargue e intente de nuevo.";
    }
    if (falla && falla.estado === 429) {
      return "Se enviaron demasiadas consultas seguidas. Espere un momento antes de reintentar.";
    }
    return (
      (falla && falla.message) || "No se pudo consultar el catálogo. Intente de nuevo."
    );
  }

  function fijarVacio(titulo, texto) {
    if (tituloVacio) tituloVacio.textContent = titulo;
    if (textoVacio) textoVacio.textContent = texto;
    mostrar(vacio);
    ocultar(contenedor);
  }

  function mostrarReposo() {
    ocultar(cargando);
    ocultar(resumen);
    ocultar(paginacion);
    modoCatalogo = false;
    if (botonCatalogo) botonCatalogo.disabled = false;
    mostrarError("");
    fijarVacio(tituloInicial, textoInicial);
  }

  function formatearPrecio(valor, moneda) {
    var codigo = moneda || "USD";
    var cantidad = Number(valor);
    if (isNaN(cantidad)) cantidad = 0;
    try {
      return new Intl.NumberFormat("es-VE", {
        style: "currency",
        currency: codigo,
        minimumFractionDigits: 2,
      }).format(cantidad);
    } catch (falla) {
      return cantidad.toFixed(2) + " " + codigo;
    }
  }

  // Muestra el precio sin IVA y, cuando el catalogo lo permite, tambien el
  // precio con IVA. Si el catalogo aclara que no incluye IVA, solo se muestra
  // el precio sin IVA (el backend manda precio_con_iva en null).
  function preciosProducto(producto) {
    var sinIva = producto.precio_sin_iva;
    if (sinIva === null || sinIva === undefined) {
      sinIva = producto.precio;
    }
    var partes = ["Sin IVA " + formatearPrecio(sinIva, producto.moneda)];
    if (producto.precio_con_iva !== null && producto.precio_con_iva !== undefined) {
      partes.push("Con IVA " + formatearPrecio(producto.precio_con_iva, producto.moneda));
    }
    return partes.join(" · ");
  }

  function resumenDe(datos, milisegundos) {
    var total = Number(datos.total) || 0;
    var texto =
      total === 1
        ? "1 producto encontrado"
        : total + " productos encontrados";
    texto += " en " + milisegundos + " ms.";
    return texto;
  }

  function crearCelda(clase) {
    var celda = document.createElement("td");
    if (clase) celda.className = clase;
    return celda;
  }

  function agregarDetalle(contenedor, clases, texto) {
    if (!texto) return;
    var nodo = document.createElement("span");
    nodo.className = clases;
    nodo.textContent = texto;
    contenedor.appendChild(nodo);
  }

  function contactoProveedor(producto) {
    var telefono =
      producto.proveedor_telefono_vendedor || producto.proveedor_telefono;
    return telefono ? "Tel.: " + telefono : "";
  }

  function agregarCampo(lista, etiqueta, valor) {
    if (valor === null || valor === undefined || valor === "") return;
    var termino = document.createElement("dt");
    termino.textContent = etiqueta;
    var definicion = document.createElement("dd");
    definicion.textContent = String(valor);
    lista.appendChild(termino);
    lista.appendChild(definicion);
  }

  function fechaLocal(valor, soloFecha) {
    if (!valor) return "No registrado";
    var fecha;
    if (soloFecha && /^\d{4}-\d{2}-\d{2}$/.test(valor)) {
      var partes = valor.split("-");
      fecha = new Date(Number(partes[0]), Number(partes[1]) - 1, Number(partes[2]));
    } else {
      fecha = new Date(valor);
    }
    if (isNaN(fecha.getTime())) return String(valor);
    return new Intl.DateTimeFormat("es-VE", {
      dateStyle: "medium",
      timeStyle: soloFecha ? undefined : "short",
    }).format(fecha);
  }

  function limpiarDetalle() {
    [
      datosProducto,
      datosProveedor,
      datosCatalogo,
      ofertasProducto,
      observacionProducto,
      observacionCatalogo,
    ].forEach(
      function (nodo) {
        if (nodo) nodo.replaceChildren();
      }
    );
    limpiarOrigen();
    detalleActual = null;
  }

  function renderizarDetalle(datos) {
    detalleActual = datos;
    var producto = datos.producto || {};
    if (tituloDetalle) tituloDetalle.textContent = producto.nombre || "Detalle del producto";
    agregarCampo(datosProducto, "Código", producto.codigo);
    agregarCampo(datosProducto, "Código interno", producto.codigo_interno);
    agregarCampo(datosProducto, "Marca", producto.marca);
    agregarCampo(datosProducto, "Categoría", producto.categoria);
    agregarCampo(datosProducto, "Descripción", producto.descripcion);
    agregarCampo(datosProducto, "Unidad", producto.unidad_medida);
    agregarCampo(datosProducto, "Presentación", producto.presentacion);
    agregarCampo(
      datosProducto,
      "Precio",
      preciosProducto(producto)
    );
    agregarCampo(datosProducto, "IVA", Number(producto.iva) + " %");
    agregarCampo(datosProducto, "Descuento", Number(producto.descuentos) + " %");
    agregarCampo(datosProducto, "Presentación", producto.presentacion);
    agregarCampo(datosProducto, "Punto de reorden", producto.punto_reorden);
    agregarCampo(datosProducto, "Ubicación", producto.ubicacion);

    var proveedor = datos.proveedor;
    if (proveedor) {
      agregarCampo(datosProveedor, "Nombre", proveedor.nombre);
      agregarCampo(datosProveedor, "RIF", proveedor.rif);
      agregarCampo(datosProveedor, "Dirección", proveedor.direccion);
      agregarCampo(datosProveedor, "Teléfono", proveedor.telefono);
      agregarCampo(datosProveedor, "Correo", proveedor.correo);
      agregarCampo(datosProveedor, "Vendedor", proveedor.vendedor);
      agregarCampo(datosProveedor, "Teléfono del vendedor", proveedor.telefono_vendedor);
      agregarCampo(datosProveedor, "Correo del vendedor", proveedor.correo_vendedor);
      agregarCampo(datosProveedor, "Moneda", proveedor.moneda);
    } else {
      agregarCampo(datosProveedor, "Estado", "Sin proveedor registrado");
    }

    var catalogo = datos.catalogo;
    if (catalogo) {
      agregarCampo(datosCatalogo, "Archivo", catalogo.nombre);
      agregarCampo(datosCatalogo, "Formato", catalogo.tipo);
      agregarCampo(
        datosCatalogo,
        "Fecha de carga",
        fechaLocal(catalogo.fecha_de_subida, false)
      );
      agregarCampo(datosCatalogo, "Estado", catalogo.estado);
      agregarCampo(datosCatalogo, "Filas incorporadas", catalogo.filas_ok);
      agregarCampo(datosCatalogo, "Filas con error", catalogo.filas_error);
      agregarCampo(datosCatalogo, "Moneda", catalogo.moneda);
      agregarCampo(datosCatalogo, "Nota del proveedor", catalogo.nota_proveedor);
      agregarCampo(datosCatalogo, "Vendedor en la carga", catalogo.vendedor);
    } else {
      agregarCampo(datosCatalogo, "Estado", "No hay archivo de origen asociado");
    }
    renderizarObservacion(observacionProducto, {
      tipo: "producto",
      id: producto.id,
    });
    if (ayudaObservacionCatalogo) {
      ayudaObservacionCatalogo.hidden = !catalogo;
    }
    renderizarObservacion(observacionCatalogo, {
      tipo: "catalogo",
      id: catalogo && catalogo.id,
    });

    var ofertas = datos.ofertas || [];
    if (ofertas.length === 0) {
      var sinOfertas = document.createElement("p");
      sinOfertas.textContent = "No hay otras ofertas registradas.";
      ofertasProducto.appendChild(sinOfertas);
    } else {
      ofertas.forEach(function (oferta) {
        var articulo = document.createElement("article");
        articulo.className = "buscador__oferta";
        var nombre = document.createElement("h4");
        nombre.textContent = oferta.proveedor || "Proveedor";
        articulo.appendChild(nombre);
        var lista = document.createElement("dl");
        lista.className = "buscador__detalle-lista";
        agregarCampo(lista, "Código proveedor", oferta.codigo_proveedor);
        agregarCampo(lista, "Precio", formatearPrecio(oferta.precio, oferta.moneda));
        agregarCampo(lista, "Descuento", oferta.descuento);
        agregarCampo(lista, "Disponible", oferta.disponible === null ? null : oferta.disponible ? "Sí" : "No");
        agregarCampo(
          lista,
          "Cantidad disponible",
          oferta.cantidad_disponible_proveedor
        );
        agregarCampo(lista, "Cantidad mínima", oferta.cantidad_minima);
        agregarCampo(lista, "Plazo de entrega (días)", oferta.plazo_entrega_dias);
        agregarCampo(lista, "Política de ventas", oferta.politica_ventas);
        agregarCampo(lista, "Cotización", fechaLocal(oferta.fecha_cotizacion, true));
        agregarCampo(lista, "Catálogo", oferta.catalogo);
        articulo.appendChild(lista);
        // ofertasProducto.appendChild(articulo);
      });
    }
    prepararOrigen(datos);
  }

  function rutaObservacion(config) {
    var segmento =
      config.tipo === "producto" ? "productos/" : "catalogos/";
    return (
      "/api/v1/inventario/" +
      segmento +
      encodeURIComponent(config.id) +
      "/observacion"
    );
  }

  function valorObservacion(config) {
    if (!detalleActual) return null;
    return config.tipo === "producto"
      ? detalleActual.producto.observacion_comercial
      : detalleActual.catalogo && detalleActual.catalogo.observacion;
  }

  function detalleCorresponde(config) {
    if (!detalleActual) return false;
    return config.tipo === "producto"
      ? detalleActual.producto.id === config.id
      : Boolean(
          detalleActual.catalogo &&
            detalleActual.catalogo.id === config.id
        );
  }

  function fijarObservacion(config, valor) {
    if (!detalleCorresponde(config)) return;
    if (config.tipo === "producto") {
      detalleActual.producto.observacion_comercial = valor;
    } else if (detalleActual.catalogo) {
      detalleActual.catalogo.observacion = valor;
    }
  }

  function iconoObservacion(tipo) {
    var svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "1.8");
    svg.setAttribute("stroke-linecap", "round");
    svg.setAttribute("stroke-linejoin", "round");
    svg.setAttribute("aria-hidden", "true");
    var trazo = document.createElementNS("http://www.w3.org/2000/svg", "path");
    trazo.setAttribute(
      "d",
      tipo === "eliminar"
        ? "M4 7h16M10 11v6m4-6v6M5 7l1 13h12l1-13M9 7V4h6v3"
        : "M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L8 18l-4 1 1-4Z"
    );
    svg.appendChild(trazo);
    return svg;
  }

  function crearAccionObservacion(texto, tipo, clase) {
    var boton = document.createElement("button");
    boton.type = "button";
    boton.className = "btn-fipca btn-fipca--fantasma buscador__observacion-accion";
    if (clase) boton.classList.add(clase);
    boton.appendChild(iconoObservacion(tipo));
    var etiqueta = document.createElement("span");
    etiqueta.textContent = texto;
    boton.appendChild(etiqueta);
    return boton;
  }

  function renderizarObservacion(raiz, config, mensajeEstado, tipoEstado) {
    if (!raiz) return;
    raiz.replaceChildren();

    if (
      config.tipo === "catalogo" &&
      (!detalleActual || !detalleActual.catalogo)
    ) {
      var sinCatalogo = document.createElement("p");
      sinCatalogo.className = "buscador__observacion-vacia";
      sinCatalogo.textContent =
        "No hay un catálogo de origen asociado a este producto.";
      raiz.appendChild(sinCatalogo);
      return;
    }

    var observacion = valorObservacion(config);
    var fila = document.createElement("div");
    fila.className = "buscador__observacion-fila";
    var texto = document.createElement("p");
    texto.className = observacion
      ? "buscador__observacion-texto"
      : "buscador__observacion-vacia";
    texto.textContent =
      observacion ||
      (config.tipo === "catalogo"
        ? "No hay una observación para este catálogo."
        : "No hay una observación para este producto.");
    fila.appendChild(texto);

    var acciones = document.createElement("div");
    acciones.className = "buscador__observacion-acciones";
    var editar = crearAccionObservacion(
      observacion ? "Editar" : "Agregar observación",
      "editar"
    );
    editar.setAttribute(
      "aria-label",
      (observacion ? "Editar" : "Agregar") +
        " observación " +
        (config.tipo === "catalogo" ? "del catálogo" : "del producto")
    );
    editar.addEventListener("click", function () {
      editarObservacion(raiz, config);
    });
    acciones.appendChild(editar);

    if (config.tipo === "producto" && observacion) {
      var eliminar = crearAccionObservacion(
        "Eliminar",
        "eliminar",
        "buscador__observacion-eliminar"
      );
      eliminar.setAttribute("aria-label", "Eliminar observación del producto");
      eliminar.addEventListener("click", function () {
        eliminarObservacionProducto(raiz, config, eliminar);
      });
      acciones.appendChild(eliminar);
    }
    fila.appendChild(acciones);
    raiz.appendChild(fila);

    if (mensajeEstado) {
      var estado = document.createElement("p");
      estado.className =
        tipoEstado === "error"
          ? "buscador__observacion-estado buscador__observacion-estado--error"
          : "buscador__observacion-estado";
      estado.setAttribute("role", tipoEstado === "error" ? "alert" : "status");
      estado.textContent = mensajeEstado;
      raiz.appendChild(estado);
    }
  }

  function editarObservacion(raiz, config) {
    var form = document.createElement("form");
    form.className = "buscador__observacion-formulario";

    var etiqueta = document.createElement("label");
    etiqueta.className = "fipca-campo__etiqueta";
    etiqueta.htmlFor = "editor-observacion-" + config.tipo;
    etiqueta.textContent =
      config.tipo === "catalogo"
        ? "Observación compartida del catálogo"
        : "Observación del producto";

    var area = document.createElement("textarea");
    area.className = "fipca-campo__control buscador__observacion-editor";
    area.id = etiqueta.htmlFor;
    area.maxLength = 4000;
    area.rows = 3;
    area.value = valorObservacion(config) || "";
    area.placeholder =
      "Ej.: descuento acordado para cliente frecuente";
    area.setAttribute(
      "aria-describedby",
      "ayuda-observacion-" + config.tipo
    );
    var ayuda = document.createElement("p");
    ayuda.className = "fipca-campo__ayuda";
    ayuda.id = "ayuda-observacion-" + config.tipo;
    ayuda.textContent =
      config.tipo === "catalogo"
        ? "Esta nota se verá en todos los productos de este catálogo. Déjela vacía para quitarla."
        : "La nota solo se mostrará en la ficha de este producto.";

    var error = document.createElement("p");
    error.className = "buscador__observacion-estado buscador__observacion-estado--error";
    error.setAttribute("role", "alert");
    error.hidden = true;
    area.addEventListener("input", function () {
      area.removeAttribute("aria-invalid");
      error.hidden = true;
    });

    var acciones = document.createElement("div");
    acciones.className = "buscador__observacion-acciones";
    var guardar = document.createElement("button");
    guardar.className = "btn-fipca";
    guardar.type = "submit";
    guardar.textContent = "Guardar observación";
    var cancelar = document.createElement("button");
    cancelar.className = "btn-fipca btn-fipca--fantasma";
    cancelar.type = "button";
    cancelar.textContent = "Cancelar";
    cancelar.addEventListener("click", function () {
      renderizarObservacion(raiz, config);
    });
    acciones.appendChild(guardar);
    acciones.appendChild(cancelar);

    form.appendChild(etiqueta);
    form.appendChild(area);
    form.appendChild(ayuda);
    form.appendChild(error);
    form.appendChild(acciones);
    form.addEventListener("submit", function (evento) {
      evento.preventDefault();
      var valor = area.value.trim();
      if (config.tipo === "producto" && !valor) {
        area.setAttribute("aria-invalid", "true");
        error.textContent =
          "Escriba una observación o use Eliminar para quitar la existente.";
        error.hidden = false;
        area.focus();
        return;
      }

      guardar.disabled = true;
      cancelar.disabled = true;
      guardar.textContent = "Guardando…";
      error.hidden = true;
      Fipca.pedir(rutaObservacion(config), {
        metodo: "PATCH",
        cuerpo: { observacion: valor || null },
      })
        .then(function (respuesta) {
          if (!detalleCorresponde(config)) return;
          fijarObservacion(config, respuesta.observacion);
          renderizarObservacion(raiz, config, "Observación guardada.");
        })
        .catch(function (falla) {
          if (!detalleCorresponde(config)) return;
          guardar.disabled = false;
          cancelar.disabled = false;
          guardar.textContent = "Guardar observación";
          error.textContent = motivoDeFallo(falla);
          error.hidden = false;
        });
    });

    raiz.replaceChildren(form);
    area.focus();
  }

  async function eliminarObservacionProducto(raiz, config, boton) {
    var confirmar = false;
    if (window.Swal && window.Swal.fire) {
      var respuesta = await window.Swal.fire({
        icon: "warning",
        title: "¿Eliminar la observación?",
        text: "Esta acción quitará la nota particular de este producto.",
        showCancelButton: true,
        confirmButtonText: "Eliminar observación",
        cancelButtonText: "Conservar",
        reverseButtons: true,
        focusCancel: true,
        buttonsStyling: false,
        customClass: {
          popup: "fipca-alerta",
          confirmButton: "btn-fipca",
          cancelButton: "btn-fipca btn-fipca--fantasma",
          actions: "fipca-alerta__acciones",
        },
      });
      confirmar = respuesta.isConfirmed;
    } else if (window.confirm) {
      confirmar = window.confirm("¿Eliminar la observación de este producto?");
    }
    if (!confirmar) return;

    boton.disabled = true;
    var etiqueta = boton.querySelector("span");
    if (etiqueta) etiqueta.textContent = "Eliminando…";
    try {
      await Fipca.pedir(rutaObservacion(config), { metodo: "DELETE" });
      if (!detalleCorresponde(config)) return;
      fijarObservacion(config, null);
      renderizarObservacion(raiz, config, "Observación eliminada.");
    } catch (falla) {
      if (!detalleCorresponde(config)) return;
      renderizarObservacion(
        raiz,
        config,
        motivoDeFallo(falla),
        "error"
      );
    }
  }

  /* Ver en el catalogo: PDF y Excel se abren en una pestana nueva, no dentro
     del dialogo (incrustados se ven muy pequenos). El PDF va al visor PDF.js
     servido por la aplicacion, posicionado en la pagina del producto y con el
     codigo resaltado; el Excel va a la pagina del visor, que pinta la ventana
     de filas con el producto resaltado. Solo se ofrece a quien puede cargar
     catalogos (el bloque ni se renderiza sin ese permiso) y cuando el
     original esta disponible. */
  function origenSoportado(catalogo) {
    if (!catalogo || !catalogo.original_disponible) return false;
    var tipo = String(catalogo.tipo || "").toLowerCase();
    return tipo === "pdf" || tipo === "xlsx";
  }

  /* Visor PDF.js local (Apache-2.0, en app/static/vendor/pdfjs). El visor
     nativo solo respeta #page/#search en Firefox; con PDF.js el PDF se
     dibuja y se busca igual en Chrome, Edge, Opera GX y Firefox. El original
     se pide al mismo origen, asi que la cookie de sesion viaja sola. */
  var VISOR_PDF = "/static/vendor/pdfjs/web/viewer.html";

  function urlDelOriginal(catalogo) {
    return (
      "/api/v1/inventario/archivos/" +
      encodeURIComponent(catalogo.id) +
      "/contenido"
    );
  }

  function urlVerEnCatalogo(producto, catalogo) {
    if (String(catalogo.tipo || "").toLowerCase() === "xlsx") {
      return "/catalogo/" + encodeURIComponent(producto.id);
    }
    var origen = producto.origen_ubicacion || {};
    var pagina = Number(origen.pagina);
    var fragmento = pagina > 0 ? "#page=" + pagina : "";
    if (origen.texto_ancla) {
      fragmento +=
        (fragmento ? "&" : "#") +
        "search=" +
        encodeURIComponent(origen.texto_ancla);
    }
    /* El visor espera el PDF en ?file=; el fragmento #page/#search lo
       interpreta el propio visor, no el navegador. */
    return (
      VISOR_PDF +
      "?file=" +
      encodeURIComponent(urlDelOriginal(catalogo)) +
      fragmento
    );
  }

  function limpiarOrigen() {
    origenTipo = null;
    if (botonVerOrigen) {
      botonVerOrigen.hidden = true;
      botonVerOrigen.setAttribute("href", "#");
    }
    if (descargarOrigen) {
      descargarOrigen.hidden = true;
      descargarOrigen.setAttribute("href", "#");
    }
    if (origenAviso) {
      origenAviso.textContent = "";
      origenAviso.hidden = true;
    }
    if (origenCatalogo) origenCatalogo.hidden = true;
  }

  function prepararOrigen(datos) {
    limpiarOrigen();
    if (!origenCatalogo) return;
    var catalogo = datos && datos.catalogo;
    if (!origenSoportado(catalogo)) return;
    var producto = (datos && datos.producto) || {};
    origenTipo = String(catalogo.tipo || "").toLowerCase();
    origenCatalogo.hidden = false;
    if (botonVerOrigen) {
      botonVerOrigen.setAttribute("href", urlVerEnCatalogo(producto, catalogo));
      mostrar(botonVerOrigen);
    }
    if (descargarOrigen) {
      descargarOrigen.setAttribute(
        "href",
        urlDelOriginal(catalogo) + "?descarga=1"
      );
      mostrar(descargarOrigen);
    }
    if (origenAviso) {
      origenAviso.textContent =
        origenTipo === "pdf"
          ? "Se abre en una pestaña nueva, en la página del producto."
          : "Se abre en una pestaña nueva, con el producto resaltado.";
      mostrar(origenAviso);
    }
  }

  function mostrarDetalle(idProducto, nombre) {
    if (!dialogoDetalle) return;
    var solicitud = ++solicitudDetalle;
    limpiarDetalle();
    if (tituloDetalle) tituloDetalle.textContent = nombre || "Detalle del producto";
    if (errorDetalle) {
      errorDetalle.textContent = "";
      errorDetalle.hidden = true;
    }
    if (contenidoDetalle) contenidoDetalle.hidden = true;
    mostrar(estadoDetalle);
    if (!dialogoDetalle.open) dialogoDetalle.showModal();
    Fipca.pedir("/api/v1/inventario/productos/" + encodeURIComponent(idProducto))
      .then(function (datos) {
        if (solicitud !== solicitudDetalle || !dialogoDetalle.open) return;
        ocultar(estadoDetalle);
        renderizarDetalle(datos);
        mostrar(contenidoDetalle);
      })
      .catch(function (falla) {
        if (solicitud !== solicitudDetalle || !dialogoDetalle.open) return;
        ocultar(estadoDetalle);
        if (errorDetalle) {
          errorDetalle.textContent = motivoDeFallo(falla);
          mostrar(errorDetalle);
        }
      });
  }

  function filaProducto(producto) {
    var fila = document.createElement("tr");
    fila.dataset.productoId = String(producto.id);
    fila.tabIndex = 0;
    fila.setAttribute(
      "aria-label",
      "Ver detalle de " + (producto.nombre || "producto")
    );

    var codigo = crearCelda("buscador__codigo");
    if (producto.codigo) {
      var textoCodigo = document.createElement("code");
      textoCodigo.textContent = producto.codigo;
      codigo.appendChild(textoCodigo);
    }
    fila.appendChild(codigo);

    var celdaProducto = crearCelda("buscador__producto");
    var nombre = document.createElement("strong");
    nombre.className = "buscador__nombre";
    nombre.textContent = producto.nombre || "Sin nombre registrado";
    celdaProducto.appendChild(nombre);
    agregarDetalle(
      celdaProducto,
      "buscador__detalle",
      [producto.marca, producto.categoria, producto.presentacion]
        .filter(Boolean)
        .join(" · ")
    );
    // agregarDetalle(
    //   celdaProducto,
    //   "buscador__descripcion",
    //   producto.descripcion && producto.descripcion.length > 180
    //     ? producto.descripcion.slice(0, 179) + "…"
    //     : producto.descripcion
    // );

    agregarDetalle(celdaProducto, "buscador__descripcion", "");
    fila.appendChild(celdaProducto);

    var proveedor = crearCelda("buscador__proveedor");
    proveedor.appendChild(
      document.createTextNode(producto.proveedor || "Sin proveedor registrado")
    );
    agregarDetalle(proveedor, "buscador__contacto", contactoProveedor(producto));
    fila.appendChild(proveedor);

    var precio = crearCelda("buscador__precio");
    precio.appendChild(document.createTextNode(preciosProducto(producto)));
    if (Number(producto.iva) > 0) {
      agregarDetalle(precio, "buscador__impuesto", "IVA " + Number(producto.iva) + " %");
    }
    if (Number(producto.descuentos) > 0) {
      agregarDetalle(
        precio,
        "buscador__descuento",
        "Descuento " + Number(producto.descuentos) + " %"
      );
    }
    fila.appendChild(precio);

    return fila;
  }

  function tarjetaProducto(producto) {
    var nombre = producto.nombre || "Sin nombre registrado";
    var elemento = document.createElement("li");
    var boton = document.createElement("button");
    boton.className = "buscador__tarjeta";
    boton.type = "button";
    boton.dataset.productoId = String(producto.id);
    boton.setAttribute("aria-label", "Ver detalle de " + nombre);

    var cabecera = document.createElement("span");
    cabecera.className = "buscador__tarjeta-cabecera";
    var titulo = document.createElement("strong");
    titulo.className = "buscador__tarjeta-nombre";
    titulo.textContent = nombre;
    cabecera.appendChild(titulo);
    if (producto.codigo) {
      var codigo = document.createElement("code");
      codigo.className = "buscador__tarjeta-codigo";
      codigo.textContent = producto.codigo;
      cabecera.appendChild(codigo);
    }
    boton.appendChild(cabecera);

    var datos = document.createElement("span");
    datos.className = "buscador__tarjeta-datos";
    var precio = document.createElement("span");
    precio.className = "buscador__tarjeta-valor";
    var etiquetaPrecio = document.createElement("span");
    etiquetaPrecio.className = "buscador__tarjeta-etiqueta";
    etiquetaPrecio.textContent = "Precio";
    var valorPrecio = document.createElement("strong");
    valorPrecio.textContent = formatearPrecio(producto.precio, producto.moneda);
    precio.appendChild(etiquetaPrecio);
    precio.appendChild(valorPrecio);

    var stock = document.createElement("span");
    stock.className = "buscador__tarjeta-valor buscador__tarjeta-existencias";
    var etiquetaStock = document.createElement("span");
    etiquetaStock.className = "buscador__tarjeta-etiqueta";
    etiquetaStock.textContent = "Existencias";
    var existencias = Number(producto.stock);
    var valorStock = document.createElement("strong");
    valorStock.textContent = String(isNaN(existencias) ? 0 : existencias);
    valorStock.dataset.agotado =
      isNaN(existencias) || existencias <= 0 ? "1" : "";
    stock.appendChild(etiquetaStock);
    stock.appendChild(valorStock);
    datos.appendChild(precio);
    datos.appendChild(stock);
    boton.appendChild(datos);

    var proveedor = document.createElement("span");
    proveedor.className = "buscador__tarjeta-proveedor";
    var etiquetaProveedor = document.createElement("span");
    etiquetaProveedor.className = "buscador__tarjeta-etiqueta";
    etiquetaProveedor.textContent = "Proveedor";
    var nombreProveedor = document.createElement("span");
    nombreProveedor.textContent =
      producto.proveedor || "Sin proveedor registrado";
    proveedor.appendChild(etiquetaProveedor);
    proveedor.appendChild(nombreProveedor);
    agregarDetalle(proveedor, "buscador__contacto", contactoProveedor(producto));
    boton.appendChild(proveedor);

    elemento.appendChild(boton);
    return elemento;
  }

  function renderizarProductos(lista) {
    if (filas) {
      filas.replaceChildren();
      lista.forEach(function (producto) {
        filas.appendChild(filaProducto(producto));
      });
    }
    if (tarjetas) {
      tarjetas.replaceChildren();
      lista.forEach(function (producto) {
        tarjetas.appendChild(tarjetaProducto(producto));
      });
    }
  }

  function pintarResultados(datos, milisegundos) {
    modoCatalogo = false;
    var lista = datos.productos || [];
    paginaActual = datos.pagina;
    totalActual = datos.total;
    renderizarProductos(lista);
    mostrar(contenedor);
    ocultar(vacio);
    mostrar(resumen);
    resumen.textContent =
      resumenDe(datos, milisegundos) +
      " Página " +
      datos.pagina +
      " de " +
      Math.max(1, Math.ceil(datos.total / datos.limite)) +
      ".";
    pintarPaginacion(datos);
  }

  function pintarPaginacion(datos) {
    var paginas = Math.max(1, Math.ceil(datos.total / datos.limite));
    var inicio = (datos.pagina - 1) * datos.limite + 1;
    var fin = inicio + (datos.productos || []).length - 1;
    mostrar(paginacion);
    if (estadoPaginacion) {
      estadoPaginacion.textContent =
        "Página " +
        datos.pagina +
        " de " +
        paginas +
        " · " +
        inicio +
        "–" +
        fin +
        " de " +
        datos.total;
    }
    if (anteriorCatalogo) anteriorCatalogo.disabled = datos.pagina <= 1;
    if (siguienteCatalogo) siguienteCatalogo.disabled = datos.pagina >= paginas;
  }

  function pintarCatalogo(datos, milisegundos) {
    var lista = datos.productos || [];
    paginaActual = datos.pagina;
    totalActual = datos.total;
    renderizarProductos(lista);
    mostrar(resumen);

    if (datos.total === 0) {
      ocultar(contenedor);
      fijarVacio(
        "Catálogo sin productos activos",
        "Todavía no hay productos activos para mostrar."
      );
      resumen.textContent = "Total del catálogo: 0 productos.";
      ocultar(paginacion);
      return;
    }

    mostrar(contenedor);
    ocultar(vacio);
    var inicio = (datos.pagina - 1) * datos.limite + 1;
    var fin = inicio + lista.length - 1;
    resumen.textContent =
      "Total del catálogo: " +
      datos.total +
      " productos. Mostrando " +
      inicio +
      "–" +
      fin +
      " en " +
      milisegundos +
      " ms.";
    pintarPaginacion(datos);
  }

  function pintarSinCoincidencias(datos, milisegundos, consulta) {
    ocultar(contenedor);
    ocultar(paginacion);
    mostrar(resumen);
    resumen.textContent = resumenDe(datos, milisegundos);
    fijarVacio(
      "Sin coincidencias",
      "No hay productos en el catálogo que coincidan con «" +
        consulta +
        "». Revise la ortografía o pruebe con una palabra más corta, " +
        "por ejemplo el código o la marca."
    );
  }

  function parametrosOrden() {
    if (!ordenarPor) return "";
    return (
      "&ordenar_por=" +
      encodeURIComponent(ordenarPor) +
      "&direccion=" +
      encodeURIComponent(direccionOrden)
    );
  }

  function buscar(consulta, pagina, registrar, proveedor) {
    consulta = String(consulta || "").trim();
    proveedor =
      proveedor === undefined
        ? entradaProveedor.value.trim()
        : String(proveedor || "").trim();
    pagina = pagina || 1;
    var registrarEvento = registrar !== false;
    var criterio = etiquetaFiltros(consulta, proveedor);
    modoCatalogo = false;
    ocultar(paginacion);
    if (botonCatalogo) botonCatalogo.disabled = false;
    var numero = ++peticion;
    mostrarError("");
    mostrar(cargando);
    var inicio = Date.now();

    Fipca.pedir(
      "/api/v1/inventario/busqueda?limite=" +
        LIMITE +
        "&pagina=" +
        encodeURIComponent(pagina) +
        "&producto=" +
        encodeURIComponent(consulta) +
        "&proveedor=" +
        encodeURIComponent(proveedor) +
        "&registrar_historial_global=" +
        (registrarEvento ? "1" : "0") +
        parametrosOrden()
    )
      .then(function (datos) {
        if (numero !== peticion) {
          cargarHistorial();
          return;
        }
        ocultar(cargando);
        actualizarHistorialLocal(
          datos.consulta || criterio,
          datos.historial_guardado
        );
        var milisegundos = Math.max(1, Date.now() - inicio);
        if (!datos.productos || datos.productos.length === 0) {
          pintarSinCoincidencias(
            datos,
            milisegundos,
            datos.consulta || criterio
          );
          return;
        }
        pintarResultados(datos, milisegundos);
      })
      .catch(function (falla) {
        if (numero !== peticion) return;
        ocultar(cargando);
        mostrarError(motivoDeFallo(falla));
      });
  }

  function cargarPagina(pagina) {
    var numero = ++peticion;
    mostrarError("");
    mostrar(cargando);
    if (anteriorCatalogo) anteriorCatalogo.disabled = true;
    if (siguienteCatalogo) siguienteCatalogo.disabled = true;
    if (modoCatalogo && botonCatalogo) botonCatalogo.disabled = true;
    var inicio = Date.now();
    var consulta = entrada.value.trim();
    var proveedor = entradaProveedor.value.trim();
    var ruta = modoCatalogo
      ? "/api/v1/inventario/catalogo?limite=" +
        LIMITE +
        "&pagina=" +
        encodeURIComponent(pagina) +
        parametrosOrden()
      : "/api/v1/inventario/busqueda?limite=" +
        LIMITE +
        "&pagina=" +
        encodeURIComponent(pagina) +
        "&producto=" +
        encodeURIComponent(consulta) +
        "&proveedor=" +
        encodeURIComponent(proveedor) +
        "&registrar_historial_global=0" +
        parametrosOrden();

    Fipca.pedir(ruta)
      .then(function (datos) {
        if (numero !== peticion) return;
        ocultar(cargando);
        if (modoCatalogo) {
          if (botonCatalogo) botonCatalogo.disabled = false;
          pintarCatalogo(datos, Math.max(1, Date.now() - inicio));
        } else {
          actualizarHistorialLocal(
            datos.consulta || etiquetaFiltros(consulta, proveedor),
            datos.historial_guardado
          );
          if (datos.productos.length) {
            pintarResultados(datos, Math.max(1, Date.now() - inicio));
          } else {
            pintarSinCoincidencias(
              datos,
              Math.max(1, Date.now() - inicio),
              datos.consulta || etiquetaFiltros(consulta, proveedor)
            );
          }
        }
      })
      .catch(function (falla) {
        if (numero !== peticion) return;
        ocultar(cargando);
        if (modoCatalogo && botonCatalogo) botonCatalogo.disabled = false;
        if (anteriorCatalogo) anteriorCatalogo.disabled = paginaActual <= 1;
        if (siguienteCatalogo) {
          siguienteCatalogo.disabled =
            paginaActual >= Math.ceil(totalActual / LIMITE);
        }
        mostrarError(motivoDeFallo(falla));
      });
  }

  function actualizarOrdenVisual() {
    document.querySelectorAll("[data-ordenar-por]").forEach(function (boton) {
      var columna = boton.getAttribute("data-ordenar-por");
      var encabezado = boton.closest("th");
      var seleccionado = columna === ordenarPor;
      if (encabezado) {
        encabezado.setAttribute(
          "aria-sort",
          seleccionado
            ? direccionOrden === "asc"
              ? "ascending"
              : "descending"
            : "none"
        );
      }
      boton.setAttribute(
        "aria-label",
        "Ordenar por " +
          boton.getAttribute("data-etiqueta-orden") +
          " " +
          (seleccionado && direccionOrden === "asc" ? "descendente" : "ascendente")
      );
    });
    if (ordenMovil) {
      ordenMovil.value = ordenarPor
        ? ordenarPor + ":" + direccionOrden
        : "";
    }
  }

  function actualizarResultadosOrdenados() {
    actualizarOrdenVisual();
    if (modoCatalogo) {
      cargarPagina(1);
    } else if (entrada.value.trim() || entradaProveedor.value.trim()) {
      buscar(entrada.value.trim(), 1, false, entradaProveedor.value.trim());
    }
  }

  function ordenarResultados(columna) {
    cancelarPendiente();
    if (ordenarPor === columna) {
      direccionOrden = direccionOrden === "asc" ? "desc" : "asc";
    } else {
      ordenarPor = columna;
      direccionOrden = "asc";
    }
    actualizarResultadosOrdenados();
  }

  function cancelarPendiente() {
    if (temporizador) {
      clearTimeout(temporizador);
      temporizador = null;
    }
  }

  function programar() {
    cancelarPendiente();
    temporizador = setTimeout(function () {
      temporizador = null;
      buscar(entrada.value.trim(), 1, true, entradaProveedor.value.trim());
    }, RETRASO_MS);
  }

  entrada.addEventListener("focus", function () {
    historialActivo = "producto";
    actualizarPanelHistorial();
  });
  entradaProveedor.addEventListener("focus", function () {
    historialActivo = "proveedor";
    actualizarPanelHistorial();
  });

  if (contenedorHistorial) {
    contenedorHistorial.addEventListener("focusout", function (evento) {
      if (
        evento.relatedTarget &&
        contenedorHistorial.contains(evento.relatedTarget)
      ) {
        return;
      }
      window.setTimeout(function () {
        if (!contenedorHistorial.contains(document.activeElement)) {
          historialActivo = null;
          actualizarPanelHistorial();
        }
      }, 0);
    });

    contenedorHistorial.addEventListener("keydown", function (evento) {
      if (evento.key === "Escape") {
        var tipoActivo = historialActivo;
        historialActivo = null;
        actualizarPanelHistorial();
        if (evento.target !== entrada && evento.target !== entradaProveedor) {
          (tipoActivo === "proveedor" ? entradaProveedor : entrada).focus();
        }
        evento.preventDefault();
        return;
      }
      if (
        evento.key === "ArrowDown" &&
        (evento.target === entrada || evento.target === entradaProveedor)
      ) {
        var listaActiva =
          historialActivo === "proveedor"
            ? listaHistorialProveedor
            : listaHistorialProducto;
        var panelActivo =
          historialActivo === "proveedor"
            ? panelHistorialProveedor
            : panelHistorialProducto;
        var primeraOpcion = listaActiva
          ? listaActiva.querySelector("button")
          : null;
        if (panelActivo && !panelActivo.hidden && primeraOpcion) {
          primeraOpcion.focus();
          evento.preventDefault();
        }
      }
    });
  }

  function seleccionarHistorial(evento, lista, tipo) {
    if (!(evento.target instanceof Element)) return;
    var opcion = evento.target.closest("[data-busqueda-historial]");
    if (!opcion || !lista.contains(opcion)) return;
    var consulta = opcion.getAttribute("data-busqueda-historial");
    if (!consulta) return;
    var filtros = filtrosDeHistorial(consulta);
    if (tipo === "producto") {
      entrada.value = filtros.producto;
    } else {
      entradaProveedor.value = filtros.proveedor;
    }
    cancelarPendiente();
    modoCatalogo = false;
    ocultar(paginacion);
    if (botonCatalogo) botonCatalogo.disabled = false;
    buscar(entrada.value.trim(), 1, true, entradaProveedor.value.trim());
    (tipo === "producto" ? entrada : entradaProveedor).focus();
    historialActivo = null;
    actualizarPanelHistorial();
  }

  if (listaHistorialProducto) {
    listaHistorialProducto.addEventListener("click", function (evento) {
      seleccionarHistorial(evento, listaHistorialProducto, "producto");
    });
  }
  if (listaHistorialProveedor) {
    listaHistorialProveedor.addEventListener("click", function (evento) {
      seleccionarHistorial(evento, listaHistorialProveedor, "proveedor");
    });
  }

  botonesBorrarHistorial.forEach(function (boton) {
    boton.addEventListener("click", borrarHistorial);
  });

  function alCambiarFiltro() {
    var producto = entrada.value.trim();
    var proveedor = entradaProveedor.value.trim();
    cancelarPendiente();
    peticion += 1;
    modoCatalogo = false;
    actualizarPanelHistorial();
    ocultar(paginacion);
    if (botonCatalogo) botonCatalogo.disabled = false;
    if (producto.length < MINIMO_BUSQUEDA && !proveedor) {
      mostrarReposo();
      return;
    }
    programar();
  }

  entrada.addEventListener("input", alCambiarFiltro);
  entradaProveedor.addEventListener("input", alCambiarFiltro);

  formulario.addEventListener("submit", function (evento) {
    evento.preventDefault();
    var producto = entrada.value.trim();
    var proveedor = entradaProveedor.value.trim();
    if (producto.length < MINIMO_BUSQUEDA && !proveedor) {
      mostrarError("Escriba un producto o un proveedor para buscar.");
      entrada.focus();
      return;
    }
    cancelarPendiente();
    historialActivo = null;
    actualizarPanelHistorial();
    buscar(producto, 1, true, proveedor);
  });

  if (botonLimpiar) {
    botonLimpiar.addEventListener("click", function () {
      cancelarPendiente();
      peticion += 1;
      entrada.value = "";
      entradaProveedor.value = "";
      modoCatalogo = false;
      historialActivo = null;
      actualizarPanelHistorial();
      ocultar(paginacion);
      mostrarError("");
      mostrarReposo();
      entrada.focus();
    });
  }

  if (botonCatalogo) {
    botonCatalogo.addEventListener("click", function () {
      cancelarPendiente();
      entrada.value = "";
      entradaProveedor.value = "";
      modoCatalogo = true;
      cargarPagina(1);
    });
  }

  if (anteriorCatalogo) {
    anteriorCatalogo.addEventListener("click", function () {
      if (paginaActual > 1) {
        cargarPagina(paginaActual - 1);
      }
    });
  }

  if (siguienteCatalogo) {
    siguienteCatalogo.addEventListener("click", function () {
      if (paginaActual < Math.ceil(totalActual / LIMITE)) {
        cargarPagina(paginaActual + 1);
      }
    });
  }

  if (limiteResultados) {
    limiteResultados.addEventListener("change", function () {
      LIMITE = Number(limiteResultados.value);
      cancelarPendiente();
      if (modoCatalogo) {
        cargarPagina(1);
      } else if (entrada.value.trim() || entradaProveedor.value.trim()) {
        buscar(entrada.value.trim(), 1, false, entradaProveedor.value.trim());
      }
    });
  }

  document.querySelectorAll("[data-ordenar-por]").forEach(function (boton) {
    boton.addEventListener("click", function () {
      ordenarResultados(boton.getAttribute("data-ordenar-por"));
    });
  });
  if (ordenMovil) {
    ordenMovil.addEventListener("change", function () {
      var valor = ordenMovil.value.split(":");
      cancelarPendiente();
      ordenarPor = valor.length === 2 ? valor[0] : null;
      direccionOrden = valor.length === 2 ? valor[1] : "asc";
      actualizarResultadosOrdenados();
    });
  }
  actualizarOrdenVisual();
  cargarHistorial();

  document.querySelectorAll("[data-buscar]").forEach(function (atajo) {
    atajo.addEventListener("click", function () {
      entrada.value = atajo.getAttribute("data-buscar") || "";
      entradaProveedor.value = "";
      cancelarPendiente();
      modoCatalogo = false;
      ocultar(paginacion);
      if (botonCatalogo) botonCatalogo.disabled = false;
      buscar(entrada.value.trim());
      entrada.focus();
    });
  });

  /* Actualiza la tabla automaticamente cuando se elimina un catalogo desde
     el panel de fuentes (sin necesidad de hacer clic en "Ver todo"). */
  window.addEventListener("catalogoEliminado", function () {
    cancelarPendiente();
    if (modoCatalogo) {
      cargarPagina(paginaActual);
    } else if (entrada.value.trim() || entradaProveedor.value.trim()) {
      buscar(entrada.value.trim(), 1, false, entradaProveedor.value.trim());
    }
  });

  /* Cuando el panel de fuentes termina una ingesta, los productos nuevos ya
     estan en PostgreSQL: se repite la ultima consulta para que aparezcan sin
     recargar la pagina. */
  window.addEventListener("catalogoIngresado", function () {
    cancelarPendiente();
    if (modoCatalogo) {
      cargarPagina(paginaActual);
    } else if (entrada.value.trim() || entradaProveedor.value.trim()) {
      buscar(entrada.value.trim(), 1, false, entradaProveedor.value.trim());
    }
  });

  /* Sincroniza el estado accesible del boton que oculta el panel en
     escritorio. fuentes.js hace la alternancia y va cargado antes que este
     archivo, por lo que al llegar aqui el panel ya cambio de estado. */
  var alternar = document.getElementById("alternar-fuentes-pc");
  var panelFuentes = document.getElementById("panel-fuentes");
  if (alternar && panelFuentes) {
    alternar.addEventListener("click", function () {
      var visible = !panelFuentes.hidden;
      alternar.setAttribute("aria-expanded", String(visible));
      alternar.setAttribute(
        "aria-label",
        (visible ? "Ocultar" : "Mostrar") + " panel de fuentes"
      );
    });
  }


  if (filas) {
    filas.addEventListener("click", function (evento) {
      var fila = evento.target.closest("tr[data-producto-id]");
      if (fila && filas.contains(fila)) {
        mostrarDetalle(fila.dataset.productoId, fila.getAttribute("aria-label"));
      }
    });
    filas.addEventListener("keydown", function (evento) {
      if (
        (evento.key === "Enter" || evento.key === " ") &&
        evento.target.matches("tr[data-producto-id]")
      ) {
        evento.preventDefault();
        mostrarDetalle(
          evento.target.dataset.productoId,
          evento.target.getAttribute("aria-label")
        );
      }
    });
  }
  if (tarjetas) {
    tarjetas.addEventListener("click", function (evento) {
      var boton = evento.target.closest("button[data-producto-id]");
      if (boton && tarjetas.contains(boton)) {
        mostrarDetalle(boton.dataset.productoId, boton.getAttribute("aria-label"));
      }
    });
  }
  var parametros = new URLSearchParams(window.location.search);
  var consultaInicial = (
    parametros.get("producto") ||
    parametros.get("consulta") ||
    ""
  ).trim();
  var proveedorInicial = (parametros.get("proveedor") || "").trim();
  if (consultaInicial || proveedorInicial) {
    entrada.value = consultaInicial.slice(0, 200);
    entradaProveedor.value = proveedorInicial.slice(0, 200);
    modoCatalogo = false;
    buscar(entrada.value, 1, true, entradaProveedor.value);
  }

  if (cerrarDetalle && dialogoDetalle) {
    cerrarDetalle.addEventListener("click", function () {
      dialogoDetalle.close();
    });
    dialogoDetalle.addEventListener("click", function (evento) {
      if (evento.target !== dialogoDetalle) return;
      var limites = dialogoDetalle.getBoundingClientRect();
      var fuera =
        evento.clientX < limites.left ||
        evento.clientX > limites.right ||
        evento.clientY < limites.top ||
        evento.clientY > limites.bottom;
      if (fuera) dialogoDetalle.close();
    });
    dialogoDetalle.addEventListener("close", function () {
      solicitudDetalle += 1;
      limpiarOrigen();
    });
  }

})();
