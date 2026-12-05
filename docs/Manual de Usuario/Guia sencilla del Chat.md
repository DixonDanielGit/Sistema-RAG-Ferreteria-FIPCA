# Guía sencilla del chat

Esta guía explica cómo hacer preguntas al chat y qué puede hacer hoy. Está
escrita para que cualquier persona pueda seguirla paso a paso.

## ¿Qué es el chat?

Es como hacerle una pregunta a un ayudante que puede revisar el catálogo, las
existencias registradas y algunos datos de ventas. El chat consulta una **copia
DBISAM en modo de solo lectura**: puede leer esos datos, pero no puede
cambiarlos.

> **Importante:** la copia puede no tener los datos más recientes. Mira la
> fuente y el corte que aparecen en la respuesta. Si necesitas confirmar un
> dato para atender a un cliente, compruébalo también en el sistema de ventas.

## Cómo hacer una pregunta

1. Abre **Chatbot**.
2. Escribe una pregunta en la caja de abajo o pulsa **Preguntas sugeridas**.
3. Si elegiste una sugerencia, puedes cambiar el texto antes de enviarlo.
4. Pulsa el botón de enviar. En una computadora también puedes pulsar **Enter**.
   Para escribir otra línea sin enviar, usa **Shift + Enter**.
5. Espera la respuesta. Puede tardar un poco mientras consulta la copia.

Puedes preguntar, por ejemplo:

- cuántos productos hay en el catálogo;
- cuántas unidades aparecen registradas en total;
- cuánto stock tiene un producto, usando su nombre o código;
- cuántas unidades hay de una marca o categoría;
- qué producto tiene más o menos stock;
- cuántas referencias de generadores aparecen en el catálogo;
- qué generadores eléctricos aparecen en los catálogos cargados y descargar
  el listado en Excel;
- cuánto se vendió hoy o durante el mes actual;
- cuántas ventas válidas hubo en esos períodos;
- qué productos se vendieron más o menos;
- cuántas unidades de un producto se vendieron hoy, este mes o este año;
- cuántas unidades se vendieron de varios productos específicos durante un
  período.

El número de **productos o referencias** no es lo mismo que el número de
**unidades**. Si preguntas por generadores, el chat cuenta las referencias
distintas que reconoce como generadores y luego informa aparte las unidades
registradas para ellas.

## Cómo entender las respuestas

- **“Unidades registradas”** significa lo que aparece en la tabla de existencias
  de la copia.
- **“Total neto facturado”** proviene de las operaciones de venta válidas; no
  equivale al dinero cobrado.
- El período de **“este mes”** va desde el primer día del mes hasta hoy.
- El período de **“este año”** va desde el 1 de enero hasta hoy, según la hora
  de Caracas.
- Las ventas se cuentan cuando tienen detalle y están vigentes. Las operaciones
  tipo venta incluidas en la tabla de anulaciones se excluyen.
- Las unidades por producto se calculan con el detalle de venta y la fecha de
  operación registrada en DBISAM.
- El ranking de menos vendidos compara productos con unidades netas positivas;
  no presenta productos sin ventas como si fueran los menos vendidos.
- **“Sin registro”** significa que no se encontró una fila de existencia para
  ese producto. **No quiere decir que haya cero unidades.**
- La respuesta muestra su fuente y el corte de los datos. El chat no confirma
  por sí solo cuándo se actualizó la copia ni si coincide con el inventario de
  hoy.
- Si no entiende la pregunta, prueba con palabras sencillas y menciona el
  nombre, código, marca o categoría del producto.

## Preguntas sugeridas y conversaciones

- **Preguntas sugeridas** agrupa seis ejemplos en **Inventario**, **Ventas** y
  **Por producto**. Abre una categoría y pulsa una pregunta para llenar la caja
  de texto; puedes editarla antes de enviarla. Las consultas de ventas incluyen
  ejemplos de montos netos, cantidad de ventas y productos más o menos vendidos.
  El botón queda fijo en la esquina inferior izquierda para abrir o cerrar la
  lista aunque estés leyendo mensajes antiguos.
- Si subes para leer mensajes anteriores, pulsa la flecha de la esquina inferior
  derecha para volver al mensaje más reciente.
- Cada mensaje muestra su hora en formato de 12 horas (a. m./p. m.). Al cambiar
  de fecha, un separador indica **Hoy**, **Ayer** o el día correspondiente.
- **Nueva conversación** empieza otro tema sin borrar las conversaciones
  anteriores.
- **Historial** permite volver a una conversación guardada. Puedes buscarla por
  su título.

## Copiar y borrar mensajes

Cada mensaje puede tener botones para **copiar** y **eliminar**. Al copiar,
aparece una marca de confirmación durante unos segundos.

También puedes borrar varios mensajes sin borrar toda la conversación:

1. Pulsa **Seleccionar**.
2. Marca las casillas de los mensajes que quieras quitar.
3. Revisa el número seleccionado y pulsa **Eliminar seleccionados**.
4. Confirma la acción. Si cambias de opinión, pulsa **Cancelar**.

La eliminación no se puede deshacer. Si eliminas la pregunta inicial, el título
de la conversación puede cambiar.

- **Vaciar chat** borra todos los mensajes de esa conversación, pero conserva
  su lugar en el historial.
- El botón para eliminar una conversación del historial borra la conversación
  completa. Revisa bien antes de confirmar.

## Respuestas y archivos Excel

El chat responde con un resumen breve. Para las consultas admitidas aparece
**Descargar Excel** en lugar de paneles, gráficos o PDF. Los informes agregados
incluyen una hoja de resumen con indicadores y hojas con detalles y datos
numéricos; las consultas de lista incluyen sus productos o filas. Por ejemplo,
“Dame una lista de todos los productos del inventario” exporta el catálogo
completo con código, producto, marca, categoría y existencia registrada. Si
falta la fila de existencia, el Excel lo indica como **Sin fila**, no como cero.
También puedes pedir “Necesito los generadores eléctricos de los catálogos
cargados y expórtalos a Excel”. El listado se filtra por las descripciones del
catálogo y muestra la existencia actual cuando está registrada; no presume que
una referencia sin fila tenga stock cero.

Puedes preguntar, por ejemplo, “¿Cuánto se vendió ayer?”, “¿Cuántas facturas
hubo la semana pasada?”, “Top 10 productos más vendidos en los últimos 7 días”
o “Lista los productos vendidos del 1 al 15 de mayo”. Se admiten hoy, ayer
(también “día anterior”), anteayer, esta semana, la semana completa anterior,
este mes, el mes anterior, fechas concretas y ventanas de últimos N días que
incluyen hoy. Para consultar el mes anterior, también puedes decir “el pasado
mes”. Las fechas numéricas aceptan día/mes/año con año de dos o cuatro
cifras, por ejemplo, 27/11/26, “27 de noviembre de 26” o 27/11/2026.
También se puede pedir el conteo de ventas de un mes por nombre y año, por
ejemplo, “¿Cuántas ventas hubo el mes de noviembre de 2026?”.
Para años de dos cifras, 00–69
corresponde a 2000–2069 y 70–99 a 1970–1999. Los días y semanas se interpretan
con la hora de Caracas. Si una consulta de ventas no indica período, se usa
este mes hasta hoy y el chat lo señala.

También puedes preguntar por “los últimos N meses”, por ejemplo, “¿Cuánto se
vendió los últimos 3 meses?”. Es una ventana móvil que termina hoy y comienza
en el mismo día del mes de hace N meses, ajustado al último día de ese mes si
no contiene ese día. Se admiten de 1 a 120 meses.

También puedes combinar fecha y existencia actual, por ejemplo: “Lista los
productos vendidos el 27/11/26 cuya existencia sea cercana a cero”. “Cercana
a cero” corresponde a existencias actuales de -15 a 15 unidades, inclusive;
incluye negativos próximos a cero, pero no valores menores que -15. No
reconstruye el stock que había en la fecha de venta.

También puedes consultar las ventas de una familia o descripción, por ejemplo:
“Necesito las ventas de tubos laminados del día 25/11/26” o “¿Cuántos tubos
laminados se vendieron el 25/11/26?”. El chat busca las referencias cuyo nombre
o categoría coincida con los términos indicados, muestra hasta cinco referencias
con sus unidades netas y permite descargar el detalle completo en Excel. Las
fechas numéricas aceptan año de dos o cuatro cifras. Si no hay coincidencias en
el catálogo, el chat lo indica en vez de mostrar las ventas generales del día.

También puedes preguntar “¿Cuántas unidades se vendieron del código A-1 este
año?” o “¿Cuántas unidades se vendieron de A-1 y B-2 este año?”. Para varios
productos, el resumen muestra las unidades netas en conjunto y el Excel ofrece
el detalle por producto, incluso cuando alguno no tuvo ventas en el período.

El chat puede listar productos por categoría y marca, existencias entre un
rango y productos con existencia cercana a cero. Este último filtro usa de -15
a 15 unidades, inclusive; solo incluye productos con existencia registrada.
Para “agotados” solo cuenta una existencia registrada en cero. Si falta el
registro, no se interpreta como existencia cero. La expresión genérica “stock
bajo” no usa un mínimo supuesto. También puedes pedir un ranking, por ejemplo,
“Lista los 10 productos con menos stock”; se excluyen productos sin existencia
registrada. Si pides más de cinco productos, el chat muestra un resumen y
ofrece el Excel con la lista completa.

Al final de cada respuesta, **Datos consultados** indica en lenguaje sencillo
si la respuesta se basa en el catálogo, las existencias actuales o las ventas
del período consultado.

En ventas, los archivos respetan el período consultado y excluyen operaciones
inválidas o anuladas. El total neto facturado no equivale al dinero cobrado.
Los rankings respetan el N solicitado hasta 100. Las gráficas siguen disponibles
en el Dashboard y en el módulo independiente de estadísticas de ventas.

## Lo que el chat todavía no puede hacer

- No registra ni modifica ventas; solo consulta los datos de la copia DBISAM.
- No recomienda cantidades mínimas para reponer productos; “stock bajo” sin un
  rango explícito sigue sin tener un umbral definido.
- No cambia precios, existencias, productos ni datos del sistema de ventas.
- No consulta dinero cobrado ni existencias históricas; el inventario exportado
  es el estado actual de la copia.
- No admite rankings de más de 100 productos ni períodos que no pueda
  interpretar; en esos casos explica el límite o pide fechas concretas.
- Puede no reconocer una pregunta escrita de otra manera. Prueba con una frase
  más corta o con una pregunta sugerida.
- Si la copia DBISAM o el servicio no están disponibles, no podrá responder.
  Avisa al administrador; no repitas la misma pregunta muchas veces.

## Si algo no funciona

1. Revisa si aparece un aviso de que la fuente no está disponible.
2. Comprueba que la pregunta mencione claramente el producto o el dato que
   necesitas.
3. Si el chat sigue sin responder, toma nota del mensaje de error y avisa al
   administrador.
4. No uses una respuesta del chat como confirmación de una venta o de un stock
   actual si no has comprobado la fecha de la copia.
