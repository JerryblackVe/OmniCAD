# Plan: Barrido completo y rápido en Sólido, Plástico y Superficie

Pedido de Gerardo (5/12, con captura de la tarjeta): el Barrido tiene que resolver **cualquier caso**, ser
**rápido**, usar **todas sus opciones** y que todo funcione. No queda nada en Parcial. Para OpenCode. Este archivo es
la especificación: no lleva estados; el estado vive en `docs/seguimiento/`.

## 0. Antes de empezar (obligatorio)

1. Invocá con la herramienta Skill las skills de [docs/brief.md](brief.md), punto 1: al empezar `plan-then-do`,
   `tool-calling-guard`, `fable-method` y `ponytail`; antes de cerrar cada fase, `ponytail-review`.
2. Leé `AGENTS.md` (recetas A, B y C), [docs/protocolo_ux.md](protocolo_ux.md) y la ayuda de Fusion (regla 6). Son
   la fuente de verdad del comportamiento:
   - `docs/fusion_docs/contenido/fusion-model/sweep-reference-01a5bc5f7a3.md` y `sweep-a-solid-body-a72e2dc4e40.md`;
   - `docs/fusion_docs/contenido/fusion-patch/sweep-a-surface-body-e0d108c0f5c.md`;
   - para Plástico: `scripts/fusion_docs.py buscar "plastic sweep"` y `"plastic rule"`.
3. **Dónde se trabaja:** el código y los tests, en la VPS, en la copia de la tarea ([coordinacion.md › Tareas en la VPS](coordinacion.md#tareas-en-la-vps)), con `xvfb-run -a` y `nice`. Las medidas en
   ms y las capturas, en la PC con Windows al 100 %. Tests de a uno con `scripts/turno.py`.
4. No instales paquetes. Pruebas con eventos simulados, nunca con el cursor real.
5. Antes de cambiar nada, medí cómo está hoy: cada caso de la sección 3, con su tiempo y su resultado. Esa tabla es la
   línea de base y va en el informe de la fase 1.
6. Si `docs/plan_solevacion.md` ya se hizo, reusá lo que dejó (análisis, componente nuevo, asas): no lo dupliques.

## 1. Dónde está el código

| Capa | Archivo |
|---|---|
| Núcleo | `clon/omnicad/nucleo/solidos_crear_barrido.py` y la parte de superficie en `clon/omnicad/nucleo/superficies.py` |
| Timeline | `clon/omnicad/timeline/ops_solido.py` (barrido sólido) y `clon/omnicad/timeline/ops_superficie.py` (barrido de superficie) |
| API (MCP y CLI) | `sweep` en `clon/omnicad/api/herramientas_solido.py:468` y `create_surface_sweep` en `clon/omnicad/api/herramientas_superficie.py:189` |
| Interfaz | `clon/omnicad/ui/comandos/crear.py` (Sólido y Plástico usan la clave `barrido`), `clon/omnicad/ui/comandos/superficie.py` (`sup_barrido`) y las asas en `clon/omnicad/ui/comandos/asas_extra.py` |
| Tests de hoy | `clon/tests/test_sol08_barrido.py`, `test_barrido_tipos.py`, `test_api_barrido.py`, `test_b208_barrido_carril.py`, `test_gizmo_barrido.py` y `test_prep_cmd_barrido_parametros.py` |

La Tubería (`create_pipe`) es otro comando y no entra en este plan.

## 2. Lo que tiene que hacer, igual que Fusion

Copiá las opciones de la ayuda (sección 0). Para no olvidar nada:

1. **Tipo:**
   - **Ruta individual**;
   - **Ruta + carril guía**;
   - **Ruta + superficie guía**;
   - **Barrido de sólido**: un cuerpo sólido que recorre la ruta. Hoy se aproxima con copias (SOL-8): tiene que
     ser exacto.
2. **Perfil:** uno o varios perfiles de boceto o caras planas, también con agujeros. En Superficie, también perfiles
   abiertos y aristas.
3. **Ruta:** líneas, arcos, splines y cadenas de un boceto 2D o 3D, y aristas de un cuerpo. Con **Selección de
   cadena**. La ruta puede estar abierta o cerrada, y el perfil puede caer en cualquier punto de ella, no solo en el
   inicio.
4. **Distancia:** qué parte de la ruta se recorre, también hacia los dos lados del perfil. Hoy, más de 1 se rechaza y
   Fusion lo acepta (B-477).
5. **Ángulo de conicidad** y **ángulo de torsión**, con sus asas en la vista. Hoy conicidad −10 y torsión mayor de
   3600 se rechazan y Fusion los acepta (B-477).
6. **Extensión** (con carril guía): Perpendicular a la ruta o Extensión completa.
7. **Escala del perfil** (con carril guía): Escala, Estirar o Ninguna.
8. **Orientación:** Perpendicular, Paralela y, en el barrido de sólido, Alineada al eje elegido. B-477 dice que hoy
   aparece una «Alineada» de más: dejá solo lo que tiene Fusion en cada tipo.
9. **Operación:** Cuerpo nuevo, Unir, Cortar, Intersecar y **Componente nuevo** (H-83). En Superficie, el cuerpo de
   superficie.
10. **Plástico:** el mismo comando. Leé en la ayuda si en Plástico el Barrido aplica la regla de plástico o si es igual
    a Sólido, y hacé eso.
11. **Pestaña Análisis:** Ninguno, Cebra, Mapa de curvatura e Isocurvas sobre la previa (reusá `manage_analysis`).

## 3. Casos que tienen que andar (la tabla de pruebas)

Cada caso tiene su test con un **número** (volumen, área o caja envolvente, contra Fusion si hay valor) y
`geo.es_valida`.

| # | Caso |
|---|---|
| 1 | círculo por una línea recta (da un cilindro y se compara con Extruir) |
| 2 | círculo por un arco y por una spline 3D |
| 3 | rectángulo por una ruta con esquinas vivas: en Perpendicular y en Paralela |
| 4 | ruta cerrada (anillo) y el perfil a mitad de la ruta |
| 5 | perfil con agujero y varios perfiles a la vez |
| 6 | Distancia 0,5, 1 y 2, y hacia los dos lados |
| 7 | conicidad −10, 0 y 10; torsión 0, 360 y 3600 o más |
| 8 | ruta + carril guía con Escala, Estirar y Ninguna, y con las dos Extensiones |
| 9 | ruta + superficie guía |
| 10 | barrido de sólido exacto: una fresa por una ruta curva, comparado con Fusion (SOL-8) |
| 11 | ruta con una arista de un cuerpo y con una polilínea de un boceto 3D |
| 12 | unir, cortar e intersecar con un cuerpo existente; componente nuevo |
| 13 | perfil abierto en Superficie (y lo que haga Fusion en Sólido) |
| 14 | ruta de 100 000 mm (B-477: hoy da un mensaje engañoso) |
| 15 | esquina casi plana y esquina en Paralela (hoy dan «sólido inválido» sin explicar) |
| 16 | perfil que se autointerseca al barrer: error claro y no un sólido roto |
| 17 | valores raros: distancia 0 o negativa, vacía, ángulos enormes, ruta de un punto, perfil fuera de la ruta |
| 18 | editar el paso desde el timeline y recalcular tras cambiar una cota del boceto o de la ruta |
| 19 | `edit_feature` con los nombres en inglés de la API (B-477: hoy pide nombres en español) |
| 20 | pedir propiedades físicas y vaciar el resultado justo después: nada se cierra |

Para los valores raros: nada se cierra ni se cuelga. El error va en 1 renglón en español y dice qué cambiar. Nada de
«sólido inválido» sin explicar el motivo.

## 4. Velocidad (prioridad 1)

Medí en Windows, en la PC, antes y después; el informe lleva la tabla.

| Qué | Meta |
|---|---|
| Previa de un barrido de ruta individual | ≤ 0,3 s |
| Previa con carril, superficie guía o torsión | ≤ 1 s |
| Aceptar cualquier caso de la sección 3 | ≤ 2 s |
| Unir sin objetivo con un cuerpo grande (hoy 29 s, B-477) | ≤ 2 s |
| Los casos de 4,1 s y 1,5 s de B-477 | ≤ 1 s |
| Ventana | nunca trabada más que `UMBRALES["bloqueo_ui_ms"]` (`registro_uso/detector.py`); `tests/test_fluidez.py` en verde |

Lo pesado va al trabajador aparte o a Rust si conviene. Toda vía rápida cae sola al camino normal si falla, y lleva un
test sobre un cuerpo ya modificado por un paso anterior (CLAUDE.md, regla de Rust).

## 5. Interfaz (regla 14)

- La tarjeta de la captura de Gerardo hoy muestra 9 filas. Dejá **5 campos visibles como máximo**: Tipo, Perfil,
  Ruta, Orientación y Operación. Lo demás va en «Más opciones»: Selección de cadena, Distancia, Conicidad, Torsión,
  Extensión y Escala. Si Fusion muestra alguno siempre, seguí a Fusion y anotalo.
- Cada tipo muestra solo sus campos (`visible_si=`): el carril, la superficie guía o el cuerpo.
- Asas en la vista para distancia, conicidad y torsión.
- Los textos de las listas, enteros y en español (B-477: «Rail» y textos cortados).
- El error se ve en el dibujo y en 1 renglón. La previa nunca queda en «Calculando…» si ya terminó.

## 6. MCP y CLI (regla 10)

- `sweep` y `create_surface_sweep` suman todo lo nuevo:
  - el tipo de barrido de sólido (`type="solid_body"`, con `body`);
  - la superficie guía;
  - la escala del perfil;
  - distancia hacia los dos lados;
  - `operation="new_component"`;
  - análisis.
- `edit_feature` acepta los mismos nombres en inglés que `sweep` (B-477).
- Nombres en inglés y textos en español. `describe_operation` lo refleja.
- Regenerá la doc: `omnicad tools --markdown --output docs/agentes/herramientas.md`.

## 7. Fases (una por vez, cada una cerrada antes de la siguiente)

| Fase | Qué | Filas que cierra |
|---|---|---|
| 1 | Línea de base: la sección 3 medida, sin cambiar nada | — |
| 2 | Valores que Fusion acepta y los mensajes claros: casos 6, 7, 14, 15, 16, 17 y 19 | B-477 (parte de valores y mensajes) |
| 3 | Lo que falta: superficie guía, escala, extensión, perfiles abiertos, componente nuevo y análisis | H-83 (parte del barrido) |
| 4 | Barrido de sólido exacto | SOL-8 |
| 5 | Velocidad: la tabla de la sección 4 | B-477 (parte de tiempos) |
| 6 | Interfaz y asas: tarjeta de 5 campos, textos y «Alineada» de más | B-477 (parte de la interfaz) |
| 7 | Plástico y repaso final: los 20 casos en Sólido, Plástico y Superficie | — |

**Fuera de este plan:**
- la Tubería (`create_pipe`) y la Bobina;
- B-872 (es de Unir con una superficie B-spline) y B-1620 a B-1625 (el Nervio, la Rosca, el Agujero y la Revolución);
- FU-3 (la cota de ángulo) y GH3 (los nodos).
Si una fase los toca, se anota y no se arregla (regla 3). B-477 se borra recién cuando sus tres partes llegaron a su
meta.

## 8. Verificar y cerrar cada fase

1. Desde `clon/`: `ruff check .` y `../scripts/tests_afectados.py --correr` en verde, con la salida real. Si elige
   más de 15 grupos, los tests de la fase y los de los archivos que importan directo lo que tocaste (regla 4).
2. Si tocó la interfaz:
   - pegá la lista de control de `docs/protocolo_ux.md` con evidencia;
   - una captura en Windows a 100 % de la tarjeta y de las asas, comparada con la de Gerardo (9 filas) y con la de la
     ayuda de Fusion. Decí en 1 línea qué se parece y qué no (regla 20).
3. Seguimiento al día:
   - la fila se borra **solo** si llegó a su meta con su test;
   - una entrada de 300 caracteres como mucho en `PROJECT_LOG.md › Registro`;
   - una línea en `CHANGELOG.md › «No publicada»` por cada cambio que se note (AGENTS.md › «Novedades»).
4. Sin commit y sin push: un parche por fase (`git diff > evidencias/barrido_fase<N>.patch`) y un informe de 10
   líneas:
   - qué cerró;
   - la tabla antes → después;
   - los hallazgos de `ponytail-review`.
5. **Nada queda en Parcial:** la fase termina cuando su meta numérica se cumple. Si llegás al tope (6 iteraciones por
   problema, 3 intentos de prueba distintos), parás. En el Registro anotás qué se probó y qué salió, y en el informe,
   el bloqueo y el próximo paso. La fila sigue abierta hasta llegar a la meta.
