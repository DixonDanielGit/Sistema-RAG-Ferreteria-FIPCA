# Reporte de cierre — Semana 5

| Campo | Detalle |
|---|---|
| **Proyecto** | Sistema Web de Gestión de Inventario y Buscador Comercial |
| **Empresa** | FERRE-INVERSIONES PEREZ C.A. |
| **Desarrollador** | Dixon Daniel Bastias Hernandez |
| **Período reportado** | Semana 5 — Validación del piloto y calidad del Buscador Comercial |
| **Fecha de elaboración** | 28 de noviembre de 2026 |
| **Estado** | Validación técnica del buscador completada; conexión funcional de ventas y entregables documentales pendientes |
| **Base del reporte** | [Lista de tareas y checklist de ejecución](../../prompts/lista_de_tareas_y_checklist_de_ejecucion_del_proyecto.md) (lista que muestra las tareas y su estado) |
| **Evidencias** | [Mediciones del buscador](../mediciones_buscador_semana_5.md) · [Pruebas de fallos del ETL](../pruebas_fallos_etl_semana_5.md) (proceso que extrae y organiza los productos de los archivos) · [Revisión de seguridad](../seguridad_busqueda_etl_semana_5.md) · [Verificación sin IA](../verificacion_sin_ia_semana_5.md) |
| **Continuidad** | [Reporte de cierre de Semana 4](./reporte_cierre_semanal_04.md) · [Acta 4 de búsqueda](./acta_04_embeddings_busqueda.md) |

## 1. Resumen ejecutivo

Durante la Semana 5 se validó y ajustó el Buscador Comercial con una muestra
representativa de **8.000 productos**. Después de mejorar la ponderación del
índice, la búsqueda por prefijos y los sinónimos locales, las **34 consultas
de prueba encontraron el resultado esperado dentro de las primeras 100
coincidencias** (los primeros 100 resultados de cada búsqueda).
También se comprobaron fallos del ETL, controles de seguridad y que la búsqueda
y la ingesta no dependan de servicios externos de inteligencia artificial.
El checklist marca estas tareas técnicas de la Semana 5 como completadas; sin
embargo, el **Acta 5 formal figura pospuesta** hasta finalizar la Fase 2.

La prioridad vigente ya no es desplegar en un VPS (servidor virtual alojado en
Internet), como se planteaba al cerrar la Semana 4. Según la replanificación de
la lista de tareas, el sistema funciona en la PC anfitriona (computadora
principal que aloja el sistema) de la empresa y se accede desde la red local
(red interna de la empresa); la prioridad actual es completar la conexión con
el sistema de ventas y confirmar qué estadísticas pueden calcularse con los
datos disponibles.

## 2. Actividades realizadas durante la Semana 5

### Validación de relevancia y rendimiento

- Amplié las pruebas con **60 fichas curadas** (productos seleccionados para
  comprobar distintos tipos de búsqueda), **6.953 productos extraídos de
  seis catálogos PDF** y una muestra de **8.000 productos** para las mediciones
  de latencia (tiempo que tarda el sistema en responder).
- Comparé coincidencias exactas y parciales, códigos, mayúsculas, acentos,
  plurales, sinónimos y consultas sin resultados.

### Pruebas de fallos del ETL (proceso que lee y guarda productos de catálogos)

- Probé archivos PDF, XLSX (Excel) y DOCX (Word) dañados
  con codificación inválida, formatos no permitidos, cabeceras incompletas,
  precios ilegibles y límites de tamaño y filas.
- Comprobé que se rechace el archivo problemático con un mensaje claro, sin
  detener el resto del lote, y que se conserven las filas válidas de archivos
  parcialmente procesados.
- Corregí el mensaje de cabecera incompleta para que identifique la columna
  obligatoria que falta.

### Seguridad y funcionamiento local

- Revisé que las consultas del buscador envíen los términos por separado de
  las instrucciones a la base de datos (para evitar que el texto buscado se
  interprete como una orden), que las columnas de ordenamiento estén
  restringidas y que los comodines se traten literalmente.
- Comprobé el saneamiento de nombres de archivo y que errores y registros no
  expongan contenido de catálogos ni credenciales.
- Confirmé mediante pruebas que la búsqueda y la extracción de catálogos no
  invocan modelos  o servicios externos de inteligencia artificial.

### Avances del chat y del entorno de uso

-Se registraron avances en la interfaz del chat, el almacenamiento de
  conversaciones por usuario y un flujo demostrativo con respuestas
  deterministas sobre datos ficticios. Este flujo permite probar la
  interacción, pero no equivale a consultar ventas reales.
- El chat reconoce preguntas previstas mediante reglas. En palabras sencillas,
  identifica ciertos tipos de pregunta y responde con la información que
  conoce; no aprende ni redacta respuestas con un modelo de inteligencia
  artificial.
- El entorno indicado para la empresa es la PC anfitriona conectada a la red
  local, con una IP estática (dirección fija de esa computadora). Los equipos
  usuarios deben poder comunicarse con esa PC y la aplicación debe estar
  activa; tener una IP fija por sí sola no garantiza el acceso.

## 3. Pruebas y resultados

| Área | Resultado registrado | Observación |
|---|---:|---|
| Relevancia final | **34 de 34 consultas** con el resultado esperado en Top 100 (entre los primeros 100 resultados) | En Top 10 (los primeros 10 resultados) quedaron 26 de 34; no todas las coincidencias aparecen en la primera página. |
| Sinónimos semánticos (palabras con significado parecido) | **5 de 5** encontrados | Se utilizan equivalencias escritas previamente, no respuestas generadas por IA. |
| Latencia SQL (tiempo de consulta directa a la base de datos) | **p95 de 45,21 ms** (milisegundos; 95 de cada 100 consultas tardaron ese tiempo o menos) | Medición sobre la muestra de 8.000 productos. |
| Latencia del endpoint (tiempo de respuesta del servicio web de búsqueda) | **p95 de 83,64 ms** | Cumple el objetivo de que 95 de cada 100 búsquedas tarden menos de 100 ms en este entorno de prueba. |
| Fallos del ETL (lectura y guardado de productos de catálogos) | **13 pruebas aprobadas** | Incluyen archivos defectuosos y aislamiento de errores por archivo. |
| Seguridad de búsqueda y ETL | **9 pruebas aprobadas** | Incluyen consultas seguras a la base de datos, configuración y registros. |
| Ausencia de IA y llamadas externas | **6 pruebas aprobadas** | Verificación estática y ejecución con la red bloqueada en los caminos probados. |

El p95 mide el tiempo que no supera el 95 % de las consultas en el entorno
ensayado; no garantiza el mismo tiempo en cualquier equipo. Se observaron
valores p99 (tiempo que no supera el 99 % de las consultas) y máximos
superiores a 100 ms, especialmente en ejecuciones frías (las primeras
consultas antes de que el sistema tenga los datos listos en memoria).
El entorno, la muestra, las tablas y los comandos están descritos en
[mediciones_buscador_semana_5.md](../mediciones_buscador_semana_5.md).

## 4. Aclaraciones y límites conocidos

- **Acceso por red local:** el sistema se utiliza desde la red de la empresa
  mediante la PC anfitriona. Si no abre, se debe comprobar que el equipo esté
  en la red correcta, que el servidor y la aplicación estén activos y que se
  use la dirección indicada  permita la comunicación. No se debe cambiar
  la configuración de red sin autorización.
- **Costo del Chatbot:** el uso de las reglas y consultas locales no requiere
  suscripciones ni pagos por llamadas a servicios externos de IA. La
  comunicación entre los equipos y el servidor sí utiliza la red local ya que todo el proceso de ejecucion se realiza en la pc anfitriona.
- **Estadísticas de ventas:** la copia DBISAM (copia de prueba de los datos del
  inventario) que actualmente consulta el chat contiene datos de catálogo y
  existencias (stock). El código informa que las consultas de ventas todavía no
  están disponibles. Por ello, estadísticas como **productos más vendidos**
  no se pueden calcular hasta contar con registros de ventas (datos de cada
  transacción realizada) adecuados y validados.

- **Copias de seguridad y restauración:** aunque existen funciones de respaldo
  en la aplicación, estas y, especialmente, la restauración siguen en fase de
  pruebas. No deben considerarse un mecanismo de recuperación ya validado ni
  utilizarse como único respaldo de la información hasta completar las
  verificaciones.

## 5. Resultado práctico para la empresa

| Antes de la Semana 5 | Al cierre de la Semana 5 |
|---|---|
| La búsqueda encontraba resultados, pero algunos plurales, prefijos y términos equivalentes no aparecían entre las primeras coincidencias. | Se añadieron ajustes de prioridad, prefijos y sinónimos; las 34 consultas de evaluación encuentran el resultado esperado entre los primeros 100 resultados. |
| No se contaba con una medición documentada del tiempo de respuesta sobre una muestra de 8.000 productos. | El servicio web de búsqueda obtuvo un p95 (95 de cada 100 búsquedas tardaron ese tiempo o menos) de 83,64 ms en el entorno medido, por debajo del objetivo de 100 ms. |
| Los errores de archivos y de seguridad requerían más comprobaciones. | Se añadieron pruebas reproducibles para fallos del ETL, manejo seguro de búsquedas y ausencia de dependencias de IA externa. |
| La disponibilidad de estadísticas de ventas podía confundirse con las consultas de existencias. | Se aclara que la copia de prueba permite consultar existencias, pero no calcular ventas ni productos más vendidos sin datos de transacciones validados. |

El resultado principal es un buscador más preciso y medido, que trabaja con
datos guardados en la base local. Las métricas descritas se refieren a pruebas
del buscador y no deben interpretarse como una validación de estadísticas de
ventas del negocio.

## 6. Estado del proyecto y pendientes

- **Semanas 1 a 4:** el checklist mantiene completadas las etapas de
  infraestructura, seguridad, interfaz, ingesta y MVP del Buscador Comercial.
- **Semana 5:** las tareas técnicas de relevancia, rendimiento, seguridad y
  fallos del ETL aparecen completadas. El **Acta 5** sigue pospuesta hasta
  finalizar la Fase 2.
- **Fase 2 — prioridad actual:** el checklist registra avances del chat,
  conversaciones, reglas deterministas (instrucciones predefinidas) y la
  preparación de la conexión de solo lectura (permite consultar los datos,
  pero no modificarlos). El chat de inventario actual se apoya en una copia
  de prueba; la disponibilidad de ventas reales debe confirmarse antes de
  habilitar estadísticas comerciales.
- **Pendientes señalados en el checklist:** documentar el esquema de ventas,
  terminar el manejo de entidades necesarias, validar las respuestas y
  estadísticas, comparar existencias reales, completar métricas y tablero,
  probar permisos, latencia y trazabilidad, y emitir el acta de la Fase 2.
- **Documentación y entrega:** las actas y manuales pendientes, la capacitación
  y la conformidad final continúan pospuestos hasta completar la prioridad
  acordada con la empresa.

## 7. Próximo paso

Durante la próxima semana se utilizará la base de datos real del sistema de
ventas, con acceso de solo lectura, para consultar la información disponible.
Con esos datos se completará el Chatbot y se prepararán las estadísticas que
la base permita calcular, como los productos más vendidos si existen registros
de ventas suficientes. Luego se repetirán las pruebas para comprobar el
funcionamiento, detectar posibles puntos de mejora y corregir los problemas
que se encuentren.
