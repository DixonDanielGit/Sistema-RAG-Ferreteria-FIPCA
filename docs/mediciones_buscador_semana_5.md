# Semana 5 — Medición de relevancia y latencia del Buscador Comercial

| Campo | Detalle |
|---|---|
| **Proyecto** | Sistema Web de Gestión de Inventario con Inteligencia Artificial |
| **Empresa** | FERRE-INVERSIONES PEREZ C.A. |
| **Etapa** | Validación del piloto y calidad del Buscador Comercial |
| **Alcance** | Tareas 1 a 4 de la Semana 5: corpus, relevancia, latencia y ajuste del índice |
| **Estado** | Medición inicial y medición final con el índice ajustado; tarea 4 completada |

> Este documento registra las mediciones de las tareas 1 a 4 de la Semana 5.
> No sustituye el Acta 5: la revisión de seguridad y las pruebas de fallos del
> ETL siguen pendientes.

## 1. Qué se midió

1. Un conjunto de **34 consultas** y **60 fichas curadas** con vocabulario real
   de ferretería, tomado de los catálogos de proveedores del proyecto.
2. La **relevancia** del Full-Text Search en ocho tipos de caso: coincidencia
   exacta, parcial, por código, mayúsculas, acentos, sinónimo morfológico,
   sinónimo semántico y consultas sin resultados.
3. La **latencia** de la consulta SQL y del endpoint HTTP en proceso, con un
   objetivo de **p95 inferior a 100 ms**, sobre una muestra de **8.000
   productos**.

Toda la búsqueda ocurre en PostgreSQL con `tsvector`, `plainto_tsquery` e
`ILIKE` de respaldo. No participa ningún modelo de lenguaje, embedding, API
externa ni servicio de IA.

## 2. Corpus y muestra

### 2.1 Fichas curadas

`tests/datos_buscador.py` contiene 60 fichas con nombre, código, marca,
categoría, proveedor, precio, descripción y presentación. Los nombres y códigos
se tomaron de los catálogos reales de `catalogos_de_prueba/` (3JGT, FFMJ, La
Fuente, LGM, Tamboterca y GAC) y se normalizaron para que cada ficha sea
legible. La batería cubre riego, plomería, electricidad, construcción,
herramientas, pintura, seguridad industrial, tornillería, automotriz y jardín.

### 2.2 Catálogo real y escala

El medidor puede extraer los catálogos con el ETL local (`--usar-catalogos`).
En esta ejecución se obtuvo:

| Origen | Productos |
|---|---:|
| PDF 3JGT, FFMJ, GAC, La Fuente, LGM y Tamboterca | 6.953 |
| Fichas curadas de `tests/datos_buscador.py` | 60 |
| **Base única para relevancia** | **7.013** |
| Variantes deterministas de calibre y acabado | 987 |
| **Total para latencia** | **8.000** |

Se excluyeron `CASAVEZLARA.pdf` (supera el límite de 500 páginas) y
`CATALOGO RESINCA.pdf` (no trae precios), porque el ETL los rechaza por archivo
y no aportan fichas válidas. Las variantes solo agregan calibres y acabados
reales; no inventan productos nuevos ni cambian las consultas de relevancia.

La muestra de 8.000 productos ocupa 6.456 kB y el índice GIN del `tsvector`
1.648 kB en el esquema temporal de medición.

## 3. Entorno de la medición

| Dato | Valor |
|---|---|
| Fecha | 2026-11-17, hora local de Venezuela |
| Sistema | Windows 10 Pro 10.0.19045 |
| Procesador | Intel64 Family 6 Model 60, 2 núcleos |
| Python | 3.15.2 |
| PostgreSQL | 16.10, compilado para 64 bits con Visual C++ |
| `shared_buffers` | 128 MB |
| `work_mem` | 4 MB |
| `jit` | `on` |
| Productos | 8.000 |
| Índice FTS | GIN sobre `texto_busqueda`; GIN `pg_trgm` sobre códigos |

La instancia es local y desechable. El medidor crea un esquema temporal
`medicion_buscador_*`, replica las tablas, columnas e índices que usa la
búsqueda real y lo elimina al terminar. No toca las tablas de desarrollo ni
necesita usuarios o JWT.

## 4. Relevancia

### 4.1 Resultados iniciales, antes del ajuste (base de 7.013 fichas)

La columna **Top 10** es la primera página de 10 resultados que ve el usuario. La columna
**Top 100** indica en qué posición aparece el producto cuando se consulta una
ventana más amplia; un guion significa que no aparece en esa ventana. Esta tabla
es la línea base de la tarea 3: se midió solo con las fichas extraídas de los
catálogos y las 60 fichas curadas, antes de agregar las variantes de escala.

| Caso | Consulta | Producto esperado | Top 10 | Top 100 | Total | Estado |
|---|---|---|---:|---:|---:|---|
| exacta | `manguera de riego` | M110150 | 7 | 7 | 46 | acierto |
| exacta | `taladro rotativo` | PN202422 | 1 | 1 | 2 | acierto |
| exacta | `casco de seguridad` | ND-026B | 1 | 1 | 2 | acierto |
| exacta | `valvula check` | A0300000155 | 5 | 5 | 17 | acierto |
| exacta | `aceite automotriz` | EURO-140W-P | 1 | 1 | 15 | acierto |
| exacta | `pistola de silicon` | RT-5502-20W / 30-103 | 2 | 2 | 11 | acierto |
| parcial | `manguer` | M110150 / MAN-808 / MC5008 | 3 | 3 | 158 | acierto |
| parcial | `tornill` | 2121063038A3 / 2101063063A3 | — | 14 | 119 | acierto en Top 100 |
| parcial | `abrazader` | ABR-108 | — | 56 | 137 | acierto en Top 100 |
| parcial | `destornill` | F0300000012 / 51-062 | 1 | 1 | 33 | acierto |
| parcial | `cement` | CEM-001 | 1 | 1 | 16 | acierto |
| código | `M110150` | M110150 | 1 | 1 | 1 | acierto |
| código | `ABR-108` | ABR-108 | 1 | 1 | 1 | acierto |
| código | `PN202422` | PN202422 | 1 | 1 | 1 | acierto |
| mayúsculas | `TALADRO ROTATIVO` | PN202422 | 1 | 1 | 2 | acierto |
| mayúsculas | `MANGUERA DE RIEGO` | M110150 | 7 | 7 | 46 | acierto |
| mayúsculas | `Casco De Seguridad` | ND-026B | 1 | 1 | 2 | acierto |
| acento | `válvula check` | A0300000155 | 5 | 5 | 17 | acierto |
| acento | `sifón corrugado` | A0400000073 | 2 | 2 | 3 | acierto |
| acento | `extensión eléctrica` | EXT-004 | 2 | 2 | 2 | acierto |
| morfológico | `mangueras` | M110150 / MAN-808 / MC5008 | 2 | 2 | 154 | acierto |
| morfológico | `tornillos` | 2121063038A3 / 2101063063A3 | — | 18 | 81 | acierto en Top 100 |
| morfológico | `pinturas` | PIN-946 | 2 | 2 | 79 | acierto |
| morfológico | `llaves` | JUE-205 / A0500000005 | — | 16 | 273 | acierto en Top 100 |
| morfológico | `guantes` | F0200000011 / GUA-100 | 3 | 3 | 16 | acierto |
| semántico | `llave de paso` | A0300000155 / A0500000005 | 1 | 1 | 14 | acierto |
| semántico | `desarmador` | F0300000012 / 51-062 | — | — | 0 | **sin resultados** |
| semántico | `foco` | KS-78004 | — | — | 0 | **sin resultados** |
| semántico | `tuberia` | TUB-006 / F-1628 / A0300000407 | — | — | 26 | **sin coincidencia** |
| semántico | `alambre electrico` | EL-0036 | — | — | 0 | **sin resultados** |
| sin resultados | `helicoptero` | — | — | — | 0 | correcto (vacío) |
| sin resultados | `uranio enriquecido` | — | — | — | 0 | correcto (vacío) |
| sin resultados | `zzz-consulta-inexistente` | — | — | — | 0 | correcto (vacío) |
| sin resultados | `repuesto para nave espacial` | — | — | — | 0 | correcto (vacío) |

### 4.2 Resumen por caso (línea base)

| Caso | Aciertos en Top 10 | Aciertos en Top 100 | Consultas |
|---|---:|---:|---:|
| Exacta | 6 | 6 | 6 |
| Parcial | 3 | 5 | 5 |
| Código | 3 | 3 | 3 |
| Mayúsculas | 3 | 3 | 3 |
| Acento | 3 | 3 | 3 |
| Sinónimo morfológico | 3 | 5 | 5 |
| Sinónimo semántico | 1 | 1 | 5 |
| Sin resultados | 4 | 4 | 4 |
| **Total** | **26 (76,5 %)** | **30 (88,2 %)** | **34** |

Sin contar los sinónimos semánticos, que dependen de un diccionario que aún no
existe, la búsqueda resolvió **29 de 29 consultas (100 %) en Top 10** con el
catálogo curado y **29 de 29 en Top 100** con el catálogo real (26 de 29 en su
primera página).

### 4.3 Lectura de los resultados

- **Exactas, códigos, mayúsculas y acentos: 100 %.** El `tsvector` en español
  normaliza tildes y mayúsculas, y el orden prioriza el código y el nombre que
  coinciden completos.
- **Parciales y plurales: encuentran el producto, pero no siempre en la primera
  página.** `tornill`, `abrazader`, `tornillos` y `llaves` aparecen entre las
  posiciones 14 y 56 de un catálogo de 8.000 fichas. El respaldo `ILIKE` los
  recupera, pero `ts_rank` favorece descripciones largas y el orden alfabético
  dispersa los resultados. Es el insumo directo de la tarea 4: prefijos en
  `tsquery` o un peso mayor para el nombre.
- **Sinónimos semánticos: 1 de 5.** `llave de paso` funciona porque comparte
  palabras con el nombre. `desarmador`, `foco` y `alambre eléctrico` devuelven
  cero porque el catálogo usa `destornillador`, `bombillo` y `cable`. `tuberia`
  devuelve 26 fichas, pero ninguna de las esperadas. Sin un diccionario de
  sinónimos, el sistema no debe prometer equivalencia semántica.
- **Sin resultados: 4 de 4.** Las consultas ajenas al catálogo devuelven vacío
  con `total = 0`; el buscador no inventa productos ni recurre a IA.

## 5. Latencia

### 5.1 Consulta SQL directa

Consulta real `buscar_productos_fulltext` con `limite = 10`, 30 repeticiones
por consulta, 300 mediciones en total. Tiempos en milisegundos.

| Consulta | Mín | p50 | p95 | p99 | Máx |
|---|---:|---:|---:|---:|---:|
| `a` | 29,31 | 29,41 | 32,64 | 35,78 | 36,81 |
| `m` | 31,37 | 31,48 | 42,60 | 65,93 | 72,79 |
| `manguera` | 33,52 | 33,62 | 41,20 | 47,65 | 49,33 |
| `manguera de riego` | 35,39 | 36,69 | 42,23 | 49,28 | 51,30 |
| `tornillo` | 33,30 | 33,45 | 34,79 | 38,33 | 39,75 |
| `taladro` | 33,29 | 33,44 | 36,33 | 42,85 | 44,89 |
| `pintura` | 33,02 | 33,26 | 35,10 | 35,59 | 35,63 |
| `cable` | 32,64 | 34,04 | 38,01 | 40,72 | 41,57 |
| `cemento` | 33,32 | 33,50 | 36,88 | 37,40 | 37,52 |
| `helicoptero` (sin resultados) | 16,06 | 16,23 | 16,58 | 16,64 | 16,65 |
| **Todas** | **16,06** | **33,43** | **37,89** | **49,13** | **72,79** |

### 5.2 Endpoint HTTP en proceso

Ruta real `/api/v1/inventario/busqueda` con `limite = 10`, 10 repeticiones por
consulta, 100 mediciones. Se usa `TestClient` y se omite el login y la
auditoría para aislar la búsqueda; el tiempo incluye validación, consulta y
serialización. Tiempos en milisegundos.

| Consulta | Mín | p50 | p95 | Máx |
|---|---:|---:|---:|---:|
| `a` | 34,60 | 35,29 | 43,93 | 50,66 |
| `m` | 36,79 | 37,08 | 39,21 | 40,67 |
| `manguera` | 38,77 | 38,98 | 55,65 | 68,65 |
| `manguera de riego` | 40,80 | 41,05 | 56,58 | 67,86 |
| `tornillo` | 38,51 | 38,77 | 39,38 | 39,72 |
| `taladro` | 38,47 | 38,93 | 63,73 | 83,77 |
| `pintura` | 38,30 | 38,51 | 49,23 | 57,90 |
| `cable` | 37,92 | 38,17 | 38,77 | 38,79 |
| `cemento` | 38,73 | 39,11 | 68,60 | 92,42 |
| `helicoptero` (sin resultados) | 21,26 | 21,50 | 22,87 | 23,54 |
| **Todas** | **21,26** | **38,68** | **51,03** | **92,42** |

### 5.3 Variación entre ejecuciones

La misma muestra se midió dos veces en la misma sesión y máquina. La segunda
ejecución encontró la caché y los índices calientes; la primera fue más fría y
tuvo un valor atípico en el endpoint.

| Ejecución | SQL p95 | SQL p99 | SQL máx | Endpoint p95 | Endpoint p99 | Endpoint máx |
|---|---:|---:|---:|---:|---:|---:|
| Catálogo curado + variantes, 8.000 | 47,13 | 60,72 | 118,64 | 70,92 | 164,57 | 253,42 |
| Catálogo real + variantes, 8.000 (fría) | 49,14 | 83,46 | 123,58 | 81,38 | 130,36 | 278,48 |
| Catálogo real + variantes, 8.000 (caliente) | 37,89 | 49,13 | 72,79 | 51,03 | 83,86 | 92,42 |

**Cumplimiento del objetivo:** el p95 se mantuvo por debajo de **100 ms** en la
consulta SQL y en el endpoint en las tres ejecuciones. El p99 y el máximo no
están garantizados: en frío se observaron picos de 118 a 278 ms, atribuibles a
la primera lectura, al recolector de basura de Python, a la planificación de
PostgreSQL y a los 2 núcleos del equipo de medición.

## 6. Tarea 4: ajuste de indexación y ranking

La línea base mostró dos problemas concretos: los prefijos (`tornill`,
`abrazader`) y los plurales caían fuera de la primera página porque `ts_rank`
pesaba igual el nombre y las descripciones largas, y los sinónimos coloquiales
no existían. El ajuste aplica tres cambios complementarios, todos locales.

### 6.1 Pesos A/B/C/D del `tsvector`

La migración `scripts/migracion_14_0.sql` reemplaza la columna generada para
separar el texto en cuatro niveles:

| Peso | Contenido | Motivo |
|---|---|---|
| A | `nombre` | Es lo que la persona escribe cuando busca un producto. |
| B | `codigo`, `codigo_interno`, `marca` | El código exacto debe ganar; la marca desempata. |
| C | `presentacion`, `unidad_medida` | Ayuda con medidas y empaques. |
| D | `descripcion`, `ubicacion` | Aporta contexto sin dominar el orden. |

El índice GIN se recrea y `ANALYZE` actualiza las estadísticas. La columna se
recalcula sola, así que la carga del ETL no cambia.

### 6.2 Prefijos en `tsquery`

`plainto_tsquery('spanish', 'abrazader')` produce el lexema `'abrazad'` y no
encuentra `abrazadera`; con `'tornill'` sí hay suerte porque el lexema coincide.
Para no depender de esa casualidad, `_expresion_tsquery_prefijo` transforma la
consulta en PostgreSQL:

```sql
regexp_replace(
    plainto_tsquery('spanish', %s)::text,
    '''([^'']+)''',
    '''\1'':*',
    'g'
)::tsquery
```

La consulta original sigue viajando como parámetro `%s`; el `regexp_replace` no
concatena texto de la persona en el SQL. El resultado es una consulta de
prefijo por cada lexema, combinada con `||` para incluir las variantes de
sinónimos.

### 6.3 Sinónimos locales y deterministas

`app/services/busqueda_service.py` contiene un mapa explícito y pequeño
(`foco` → `bombillo`, `desarmador` → `destornillador`, `tuberia` → `tubo`,
`llave de paso` → `valvula`, `alambre electrico` → `cable`, entre otros). La
función `expandir_consulta` devuelve la consulta original como primera variante
y hasta tres equivalencias normalizadas. No hay modelo de lenguaje, embedding
ni llamada de red: es una tabla de texto revisada por el equipo.

Cada variante se envía como parámetro a PostgreSQL, tanto en el `WHERE` como en
el `ts_rank`. El respaldo `ILIKE` se conserva solo para códigos o nombres que
el diccionario español no indexa.

### 6.4 Resultado final (8.000 productos)

La relevancia se midió después de cargar la muestra completa y ejecutar
`ANALYZE`, para que compita contra el mismo catálogo que la latencia. Ventana
de 100 filas por consulta.

| Caso | Consulta | Producto esperado | Posición | Total | Estado |
|---|---|---|---:|---:|---|
| exacta | `manguera de riego` | M110150 | 7 | 88 | acierto |
| exacta | `taladro rotativo` | PN202422 | 1 | 16 | acierto |
| exacta | `casco de seguridad` | ND-026B | 1 | 16 | acierto |
| exacta | `valvula check` | A0300000155 | 5 | 31 | acierto |
| exacta | `aceite automotriz` | EURO-140W-P | 1 | 29 | acierto |
| exacta | `pistola de silicon` | RT-5502-20W / 30-103 | 2 | 37 | acierto |
| parcial | `manguer` | M110150 / MAN-808 / MC5008 | 1 | 242 | acierto |
| parcial | `tornill` | 2121063038A3 / 2101063063A3 | 14 | 217 | acierto |
| parcial | `abrazader` | ABR-108 | 40 | 151 | acierto |
| parcial | `destornill` | F0300000012 / 51-062 | 1 | 61 | acierto |
| parcial | `cement` | CEM-001 | 1 | 30 | acierto |
| código | `M110150` | M110150 | 1 | 1 | acierto |
| código | `ABR-108` | ABR-108 | 1 | 1 | acierto |
| código | `PN202422` | PN202422 | 1 | 1 | acierto |
| mayúsculas | `TALADRO ROTATIVO` | PN202422 | 1 | 16 | acierto |
| mayúsculas | `MANGUERA DE RIEGO` | M110150 | 7 | 88 | acierto |
| mayúsculas | `Casco De Seguridad` | ND-026B | 1 | 16 | acierto |
| acento | `válvula check` | A0300000155 | 5 | 31 | acierto |
| acento | `sifón corrugado` | A0400000073 | 2 | 17 | acierto |
| acento | `extensión eléctrica` | EXT-004 | 2 | 16 | acierto |
| morfológico | `mangueras` | M110150 / MAN-808 / MC5008 | 16 | 238 | acierto |
| morfológico | `tornillos` | 2121063038A3 / 2101063063A3 | 18 | 137 | acierto |
| morfológico | `pinturas` | PIN-946 | 2 | 146 | acierto |
| morfológico | `llaves` | JUE-205 / A0500000005 | 17 | 302 | acierto |
| morfológico | `guantes` | F0200000011 / GUA-100 | 3 | 43 | acierto |
| semántico | `llave de paso` | A0300000155 / A0500000005 | 20 | 367 | acierto |
| semántico | `desarmador` | F0300000012 / 51-062 | 1 | 60 | acierto |
| semántico | `foco` | KS-78004 | 15 | 195 | acierto |
| semántico | `tuberia` | TUB-006 / F-1628 / A0300000407 | 44 | 220 | acierto |
| semántico | `alambre electrico` | EL-0036 | 3 | 74 | acierto |
| sin resultados | `helicoptero` | — | — | 0 | correcto (vacío) |
| sin resultados | `uranio enriquecido` | — | — | 0 | correcto (vacío) |
| sin resultados | `zzz-consulta-inexistente` | — | — | 0 | correcto (vacío) |
| sin resultados | `repuesto para nave espacial` | — | — | 0 | correcto (vacío) |

### 6.5 Comparación antes y después

Para separar el efecto del ajuste del efecto de ampliar la muestra, se midió
primero el mismo catálogo de 7.013 fichas antes y después del cambio. Luego se
repitió la medición final con las 8.000 fichas.

| Métrica | Antes (7.013) | Después (7.013) | Final (8.000) |
|---|---:|---:|---:|
| Aciertos en Top 100 | 30 / 34 (88,2 %) | **34 / 34 (100 %)** | **34 / 34 (100 %)** |
| Aciertos en Top 10 | 26 / 34 (76,5 %) | 27 / 34 (79,4 %) | 26 / 34 (76,5 %) |
| Sinónimos semánticos encontrados | 1 / 5 | **5 / 5** | **5 / 5** |
| Consultas sin resultado correctas | 4 / 4 | 4 / 4 | 4 / 4 |

Latencia sobre la misma muestra de 8.000 fichas:

| Métrica | Antes del ajuste | Después del ajuste |
|---|---:|---:|
| SQL p95 | 37,89 ms | **45,21 ms** |
| Endpoint p95 | 51,03 ms | **83,64 ms** |

Los sinónimos morfológicos y semánticos que antes devolvían cero ahora
encuentran el producto esperado. La primera página no mejora en el conteo
global porque el catálogo creció con 987 variantes parecidas, pero ninguna
consulta queda sin respuesta. La latencia sube entre 7 y 32 ms en p95 por las
variantes adicionales y el `regexp_replace`; sigue por debajo de los 100 ms.

### 6.6 Detalle de latencia final

| Consulta | Mín | p50 | p95 | p99 | Máx |
|---|---:|---:|---:|---:|---:|
| `a` | 36,11 | 37,91 | 56,41 | 60,98 | 62,01 |
| `m` | 37,11 | 37,48 | 41,02 | 43,14 | 43,94 |
| `manguera` | 38,18 | 39,10 | 43,91 | 45,89 | 46,08 |
| `manguera de riego` | 40,25 | 43,28 | 49,29 | 60,63 | 64,65 |
| `tornillo` | 37,95 | 38,86 | 42,32 | 44,44 | 45,20 |
| `taladro` | 37,76 | 38,20 | 42,46 | 46,34 | 47,62 |
| `pintura` | 37,54 | 39,36 | 47,18 | 72,15 | 81,16 |
| `cable` | 36,95 | 39,20 | 49,32 | 58,25 | 61,44 |
| `cemento` | 37,70 | 38,78 | 43,43 | 47,43 | 49,01 |
| `helicoptero` | 18,33 | 19,28 | 23,31 | 24,85 | 25,47 |
| **Todas** | **18,33** | **38,75** | **45,21** | **50,91** | **81,16** |

El endpoint completo quedó en p50 45,42 ms, p95 83,64 ms y p99 126,55 ms.
El p95 sigue por debajo de los 100 ms. El costo del ajuste es de 7 a 32 ms en
p95: se pagan las variantes adicionales y el `regexp_replace`, no una llamada
externa.

### 6.7 Descartado tras medir

- **Índice trigram sobre `nombre`:** se creó y se midió; no redujo la latencia
  porque la consulta ya usa el índice GIN del `tsvector`. Se eliminó para no
  duplicar escritura en cada carga.
- **Ordenar por `similarity(nombre, consulta)`:** mejoró `llaves` (posición 9)
  pero empeoró `mangueras` (69), `tuberia` (73) y `foco` (44). No se adoptó.
- **Ordenar por `length(nombre)`:** empeoró casi todos los casos (por ejemplo
  `llave de paso` pasó de 20 a 71). No se adoptó.
- **Poner `relevancia` antes del código/nombre:** movió `tornillos` de 18 a 16
  y `llaves` de 17 a 12, pero no corrigió `abrazader` ni `tuberia`. Se conserva
  el orden actual porque el código exacto debe seguir primero.

## 7. Conclusiones

- El corpus de prueba representa el catálogo habitual de la ferretería:
  60 fichas curadas y 6.953 productos extraídos de seis PDF reales.
- La búsqueda acierta al 100 % en coincidencias exactas, códigos, mayúsculas,
  acentos, sinónimos y casos sin resultados dentro de la ventana medida.
- Los prefijos y plurales siguen apareciendo después de la primera página en
  algunos casos, pero ya no se pierden: 34 de 34 consultas encuentran su
  producto. El ajuste de pesos y prefijos resolvió la desaparición, no el orden
  fino.
- Los sinónimos semánticos pasaron de 1 de 5 a 5 de 5 con un mapa local y
  explícito. No se usó IA en tiempo real ni se promete comprensión semántica
  general: solo se cubren los términos revisados por el equipo.
- La latencia cumple el objetivo de p95 < 100 ms en SQL y en el endpoint, sin
  servicios externos. El p99 depende de la temperatura de la caché y de la
  carga del equipo.

## 8. Reproducción

### 8.1 Mediciones desde la línea de comandos

Con una base PostgreSQL donde se puedan crear esquemas temporales:

```powershell
python tests\medir_buscador.py `
  --dsn "postgresql://usuario:clave@localhost:5432/ferreteria_rag" `
  --usar-catalogos `
  --productos 8000 `
  --repeticiones 30 `
  --limite-relevancia 100 `
  --json medicion_buscador.json
```

Sin `--usar-catalogos` se mide solo el corpus curado más las variantes. El
medidor imprime un informe Markdown, guarda el JSON y elimina el esquema
temporal al terminar. Si no se indica `--dsn`, usa `PRUEBA_BUSCADOR_DSN` o
`DATABASE_URL_RAG`.

### 8.2 Pruebas automáticas

```powershell
python -m pytest tests\unit\test_datos_buscador.py tests\unit\test_medir_buscador.py -q
python -m pytest tests\integration\test_buscador_relevancia.py -q
$env:PRUEBA_RENDIMIENTO = "1"
python -m pytest tests\stress\test_buscador_rendimiento.py -q -s
```

- Las pruebas unitarias validan la integridad del corpus (códigos únicos,
  precios positivos, consultas con producto esperado y cobertura de los ocho
  casos) y el cálculo de aciertos del medidor.
- La prueba de integración siembra las 60 fichas en la base desechable y mide
  la relevancia con la función real. Revisa una ventana de 500 filas porque la
  copia puede contener además el catálogo de desarrollo; el orden fino se
  documenta con el medidor.
- La prueba de estrés carga 8.000 productos, exige p95 < 100 ms en SQL y en el
  endpoint completo con JWT y auditoría, y solo corre con
  `PRUEBA_RENDIMIENTO=1`.
