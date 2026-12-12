# Reporte de cierre — Semana 7

| Campo | Detalle |
|---|---|
| **Proyecto** | Sistema Web de Gestión de Inventario y Buscador Comercial |
| **Empresa** | FERRE-INVERSIONES PEREZ C.A. |
| **Desarrollador** | Dixon Daniel Bastias Hernandez |
| **Período reportado** | Semana 7 — cierre técnico y preparación de entrega |
| **Fecha de elaboración** | 12 de diciembre de 2026 |
| **Estado** | Desarrollo e integración técnica completados; sistema listo para puesta en marcha y revisión de conformidad |
| **Base del reporte** | Historial de cambios del proyecto y documentación técnica de la Fase 2 |
| **Evidencias** | [Acta de la Fase 2](./acta_fase_2_conexion_sistema_ventas.md) · [Sincronización DBISAM → PostgreSQL](../sincronizacion_dbisam.md) · [Mediciones del chat y reportes](../mediciones_chat_dbisam.md) · [Manual de Usuario](../Manual%20de%20Usuario/Manual%20de%20Usuarios%20FIPCA.pdf) |
| **Continuidad** | [Reporte de cierre de Semana 5](./reporte_cierre_semanal_05.md). La conexión con ventas y su validación también están documentadas en el Acta de la Fase 2. |

## 1. Resumen ejecutivo

Durante la Semana 7 se inició y completó la sincronización de la información
seleccionada del Sistema de Ventas A2 hacia el espejo PostgreSQL (base de datos del sistema que se desarrollo), y se cerró
el trabajo de integración. También se completaron mejoras finales del chat
basado en reglas, se actualizaron las exportaciones e informes en Excel y se dejó listo
el Manual de Usuario en sus formato PDF.

El sistema queda **técnicamente listo para su puesta en marcha en la red local
de la empresa y para revisión de conformidad**. Puede consultar inventario y
ventas desde la información DBISAM de A2, presentar reportes y exportarlos.
La integración conserva la fuente A2 en solo lectura: la sincronización
escribe en el espejo PostgreSQL  (base de datos del sistema que se desarrollo), no en los archivos de ventas.

Este cierre técnico no sustituye la conformidad formal de la empresa ni la
capacitación al personal. Antes de usar importes como cifras contables
oficiales, los estados de las operaciones y la interpretación de anulaciones
deben contrastarse con A2.

## 2. Actividades realizadas durante la Semana 7

### Integración y sincronización con A2

- Se inició y completó la sincronización inicial de los conjuntos de
  información seleccionados de DBISAM hacia el espejo PostgreSQL; quedó
  implementado el proceso incremental para sincronizaciones posteriores.
- Se incorporó el seguimiento persistente de cambios por archivo para evitar
  reprocesar los datos que no cambiaron, junto con la carga incremental de
  ventas y su mecanismo de reconciliación.
- Se reforzaron el registro de ejecuciones, resultados e incidencias, así
  como la consulta del estado de sincronización.
- Se completó la interfaz administrativa para iniciar una sincronización y
  revisar sus resultados.
- Se mantuvo la separación de responsabilidades: A2/DBISAM se lee en modo
  solo lectura; las escrituras del proceso corresponden al espejo PostgreSQL.

### Cierre de puntos ciegos del chat

- Se ampliaron y corrigieron las reglas de interpretación de consultas de
  inventario y ventas, incluyendo el flujo de análisis comercial y sus
  variaciones de redacción.
- Se ajustaron los cálculos y la información presentada en los reportes de
  ventas y en las exportaciones Excel.
- Se incorporaron sugerencias y autocompletado para orientar al usuario al
  redactar preguntas.
- Se añadieron y actualizaron pruebas para las consultas, respuestas y
  archivos exportados afectados por estos cambios.

El chat sigue siendo determinista: reconoce patrones y reglas implementados
por el sistema; no genera respuestas con un modelo de inteligencia artificial
ni envía información comercial a servicios externos.

### Manual y preparación de entrega

- Se finalizó y actualizó el Manual de Usuario en PDF.
- Se consolidó la documentación de la sincronización, sus requisitos,
  operación, estados y límites.
- Se dejó documentada la modalidad de ejecución nativa en Windows, necesaria
  cuando la ruta de DBISAM solo es accesible mediante una unidad de red
  disponible para la cuenta que ejecuta la aplicación.

## 3. Resultados y evidencia

| Área | Resultado al cierre |
|---|---|
| Sincronización de A2 | Integración incremental DBISAM → PostgreSQL implementada, con marcas persistidas, control de ejecuciones e incidencias. |
| Protección de los datos de A2 | La fuente DBISAM permanece en solo lectura; el proceso actualiza el espejo PostgreSQL. |
| Chat de inventario y ventas | Reglas y cobertura de consultas ampliadas; se agregaron sugerencias y autocompletado. |
| Reportes y exportaciones | Se corrigieron cálculos administrativos y se completó el ajuste de las exportaciones Excel. |
| Documentación de sincronización | Guía técnica disponible en `docs/sincronizacion_dbisam.md`. |
| Manual de Usuario | PDF finalizado en `docs/Manual de Usuario/`. |
| Validación de Fase 2 | El Acta de Fase 2 registra pruebas de permisos, trazabilidad y latencia, además de la validación técnica de la copia DBISAM. |

Las mediciones de referencia de la Fase 2 registraron respuestas de inventario
calientes de menos de 7 ms para las consultas evaluadas, consultas de ventas
entre 1,5 y 3,7 segundos, y un p95 de 1,97 segundos para el reporte anual en el
entorno probado. Son mediciones de esa muestra y equipo, no una garantía de
latencia en cualquier instalación.

## 4. Resultado práctico para la empresa

| Antes del cierre | Al cierre de la Semana 7 |
|---|---|
| La conexión y el flujo de datos de ventas aún requerían completar su sincronización y operación administrativa. | Se dispone de sincronización incremental hacia PostgreSQL, seguimiento de ejecuciones e interfaz administrativa. |
| Algunas preguntas y cálculos del chat necesitaban cubrir más variantes y casos de uso. | Se ampliaron las reglas y pruebas del chat, y se ajustaron los reportes y exportaciones relacionados. |
| El usuario necesitaba orientación para formular preguntas al chat. | Se añadieron autocompletado y sugerencias de preguntas. |
| El manual aún requería su cierre documental. | El Manual de Usuario está listo en PDF. |

El resultado es una solución integrada para consultar catálogo, existencias y
ventas, con controles de acceso, trazabilidad y documentación para su uso.

## 5. Condiciones operativas y límites conocidos

- La fuente DBISAM de A2 se consulta sin modificarla. La sincronización
  transforma y escribe los datos seleccionados en el espejo PostgreSQL.
- **Frecuencia recomendada:** para distribuir la carga y evitar consultas
  repetidas a A2 durante el día, realizar tres sincronizaciones: una por la
  mañana, otra al mediodía y una tercera por la tarde, separadas por varias
  horas. Mientras no exista una programación por horarios fijos, iniciarlas
  desde el panel administrativo en esas ventanas; no dejar habilitada una
  repetición automática cada 15 minutos para esta rutina. Revisar la duración,
  las incidencias y el comportamiento de A2, y ajustar la frecuencia si se
  observa impacto.
- La sincronización detecta cambios observables en los archivos; para obtener
  una captura coherente entre varios archivos, se debe usar una copia estable
  coordinada con A2.
- Si se ejecuta la API nativamente en Windows y se utiliza una unidad de red
  mapeada, esta debe estar disponible para la misma cuenta de Windows que
  inicia la aplicación. La alternativa contenedorizada requiere una copia
  local accesible para Docker Desktop.
- Los importes calculados a partir de DBISAM representan los campos y estados
  leídos; el total neto no debe interpretarse automáticamente como dinero
  cobrado. La empresa debe contrastar la semántica de estados y anulaciones
  con A2 antes de tomar cifras como oficiales.
- Las consultas de ventas recorren archivos grandes y pueden tardar más que
  las de inventario. Los tiempos medidos están documentados en
  [mediciones_chat_dbisam.md](../mediciones_chat_dbisam.md).
- La PC anfitriona debe permanecer encendida, conectada a la red local y sin
  suspensión durante el horario de uso.

## 6. Estado del proyecto y próximos pasos

- **Desarrollo e integración técnica:** completados para el alcance descrito
  en las actas del proyecto.
- **Manual de Usuario:** finalizado y disponible en PDF.
- **Puesta en marcha:** lista en la modalidad de red local documentada; debe
  confirmarse que la fuente DBISAM, PostgreSQL, la API y los accesos de usuario
  estén disponibles en el equipo definitivo.
- **Capacitación:** pendiente de ejecución con el personal. El manual está
  listo para apoyar esa actividad.
- **Conformidad y recepción:** pendiente de revisión y firma por las personas
  autorizadas, según el [Acta 8](./acta_08_conformidad_final.md).
- **Uso de cifras de ventas como información oficial:** requiere el contraste
  de la semántica de estados y anulaciones con A2.

La Semana 6 no cuenta con un reporte semanal independiente en la carpeta de
actas. La continuidad de la integración con el Sistema de Ventas se apoya en
el [Acta de la Fase 2](./acta_fase_2_conexion_sistema_ventas.md) y en sus
documentos de medición y validación.

## 7. Cierre global del proyecto

El proyecto deja implementada una aplicación web para la operación comercial
de FERRE-INVERSIONES PEREZ C.A. Se resolvieron las necesidades principales
abordadas durante el desarrollo:

- **Base de aplicación e infraestructura:** servicios PostgreSQL, despliegue
  local, configuración y documentación de operación.
- **Acceso y control:** autenticación, sesiones, roles, permisos y bitácora
  para las acciones relevantes.
- **Catálogos y búsqueda:** carga y normalización de documentos mediante ETL
  local, búsqueda Full-Text en PostgreSQL e interfaz web para consultar
  productos segun los catalogos ingestados.
- **Conexión con A2:** lectura de DBISAM en solo lectura, consultas de
  inventario y ventas, y sincronización incremental hacia PostgreSQL.
- **Herramientas comerciales:** chat basado en reglas, tablero, estadísticas
  de ventas y exportaciones Excel.
- **Calidad y soporte:** pruebas automatizadas, validaciones de seguridad y
  documentación técnica, actas y Manual de Usuario.

En conclusión, el sistema está **listo técnicamente para su puesta en marcha
local y revisión de aceptación**. La entrega operativa final se completa al
confirmar el entorno definitivo, realizar la capacitación y formalizar la
conformidad. Las cifras de ventas deberán contrastarse con A2 antes de usarse
como datos contables oficiales.
