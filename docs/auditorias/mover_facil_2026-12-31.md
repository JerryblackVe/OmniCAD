# Auditoría de «Mover fácil» con el video de Gerardo (2026-12-31)

Código auditado: `item/MOVER-FACIL`, commit 740f0d1e7 (`clon/omnicad/ui/mover_facil.py`, abajo «ui»). No se cambió
código. Datos, guiones y capturas fuera de git: `~/coordinador/mover_facil/` (`u1_mf.py`, `u1*.log`, `capturas/`,
`windows/`, `propuestas/`). Del video solo se describe la ventana de OmniCAD.

## Resumen

En 166 segundos Gerardo abrió la herramienta 7 veces y la cerró 7 veces **sin dejar ningún paso** (la barra de
abajo dice «2 paso(s)» de punta a punta). Arrastrar la pieza anda bien; lo que traba es **girar**: el punto de giro
casi no se deja mover, la pieza queda flotando después de inclinarla, los puntos de colores desaparecen o caen
encima de la pieza según la vista, y los números no dicen lo que se hizo. Todo eso se repitió acá, en Linux y en
Windows con mouse de verdad. No hubo caídas, errores ni piezas rotas. Son 5 fallas (B-2597 a B-2601) y 1 propuesta
con imagen (P-735).

¿La maneja un chico de 10 años? **Mover, subir, apoyar y copiar: sí. Girar: todavía no.**

## 1. Lo que se ve en el video

Se miraron los 83 cuadros, en orden (uno cada 2 s).

| Segundo | Qué quiso hacer | Qué pasó |
|---|---|---|
| 4–10 | Arrastrar la pieza | Bien: «Corrido 29 mm», «Alineada con: borde de Cuerpo2» |
| 12–22 | Inclinarla mirando de costado, y volver | Va a -90° y vuelve a 0°, pero «Altura sobre la cama» queda en 2,071 mm: la pieza quedó en el aire. «Giro» siguió en 0 todo el tiempo. Cancela |
| 26–28 | Girar con el punto azul, de costado | El aro azul se ve como una raya; quedó en «Giro 0°» |
| 30–54 | Mover, inclinar, girar, subir | Sale, con «La subí para que no atraviese la cama». Vuelve a cerrar sin paso nuevo |
| 56–92 | Probar con otras vistas | Casi desde arriba queda solo el punto azul; de frente falta el rojo y el azul cae sobre la pieza. Cierra 3 veces más |
| 94–138 | **Llevar el punto de giro a otro lugar** | Unos 40 s: «Gira desde el centro» (102 y 120 s) y «Va en una esquina, un borde o un centro de tu pieza: volvió» (104–110, 116, 124–134 s). Acerca el zoom, abre «Más opciones» buscando ayuda. Recién a los 138 s queda en un borde |
| 140 | Ladear | La barra dice «Ladear 43.1°» y «Giro» salta solo de 15 a 20,8 |
| 144–164 | Otro intento de frente | Vuelve a quedar en el aire (2,071 mm). Cierra por 7.ª vez |

⚠ Sin comprobar: con un cuadro cada 2 s no se ve si las veces que el cursor llegó a «Aceptar» (10, 52 y 106 s) hizo
clic, canceló o apretó una tecla. Acá Aceptar anduvo siempre (Linux y Windows). Un dato que puede explicarlo:
**Ctrl+Z con la herramienta abierta la cierra y descarta todo** (comprobado; es la regla general de las tarjetas).

## 2. Fallas, de la que más molesta a la que menos

| ID | Qué pasa | Dónde se vio | Causa en el código |
|---|---|---|---|
| B-2597 | **El punto de giro casi no se deja mover.** Solo queda si se suelta a 12 px o menos de una esquina, del medio de un borde o del centro de una cara. En cualquier otro lugar de la pieza: «…volvió». El cartel dice «un borde», pero del borde vale solo el medio. Doble clic lo devuelve al centro. La cruz mide 9 px y no se ve dónde se puede soltar | Video 94–138 s; Linux (a 12 px lo toma, a 16 px no; punto cualquiera de una cara, otra pieza o la cama: «volvió»); Windows `02_pivote_volvio.png`, `04_doble.png` | ui:29 (`IMAN_PUNTO_PX = 12`), ui:1173–1182 (solo puntos), ui:1205–1209 (al soltar afuera, vuelve), ui:1254–1260 (doble clic), ui:1097 |
| B-2598 | **La pieza queda en el aire.** Al inclinar o ladear la app la sube para que no atraviese la cama, y al volver a 0° no la baja: queda a 2,07–4 mm, sin aviso. Si se acepta así, se imprime en el aire | Video 12–20 y 154–158 s; Linux (vista de atrás: 2,333 mm con Ladear 0°); Windows `06_vuelta.png` (3,995 mm) | ui:362–365: `girar()` suma la subida y nunca la resta |
| B-2599 | **Los puntos de girar desaparecen o caen sobre la pieza.** De frente no está el rojo; de costado no está el verde; desde arriba queda solo el azul, y nada lo avisa. El aro azul de frente es una raya. Los puntos caen encima de la pieza y cerca de la cruz, y ganan el clic | Video 26, 60, 76, 86, 152 s; Linux `vista_frente.png` (frente: 2 puntos; arriba: 1); Windows `01_elegida.png`, `08_frontal.png` | ui:933–934 (el aro de canto no se dibuja), ui:941–943 (el lugar del punto no esquiva la pieza), ui:1088–1090 (los puntos van antes que la cruz) |
| B-2600 | **Los números no dicen lo que se hizo.** Al inclinar, los 4 campos a la vista no cambian; el dato queda plegado en «Más opciones •». Con dos giros la barra muestra «Ladear 43.1°» después de girar de a 15°, y «Giro» cambia solo. Salen negativos («Corrido hacia atrás -29 mm») | Video 12–20 y 140 s; Windows `05_inclinar.png` | ui:790–792 (muestra un ángulo guardado, no lo girado), `clon/omnicad/ui/comandos/mover_facil.py:42` (inclinaciones plegadas) |
| B-2601 | **La flecha de altura no sigue a la vista ladeada.** Con la cámara rodada se dibuja hacia arriba de la pantalla y la pieza va para otro lado | Video 78 s. ⚠ Sin repetir acá: leído en el código | ui:912–913 y ui:1192 |

Ya anotado, no se repite: Ctrl+Z cierra la tarjeta (regla general, B-429).

## 3. Propuesta (P-735), con imagen

`~/coordinador/mover_facil/propuestas/p1_punto_de_giro.png`. De lo que más ayuda a lo que menos:

1. **Punto de giro con puntitos.** Al agarrar la cruz aparecen puntitos blancos en todos los lugares donde puede ir;
   la cruz sigue al mouse y al soltar va al puntito más cercano. Nunca «volvió». Cruz más grande (16 px).
2. **Que no quede en el aire.** Si la pieza estaba apoyada, sigue apoyada durante todo el giro (sube y baja sola).
3. **Giros siempre a la vista.** Tres botones fijos al costado con nombre y color (Girar, Inclinar, Ladear) que no
   dependen de la vista ni caen sobre la pieza.
4. **«Como estaba».** Un botón que deja la pieza como al abrir sin cerrar la herramienta, y Ctrl+Z que deshaga el
   último gesto en vez de cerrar todo. Hoy la única salida es cancelar y empezar de nuevo (7 veces en el video).
5. **Números en palabras.** La barra muestra lo que se giró («Ladear 45°»); si hay inclinación se muestra sola, sin
   plegar; sin negativos («Corrido hacia adelante 29 mm»).

Qué sobra: nada grave. «Dar vuelta» está casi siempre en gris (dice por qué solo al pasar el mouse); podría aparecer
recién después de «Juntar». Qué falta: lo de arriba.

## 4. Usándola (después del video)

- **Ventana en Linux** (eventos al visor, pieza de 20 × 20 × 15 entre otras 3): elegir con clic, arrastrar, flecha,
  los tres giros, punto de giro en 9 destinos, 6 vistas, Aceptar, Esc, deshacer, guardar y reabrir (igual al
  milímetro), editar desde el historial («EDITAR MOVER FÁCIL» con los valores guardados). Sin excepciones en Qt.
- **Mouse real en Windows** (VM de prueba, 0.5.5 con 740f0d1e7, 10 capturas): todo lo del video se repite; Aceptar
  deja el paso (de 4 a 5), «Apoyar» baja la pieza que quedó en el aire, y al arrastrar frena contra la otra pieza.
- **Valores raros**: ya cubiertos por las pruebas de la rama (vacío, texto, 1e9, negativo, coma, unidades); no se
  repitieron.
- **Esfuerzo**: 30 movidas seguidas de la misma pieza (30 pasos, pieza válida, deshacer todo en 1,2 s); 400
  movimientos de ida y vuelta; soltar fuera de la ventana (la pieza queda a 389 mm, sin aviso, y Esc la devuelve).
  En la lámpara real (7 cuerpos, base de 84 caras): 28 pasos de 30 intentos (⚠ 2 sin paso, sin comprobar por qué),
  nada roto.

### Tiempos

Ventana en Linux, máquina libre (carga 1,2 a 3,4), mediana de 90 movimientos; la caja se midió 2 veces.

| Qué | Caja entre 3 piezas | Lámpara real (base de 84 caras) |
|---|---|---|
| Elegir la pieza con un clic | 177 y 253 ms | 325 ms ⚠ |
| Arrastrar, por movimiento (peor) | 33 ms (75 y 123) | 56 ms (68) |
| Flecha de altura, por movimiento (peor) | 31 ms (39) | 52 ms (63) |
| Girar, por movimiento (peor) | menos de 1 ms (32) | menos de 1 ms (53) |
| Aceptar | 77 ms | 28,9 s la primera vez ⚠; después 0,2 s |
| Deshacer | 22 a 26 ms | 192 ms |

⚠ Elegir la pieza queda al borde del tope: a medir en la PC. Los 28,9 s no son de Mover fácil: es el archivo viejo
de la lámpara, que se recalcula entero con el primer cambio (lo mismo pasa con cualquier herramienta).

Tope de la app: 250 ms sin responder (`UMBRALES["bloqueo_ui_ms"]`).

## 5. Lo que no se pudo

- ⚠ Ventana chica y letra al 150 %: no se probaron (ya vistas en las pasadas `windows2` a `windows4`).
- ⚠ «Juntar», «Copiar» y «Unir» no se volvieron a auditar: el video no los usa y ya tienen pruebas.
- ⚠ Tiempos en la PC de Gerardo: no medidos.
