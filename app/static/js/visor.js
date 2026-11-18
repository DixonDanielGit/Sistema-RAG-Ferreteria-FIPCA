/* Pagina del visor de Excel (se abre en una pestana nueva desde el buscador).
   Pinta la ventana de filas del catalogo original alrededor del producto y
   resalta la fila objetivo, desplazandola a la vista. Habla con la API, que
   audita la consulta y confina el original a UPLOADS_DIR. */
(function () {
  "use strict";

  var raiz = document.querySelector(".visor");
  if (!raiz) return;
  var idProducto = raiz.dataset.productoId;
  if (!idProducto) return;

  var titulo = document.getElementById("visor-titulo");
  var subtitulo = document.getElementById("visor-subtitulo");
  var estado = document.getElementById("visor-estado");
  var error = document.getElementById("visor-error");
  var cuerpo = document.getElementById("visor-cuerpo");
  var descargar = document.getElementById("visor-descargar");

  function mostrar(nodo) {
    if (nodo) nodo.hidden = false;
  }

  function ocultar(nodo) {
    if (nodo) nodo.hidden = true;
  }

  function motivoDeFallo(falla) {
    if (falla && falla.estado === 403) {
      return "La sesión cambió. Inicie sesión de nuevo y vuelva a intentarlo.";
    }
    return (falla && falla.message) || "No se pudo abrir el catálogo.";
  }

  function letraColumna(indice) {
    var letra = "";
    var n = indice + 1;
    while (n > 0) {
      var resto = (n - 1) % 26;
      letra = String.fromCharCode(65 + resto) + letra;
      n = Math.floor((n - 1) / 26);
    }
    return letra;
  }

  function enlazarDescarga(idArchivo) {
    if (!descargar || !idArchivo) return;
    descargar.setAttribute(
      "href",
      "/api/v1/inventario/archivos/" +
        encodeURIComponent(idArchivo) +
        "/contenido?descarga=1"
    );
    mostrar(descargar);
  }

  function mostrarMensaje(motivo) {
    ocultar(estado);
    if (!error) return;
    error.textContent =
      motivo || "No se pudo ubicar el producto en el catálogo.";
    mostrar(error);
  }

  function pintarSubtitulo(datos) {
    if (!subtitulo) return;
    var partes = [];
    if (datos.catalogo) partes.push(datos.catalogo);
    if (datos.hoja) partes.push('hoja "' + datos.hoja + '"');
    if (datos.fila_objetivo) partes.push("fila " + datos.fila_objetivo);
    subtitulo.textContent = partes.join(" · ");
    subtitulo.hidden = !partes.length;
  }

  function renderizarTabla(datos) {
    var filas = datos.filas || [];
    var ancho = 0;
    filas.forEach(function (fila) {
      ancho = Math.max(ancho, (fila.celdas || []).length);
    });

    var tabla = document.createElement("table");
    tabla.className = "visor__tabla";

    var encabezado = document.createElement("thead");
    var filaHead = document.createElement("tr");
    var thNumero = document.createElement("th");
    thNumero.scope = "col";
    thNumero.textContent = "Fila";
    filaHead.appendChild(thNumero);
    for (var indice = 0; indice < ancho; indice += 1) {
      var th = document.createElement("th");
      th.scope = "col";
      th.textContent = letraColumna(indice);
      filaHead.appendChild(th);
    }
    encabezado.appendChild(filaHead);
    tabla.appendChild(encabezado);

    var cuerpoTabla = document.createElement("tbody");
    filas.forEach(function (fila) {
      var tr = document.createElement("tr");
      if (fila.objetivo) {
        tr.dataset.objetivo = "1";
        tr.id = "fila-objetivo";
      }
      var tdNumero = document.createElement("td");
      tdNumero.className = "visor__numero";
      tdNumero.textContent = String(fila.numero);
      tr.appendChild(tdNumero);
      var celdas = fila.celdas || [];
      for (var columna = 0; columna < ancho; columna += 1) {
        var td = document.createElement("td");
        td.textContent = columna < celdas.length ? celdas[columna] : "";
        tr.appendChild(td);
      }
      cuerpoTabla.appendChild(tr);
    });
    tabla.appendChild(cuerpoTabla);

    if (cuerpo) {
      cuerpo.replaceChildren(tabla);
      mostrar(cuerpo);
    }
    var objetivo = document.getElementById("fila-objetivo");
    if (objetivo && objetivo.scrollIntoView) {
      objetivo.scrollIntoView({ block: "center" });
    }
  }

  Fipca.pedir(
    "/api/v1/inventario/productos/" +
      encodeURIComponent(idProducto) +
      "/contexto"
  )
    .then(function (datos) {
      enlazarDescarga(datos.id_archivo);
      if (!datos.disponible) {
        mostrarMensaje(datos.motivo);
        return;
      }
      if (titulo) titulo.textContent = "Producto en el catálogo";
      pintarSubtitulo(datos);
      ocultar(estado);
      renderizarTabla(datos);
    })
    .catch(function (falla) {
      mostrarMensaje(motivoDeFallo(falla));
    });
})();
