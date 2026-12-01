/* Estado y limites visibles unicamente para administradores. */
(function () {
  "use strict";

  var contenedor = document.getElementById("estado-tecnico");
  if (!contenedor) return;
  var aviso = document.getElementById("aviso-configuracion");
  var espacioSvg = "http://www.w3.org/2000/svg";

  function crearIcono(nombre) {
    var icono = document.createElementNS(espacioSvg, "svg");
    icono.classList.add("configuracion-tarjeta__icono");
    icono.setAttribute("viewBox", "0 0 16 16");
    icono.setAttribute("aria-hidden", "true");
    icono.setAttribute("focusable", "false");

    var uso = document.createElementNS(espacioSvg, "use");
    uso.setAttribute(
      "href",
      "/static/vendor/bootstrap-icons/configuracion.svg#bi-" + nombre
    );
    icono.appendChild(uso);
    return icono;
  }

  function crearDato(etiqueta, valor, estado, icono) {
    var fila = document.createElement("div");
    var nombre = document.createElement("dt");
    nombre.className = "configuracion-tarjeta__etiqueta";
    nombre.appendChild(crearIcono(icono));
    var texto = document.createElement("span");
    texto.textContent = etiqueta;
    nombre.appendChild(texto);
    var dato = document.createElement("dd");
    dato.textContent = valor;
    if (estado) {
      dato.className = "configuracion-estado configuracion-estado--" + estado;
    }
    fila.append(nombre, dato);
    return fila;
  }

  async function cargar() {
    try {
      var datos = await window.Fipca.pedir("/api/v1/auth/configuracion/admin");
      var fragmento = document.createDocumentFragment();
      var estado = document.createElement("dl");
      estado.className = "configuracion-datos configuracion-datos--tecnicos";
      Object.keys(datos.bases).forEach(function (base) {
        var operativa = datos.bases[base] === "operativa";
        estado.appendChild(crearDato(
          "Base de datos · " + base,
          datos.bases[base],
          operativa ? "ok" : "fallo",
          "database"
        ));
      });

      var ingesta = datos.ingesta;
      estado.appendChild(crearDato(
        "Formatos de catálogo",
        ingesta.formatos.join(", "),
        null,
        "file-earmark-text"
      ));
      estado.appendChild(crearDato(
        "Tamaño por archivo",
        ingesta.max_archivo_mb + " MB",
        null,
        "file-earmark-arrow-up"
      ));
      estado.appendChild(crearDato(
        "Archivos por lote",
        String(ingesta.max_archivos),
        null,
        "layers"
      ));
      estado.appendChild(crearDato(
        "Filas máximas por archivo",
        ingesta.max_filas_archivo.toLocaleString("es-VE"),
        null,
        "table"
      ));
      estado.appendChild(crearDato(
        "Líneas de texto por archivo",
        ingesta.max_lineas_texto_archivo.toLocaleString("es-VE"),
        null,
        "text-left"
      ));
      estado.appendChild(crearDato(
        "Páginas máximas por PDF",
        String(ingesta.max_paginas_pdf),
        null,
        "filetype-pdf"
      ));
      estado.appendChild(crearDato(
        "Páginas máximas por Word",
        String(ingesta.max_paginas_docx),
        null,
        "filetype-doc"
      ));
      estado.appendChild(crearDato(
        "Imagen de perfil",
        "JPEG, PNG o WebP · " + datos.imagen_perfil_max_mb + " MB",
        null,
        "image"
      ));
      fragmento.appendChild(estado);
      contenedor.replaceChildren(fragmento);
    } catch (error) {
      contenedor.replaceChildren();
      window.Fipca.aviso(aviso, error.message, "error");
    }
  }

  cargar();
})();
