# Auditoría de la barra de vista (31/12/2026)

La pidió Gerardo: «revisar todo su funcionamiento y qué quitar, simplificarla y solo dejar lo verdaderamente útil, que hasta un niño de 10 años pueda usarla, mejorar los iconos». Solo auditoría y propuesta: no se cambió código. Base: `658ab9c44` (`item/V052`).

**Resultado:** la barra anda, pero tiene 8 botones sin nombre y 61 opciones, 8 de ellas en gris. La propuesta la deja en 7 botones con nombre y 31 opciones, sin perder nada. Además salieron 4 fallas chicas. Muestra para aprobar: [barra_vista_2026-12-31_muestra.html](barra_vista_2026-12-31_muestra.html).

## Cómo se probó

Ventana real en Linux (xvfb, 1600 × 950 y 1024 × 700), con clics, arrastres, rueda y teclas simulados sobre el visor (`scripts/prueba_ui/arnes.py`). Cada opción de menú se disparó y se midió cuántos píxeles de la vista cambian. Salidas y capturas, fuera de git: `evidencias/aud_barra_2026-12-31/` (`b1.txt`, `b2.txt`, `b3.txt`, `capturas/`).

### Lo que no se probó ⚠
- Mouse real en Windows (la VM 2223 quedó apagada tras Render; su teclado no respondía).
- Letra al 150 % y esquemas de mouse distintos del de fábrica.
- «Forzar objetos a rejilla» y «Desplazamiento incremental» dibujando o arrastrando un asa: solo se comprobó que guardan el valor.
- «Rejilla de esbozo» dentro de un boceto dio 0 píxeles de cambio en la medición: sin comprobar a ojo (la paleta del boceto tiene su propia casilla).

## Qué hace cada botón hoy

| Botón | Qué hace | ¿Anda? | Ya está en otro lado |
|---|---|---|---|
| Órbita ▾ | Arrastrar con el izquierdo gira. Menú: libre o restringida | Sí. Sale con Esc o con otro clic | Mayús + botón del medio; arrastrar el cubo de vistas; clic derecho › Órbita; el tipo, en Preferencias |
| Mirar a | Clic en una cara plana: la pone de frente. En un boceto mira su plano | Sí. Sin pista al activarlo; un clic en el vacío no avisa | Clic en una cara del cubo; «Mirar a» de la paleta del boceto; clic derecho (roto: B-2531) |
| Encuadre | Arrastrar con el izquierdo desplaza | Sí | Botón del medio; clic derecho › Encuadre |
| Zoom | Arrastrar con el izquierdo acerca o aleja | Sí | Rueda; clic derecho › Zoom |
| Ventana de zoom ▾ | Dibujar un rectángulo y acercarlo. Menú: Ajustar (F6) | Sí. Queda activo después de usarlo | Ajustar: F6, doble clic del medio, menú del cubo, clic derecho |
| Configuración de visualización ▾ | 49 opciones en 6 submenús | Ver abajo | Preferencias (calidad, suavizado, cámara) |
| Rejilla y forzados ▾ | 6 opciones | Sí | Paleta del boceto (rejilla, forzar) |
| Ventanas gráficas ▾ | Vista única / Vistas múltiples (Mayús+1) | Sí. Mayús+1 no vuelve a una vista | — |

Medido: los botones miden 29 px con un dibujo de 20 px; ninguno muestra su nombre ni tiene tecla (`atajo=''` en los 8). Con el esquema de fábrica, arrastrar con el izquierdo no gira: para una persona sin botón del medio, el botón Órbita es la única forma de girar además del cubo.

## Tabla: dejar, juntar o sacar

| Botón u opción | Decisión | Motivo |
|---|---|---|
| Órbita | **Dejar**, como «Girar» | Es lo primero que se busca |
| Órbita libre / restringida | **Sacar** de la barra | Ya está en Preferencias › «Tipo de órbita por defecto» |
| Mirar a | **Sacar** de la barra, a «Más» | El cubo y la paleta del boceto ya lo hacen; se usa poco |
| Encuadre | **Dejar**, como «Mover» | Palabra simple |
| Zoom | **Dejar** | Para quien no tiene rueda |
| Ventana de zoom | **Sacar** de la barra, a «Más» como «Acercar una zona» | Se usa poco |
| Ajustar (F6) | **Dejar**, con botón propio «Ver todo» | Hoy está escondido en un menú y es lo que salva cuando la pieza se pierde |
| Estilo visual (6) | **Juntar** en 3 con dibujo: Sólida, Con bordes, Transparente | Los otros 3 quedan en «Más estilos» y con Ctrl+4 a 9 |
| Entorno (14) | **Juntar** en 5 luces: Normal, Suave, Cálida, Fría, Brillos | 5 de los 14 se ven iguales (B-2533); nombres como «Rubicon River» no dicen nada |
| Valor predefinido de gráficos (4) | **Sacar** | Ya está en Preferencias |
| Efectos › Plano del suelo y Sombra en el suelo | **Juntar** en «Suelo con sombra» | La sombra sin suelo no tiene sentido |
| Efectos › Reflejo en el suelo | **Dejar** | Anda |
| Efectos › Anti-aliasing | **Sacar** | Ya está en Preferencias; palabra técnica |
| Efectos › Sombra de objeto, Oclusión ambiental | **Sacar** | En gris: no existen |
| Visibilidad del objeto (7 que andan) | **Dejar** en «Más › Mostrar u ocultar» | Se usa poco; el navegador ya tiene los ojos |
| Visibilidad del objeto (6 en gris) | **Sacar** | No existen |
| Cámara (3) | **Juntar** en 2: Con profundidad, Plana | La tercera queda en Preferencias y en el menú del cubo |
| Desfase de plano de suelo | **Sacar** | Poner el suelo debajo de la pieza puede ser automático cuando hay suelo |
| Inspección limpia | **Dejar** en «Más», como «Ver solo la pieza» | Útil para mostrar |
| Pantalla completa | **Dejar** en «Más» | Conserva Ctrl+Mayús+F |
| Rejilla de esbozo | **Dejar**, como «Mostrar la rejilla» | — |
| Forzar objetos a rejilla | **Dejar**, como «Imán» | — |
| Bloqueo de rejilla + Parámetros de rejilla | **Juntar** en «Tamaño de los cuadros: automático o fijo» | Son la misma decisión en dos lugares |
| Desplazamiento incremental + Definir incrementos | **Juntar** en una fila con su valor | Ídem |
| Vista única / Vistas múltiples | **Juntar** en «Cuatro vistas» (interruptor) en «Más» | Un menú de dos es un interruptor |

Todo lo que sale de la barra sigue alcanzable: en «Más», en Preferencias, en el clic derecho o con su tecla (F6, Ctrl+4 a 9, Mayús+1, Ctrl+Mayús+F). Las herramientas para agentes no cambian (`set_view`, `set_visual_style`, `set_grid`, `set_object_visibility`).

## Propuesta visual

`barra_vista_2026-12-31_muestra.html` (antes y después, con los 7 íconos nuevos y los 3 menús). Imagen de la misma muestra: `evidencias/aud_barra_2026-12-31/muestra_barra_vista.png`.

- 7 botones: Girar, Mover, Zoom, Ver todo, Aspecto, Rejilla, Más. Nombre debajo de cada uno y dibujo de 28 px.
- Pista al activar un modo: «Arrastrá para girar · Esc para salir».
- Menús de un nivel, con dibujo en lo que se puede mostrar (UX-3).
- ⚠ La barra crece de 317 × 33 a unos 550 × 66 px (medido en la muestra). En 1024 × 700 entra, pero dentro de un boceto comparte el borde de abajo con la barra de restricciones: hay que mirarlo en captura antes de aceptar (regla 20).
- ⚠ Los nombres nuevos («Girar», «Mover», «Imán») se apartan de los de Fusion. Es a propósito (regla 6: gana lo simple); el nombre viejo puede ir en la ayuda.

## Fallas encontradas

| ID | Qué | Prueba |
|---|---|---|
| B-2531 | Clic derecho › «Mirar a» no hace nada | `ui/ventana.py:3332` llama a `barra_nav.mirar_a`, que no existe; salida: `devuelve None, modo del visor: None, camara cambio: False` |
| B-2532 | Con cuatro vistas, Órbita, Encuadre, Zoom y Ventana solo actúan en la vista principal | `ui/superposiciones.py:781`; salida: `vista 0: gira True; vistas 1, 2 y 3: modo=None, gira False` |
| B-2533 | 5 entornos se ven iguales (el gris de la pieza cambia 4 niveles de 255, no se nota): Fotomatón, Rubicon River, Grupo de infinito, Habitación gris y Azul tranquilidad | Salida «contra Fotomaton = 0» en los cinco, con estilo Sombreado |
| B-2534 | Dos ayudas dicen algo que no pasa: Visibilidad «aunque esté apagado en el navegador» (no lo muestra: 0 píxeles) y Desfase de suelo «el valor de Preferencias» (no hay tal valor) | `ui/superposiciones.py:727`, `:738`; `ui/visor3d.py:1807` |

## Mejoras

| ID | Qué |
|---|---|
| P-672 | Barra de vista simplificada, según la muestra. Espera el OK de Gerardo |
| P-673 | Pista al activar un modo; «Mirar a» avisa si el clic cae en el vacío; Mayús+1 alterna entre una y cuatro vistas |
| P-674 | Los botones de la barra no tienen tecla ni figuran en Preferencias › Atajos (UX-12, UX-14) |

P-167 y P-198 (auditoría y comparación con Fusion, anotadas en noviembre) quedan cubiertas en lo que toca a la barra por este informe y por P-672: el maestro decide si se cierran.

## Lo que anda bien
- Los 5 modos responden y salen con Esc; el botón queda marcado mientras está activo.
- Los 6 estilos visuales y sus teclas Ctrl+4 a 9; cámara; suelo, sombra y reflejo; rejilla; bloqueo de rejilla (el paso queda en 2 mm al alejar 6 veces; suelta pasa a 10 mm).
- Pantalla completa con Ctrl+Mayús+F, ida y vuelta.
- En 1024 × 700 la barra entra entera y no se encima con nada.
- Sin excepciones en slots de Qt en las tres corridas.
