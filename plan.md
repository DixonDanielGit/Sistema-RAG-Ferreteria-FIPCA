## Problema

`app/services/etl_service.py` concentra aproximadamente 6761 líneas y mezcla configuración, validaciones, normalización, extracción por formato, heurísticas PDF, persistencia y administración de archivos. Aunque funciona, eso eleva el acoplamiento y dificulta probar, modificar y revisar cambios.

## Opinión

Sí conviene desacoplarlo, pero mediante una migración por responsabilidades con compatibilidad hacia atrás. No conviene mover funciones mecánicamente en una sola fase: las estrategias PDF tienen dependencias internas extensas y las pruebas usan varios símbolos privados actuales.

## Seguridad del plan

La propuesta tiene un riesgo técnico bajo si se aplica por fases, porque no modifica primero la lógica ni cambia contratos. Mi confianza es alta para extraer configuración, errores, normalización y almacenamiento; media-alta para XLSX/DOCX/TXT; y media para PDF, debido a la gran cantidad de heurísticas internas.

La fachada `etl_service.py` seguirá siendo importable durante toda la migración. Cada fase deberá preservar firmas, respuestas, excepciones y comportamiento observable antes de permitir cambios internos. Si una fase falla una prueba funcional o introduce una diferencia, se detiene y se corrige o revierte ese módulo antes de continuar.

El único punto que requiere especial cuidado es mover PDF: no se debería reescribir las estrategias, sino copiar primero sus bloques a submódulos conservando las llamadas existentes y ejecutar la suite inmediatamente después. Del mismo modo, persistencia y almacenamiento deben permanecer separados hasta cerrar pruebas de integración.

## Fases propuestas

1. Crear un paquete `app/services/etl/` y conservar `app/services/etl_service.py` temporalmente como fachada que reexporta el contrato público y los símbolos privados usados por pruebas o scripts.
2. Extraer primero los módulos transversales y de menor acoplamiento:
   - `config.py`: límites, extensiones y constantes de configuración.
   - `errors.py`: excepciones de ingesta.
   - `domain.py`: normalización de texto, precios, códigos, nombres, cabeceras y consolidación de productos.
   - `storage.py`: rutas seguras, JSON temporal y manejo de archivos originales.
3. Separar los lectores por formato:
   - `parsers/txt.py`
   - `parsers/xlsx.py`
   - `parsers/docx.py`
   - `parsers/pdf.py`
   - `parsers/base.py` para el flujo común de filas y validación.
4. Mantener las heurísticas PDF agrupadas internamente en submódulos, por ejemplo `pdf/layout.py`, `pdf/tables.py`, `pdf/cards.py` e `pdf/inferred.py`, en lugar de crear un archivo PDF de tamaño similar.
5. Extraer la persistencia hacia `repository.py` o `persistence.py`, aislando `inventario_model`, inserciones, verificaciones, eliminación de registros y limpieza de originales.
6. Dejar en `service.py` la orquestación:
   - validación del archivo;
   - selección del parser;
   - previsualización;
   - consolidación;
   - persistencia;
   - construcción de respuestas y excepciones.
7. Actualizar importaciones internas y scripts a APIs explícitas nuevas, sin romper consumidores existentes durante la transición. Añadir después una fase de limpieza para retirar reexportaciones privadas solo cuando las pruebas hayan cambiado.

## Riesgos y mitigaciones

- Riesgo de ciclos con `app.models.inventario`: los módulos ETL que necesitan persistencia serán los únicos que importarán el modelo; el modelo no importará el paquete ETL.
- Riesgo de cambios masivos en heurísticas PDF: mover código sin cambiar firmas ni lógica en el primer pase, ejecutar la suite ETL y extraer submódulos únicamente después.
- Riesgo de romper pruebas o scripts: la fachada conservará nombres públicos y privados existentes durante la migración; las pruebas nuevas pueden migrarse gradualmente a imports específicos.
- Riesgo de ocultar dependencias transversales: los límites y excepciones tendrán módulos propios y no se repetirán entre parser, orquestación y API.

## Validación

- Ejecutar primero las pruebas unitarias ETL existentes que cubren TXT, XLSX, DOCX, PDF y persistencia.
- Ejecutar las pruebas de integración de previsualización, ingesta y eliminación.
- Ejecutar pruebas de seguridad ETL y una prueba de API/configuración para verificar límites y formatos.
- Añadir pruebas de imports del paquete nuevo y conservar una prueba que confirme compatibilidad de `etl_service` como fachada.

## Archivos que se mantendrán

- `app/services/etl_service.py`: seguirá existiendo durante la migración. Su responsabilidad final será ser una fachada corta que reexporte funciones públicas y, temporalmente, símbolos privados usados por scripts o pruebas. No debería contener extracción ni persistencia.
- `app/models/inventario.py`: se mantiene. El ETL podrá importarlo para persistencia, pero el modelo no debe importar el paquete ETL.
- `app/api/v1/inventario.py`: se mantiene. La API seguirá coordinando HTTP, pero delegará límites y operaciones ETL a la nueva capa.
- Las pruebas existentes: se mantienen inicialmente para evitar una migración simultánea. Se actualizarán por grupos hasta referirse a módulos específicos.

## Archivos nuevos

```text
app/services/etl/
  __init__.py
  config.py
  errors.py
  domain.py
  storage.py
  service.py
  persistence.py
  dispatcher.py
  parsers/
    __init__.py
    base.py
    txt.py
    xlsx.py
    docx.py
    pdf.py
  pdf/
    __init__.py
    model.py
    layout.py
    tables.py
    cards.py
    labeled.py
    inferred.py
    total_tools.py
    merger.py
```

Responsabilidades previstas:

- `config.py`: límites configurables, extensiones permitidas, tamaños máximos y encabezados/sinónimos universales.
- `errors.py`: `ErrorIngesta`, `CabeceraIngestaAusente`, `ArchivoSinFilasValidas` y `SeleccionPrecioRequerida`.
- `domain.py`: texto, moneda, precio, código, nombre, cabecera, mapeo de filas y consolidación de duplicados.
- `storage.py`: validación de rutas, escritura/lectura de JSON temporal, nombres seguros y eliminación segura de originales.
- `persistence.py`: inserción de productos/ofertas, actualización de resultados y eliminación de archivos/registros.
- `service.py`: orquesta previsualización, extracción en memoria, procesamiento e ingesta diferida.
- `dispatcher.py`: recibe nombre/contenido y delega a XLSX, DOCX, PDF o TXT.
- `parsers/base.py`: operaciones comunes de extracción por filas, límites de filas y construcción de productos.
- `parsers/txt.py`: interpretación delimitada y posicional de archivos de texto.
- `parsers/xlsx.py`: lectura de hojas, cabeceras compuestas y selección ambigua de precio.
- `parsers/docx.py`: tablas, fichas etiquetadas y paginación mediante LibreOffice.
- `parsers/pdf.py`: carga única del PDF, preprocesamiento y coordinación de estrategias PDF.
- `pdf/model.py`: `_PaginaPlana` y estructuras comunes de posiciones y palabras.
- `pdf/layout.py`: reconstrucción de texto, líneas, bandas, columnas y geometría.
- `pdf/tables.py`: detección y lectura de tablas.
- `pdf/cards.py`: tarjetas, cuadros y fichas espaciales.
- `pdf/labeled.py`: fichas con etiquetas y tarjetas etiquetadas.
- `pdf/inferred.py`: estrategias heurísticas inferidas.
- `pdf/total_tools.py`: estrategia específica de catálogo TOTAL TOOLS.
- `pdf/merger.py`: combinación, puntuación y selección de resultados de varias estrategias.

## División interna de PDF

Las líneas PDF se repartirán por responsabilidad, no por tamaño fijo. Una función puede permanecer en `layout.py` si lee geometría; puede pasar a `cards.py` si reconoce tarjetas; y el selector general permanecerá en `pdf.py` o `merger.py`. El objetivo es mantener módulos acotados, no crear un reemplazo PDF de igual tamaño.

## Archivos que se eliminarán

No se eliminará ningún archivo en la primera fase. `etl_service.py` solo podrá transformarse o eliminarse después de cumplir todas estas condiciones:

1. Las importaciones internas ya usan `app.services.etl`.
2. Los scripts ya usan APIs explícitas del paquete nuevo.
3. Las pruebas ya no dependen de reexportaciones privadas salvo donde una compatibilidad temporal sea deliberada.
4. Toda la suite ETL, integración, seguridad y API pasa con el código nuevo.
5. Se aprueba retirar definitivamente la fachada legacy.

Cuando ese criterio se cumpla, `etl_service.py` se puede reemplazar por una capa corta; no es necesario eliminar el módulo para desacoplarlo. Si se decide eliminarlo definitivamente, cambiará el nombre a una nueva fachada compatible o se eliminarán todos los imports antiguos junto con sus referencias. La eliminación no es parte obligatoria del plan inicial.

## Qué sigue ahora

Estado actual: el archivo sigue teniendo aproximadamente 6490 líneas, pero ya contiene módulos separados para configuración, errores, dominio, almacenamiento, modelo PDF y persistencia.

Siguiente fase, en cuatro cortes independientes:

1. Extraer la lógica común de filas y cabeceras desde `_es_fila_de_cabecera` hasta `_extraer_filas` hacia `etl/parsers/base.py`. Esta fase no cambiará firmas ni respuestas.
2. Extraer TXT, XLSX y DOCX hacia `etl/parsers/txt.py`, `xlsx.py` y `docx.py`. La fachada seguirá reexportando `_extraer_txt`, `_extraer_xlsx`, `_extraer_docx`, `_validar_paginas_docx` y `_contar_paginas_docx` hasta que las pruebas migren.
3. Extraer `PDF` por grupos: primero cargador/layout y tablas; después cuadros/tarjetas; después heurísticas inferidas y TOTAL TOOLS. `_extraer_pdf` seguirá coordinando temporalmente los submódulos.
4. Extraer orquestación y persistencia completa hacia `service.py`, `dispatcher.py` y `persistence.py`. Solo al final se reducirá `etl_service.py` a una fachada corta y se actualizarán scripts, API y pruebas.

Criterio de paso por corte:

- Ejecutar las pruebas unitarias del área movida inmediatamente.
- Ejecutar las pruebas de integración relacionadas si la base disponible lo permite.
- No avanzar si cambia una firma, excepción, estado HTTP o resultado de extracción.
- Mantener cada movimiento como commit o cambio reversible separado.
