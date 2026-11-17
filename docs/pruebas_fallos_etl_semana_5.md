# Semana 5 — Pruebas de fallos del ETL local

| Campo | Detalle |
|---|---|
| **Proyecto** | Sistema Web de Gestión de Inventario con Inteligencia Artificial |
| **Empresa** | FERRE-INVERSIONES PEREZ C.A. |
| **Etapa** | Validación del piloto y calidad del Buscador Comercial |
| **Alcance** | Tarea 6: archivos corruptos, columnas faltantes, formatos incompatibles, precios ilegibles y límites del lote |
| **Estado** | Verificado con pruebas automatizadas |

## 1. Qué se probó

La tarea 6 exige comprobar que el ETL rechaza un archivo defectuoso **por
archivo**, con un mensaje claro y **sin detener el resto del lote**. Se
cubrieron cinco familias de fallo:

| Familia | Ejemplo | Resultado esperado |
|---|---|---|
| Archivo corrupto | PDF, XLSX o DOCX con bytes inválidos | `error` con mensaje de formato dañado |
| Codificación inválida | TXT que no es UTF-8 | `error` con mensaje de codificación |
| Columnas faltantes | cabecera sin código, nombre o precio | `error` indicando qué columna falta |
| Precio ilegible | `NO_ES_PRECIO` en una fila | `parcial`: se conservan las filas válidas |
| Límites | demasiadas filas o archivo muy grande | `error` con el límite superado |
| Formato no permitido | `.csv` | `rechazado` sin leer el contenido |

## 2. Cómo se ejecutan

Las pruebas usan `extraer_catalogo_en_memoria`, que recorre la misma extracción
que la ingesta real pero no escribe en PostgreSQL ni en disco. Así se pueden
probar los fallos sin depender de una base disponible.

```powershell
python -m pytest tests\unit\test_etl_fallos.py -q
```

Resultado:

```text
.............                                                            [100%]
13 passed, 1 warning in 6.12s
```

La advertencia es de `pymupdf` por una API obsoleta de Python 3.17, no por un
fallo del ETL.

## 3. Matriz de resultados

| Caso | Entrada | Estado | Mensaje observado |
|---|---|---|---|
| PDF corrupto | `%PDF-1.4 basura` | `error` | `No se pudo abrir el PDF` |
| XLSX corrupto | bytes que no son ZIP | `error` | `El archivo comprimido esta danado` |
| DOCX corrupto | bytes que no son ZIP | `error` | `El archivo comprimido esta danado` |
| TXT no UTF-8 | bytes `\xff\xfe...` | `error` | `El archivo TXT debe estar codificado en UTF-8` |
| Formato `.csv` | texto con comas | `rechazado` | `Formato no permitido; use PDF, XLSX, DOCX o TXT` |
| Falta nombre | `Codigo;Precio` | `error` | `La cabecera no contiene las columnas obligatorias: nombre` |
| Falta código | `Nombre;Precio` | `error` | `La cabecera no contiene las columnas obligatorias: codigo` |
| Falta precio | `Codigo;Nombre` | `error` | `La cabecera no contiene las columnas obligatorias: precio` |
| Precio ilegible | `SKU-2;Taladro;NO_ES_PRECIO` | `parcial` | `Fila 3: Precio invalido` |
| Demasiadas filas | 3 filas con límite 2 | `error` | `El archivo supera el maximo de 2 filas` |
| Archivo muy grande | límite temporal de 10 bytes | `rechazado` | `El archivo supera el limite de 100 MB` |
| Archivo vacío | 0 bytes | `error` | `El archivo esta vacio` |

Las filas válidas de un archivo parcial se conservan: en el caso del precio
ilegible, el producto `SKU-1` se extrae y solo se descarta `SKU-2`.

## 4. Aislamiento del lote

`tests/unit/test_etl_fallos.py` envía dos archivos a
`POST /api/v1/inventario/ingesta`:

1. `roto.csv`, rechazado por formato.
2. `bueno.txt`, con un producto válido.

La respuesta conserva **los dos resultados**:

```json
{
  "total_archivos": 2,
  "archivos_rechazados": 1,
  "archivos_ok": 1,
  "resultados": [
    {"nombre": "roto.csv", "estado": "rechazado"},
    {"nombre": "bueno.txt", "estado": "ok", "filas_ok": 1}
  ]
}
```

El bucle de la ruta procesa cada archivo dentro de su propio `try/finally` y
cierra el archivo aunque falle. Un error de extracción no propaga una excepción
al lote: `procesar_archivo` lo convierte en un resultado `error` o `rechazado`.

## 5. Límites verificados

| Límite | Valor por defecto | Prueba |
|---|---:|---|
| Filas por archivo | 20.000 | Bajado a 2 y verificado |
| Líneas de texto | 1.000.000 | Validado en el parser |
| Páginas PDF | 500 | Validado al abrir el PDF |
| Páginas DOCX | 500 | Requiere LibreOffice; se valida antes de extraer |
| Tamaño por archivo | 100 MB | Verificado con un límite reducido |
| Archivos por lote | 20 | Verificado en `tests/unit/test_api_extraccion.py` |
| Entradas y tamaño de ZIP | 500 / 100 MB | `_validar_paquete` rechaza bombas de compresión |

En Docker los límites se pueden ampliar con las variables `ETL_MAX_*`; las
pruebas fijan los valores documentados para no depender del entorno.

## 6. Corrección aplicada

Al probar cabeceras incompletas, el ETL respondía con un mensaje engañoso:
`Precio vacio o negativo` para todas las filas, aunque el problema real era que
faltaba la columna `nombre` o `codigo`.

Se separó el reconocimiento parcial de columnas (`_campos_de_cabecera`) y se
agregó una comprobación de cabecera (`_es_fila_de_cabecera`). Ahora el mensaje
dice exactamente qué columna obligatoria falta y no se confunde un código
`SKU-1` con la cabecera `sku`.

## 7. Conclusión

El ETL rechaza los archivos defectuosos sin tumbar el lote, informa la causa y
conserva las filas válidas de un archivo parcial. Los límites de filas, tamaño,
páginas y compresión están activos y se probaron con valores reducidos para que
la prueba sea rápida y determinista.
