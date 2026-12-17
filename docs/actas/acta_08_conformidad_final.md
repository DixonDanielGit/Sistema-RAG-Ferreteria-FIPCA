# Acta 8 Conformidad final y recepción del sistema

| **Campo**         | **Detalle**                                                                               |
| ----------------- | ----------------------------------------------------------------------------------------- |
| **Proyecto**      | Sistema Web de Gestión de Inventario y Buscador Comercial                                 |
| **Empresa**       | FERRE-INVERSIONES PEREZ C.A.                                                              |
| **Desarrollador** | Dixon Daniel Bastias Hernandez                                                            |
| **Documento**     | Acta de conformidad, aceptación y recepción final                                         |
| **Fase**          | Cierre del proyecto                                                                       |
| **Fecha emisión** | 18 de diciembre de 2026                                                                   |
| **Lugar**         | \_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\____                             |
| **Honorarios**    | **1.000,00 \$** por el desarrollo del proyecto, según el cronograma de 8 semanas          |
| **Garantía**      | **3 meses de mantenimiento sin costo** desde la recepción del sistema                     |
| **Estado**        | Emitida para revisión y firma. La aceptación se formaliza con las firmas de la sección 12 |

## 1. Objeto del acta

El presente documento deja constancia de que **FERRE-INVERSIONES PEREZ C.A.**  
recibió el Sistema Web de Gestión de Inventario y Buscador Comercial, verificó  
el alcance entregado y acepta, con o sin observaciones, el sistema puesto a su  
disposición.El acta registra también los pendientes conocidos que la empresa acepta al momento de la recepción. La firma no elimina esos pendientes: solo deja  
constancia de que fueron informados y aceptados por la empresa.

## 2. Antecedentes y cronograma ejecutado

El proyecto se ejecutó en dos etapas:

1\. **Fase 1 - Buscador Comercial y base del sistema:** infraestructura,  
autenticación, roles, permisos, carga de catálogos, búsqueda Full-Text,  
dashboard y bitácora.

2\. **Fase 2 - Integración con el Sistema de Ventas:** sincronización de los  
datos seleccionados de A2/DBISAM hacia un espejo PostgreSQL, consultas de  
inventario y ventas desde ese espejo, estadísticas comerciales,  
exportaciones XLSX y control de acceso a los reportes.

El cronograma propuesto contemplaba **8 semanas comprendido entre el 27/10/2026 hasta 19/12/2026,** de desarrollo. El cierre técnico se completó durante la **semana 8**, mientras el desarrollador cumplia un **horario de trabajo completo en la ferretería**. Se conservan reportes de cierre de las semanas 1 a 5 y de la semana 7; la semana 6 no tuvo un reporte semanal independiente y su integración de ventas quedó documentada en el acta de Fase 2 y sus mediciones.

| **Semana** | **Etapa ejecutada**                                                                  | **Evidencia documental (tecnica)**                                |
| ---------- | ------------------------------------------------------------------------------------ | ----------------------------------------------------------------- |
| 1          | Infraestructura y base de datos                                                      | reporte_cierre_semanal_01.md, acta_01_infraestructura_bd.md       |
| 2          | Autenticación, seguridad y auditoría                                                 | reporte_cierre_semanal_02.md, acta_02_seguridad_jwt_auditoria.md  |
| 3          | Interfaz e ingesta ETL                                                               | reporte_cierre_semanal_03.md, acta_03_ingesta_etl.md              |
| 4          | Buscador Comercial (MVP funcional)                                                   | reporte_cierre_semanal_04.md, adenda_01_interfaz_web.md           |
| 5          | Validación del piloto y calidad del buscador                                         | reporte_cierre_semanal_05.md, mediciones_buscador_semana_5.md     |
| 6          | Conexión con el Sistema de Ventas (Fase 2)                                           | acta_fase_2_conexion_sistema_ventas.md, mediciones_chat_dbisam.md |
| 7          | Sincronización incremental A2 a PostgreSQL, cierre del chat y preparación de entrega | reporte_cierre_semanal_07.md, sincronizacion_dbisam.md            |
| 8          | Cierre del proyecto, pruebas y capacitacion de usuarios para uso del sistema.        | Acta 8 — Conformidad final y recepción del sistema.docx           |

La Fase 2 quedó documentada en docs/actas/acta_fase_2_conexion_sistema_ventas.md. La latencia del chat y los  
reportes quedó registrada en docs/mediciones_chat_dbisam.md. La operación  
actual del espejo se describe en docs/sincronizacion_dbisam.md.

## 3. Modalidad de despliegue: red local y alternativa VPS

### 3.1 Situación actual

El sistema se entrega funcionando **dentro de la red local de la empresa**. La  
API se ejecuta nativamente en Windows mediante Uvicorn para que el proceso de  
sincronización pueda acceder a la ruta DBISAM configurada para esa cuenta. Las  
bases PostgreSQL incluido el espejo de A2 en ferreteria_rag se ejecutan en  
la PC servidor. Las consultas normales de catálogo, existencias y ventas leen  
PostgreSQL; los archivos de A2 se leen únicamente al ejecutar la sincronización  
y no se modifican. Los puestos de trabajo acceden a través de la red interna y  
no se requiere Internet, VPS ni VPN.

En la configuración vigente, la sincronización automática está desactivada;  
un administrador la inicia cuando corresponde. Se recomienda realizarla una  
vez por la mañana, otra al mediodía y otra por la tarde, en lugar de habilitar  
una repetición cada 15 minutos. La cuenta de Windows que inicia Uvicorn debe  
tener acceso de lectura a la ruta de A2. En un despliegue en Docker, la fuente  
debe exponerse mediante una copia local estable accesible al contenedor; una  
unidad de red mapeada de Windows no se comparte directamente con él.

**Condición operativa obligatoria.** Mientras el sistema se use en red local,  
la **PC servidor debe permanecer encendida, conectada a la red y sin**  
**suspensión** durante todo el horario en que se consulte el sistema. Esa PC es  
también el equipo que el desarrollador utiliza para sus labores, de modo que  
apagarla, suspenderla, reiniciarla o desconectarla interrumpe el servicio para  
todos los usuarios. Lo mismo ocurre ante un corte de energía o una falla del  
equipo.

### 3.2 Ventajas de mantener el sistema en la red local

| **Ventaja**                          | **Explicación**                                                                                                                                                                        |
| ------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Los datos no salen de la empresa** | Catálogo, cuentas, bitácora, espejo PostgreSQL y archivos fuente permanecen en la red interna; no se expone información comercial a Internet.                                          |
| **Sin costo mensual de servidor**    | No se paga alojamiento, ancho de banda ni certificados; se aprovecha el equipo y la red existentes.                                                                                    |
| **Latencia mínima**                  | La PC servidor y los puestos comparten la misma red; las consultas no dependen de la velocidad de Internet.                                                                            |
| **Consultas separadas de A2**        | Las consultas del sistema se atienden desde el espejo PostgreSQL; la lectura de archivos A2 ocurre durante la sincronización, que se mantiene en modo de solo lectura sobre el origen. |
| **Menor superficie de exposición**   | No hay puertos abiertos a Internet ni servicios publicados fuera de la red interna.                                                                                                    |
| **Cumple el alcance acordado**       | El proyecto se definió expresamente sin VPS ni VPN.                                                                                                                                    |

### 3.3 Limitaciones de la red local

| **Limitación**                        | **Explicación**                                                                                                                               |
| ------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------- |
| **Disponibilidad atada a una PC**     | Si la PC servidor se apaga, se suspende, se reinicia o falla, el sistema deja de responder.                                                   |
| **Uso compartido del equipo**         | La PC servidor es también un equipo de trabajo de la empresa; el uso intenso, las actualizaciones o un reinicio afectan a todos los usuarios. |
| **Sin acceso remoto**                 | No se puede consultar desde fuera de la red de la empresa (casa, celular u otra sede).                                                        |
| **Continuidad dependiente del sitio** | Cortes de energía, fallas de disco o problemas de red local interrumpen el servicio y los respaldos dependen de esa máquina.                  |
| **Mantenimiento presencial**          | Las tareas de soporte requieren estar en la red o contar con acceso físico al equipo.                                                         |

### 3.4 Ventajas de trasladar el sistema a un VPS

| **Ventaja**                                   | **Explicación**                                                                                |
| --------------------------------------------- | ---------------------------------------------------------------------------------------------- |
| **Disponibilidad continua**                   | El servidor permanece encendido 24/7 sin depender de una PC de la ferretería.                  |
| **Acceso desde cualquier lugar**              | Permite la administración remota con solo Internet, útil si el responsable no está en la sede. |
| **Energía y respaldos gestionados**           | El proveedor se encarga de la infraestructura, la energía y parte de los respaldos.            |
| **Escalabilidad y mantenimiento más simples** | Ampliar recursos o aplicar actualizaciones no exige intervenir el equipo físico.               |

### 3.5 Limitaciones de trasladar el sistema a un VPS

| **Limitación**                                    | **Explicación**                                                                                                                                                                                                      |
| ------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Costo mensual recurrente**                      | El alojamiento, el dominio, el certificado TLS y el ancho de banda pasan a ser gastos permanentes.                                                                                                                   |
| **Los datos salen de la red local**               | La información comercial y las cuentas quedan en un servidor externo; exige cifrado, control de acceso estricto y revisión de seguridad.                                                                             |
| **La sincronización requiere acceso a la fuente** | El mecanismo de sincronización ya existe. Un VPS tendría que acceder de forma segura a los archivos fuente de A2 o a una copia estable; esa conectividad y su seguridad deben diseñarse y validarse antes de migrar. |
| **Administración del servidor**                   | Implica parches, firewall, certificados, monitoreo y respaldos propios, además de un dominio público.                                                                                                                |
| **Dependencia de Internet**                       | El uso diario y la carga de catálogos dependerían de la calidad de la conexión de la ferretería.                                                                                                                     |
| **Cambia el alcance y el análisis de riesgo**     | El proyecto se aprobó sin VPS ni VPN; la alternativa obliga a reevaluar seguridad, privacidad y condiciones de entrega.                                                                                              |

### 3.6 Valoración para uso administrativo

Si el sistema se usara **únicamente para administración** y esa administración ocurre dentro de la misma red de la ferretería, el VPS **no aporta una ventaja**  
**funcional**: agrega costo mensual, expone los datos fuera de la red y obliga a  
mantener el acceso seguro a la fuente A2 para sincronizar el espejo. El único  
beneficio real sería el **acceso remoto**, que hoy está fuera del alcance acordado. Por eso la recomendación técnica es **mantener la red local** mientras el uso sea interno, y evaluar el VPS solo si la empresa necesita administrar el sistema  
desde fuera de la sede. Esa evaluación queda registrada como pendiente en la  
sección 7 y debe resolverse antes de contratar cualquier alojamiento.

## 4. Alcance recibido

| **Componente**                           | **Estado**             | **Evidencia**                                                                                                              |
| ---------------------------------------- | ---------------------- | -------------------------------------------------------------------------------------------------------------------------- |
| Inicio de sesión, JWT y cierre de sesión | Entregado              | /login, /api/v1/auth/\*, pruebas de autenticación                                                                          |
| Roles, permisos y gestión de cuentas     | Entregado              | /roles, /usuarios, capacidad estadisticas:ventas:consultar                                                                 |
| Carga de catálogos y ETL                 | Entregado              | /search, panel de fuentes, pruebas de ingesta                                                                              |
| Buscador Comercial Full-Text             | Entregado              | /search, PostgreSQL tsvector e índice GIN                                                                                  |
| Sincronización A2 → espejo PostgreSQL    | Entregado              | Inicio manual, estado, marcas por archivo y carga incremental; A2 se lee solo durante la sincronización                    |
| Dashboard de indicadores                 | Entregado              | /dashboard; existencias desde el espejo PostgreSQL                                                                         |
| Chat de inventario y ventas              | Entregado              | /chat; consultas desde PostgreSQL y reglas deterministas                                                                   |
| Estadísticas de ventas                   | Entregado              | /estadisticas-ventas; datos del espejo PostgreSQL                                                                          |
| Exportaciones XLSX                       | Entregado              | Descargas del chat, dashboard y módulo de ventas                                                                           |
| Bitácora inmutable                       | Entregado              | /bitacora, triggers de solo INSERT/SELECT                                                                                  |
| Respaldos de bases y archivos            | Entregado              | Configuración y programación de respaldos                                                                                  |
| Manual de usuario                        | Entregado              | PDF y DOCX en docs/Manual de Usuario/; PDF descargable desde **Ayuda → Descargar manual (PDF)** para usuarios autenticados |
| Documentación técnica                    | Entregado              | README.md, docs/ y actas del proyecto                                                                                      |
| Capacitación al personal                 | Pendiente de ejecución | Se registra en la sección 7                                                                                                |

## 5. Verificación realizada

### 5.1 Pruebas automatizadas

| **Verificación**                                                | **Resultado**                                                                         |
| --------------------------------------------------------------- | ------------------------------------------------------------------------------------- |
| Suite unitaria completa (corte inicial)                         | **833 pruebas aprobadas, 22 omitidas**                                                |
| Integración de bitácora                                         | **21 pruebas aprobadas**                                                              |
| Permisos, chat y propiedad de conversaciones                    | **39 pruebas aprobadas**                                                              |
| Seguridad sin IA ni acceso a red                                | **6 pruebas aprobadas**                                                               |
| Endurecimiento de Compose y Dockerfile                          | **17 pruebas aprobadas**                                                              |
| Validador de la copia DBISAM                                    | **5 pruebas aprobadas**                                                               |
| Pruebas posteriores del espejo PostgreSQL y descarga del manual | Pruebas enfocadas añadidas o actualizadas; ejecución posterior pendiente de registrar |

### 5.2 Verificación funcional

- La API respondió 200 en /salud después de las pruebas.
- La fuente DBISAM se validó sin modificar sus archivos.
- Las fuentes de consulta de catálogo y ventas están fijadas en PostgreSQL; las  
  consultas normales no abren archivos de A2 ni cargan un snapshot DBISAM.
- El proceso de sincronización lee A2 y escribe únicamente en las tablas del  
  espejo PostgreSQL; no escribe en la base de datos ni en los archivos de A2.
- La bitácora conserva los eventos del chat y de las descargas XLSX.
- La opción **Ayuda → Descargar manual (PDF)** entrega el archivo a usuarios  
  autenticados.

## 6. Declaración de conformidad

La empresa declara que recibió el sistema, que conoce el alcance entregado y  
que ha revisado la documentación y los resultados de las pruebas descritos en  
esta acta, incluida la modalidad de despliegue de la sección 3.

La empresa marca una de las siguientes opciones:

- **Aceptación total.** El sistema se recibe conforme, sin observaciones.
- **Aceptación con pendientes.** El sistema se recibe conforme, con los  
  pendientes seleccionados en la sección 7.
- **Aceptación condicionada.** La aceptación queda sujeta a la corrección de  
  las observaciones escritas en la sección 13.
- **No aceptación.** El sistema no se recibe en este acto. Las observaciones  
  y el plazo de subsanación se registran en la sección 13.

**Observaciones generales:**

\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**_

\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**_

\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**_

\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**_

\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**_

\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**_

\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**_

\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**_

## 7. Pendientes conocidos y aceptados

La empresa declara conocer los siguientes pendientes al recibir el sistema. La  
empresa marca cada uno según su decisión:

| **N.º** | **Pendiente**                                                                                                                                                                                                                                                                                       | **Aceptado**        | **Observación** |
| ------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------- | --------------- |
| 1       | Contrastar con A2 la semántica de estados y anulaciones antes de publicar cifras de ventas como oficiales                                                                                                                                                                                           | \[ \] Sí / \[ \] No |                 |
| 2       | Ejecutar la capacitación del personal y entregar formalmente el manual                                                                                                                                                                                                                              | \[ \] Sí / \[ \] No |                 |
| 3       | Aceptar la de carga del buscador y de la ingesta documentados                                                                                                                                                                                                                                       | \[ \] Sí / \[ \] No |                 |
| 4       | Realizar una prueba de carga mixta buscador + reportes si aumenta la concurrencia                                                                                                                                                                                                                   | \[ \] Sí / \[ \] No |                 |
| 5       | Confirmar que la copia DBISAM definitiva se toma de forma consistente y se monta en solo lectura                                                                                                                                                                                                    | \[ \] Sí / \[ \] No |                 |
| 6       | **Evaluar y decidir si el sistema se traslada a un VPS.** La evaluación debe considerar el costo mensual, la sincronización de la copia DBISAM, la administración del servidor y el acceso remoto. Si se aprueba, requiere rediseñar el despliegue y la seguridad antes de contratar el alojamiento | \[ \] Sí / \[ \] No |                 |
| 7       | Realizar unsa seria de preguntas al chatbot para confirmar que responde adecuadamente.                                                                                                                                                                                                              | \[ \] Sí / \[ \] No |                 |

## 8. Mantenimiento del sistema

El mantenimiento se atiende siguiendo **ISO/IEC 14764** (tipos de mantenimiento),  
**ISO/IEC 20000-1 e ITIL 4** (gestión del servicio y niveles de servicio) e **ISO/IEC 27001** (parches, accesos y respaldos). La frecuencia se establece según la criticidad del sistema y el riesgo de la operación; ninguna de esas normas fija un número de días, sino el proceso y la evidencia que debe quedar.

### 8.1 Tipos de mantenimiento

| **Tipo**       | **Qué incluye**                                                                                         |
| -------------- | ------------------------------------------------------------------------------------------------------- |
| **Correctivo** | Corrección de fallos reportados por los usuarios o detectados en la bitácora                            |
| **Preventivo** | Respaldos, pruebas de restauración, parches de seguridad, revisión de discos.                           |
| **Adaptativo** | Ajustes por cambios de versión de PostgreSQL, Docker, navegadores o de la estructura de la copia DBISAM |
| **Perfectivo** | Mejoras de rendimiento, usabilidad y documentación sin cambiar el alcance acordado                      |

### 8.2 Calendario de mantenimiento

| **Periodicidad**               | **Actividad**                                                                                                                                                                                                                                                                                                     | **Modalidad**       |
| ------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------- |
| **Mensual (2 a 3 h)**          | El mantenimiento mensual combina revisiones operativas (/salud, contenedores, disco, bitácora, logs, intentos fallidos de acceso, respaldos y espejo en PostgreSQL) con tareas profundas (limpieza, ventilación, discos, UPS, VACUUM/ANALYZE, cuentas y roles, prueba de restauración y actualizaciones menores). | Presencial          |
| **Trimestral (media jornada)** | Revisión de capacidad, parches mayores, revisión de seguridad, prueba de recuperación completa y revisión de índices                                                                                                                                                                                              | Presencial o remota |
| **Semestral**                  | Auditoría de accesos, comparación de la copia DBISAM con la estructura real, actualización de documentación y prueba de carga                                                                                                                                                                                     | Presencial          |
| **Anual**                      | Revisión integral, plan de continuidad, evaluación del hardware y actualización de actas                                                                                                                                                                                                                          | Presencial          |

### 8.3 Visitas presenciales

| **Momento**                                                          | **Frecuencia**                                                |
| -------------------------------------------------------------------- | ------------------------------------------------------------- |
| Primeros 3 meses posteriores a la entrega (garantía, sin costo)      | **Mensual**                                                   |
| Después del tercer mes, si el sistema se mantiene estable            | **Trimestral**                                                |
| Incidente crítico no resuelto de forma remota                        | **Inmediata**, dentro del nivel de servicio de la sección 8.4 |
| Cambio planificado (migración, actualización mayor o traslado a VPS) | **Según el plan de cambio**                                   |

### 8.4 Niveles de servicio

| **Severidad** | **Ejemplo**                                  | **Respuesta** | **Resolución objetivo**                              |
| ------------- | -------------------------------------------- | ------------- | ---------------------------------------------------- |
| **Crítica**   | Sistema caído o datos inaccesibles           | 30 minutos    | 4 horas hábiles; presencial si no se resuelve remoto |
| **Alta**      | Función principal con error (chat, reportes) | 2 horas       | 1 día hábil                                          |
| **Media**     | Error en un módulo secundario                | 1 día         | 3 días hábiles                                       |
| **Baja**      | Mejora o consulta                            | 3 días        | Próxima ventana                                      |

### 8.5 Garantía de los primeros tres meses

Los **tres primeros meses** contados desde la recepción del sistema quedan  
cubiertos **sin costo** como garantía del trabajo entregado. Durante ese  
período la garantía incluye:

- las visitas preventivas mensuales descritas en la sección 8.3;
- la corrección de defectos atribuibles al sistema entregado;
- el acompañamiento para la puesta en marcha y la capacitación inicial.

La garantía **no cubre**:

- daños por mal uso o por modificaciones realizadas por terceros;
- fallas de hardware, de red o de energía;
- la pérdida de datos por causas ajenas al sistema.

Esos casos se presupuestan por separado. Terminado el período de garantía, el  
mantenimiento se rige por el calendario de la sección 8.2 y se factura según lo  
acordado en la sección 9.

## 9. Condiciones económicas

| **Concepto**            | **Detalle**                                                                                                                                                      |
| ----------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Honorarios**          | **1.000,00 \$** (500 \$ divididos en las 8 semanas de desrrollo y los otros 500 \$ al entregar el proyecto)                                                      |
| **Alcance**             | Desarrollo del sistema conforme al cronograma propuesto de 8 semanas                                                                                             |
| **Plazo ejecutado**     | 8 semanas de plazo técnico                                                                                                                                       |
| **Garantía**            | **3 meses de mantenimiento sin costo** desde la recepción, según la sección 8.6                                                                                  |
| **Forma de pago**       | \_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\____                                                                                                    |
| **Estado del pago**     | \[ \] Pendiente · \[ \] Parcial · \[ \] Pagado                                                                                                                   |
| **Monto pagado**        |                                                                                                                                                                  |
| **Referencia del pago** | \_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\____                                                                                                    |
| **Fecha de pago**       | \_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_** |

La contraprestación corresponde al alcance y al cronograma acordado de 8  
semanas. El mantenimiento posterior al período de garantía de tres meses, los cambios de alcance y cualquier trabajo posterior a la entrega se presupuestan y acuerdan por separado.

## 10. Entrega de componentes

| **Componente**                 | **Medio de entrega**                                                                              | **Recibido** |
| ------------------------------ | ------------------------------------------------------------------------------------------------- | ------------ |
| Código fuente del sistema      | Repositorio del proyecto:<br><br><https://github.com/DixonDanielGit/Sistema-RAG-Ferreteria-FIPCA> | \[ \]        |
| Manual de usuario              | PDF descargable desde el sistema.                                                                 | \[ \]        |
| Documentación técnica          | README.md y carpeta docs/                                                                         | \[ \]        |
| Actas del proyecto             | Carpeta docs/actas/                                                                               | \[ \]        |
| Accesos y credenciales         | Canal separado, nunca dentro de este documento                                                    | \[ \]        |
| Respaldo de la base y archivos | Medio acordado con la empresa                                                                     | \[ \]        |

Las contraseñas, claves JWT y credenciales de base de datos **no se escriben en**  
**esta acta**. Su entrega se realiza por el canal seguro acordado entre las  
partes. La empresa queda informada de que el sistema se entrega funcionando en la red local y de que la PC servidor debe permanecer encendida durante su uso, según la condición operativa de la sección 3.1.

## 11. Documentos de referencia

- README.md — instalación, operación y API.
- docs/actas/acta_fase_2_conexion_sistema_ventas.md — Acta de la Fase 2.
- docs/mediciones_chat_dbisam.md — latencia del chat y reportes.
- docs/dbisam.md — mapa estructural de la copia DBISAM.
- docs/mediciones_buscador_semana_5.md — relevancia y latencia del buscador.
- pruebas.md — registro de pruebas y límites observados.
- docs/Manual de Usuario/Manual de Usuarios FIPCA.pdf — manual de usuario.
- prompts/lista_de_tareas_y_checklist_de_ejecucion_del_proyecto.md — checklist del proyecto.
- Reportes semanales de avances: docs/actas/reporte_cierre_semanal_01.md a reporte_cierre_semanal_05.md y reporte_cierre_semanal_07.md.

## 12. Firmas

En señal de conformidad, firman las personas autorizadas por las partes:

### 12.1 Representante de la empresa

| **Campo**           | **Detalle**                                               |
| ------------------- | --------------------------------------------------------- |
| Nombre y apellido   | \_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\___      |
| Cédula de identidad | \_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**_ |
| Cargo               | \_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\___      |
| Firma               | \_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\___      |
| Fecha               | \_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\___      |
| Sello de la empresa |                                                           |

### 12.3 Desarrollador

| **Campo**           | **Detalle**                                               |
| ------------------- | --------------------------------------------------------- |
| Nombre y apellido   | \_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\___      |
| Cédula de identidad | \_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**_ |
| Cargo               | \_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\___      |
| Firma               | \_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\___      |
| Fecha               | \_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\___      |

### 12.4 Testigo

| **Campo**           | **Detalle**                                               |
| ------------------- | --------------------------------------------------------- |
| Nombre y apellido   | \_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\___      |
| Cédula de identidad | \_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**_ |
| Cargo               | \_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\___      |
| Firma               | \_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\___      |
| Fecha               | \_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\___      |

## 13. Observaciones y acuerdos adicionales

| **N.º** | **Observación o acuerdo**                                                                                                                                                                | **Responsable** | **Plazo** |
| ------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------- | --------- |
| 1       | \_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_** |                 |           |
| 2       | \_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_** |                 |           |
| 3       | \_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_** |                 |           |

\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**_

\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**_

\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**_

\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**_

\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**\_**_

## Anexo A — Lista de verificación de recepción

| **Verificación**                                                 | **Conforme** | **Observación** |
| ---------------------------------------------------------------- | ------------ | --------------- |
| El sistema inicia adecuadamente.                                 | \[ \]        |                 |
| El inicio de sesión funciona con una cuenta autorizada           | \[ \]        |                 |
| El buscador devuelve resultados del catálogo                     | \[ \]        |                 |
| El dashboard muestra indicadores y existencias                   | \[ \]        |                 |
| El chat responde consultas de inventario                         | \[ \]        |                 |
| El chat responde consultas de ventas                             | \[ \]        |                 |
| /estadisticas-ventas abre con una cuenta autorizada              | \[ \]        |                 |
| Una cuenta sin permiso no accede a las estadisticas de ventas    | \[ \]        |                 |
| Las descargas XLSX se generan correctamente                      | \[ \]        |                 |
| La bitácora registra las consultas y descargas                   | \[ \]        |                 |
| El manual de usuario se puede descargar desde el propio sistema. | \[ \]        |                 |
| La copia DBISAM está montada en solo lectura                     | \[ \]        |                 |

**Fin del acta.** El documento se emite por duplicado: un ejemplar para la  
empresa y otro para el desarrollador.
