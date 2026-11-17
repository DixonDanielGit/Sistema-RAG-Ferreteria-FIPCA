# Semana 5 — Revisión de seguridad del buscador y del ETL

| Campo | Detalle |
|---|---|
| **Proyecto** | Sistema Web de Gestión de Inventario con Inteligencia Artificial |
| **Empresa** | FERRE-INVERSIONES PEREZ C.A. |
| **Etapa** | Validación del piloto y calidad del Buscador Comercial |
| **Alcance** | Tarea 7: seguridad del flujo de búsqueda y del ETL, configuración y registros |
| **Estado** | Revisado, con dos correcciones aplicadas |

## 1. Qué se revisó

1. **Buscador Comercial:** que la consulta del usuario no se concatene en SQL,
   que el orden solo acepte columnas permitidas y que los comodines de `ILIKE`
   se escapen.
2. **ETL:** que el nombre del archivo no permita escribir fuera de `uploads/`,
   que los errores no devuelvan el contenido y que los registros no incluyan
   datos del catálogo.
3. **Configuración:** que no haya claves de IA, que `.env` esté ignorado y que
   `.env.example` solo tenga marcadores.
4. **Registros:** que un `repr` accidental de la configuración no imprima
   contraseñas ni la clave JWT.

## 2. Buscador Comercial

### 2.1 Consultas parametrizadas

`buscar_productos_fulltext` envía el texto como parámetro `%s` al `tsquery`,
al `ts_rank` y a cada `ILIKE`. La prueba usa una carga de inyección:

```text
'; DROP TABLE productos; --
```

y confirma que:

- la carga **no** aparece en el texto SQL;
- la carga sí aparece en la tupla de parámetros;
- el número de `%s` coincide con el número de parámetros.

La transformación de prefijos ocurre dentro de PostgreSQL con
`regexp_replace(plainto_tsquery(...))`; el texto de la persona nunca se
concatena.

### 2.2 Orden y comodines

- `_orden_sql_busqueda` solo acepta las columnas de
  `_COLUMNAS_ORDEN_BUSCADOR` (`codigo`, `nombre`, `proveedor`, `precio`,
  `stock`) y las direcciones `asc`/`desc`. Ante otra cosa lanza `ValueError`.
- `_escapar_ilike` convierte `%`, `_` y `\` en literales antes de armar el
  patrón. Un usuario no puede usar `%` para recorrer todo el catálogo ni `_`
  para adivinar caracteres.
- La ruta limita la consulta a `LONGITUD_MAXIMA_BUSQUEDA`, la página a enteros
  positivos y el límite a `LIMITE_MAXIMO_BUSQUEDA`.

## 3. ETL local

### 3.1 Nombres y rutas

`_nombre_seguro` toma solo el último segmento de la ruta y elimina caracteres
no imprimibles. Un nombre como `../../secreto.txt` se guarda y se reporta como
`secreto.txt`; el contenido se lee de los bytes recibidos, no de una ruta del
servidor. La prueba lo verifica con `extraer_catalogo_en_memoria`.

### 3.2 Mensajes y registros

- Los errores de precio son genéricos (`Precio invalido`), no repiten el valor
  recibido. La prueba confirma que un token dentro de una fila no aparece en el
  `detalle`.
- `previsualizar_archivo` registra nombre, tamaño, tiempos y cantidad de
  productos; no registra el contenido. La prueba coloca un token en la
  descripción y comprueba que no aparece en el log.
- Los logs de la ingesta tampoco incluyen metadatos del proveedor ni el
  contenido de las filas.

### 3.3 Límites y aislamiento

Los límites de tamaño, filas, líneas, páginas y compresión se revisaron en la
tarea 6 (`docs/pruebas_fallos_etl_semana_5.md`). Cada archivo del lote devuelve
su propio resultado; un rechazo no detiene los demás.

## 4. Configuración

### 4.1 `.env` y `.env.example`

- `.env` está en `.gitignore`; las credenciales reales no se versionan.
- `.env.example` documenta las variables con marcadores como
  `cambia_esta_clave`.
- Una prueba recorre las variables que terminan en `PASSWORD`, `SECRET`,
  `TOKEN` o `API_KEY` y exige que estén vacías o empiecen por `cambia_`.
- La misma prueba detecta variables duplicadas.

### 4.2 Corrección aplicada en `.env.example`

La revisión encontró un bloque duplicado y un valor con apariencia de clave
JWT real en `JWT_SECRET`. Se reemplazó por `cambia_esta_clave_de_firma` y se
eliminó la duplicación. No se reproduce el valor en este documento.

### 4.3 `repr` de la configuración

`Settings` es un `dataclass`; por defecto su `repr` incluía las cadenas de
conexión, la clave JWT y la contraseña SMTP. Se marcaron esos campos con
`repr=False`:

- `database_url_rag`
- `database_url_usuarios`
- `admin_database_url`
- `jwt_secret`
- `smtp_usuario`
- `smtp_password`

La prueba crea una configuración con valores centinela y confirma que ninguno
aparece en `repr(config)`.

### 4.4 Sin claves de IA

`requirements.txt` no declara SDK de IA, `app/` no importa ninguno y
`.env.example` no tiene variables de proveedores. La verificación completa está
en `docs/verificacion_sin_ia_semana_5.md`.

## 5. Evidencia

```powershell
python -m pytest tests\security\test_seguridad_busqueda_etl.py -q
```

Resultado:

```text
.........                                                                [100%]
9 passed, 1 warning in 1.92s
```

| Prueba | Qué comprueba | Resultado |
|---|---|---|
| `test_la_consulta_del_usuario_viaja_como_parametro` | SQL parametrizado en la búsqueda | Aprobada |
| `test_los_comodines_de_ilike_se_escapan` | `%`, `_` y `\` literales | Aprobada |
| `test_el_orden_solo_acepta_columnas_de_la_lista_blanca` | Sin inyección por `ORDER BY` | Aprobada |
| `test_el_etl_quita_la_ruta_del_nombre_para_no_escribir_fuera` | Saneamiento de nombres | Aprobada |
| `test_el_etl_no_echa_el_contenido_en_el_detalle_de_error` | Mensajes sin datos de la fila | Aprobada |
| `test_el_etl_no_registra_el_contenido_del_catalogo` | Logs sin contenido | Aprobada |
| `test_la_configuracion_no_imprime_credenciales` | `repr` redactado | Aprobada |
| `test_env_example_solo_contiene_marcadores_y_no_duplica_claves` | Plantilla sin secretos | Aprobada |
| `test_el_archivo_env_esta_ignorado_por_git` | `.env` fuera de Git | Aprobada |

## 6. Riesgos residuales

- El ETL acepta archivos de proveedores y los procesa con librerías locales.
  Los límites reducen el impacto de archivos maliciosos, pero no sustituyen un
  antivirus ni un sandbox del sistema operativo.
- El PDF no usa OCR: un PDF escaneado se rechaza con un mensaje claro. Es una
  decisión de diseño, no una vulnerabilidad.
- La bitácora guarda el texto de la búsqueda para auditoría. Es un dato del
  negocio, no una credencial; si se considera sensible, se puede truncar o
  anonimizar en una migración futura.
- `init.sql` conserva columnas e índices vectoriales de la Semana 4. No se leen
  ni se escriben, pero mantienen la dependencia `pgvector` en la creación de la
  base. Una limpieza futura puede eliminarlos.

## 7. Conclusión

El flujo de búsqueda usa SQL parametrizado y listas blancas; el ETL sanea
nombres, limita recursos y no expone el contenido en errores ni logs; la
configuración no imprime credenciales y la plantilla ya no contiene secretos.
Las dos correcciones de esta tarea (plantilla `.env.example` y `repr` de
`Settings`) reducen el riesgo de filtrar credenciales por descuido.
