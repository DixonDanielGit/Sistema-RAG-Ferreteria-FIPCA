(function () {
  "use strict";

  window.FIPCA_TOUR_STEPS = {
    dashboard: [
      {
        element: '[data-tour="nav-header"]',
        popover: {
          title: "Navegación principal",
          description: "Desde aquí llega al Dashboard, estadísticas de ventas cuando tiene permiso, Buscador y Chatbot. Perfil y ajustes despliega Perfil y Configuración; Accesos y Actividad aparecen según sus permisos. La campana muestra notificaciones, el control de tema cambia entre claro y oscuro y el botón de salida cierra la sesión. En pantallas pequeñas, el botón de menú muestra u oculta los enlaces.",
        },
      },
      {
        element: '[data-tour="nav-estadisticas-ventas"]',
        popover: {
          title: "Estadísticas de ventas",
          description: "Accede al módulo de ventas cuando su rol tenga asignado el permiso correspondiente.",
        },
      },
      {
        element: '[data-tour="nav-marca"]',
        popover: {
          title: "Inicio",
          description: "El logotipo FIPCA también permite volver al Dashboard desde cualquier módulo.",
        },
      },
      {
        element: '[data-tour="nav-dashboard"]',
        popover: {
          title: "Dashboard",
          description: "Vuelve a este panel con los indicadores y la actividad reciente.",
        },
      },
      {
        element: '[data-tour="nav-buscador"]',
        popover: {
          title: "Buscador",
          description: "Busca productos en los catálogos comerciales cargados en la aplicación.",
        },
      },
      {
        element: '[data-tour="nav-chat"]',
        popover: {
          title: "Chatbot",
          description: "Consulta el catálogo y las existencias del espejo PostgreSQL sincronizado desde A2.",
        },
      },
      {
        element: '[data-tour="nav-configuracion"]',
        popover: {
          title: "Configuración",
          description: "Acceda a su perfil, seguridad y configuración del sistema desde una sola vista.",
        },
      },
      {
        element: '[data-tour="nav-ayuda"]',
        popover: {
          title: "Ayuda",
          description: "Abra este menú y elija «Descargar manual (PDF)» para consultar la guía desde cualquier sección.",
        },
      },
      {
        element: '[data-tour="nav-accesos"]',
        popover: {
          title: "Accesos",
          description: "Según sus permisos, permite administrar usuarios y roles.",
        },
      },
      {
        element: '[data-tour="nav-actividad"]',
        popover: {
          title: "Actividad",
          description: "Según sus permisos, despliega la bitácora y el historial de búsquedas.",
        },
      },
      {
        element: '[data-tour="nav-notificaciones"]',
        popover: {
          title: "Notificaciones",
          description: "La campana separa los avisos de seguridad de las sugerencias de reposición, muestra el número de pendientes y un adelanto de los productos recomendados.",
        },
      },
      {
        element: '[data-tour="nav-sync"]',
        popover: {
          title: "Sincronizar datos",
          description: "Inicia la sincronización de los datos de DBISAM y muestra su avance. Este botón está disponible para administradores.",
        },
      },
      {
        element: '[data-tour="nav-tema"]',
        popover: {
          title: "Cambiar tema",
          description: "Alterna entre la apariencia clara y la oscura.",
        },
      },
      {
        element: '[data-tour="nav-salir"]',
        popover: {
          title: "Cerrar sesión",
          description: "Termina su sesión de forma segura.",
        },
      },
      {
        element: '[data-tour="nav-menu-toggle"]',
        popover: {
          title: "Menú adaptable",
          description: "En pantallas pequeñas, abre o cierra los enlaces de navegación.",
        },
      },
      {
        element: '[data-tour="dashboard-intro"]',
        popover: {
          title: "Resumen de la operación",
          description: "Este panel reúne los datos del catálogo de la aplicación y las existencias sincronizadas desde A2, en secciones separadas.",
        },
      },
      {
        element: '[data-tour="dashboard-acciones"]',
        popover: {
          title: "Acciones y ayuda",
          description: "Busque o cargue catálogos según sus permisos. El botón de ayuda vuelve a iniciar esta guía.",
        },
      },
      {
        element: '[data-tour="dashboard-catalogo"]',
        popover: {
          title: "Catálogo comercial",
          description: "Estos indicadores resumen los productos, proveedores y catálogos procesados por la aplicación.",
        },
      },
      {
        element: '[data-tour="dashboard-inventario"]',
        popover: {
          title: "Inventario externo",
          description: "Las tarjetas cuentan referencias con stock positivo, agotadas, con stock negativo o sin fila de existencia. La fila faltante significa stock desconocido, no cero. Debajo puede revisar la distribución por categoría y descargar los datos en Excel.",
        },
      },
      {
        element: '[data-tour="dashboard-db-pastel-stock"]',
        popover: {
          title: "Productos con mayor existencia",
          description: "El pastel compara hasta cinco productos y agrega el resto como “Otros productos”. La leyenda muestra código, unidades y porcentaje sobre las existencias positivas.",
        },
      },
      {
        element: '[data-tour="dashboard-db-categorias"]',
        popover: {
          title: "Existencias registradas por categoría",
          description: "Las barras suman las cantidades registradas de los productos por categoría, incluidas las cantidades cero o negativas. Las referencias sin categoría se agrupan como “Sin categoría”; productos sin fila de existencia se excluyen.",
        },
      },
      {
        element: '[data-tour="dashboard-grafica"]',
        popover: {
          title: "Actividad de cargas",
          description: "Consulte cuántos catálogos se procesaron por día durante los últimos 30 días.",
        },
      },
    ],
    "estadisticas-ventas": [
      {
        element: '[data-tour="nav-header"]',
        popover: {
          title: "Navegación principal",
          description: "El acceso a este módulo depende de su permiso de estadísticas de ventas.",
        },
      },
      {
        element: '[data-tour="estadisticas-ventas-intro"]',
        popover: {
          title: "Estadísticas de ventas",
          description: "Consulte las ventas sincronizadas en PostgreSQL. Debajo de cada estadística encontrará un botón «Descargas» con los datos correspondientes en Excel.",
        },
      },
      {
        element: '[data-tour="estadisticas-ventas-configuracion"]',
        popover: {
          title: "Período inicial",
          description: "Configure si el módulo debe abrir con el mes actual o con un rango personalizado guardado en su cuenta.",
          side: "left",
          align: "start",
        },
      },
      {
        element: '[data-tour="estadisticas-ventas-filtros"]',
        popover: {
          title: "Período de consulta",
          description: "Seleccione hoy, ayer, esta semana, este mes, este año o indique un rango personalizado.",
        },
      },
      {
        element: '[data-tour="estadisticas-ventas-resumen"]',
        popover: {
          title: "Resumen",
          description: "El total neto es facturado, no cobrado; ventas válidas son operaciones vigentes con detalle. El promedio divide el total neto entre esas operaciones y productos sin ventas incluye referencias sin unidades netas positivas. Los importes en USD con BCV se calculan convirtiendo cada total diario con la tasa aplicable a su fecha y sumando; la tasa interna usa el valor vigente al consultar.",
        },
      },
      {
        element: '[data-tour="estadisticas-ventas-tendencia"]',
        popover: {
          title: "Evolución",
          description: "El gráfico combina monto neto y unidades; también puede consultar los mismos datos en una tabla accesible.",
        },
      },
      {
        element: '[data-tour="estadisticas-ventas-rankings"]',
        popover: {
          title: "Productos vendidos",
          description: "Los gráficos circulares comparan las unidades netas de los cinco más vendidos y los cinco menos vendidos con ventas. Cada porcentaje se calcula dentro de su grupo.",
        },
      },
      {
        element: '[data-tour="estadisticas-ventas-nota"]',
        popover: {
          title: "Alcance de los montos",
          description: "El total neto de la factura no equivale al dinero cobrado.",
        },
      },
    ],
    login: [
      {
        element: '[data-tour="login-usuario"]',
        popover: {
          title: "Identifíquese",
          description: "Ingrese el nombre de usuario asignado por el administrador.",
        },
      },
      {
        element: '[data-tour="login-clave"]',
        popover: {
          title: "Contraseña",
          description: "Escriba la contraseña de su cuenta. Puede usar el control del ojo para verla mientras la escribe.",
        },
      },
      {
        element: '[data-tour="login-enviar"]',
        popover: {
          title: "Entrar al sistema",
          description: "Cuando complete los campos obligatorios, seleccione Entrar.",
        },
      },
    ],
    buscador: [
      {
        element: '[data-tour="buscador-filtros"]',
        popover: {
          title: "Filtre el catálogo",
          description: "Cada campo tiene su propio historial. Las búsquedas con producto y proveedor aparecen en ambos; al elegir una, solo se completa ese campo. La lupa busca y «Limpiar filtros» restablece los campos.",
        },
      },
      {
        element: '[data-tour="buscador-ejemplos"]',
        popover: {
          title: "Pruebe una búsqueda",
          description: "Estos atajos completan consultas de ejemplo para iniciar rápidamente.",
        },
      },
      {
        element: '[data-tour="buscador-resultados"]',
        popover: {
          title: "Resultados",
          description: "Aquí aparecen los productos encontrados. Puede ordenar las columnas, cambiar la cantidad por página y abrir la ficha del producto.",
        },
      },
      {
        element: '[data-tour="buscador-fuentes"]',
        popover: {
          title: "Fuentes de catálogo",
          description: "Consulte las cargas disponibles. Las acciones para cargar o eliminar archivos dependen de sus permisos.",
        },
      },
    ],
    chat: [
      {
        element: '[data-tour="chat-sesiones"]',
        popover: {
          title: "Conversaciones",
          description: "Aquí puede volver a sus conversaciones guardadas en esta cuenta.",
        },
      },
      {
        element: '[data-tour="chat-conversacion"]',
        popover: {
          title: "Respuestas del chat",
          description: "Las respuestas usan el catálogo, las existencias y las ventas del espejo PostgreSQL sincronizado desde A2.",
        },
      },
      {
        element: '[data-tour="chat-sugerencias"]',
        popover: {
          title: "Preguntas sugeridas",
          description: "Mientras escribe, desde 3 caracteres verá preguntas parecidas; al elegir una se completa el cuadro sin enviarse. En modo estándar, los ejemplos se agrupan por inventario, ventas y producto; en Modo Administrativo se muestran solo sus preguntas.",
        },
      },
      {
        element: '[data-tour="chat-redactor"]',
        popover: {
          title: "Escriba una consulta",
          description: "Puede consultar el catálogo, las existencias, ventas del día o del mes y unidades vendidas por producto. Los mínimos y productos agotados aún no están disponibles.",
        },
      },
      {
        element: '[data-tour="chat-modo-administrativo"]',
        popover: {
          title: "Modo Administrativo",
          description: "Solo las cuentas autorizadas ven este icono. Al activarlo, el chat y las preguntas sugeridas se limitan a reportes administrativos de ventas; desactívelo para volver a las consultas normales.",
        },
      },
      {
        element: '[data-tour="chat-estado"]',
        popover: {
          title: "Fuente de datos",
          description: "El chat consulta el espejo PostgreSQL; si no está disponible o sincronizado, aquí se mostrará el aviso.",
        },
      },
    ],
    fuentes: [
      {
        element: '[data-tour="fuentes-archivos"]',
        popover: {
          title: "Cargue catálogos",
          description: "Seleccione archivos PDF, XLSX, DOCX o TXT permitidos. La vista previa se revisa antes de guardar el lote.",
        },
      },
      {
        element: '[data-tour="fuentes-lista"]',
        popover: {
          title: "Historial de fuentes",
          description: "Busque, revise y gestione los catálogos según las capacidades de su cuenta.",
        },
      },
      {
        element: '[data-tour="fuentes-prueba"]',
        popover: {
          title: "Prueba de extracción",
          description: "En desarrollo puede inspeccionar la extracción sin guardar archivos ni productos.",
        },
      },
    ],
    visor: [
      {
        element: '[data-tour="visor-producto"]',
        popover: {
          title: "Producto de origen",
          description: "El título y el estado indican qué producto se está localizando en el catálogo original.",
        },
      },
      {
        element: '[data-tour="visor-origen"]',
        popover: {
          title: "Vista del catálogo",
          description: "El archivo se muestra aquí cuando el tipo de catálogo permite visualizarlo en el navegador.",
        },
      },
      {
        element: '[data-tour="visor-descarga"]',
        popover: {
          title: "Descargar original",
          description: "Use este enlace para guardar una copia del archivo fuente cuando esté disponible.",
        },
      },
    ],
    usuarios: [
      {
        element: '[data-tour="usuarios-lista"]',
        popover: {
          title: "Cuentas registradas",
          description: "Revise identidad, nombre de usuario, rol y estado de cada cuenta.",
        },
      },
      {
        element: '[data-tour="usuarios-crear"]',
        popover: {
          title: "Registrar usuario",
          description: "Abra el formulario para crear una cuenta. Los campos obligatorios y el rol determinan su acceso.",
        },
      },
    ],
    "usuarios-administrativa": [
      {
        element: '[data-tour="usuarios-acceso-administrativo"]',
        popover: {
          title: "Acceso Administrativo",
          description: "Solo la cuenta admin controla estas concesiones individuales. Ningún rol las otorga ni las hereda.",
        },
      },
    ],
    "modal-usuario": [
      {
        element: '[data-tour="usuario-cedula"]',
        popover: {
          title: "Cédula",
          description: "Obligatoria y única. Puede indicar el número con o sin el prefijo de nacionalidad.",
        },
      },
      {
        element: '[data-tour="usuario-nombre"]',
        popover: {
          title: "Nombre",
          description: "Obligatorio: escriba el nombre de la persona.",
        },
      },
      {
        element: '[data-tour="usuario-apellido"]',
        popover: {
          title: "Apellido",
          description: "Obligatorio: escriba el apellido de la persona.",
        },
      },
      {
        element: '[data-tour="usuario-usuario"]',
        popover: {
          title: "Nombre de usuario",
          description: "Obligatorio y único. La persona lo usará para identificarse.",
        },
      },
      {
        element: '[data-tour="usuario-rol"]',
        popover: {
          title: "Rol de acceso",
          description: "Obligatorio. Seleccione el perfil de permisos que tendrá la cuenta; asignar el rol protegido de administrador requiere autorización.",
        },
      },
      {
        element: '[data-tour="usuario-password"]',
        popover: {
          title: "Contraseña inicial",
          description: "Obligatoria al registrar: entre 8 y 64 caracteres. Entréguela por un canal seguro.",
        },
      },
      {
        element: '[data-tour="usuario-password-confirmacion"]',
        popover: {
          title: "Confirmar contraseña",
          description: "Obligatoria. Repita exactamente la contraseña inicial.",
        },
      },
      {
        element: '[data-tour="usuario-imagen"]',
        popover: {
          title: "Imagen de perfil",
          description: "Opcional. Acepte JPEG, PNG o WebP de hasta 2 MB; si no elige una, se usará el avatar predeterminado.",
        },
      },
    ],
    "password-temporal": [
      {
        element: '[data-tour="password-temporal-aviso"]',
        popover: {
          title: "Clave de un solo uso",
          description: "La contraseña temporal solo se muestra ahora. Cópiela y entréguela por un canal seguro.",
        },
      },
      {
        element: '[data-tour="password-temporal-clave"]',
        popover: {
          title: "Contraseña generada",
          description: "Este campo es de solo lectura y contiene la clave temporal de la cuenta.",
        },
      },
      {
        element: '[data-tour="password-temporal-copiar"]',
        popover: {
          title: "Copiar la clave",
          description: "Copie la contraseña antes de cerrar esta ventana. La persona deberá cambiarla al iniciar sesión.",
        },
      },
    ],
    roles: [
      {
        element: '[data-tour="roles-busqueda"]',
        popover: {
          title: "Buscar roles",
          description: "Filtre por nombre, descripción o capacidad asignada.",
        },
      },
      {
        element: '[data-tour="roles-lista"]',
        popover: {
          title: "Roles del sistema",
          description: "Revise los perfiles disponibles, sus capacidades y las acciones habilitadas para cada uno.",
        },
      },
      {
        element: '[data-tour="roles-crear"]',
        popover: {
          title: "Registrar un rol",
          description: "Cree un perfil personalizado y asígnele solo las capacidades necesarias.",
        },
      },
    ],
    "modal-rol": [
      {
        element: '[data-tour="rol-nombre"]',
        popover: {
          title: "Nombre del rol",
          description: "Obligatorio y único: use minúsculas, números, guiones o guiones bajos; entre 2 y 50 caracteres.",
        },
      },
      {
        element: '[data-tour="rol-descripcion"]',
        popover: {
          title: "Descripción",
          description: "Opcional. Explique brevemente el uso previsto del rol; máximo 255 caracteres.",
        },
      },
      {
        element: '[data-tour="rol-capacidades"]',
        popover: {
          title: "Capacidades",
          description: "Marque las acciones que podrán realizar las cuentas con este rol. El catálogo disponible es fijo y el rol administrador está protegido.",
        },
      },
    ],
    "detalle-rol": [
      {
        element: '[data-tour="rol-detalle-permisos"]',
        popover: {
          title: "Capacidades asignadas",
          description: "Esta lista resume las acciones que puede realizar el rol seleccionado.",
        },
      },
    ],
    bitacora: [
      {
        element: '[data-tour="bitacora-desde"]',
        popover: {
          title: "Fecha inicial",
          description: "Opcional. Limite la consulta a eventos desde esta fecha.",
        },
      },
      {
        element: '[data-tour="bitacora-hasta"]',
        popover: {
          title: "Fecha final",
          description: "Opcional. Limite la consulta a eventos hasta esta fecha.",
        },
      },
      {
        element: '[data-tour="bitacora-usuario"]',
        popover: {
          title: "Usuario",
          description: "Opcional. Filtre por el nombre de usuario registrado en el evento.",
        },
      },
      {
        element: '[data-tour="bitacora-modulo"]',
        popover: {
          title: "Módulo",
          description: "Opcional. Seleccione un módulo para acotar los eventos.",
        },
      },
      {
        element: '[data-tour="bitacora-ip"]',
        popover: {
          title: "Dirección IP",
          description: "Opcional. Filtre por una dirección IPv4 o IPv6.",
        },
      },
      {
        element: '[data-tour="bitacora-limite"]',
        popover: {
          title: "Cantidad de eventos",
          description: "Elija cuántos registros mostrar por consulta; la opción inicial es 10.",
        },
      },
      {
        element: '[data-tour="bitacora-eventos"]',
        popover: {
          title: "Eventos registrados",
          description: "Los eventos más recientes aparecen primero. La bitácora es inmutable y solo se consulta.",
        },
      },
    ],
    "historial-busquedas": [
      {
        element: '[data-tour="historial-global-desde"]',
        popover: {
          title: "Fecha inicial",
          description: "Opcional. Limite las búsquedas registradas desde esta fecha.",
        },
      },
      {
        element: '[data-tour="historial-global-hasta"]',
        popover: {
          title: "Fecha final",
          description: "Opcional. Limite las búsquedas registradas hasta esta fecha.",
        },
      },
      {
        element: '[data-tour="historial-global-usuario"]',
        popover: {
          title: "Usuario",
          description: "Opcional. Filtre por el nombre de la cuenta que realizó la búsqueda.",
        },
      },
      {
        element: '[data-tour="historial-global-rol"]',
        popover: {
          title: "Rol",
          description: "Opcional. Muestre solo las búsquedas de un rol, incluido el administrador.",
        },
      },
      {
        element: '[data-tour="historial-global-texto"]',
        popover: {
          title: "Texto buscado",
          description: "Opcional. Filtre por una palabra o frase de la consulta.",
        },
      },
      {
        element: '[data-tour="historial-global-limite"]',
        popover: {
          title: "Cantidad de eventos",
          description: "Elija cuántos registros mostrar por página; la opción inicial es 50 y el máximo es 100.",
        },
      },
      {
        element: '[data-tour="historial-global-eventos"]',
        popover: {
          title: "Búsquedas registradas",
          description: "Las búsquedas más recientes aparecen primero. Esta vista es de solo lectura y cada consulta queda auditada.",
        },
      },
    ],
    notificaciones: [
      {
        element: '[data-tour="notificaciones-intro"]',
        popover: {
          title: "Centro de notificaciones",
          description: "Revise en una sola bandeja los avisos reales de Seguridad y Reposición.",
        },
      },
      {
        element: '[data-tour="notificaciones-bandejas"]',
        popover: {
          title: "Bandejas",
          description: "La bandeja de entrada, los avisos pospuestos y los completados son estados distintos.",
        },
      },
      {
        element: '[data-tour="notificaciones-motivos"]',
        popover: {
          title: "Motivo",
          description: "Filtre la bandeja por avisos de Seguridad o sugerencias de Reposición.",
        },
      },
      {
        element: '[data-tour="notificaciones-acciones"]',
        popover: {
          title: "Acciones de selección",
          description: "Seleccione avisos para completarlos o marcarlos como leídos. Leer no los completa.",
        },
      },
      {
        element: '[data-tour="notificaciones-no-leidas"]',
        popover: {
          title: "Solo no leídas",
          description: "Active este filtro para revisar únicamente los avisos que todavía no ha leído.",
        },
      },
      {
        element: '[data-tour="notificaciones-lista"]',
        popover: {
          title: "Lista cronológica",
          description: "El punto azul y el título en negrita indican un aviso no leído. Puede completarlo o posponerlo hasta mañana.",
        },
      },
    ],
    perfil: [
      {
        element: '[data-tour="perfil-resumen"]',
        popover: {
          title: "Sus datos de cuenta",
          description: "Revise su identidad, nombre de usuario y rol vigente.",
        },
      },
      {
        element: '[data-tour="perfil-password-actual"]',
        popover: {
          title: "Contraseña actual",
          description: "Obligatoria para confirmar el cambio de contraseña.",
        },
      },
      {
        element: '[data-tour="perfil-password-nueva"]',
        popover: {
          title: "Contraseña nueva",
          description: "Obligatoria: use entre 8 y 128 caracteres y combine letras y números.",
        },
      },
      {
        element: '[data-tour="perfil-password-confirmacion"]',
        popover: {
          title: "Confirmación",
          description: "Obligatoria. Repita la contraseña nueva exactamente.",
        },
      },
    ],
    "modal-perfil": [
      {
        element: '[data-tour="perfil-editar-nombre"]',
        popover: {
          title: "Nombre",
          description: "Obligatorio: escriba al menos 2 caracteres.",
        },
      },
      {
        element: '[data-tour="perfil-editar-apellido"]',
        popover: {
          title: "Apellido",
          description: "Obligatorio: escriba al menos 2 caracteres.",
        },
      },
      {
        element: '[data-tour="perfil-editar-cedula"]',
        popover: {
          title: "Cédula",
          description: "Obligatoria y única; debe tener entre 5 y 20 caracteres.",
        },
      },
      {
        element: '[data-tour="perfil-editar-usuario"]',
        popover: {
          title: "Usuario",
          description: "Obligatorio y único; debe tener entre 4 y 50 caracteres.",
        },
      },
      {
        element: '[data-tour="perfil-editar-foto"]',
        popover: {
          title: "Fotografía",
          description: "Opcional: elija JPEG, PNG o WebP de hasta 2 MB. Puede quitar la imagen existente.",
        },
      },
    ],
    configuracion: [
      {
        element: '[data-tour="config-sistema"]',
        popover: {
          title: "Información del sistema",
          description: "Consulte el nombre de la instalación, versión, vigencia de sesión y empresa.",
        },
      },
      {
        element: '[data-tour="perfil-resumen"]',
        popover: {
          title: "Perfil personal",
          description: "Consulte sus datos y abra el editor para actualizar nombre, usuario, cédula o fotografía.",
        },
      },
      {
        element: '[data-tour="perfil-password-actual"]',
        popover: {
          title: "Seguridad",
          description: "Use esta sección para confirmar la contraseña actual y actualizarla de forma segura.",
        },
      },
      {
        element: '[data-tour="config-diagnostico"]',
        popover: {
          title: "Estado técnico",
          description: "Si su cuenta tiene permiso de diagnóstico, aquí verá el estado de servicios y límites, sin secretos.",
        },
      },
      {
        element: '[data-tour="config-sincronizacion"]',
        popover: {
          title: "Sincronización DBISAM",
          description: "Consulte el estado de la sincronización de la fuente DBISAM hacia PostgreSQL.",
        },
      },
      {
        element: '[data-tour="config-sync-estado"]',
        popover: {
          title: "Estado y última ejecución",
          description: "Revise si hay un proceso activo y cuándo comenzó y terminó la ejecución más reciente.",
        },
      },
      {
        element: '[data-tour="config-sync-configuracion"]',
        popover: {
          title: "Fuentes y programación",
          description: "Vea si la ejecución automática está habilitada, su intervalo y las fuentes de datos configuradas.",
        },
      },
      {
        element: '[data-tour="config-sync-metricas"]',
        popover: {
          title: "Resultados de la ejecución",
          description: "Las cantidades corresponden a la ejecución más reciente; no representan una estimación del progreso.",
        },
      },
      {
        element: '[data-tour="config-sync-conjuntos"]',
        popover: {
          title: "Detalle por conjunto",
          description: "Expanda este acordeón para comparar lecturas, escrituras, incidencias y fechas de carga y reconciliación.",
        },
      },
      {
        element: '[data-tour="config-sync-incidencias"]',
        popover: {
          title: "Incidencias recientes",
          description: "Expanda este acordeón para revisar las claves y motivos reportados por el sincronizador.",
        },
      },
      {
        element: '[data-tour="config-reposicion"]',
        popover: {
          title: "Sugerencias de reposición",
          description: "Configure el período de ventas, la cobertura de stock y la frecuencia de los avisos.",
        },
      },
      {
        element: '[data-tour="config-reposicion-calculo"]',
        popover: {
          title: "Cómo se calcula",
          description: "Las sugerencias comparan ventas históricas con las existencias del depósito elegido; no modifican el inventario.",
        },
      },
      {
        element: '[data-tour="config-respaldos"]',
        popover: {
          title: "Respaldos",
          description: "Proteja las dos bases de datos y los catálogos originales. Se conserva un solo archivo en la carpeta configurada del PC anfitrión.",
        },
      },
      {
        element: '[data-tour="config-respaldos-programacion"]',
        popover: {
          title: "Programación semanal",
          description: "Active o desactive el respaldo automático y elija el día y la hora de Venezuela.",
        },
      },
      {
        element: '[data-tour="config-respaldos-manual"]',
        popover: {
          title: "Crear respaldo",
          description: "Solicite un respaldo inmediato y espere a que el servicio confirme que terminó correctamente.",
        },
      },
      {
        element: '[data-tour="config-respaldos-restaurar"]',
        popover: {
          title: "Restaurar respaldo",
          description: "Reemplace los datos actuales con el último respaldo. Antes se creará una copia del estado actual.",
        },
      },
      {
        element: '[data-tour="config-desarrollador"]',
        popover: {
          title: "Información del proyecto",
          description: "Consulte los datos del desarrollador y el repositorio.",
        },
      },
    ],
    "revision-fuentes": [
      {
        element: '[data-tour="revision-precios"]',
        popover: {
          title: "Columna de precio",
          description: "Si el archivo ofrece varias columnas de precio, seleccione la que corresponde a la cotización que desea importar.",
        },
      },
      {
        element: '[data-tour="revision-vendedor"]',
        popover: {
          title: "Vendedor",
          description: "Opcional. Use letras, espacios, apóstrofes, puntos o guiones.",
        },
      },
      {
        element: '[data-tour="revision-telefono"]',
        popover: {
          title: "Teléfono",
          description: "Opcional. Indique entre 7 y 15 dígitos; puede usar +, espacios, paréntesis, puntos o guiones.",
        },
      },
      {
        element: '[data-tour="revision-correo"]',
        popover: {
          title: "Correo del proveedor",
          description: "Opcional. Use un correo con dominio válido, por ejemplo nombre@dominio.com.",
        },
      },
      {
        element: '[data-tour="revision-moneda"]',
        popover: {
          title: "Moneda",
          description: "Seleccione USD o VES para indicar la moneda de la cotización.",
        },
      },
      {
        element: '[data-tour="revision-continuar"]',
        popover: {
          title: "Continuar con la revisión",
          description: "Confirme la información comercial para continuar. Si no se indica IVA, la oferta se guarda sin IVA.",
        },
      },
    ],
    "detalle-producto": [
      {
        element: '[data-tour="producto-ficha"]',
        popover: {
          title: "Ficha del producto",
          description: "Aquí se muestran los datos registrados del producto seleccionado.",
        },
      },
      {
        element: '[data-tour="producto-proveedor"]',
        popover: {
          title: "Proveedor",
          description: "Revise la información del proveedor asociada a este producto.",
        },
      },
      {
        element: '[data-tour="producto-catalogo"]',
        popover: {
          title: "Catálogo de origen",
          description: "Consulte el archivo fuente y sus observaciones cuando estén disponibles.",
        },
      },
      {
        element: '[data-tour="producto-ofertas"]',
        popover: {
          title: "Ofertas",
          description: "Revise las ofertas registradas para este producto.",
        },
      },
    ],
  };
})();
