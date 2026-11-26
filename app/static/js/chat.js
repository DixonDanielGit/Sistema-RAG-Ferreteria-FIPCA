(function () {
  "use strict";

  var compositor = document.getElementById("compositor-chat");
  var entrada = document.getElementById("entrada-chat");
  var botonEnviar = document.getElementById("boton-enviar-chat");
  var estado = document.getElementById("estado-chat");
  var contador = document.getElementById("contador-chat");
  var panelSesiones = document.getElementById("panel-sesiones");
  var botonAbrirSesiones = document.getElementById("abrir-sesiones");
  var botonCerrarSesiones = document.getElementById("cerrar-sesiones");
  var veloSesiones = document.querySelector(".chat__sesiones-velo");
  var accionesSesiones = document.getElementById("acciones-sesiones");
  var seleccionarTodasSesiones = document.getElementById(
    "seleccionar-todas-sesiones"
  );
  var botonEliminarSeleccionadas = document.getElementById(
    "eliminar-seleccionadas"
  );
  var estadoSesiones = document.getElementById("estado-sesiones");
  var botonNuevaConversacion = document.getElementById(
    "boton-nueva-conversacion"
  );
  var hilo = document.querySelector(".chat__hilo");
  var chatVacio = document.getElementById("chat-vacio");
  var chatMensajes = document.getElementById("chat-mensajes");
  var chatCargando = document.getElementById("chat-cargando");
  var chatError = document.getElementById("chat-error");
  var conversacionActiva = null;
  var inicializacionChat = null;
  var enviando = false;
  var eliminandoConversaciones = false;
  var siguientePanelEstadisticas = 0;

  if (
    !compositor ||
    !entrada ||
    !botonEnviar ||
    !estado ||
    !contador ||
    !chatMensajes
  ) {
    return;
  }

  function actualizarEntrada() {
    botonEnviar.disabled = !entrada.value.trim() || enviando;
    contador.textContent = entrada.value.length + " / 500";
    estado.hidden = true;
    estado.textContent = "";
    entrada.style.height = "auto";
    entrada.style.height = Math.min(entrada.scrollHeight, 150) + "px";
  }

  entrada.addEventListener("input", actualizarEntrada);

  function establecerPanelSesiones(abierto) {
    if (!panelSesiones || !botonAbrirSesiones || !veloSesiones) return;

    panelSesiones.dataset.abierto = abierto ? "true" : "false";
    botonAbrirSesiones.setAttribute("aria-expanded", String(abierto));
    veloSesiones.hidden = !abierto;
    if (abierto && botonCerrarSesiones) botonCerrarSesiones.focus();
    if (!abierto) botonAbrirSesiones.focus();
  }

  if (botonAbrirSesiones) {
    botonAbrirSesiones.addEventListener("click", async function () {
      establecerPanelSesiones(true);
      if (inicializacionChat) await inicializacionChat;
      cargarConversaciones();
    });
  }

  document.querySelectorAll("[data-cerrar-sesiones]").forEach(function (boton) {
    boton.addEventListener("click", function () {
      establecerPanelSesiones(false);
    });
  });

  document.addEventListener("keydown", function (evento) {
    if (
      evento.key === "Escape" &&
      panelSesiones &&
      panelSesiones.dataset.abierto === "true"
    ) {
      establecerPanelSesiones(false);
    }
  });

  function listaSesiones() {
    return panelSesiones
      ? panelSesiones.querySelector(".chat__sesiones-lista")
      : null;
  }

  function mostrarEstadoSesiones(mensaje, esError) {
    if (!estadoSesiones) return;
    estadoSesiones.textContent = mensaje;
    estadoSesiones.hidden = !mensaje;
    estadoSesiones.classList.toggle("fipca-campo__error", Boolean(esError));
  }

  function actualizarSeleccionLote() {
    var lista = listaSesiones();
    if (!lista) return;

    var casillas = lista.querySelectorAll("[data-seleccionar-conversacion]");
    var seleccionadas = 0;
    casillas.forEach(function (casilla) {
      if (casilla.checked) seleccionadas += 1;
    });

    if (seleccionarTodasSesiones) {
      seleccionarTodasSesiones.checked =
        casillas.length > 0 && seleccionadas === casillas.length;
      seleccionarTodasSesiones.indeterminate =
        seleccionadas > 0 && seleccionadas < casillas.length;
    }
    if (botonEliminarSeleccionadas) {
      botonEliminarSeleccionadas.disabled =
        seleccionadas === 0 || eliminandoConversaciones;
      botonEliminarSeleccionadas.textContent = seleccionadas
        ? "Eliminar seleccionadas (" + seleccionadas + ")"
        : "Eliminar seleccionadas";
    }
  }

  function actualizarSesionActiva() {
    var lista = listaSesiones();
    if (!lista) return;
    lista.querySelectorAll(".chat__sesiones-item").forEach(function (item) {
      var boton = item.querySelector(".chat__sesion");
      if (!boton) return;
      if (Number(item.dataset.idConversacion) === Number(conversacionActiva)) {
        boton.setAttribute("aria-current", "true");
      } else {
        boton.removeAttribute("aria-current");
      }
    });
  }

  async function cargarConversaciones() {
    var lista = listaSesiones();
    if (!lista) return null;
    lista.replaceChildren();
    var indicadorCarga = document.createElement("li");
    indicadorCarga.className = "chat__sesiones-nota";
    indicadorCarga.textContent = "Cargando conversaciones…";
    lista.appendChild(indicadorCarga);
    mostrarEstadoSesiones("", false);
    if (accionesSesiones) accionesSesiones.hidden = true;

    try {
      var datos = await Fipca.pedir("/api/v1/chat/conversaciones");
      if (!Array.isArray(datos.conversaciones)) {
        throw new Error("La respuesta del historial no es valida");
      }
      var conversaciones = datos.conversaciones;
      lista.replaceChildren();
      if (accionesSesiones) accionesSesiones.hidden = !conversaciones.length;
      if (seleccionarTodasSesiones) {
        seleccionarTodasSesiones.checked = false;
        seleccionarTodasSesiones.indeterminate = false;
      }
      if (!conversaciones.length) {
        var vacia = document.createElement("li");
        vacia.className = "chat__sesiones-nota";
        vacia.textContent = "Aún no hay conversaciones guardadas.";
        lista.appendChild(vacia);
        return conversaciones;
      }

      conversaciones.forEach(function (conversacion) {
        var item = document.createElement("li");
        item.className = "chat__sesiones-item";
        item.dataset.idConversacion = String(conversacion.id_conversacion);

        var etiquetaSeleccion = document.createElement("label");
        etiquetaSeleccion.className = "chat__sesion-seleccion";
        var casilla = document.createElement("input");
        casilla.type = "checkbox";
        casilla.setAttribute(
          "aria-label",
          "Seleccionar conversación: " + conversacion.titulo
        );
        casilla.setAttribute("data-seleccionar-conversacion", "");
        casilla.addEventListener("change", actualizarSeleccionLote);
        etiquetaSeleccion.appendChild(casilla);

        var boton = document.createElement("button");
        boton.type = "button";
        boton.className = "chat__sesion";
        boton.textContent = conversacion.titulo;
        boton.addEventListener("click", async function () {
          if (inicializacionChat) await inicializacionChat;
          cargarConversacion(conversacion.id_conversacion);
        });

        var botonEliminar = document.createElement("button");
        botonEliminar.type = "button";
        botonEliminar.className = "chat__sesion-eliminar";
        botonEliminar.setAttribute(
          "aria-label",
          "Eliminar conversación: " + conversacion.titulo
        );
        botonEliminar.title = "Eliminar conversación";
        var icono = document.createElementNS(
          "http://www.w3.org/2000/svg",
          "svg"
        );
        icono.setAttribute("viewBox", "0 0 24 24");
        icono.setAttribute("fill", "none");
        icono.setAttribute("stroke", "currentColor");
        icono.setAttribute("stroke-width", "1.8");
        icono.setAttribute("stroke-linecap", "round");
        icono.setAttribute("stroke-linejoin", "round");
        icono.setAttribute("aria-hidden", "true");
        var trazo = document.createElementNS(
          "http://www.w3.org/2000/svg",
          "path"
        );
        trazo.setAttribute(
          "d",
          "M4 7h16M10 11v6m4-6v6M5 7l1 14h12l1-14M9 7V4h6v3"
        );
        icono.appendChild(trazo);
        botonEliminar.appendChild(icono);
        botonEliminar.addEventListener("click", function () {
          eliminarConversaciones(
            [conversacion.id_conversacion],
            conversacion.titulo
          );
        });

        item.appendChild(etiquetaSeleccion);
        item.appendChild(boton);
        item.appendChild(botonEliminar);
        lista.appendChild(item);
      });
      actualizarSeleccionLote();
      actualizarSesionActiva();
      return conversaciones;
    } catch (error) {
      lista.replaceChildren();
      var fallo = document.createElement("li");
      fallo.className = "chat__sesiones-nota";
      fallo.textContent = "No se pudo cargar el historial.";
      lista.appendChild(fallo);
      mostrarEstadoSesiones(
        "No se pudo cargar el historial. Intente actualizarlo de nuevo.",
        true
      );
      return null;
    }
  }

  function mostrarConversacion() {
    if (chatVacio) chatVacio.hidden = true;
    chatMensajes.hidden = false;
    if (hilo) hilo.scrollTop = hilo.scrollHeight;
  }

  function establecerEstadoEstadisticas(elemento, texto, esError) {
    elemento.textContent = texto;
    elemento.hidden = !texto;
    elemento.setAttribute("role", esError ? "alert" : "status");
    elemento.setAttribute("aria-live", esError ? "assertive" : "polite");
    elemento.classList.toggle("fipca-campo__error", Boolean(esError));
  }

  var coloresGraficos = [
    "#2563eb",
    "#2cb6c8",
    "#6b46c1",
    "#b45309",
    "#2f6b4f",
  ];

  function crearElementoSvg(nombre, atributos, texto) {
    var elemento = document.createElementNS(
      "http://www.w3.org/2000/svg",
      nombre
    );
    Object.keys(atributos || {}).forEach(function (atributo) {
      elemento.setAttribute(atributo, atributos[atributo]);
    });
    if (texto !== undefined) elemento.textContent = texto;
    return elemento;
  }

  function agregarLeyendaGrafico(figura, elementos) {
    if (!elementos.length) return;
    var leyenda = document.createElement("ul");
    leyenda.className = "chat__grafico-leyenda";
    elementos.forEach(function (elemento) {
      var fila = document.createElement("li");
      var muestra = document.createElement("span");
      muestra.className = "chat__grafico-muestra";
      muestra.style.backgroundColor = elemento.color;
      muestra.setAttribute("aria-hidden", "true");
      var texto = document.createElement("span");
      texto.textContent = elemento.texto;
      fila.appendChild(muestra);
      fila.appendChild(texto);
      leyenda.appendChild(fila);
    });
    figura.appendChild(leyenda);
  }

  function dibujarGraficoBarras(svg, grafico, figura) {
    var valores = grafico.valores || [];
    var ancho = 680;
    var margenIzquierdo = 196;
    var margenDerecho = 62;
    var margenSuperior = 12;
    var altoFila = 40;
    var alto = Math.max(100, margenSuperior + valores.length * altoFila + 28);
    var anchoPlot = ancho - margenIzquierdo - margenDerecho;
    var maximo = Math.max(
      1,
      ...valores.map(function (punto) {
        return punto.valor + (punto.valor_secundario || 0);
      })
    );
    var apilado = grafico.tipo === "barras_apiladas";

    [0, 0.25, 0.5, 0.75, 1].forEach(function (fraccion) {
      var x = margenIzquierdo + fraccion * anchoPlot;
      svg.appendChild(
        crearElementoSvg("line", {
          x1: x,
          y1: margenSuperior - 3,
          x2: x,
          y2: alto - 24,
          class: "chat__grafico-cuadricula",
        })
      );
      svg.appendChild(
        crearElementoSvg(
          "text",
          {
            x: x,
            y: alto - 6,
            "text-anchor": "middle",
            class: "chat__grafico-eje",
          },
          String(Math.round(maximo * fraccion))
        )
      );
    });

    valores.forEach(function (punto, indice) {
      var y = margenSuperior + indice * altoFila + 6;
      var anchoPrimario = (punto.valor / maximo) * anchoPlot;
      var anchoSecundario =
        ((punto.valor_secundario || 0) / maximo) * anchoPlot;
      svg.appendChild(
        crearElementoSvg(
          "text",
          {
            x: margenIzquierdo - 10,
            y: y + 13,
            "text-anchor": "end",
            class: "chat__grafico-etiqueta",
          },
          punto.etiqueta.length > 29
            ? punto.etiqueta.slice(0, 28) + "…"
            : punto.etiqueta
        )
      );
      svg.appendChild(
        crearElementoSvg("rect", {
          x: margenIzquierdo,
          y: y,
          width: anchoPrimario,
          height: 22,
          rx: 3,
          fill: coloresGraficos[0],
        })
      );
      if (apilado && anchoSecundario > 0) {
        svg.appendChild(
          crearElementoSvg("rect", {
            x: margenIzquierdo + anchoPrimario,
            y: y,
            width: anchoSecundario,
            height: 22,
            rx: 3,
            fill: coloresGraficos[2],
          })
        );
      }
      var valorTexto = apilado
        ? punto.valor + " + " + (punto.valor_secundario || 0)
        : String(punto.valor);
      svg.appendChild(
        crearElementoSvg(
          "text",
          {
            x: Math.min(
              margenIzquierdo + anchoPrimario + anchoSecundario + 6,
              ancho - margenDerecho + 8
            ),
            y: y + 15,
            class: "chat__grafico-valor",
          },
          valorTexto
        )
      );
    });
    svg.setAttribute("viewBox", "0 0 " + ancho + " " + alto);
    svg.setAttribute("height", String(alto));
    if (apilado) {
      agregarLeyendaGrafico(figura, [
        { color: coloresGraficos[0], texto: "Stock actual" },
        { color: coloresGraficos[2], texto: "Faltante para el mínimo" },
      ]);
    }
  }

  function dibujarGraficoCircular(svg, grafico, figura) {
    var valores = (grafico.valores || []).filter(function (punto) {
      return punto.valor > 0;
    });
    var ancho = 300;
    var alto = 220;
    var centroX = 110;
    var centroY = 108;
    var radio = 84;
    var total = valores.reduce(function (suma, punto) {
      return suma + punto.valor;
    }, 0);
    var angulo = -Math.PI / 2;

    valores.forEach(function (punto, indice) {
      var proporcion = punto.valor / total;
      var siguiente = angulo + proporcion * Math.PI * 2;
      var inicioX = centroX + radio * Math.cos(angulo);
      var inicioY = centroY + radio * Math.sin(angulo);
      var finX = centroX + radio * Math.cos(siguiente);
      var finY = centroY + radio * Math.sin(siguiente);
      var arcoLargo = proporcion > 0.5 ? 1 : 0;
      var ruta;
      if (proporcion >= 0.9999) {
        ruta =
          "M " +
          centroX +
          " " +
          (centroY - radio) +
          " A " +
          radio +
          " " +
          radio +
          " 0 1 1 " +
          centroX +
          " " +
          (centroY + radio) +
          " A " +
          radio +
          " " +
          radio +
          " 0 1 1 " +
          centroX +
          " " +
          (centroY - radio) +
          " Z";
      } else {
        ruta =
          "M " +
          centroX +
          " " +
          centroY +
          " L " +
          inicioX +
          " " +
          inicioY +
          " A " +
          radio +
          " " +
          radio +
          " 0 " +
          arcoLargo +
          " 1 " +
          finX +
          " " +
          finY +
          " Z";
      }
      svg.appendChild(
        crearElementoSvg("path", {
          d: ruta,
          fill: coloresGraficos[indice % coloresGraficos.length],
          stroke: "var(--superficie)",
          "stroke-width": 2,
        })
      );
      angulo = siguiente;
    });

    svg.setAttribute("viewBox", "0 0 " + ancho + " " + alto);
    svg.setAttribute("height", String(alto));
    agregarLeyendaGrafico(
      figura,
      valores.map(function (punto, indice) {
        return {
          color: coloresGraficos[indice % coloresGraficos.length],
          texto:
            punto.etiqueta +
            ": " +
            punto.valor.toLocaleString("es-VE") +
            " (" +
            ((punto.valor / total) * 100).toFixed(1) +
            "%)",
        };
      })
    );
  }

  function dibujarGraficoPareto(svg, grafico, figura) {
    var valores = grafico.valores || [];
    var ancho = 680;
    var alto = 320;
    var izquierda = 54;
    var derecha = 50;
    var arriba = 22;
    var abajo = 242;
    var altoPlot = abajo - arriba;
    var anchoPlot = ancho - izquierda - derecha;
    var maximo = Math.max(
      1,
      ...valores.map(function (punto) {
        return punto.valor;
      })
    );
    var paso = anchoPlot / Math.max(valores.length, 1);
    var puntosLinea = [];

    [0, 25, 50, 75, 100].forEach(function (porcentaje) {
      var y = abajo - (porcentaje / 100) * altoPlot;
      svg.appendChild(
        crearElementoSvg("line", {
          x1: izquierda,
          y1: y,
          x2: ancho - derecha,
          y2: y,
          class: "chat__grafico-cuadricula",
        })
      );
      svg.appendChild(
        crearElementoSvg(
          "text",
          {
            x: izquierda - 8,
            y: y + 4,
            "text-anchor": "end",
            class: "chat__grafico-eje",
          },
          Math.round((porcentaje / 100) * maximo)
        )
      );
      svg.appendChild(
        crearElementoSvg(
          "text",
          {
            x: ancho - derecha + 8,
            y: y + 4,
            "text-anchor": "start",
            class: "chat__grafico-eje",
          },
          porcentaje + "%"
        )
      );
    });

    valores.forEach(function (punto, indice) {
      var xCentro = izquierda + paso * (indice + 0.5);
      var alturaBarra = (punto.valor / maximo) * altoPlot;
      var xBarra = xCentro - Math.min(42, paso * 0.28);
      var anchoBarra = Math.min(84, paso * 0.56);
      var acumulado = (punto.acumulado || 0) * 100;
      var yLinea = abajo - (acumulado / 100) * altoPlot;
      puntosLinea.push(xCentro + "," + yLinea);

      svg.appendChild(
        crearElementoSvg("rect", {
          x: xBarra,
          y: abajo - alturaBarra,
          width: anchoBarra,
          height: alturaBarra,
          rx: 3,
          fill: coloresGraficos[0],
        })
      );
      svg.appendChild(
        crearElementoSvg(
          "text",
          {
            x: xCentro,
            y: abajo + 19,
            "text-anchor": "middle",
            class: "chat__grafico-etiqueta",
          },
          punto.etiqueta.length > 16
            ? punto.etiqueta.slice(0, 15) + "…"
            : punto.etiqueta
        )
      );
      svg.appendChild(
        crearElementoSvg(
          "text",
          {
            x: xCentro,
            y: abajo - alturaBarra - 5,
            "text-anchor": "middle",
            class: "chat__grafico-valor",
          },
          String(punto.valor)
        )
      );
      svg.appendChild(
        crearElementoSvg(
          "text",
          {
            x: xCentro,
            y: yLinea - 8,
            "text-anchor": "middle",
            class: "chat__grafico-porcentaje",
          },
          acumulado.toFixed(0) + "%"
        )
      );
    });
    if (puntosLinea.length) {
      svg.appendChild(
        crearElementoSvg("polyline", {
          points: puntosLinea.join(" "),
          fill: "none",
          stroke: coloresGraficos[2],
          "stroke-width": 3,
          "stroke-linecap": "round",
          "stroke-linejoin": "round",
        })
      );
      puntosLinea.forEach(function (punto) {
        var coordenadas = punto.split(",");
        svg.appendChild(
          crearElementoSvg("circle", {
            cx: coordenadas[0],
            cy: coordenadas[1],
            r: 4,
            fill: coloresGraficos[2],
          })
        );
      });
    }
    svg.setAttribute("viewBox", "0 0 " + ancho + " " + alto);
    svg.setAttribute("height", String(alto));
    agregarLeyendaGrafico(figura, [
      { color: coloresGraficos[0], texto: "Unidades vendidas" },
      { color: coloresGraficos[2], texto: "Porcentaje acumulado" },
    ]);
    agregarLeyendaGrafico(
      figura,
      valores.map(function (punto, indice) {
        return {
          color: coloresGraficos[indice % coloresGraficos.length],
          texto:
            punto.etiqueta +
            ": " +
            punto.valor.toLocaleString("es-VE") +
            " unidades, " +
            ((punto.acumulado || 0) * 100).toFixed(1) +
            "% acumulado",
        };
      })
    );
  }

  function crearGrafico(informe) {
    var grafico = informe.grafico;
    if (!grafico || !grafico.valores || !grafico.valores.length) return null;

    var figura = document.createElement("figure");
    figura.className = "chat__grafico";
    var titulo = document.createElement("figcaption");
    titulo.className = "chat__grafico-titulo";
    var nombreTipo = {
      barras: "Gráfico de barras",
      circular: "Gráfico circular",
      barras_apiladas: "Gráfico de barras apiladas",
      pareto: "Gráfico de Pareto",
    };
    titulo.textContent =
      (nombreTipo[grafico.tipo] || "Gráfico") + ": " + grafico.titulo;
    figura.appendChild(titulo);
    var descripcion = document.createElement("p");
    descripcion.className = "chat__grafico-descripcion";
    descripcion.textContent = grafico.descripcion;
    figura.appendChild(descripcion);

    var svg = crearElementoSvg("svg", {
      role: "img",
      "aria-label": grafico.titulo + ". " + grafico.descripcion,
      class: "chat__grafico-svg",
      preserveAspectRatio: "xMinYMin meet",
    });
    var contenedorSvg = document.createElement("div");
    contenedorSvg.className = "chat__grafico-visualizacion";
    svg.classList.add("chat__grafico-svg--" + grafico.tipo);
    contenedorSvg.appendChild(svg);
    figura.appendChild(contenedorSvg);
    if (grafico.tipo === "circular") {
      dibujarGraficoCircular(svg, grafico, figura);
    } else if (grafico.tipo === "pareto") {
      dibujarGraficoPareto(svg, grafico, figura);
    } else {
      dibujarGraficoBarras(svg, grafico, figura);
    }
    return figura;
  }

  async function descargarEstadisticas(pregunta, boton, estadoDescarga) {
    boton.disabled = true;
    boton.textContent = "Preparando PDF…";
    establecerEstadoEstadisticas(
      estadoDescarga,
      "Generando el informe PDF…",
      false
    );

    try {
      var archivo = await Fipca.pedir("/api/v1/chat/estadisticas/pdf", {
        metodo: "POST",
        cuerpo: { pregunta: pregunta },
        cabeceras: { Accept: "application/pdf" },
        tipoRespuesta: "blob",
      });
      if (
        !(archivo instanceof Blob) ||
        !archivo.size ||
        archivo.type !== "application/pdf"
      ) {
        throw new Error("El servidor no devolvió un archivo PDF válido.");
      }

      var url = URL.createObjectURL(archivo);
      var enlace = document.createElement("a");
      enlace.href = url;
      enlace.download = "estadisticas-chat.pdf";
      document.body.appendChild(enlace);
      enlace.click();
      enlace.remove();
      window.setTimeout(function () {
        URL.revokeObjectURL(url);
      }, 1000);
      establecerEstadoEstadisticas(
        estadoDescarga,
        "Descarga iniciada.",
        false
      );
    } catch (error) {
      establecerEstadoEstadisticas(
        estadoDescarga,
        "No se pudo descargar el PDF. " +
          (error.message || "Intente de nuevo."),
        true
      );
    } finally {
      boton.disabled = false;
      boton.textContent = "Descargar PDF";
    }
  }

  function crearPanelEstadisticas(informe, pregunta) {
    var panel = document.createElement("section");
    siguientePanelEstadisticas += 1;
    panel.id = "chat-estadisticas-" + siguientePanelEstadisticas;
    panel.className = "chat__estadisticas-panel";
    panel.setAttribute("aria-label", "Estadísticas: " + informe.titulo);

    var titulo = document.createElement("h3");
    titulo.className = "chat__estadisticas-titulo";
    titulo.textContent = informe.titulo;
    panel.appendChild(titulo);

    var descripcion = document.createElement("p");
    descripcion.className = "chat__estadisticas-descripcion";
    descripcion.textContent = informe.descripcion;
    panel.appendChild(descripcion);

    var consulta = document.createElement("p");
    consulta.className = "chat__estadisticas-consulta";
    consulta.textContent = "Pregunta analizada: " + pregunta;
    panel.appendChild(consulta);

    var indicadores = document.createElement("dl");
    indicadores.className = "chat__estadisticas-indicadores";
    (informe.indicadores || []).forEach(function (indicador) {
      var elemento = document.createElement("div");
      var etiqueta = document.createElement("dt");
      etiqueta.textContent = indicador.etiqueta;
      var valor = document.createElement("dd");
      valor.textContent = indicador.valor;
      var detalle = document.createElement("p");
      detalle.textContent = indicador.descripcion;
      elemento.appendChild(etiqueta);
      elemento.appendChild(valor);
      elemento.appendChild(detalle);
      indicadores.appendChild(elemento);
    });
    panel.appendChild(indicadores);

    var lectura = document.createElement("p");
    lectura.className = "chat__estadisticas-lectura";
    var etiquetaLectura = document.createElement("strong");
    etiquetaLectura.textContent = "Cómo leerlo: ";
    lectura.appendChild(etiquetaLectura);
    lectura.appendChild(document.createTextNode(informe.lectura));
    panel.appendChild(lectura);

    var grafico = crearGrafico(informe);
    if (grafico) panel.appendChild(grafico);

    var tituloDetalles = document.createElement("h4");
    tituloDetalles.className = "chat__estadisticas-subtitulo";
    tituloDetalles.textContent = informe.detalle_titulo;
    panel.appendChild(tituloDetalles);

    var detalles = informe.detalles || [];
    if (detalles.length) {
      var tablaContenedor = document.createElement("div");
      tablaContenedor.className = "chat__estadisticas-tabla-contenedor";
      var tabla = document.createElement("table");
      tabla.className = "chat__estadisticas-tabla";
      var caption = document.createElement("caption");
      caption.className = "visually-hidden";
      caption.textContent = informe.detalle_titulo;
      tabla.appendChild(caption);

      var encabezado = document.createElement("thead");
      var filaEncabezado = document.createElement("tr");
      ["Producto", "Valor", "Detalle"].forEach(function (texto) {
        var celda = document.createElement("th");
        celda.scope = "col";
        celda.textContent = texto;
        filaEncabezado.appendChild(celda);
      });
      encabezado.appendChild(filaEncabezado);
      tabla.appendChild(encabezado);

      var cuerpo = document.createElement("tbody");
      detalles.forEach(function (detalle) {
        var fila = document.createElement("tr");
        [detalle.nombre, detalle.valor, detalle.descripcion || "—"].forEach(
          function (texto) {
            var celda = document.createElement("td");
            celda.textContent = texto;
            fila.appendChild(celda);
          }
        );
        cuerpo.appendChild(fila);
      });
      tabla.appendChild(cuerpo);
      tablaContenedor.appendChild(tabla);
      panel.appendChild(tablaContenedor);
    } else {
      var sinDetalles = document.createElement("p");
      sinDetalles.className = "chat__estadisticas-sin-detalles";
      sinDetalles.textContent = "No hay registros para mostrar en este corte.";
      panel.appendChild(sinDetalles);
    }

    var fuente = document.createElement("p");
    fuente.className = "chat__estadisticas-fuente";
    fuente.textContent =
      "Fuente: " +
      informe.fuente +
      " · Corte: " +
      informe.corte +
      ". Datos ficticios de demostración.";
    panel.appendChild(fuente);

    var estadoDescarga = document.createElement("p");
    estadoDescarga.className = "chat__estadisticas-estado";
    estadoDescarga.hidden = true;
    panel.appendChild(estadoDescarga);

    var botonPdf = document.createElement("button");
    botonPdf.type = "button";
    botonPdf.className =
      "btn-fipca btn-fipca--fantasma chat__estadisticas-descarga";
    botonPdf.textContent = "Descargar PDF";
    botonPdf.addEventListener("click", function () {
      descargarEstadisticas(pregunta, botonPdf, estadoDescarga);
    });
    panel.appendChild(botonPdf);

    return panel;
  }

  function agregarControlEstadisticas(contenido, pregunta) {
    var boton = document.createElement("button");
    boton.type = "button";
    boton.className =
      "btn-fipca btn-fipca--fantasma chat__estadisticas-accion";
    boton.textContent = "Generar estadísticas";
    boton.setAttribute("aria-expanded", "false");

    var estadoOperacion = document.createElement("p");
    estadoOperacion.className = "chat__estadisticas-estado";
    estadoOperacion.hidden = true;

    var panel = null;
    boton.addEventListener("click", async function () {
      if (panel) {
        panel.hidden = !panel.hidden;
        boton.textContent = panel.hidden
          ? "Generar estadísticas"
          : "Ocultar estadísticas";
        boton.setAttribute("aria-expanded", String(!panel.hidden));
        return;
      }

      boton.disabled = true;
      boton.textContent = "Calculando estadísticas…";
      establecerEstadoEstadisticas(
        estadoOperacion,
        "Calculando indicadores…",
        false
      );
      try {
        var informe = await Fipca.pedir("/api/v1/chat/estadisticas", {
          metodo: "POST",
          cuerpo: { pregunta: pregunta },
        });
        panel = crearPanelEstadisticas(informe, pregunta);
        boton.setAttribute("aria-controls", panel.id);
        contenido.appendChild(panel);
        establecerEstadoEstadisticas(estadoOperacion, "", false);
        boton.textContent = "Ocultar estadísticas";
        boton.setAttribute("aria-expanded", "true");
      } catch (error) {
        establecerEstadoEstadisticas(
          estadoOperacion,
          "No se pudieron generar las estadísticas. " +
            (error.message || "Intente de nuevo."),
          true
        );
        boton.textContent = "Generar estadísticas";
      } finally {
        boton.disabled = false;
      }
    });

    contenido.appendChild(boton);
    contenido.appendChild(estadoOperacion);
  }

  function renderizarMensaje(mensaje, preguntaAsociada) {
    var esUsuario = mensaje.rol === "usuario";
    var articulo = document.createElement("article");
    articulo.className =
      "chat__mensaje" + (esUsuario ? " chat__mensaje--usuario" : "");

    var avatar = document.createElement("span");
    avatar.className = "chat__avatar";
    avatar.setAttribute("aria-hidden", "true");
    avatar.textContent = esUsuario ? "Tú" : "F";

    var burbuja = document.createElement("div");
    burbuja.className = "chat__burbuja";
    burbuja.classList.add("mb-3");
    burbuja.textContent = mensaje.contenido;
    if (!esUsuario) {
      var fuente = document.createElement("div");
      fuente.className = "chat__nota";
      fuente.textContent = "Datos ficticios de demostración";
      burbuja.appendChild(fuente);
    }

    articulo.appendChild(avatar);
    if (!esUsuario && mensaje.estadisticas_disponibles && preguntaAsociada) {
      var contenido = document.createElement("div");
      contenido.className = "chat__mensaje-contenido";
      contenido.appendChild(burbuja);
      agregarControlEstadisticas(contenido, preguntaAsociada);
      articulo.appendChild(contenido);
    } else {
      articulo.appendChild(burbuja);
    }
    chatMensajes.appendChild(articulo);
    mostrarConversacion();
  }

  async function cargarConversacion(id, opciones) {
    opciones = opciones || {};
    try {
      var detalle = await Fipca.pedir(
        "/api/v1/chat/conversaciones/" + encodeURIComponent(id)
      );
      conversacionActiva = detalle.id_conversacion;
      actualizarSesionActiva();
      chatMensajes.replaceChildren();
      var preguntaAsociada = null;
      (detalle.mensajes || []).forEach(function (mensaje) {
        if (mensaje.rol === "usuario") {
          preguntaAsociada = mensaje.contenido;
        }
        renderizarMensaje(mensaje, preguntaAsociada);
        if (mensaje.rol === "asistente") preguntaAsociada = null;
      });
      if (!detalle.mensajes || !detalle.mensajes.length) {
        chatMensajes.hidden = true;
        if (chatVacio) chatVacio.hidden = false;
      }
      if (opciones.cerrarPanel !== false) establecerPanelSesiones(false);
      if (opciones.enfocarEntrada !== false) entrada.focus();
      return true;
    } catch (error) {
      mostrarError();
      return false;
    }
  }

  function limpiarConversacionActiva() {
    conversacionActiva = null;
    chatMensajes.replaceChildren();
    chatMensajes.hidden = true;
    if (chatVacio) chatVacio.hidden = false;
  }

  function idsSeleccionadas() {
    var lista = listaSesiones();
    if (!lista) return [];
    var ids = [];
    lista
      .querySelectorAll("[data-seleccionar-conversacion]:checked")
      .forEach(function (casilla) {
        var item = casilla.closest(".chat__sesiones-item");
        if (item) ids.push(Number(item.dataset.idConversacion));
      });
    return ids;
  }

  async function eliminarConversaciones(ids, titulo) {
    if (!ids.length || eliminandoConversaciones) return;
    if (inicializacionChat) await inicializacionChat;
    if (eliminandoConversaciones) return;
    var mensajeConfirmacion =
      ids.length === 1
        ? "¿Eliminar la conversación" +
          (titulo ? " «" + titulo + "»" : " seleccionada") +
          "? Esta acción no se puede deshacer."
        : "¿Eliminar las " +
          ids.length +
          " conversaciones seleccionadas? Esta acción no se puede deshacer.";
    if (!window.confirm(mensajeConfirmacion)) return;

    eliminandoConversaciones = true;
    actualizarSeleccionLote();
    var estabaActiva =
      conversacionActiva !== null &&
      ids.indexOf(Number(conversacionActiva)) !== -1;

    try {
      if (ids.length === 1) {
        await Fipca.pedir(
          "/api/v1/chat/conversaciones/" + encodeURIComponent(ids[0]),
          { metodo: "DELETE" }
        );
      } else {
        await Fipca.pedir("/api/v1/chat/conversaciones", {
          metodo: "DELETE",
          cuerpo: { ids: ids },
        });
      }

      if (estabaActiva) limpiarConversacionActiva();
      var conversaciones = await cargarConversaciones();
      if (conversaciones === null) {
        mostrarEstadoSesiones(
          "La eliminación se realizó, pero no se pudo actualizar el historial.",
          true
        );
        return;
      }
      if (
        estabaActiva &&
        conversaciones.length &&
        !(await cargarConversacion(conversaciones[0].id_conversacion, {
          cerrarPanel: false,
          enfocarEntrada: false,
        }))
      ) {
        mostrarEstadoSesiones(
          "Se eliminó la conversación, pero no se pudo abrir la siguiente.",
          true
        );
        return;
      }
      mostrarEstadoSesiones(
        ids.length === 1
          ? "Conversación eliminada."
          : "Se eliminaron " + ids.length + " conversaciones.",
        false
      );
    } catch (error) {
      mostrarEstadoSesiones(
        "No se pudieron eliminar las conversaciones. Actualice el historial e inténtelo de nuevo.",
        true
      );
    } finally {
      eliminandoConversaciones = false;
      actualizarSeleccionLote();
    }
  }

  if (seleccionarTodasSesiones) {
    seleccionarTodasSesiones.addEventListener("change", function () {
      var lista = listaSesiones();
      if (!lista) return;
      lista
        .querySelectorAll("[data-seleccionar-conversacion]")
        .forEach(function (casilla) {
          casilla.checked = seleccionarTodasSesiones.checked;
        });
      actualizarSeleccionLote();
    });
  }

  if (botonEliminarSeleccionadas) {
    botonEliminarSeleccionadas.addEventListener("click", function () {
      eliminarConversaciones(idsSeleccionadas());
    });
  }

  async function crearConversacion(titulo) {
    var creada = await Fipca.pedir("/api/v1/chat/conversaciones", {
      metodo: "POST",
      cuerpo: { titulo: titulo || "Nueva conversacion" },
    });
    conversacionActiva = creada.id_conversacion;
    chatMensajes.replaceChildren();
    chatMensajes.hidden = true;
    if (chatVacio) chatVacio.hidden = false;
    await cargarConversaciones();
    return creada;
  }

  if (botonNuevaConversacion) {
    botonNuevaConversacion.addEventListener("click", async function () {
      try {
        if (inicializacionChat) await inicializacionChat;
        await crearConversacion("Nueva conversacion");
        establecerPanelSesiones(false);
        entrada.value = "";
        actualizarEntrada();
        entrada.focus();
      } catch (error) {
        mostrarError();
      }
    });
  }

  function mostrarError() {
    if (chatCargando) chatCargando.hidden = true;
    if (chatError) chatError.hidden = false;
  }

  async function enviarPregunta() {
    var pregunta = entrada.value.trim();
    if (!pregunta || enviando) return;

    enviando = true;
    actualizarEntrada();
    if (chatError) chatError.hidden = true;

    try {
      if (inicializacionChat) await inicializacionChat;
      if (chatCargando) chatCargando.hidden = false;
      if (!conversacionActiva) {
        await crearConversacion(pregunta.slice(0, 120));
      }
      var resultado = await Fipca.pedir(
        "/api/v1/chat/conversaciones/" +
          encodeURIComponent(conversacionActiva) +
          "/consultar",
        {
          metodo: "POST",
          cuerpo: { pregunta: pregunta },
        }
      );
      if (chatCargando) chatCargando.hidden = true;
      (resultado.mensajes || []).forEach(function (mensaje) {
        renderizarMensaje(mensaje, pregunta);
      });
      entrada.value = "";
      actualizarEntrada();
      entrada.focus();
      cargarConversaciones();
    } catch (error) {
      mostrarError();
    } finally {
      enviando = false;
      actualizarEntrada();
    }
  }

  entrada.addEventListener("keydown", function (evento) {
    if (evento.key !== "Enter" || evento.shiftKey) return;
    evento.preventDefault();
    enviarPregunta();
  });

  botonEnviar.addEventListener("click", enviarPregunta);

  document.querySelectorAll("[data-chat-sugerencia]").forEach(function (boton) {
    boton.addEventListener("click", function () {
      entrada.value = boton.getAttribute("data-chat-sugerencia") || "";
      actualizarEntrada();
      entrada.focus();
    });
  });

  async function iniciarChat() {
    var conversaciones = await cargarConversaciones();
    if (conversaciones && conversaciones.length) {
      await cargarConversacion(conversaciones[0].id_conversacion, {
        cerrarPanel: false,
        enfocarEntrada: false,
      });
    }
  }

  inicializacionChat = iniciarChat();
  actualizarEntrada();
})();
