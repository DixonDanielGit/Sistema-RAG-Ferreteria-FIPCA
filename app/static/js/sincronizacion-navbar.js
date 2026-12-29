(function () {
  var elemento = document.querySelector("[data-ultima-sincronizacion]");
  if (!elemento) return;
  if (!window.Fipca || typeof window.Fipca.pedir !== "function") {
    elemento.textContent = "No se pudo consultar la última sincronización.";
    console.error("No está disponible el cliente común de la API.");
    return;
  }

  var formatoFecha = new Intl.DateTimeFormat("es-VE", {
    dateStyle: "short",
    timeStyle: "short",
  });

  function cargarUltimaSincronizacion() {
    window.Fipca.pedir("/api/v1/sincronizacion/dbisam/ultima", {
      noRedirigir: true,
    })
      .then(function (datos) {
        if (
          !datos ||
          typeof datos !== "object" ||
          (datos.ultima_sincronizacion !== null &&
            typeof datos.ultima_sincronizacion !== "string") ||
          (datos.resultado !== null &&
            datos.resultado !== "ok" &&
            datos.resultado !== "parcial")
        ) {
          throw new Error(
            "El servidor devolvió datos incompletos de sincronización."
          );
        }

        if (!datos.ultima_sincronizacion) {
          elemento.textContent = "Sin sincronizaciones completadas";
          elemento.removeAttribute("title");
          return;
        }

        var fecha = new Date(datos.ultima_sincronizacion);
        if (Number.isNaN(fecha.getTime())) {
          throw new Error("La fecha de sincronización no es válida.");
        }

        var etiqueta =
          datos.resultado === "parcial"
            ? "Sincronizado parcialmente por última vez"
            : "Sincronizado por última vez";
        var fechaFormateada = formatoFecha.format(fecha);
        elemento.textContent = etiqueta + ": " + fechaFormateada;
        elemento.title =
          "Fecha y hora mostradas según la zona horaria de este dispositivo.";
      })
      .catch(function (error) {
        elemento.textContent =
          "No se pudo consultar la última sincronización.";
        elemento.removeAttribute("title");
        console.error("No se pudo cargar la última sincronización.", error);
      });
  }

  window.addEventListener(
    "fipca:sincronizacion-finalizada",
    cargarUltimaSincronizacion
  );
  cargarUltimaSincronizacion();
})();
