# Lista de tareas y cronograma de ejecución (8 semanas)

**Proyecto:** Sistema Web de Inventario y Buscador Comercial  
**Empresa:** FERRE-INVERSIONES PEREZ C.A.  
**Desarrollador:** Dixon Daniel Bastias Hernandez  
**Punto de replanificación:** día 3  
**Duración total:** 8 semanas, sin extender la fecha final  
**Hito obligatorio:** entregar un MVP funcional al cierre de la semana 4

---

## Criterio de replanificación

La ejecución va por el día 3, pero ya se adelantaron y completaron trabajos que
originalmente estaban previstos para semanas posteriores: infraestructura y
base de datos, autenticación y seguridad, interfaz web e ingesta ETL. Se
conserva el alcance de ocho semanas y el trabajo no se vuelve a programar como
pendiente. Los módulos de **autenticación, roles y usuarios** quedan tal como
fueron planeados y **no se modifican**.

**Cambio de alcance:** el antiguo "Módulo de Asistente IA Conversacional (Chat
RAG)" se sustituye **exclusivamente** por el **Módulo de Buscador Comercial
("Live Search" de Proveedores y Productos)**. En consecuencia:

- El trabajo previo de embeddings, búsqueda vectorial y chat generativo **queda
  fuera del alcance activo y no se continúa**.
- La búsqueda se resuelve con **Full-Text Search nativo de PostgreSQL
  (`tsvector`/`tsquery` o `ILIKE`)**: respuestas en milisegundos sobre los
  ~8.000 productos, a costo cero y **sin IA en tiempo real**.
- El ETL es **100 % local**: los archivos se procesan con **parsers de Python**
  (`pandas`/`openpyxl` para Excel, `pdfplumber`/`PyMuPDF` para PDF,
  `python-docx` para Word y lectura nativa para TXT) y lógica determinista con
  expresiones regulares. **No se usan modelos generativos ni LLM** (OpenRouter,
  Gemini u otros) durante la ingesta.
- Si un archivo no encaja en la estructura esperada, se rechaza ese archivo con
  un mensaje claro al usuario; no se intenta adivinar su contenido con IA.

**Fase 1 (prioritaria y exclusiva):** las semanas 4 y 5 se dedican de lleno al
Buscador de Catálogos de Proveedores —subida de archivos, parsers locales en
Python, persistencia relacional y búsqueda web con AJAX— hasta lograr el MVP de
la semana 4.

**Fase 2 (prioridad actual):** según la comunicación del 25/11/2026, la empresa
prefiere completar el **Módulo de Conexión con la Base de Datos del Sistema de
Ventas** antes de recibir las actas y manuales pendientes. Se reordena el
trabajo; los entregables documentales no se cancelan, quedan pospuestos hasta
completar esta fase. La aplicación seguirá ejecutándose en la PC de la empresa
y se compartirá con los usuarios de la red local; esa PC se conectará al
servidor de ventas mediante la misma red Wi-Fi de la empresa. Antes de consultar
datos se deben confirmar el motor y esquema de la base, la conectividad y el
acceso de solo lectura. No se contempla un VPS ni un túnel VPN en la topología
actual. **Estado:** la conexión ya opera sobre una copia DBISAM de solo lectura
con la misma estructura que la base real; al cierre bastará con apuntar
`DBISAM_DATA_PATH` al directorio `Data` definitivo y recrear la API.

**MVP al cierre de la semana 4:** un usuario autenticado sube un catálogo de
proveedores, el ETL local extrae y normaliza los registros con los parsers de
Python y los guarda de forma estructurada en PostgreSQL, y desde la interfaz web
puede buscar productos con AJAX obteniendo resultados **instantáneos
(milisegundos)** por Full-Text Search, mostrando producto, precio, proveedor y
número de contacto. El buscador devuelve únicamente productos reales de la base
de datos; si no hay coincidencias lo indica sin inventar productos. El flujo debe
estar probado de extremo a extremo y ser demostrable en el entorno piloto.

---

## Semana 1: Infraestructura y base de datos — completada

- [x] Preparar WSL2/virtualización, VS Code, Git, Python y Docker Desktop. (Dejar listas las herramientas necesarias para desarrollar el sistema.)
- [x] Crear el repositorio, el entorno virtual y las dependencias iniciales. (Organizar el proyecto y preparar los programas que necesita para funcionar.)
- [x] Configurar Docker Compose y PostgreSQL con pgvector. (Preparar la base de datos y los servicios que usa el sistema.)
- [x] Definir el esquema inicial de usuarios, roles, bitácora y catálogo. (Establecer qué información guardará el sistema y quién podrá usarla.)
- [x] Verificar el inicio de la base de datos y la configuración de contenedores. (Comprobar que la base de datos y sus servicios arranquen correctamente.)
- [x] **Entregable:** Acta 1 de infraestructura y base de datos. (Documento que resume el trabajo de preparación.)

---

## Semana 2: Autenticación, seguridad y auditoría — completada

- [x] Implementar usuarios, roles, validación de credenciales y registro inicial. (Permitir crear usuarios y controlar quién puede entrar al sistema.)
- [x] Implementar hashing de contraseñas con scrypt y tokens JWT con expiración. (Proteger las contraseñas y limitar la duración de las sesiones.)
- [x] Añadir middleware de auditoría y controles de acceso. (Registrar acciones importantes y restringir el acceso según los permisos.)
- [x] Cubrir login, expiración de tokens, entradas límite e intentos de SQL
  injection con pruebas. (Comprobar que el acceso y sus protecciones funcionen correctamente.)
- [x] **Entregable:** Acta 2 de seguridad JWT y auditoría. (Documento que resume las medidas de acceso y seguridad realizadas.)

---

## Semana 3: Interfaz e ingesta ETL — completada

La interfaz se adelantó mediante la Adenda 1 y el motor de ingesta base se
terminó antes de la etapa prevista. Se registran aquí como trabajo ejecutado, no
como tareas pendientes. La directriz vigente exige que la extracción y
estructuración se realicen con **parsers locales de Python, sin IA**; la
adaptación y validación de ese motor se controla en la Semana 4.

- [x] Implementar acceso, panel y buscador web. (Crear las pantallas para entrar y usar el sistema; la recuperación de contraseña se realiza desde la gestión local de usuarios.)
- [x] Añadir temas claro/oscuro, protección CSRF y empaquetado de la API en
  Docker. (Permitir cambiar la apariencia, proteger acciones web y preparar la API para ejecutarse en contenedores.)
- [x] Implementar la carga e historial de catálogos PDF, XLSX, DOCX y TXT. (Permitir cargar catálogos y consultar los archivos enviados.)
- [x] Validar archivos de forma independiente, normalizar productos y hacer
  upsert por código sin sobrescribir el stock. (Revisar cada archivo y actualizar productos sin cambiar las existencias.)
- [x] Añadir una previsualización que permita revisar el catálogo y confirmar
  las columnas de precio antes de guardar productos. (Comprobar los datos antes
  de incorporarlos al inventario.)
- [x] Registrar los datos de cotización y vincular productos con sus ofertas
  por proveedor, conservando el origen conocido en la migración `8_0`.
  (Guardar quién ofrece cada producto y en qué condiciones, sin adivinar
  proveedores para registros históricos.)
- [x] Añadir límites, persistencia segura de originales y migración ETL. (Controlar el tamaño de las cargas y conservar sus archivos de forma segura.)
- [x] Verificar el lote reducido de estrés: 20 archivos / 5000 productos. (Comprobar que el sistema soporte una carga de prueba considerable.)
- [x] **Entregables:** Acta de la Adenda 1 y Acta 3 de ingesta ETL. (Documentos que resumen la interfaz y la carga de catálogos.)

---

## Ajuste de roles y permisos — completado

- [x] Migrar `ferreteria_usuarios` de forma incremental para guardar
  capacidades y su asignación a roles sin perder cuentas. (Actualizar la base
  conservando los datos.)
- [x] Administrar roles y capacidades desde Configuración, solo para
  `admin`, y proteger ese rol y al último administrador activo. (Permitir
  delegar funciones sin perder el acceso de administración.)
- [x] Revalidar permisos desde el servidor en cada petición y cubrir cambios,
  revocaciones y límites con pruebas. (Aplicar de inmediato los cambios de
  acceso y comprobar que nadie pueda evitarlos.)
- [x] Alinear la guía de uso, requisitos, arquitectura y sistema visual con el
  modelo nuevo. (Mantener consistentes los documentos vigentes del proyecto.)

---

## Semana 4: Buscador Comercial (Live Search) y entrega del MVP funcional

**Estado actual.** La búsqueda Full-Text de PostgreSQL, el endpoint y la
interfaz del buscador ya están implementados y operan directamente sobre los
productos guardados, sin exigir archivos cargados. El chat RAG y los embeddings
quedan fuera del alcance activo. La directriz vigente elimina la IA del ETL: las
etapas de conversión a Markdown y estructuración con modelos externos se retiran
del alcance y se sustituyen por **parsers locales de Python con lógica
determinista**. Queda pendiente consolidar y validar ese ETL local, probarlo con
un catálogo representativo, ejecutar el recorrido de extremo a extremo y
demostrar el MVP.

- [x] Implementar y consolidar los **parsers locales** del ETL: `pandas` y
  `openpyxl` para `.xlsx`; `pdfplumber` y `PyMuPDF` (`fitz`) para `.pdf`;
  `python-docx` para `.docx`; lectura nativa para `.txt`. (Extraer códigos,
  descripciones, precios y datos de proveedor sin servicios externos.)
  — Implementado en `etl_service.py`: 91 funciones privadas cubriendo XLSX
  (`_extraer_xlsx`), PDF con 6 estrategias (`_extraer_pdf_espacial`,
  `_extraer_pdf_fichas`, `_extraer_pdf_cuadros`, `_extraer_pdf_columnas`,
  `_extraer_pdf_etiquetas`, `_extraer_pdf_tabla_dolar`), DOCX
  (`_extraer_docx`) y TXT (`_extraer_txt`).
- [x] Definir el mapeo determinista de columnas y cabeceras, junto con
  expresiones regulares para precios, códigos y contactos. (Normalizar los
  datos con reglas reproducibles y auditables.)
  — `SINONIMOS` cubriendo codigo/nombre/precio/marca/descuento/proveedor/telefono,
  `_leer_precio` con regex robustas, `_es_codigo_pdf`, `_es_precio_pdf`,
  `_mapear_cabecera` y `_inferir_columnas`.
- [x] Rechazar los archivos de formato irregular o incompatible con un mensaje
  claro al usuario, sin intentar adivinarlos con IA y sin detener el resto del
  lote. (Aplicar la plantilla estándar o corregir las columnas antes de
  reintentar.)
  — `_validar_paquete` con guardabrisas de ZIP-bomb, `_validar_paginas_docx`,
  `_validar_archivos_limite`, mensajes de error claros por archivo (no afecta
  al lote), límite de errores por detalle 20.
- [x] Guardar los datos extraídos de forma directa y estructurada en las tablas
  relacionales de PostgreSQL (producto, precio, proveedor y número de
  contacto), sin alterar stock, sin inventar proveedores y conservando la
  trazabilidad al archivo de origen.
  — `crear_archivo` (con advisory lock para proveedor), `upsert_producto`
  (upsert por codigo sin tocar stock), `crear_oferta` (vinculacion
  producto-proveedor), migraciones `3_0` y `8_0`.
- [x] Preparar la indexación **Full-Text Search** de PostgreSQL (columna
  `tsvector` + índice) sobre productos y consultar con `tsquery`, con respaldo
  `ILIKE`. (Habilitar búsquedas instantáneas y a costo cero en los ~8.000
  productos.)
- [x] Exponer el endpoint de búsqueda y consumirlo desde la interfaz web con
  Bootstrap + AJAX, agregando la pantalla del **buscador
  comercial**. (Mostrar resultados de productos en tiempo real sin recargar la
  página y sin IA en tiempo real. La consulta puede tener desde un carácter y
  busca directamente en `productos`, aunque no se hayan cargado archivos.)
- [x] Asegurar que los resultados y el detalle de cada coincidencia muestren
  producto, precio, proveedor y **número de contacto** asociado, sin exponer
  datos innecesarios. (Completar la información comercial exigida por el
  buscador.)
  — `inventario.py:344` mapea `telefono_vendedor` del proveedor en la respuesta
  de búsqueda; la tabla de resultados en `buscador.html` muestra columnas de
  producto, precio, proveedor y contacto. Falta validación E2E con catálogo
  real.
- [x] Cubrir con pruebas unitarias los parsers locales y la normalización:
  archivos válidos, columnas faltantes, precios con formatos distintos, valores
  límite y rechazo de formatos incompatibles. (Comprobar que cada formato se
  procese sin IA y que los errores se informen con claridad.)
  — `test_etl_service.py` cubre XLSX/PDF/DOCX/TXT con casos validos, columnas
  faltantes y formatos incompatibles; `test_api_ingesta.py` prueba el flujo
  completo de ingesta; cobertura en expansion.
- [x] Cubrir la búsqueda con pruebas unitarias y de API, incluidos valores
  límite. (En una ejecución focalizada pasaron pruebas de búsqueda y consultas
  límite. Las pruebas de integración que no pudieron preparar la base
  (`relation "productos" does not exist`) deben repetirse antes de aceptar el
  MVP.)
- [x] Redirigir al usuario a `/search` después de iniciar sesión y al abrir
  `/login` con una sesión activa. (Dejar el buscador como destino directo de
  entrada al sistema.)
- [x] Optimizar ETL para procesamiento por streaming (evitar OOM en archivos grandes).
- [x] Preparar un catálogo de prueba representativo (~8.000 productos) y
  evaluar consultas concretas con resultados esperados. (Probar con productos
  y búsquedas parecidas a las del uso real.)
  **Evidencia:** muestra reproducible de 8.000 fichas y 34 consultas
  representativas, con resultados documentados en
  `docs/mediciones_buscador_semana_5.md`.

>Observación: Se realizaron pruebas de ingesta de documentos (PDF y Excel) y la gran mayoría se extrajo y almacenó correctamente en la base de datos. Sin embargo, se identificaron casos particulares como "CATALOGO RESINCA.pdf", cuyo formato específico impide su correcta lectura, por lo que será necesario adaptar el código de extracción para procesarlo adecuadamente.

- [x] Ejecutar pruebas de extremo a extremo: autenticación, subida de archivo,
  ETL, búsqueda instantánea, resultados reales y caso sin coincidencias.
  (Verificar el recorrido completo desde el ingreso hasta los resultados.)
- [x] Corregir bloqueos de uso del piloto y preparar una demostración
  funcional. (Resolver problemas que impidan usar el sistema y dejarlo listo
  para mostrar.)
- [x] **Criterio de salida del MVP:** flujo completo demostrable desde la web
  sobre productos cargados con los parsers locales; respuestas en milisegundos,
  resultados limitados a productos reales con precio, proveedor y número de
  contacto, sin IA en la ingesta ni en tiempo real, comportamiento honesto sin
  coincidencias y pruebas críticas pasando.
  (Condición para considerar listo el prototipo: que pueda demostrarse y
  encuentre solo productos comprobables.)
- [x] **Entregable:** MVP funcional del Buscador Comercial y Acta 4 con
  resultados iniciales de búsqueda y aceptación del prototipo. (Prototipo
  utilizable y documento con los resultados iniciales.)

>Observación Adicional: En el alcance de la búsqueda Full-Text de PostgreSQL, se optó por prescindir del uso de inteligencia artificial, determinando que no es necesaria en esta etapa. Todo el flujo de trabajo, desde la extracción de datos de los archivos PDF y Excel hasta su inserción en la base de datos, se resuelve de forma nativa mediante código, sin depender de servicios externos. Esta decisión optimiza la arquitectura al ejecutar la ingesta de documentos localmente y libera a la ferretería de costos recurrentes por consumo de API (Inteligencia Artificial). Cabe señalar que el saldo recargado inicialmente para el procesamiento de documentos fue aprovechado en las fases de desarrollo y pruebas para agilizar la entrega y validación de la aplicación.

---

## Semana 5: Validación del piloto y calidad del Buscador Comercial

- [x] Ampliar el conjunto de consultas y productos de prueba con casos
  representativos del catálogo de la ferretería. (Probar más búsquedas y
  productos habituales del negocio.)
  **Evidencia:** `tests/datos_buscador.py` reúne 60 fichas curadas y 34
  consultas en 8 casos; el medidor extrajo además 6.953 productos de seis PDF
  reales de `catalogos_de_prueba/` y completó una muestra determinista de
  8.000 fichas. Pruebas de integridad en `tests/unit/` (12 aprobadas).
- [x] Medir la relevancia del Full-Text Search: coincidencias exactas,
  parciales, sinónimos, acentos, mayúsculas y casos sin resultados.
  (Comprobar que la búsqueda encuentre lo que la persona busca.)
  **Evidencia:** medición reproducible con `tests/medir_buscador.py` sobre
  PostgreSQL 16.10. Con las 7.013 fichas base (dentro de una muestra de 8.000
  para latencia), 26/34 consultas (76,5 %) aciertan en la primera página y
  30/34 (88,2 %) en las primeras 100 filas; sin contar sinónimos semánticos,
  acierta 29/29. Los sinónimos semánticos quedan en 1/5 y los prefijos
  `tornill`/`abrazader` y el plural `llaves` caen fuera del Top 10, insumo para
  el ajuste de indexación de la tarea 4. Detalle en
  `docs/mediciones_buscador_semana_5.md`.
- [x] Medir la latencia real de la búsqueda (objetivo por debajo de 100 ms) y
  documentar el entorno y el tamaño de la muestra. (Registrar cuánto tarda la
  consulta en condiciones reales.)
  **Evidencia:** 300 mediciones SQL y 100 del endpoint sobre 8.000 productos en
  Windows 10, 2 núcleos, PostgreSQL 16.10 local. p95 SQL 37,89 ms y p95 del
  endpoint en proceso 51,03 ms; en la ejecución más fría, 49,14 ms y 81,38 ms.
  El objetivo p95 < 100 ms se cumple; p99 y máximos pueden superarlo (hasta
  278 ms en frío). Entorno, tablas y comandos en
  `docs/mediciones_buscador_semana_5.md`.
- [x] Ajustar la indexación según las mediciones: pesos, sinónimos, prefijos en
  `tsquery` o respaldo con `ILIKE`. (Mejorar la precisión y la velocidad sin
  añadir IA en tiempo real.)
  **Evidencia:** tres cambios locales verificados con 8.000 productos:
  (1) migración `scripts/migracion_14_0.sql` con pesos A/B/C/D en el
  `tsvector` (nombre > código/marca > presentación > descripción);
  (2) prefijos generados en PostgreSQL con `regexp_replace` sobre
  `plainto_tsquery`, sin concatenar el texto de la persona;
  (3) mapa explícito de sinónimos en `app/services/busqueda_service.py`
  (`foco`→`bombillo`, `desarmador`→`destornillador`, etc.).
  Resultado: 34/34 consultas encuentran su producto en Top 100 (antes 30/34) y
  los sinónimos semánticos pasan de 1/5 a 5/5. El p95 quedó en 45,21 ms en SQL
  y 83,64 ms en el endpoint, bajo el objetivo de 100 ms. Un índice trigram
  sobre `nombre` y los órdenes por `similarity` o longitud se probaron y se
  descartaron por no mejorar. Detalle en
  `docs/mediciones_buscador_semana_5.md` (sección 6).
- [x] Verificar que ninguna consulta del usuario ni ninguna etapa del ETL
  invoque un modelo de lenguaje, un servicio de embeddings o una API externa de
  IA. (Confirmar que la búsqueda y la ingesta sean locales en PostgreSQL y
  Python, a costo cero.)
  **Evidencia:** `tests/security/test_sin_ia_en_busqueda_y_etl.py` (6 pruebas
  aprobadas) revisa por AST los imports de `app/`, descarta SDK de IA en
  `requirements.txt` y claves en `.env.example`, y bloquea sockets durante la
  expansión de sinónimos y la extracción completa de un catálogo TXT. No hay
  imports de `openai`, `anthropic`, `transformers`, `sentence_transformers`,
  `pgvector` ni clientes HTTP en `app/`. La ruta de búsqueda solo usa
  `tsvector`/`tsquery`/`ILIKE` y la ingesta usa `pypdf`, PyMuPDF, `openpyxl` y
  `python-docx`. Detalle en `docs/verificacion_sin_ia_semana_5.md`.
- [x] Probar fallos del ETL local: archivos corruptos, columnas faltantes,
  formatos incompatibles, precios ilegibles y lotes que superan los límites;
  comprobar que el rechazo sea por archivo, con mensaje claro, sin detener el
  resto del lote.
  **Evidencia:** `tests/unit/test_etl_fallos.py` (13 pruebas aprobadas) cubre
  PDF/XLSX/DOCX corruptos, TXT no UTF-8, `.csv` no permitido, cabeceras sin
  código/nombre/precio, precio ilegible que conserva las filas válidas, archivo
  vacío, límite de filas, límite de tamaño y un lote con un archivo rechazado
  más uno válido. Se corrigió el mensaje de cabecera incompleta para indicar la
  columna exacta que falta. Detalle en
  `docs/pruebas_fallos_etl_semana_5.md`.
- [x] Revisar seguridad del flujo de búsqueda y del ETL, manejo de
  configuración y registros sin exponer credenciales ni datos innecesarios.
  (Confirmar que el ETL no requiere claves de OpenRouter/Gemini y que la
  información sensible no quede expuesta.)
  **Evidencia:** `tests/security/test_seguridad_busqueda_etl.py` (9 pruebas
  aprobadas) verifica SQL parametrizado, lista blanca de columnas de orden,
  escape de comodines `ILIKE`, saneamiento de nombres del ETL, errores y logs
  sin contenido del archivo, `.env` ignorado y `.env.example` solo con
  marcadores. Se corrigieron dos hallazgos: un bloque duplicado con un valor de
  apariencia de clave JWT real en `.env.example` (reemplazado por marcador) y
  el `repr` de `Settings`, que ahora oculta cadenas de conexión y JWT.
  Detalle en `docs/seguridad_busqueda_etl_semana_5.md`.
- [ ] **Entregable (pospuesto hasta finalizar Fase 2):** Acta 5 de validación
  del piloto, relevancia, seguridad y rendimiento del Buscador Comercial.
  (Documento con los resultados de precisión, velocidad y seguridad del piloto.)

---

## Semana 6:  Consulta de bitácora

- [x] Implementar el endpoint y la vista de consulta de bitácora para
  administradores, manteniendo la bitácora inmutable. (Permitir que administradores revisen el historial sin modificarlo.)
  — `app/api/v1/bitacora.py` expone `GET /api/v1/bitacora` y
  `GET /api/v1/bitacora/modulos` con la capacidad `bitacora:consultar`;
  `templates/bitacora.html` sirve el visor con filtros. La inmutabilidad se
  mantiene con los triggers de solo `INSERT`/`SELECT` y las 21 pruebas de
  `tests/integration/test_bitacora_api.py` pasan.
- [x] Probar permisos, valores límite y trazabilidad de las acciones. (Comprobar quién puede consultar el historial y que las acciones queden registradas.)
- [x] **Entregable:** Acta 6 de módulo  de bitácora. (Documento que resume el módulo de consulta del historial.)

---

## Semana 7: Preparación de producción en PC y documentación — en curso

El entorno objetivo de esta entrega es un PC anfitrión conectado a la red local
de la empresa, desde la que acceden los depósitos. Se reemplaza el VPS como
destino requerido en este cronograma. El funcionamiento en el PC y el acceso de
los depósitos ya fueron confirmados; las demás tareas de preparación siguen
pendientes.

- [x] Confirmar que el sistema funciona en el PC anfitrión de la empresa.
  (La aplicación ya opera en ese PC.)
- [x] Confirmar el acceso al sistema desde todos los depósitos mediante la red
  de la empresa. (Los depósitos ya utilizan esa conexión.)
- [x] Documentar la configuración de red del PC anfitrión y revisar que su
  dirección y reglas de acceso permitan mantener una conexión estable y segura.
- [x] Configurar variables y secretos de producción fuera del repositorio. (Guardar claves y ajustes de forma segura, separados del código.)
- [x] Implementar respaldos manuales y semanales de ambas bases y los archivos
  cargados, con carpeta configurable y retención de una copia. (Configuración
  para administradores; horario inicial lunes 02:00, hora de Venezuela.)
- [x] Verificar en el PC anfitrión la persistencia tras reinicios y ensayar la
  recuperación completa desde un archivo generado. (La interfaz permite crear
  y programar respaldos, pero la restauración aún es manual.)
- [x] Revisar salud, logs, permisos, límites de recursos y configuración de la
  API para el PC anfitrión. (Comprobar que el sistema esté preparado para funcionar de forma estable en la red local.)
- [x] Redactar y revisar manual técnico y guía breve de uso para el personal. (Preparar instrucciones para quienes administren y utilicen el sistema.)
- [x] Preparar un procedimiento de actualización y una lista de verificación
  para el PC anfitrión. (Documentar los pasos de mantenimiento y entrega.)
- [ ] **Entregable (pospuesto hasta finalizar Fase 2):** Acta 7 de preparación
  de producción y documentación. (Documento con el estado del PC anfitrión, la
  red y los manuales.)

---

## Semana 8: Validación final y entrega definitiva — en curso

- [x] Dejar el sistema en funcionamiento en el PC anfitrión y verificar el
  acceso desde todos los depósitos por la red de la empresa. (El sistema ya
  funciona en el PC y está disponible en esa red.)
- [x] Verificar salud y persistencia de la base de datos y los archivos después
  de reiniciar el PC o los servicios. (Comprobar que la operación se recupere
  correctamente después de un reinicio.)
- [x] Aplicar o verificar las migraciones necesarias y cargar una muestra
  autorizada del catálogo de producción, confirmando la búsqueda full-text
  sobre esa muestra. (Preparar la base de datos y comprobar que la búsqueda funcione con datos reales.)
- [x] Ejecutar pruebas finales funcionales, de permisos, seguridad y
  recuperación ante fallos. (Confirmar que las funciones, accesos y recuperación funcionen correctamente.)
- [x] Ejecutar en el PC anfitrión la prueba de carga acordada; reportar resultados y
  límites observados sin extrapolar datos de pruebas menores. (Medir el desempeño del servidor real e informar los resultados obtenidos.)
- [x] Resolver defectos críticos y verificar nuevamente los flujos principales. (Corregir los problemas más importantes y repetir las comprobaciones.)
- [ ] **Pospuesto hasta finalizar Fase 2:** entregar manuales y capacitar al
  personal de la ferretería. (Dar las instrucciones y enseñar al personal a
  utilizar el sistema.)
- [ ] Obtener conformidad del cliente y registrar pendientes aceptados, si los
  hubiera, después de completar la Fase 2. (Confirmar que el cliente recibe el
  sistema y dejar por escrito los pendientes aceptados.)
- [ ] **Entregable (después de Fase 2):** Acta 8 final de entrega, conformidad y
  recepción del sistema. (Documento que registra la entrega y aceptación final
  del sistema.)
  — Documento emitido en `docs/actas/acta_08_conformidad_final.md` el
  02/12/2026, con opciones de aceptación, pendientes conocidos y espacios para
  las firmas. Queda pendiente la firma de la empresa y la ejecución de la
  capacitación.

---

## Fase 2 (PRIORIDAD ACTUAL): Conexión con el Sistema de Ventas de la Ferretería

> **Replanificación comunicada el 25/11/2026:** la empresa prefiere completar
> esta fase antes de recibir las actas y manuales pendientes. El buscador se
> considera funcionalmente culminado; se conserva su implementación y sus
> resultados de validación. Los límites de las pruebas de carga quedan
> documentados en `pruebas.md` y no se declaran como resultados aprobados. Las
> tareas documentales de las semanas 5, 7 y 8 quedan pospuestas, no canceladas.
>
> **Antes de implementar:** levantar y aprobar los datos técnicos y el acceso
> al sistema de ventas. La aplicación permanece en la PC anfitriona y los
> usuarios acceden por la red de la empresa; la PC anfitriona llegará al
> servidor de ventas por la misma red Wi-Fi. No se usará VPS ni VPN en el
> diseño actual. Antes de consultar la base se deben verificar la conectividad
> entre equipos, el motor y esquema de datos y las credenciales de solo lectura
> autorizadas. Se deben respetar sin cambios los módulos de autenticación,
> roles y capacidades ya definidos.
>
> **Arquitectura prevista:** interfaz de chat y endpoints en la API FastAPI
> existente, ejecutada en Docker en la PC anfitriona. Un servicio interno de la
> aplicación normaliza la pregunta, detecta intents mediante reglas
> deterministas y ejecuta únicamente consultas predefinidas de solo lectura
> contra la base de ventas, usando una conexión separada por la Wi-Fi de la
> empresa. El alcance inicial es de 15-20 intents y alrededor de 25 variantes
> de redacción en total. No se crea un microservicio independiente ni se
> utilizan modelos de lenguaje (LLM) o servicios de IA en tiempo real.
>
> **Estado al 02/12/2026:** la Fase 2 opera sobre una copia DBISAM de solo
> lectura montada en `/dbisam` mediante `DBISAM_DATA_PATH`. El motor de ventas
> no es SQL: el lector local interpreta los archivos `.dat` y no requiere ODBC
> ni credenciales de base de datos. La copia validada conserva exactamente la
> misma estructura que la base real del sistema de ventas; al terminar, basta
> con cambiar `DBISAM_DATA_PATH` al directorio `Data` definitivo, mantenerlo
> en solo lectura y recrear la API (`docker compose ... up -d --force-recreate
> api`). El Acta de la Fase 2 está emitida en
> `docs/actas/acta_fase_2_conexion_sistema_ventas.md`; queda pendiente su
> firma. La medición de latencia de los reportes está documentada en
> `docs/mediciones_chat_dbisam.md`.

- [x] Crear la interfaz del chat en la aplicación existente, con estados
  inicial, cargando, respuesta, sin resultados y error; incluir el panel visual
  de conversaciones por usuario y mantener autenticación, permisos, protección
  CSRF, temas y tour. (Preparar la experiencia de conversación y los controles
  para el flujo de demostración.)
  **Evidencia:** `/chat` muestra preguntas de ejemplo, compositor y panel de
  conversaciones por usuario. El panel carga y crea conversaciones; las
  consultas se guardan como mensajes y hoy se resuelven contra la copia DBISAM
  de solo lectura.
- [x] Migrar los gráficos estadísticos existentes del chat y del Dashboard a
  Chart.js 4.5.1 servido localmente, con tooltips, leyendas interactivas,
  adaptación al tema y tablas accesibles; conservar la generación del PDF en
  el servidor. (Actualizar la visualización sin depender de un CDN.)
  **Evidencia:** bundle y helper compartido en `app/static/vendor/` y
  `app/static/js/graficas.js`; las vistas usan Chart.js para los gráficos del
  chat y del Dashboard. Esta mejora de presentación no completa la conexión
  con la base real de ventas ni los reportes basados en sus datos.
- [x] Diseñar e implementar el almacenamiento de conversaciones y mensajes
  asociado a cada usuario, definiendo tablas, base de destino, permisos,
  retención y API antes de persistir el historial. (Guardar y recuperar las
  sesiones de chat de forma aislada por cuenta.)
  — Implementado en `ferreteria_usuarios` mediante la migración `22_0`:
  tablas `chat_conversaciones` y `chat_mensajes`, clave foránea por usuario,
  permisos mínimos de la API, retención de 50 conversaciones y 500 mensajes,
  DTO Pydantic con `extra="forbid"` y rutas autenticadas bajo
  `/api/v1/chat/conversaciones`. La interfaz carga y crea conversaciones y
  conserva las preguntas y respuestas de demostración.
- [x] Implementar un flujo demostrativo de extremo a extremo con un endpoint
  autenticado que consulte un JSON local de inventario/ventas ficticios,
  responda mediante reglas deterministas y muestre la respuesta en el chat.
  (Probar interfaz, intents, endpoint y persistencia antes de conectar la base
  real.)
  **Evidencia:** `/api/v1/chat/conversaciones/{id}/consultar` resuelve consultas
  de stock, ventas y métricas mediante reglas deterministas, guarda ambos
  mensajes y conserva la conversación por usuario. El flujo demostrativo inicial
  fue sustituido por la conexión DBISAM de solo lectura descrita más abajo.
- [x] Levantar y aprobar los requisitos de conexión: servidor y dirección en
  la red Wi-Fi, motor y versión de base de datos, esquema, usuario de solo
  lectura, 15-20 preguntas/intents prioritarios, alrededor de 25 variantes de
  redacción y criterios de aceptación. Confirmar con el cliente si las 25
  variantes son totales o por intent. (Reunir los datos y permisos necesarios
  antes de consultar la base.)
- [x] Documentar el esquema de la base de datos del sistema de ventas.
  (Registrar las tablas, columnas y relaciones disponibles.)
  — `docs/dbisam.md` registra las tablas y campos usados (`Sinventario`,
  `SinvDep`, `Sdepositos`, `SFixed`, `SOperacionInv`, `SDetalleVenta`,
  `Anulaciones`), sus tipos, conteos y las relaciones comprobadas. El validador
  `scripts/validar_dbisam_copia.py` contrasta estructura, índices presentes y
  agregados de integridad sin exponer registros.
- [x] Verificar la conectividad por la Wi-Fi de la empresa y configurar el
  acceso de solo lectura desde la PC anfitriona; coordinar con el responsable
  de red si existen reglas de firewall o segmentación. (Conectar por la red
  existente sin habilitar accesos innecesarios.)
- [x] Implementar un endpoint de consulta dentro de la API actual y un servicio
  interno de lectura con pool/conexión independiente y credenciales de solo
  lectura. (Consultar el sistema de ventas sin desplegar otro servicio ni
  modificar la base original.)
  — `/api/v1/chat/conversaciones/{id}/consultar` y `/api/v1/estadisticas-ventas`
  usan el lector DBISAM local (`app/services/dbisam_lector.py`). La copia se
  monta con `read_only` en `/dbisam`; al no ser SQL, no requiere usuario ni
  credenciales de base de datos, solo la ruta de los archivos.
- [x] Implementar normalización de texto y detección determinista de intents
  mediante reglas/regex; spaCy y NLTK no son requisitos para este alcance.
  (Reconocer ventas, stock y métricas sin generar SQL desde la pregunta.)
  **Evidencia:** `app/services/chat_intents.py` normaliza acentos, corrige de
  forma conservadora errores de una edición/transposición en palabras clave y
  detecta intents sin modelo ni SQL dinámico. La respuesta indica la corrección.
- [x] Crear un catálogo cerrado inicial de 15-20 intents con alrededor de 25
  variantes de redacción en total. (Cubrir preguntas de stock, ventas y
  resumen del inventario con frases frecuentes.)
  **Evidencia:** 30 intents definidos en `app/services/chat_intents.py` y 47
  frases de prueba en `tests/unit/test_chat_consultas.py`, además de las
  variantes de período y ranking de `tests/unit/test_chat_ventas.py`.
- [x] Asociar cada intent con consultas predefinidas y de solo lectura, solo
  después de aprobar el esquema real del sistema de ventas. (No generar ni
  aceptar consultas a partir del texto libre del usuario.)
  — El motor es DBISAM, no SQL: cada intent resuelve tablas y campos concretos
  mediante `app/services/dbisam_lector.py` (lectura binaria de `.dat`) y
  `app/services/chat_dbisam.py`; no hay SQL dinámico ni escritura sobre la
  copia. `test_chat_consultas.py` verifica que una pregunta no reconocida no
  ejecute consultas y `test_chat_dbisam.py` comprueba el fallo explícito si la
  copia no está montada.
- [x] Implementar extractor de entidades para fechas, productos y montos.
  (Convertir expresiones acordadas como "mes pasado" o "primer trimestre" en
  parámetros tipados; implementar solo las entidades necesarias por intent.)
  — Fechas relativas y absolutas, ventanas móviles y rangos en
  `obtener_rango_periodo_ventas`; productos por nombre o código
  (`_buscar_producto`, `_buscar_productos_mencionados`); límites de ranking y
  rangos de existencia en `chat_intents.py`. Los montos se formatean en las
  respuestas; no existe un intent que filtre por monto, por lo que no se añadió
  una entidad que ningún flujo use.
- [x] Generar respuestas con plantillas de texto y estadísticas.
  (Describir los resultados SQL de forma legible para el usuario.)
  — `_responder_ventas` y `_responder_intent` redactan respuestas breves con
  totales, unidades, rankings y período; `stats` y `chat_exportaciones`
  preparan los datos de los informes. Las respuestas aclaran la fuente DBISAM,
  el período consultado y que el total neto no equivale al dinero cobrado.
- [x] Implementar reportes de ventas a partir de la conexión.
  (Mostrar cómo se han vendido los productos en períodos específicos.)
  — Chat y módulo `/estadisticas-ventas` consultan `SOperacionInv` y
  `SDetalleVenta`; incluyen resumen, evolución, rankings y descarga XLSX.
- [x] Mostrar stock real contrastado con el inventario del sistema.
  (Comparar las existencias registradas con las del punto de venta.)
  — El stock proviene de `SinvDep` en la copia DBISAM de solo lectura; el
  Dashboard y el chat excluyen productos sin fila (no los asumen en cero) y
  rechazan consolidar varios depósitos. La copia validada replica la estructura
  real, por lo que el único cambio pendiente es apuntar `DBISAM_DATA_PATH` al
  directorio `Data` de producción. La semántica contable de estados y totales
  debe seguir contrastándose con A2 antes de publicarlos como cifras oficiales.
- [x] Implementar métricas comerciales y tablero de indicadores.
  (Resumir el desempeño del negocio en pantalla.)
  — `/dashboard` muestra indicadores del catálogo, existencias por depósito y
  categoría, gráficos y actividad de cargas; `/estadisticas-ventas` agrega
  resumen del período, evolución y rankings de más/menos vendidos, con
  preferencia de período por cuenta y exportación XLSX.
- [x] Probar permisos, latencia y trazabilidad de los reportes.
  (Comprobar que solo las personas autorizadas vean los reportes y que las
  consultas no afecten la velocidad del buscador.)
  — `docs/mediciones_chat_dbisam.md` registra la medición del 02/12/2026:
  primera respuesta del chat en 118 ms; inventario caliente por debajo de 7 ms
  (stock por producto ~520 ms por la búsqueda difusa); ventas y reporte anual
  entre 1,5 y 3,7 s porque releen ~240 MB de DBISAM en cada consulta;
  exportaciones XLSX por debajo de 2 s. El medidor reproducible es
  `tests/medir_chat_dbisam.py`. Permisos, propiedad de conversaciones y
  auditoría de descargas: 39 pruebas unitarias pasan; bitácora: 21 pruebas de
  integración pasan. La búsqueda Full-Text vive en PostgreSQL y no comparte
  bloqueos ni caché con DBISAM; no se hizo una prueba de carga mixta
  buscador+reportes, que queda como límite documentado. La migración 5.0 se
  ajustó para no crear un índice sobre la columna `correo` que la 23.0 elimina,
  lo que impedía clonar la base de pruebas.
- [ ] **Entregable:** Acta de la Fase 2 con los reportes operativos y
  aceptación del cliente. (Documento que registra la entrega de este módulo
  una vez implementado, validado y aceptado.)
  — Documento emitido en
  `docs/actas/acta_fase_2_conexion_sistema_ventas.md` el 02/12/2026. La
  implementación y la verificación técnica están cerradas; quedan pendientes
  las firmas del representante de la empresa y del responsable de A2.

---
