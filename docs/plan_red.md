# Plan: Red completa y rápida en Sólido y Plástico

Pedido de Gerardo (5/12, con captura de la tarjeta): la Red tiene que resolver **cualquier caso**, ser **rápida**, usar
**todas sus opciones** y que todo funcione. No queda nada en Parcial. Para OpenCode. Este archivo es la
especificación: no lleva estados; el estado vive en `docs/seguimiento/`.

## 0. Antes de empezar (obligatorio)

1. Invocá con la herramienta Skill las skills de [docs/brief.md](brief.md), punto 1: al empezar `plan-then-do`,
   `tool-calling-guard`, `fable-method` y `ponytail`; antes de cerrar cada fase, `ponytail-review`.
2. Leé `AGENTS.md` (recetas A, B y C), [docs/protocolo_ux.md](protocolo_ux.md) y la ayuda de Fusion (regla 6):
   `docs/fusion_docs/contenido/fusion-model/web-reference-f26b3821965.md` y, para Plástico,
   `scripts/fusion_docs.py buscar "plastic rule thickness"`.
3. **Hacelo después de [docs/plan_nervio.md](plan_nervio.md).** La Red y el Nervio comparten el código
   (`solidos_crear_nervios.py`). Reusá lo que dejó el Nervio: el desmoldeo con el signo de Fusion, el grosor desde la
   regla, los preajustes, las asas y la tarjeta de 5 campos. No dupliques nada. Si el Nervio todavía no está hecho,
   frená y avisá.
4. **Dónde se trabaja:** el código y los tests, en la VPS, en la copia de la tarea ([coordinacion.md › Tareas en la VPS](coordinacion.md#tareas-en-la-vps)), con `xvfb-run -a` y `nice`. Las medidas en
   ms y las capturas, en la PC con Windows al 100 %. Tests de a uno con `scripts/turno.py`.
5. No instales paquetes. Pruebas con eventos simulados, nunca con el cursor real.
6. Antes de cambiar nada, medí cómo está hoy cada caso de la sección 3 (tiempo y resultado): es la línea de base.
   Agregá una fila en `docs/seguimiento/mejoras.md` con el siguiente ID libre (mirá todos los worktrees) para este
   trabajo.

## 1. Dónde está el código

| Capa | Archivo |
|---|---|
| Núcleo | `clon/omnicad/nucleo/solidos_crear_nervios.py` |
| Timeline | la operación de la Red en `clon/omnicad/timeline/ops_solido.py`, junto a `OpNervio` |
| API (MCP y CLI) | `create_web` en `clon/omnicad/api/herramientas_solido_extra.py:216` |
| Interfaz | `clon/omnicad/ui/comandos/crear.py` (Sólido y Plástico usan la clave `red`) |
| Tests de hoy | `clon/tests/test_sol10_nervio_red.py` |

## 2. Lo que tiene que hacer, igual que Fusion

La diferencia con el Nervio: la Red es un **entramado** de paredes que se cruzan, hechas desde curvas de un boceto, y
cada pared va hasta las caras del cuerpo **a los costados** (el Nervio va hacia abajo).

1. **Perfil:** varias curvas abiertas, que se cruzan entre sí; líneas, arcos y splines.
2. **Dirección** Simétrica o a un lado, con **Inicio** Abajo o Arriba, como en Fusion.
3. **Grosor.** En Plástico, si se deja vacío, toma el de la regla de plástico.
4. **Tipo de extensión:** Al siguiente o Distancia (con su profundidad).
5. **Cambiar dirección.**
6. **Ángulo de desmoldeo**, con su dirección de extracción, como en el Nervio.
7. **Radio del empalme** en las uniones con el cuerpo y entre las paredes que se cruzan.
8. **Alargar curvas:** las curvas que no llegan a las paredes se alargan hasta tocarlas.
9. **Cuerpo** destino.
10. **Preajustes**, con `manage_command_presets`.

## 3. Casos que tienen que andar (la tabla de pruebas)

Cada caso tiene su test con un **número** (volumen o caja envolvente, contra Fusion si hay valor) y `geo.es_valida`.

| # | Caso |
|---|---|
| 1 | caja vaciada con una cuadrícula de 3 × 3 líneas: Al siguiente y simétrica |
| 2 | lo mismo a un lado, con Inicio Abajo y Arriba |
| 3 | líneas que no llegan a las paredes, con Alargar curvas y sin ella |
| 4 | arcos y splines que se cruzan |
| 5 | Distancia 5, 0 y negativa |
| 6 | pared más gruesa que el hueco: no sobresale |
| 7 | desmoldeo −3, 0 y 3, y empalme 0, 0,5 y mayor que el grosor (también en los cruces) |
| 8 | en Plástico, grosor vacío: toma el de la regla |
| 9 | cuerpo destino elegido entre dos cuerpos; boceto en un plano inclinado |
| 10 | valores raros: grosor 0, negativo, vacío o enorme; curvas cerradas; boceto sin curvas abiertas |
| 11 | editar desde el timeline y recalcular tras mover una línea |
| 12 | pedir propiedades, vaciar o empalmar el resultado justo después: nada se cierra |

Para los valores raros: nada se cierra ni se cuelga. El error va en 1 renglón en español y dice qué cambiar.

## 4. Velocidad, interfaz y MCP

- **Velocidad**, medida en Windows antes y después:
  - previa de una cuadrícula de 3 × 3 ≤ 0,5 s;
  - de 10 × 10 ≤ 2 s;
  - Aceptar ≤ 2 s;
  - la ventana nunca trabada más que `UMBRALES["bloqueo_ui_ms"]`, y `tests/test_fluidez.py` en verde.
- **Interfaz** (regla 14):
  - La tarjeta de la captura hoy muestra 9 filas. Dejá **5 campos visibles como máximo**: Perfil, Dirección, Grosor,
    Tipo de extensión y Cuerpo. Lo demás va en «Más opciones», igual que en el Nervio.
  - Profundidad solo con «Distancia».
  - Asas para el grosor y la profundidad.
- **MCP y CLI** (regla 10): `create_web` refleja lo nuevo con nombres en inglés (`start`, preajustes), igual que
  `create_rib`. `edit_feature` acepta los mismos nombres. Regenerá la doc.

## 5. Fases y cierre

| Fase | Qué |
|---|---|
| 1 | Línea de base y la fila nueva |
| 2 | Geometría: casos 1 a 6 y 9 |
| 3 | Desmoldeo, empalme en los cruces y valores raros: casos 7 y 10 |
| 4 | Plástico (caso 8) y preajustes |
| 5 | Velocidad |
| 6 | Interfaz y asas |
| 7 | Repaso: los 12 casos en Sólido y en Plástico |

**Fuera de este plan:** el Nervio, que tiene su plan, y el Saliente de fijación.

En cada fase:
1. Desde `clon/`: `ruff check .` y `../scripts/tests_afectados.py --correr` en verde, con la salida real. Si elige
   más de 15 grupos, los tests de la fase y los de los archivos que importan directo lo que tocaste (regla 4).
   **Los tests del Nervio también tienen que quedar en verde.**
2. Si tocó la interfaz: la lista de control de `docs/protocolo_ux.md` con evidencia, y una captura en Windows a 100 %
   comparada con la de Gerardo (9 filas) y con la de la ayuda de Fusion. Decí en 1 línea qué se parece y qué no.
3. Seguimiento al día:
   - la fila se borra **solo** si llegó a su meta;
   - una entrada de 300 caracteres como mucho en el Registro de `PROJECT_LOG.md`;
   - una línea en `CHANGELOG.md` › «No publicada».
4. Sin commit y sin push: un parche por fase (`evidencias/red_fase<N>.patch`) y un informe de 10 líneas con la tabla
   antes → después y los hallazgos de `ponytail-review`.
5. **Nada queda en Parcial:** al tope (6 iteraciones por problema, 3 intentos distintos) parás. Anotás qué se probó en
   el Registro y la fila sigue abierta hasta llegar a la meta.
