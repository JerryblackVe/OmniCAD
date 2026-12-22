# Plan: Nervio completo y rápido en Sólido y Plástico

Pedido de Gerardo (5/12, con captura de la tarjeta): el Nervio tiene que resolver **cualquier caso**, ser **rápido**,
usar **todas sus opciones** y que todo funcione. No queda nada en Parcial. Para OpenCode. Este archivo es la
especificación: no lleva estados; el estado vive en `docs/seguimiento/`.

## 0. Antes de empezar (obligatorio)

1. Invocá con la herramienta Skill las skills de [docs/brief.md](brief.md), punto 1: al empezar `plan-then-do`,
   `tool-calling-guard`, `fable-method` y `ponytail`; antes de cerrar cada fase, `ponytail-review`.
2. Leé `AGENTS.md` (recetas A, B y C), [docs/protocolo_ux.md](protocolo_ux.md) y la ayuda de Fusion (regla 6), que es
   la fuente de verdad:
   - `docs/fusion_docs/contenido/fusion-model/rib-reference-74df3f99244.md` y `create-a-rib-b1cf2b2623b.md`;
   - para Plástico, `scripts/fusion_docs.py buscar "plastic rule thickness"` y `"rib plastic"`: en Fusion la regla de
     plástico da el grosor del Nervio.
3. **Dónde se trabaja:** el código y los tests, en la VPS, en la copia de la tarea ([coordinacion.md › Tareas en la VPS](coordinacion.md#tareas-en-la-vps)), con `xvfb-run -a` y `nice`. Las medidas en
   ms y las capturas, en la PC con Windows al 100 %. Tests de a uno con `scripts/turno.py`.
4. No instales paquetes. Pruebas con eventos simulados, nunca con el cursor real.
5. Antes de cambiar nada, medí cómo está hoy: cada caso de la sección 3, con su tiempo y su resultado. Esa tabla es la
   línea de base y va en el informe de la fase 1.
6. La Red (`create_web`) comparte código con el Nervio (`solidos_crear_nervios.py`). No la rompas: sus tests tienen
   que seguir en verde. Arreglarla no es parte de este plan.

## 1. Dónde está el código

| Capa | Archivo |
|---|---|
| Núcleo | `clon/omnicad/nucleo/solidos_crear_nervios.py`; para la regla de plástico, `clon/omnicad/nucleo/plastico.py` |
| Timeline | `OpNervio` en `clon/omnicad/timeline/ops_solido.py:310` |
| API (MCP y CLI) | `create_rib` en `clon/omnicad/api/herramientas_solido_extra.py:189` |
| Interfaz | `clon/omnicad/ui/comandos/crear.py` (Sólido y Plástico usan la clave `nervio`) y las asas en `clon/omnicad/ui/comandos/asas_extra.py` |
| Tests de hoy | `clon/tests/test_sol10_nervio_red.py` |

## 2. Lo que tiene que hacer, igual que Fusion

1. **Perfil:** una o varias curvas abiertas del boceto (líneas, arcos y splines), un nervio por curva en un solo paso.
   También una cadena de curvas unidas.
2. **Dirección del espesor:** Simétrica o a un lado, y **Inicio** Abajo o Arriba (Fusion los separa; hoy OmniCAD los
   junta en una lista de 3). Copiá cómo los muestra Fusion.
3. **Grosor:**
   - En Plástico, si se deja vacío, toma el de la regla de plástico del componente, como Fusion.
   - Un grosor imposible (100 en una pared de 2) avisa y explica, en vez de salir sin aviso (B-482).
4. **Tipo de extensión:**
   - **Al siguiente**: el nervio llega hasta las caras del cuerpo en las dos puntas y por debajo, y **nunca
     sobresale**, aunque sea más grueso que el hueco (B-1620).
   - **Distancia**, con su profundidad.
5. **Cambiar dirección.**
6. **Ángulo de desmoldeo**, con su **dirección de extracción** e **invertir extracción**. El signo es el de Fusion: −3°
   tiene que andar sin tener que invertir (B-482).
7. **Radio del empalme** en la unión con el cuerpo.
8. **Cuerpo** destino. Si se deja vacío, el que toca el nervio.
9. **Preajustes**, como en Fusion: últimos valores, valores de fábrica y guardar los propios. Reusá
   `manage_command_presets`: no hagas otro sistema.

## 3. Casos que tienen que andar (la tabla de pruebas)

Cada caso tiene su test con un **número** (volumen, caja envolvente o espesor medido, contra Fusion si hay valor) y
`geo.es_valida`.

| # | Caso |
|---|---|
| 1 | caja vaciada con una línea de pared a pared: Al siguiente, simétrico |
| 2 | lo mismo a un lado, con Inicio Abajo y Arriba |
| 3 | varias líneas a la vez y una cruz de líneas (nervios que se cruzan) |
| 4 | arco y spline como perfil |
| 5 | línea que no llega a las paredes: se extiende hasta tocarlas, como Fusion |
| 6 | Distancia 5, 0 y negativa |
| 7 | nervio más grueso que el hueco: no sobresale (B-1620) |
| 8 | desmoldeo −3, 0 y 3, con y sin invertir, y con otra dirección de extracción (B-482) |
| 9 | radio de empalme 0, 0,5 y mayor que el grosor |
| 10 | en Plástico, grosor vacío: toma el de la regla |
| 11 | cuerpo destino elegido entre dos cuerpos |
| 12 | boceto en un plano inclinado y en una cara curva del cuerpo |
| 13 | valores raros: grosor 0, negativo, vacío, 100 en una pared de 2, curva cerrada, boceto sin curvas abiertas |
| 14 | editar el paso desde el timeline y recalcular tras mover la línea o cambiar el vaciado |
| 15 | pedir propiedades, vaciar o empalmar el resultado justo después: nada se cierra |

Para los valores raros: nada se cierra ni se cuelga. El error va en 1 renglón en español y dice qué cambiar.

## 4. Velocidad (prioridad 1)

Medí en Windows, en la PC, antes y después; el informe lleva la tabla.

| Qué | Meta |
|---|---|
| Previa de 1 nervio | ≤ 0,3 s |
| Previa de 5 nervios con desmoldeo y empalme | ≤ 1 s |
| Aceptar cualquier caso de la sección 3 | ≤ 2 s |
| Ventana | nunca trabada más que `UMBRALES["bloqueo_ui_ms"]` (`registro_uso/detector.py`); `tests/test_fluidez.py` en verde |

Lo pesado va al trabajador aparte o a Rust si conviene. Toda vía rápida cae sola al camino normal si falla, y lleva un
test sobre un cuerpo ya modificado por un paso anterior (CLAUDE.md, regla de Rust).

## 5. Interfaz (regla 14)

- La tarjeta de la captura de Gerardo hoy muestra 10 filas. Dejá **5 campos visibles como máximo**: Perfil,
  Dirección, Grosor, Tipo de extensión y Cuerpo. Lo demás va en «Más opciones»: Cambiar dirección, Desmoldeo,
  Dirección de extracción, Invertir y Empalme. Si Fusion muestra alguno siempre, seguí a Fusion y anotalo.
- Profundidad, solo con «Distancia» (`visible_si=`). Dirección de extracción e Invertir, solo con un desmoldeo
  distinto de 0.
- «Dirección del espesor» con los íconos de Fusion y su tooltip. Si Inicio Abajo y Arriba van aparte, como en Fusion,
  van en «Más opciones».
- Asas en la vista para el grosor y la profundidad.
- El error se ve en el dibujo y en 1 renglón. La previa nunca queda en «Calculando…» si ya terminó.

## 6. MCP y CLI (regla 10)

- `create_rib` refleja lo nuevo con nombres en inglés:
  - `start` (`bottom` o `top`), si se separa de la dirección;
  - perfiles en cadena;
  - preajustes, con `manage_command_presets`.
- `edit_feature` acepta los mismos nombres que `create_rib`.
- `describe_operation` lo refleja. Regenerá la doc: `omnicad tools --markdown --output docs/agentes/herramientas.md`.

## 7. Fases (una por vez, cada una cerrada antes de la siguiente)

| Fase | Qué | Filas que cierra |
|---|---|---|
| 1 | Línea de base: la sección 3 medida, sin cambiar nada | — |
| 2 | Geometría: Al siguiente sin sobresalir, curvas que no llegan, cruces, perfiles curvos (casos 1 a 7 y 12) | B-1620 (parte del nervio) |
| 3 | Desmoldeo y grosor con aviso, con el signo de Fusion (casos 8, 9 y 13) | B-482 (parte del nervio) |
| 4 | Plástico: grosor desde la regla y preajustes | — |
| 5 | Velocidad: la tabla de la sección 4 | — |
| 6 | Interfaz y asas: tarjeta de 5 campos | — |
| 7 | Repaso final: los 15 casos en Sólido y en Plástico | — |

**Fuera de este plan:**
- la Red y el Saliente de fijación, incluido PLA-3 (sus nervios son parte del Saliente);
- las partes de B-513 (hoy B-1621 a B-1625) que no son del Nervio (rosca, Unir, Barrido): se anotan y no se arreglan (regla 3);
- las partes de B-482 que no son del Nervio (Saliente y nombre de la regla).
B-1620 y B-482 se borran cuando todas sus partes llegaron a su meta, incluidas las de otros planes. Mientras tanto,
cada fila dice qué parte del Nervio quedó resuelta.

## 8. Verificar y cerrar cada fase

1. Desde `clon/`: `ruff check .` y `../scripts/tests_afectados.py --correr` en verde, con la salida real. Si elige
   más de 15 grupos, los tests de la fase y los de los archivos que importan directo lo que tocaste (regla 4).
2. Si tocó la interfaz:
   - pegá la lista de control de `docs/protocolo_ux.md` con evidencia;
   - una captura en Windows a 100 % de la tarjeta y de las asas, comparada con la de Gerardo (10 filas) y con la de la
     ayuda de Fusion. Decí en 1 línea qué se parece y qué no (regla 20).
3. Seguimiento al día:
   - la fila se borra **solo** si llegó a su meta con su test;
   - una entrada de 300 caracteres como mucho en `PROJECT_LOG.md › Registro`;
   - una línea en `CHANGELOG.md › «No publicada»` por cada cambio que se note (AGENTS.md › «Novedades»).
4. Sin commit y sin push: un parche por fase (`git diff > evidencias/nervio_fase<N>.patch`) y un informe de 10
   líneas:
   - qué cerró;
   - la tabla antes → después;
   - los hallazgos de `ponytail-review`.
5. **Nada queda en Parcial:** la fase termina cuando su meta numérica se cumple. Si llegás al tope (6 iteraciones por
   problema, 3 intentos de prueba distintos), parás. En el Registro anotás qué se probó y qué salió, y en el informe,
   el bloqueo y el próximo paso. La fila sigue abierta hasta llegar a la meta.
