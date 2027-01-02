# Acomodar para imprimir (Organizador 3D)

Plugin de OmniCAD. Acomoda tus piezas en la placa de tu impresora 3D, usa más placas si no entran y puede
guardar un archivo 3MF para OrcaSlicer con las placas ya armadas.

## Cómo se usa

1. UTILIDADES › COMPLEMENTOS › **Acomodar para imprimir**.
2. Elegí **Mi impresora** (o «Otra» y escribí las medidas en «Más opciones»).
3. Abrí **Más opciones** y mirá **Resultado**: cuántas piezas y cuántas placas salen. La vista dibuja cada placa en línea cortada.
4. **Aceptar**. Un solo Ctrl+Z lo deshace todo.

- **Acomodar mis piezas**: todas, o solo las que toques en «Piezas». «Copias de cada una» repite; «Piezas
  que van más veces» repite solo las que toques.
- **Llenar la placa con una pieza**: tocá la pieza en el dibujo y entran todas las copias que caben.
- **Guardar para imprimir**: opcional. Escribe un .3mf con una placa por hoja para OrcaSlicer 2.5 o posterior. Abrilo
  como proyecto: conserva tu impresora, tu proceso y tus filamentos. Tené elegida en el laminador la misma impresora
  que acá: si la cama mide distinto, las piezas caen corridas.
- **Girar para que entren**, **Entre piezas** y **Desde el borde** (en «Más opciones») ajustan el espacio.

Corre una segunda vez sin duplicar: el plugin anota en el archivo qué copias hizo y las rehace, también si cambiaste una
medida del original. Una copia que moviste o a la que le hiciste algo encima queda como está, cuenta como una de las
pedidas y te avisa (no va en el 3MF). Una pieza que copiaste o renombraste vos, aunque se llame «X · copia 2», no se toca.

## Límites

- Hasta 150 piezas por vez. Placas de 10 a 2000 mm.
- Solo sólidos y mallas. Las piezas apoyan en la placa tal como están (no cambia la cara de apoyo).
- Una pieza que no entra en la placa se avisa por su nombre; no se achica.
- En archivos hechos con la versión 0.5.0 o anterior no hay nota de las copias: no se reconocen (nunca se borra nada
  que puedas haber hecho vos). Sacá las copias viejas a mano antes de volver a acomodar.

## Permisos

- **Cambia tu diseño:** crea y mueve las copias de tus piezas.
- **Abre o guarda archivos:** solo si escribís una ruta en «Archivo» para el 3MF de OrcaSlicer.
- **Datos en el archivo:** anota qué copias hizo, con su caja y volumen, para no borrar nunca una pieza tuya.
- **Eventos («Se entera de lo que hacés»):** lo usa únicamente para releer esa nota al abrir un archivo, al abrir la tarjeta y con Deshacer o Rehacer, así «Resultado» cuenta lo mismo que al aceptar. No guarda ni envía nada de lo que hacés.

## Licencia

GPL-3.0-or-later (archivo LICENSE). Código propio; usa las bibliotecas numpy y scipy.
