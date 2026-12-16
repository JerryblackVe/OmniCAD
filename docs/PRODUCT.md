# Product

## Register

product

## Users

Personas que modelan piezas para imprimir en 3D: desde quien empieza en impresión 3D hasta quien modela a diario para una máquina, en sesiones largas frente a la pantalla, una mano en el mouse. Vienen de pensar la pieza (qué forma, qué medida, si va a imprimirse bien) y van a verificarla en la vista 3D sin perderla de vista. Comparten el trabajo, no el nivel: el mismo sistema tiene que servirle al novato y a quien ya domina el modelado paramétrico.

## Product Purpose

OmniCAD es un CAD 3D paramétrico orientado a la impresión 3D: encontrar el comando y correrlo en segundos, ver la previa antes de aceptar y verificar la pieza en el lienzo. El éxito se ve en que abrir un comando y aceptar sin tocar nada da una pieza válida (o el Aceptar queda gris con su motivo en 1 renglón), en que todo se deshace en un paso y en que el usuario puede crear sus propias herramientas con plugins sobre la misma base. La interfaz sirve a esa tarea: si estorba entre la persona y la pieza, está mal, aunque se vea bien.

## Brand Personality

Taller digital denso, preciso y tranquilo. Estructura casi invisible: bordes finos, un solo acento, jerarquía por peso y tono antes que por tamaño. Voz en español claro, sin jerga, sin siglas ni códigos: un texto ocupa 1 renglón y el detalle va en la ayuda «?».

## Anti-references

- Una página de marketing o brochure: acá nadie viene a que lo convenzan, viene a modelar.
- Copia de Fusion 360: se copia su flujo y sus comandos cuando sirven, pero OmniCAD tiene características propias y nunca es una imitación.
- Paneles pegados al borde sin aire, tarjetas con sombra decorativa o efecto cristal, varios colores gritando a la vez.
- Iconos con letra suelta o siglas, textos largos en el dibujo, cadenas de ventanas que repiten campos, más de 5 campos visibles sin «Más opciones».

## Design Principles

1. **La pieza primero.** El lienzo 3D es el centro; todo panel flota como tarjeta con aire y una tarea abre una sola tarjeta.
2. **Encontrar y correr en segundos.** Cinta, atajos editables y botones anclables al servicio de la repetición, sin esconder el comando común.
3. **La previa manda.** Ningún comando que cambia geometría se acepta a ciegas: previa en vivo, o «No disponible», y el error se ve en el dibujo en 1 renglón.
4. **Nada se pierde.** Cada acción es un paso de deshacer; lo irreversible pide confirmación con su consecuencia en 1 renglón.
5. **Un sistema, todos los temas.** Color, radios y espaciados salen solo de `ui/temas.py`; claro, oscuro y sistema, y letra al 150 %, sin que nada se corte.

## Accessibility & Inclusion

Contraste mínimo WCAG AA (≥ 4,5:1 para texto normal, verificado por `test_temas` en cada tema). Todo funciona en tema claro, oscuro y del sistema, con letra al 150 % y nada cortado ni solapado a 1024×700. Íconos grandes que se entienden sin leer, tooltip con nombre y tecla en todo botón con ícono, foco visible en campos y botones, y animaciones menores a 0,2 s que se apagan con «Reducir movimiento».
