# Calibrar lienzo: marca fina, dos clics y línea recta (P-644)

Plan para programar **después** del OK de Gerardo a la muestra (`~/coordinador/lienzo/muestra/calibrar_lienzo.html`, fuera
de git). Lo ya hecho no cambia: `factor_de_calibracion`, la previa que no reescala y Aceptar como un solo paso.

## Hoy (medido en la app, 1280×760, Linux)
- Marca de A y B: 29 px de ancho, disco lleno de 13 px encima del punto, brazos de 5 px con borde. No se ve el píxel.
- Un clic en la imagen no hace nada: hay que arrastrar A y B desde los bordes.
- Sin línea ni medida entre A y B; no se sabe cuál es A. Mayús al arrastrar no endereza.
- La tarjeta muestra 6 campos y hace falta desplazarla («Calibrar» convive con Imagen y Tamaño; va contra UX-5).

## La referencia
`docs/fusion_docs/contenido/fusion-model/calibrate-canvas-image-f91da314e2e.md`: clic derecho en la imagen › Calibrate,
elegir dos puntos, escribir la distancia, Enter. El texto **no** dice cómo es la marca ni si la recta se traba. Su
animación (`recursos/5f4ca1d0159bce4823b2.gif`) muestra cursor en cruz, un aro chico con punto en cada punto marcado y una
cota con la medida editable. No muestra ningún bloqueo horizontal o vertical.

## Qué se programa
1. **Dos clics**: al entrar en Calibrar no hay puntos; un clic pone A, el siguiente B (B sigue al mouse entre los dos).
   Después se arrastran como hoy. Se reemplazan los puntos de partida en los bordes.
2. **Marca** `PuntoCalibrar(Posicion)`, sin tocar `Posicion` (la usan agujero y otros): 4 brazos de 1 px desde 2,5 hasta
   8,5 px del centro (17 px, centro libre de 5 px), color del asa con borde oscuro, letra A/B al costado; radio de agarre igual.
3. **Línea A–B** con borde oscuro y rótulo: «hoy: 66.7 mm» hasta que haya medida escrita; después, la escrita. La medida se
   escribe solo en la tarjeta (UX-4: no hay segundo campo sobre el dibujo).
4. **Línea recta**: casilla «Línea recta (Mayús)»; vale casilla **o** Mayús apretada. El punto que se mueve toma el eje
   (horizontal o vertical **de la imagen**, con su ángulo) en el que más se alejó del otro; guía punteada en ese eje.
5. **Lupa** redonda (128 px, 8 px por píxel de la imagen) junto al puntero mientras se marca o arrastra; salta de lado
   contra los bordes. Se recorta de la imagen guardada, no de la pantalla.
6. **Tarjeta en modo Calibrar**: paso («1. Hacé clic en el primer punto»…), Medida real, Línea recta, «Marcar de nuevo» y
   «Calibrar con dos puntos» (para salir). Se ocultan Imagen, Tamaño y los campos A/B X/Y (siguen como valores ocultos de la tarjeta).

## Archivos (líneas al 2026-12-31)
| Archivo | Cambio |
|---|---|
| `clon/omnicad/ui/comandos/insertar.py` 233-256 (`campos`) | casilla `recta` con `visible_si=_calibrando`; `visible_si` «no calibrando» en los demás; `calibrar` fuera de «Más opciones» mientras calibra |
| id. 257-278 (`_puntos_de_calibracion`, `_al_calibrar`) | ya no preubica A y B: vacía, medida vacía y arranca el primer clic |
| id. 311-324 (`preparar_panel`) | botón «Marcar de nuevo» |
| id. 356-371 (`construir`) | sin A o B: «Marcá los dos puntos.» (Aceptar gris) |
| id. 393-405 (`manipuladores`) | `PuntoCalibrar` para los puestos, línea, guía y rótulo (`etiqueta`) |
| `clon/omnicad/ui/manipuladores.py` 319-333 (`Trazo`) y 2729-2739 (`_filtrar_trazo`) | `al_fijar` opcional para encadenar A → B (hoy `Trazo` solo pide un clic) y que un clic sin mover también valga |
| id. 2740-2800 (`eventFilter`) | guardar Mayús de `e.modifiers()` (no `QApplication.keyboardModifiers`, que los eventos de prueba no mueven) |
| id. junto a `Posicion` (626) | `PuntoCalibrar` |
| `clon/omnicad/ui/lupa.py` (nuevo, ~50 líneas) | widget hijo del visor; punto del plano → píxel con centro, ángulo, ancho × escala y volteos |
| `clon/omnicad/api/herramientas_construccion.py` 427-460 | `calibrate_canvas(..., straight: bool = False)`: endereza `point_b` respecto de `point_a` en los ejes de la imagen; la cuenta va en una función pura de `timeline/ops_insertar.py` (junto a `factor_de_calibracion`, 144) que usan la tarjeta y la herramienta |
| `docs/agentes/herramientas.md` | regenerar (`omnicad tools --markdown`) |

Textos y estilos desde `ui/temas.py`; la tarjeta pasa la lista de control de [protocolo_ux.md](protocolo_ux.md).

## Casos raros
| Caso | Qué pasa |
|---|---|
| A y B en el mismo lugar | «A y B están en el mismo lugar: separalos.» (ya existe); Aceptar gris |
| Medida vacía, 0, negativa, no finita | Aceptar gris con 1 renglón; el lienzo no cambia |
| Medida enorme o mínima | el tope actual `LADO_MIN_LIENZO`…`LADO_MAX_LIENZO` |
| Línea recta con los dos puntos casi iguales | puede quedar de largo 0: mismo aviso |
| Esc | cancela la tarjeta, como en toda la app; no queda nada cambiado |
| Deshacer tras Aceptar | un paso: vuelve el tamaño anterior |
| Lienzo girado o volteado | la recta sigue los ejes de la imagen; la lupa muestra la imagen como se ve |
| Vista inclinada | la marca mira a la cámara; el punto cae en el plano de la imagen |
| Clic fuera de la imagen | vale (el punto está en el plano); la lupa no muestra imagen ahí |
| Orbitar o desplazar entre A y B | A queda fijo; rueda y botón del medio siguen andando |
| Imagen que no se pudo leer | sin lupa; el aviso de hoy (B-2381) |
| Calcomanía | no tiene Calibrar: no cambia |

## Pruebas
- `tests/test_p179_lienzo_calibrar_ui.py`: cambia `test_marcar_calibrar_muestra_solo_a_y_b_en_los_bordes` (ahora sin puntos)
  y se agregan dos clics con eventos al widget, Mayús, casilla, lienzo girado 15°, puntos iguales, medida vacía y Esc.
- `tests/test_b1363_calibrar_arrastrar_a_y_b.py`: poner A y B con clics antes de arrastrar.
- `tests/test_p179_lienzo_calibrar.py`: función pura de enderezar (0° y girado) y `straight` por la API.
- `tests/test_p179_lienzo_navegador.py`: «Calibrar» del menú sigue abriendo en modo Calibrar.
- Marca: centro sin primitivas dentro de 2 px y largo total de 17 px. Lupa: punto conocido → píxel conocido, con giro y volteo.
- Capturas en Windows a 100 % y con letra 150 %, claro y oscuro, sobre una imagen con mucho detalle.

## A decidir por Gerardo
Con el lienzo girado, ¿la recta sigue la **imagen** (recomendado: lo que en el dibujo es horizontal queda horizontal) o la
**pantalla**?
