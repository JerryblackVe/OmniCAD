# Auditoría de Empalme, Vaciado, Combinar y Dividir cuerpo (31/12/2026)

Base: `item/V055` en 5e80fb031 (la 0.5.5 en curso), Linux del servidor. **No se cambió código.** Lo pidió Gerardo:
buscar fallas y mejoras, de pieza fácil a compleja, con prueba de esfuerzo y tiempos.

**Resultado: 12 fallas nuevas, 2 faltantes, 1 faltante para agentes y 3 mejoras para impresión 3D.** Las cuatro
herramientas andan bien en piezas simples y medianas y nunca dejaron el documento roto; fallan en piezas reales
pesadas, con valores en el borde y en los mensajes.

Guiones, salidas y capturas (fuera de git): `~/coordinador/modificar/` (`f1` valores raros, `f2` modelos, `f3`
esfuerzo, `u1` ventana, `u2` y `t1` tiempos, `a1` lámpara; capturas en `capturas/`, muestras en `propuestas/`).

## Qué se probó

- **Valores raros y cada opción** por la API (`f1_valores.py`): vacío, 0, negativo, `nan`, `inf`, texto, unidades,
  coma decimal, 1e-6 y 1e6 en cada parámetro de `fillet`, `shell`, `boolean_operation` y `split_body`.
- **17 modelos de fácil a complejo** (`f2_modelos.py`): caja, cilindro, esfera, toroide, L, placa, estrella, spline,
  texto, rosca modelada, pieza ya modificada, STEP importado, 5 ejemplos de fábrica y 4 piezas reales (lámpara
  greca, reloj, brazo robótico y engranaje vaciado). En cada uno: 6 empalmes, 8 vaciados, cortar, unir e
  intersecar con control de volúmenes, 3 divisiones; después revisar geometría, deshacer y rehacer, guardar y
  reabrir, y exportar STL.
- **Como una persona en la ventana** (`u1_ventana.py`, eventos simulados, 68 capturas miradas): abrir con la tecla,
  Aceptar sin elegir nada, 14 valores tecleados en cada campo, arrastrar la flecha (corto, pasando el cero y más
  que la pieza), cada opción, Enter, Esc, Ctrl+Z, Ctrl+Y y editar desde el historial. Sin excepciones ni cuadros
  colgados.
- **Esfuerzo** (`f3_esfuerzo.py`, un caso por proceso con tope de 300 s) y **tiempos** (`u2_tiempos.py` en la
  ventana, `t1_api.py` por la API).

## Fallas, de más a menos grave

| ID | Herramienta | Qué pasa | Prueba |
|---|---|---|---|
| B-2585 | Empalme | Con un radio mayor que la cara de al lado (caja 40 × 30 × 20, arista vertical, radio de 30,1 a 39,99) acepta y deforma la pieza: la caja se acorta (40 → 38,73 mm) y el volumen no es el de un empalme (17.220 contra 17.136 mm³). Arrastrando la flecha se llega solo: se frena en 39,82. Con 40 avisa bien «borra una cara» | `r3.jsonl`, captura `emp_08_flecha_enorme.png`; `clon/omnicad/nucleo/solidos_modificar.py:522` solo mira el caso justo |
| B-2586 | Combinar y Dividir | En la «Base» de la lámpara real (cuerpo con 27 cruces propios y tolerancia de 5,2 mm según Revisar geometría) cortar, unir e intersecar dan una pieza con 5 % menos de material (unos 5.000 mm³, medido por la malla del STL) sin ningún aviso; Dividir por el medio dice «la cáscara abierta» aunque está cerrada, y al 81 % pierde 57 mm³ y el STL sale «con huecos» | `a1.log`, `f2.log` (modelo 14) |
| B-2587 | Vaciado | Placa de 150 × 150 × 10 con 225 agujeros: con 1 mm sale (8,3 s) y con 1,5 mm falla a los 29 s («el kernel no pudo hacerlo»). Con 36 agujeros, 1,5 mm tarda 3,8 s contra 0,76 s de 1 mm; en la ventana, cambiar de 1 a 1,5 al editar tarda 9,5 s | `t1.log`, `tiempos.jsonl` |
| B-2588 | Empalme | Con muchos bordes la ventana queda sin responder: 31 bordes de agujero, 237 ms; 218 bordes, 3,7 s (tope: 250 ms) | `tiempos.jsonl` (mediana y grande) |
| B-2589 | Combinar | Cortar con una herramienta que se lleva toda la pieza (dos iguales encimadas, herramienta más grande u holgura grande) dice «El resultado quedó vacío: no se intersecan», que es lo contrario de lo que pasó | `f1.log`; `clon/omnicad/timeline/operaciones.py:2230` |
| B-2590 | Vaciado | Mensajes que no ayudan: con un espesor igual a la mitad de la pieza culpa a «cortes o agujeros que cruzan la cara quitada» en 4 renglones y 148 letras (tope: 1 renglón y 60); con rosca modelada dice «no se puede vaciar» sin decir que hay que vaciar antes de roscar; en el reloj, vaciar cerrado contesta a los 55 s con un mensaje de Cortar («cortar da un imposible…») | Captura `vac_05b_10.png`; `solidos_modificar.py:2596` y `:3004`; `f2.log` (modelo 15) |
| B-2591 | Combinar | Avisos que faltan: cortar dos piezas que solo se tocan cara con cara no corta nada, no avisa y se queda sin la herramienta (si no se tocan sí avisa); una intersección de 0,000001 mm deja un cuerpo sin volumen; por la API la holgura se ignora al unir sin decirlo | `f1.log`, `r3.jsonl` |
| B-2592 | Dividir | El engranaje vaciado partido por el medio en Z da «el resultado no es un sólido válido» (en X y en Y sale); un plano a 0,000001 mm de una cara deja una lámina sin volumen como cuerpo, sin aviso | `f2_17.log`, `r3.jsonl` |
| B-2593 | Empalme | La tarjeta muestra 8 campos al abrir (tope: 5): Modo, Aristas, Tipo de radio, Radio, Continuidad, Cadena tangente, Grosor de tangencia y Esquina | `tarjetas.log` (`scripts/auditoria_tarjetas.py`), captura `emp_01_vacia.png` |
| B-2594 | Ventana | El aviso flotante de la operación anterior («B no toca a A: no le cortó nada») sigue a la vista mientras se hace la siguiente y parece de ella | Captura `com_08_lejos_intersecar_aceptado.png` |
| B-2596 | Empalme | En la lámpara real, el empalme por regla (cara de arriba de la Base, 0,5 mm) hace caer el proceso de cálculo: «el kernel cayó por un error nativo» a los 29 a 55 s. La app sigue andando y no cambia nada. Se repite siempre (2 de 2 con la máquina libre, 1 con carga) | `t1.log`, `f2.log` (modelo 14) |
| B-2595 | Empalme (agentes) | `fillet` acepta callado dos conjuntos que repiten la misma arista y un retroceso de esquina (50 mm) mayor que la pieza (20 mm) | `f1.log` |

Sin fila nueva porque ya estaban: errores del Vaciado que tardan (B-2394: en el engranaje ya vaciado, «La pieza ya
está hueca» llega a los 40–72 s), espesores extremos sin aviso (B-2319: 0,00001 mm se acepta), mensajes largos
(B-2259, B-2307), «El radio no entra» sin decir qué arista (B-2481), empalmes masivos lentos (AUD-6).


## Faltantes

| ID | Qué falta | Prueba |
|---|---|---|
| H-127 | Dividir con varias herramientas en un paso. La etiqueta dice «Herramientas de división» en plural y toma una sola | `clon/omnicad/ui/comandos/modificar.py:874`; `split_body` con lista: «el elemento 0 no es number» |
| H-128 | Dividir con una línea o curva de boceto como herramienta (hoy solo cara, plano o cuerpo) | `modificar.py:874`; `f1.log` |
| MCP-91 | `shell` toma un solo cuerpo; la tarjeta Vaciado deja elegir varios en un paso | `clon/omnicad/api/herramientas_modificar.py:285`; captura `vac_12_dos_cuerpos.png` |

## Mejoras para impresión 3D (con muestra; no se programó nada)

| ID | Propuesta | Muestra |
|---|---|---|
| P-732 | Vaciado avisa cuando la pared es más fina que lo que la boquilla puede imprimir y ofrece el espesor que sí sale | `propuestas/p1_vaciado_pared.png` |
| P-733 | Empalme avisa cuando el borde elegido apoya en la cama (redondo hacia abajo se imprime mal) y ofrece cambiarlo a chaflán | `propuestas/p2_empalme_cama.png` |
| P-734 | Dividir dice cuántas piezas quedan y si cada una entra en la impresora | `propuestas/p3_dividir_varios.png` |

## Esfuerzo: hasta dónde aguanta

Nada se cayó ni dejó cuerpos inválidos. Lo que crece más rápido que el tamaño:

| Prueba | Tamaño → tiempo | Memoria al final |
|---|---|---|
| Empalme de 0,5 en bordes de agujero de una placa | 50 → 0,12 s · 200 → 0,95 s · 882 → 10 s · 1.800 → 42 s · 3.200 → 131 s | 710 MB |
| Vaciado de 1 mm de una placa con agujeros | 25 → 0,66 s · 100 → 2,8 s · 225 → 9,6 s · 400 → 22 s · 900 → 79 s | 1.237 MB con 400 |
| Cortar una placa con N cilindros en un paso | 25 → 0,6 s · 100 → 3,2 s · 225 → 6,7 s · 400 → 11,6 s · 900 → 52 s | 1.106 MB |
| Unir una placa con N cilindros en un paso | 25 → 0,3 s · 100 → 4,8 s · 225 → 18,5 s · 400 → 96 s | 525 MB |
| 60 uniones encadenadas | 4,0 s en total, la última 0,07 s; volumen exacto | 372 MB |
| Dividir una placa por un plano que cruza N agujeros | 5 → 0,02 s · 20 → 0,33 s | 458 MB |
| Dividir en cadena (15 planos, 216 cuerpos, 231 pasos) | 20,6 s; volumen total exacto; guardar 0,5 s y reabrir 1,8 s | 389 MB |
| Las cuatro herramientas encadenadas (39 pasos) y cambiar la caja inicial | armar 3,6 s; recalcular todo al editar 7,2 s; sin avisos | 461 MB |
| 100 cajas vaciadas de a una | 10,7 s, 0 fallas | 381 MB |
| 200 veces empalme y deshacer · 150 veces combinar y deshacer | 13 ms y 19 ms cada vuelta, sin subir | 345 MB |

Estas corridas se hicieron con otra tarea usando la máquina (un proceso, prioridad baja): sirven para ver dónde se
rompe, no como medida fina. Unir crece mucho más rápido que cortar (400 cilindros: 96 s contra 11,6 s).

## Tiempos

Tope de la app para la ventana sin responder: 250 ms (`UMBRALES["bloqueo_ui_ms"]`). Máquina libre, mediana de 3.

**En la ventana** (`u2_tiempos.py`). «Sin responder» es el peor hueco medido con un latido de 10 ms.

| Herramienta | Pieza | Previa (ms) | Aceptar (ms) | Editar y aceptar (ms) | Sin responder (ms) |
|---|---|---|---|---|---|
| Empalme | caja, 1 arista | 11 | 38 | 42 | 44 |
| Empalme | placa 36 agujeros, 31 bordes | 195 | 408 | 652 | **263** |
| Empalme | placa 225 agujeros, 218 bordes | 1.868 | 2.246 | 5.822 | **3.716** |
| Vaciado | caja | 53 | 155 | 40 | 89 |
| Vaciado | placa 36 agujeros | 859 | 1.044 | **9.486** | 94 |
| Vaciado | placa 225 agujeros | 9.110 | 10.089 | **23.172** | 184 |
| Combinar (cortar) | caja | 59 | 152 | — | 19 |
| Combinar (cortar) | placa 36 agujeros | 191 | 300 | — | 28 |
| Combinar (cortar) | placa 225 agujeros | 360 | 619 | — | 80 |
| Dividir | caja | 25 | 99 | — | 21 |
| Dividir | placa 36 agujeros | 119 | 344 | — | 24 |
| Dividir | placa 225 agujeros | 379 | 683 | — | 80 |
| Empalme | lámpara real (error) | 146 | — | — | **342** |
| Vaciado | lámpara real (error) | 230 | — | — | 142 |

«Aceptar» incluye unos 100 ms de espera del propio guion. La edición de Combinar y Dividir no cambia un valor, por
eso no se midió.

**Por la API** (`t1_api.py`, solo la operación):

| Pieza | Empalme 0,5 | Vaciado 1 mm | Vaciado 1,5 mm | Cortar | Unir | Dividir |
|---|---|---|---|---|---|---|
| Caja 40 × 30 × 20 | 12 ms | 21 ms | 20 ms | 19 ms | 6 ms | 4 ms |
| Placa 36 agujeros | 155 ms | 758 ms | **3.792 ms** | 78 ms | 76 ms | 34 ms |
| Placa 225 agujeros | 2.840 ms | 8.331 ms | **falla a los 29 s** | 168 ms | 536 ms | 139 ms |
| Placa 900 agujeros | 41.429 ms | 78.160 ms | no medido | 595 ms | 752 ms | 983 ms |

Lámpara real (478 pasos, guardada con la 0.5.0): abrir 16,9 s; el primer cambio tarda 36,7 s porque recalcula todo el
diseño («venía calculado con OmniCAD 0.5.0»); los siguientes, 5,4 a 7,4 s (empalme de 1 mm en las aristas verticales
de la Base).

**Para medir de nuevo en la PC** (lo lento o lo que pasa el tope): Empalme con 31 y 218 bordes (ventana sin
responder), Vaciado de 1,5 mm en las dos placas, editar un Vaciado, y la primera operación sobre la lámpara y el
brazo.

## Interfaz contra el protocolo (`docs/protocolo_ux.md`, lista de control)

| Punto | Empalme | Vaciado | Combinar | Dividir |
|---|---|---|---|---|
| 1. Una tarjeta | Sí | Sí | Sí | Sí |
| 2. Hasta 5 campos | **No: 8** (B-2593) | 5 | 4 (6 con «Dejar holgura») | 3 |
| 3. Aceptar abajo a la derecha | Sí | Sí | Sí | Sí |
| 4. Aceptar sin tocar nada | Gris, «Seleccioná las aristas a empalmar.» | Gris, con motivo | Gris, con motivo | Gris, con motivo |
| 5. Previa en vivo | Sí | Sí | Sí | Sí |
| 6. Error de 1 renglón y 60 letras | Sí (28 a 51) | **No: hasta 148 en 4 renglones** (B-2590) | Sí | Sí |
| 7. Deshacer en un paso | Sí | Sí | Sí | Sí |
| 9. «?» de ayuda | Está | Está | Está | Está |

Puntos 8 y 10 a 15 (tooltips, atajos, modo simple, temas, letra al 150 %, novato): ⚠ no se revisaron en esta
auditoría. Valores tecleados: unidades («2 mm», «1 in»), coma decimal («1,5») y expresiones andan; vacío, 0,
negativo, texto, «1e400» y «5 deg» dan un mensaje corto y claro y Aceptar queda gris. En Vaciado el campo vacío
se acepta callado (usa el espesor sugerido).

## Ventana contra agentes (MCP y CLI)

Las cuatro tienen su herramienta y dan los mismos resultados. Diferencias: `shell` un cuerpo por llamada (MCP-91);
`split_body` y la tarjeta, una herramienta (H-127); `fillet` acepta combinaciones que la tarjeta no deja armar
(B-2595). Un error nunca cambió el documento en ninguna de las dos vías.

## Lo que anduvo bien

- Control de volúmenes de Combinar (cortar + intersecar = original; unir = A + B − lo común) exacto en los
  modelos simples, los ejemplos y el reloj; la spline difiere 1,2 mm³ en 18.652 (tolerancia ya anotada en B-2043), el
  engranaje vaciado 0,3 mm³ en 6.576, y la lámpara es B-2586. El brazo no se llegó a probar.
- Dividir conserva el volumen en todos los modelos salvo la lámpara.
- Después de cada operación: geometría válida, deshacer y rehacer iguales, guardar y reabrir iguales, STL sin
  avisos (modelos 1 a 13).
- Reloj real: cortar, unir, intersecar y dividir en 0,2 a 3 s con los volúmenes exactos.

## Mouse real en Windows

Windows 11 de prueba del servidor, código 5e80fb031, perfil limpio, mouse y teclado de verdad; 16 capturas en
`~/coordinador/modificar/windows/`. Las cuatro se manejan bien: abrir desde la cinta y el menú, elegir con clic,
teclear, Enter, Aceptar, Ctrl+Z y doble clic en el historial para editar. Se repiten igual que en Linux B-2585
(arrastrando la flecha el radio llegó a 35,85 mm en la cara de 30 y la pieza se deformó: `e6_full.png`) y B-2590
(mensaje de 3 renglones con 10 mm: `v1_diez.png`). Para notar: la flecha del Empalme se arrastra hacia arriba, no
hacia donde crece el redondeo; tirando para los costados queda en 0,01 mm. ⚠ No se probó ventana chica, letra al
150 % ni piezas pesadas en Windows, y no se midieron tiempos ahí (había otras pruebas corriendo).

## Lo que no se pudo

- ⚠ Brazo robótico (257 cuerpos): abrir tarda 58 s y cada caso pasó el tope de 150 s; no se probó entero.
- ⚠ El modelo «placa con 36 agujeros» de `f2` se armó sin agujeros por un error del guion; lo cubren `f3` y `t1`.
- ⚠ Comparación con otro programa en vivo: no se hizo; se usó la ayuda guardada en `docs/fusion_docs/`.
