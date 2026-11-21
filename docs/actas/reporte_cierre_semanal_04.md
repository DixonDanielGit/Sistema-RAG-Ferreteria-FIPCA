# Reporte de cierre — Semana 4

| Campo | Detalle |
|---|---|
| **Proyecto** | Sistema Web de Gestión de Inventario y Buscador Comercial |
| **Empresa** | FERRE-INVERSIONES PEREZ C.A. |
| **Desarrollador** | Dixon Daniel Bastias Hernandez |
| **Período reportado** | Semana 4 — Cierre Beta y estabilidad del MVP |
| **Fecha de elaboración** | 21 de noviembre de 2026 |
| **Estado** | Fase Beta estabilizada; versión lista para despliegue y prueba en entorno real |
| **Base del reporte** | [Lista de tareas y checklist de ejecución](../../prompts/lista_de_tareas_y_checklist_de_ejecucion_del_proyecto.md) |
| **Continuidad** | [Reporte de cierre de Semana 1](./reporte_cierre_semanal_01.md) · [Reporte de cierre de Semana 2](./reporte_cierre_semanal_02.md) · [Reporte de cierre de Semana 3](./reporte_cierre_semanal_03.md) |

## 1. Resumen ejecutivo

Durante la Semana 4 se cerró la fase Beta del prototipo, iniciada al final de la Semana 3. Esta versión permitió demostrar el funcionamiento general del sistema, identificar errores reales y corregir la mayoría de las dificultades detectadas.

El resultado de esta semana es una versión considerablemente más estable del **Buscador Comercial**. El sistema permite consultar los productos registrados, cargar catálogos de proveedores, revisar los datos extraídos y mostrar los resultados comerciales sin generar respuestas inventadas. También se consolidaron controles de seguridad, manejo de errores y pruebas específicas del proceso de carga y búsqueda.

La fase Beta no significa que el desarrollo haya terminado, sino que el sistema ya puede utilizarse como prototipo controlado. La continuidad con errores ocasionales puede existir en formatos de catálogo muy particulares o en situaciones no aparecidas durante las pruebas locales.

## 2. Actividades completadas durante la Semana 4

### Consolidación del Buscador Comercial

- Consolidé la búsqueda directa sobre los productos almacenados en PostgreSQL.
- Implementé la búsqueda Full-Text (búsqueda avanzada por texto) 
- Integré el buscador en una interfaz web adaptable para computadora y teléfono.
- Configuré el sistema para mostrar producto, precio, proveedor y contacto comercial cuando esa información está disponible.
- Confirmé que el buscador no utiliza inteligencia artificial ni servicios externos durante una consulta.

### Mejora del proceso de carga de catálogos

- Consolidé la lectura de archivos PDF, XLSX, DOCX mediante programas locales.
- Añadí múltiples estrategias de extracción para catálogos PDF con tablas, fichas o cuadros.
- Mejoré el reconocimiento de códigos, nombres, precios, proveedores y datos de contacto.
- Mantuve la actualización de productos por código sin modificar el stock registrado.
- Validé que los datos del proveedor y el archivo de origen queden asociados a la información cargada.
- Incorporé límites de tamaño, cantidad de archivos, filas, páginas y contenido comprimido para evitar que un archivo afecte al servidor.
- Reforcé el procesamiento independiente: si un archivo falla, los demás archivos del lote pueden continuar.

### Correcciones aplicadas

- Mejoré la respuesta ante archivos dañados, encabezados incompletos, formatos incompatibles y precios ilegibles.
- Corregí problemas encontrados en la lectura de catálogos Excel y en formatos particulares de catálogos PDF.
- Incorporé la limpieza segura del nombre de archivo para impedir rutas o nombres que puedan escribir fuera de la carpeta de cargas.
- Evité que los mensajes de error y los registros de actividad expongan valores de las filas del catálogo.

### Seguridad y estabilidad

- Se verificó que las consultas y el proceso ETL no ejecuten modelos de inteligencia artificial ni utilicen APIs externas.
- Las consultas del usuario se envían como parámetros protegidos a PostgreSQL (base de datos).
- Los permisos existentes, el control de usuarios y la protección por token se mantienen vigentes.
- Las credenciales reales permanecen fuera del repositorio y no se muestran en registros o mensajes.
- Se reforzó el aislamiento de cada archivo dentro de un lote.

## 3. Pruebas realizadas

### Pruebas de fallos del proceso ETL

Se verificaron archivos corruptos, codificaciones incompatibles, cabeceras incompletas, precios inválidos, formatos no permitidos y límites de procesamiento.

- Resultado: **13 pruebas aprobadas**.
- Se confirmó que un archivo defectuoso no detiene los demás archivos del lote.
- Se confirmó que las filas válidas de un archivo parcial continúan disponibles.

### Pruebas de seguridad

Se revisaron la consulta SQL, las búsquedas con comodines, el nombre seguro de los archivos, los mensajes de error, los registros de actividad y las credenciales de configuración.

- Resultado: **9 pruebas aprobadas**.
- Las dos correcciones principales fueron la limpieza de la plantilla `.env.example` y la protección de datos sensibles en la configuración.

### Verificación de funcionamiento sin inteligencia artificial

Se verificó que el buscador y el proceso activo de lectura de catálogos no importen SDK de proveedores, modelos de lenguaje, embeddings ni servicios externos.

- Resultado: **6 pruebas aprobadas**.
- Esto confirma que la búsqueda actual se resuelve localmente en base de datos y que el procesamiento del catálogo no depende de servicios pagados por consulta.

### Relevancia y rendimiento del buscador

Se realizaron mediciones sobre catálogos reales y fichas representativas. La medición final utilizó una muestra de **8.000 productos**, con ajustes de pesos y sinónimos locales.

- En una prueba final sobre 34 consultas representativas, las 34 encontraron el resultado esperado dentro de las primeras 100 coincidencias.
- El objetivo de rendimiento fue mantener el 95 % de las consultas por debajo de 100 milisegundos.
- La medición final obtuvo un p95 de aproximadamente **83,64 ms** en el endpoint completo.
- Las mediciones pueden variar según el equipo, la carga del servidor y la cantidad de datos almacenados.

## 4. Principales errores corregidos

| Error detectado | Corrección aplicada |
|---|---|
| Una cabecera incompleta podía mostrarse como un error de precio en todas las filas. | Se agregó la revisión separada de columnas obligatorias y ahora el mensaje identifica la columna faltante. |
| Algunos formatos o catálogos particulares no se podían extraer correctamente. | Se añadieron estrategias específicas para PDF, Excel y estructuras de fichas o cuadros. |
| Los nombres externos podían contener rutas peligrosas. | El nombre se reduce al archivo seguro y se conserva el contenido recibido sin usar rutas proporcionadas por el usuario. |
| Una consulta podía interpretar comodines como parte de una búsqueda amplia. | Los caracteres `%`, `_` y `\` se convierten en búsquedas literales. |
| La configuración podía mostrar credenciales al representarse internamente. | Los campos sensibles quedan excluidos de la representación automática y no se imprimen. |
| La plantilla de entorno contenía datos duplicados o valores parecidos a claves reales. | Se sustituyó el contenido por marcadores seguros y se eliminaron duplicados. |
| Los catálogos defectuosos podían confundir al usuario. | Los errores ahora informan el formato o límite que impidió procesar el archivo. |

## 5. Resultado práctico para la empresa

| Antes de la Semana 4 | Al cierre de la Semana 4 |
|---|---|
| El prototipo Beta tenía la interfaz y el flujo básico, pero presentaba casos y mensajes que necesitaban corrección. | La búsqueda, la carga y la presentación de resultados están más consolidadas y cuentan con controles adicionales de estabilidad. |
| Los catálogos debían revisarse manualmente ante formatos particulares o errores de extracción. | El sistema reconoce y normaliza varios formatos y explica claramente cuando un archivo no puede procesarse. |
| Las consultas de búsqueda podían comportarse de forma diferente según el término usado. | La búsqueda combina coincidencia directa, prefijos, sinónimos locales y respaldo por texto parcial. |
| La estabilidad dependía principalmente de pruebas locales. | Se incorporaron pruebas de fallos, seguridad, funcionamiento sin IA y medición de la velocidad. |
| Los errores encontrados podían afectar la percepción de la versión Beta. | La gran mayoría de los problemas identificados fue corregida antes de la prueba en uso real. |

El beneficio principal es que el personal puede actualizar y consultar el catálogo desde una aplicación web, sin transcribir manualmente los datos ni depender de una conversación con un asistente. El resultado mostrado procede de productos registrados en el sistema y no incluye respuestas generadas por una inteligencia artificial.

## 6. Estado actual y límites conocidos

- La fase Beta cerrada dejó implementado el flujo básico de carga, revisión, almacenamiento y búsqueda.
- La gran mayoría de los errores detectados en pruebas locales fue corregida.
- Algunos catálogos con diseños completamente diferentes pueden necesitar ajustes adicionales de extracción.
- Los resultados en uso real pueden variar según la calidad y la presentación de los catálogos de cada proveedor.
- El sistema no inventa productos, proveedores ni precios; si no encuentra coincidencias, devuelve una respuesta vacía.

## 7. Próximo paso — Despliegue en VPS en la Semana 5

El objetivo de la próxima semana es subir el proyecto a un **VPS** (yo recomiendo Hostgator). Un VPS es un servidor privado virtual ubicado en la nube que mantiene el sistema encendido y disponible por Internet las 24 horas del día.
Este paso es fundamental para darle un uso real al sistema en un entorno productivo. Las pruebas locales son útiles, pero no pueden representar todas las condiciones de uso diario. Un servidor público permitirá comprobar el rendimiento con varias personas, la estabilidad durante períodos prolongados y casos de uso o fallos ocultos que todavía no aparecen en el equipo de desarrollo.
Al estar alojado en el VPS, cualquier miembro autorizado podrá ingresar desde una computadora o un teléfono móvil utilizando sus propias credenciales de usuario y contraseña, sin importar su ubicación física.
El despliegue permitirá evaluar el sistema bajo condiciones más cercanas a las de FERRE-INVERSIONES PEREZ C.A. y servirá como base para corregir cualquier problema adicional antes de considerarlo final.
