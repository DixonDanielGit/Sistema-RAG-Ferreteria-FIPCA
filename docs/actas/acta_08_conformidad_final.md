# Acta 8 — Conformidad final y recepción del sistema

| Campo | Detalle |
|---|---|
| **Proyecto** | Sistema Web de Gestión de Inventario con Inteligencia Artificial |
| **Empresa** | FERRE-INVERSIONES PEREZ C.A. |
| **Desarrollador** | Dixon Daniel Bastias Hernandez |
| **Documento** | Acta de conformidad, aceptación y recepción final |
| **Fase** | Cierre del proyecto y Fase 2: conexión con el Sistema de Ventas |
| **Fecha de emisión** | 2 de diciembre de 2026 |
| **Lugar** | ______________________________________________ |
| **Estado** | Emitida para revisión y firma. La aceptación se formaliza con las firmas de la sección 8 |

---

## 1. Objeto del acta

Dejar constancia de que **FERRE-INVERSIONES PEREZ C.A.** recibió el Sistema Web
de Gestión de Inventario y Buscador Comercial, verificó el alcance entregado y
acepta, con o sin observaciones, el sistema puesto a su disposición.

Esta acta registra también los pendientes conocidos que la empresa acepta al
momento de la recepción. La firma no elimina esos pendientes: solo deja
constancia de que fueron informados y aceptados.

---

## 2. Antecedentes

El proyecto se ejecutó en dos etapas:

1. **Fase 1 — Buscador Comercial y base del sistema:** infraestructura,
   autenticación, roles, permisos, carga de catálogos, búsqueda Full-Text,
   dashboard y bitácora.
2. **Fase 2 — Conexión con el Sistema de Ventas:** lectura de la copia DBISAM
   en solo lectura, chat de inventario y ventas, estadísticas comerciales,
   exportaciones XLSX y control de acceso a los reportes.

La Fase 2 quedó documentada en
`docs/actas/acta_fase_2_conexion_sistema_ventas.md`. La latencia del chat y los
reportes quedó registrada en `docs/mediciones_chat_dbisam.md`.

---

## 3. Alcance recibido

| Componente | Estado | Evidencia |
|---|---|---|
| Inicio de sesión, JWT y cierre de sesión | Entregado | `/login`, `/api/v1/auth/*`, pruebas de autenticación |
| Roles, permisos y gestión de cuentas | Entregado | `/roles`, `/usuarios`, capacidad `estadisticas:ventas:consultar` |
| Carga de catálogos y ETL | Entregado | `/search`, panel de fuentes, pruebas de ingesta |
| Buscador Comercial Full-Text | Entregado | `/search`, PostgreSQL `tsvector` e índice GIN |
| Dashboard de indicadores | Entregado | `/dashboard` |
| Chat de inventario y ventas | Entregado | `/chat`, 30 intenciones deterministas |
| Estadísticas de ventas | Entregado | `/estadisticas-ventas` |
| Exportaciones XLSX | Entregado | Descargas del chat, dashboard y módulo de ventas |
| Bitácora inmutable | Entregado | `/bitacora`, triggers de solo `INSERT`/`SELECT` |
| Respaldos de bases y archivos | Entregado | Configuración y programación de respaldos |
| Manual de usuario | Entregado | `docs/Manual de Usuario/Manual de Usuarios FIPCA.pdf` y `.docx` |
| Documentación técnica | Entregado | `README.md`, `docs/` y actas del proyecto |
| Capacitación al personal | Pendiente de ejecución | Se registra en la sección 5 |

---

## 4. Verificación realizada

### 4.1 Pruebas automatizadas

| Verificación | Resultado |
|---|---|
| Suite unitaria completa | **833 pruebas aprobadas, 22 omitidas** |
| Integración de bitácora | **21 pruebas aprobadas** |
| Permisos, chat y propiedad de conversaciones | **39 pruebas aprobadas** |
| Seguridad sin IA ni acceso a red | **6 pruebas aprobadas** |
| Endurecimiento de Compose y Dockerfile | **17 pruebas aprobadas** |
| Validador de la copia DBISAM | **5 pruebas aprobadas** |

### 4.2 Latencia observada

| Escenario | Resultado |
|---|---:|
| Primera respuesta del chat | **117,61 ms** |
| Inventario caliente | **0,60 a 6,18 ms** |
| Stock por producto | **519,43 ms** p50 / **614,49 ms** p95 |
| Ventas del chat | **1,55 a 3,08 s** p50; máximo **3,67 s** |
| Reporte anual de ventas | **1,66 s** p50 / **1,97 s** p95 |
| Exportaciones XLSX | **745 ms a 1,68 s** |

### 4.3 Verificación funcional

- La API respondió `200` en `/salud` después de las pruebas.
- La copia DBISAM se validó sin modificar sus archivos.
- El sistema no escribe en la base de ventas.
- La búsqueda Full-Text y los reportes DBISAM no comparten bloqueos ni caché.
- La bitácora conserva los eventos del chat y de las descargas XLSX.

---

## 5. Pendientes conocidos y aceptados

La empresa declara conocer los siguientes pendientes al recibir el sistema.
Marque cada uno según la decisión de la empresa:

| N.º | Pendiente | ¿Aceptado? | Observación |
|---:|---|---|---|
| 1 | Contrastar con A2 la semántica de estados y anulaciones antes de publicar cifras de ventas como oficiales | [ ] Sí / [ ] No | |
| 2 | Ejecutar la capacitación del personal y entregar formalmente el manual | [ ] Sí / [ ] No | |
| 3 | Aceptar o programar la optimización de las consultas de ventas, que tardan entre 1,5 y 3,7 s | [ ] Sí / [ ] No | |
| 4 | Aceptar los límites de las pruebas de carga del buscador y de la ingesta documentados en `pruebas.md` | [ ] Sí / [ ] No | |
| 5 | Realizar una prueba de carga mixta buscador + reportes si aumenta la concurrencia | [ ] Sí / [ ] No | |
| 6 | Confirmar que la copia DBISAM definitiva se toma de forma consistente y se monta en solo lectura | [ ] Sí / [ ] No | |
| 7 | Registrar cada lectura GET de `/estadisticas-ventas` si la empresa requiere auditoría individual de consultas | [ ] Sí / [ ] No | |
| 8 | Completar y firmar las actas documentales pendientes del cronograma | [ ] Sí / [ ] No | |

> Los pendientes 1, 3 y 4 no impiden el uso del sistema, pero deben quedar
> resueltos o aceptados antes de usar las cifras de ventas como información
> contable oficial.

---

## 6. Declaración de conformidad

La empresa declara que recibió el sistema, que conoce el alcance entregado y
que ha revisado la documentación y los resultados de las pruebas descritos en
este acta.

Marque una opción:

- [ ] **Aceptación total.** El sistema se recibe conforme, sin observaciones.
- [ ] **Aceptación con pendientes.** El sistema se recibe conforme, con los
  pendientes seleccionados en la sección 5.
- [ ] **Aceptación condicionada.** La recepción queda sujeta a la corrección de
  las observaciones escritas en la sección 9.
- [ ] **No aceptación.** El sistema no se recibe en este acto. Las observaciones
  y el plazo de subsanación se registran en la sección 9.

**Observaciones generales:**

______________________________________________________________________________

______________________________________________________________________________

______________________________________________________________________________

---

## 7. Entrega de componentes

| Componente | Medio de entrega | Recibido |
|---|---|---|
| Código fuente del sistema | Repositorio del proyecto | [ ] |
| Manual de usuario | PDF y DOCX en `docs/Manual de Usuario/` | [ ] |
| Documentación técnica | `README.md` y carpeta `docs/` | [ ] |
| Actas del proyecto | Carpeta `docs/actas/` | [ ] |
| Accesos y credenciales | Canal separado, nunca dentro de este documento | [ ] |
| Respaldo de la base y archivos | Medio acordado con la empresa | [ ] |

Las contraseñas, claves JWT y credenciales de base de datos **no se escriben en
esta acta**. Su entrega se realiza por el canal seguro acordado.

---

## 8. Firmas

En señal de conformidad, firman las personas autorizadas:

### 8.1 Representante de la empresa

| Campo | Detalle |
|---|---|
| Nombre y apellido | ______________________________________________ |
| Cédula de identidad | ______________________________________________ |
| Cargo | ______________________________________________ |
| Firma | ______________________________________________ |
| Fecha | ______________________________________________ |
| Sello de la empresa | |

### 8.2 Responsable del Sistema de Ventas (A2)

| Campo | Detalle |
|---|---|
| Nombre y apellido | ______________________________________________ |
| Cédula de identidad | ______________________________________________ |
| Cargo | ______________________________________________ |
| Firma | ______________________________________________ |
| Fecha | ______________________________________________ |

### 8.3 Desarrollador

| Campo | Detalle |
|---|---|
| Nombre y apellido | Dixon Daniel Bastias Hernandez |
| Cédula de identidad | ______________________________________________ |
| Cargo | Desarrollador del sistema |
| Firma | ______________________________________________ |
| Fecha | ______________________________________________ |

### 8.4 Testigo (opcional)

| Campo | Detalle |
|---|---|
| Nombre y apellido | ______________________________________________ |
| Cédula de identidad | ______________________________________________ |
| Cargo | ______________________________________________ |
| Firma | ______________________________________________ |
| Fecha | ______________________________________________ |

---

## 9. Observaciones y acuerdos adicionales

| N.º | Observación o acuerdo | Responsable | Plazo |
|---:|---|---|---|
| 1 | | | |
| 2 | | | |
| 3 | | | |

______________________________________________________________________________

______________________________________________________________________________

______________________________________________________________________________

---

## Anexo A — Lista de verificación de recepción

| Verificación | Conforme | Observación |
|---|---|---|
| El sistema inicia y responde en `/salud` | [ ] | |
| El inicio de sesión funciona con una cuenta autorizada | [ ] | |
| El buscador devuelve resultados del catálogo | [ ] | |
| El dashboard muestra indicadores y existencias | [ ] | |
| El chat responde consultas de inventario | [ ] | |
| El chat responde consultas de ventas | [ ] | |
| `/estadisticas-ventas` abre con una cuenta autorizada | [ ] | |
| Una cuenta sin permiso no accede a los reportes de ventas | [ ] | |
| Las descargas XLSX se generan correctamente | [ ] | |
| La bitácora registra las consultas y descargas | [ ] | |
| El manual de usuario fue entregado | [ ] | |
| La copia DBISAM está montada en solo lectura | [ ] | |

---

## Anexo B — Documentos de referencia

- `README.md` — instalación, operación y API.
- `docs/actas/acta_fase_2_conexion_sistema_ventas.md` — Acta de la Fase 2.
- `docs/mediciones_chat_dbisam.md` — latencia del chat y reportes.
- `docs/dbisam.md` — mapa estructural de la copia DBISAM.
- `docs/mediciones_buscador_semana_5.md` — relevancia y latencia del buscador.
- `pruebas.md` — registro de pruebas y límites observados.
- `docs/Manual de Usuario/Manual de Usuarios FIPCA.pdf` — manual de usuario.
- `prompts/lista_de_tareas_y_checklist_de_ejecucion_del_proyecto.md` — checklist del proyecto.

---

**Fin del acta.** Este documento se emite por duplicado: un ejemplar para la
empresa y otro para el desarrollador.
