# Plan: boceto sobre caras curvas (P-76, cierra P-543)

Plan del 2026-12-17 (idea 16 de `seguimiento/ideas_gerardo.md`). Es especificación: el estado vive en
`docs/seguimiento/mejoras.md`. Solo está programado el mapa de F0 para cilindro y cono (`nucleo/envolver.py`, `sdk.geo.mapa_de_cara`, SDK 1.78); el resto, no. **P-76** se cierra con F0–F3; **P-543** se cierra en F3
(es el mismo mapa, no un segundo diseño). Lo que aparezca fuera va como fila nueva.

## Qué es y qué no

- **Es:** tocar una cara curva, dibujar con el boceto de siempre (solver, cotas, restricciones, texto) y ver el dibujo
  **puesto sobre la pieza en vivo**; desde ahí, relieve o grabado. Las medidas son mm reales sobre la cara.
- **No es:** un editor ni un solver nuevos, ni curvas 3D libres (eso es el boceto 3D). Fusion pide plano tangente +
  Repujado a mano; acá es un solo gesto.

## Qué ya existe (comprobado en el código el 2026-12-17)

| Pieza | Dónde |
|---|---|
| Envolver en cilindro conservando longitudes (base de F0) | `nucleo/solidos_crear_repujado.py:442` (`_envolver_en_cilindro`), `:389` (`_aristas_envueltas`) |
| Topes de vuelta: más de 2πr da error; más de ±πr desde el centro se saltea | `solidos_crear_repujado.py:465` y `:470` |
| Cono, esfera y forma libre: hoy se proyecta (deforma) | `solidos_crear_repujado.py:419` (`_proyectar_en_cara`) |
| Plano tangente a cilindro o cono por un punto: la «hoja» | `nucleo/construccion.py:295` (`plano_tangente`) |
| Boceto atado a una cara; con cara curva falla («dejó de ser plana») | `timeline/operaciones.py:997` (`OpBoceto`), `:914-926` |
| Repujado: paso, comando y herramienta | `timeline/ops_solido.py:399`, `ui/comandos/crear.py:391`, `api/herramientas_solido_extra.py:238` |
| Editor afín sobre un plano (matriz 4×3 en caché; rayo contra plano) | `ui/editor_boceto_base.py:87` (`a_px`) y `:108` (`a_mm`) |
| SDK: «cara plana» exige `entidad.plano` (P-543) | `sdk.py:1203-1206` |

## Decisión técnica

**Boceto envuelto = un `OpBoceto` común sobre una «hoja» plana tangente a la cara, atada a la cara, más UNA función
pura de mapeo hoja ↔ cara** (`nucleo/envolver.py`, sin Qt). La usan la previa en vivo (numpy), el Repujado (OCC),
`sdk.geo` y MCP/CLI. El editor, el solver y las cotas no cambian.

- Cilindro: `u = u0 + s/R`, `v = h`. Cono: desarrollo polar con centro en el vértice, `ρ = R0/sen α + v`,
  `φ = (u − u0)·sen α`. Los dos son isometrías (arco = distancia en la hoja).
- **Al cambiar el radio se conservan los mm**, no los ángulos: el dibujo vive en mm sobre la hoja.
- **Ancla:** `OpBoceto` guarda el punto 3D tocado y la referencia persistente a la cara. En cada recálculo la hoja es
  `plano_tangente(cara, punto)`: tangente donde la cara queda más cerca del punto, origen sobre la cara y eje de la
  hoja por la generatriz (`construccion.py:311-313`). Si cambia el radio, el punto cae en la misma dirección y altura.
  No usa el `XDirection` de OpenCascade. Si un paso anterior mueve o gira el cuerpo, el punto guardado queda viejo:
  F1 lo prueba y, si se corre, el ancla pasa a ángulo + altura contra una referencia (`_ejes_tangente`, `:264`).

Medido el 2026-12-17 con el venv del repo (scripts fuera del repo; OCP directo y `repujado` real):

| Prueba | Resultado |
|---|---|
| Cilindro R=10 y R=25, recta oblicua de 25 mm envuelta | 25,000000 mm en los dos (dif. ~1e-9) |
| Cilindro, círculo r=6 con el muestreo de hoy (16 × 4, interpolado en radianes) | desvío 0,0025 mm (R=10) → 0,0087 (R=25) → 0,013 (R=100) → 0,014 (R=1000): crece con el radio |
| Lo mismo interpolando en mm y escalando los polos a (u, v) | desvío 0,00002 mm y largo a 4e-6 mm, igual para R=10, 250 y 1000 |
| `repujado` real, rectángulo 20×10 centrado en la costura y a ±0,98 π·R (R=10 y 25) | sólido válido, volumen exacto (210,000 y 204,000 mm³; dif. ~1e-6), 10–13 ms |
| Cono (α = 10°, 30°, 60°; R0 = 20 a 500), recta de 25 mm con el mapa nuevo, 16 muestras | largo a ≤ 3e-5 mm; desvío ≤ 0,004 mm (cota superior) |
| Cono, la misma recta como segmento recto en (u, v) (atajo del cilindro, `:396`) | **mal:** 0,7 a 3,3 mm de desvío → el cono interpola siempre |
| Cono 20→8 × 30: rectángulo 20×10 envuelto, engrosado ±1 mm y booleana | área 199,99985 mm² (plana 200); sólidos válidos |
| Cono α=30°, círculo r=3 cerca del vértice | el error sale del ángulo que abarca, no de la distancia: a 0,2 mm del vértice (±139° de u), 0,09 mm con 16 muestras y 0,0001 con 64; si toca el vértice se rompe |
| Esfera R=20, código real (proyección), cuadrado 10×10 en relieve de 1 mm | válido, 107,4 mm³ contra 100 nominal. Por fórmula, una recta se estira +1,07 % (10 mm) y +13 % (30 mm) |
| Previa en vivo, 5000 puntos, numpy | 0,09 ms (cilindro) y 0,14 ms (cono) por cuadro |
| Texto envuelto (tiempo y validez), perfiles con splines en cono y cono actual con hoja tangente | NO VERIFICADO |

Descartado: solver en (u, v) (las cotas dejarían de ser mm) · un paso nuevo «boceto curvo» (duplica `OpBoceto`) ·
proyección en cilindro y cono (deforma) · editor curvo por defecto (ver decisión 1).

## Fases (en orden; cada una cierra con la «Definición de terminado» de `AGENTS.md` y `ponytail-review`)

### F0 · Núcleo: el mapa (S)
1. `nucleo/envolver.py`: `mapa_de_cara(cara, ancla)` con `a_cara(puntos_2d)` y `a_hoja(puntos_3d)` en numpy, `a_uv`,
   `limites` (ancho máximo en mm) y `borde_en_hoja(cara)` (contorno y agujeros desenrollados).
2. `_envolver_en_cilindro` usa el mapa y acepta cono. `_aristas_envueltas` interpola en mm y escala a (u, v); en cono
   interpola también las rectas, con muestras según el ángulo que abarca el tramo.
3. `tests/test_envolver.py` (nuevo), con la costura puesta a propósito bajo el dibujo.
- **Listo cuando:** recta de 25 mm a ≤ 0,001 mm y círculo r=6 con desvío ≤ 0,001 mm en cilindro R=10, 100 y 1000 y
  en cono; rectángulo 20×10 en cono con área 200 ± 0,01 mm²; ida y vuelta `a_hoja(a_cara(p))` ≤ 1e-9; sólido válido
  sobre la costura, a 0,98 de vuelta, en agujero y sobre un cuerpo YA modificado; los tests de repujado de hoy
  (`test_b220`, `test_b848`, `test_b849`, `test_repujado_alineacion`) siguen verdes sin tocarlos.

### F1 · Paso, MCP y CLI (M)
1. `_plano_de_cara_asociada` (`operaciones.py:923`): con cilindro o cono devuelve la hoja en el ancla en vez de
   fallar. `OpBoceto.PARAMS` suma `ancla` (opcional: los `.omnicad` viejos abren igual).
2. El boceto calculado lleva `envuelto` (cara + mapa); `OpRepujado` lo lee y envuelve sin pedir la casilla.
3. Extruir sobre un perfil envuelto crea un Repujado (unir = relieve, cortar = grabado). Revolución, barrido,
   solevación y parche quedan en gris: «No disponible: boceto envuelto» (lista central de la regla 16).
4. Receta C: `create_sketch` acepta una cara curva en `plane`; `get_sketch` informa `wrapped` y `limits`; nueva
   `map_to_face` (puntos o curvas hoja ↔ cara); `create_emboss` y `extrude` aceptan el boceto envuelto; doc regenerada.
- **Listo cuando**, por MCP y por CLI: boceto en un cilindro R=10 + rectángulo 20×10 + relieve de 1 mm da
  210,000 ± 0,001 mm³; radio a 25 con `set_parameter` recalcula solo y da 204,000 ± 0,001 con el rectángulo igual;
  guardar y reabrir da el mismo volumen; cada herramienta es UN paso de `undo`; trasladar y girar el cuerpo deja el
  dibujo en su lugar sobre la cara (≤ 0,001 mm); cara borrada = error de 1 renglón; `tests/test_doc_agentes.py` verde.

### F2 · Interfaz (M)
1. «Crear boceto» acepta tocar una cara curva (`ui/modo_boceto.py`); la cámara mira la cara de frente.
2. Se ve la hoja con el contorno de la cara desenrollada (borde y agujeros) y, sobre la pieza, el dibujo envuelto en
   vivo (líneas en `ui/visor3d.py` con `a_cara`; sin OCC por cuadro).
3. Límite a la vista (UX-9): lo que pasa de media vuelta o sale de la cara se pinta en rojo, con 1 renglón.
4. Al terminar el boceto, la tira de sugerencias ofrece «Relieve» y «Grabado» con previa.
- **Listo cuando:** prueba del novato (UX-19) en menos de 1 minuto: tocar el costado de un cilindro, dibujar un
  círculo, verlo puesto, Relieve, Aceptar; `tests/test_fluidez.py` verde y ningún bloqueo sobre
  `UMBRALES["bloqueo_ui_ms"]`; lista de control de `protocolo_ux.md` con evidencia; captura de Windows al 100 %
  mirada y comparada (regla 20); prueba como usuario con eventos simulados (cotas raras, Esc, deshacer, ventana
  chica); un boceto plano se ve y mide igual que antes.

### F3 · Texto y SDK (S)
1. Texto del boceto sobre la cara: ya son perfiles; se agrega el test y se mide el tiempo.
2. `sdk.geo` expone el mapa y la selección de cara curva; el modo «En cara» de los plugins deja de exigir plana.
- **Listo cuando:** «OMNI» de 8 mm en cilindro y en cono da sólido válido, con el tiempo de recálculo medido y
  anotado; un plugin de prueba mapea un patrón sobre un cilindro; `docs/plugins/README.md` al día; se borran las
  filas P-543 y P-76.

### F4 · Esfera y forma libre (S; decisión 2)
Mismo gesto con la proyección que ya existe y el aviso «Acá las medidas se estiran» (la esfera no se desenrolla).
**Listo cuando:** cuadrado 10×10 sobre esfera R=20 da sólido válido y la tarjeta muestra el estiramiento.
**Hecho (19/12, SDK 1.83, `item/P-543-F4`):** el mapa. `mapa_de_cara` da `MapaEsfera` (proyección acimutal equidistante: lo medido desde el ancla conserva el largo, lo demás se acorta) y `MapaForma` (hoja tangente, cada punto sube por la normal del ancla; NaN donde no toca la cara), los dos con `distorsion(puntos)` (1 = sin estirar) para el aviso; «En cara» de Patrones PRO 1.14.0 lo usa por API. **Falta:** el gesto en «Crear boceto» y el aviso en la tarjeta (Bocetos).

### F5 · Dibujar directo sobre la curva (L o más; pedida por Gerardo el 2026-12-17)
Después de F0–F3 (cilindro y cono; no depende de F4). El mouse toca la cara y `a_hoja` lo lleva a la hoja: el
boceto, el solver y las cotas siguen siendo los mismos, y la hoja plana de F2 queda como segunda vista.
1. El editor de boceto pasa `a_px`/`a_mm` (`ui/modo_boceto.py`) por el mapa: figuras, imanes, asas, cotas y
   restricciones se ven y se tocan sobre la cara. Se gira la pieza para seguir dibujando.
2. Cerca de la silueta de la cara cuesta apuntar: la cámara acompaña o se avisa en 1 renglón.
- **Listo cuando:** las herramientas de boceto funcionan sobre cilindro y cono con las mismas medidas que en la hoja
  plana (≤ 0,001 mm), `tests/test_fluidez.py` verde, prueba como usuario y captura de Windows mirada (regla 20).
- **Riesgo:** velocidad del boceto (prioridad 1); el tamaño del cambio en el editor no está medido.

### P-609 · Extrusión de una curva (24/12)
`MapaExtrusion`: `x` = largo de arco de la sección perpendicular (spline C2 por largo, a ≤ 2e-7 mm de la real), `y` = altura.
Boceto, Extruir y Repujado como en cilindro y cono; también la BSpline reglada de un STEP o una booleana. Abierta: el dibujo
se recorta en los bordes; cerrada: da la vuelta. Profundidad ≥ radio de curvatura del lado que cierra: error. Doble
curvatura: fuera. Pruebas: `tests/test_p609_cara_extrusion.py`.

## Casos borde

| Caso | Qué se hace |
|---|---|
| Costura de la cara | Nada especial: la superficie es periódica (medido). Va con test |
| Vuelta completa o dibujo que se pisa | Tope de ±media vuelta desde el ancla, en rojo. En cono, además, `2π·sen α` del desarrollo. Anillo completo: fila nueva |
| Cono cerca de la punta | El vértice queda fuera; el tope real es el de media vuelta. Un margen en mm es provisional hasta F0 |
| Cara recortada o con agujeros | Se dibuja el borde desenrollado; lo que cae afuera se recorta (`recortar`, `:494`) |
| Extruir o cortar | Es un engrosado según la normal (Repujado). Grabado más hondo que el radio: error de 1 renglón |
| Texto | F3: medir el tiempo con letras de muchas curvas antes de prometerlo |
| Cara interior, o cara que deja de ser cilindro o cono | Ya distingue macizo y agujero (`:453`); lo segundo, error de 1 renglón (`operaciones.py:925`) |

## Riesgos

1. **Ancla que se corre** cuando un paso anterior mueve o gira la pieza: el mayor; F1 lo prueba antes de la interfaz.
2. **Engrosado con bordes spline en cono** (texto): solo se verificó un rectángulo; si falla, cae al camino de hoy.
3. **Velocidad del boceto** (prioridad 1): la previa es un dibujo extra con numpy; si pesa, se dibuja al soltar.

## Decisiones de Gerardo (2)

1. **Dónde se dibuja. Decidido (2026-12-17):** primero en la hoja plana, con el dibujo puesto en vivo sobre la
   pieza (F2); después, con el mouse directo sobre la curva (F5).
2. **Esfera y forma libre (F4).** Recomendado: después de usar F0–F3; hoy ya sale con Repujado, con medidas
   estiradas. Alternativa: en la misma tanda.
