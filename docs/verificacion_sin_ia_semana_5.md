# Semana 5 — Verificación de que la búsqueda y el ETL no usan IA

| Campo | Detalle |
|---|---|
| **Proyecto** | Sistema Web de Gestión de Inventario con Inteligencia Artificial |
| **Empresa** | FERRE-INVERSIONES PEREZ C.A. |
| **Etapa** | Validación del piloto y calidad del Buscador Comercial |
| **Alcance** | Tarea 5: confirmar que la búsqueda y la ingesta son locales, sin IA ni APIs externas |
| **Estado** | Verificado con pruebas estáticas y de ejecución |

## 1. Qué se verificó

La tarea 5 pide confirmar que **ninguna consulta del usuario** ni **ninguna
etapa del ETL** invoque:

- un modelo de lenguaje (LLM);
- un servicio de embeddings;
- una API externa de IA;
- una clave de proveedor de IA.

La búsqueda debe resolverse en PostgreSQL y la ingesta en Python, a costo cero.
La verificación cubre dos caminos:

1. **Buscador Comercial:** ruta `/api/v1/inventario/busqueda` →
   `buscar_productos_fulltext` → `tsvector` / `tsquery` / `ILIKE`.
2. **ETL local:** extracción de PDF, XLSX, DOCX y TXT con `pypdf`, PyMuPDF,
   `openpyxl` y `python-docx`, normalización y carga en PostgreSQL.

## 2. Método

### 2.1 Revisión estática del código

Se recorren todos los archivos `app/**/*.py` con el módulo `ast` de Python y se
extraen sus imports. La prueba falla si aparece cualquiera de estos paquetes:

`openai`, `anthropic`, `google.generativeai`, `google.genai`, `vertexai`,
`cohere`, `mistralai`, `groq`, `together`, `replicate`, `litellm`,
`langchain`, `llama_index`, `transformers`, `sentence_transformers`,
`fastembed`, `huggingface_hub`, `ollama`.

También se revisa que `app/` no importe `pgvector` ni clientes HTTP
(`requests`, `httpx`, `aiohttp`) para descartar llamadas salientes.

### 2.2 Revisión de dependencias y configuración

- `requirements.txt` no debe declarar ningún SDK de IA.
- `.env.example` y el código no deben contener variables como
  `OPENAI_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`,
  `ANTHROPIC_API_KEY`, `HUGGINGFACE_API_KEY`, etc.

### 2.3 Bloqueo de red en ejecución

Para probar el camino real, la prueba sustituye `socket.connect`,
`socket.connect_ex`, `socket.create_connection` y `socket.getaddrinfo` por una
función que lanza `AssertionError`. Con la red bloqueada se ejecutan:

- `expandir_consulta("foco")` y `_expresion_tsquery_prefijo(...)`, que arman la
  consulta del buscador;
- `extraer_catalogo_en_memoria("catalogo-local.txt", ...)`, que recorre la
  misma etapa de extracción del ETL sobre un catálogo TXT con dos productos.

Si cualquiera de esas etapas intentara conectarse a un servicio externo, la
prueba fallaría antes de terminar.

## 3. Evidencia

Archivo de pruebas:
`tests/security/test_sin_ia_en_busqueda_y_etl.py`.

```powershell
python -m pytest tests\security\test_sin_ia_en_busqueda_y_etl.py -q
```

Resultado:

```text
......                                                                   [100%]
6 passed, 1 warning in 1.84s
```

| Prueba | Qué comprueba | Resultado |
|---|---|---|
| `test_el_codigo_de_la_aplicacion_no_importa_sdks_de_ia` | Imports de `app/` sin SDK de IA | Aprobada |
| `test_la_aplicacion_no_importa_pgvector_ni_clientes_http` | Sin `pgvector`, `requests`, `httpx` ni `aiohttp` | Aprobada |
| `test_las_dependencias_no_incluyen_sdk_de_ia` | `requirements.txt` sin SDK de IA | Aprobada |
| `test_no_hay_variables_de_entorno_de_proveedores_de_ia` | Sin claves de IA en `.env.example` y código | Aprobada |
| `test_la_consulta_del_usuario_se_expande_sin_red` | Sinónimos y `tsquery` se arman sin red | Aprobada |
| `test_el_etl_extrae_un_catalogo_sin_red` | Extracción TXT completa con red bloqueada | Aprobada |

La advertencia de `pymupdf` es de la librería (uso de `typing.ByteString`
obsoleto en Python 3.17), no de una conexión de red.

## 4. Cómo funciona cada camino

### 4.1 Buscador Comercial

1. La persona escribe una consulta; la ruta valida la longitud mínima.
2. `expandir_consulta` agrega sinónimos desde un mapa local de texto. No hay
   modelo ni vector: son reemplazos de palabras revisados por el equipo.
3. `buscar_productos_fulltext` envía cada variante como parámetro `%s` a
   PostgreSQL.
4. PostgreSQL usa el `tsvector` generado con pesos A/B/C/D, el índice GIN y el
   respaldo `ILIKE`. La consulta de prefijo se construye con
   `regexp_replace(plainto_tsquery(...))` dentro del motor.
5. La respuesta sale de la base local. No hay llamada HTTP, ni cola, ni
   servicio de inferencia.

### 4.2 ETL local

1. El archivo se lee en memoria y se identifica por extensión.
2. `pypdf` / PyMuPDF extraen texto de PDF; `openpyxl` lee XLSX;
   `python-docx` lee DOCX; el lector propio procesa TXT.
3. Las reglas de normalización convierten precios, códigos, monedas y
   presentaciones con expresiones regulares y `Decimal`.
4. La carga usa `INSERT` parametrizados en PostgreSQL.
5. Ninguna etapa llama a un modelo, a un embedding o a una API externa.

## 5. Dependencias heredadas

`requirements.txt` conserva `pgvector` y `init.sql` conserva columnas e índices
vectoriales de la Semana 4. Eso **no** implica una llamada a IA:

- `app/` no importa `pgvector` (la prueba lo verifica).
- La búsqueda actual no lee ni escribe columnas vectoriales.
- Los índices heredados no se consultan en el flujo de búsqueda.

Se mantienen para no romper una base creada con la migración anterior. Una
limpieza futura puede eliminarlos con una migración específica.

## 6. Límites de la verificación

- La prueba bloquea la red en Python. No audita el tráfico del proceso
  PostgreSQL, pero el motor solo ejecuta las funciones locales `tsvector`,
  `tsquery`, `ts_rank`, `regexp_replace` y `ILIKE`; no hay extensiones de IA
  instaladas.
- La prueba no se conecta a PostgreSQL para no depender de una base disponible.
  La latencia y el comportamiento real de la consulta se midieron en
  `docs/mediciones_buscador_semana_5.md`.
- La revisión estática cubre `app/`. Los scripts de migración solo ejecutan SQL
  local y no importan SDK de IA.

## 7. Conclusión

La búsqueda y la ingesta cumplen la condición de la Semana 5: **son locales, no
usan IA en tiempo real y no dependen de APIs externas**. El costo variable de
una consulta es el de PostgreSQL en el servidor propio; no hay tokens,
suscripciones ni llamadas facturadas por uso.
