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
- cuánto se vendió hoy o durante el mes actual;
- cuántas ventas válidas hubo en esos períodos;
- qué productos se vendieron más o menos;
- cuántas unidades de un producto se vendieron hoy o durante el mes actual.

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

## Estadísticas

Después de algunas respuestas de inventario o ventas puede aparecer **Generar
estadísticas**. Si está disponible, púlsalo para ver indicadores y un gráfico.
En ventas, el informe utiliza el período consultado, excluye operaciones
anuladas y distingue las unidades vendidas del total neto facturado; este no
equivale al dinero cobrado. En los gráficos, puedes pulsar los nombres de la
leyenda para mostrar u ocultar sus datos. También puedes usar **Descargar PDF**
para guardar el informe.

No todas las preguntas tienen estadísticas. Si el resultado contiene muchos
productos, el chat puede ofrecer el PDF en lugar de mostrar todo el detalle en
pantalla.

## Lo que el chat todavía no puede hacer

- No registra ventas ni confirma cuánto se vendió hoy o este mes.
- No recomienda cantidades mínimas para reponer productos.
- No confirma qué productos están agotados. Una fila faltante no demuestra que
  el stock sea cero.
- No cambia precios, existencias, productos ni datos del sistema de ventas.
- No siempre puede mostrar una lista completa de todo el catálogo; si la lista
  es muy larga, pide consultar un producto concreto.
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
