# Plan: Bobina completa y rápida en Sólido y Superficie

Pedido de Gerardo (5/12, con captura de la tarjeta): la Bobina tiene que resolver **cualquier caso**, ser **rápida**,
usar **todas sus opciones** y que todo funcione. No queda nada en Parcial. Para OpenCode. Este archivo es la
especificación: no lleva estados; el estado vive en `docs/seguimiento/`.

## 0. Antes de empezar (obligatorio)

1. Invocá con la herramienta Skill las skills de [docs/brief.md](brief.md), punto 1: al empezar `plan-then-do`,
   `tool-calling-guard`, `fable-method` y `ponytail`; antes de cerrar cada fase, `ponytail-review`.
2. Leé `AGENTS.md` (recetas A, B y C), [docs/protocolo_ux.md](protocolo_ux.md) y la ayuda de Fusion (regla 6):
   - `docs/fusion_docs/contenido/fusion-model/coil-reference-solid-db98011c409.md` y
     `create-a-solid-coil-633e7761d5e.md`;
   - `docs/fusion_docs/contenido/fusion-patch/coil-reference-surface-814f1010547.md` y
     `create-a-primitive-coil-f8275cc4d36.md`.
3. **Dónde se trabaja:** el código y los tests, en la VPS, en la copia de la tarea ([coordinacion.md › Tareas en la VPS](coordinacion.md#tareas-en-la-vps)), con `xvfb-run -a` y `nice`. Las medidas en
   ms y las capturas, en la PC con Windows al 100 %. Tests de a uno con `scripts/turno.py`.
4. No instales paquetes. Pruebas con eventos simulados, nunca con el cursor real.
5. Antes de cambiar nada, medí cómo está hoy cada caso de la sección 3 (tiempo y resultado): es la línea de base.

## 1. Dónde está el código

| Capa | Archivo |
|---|---|
| Núcleo | `clon/omnicad/nucleo/solidos_crear_bobina_tuberia.py`; la de superficie, en `clon/omnicad/nucleo/superficies.py` |
| Timeline | sus operaciones en `clon/omnicad/timeline/ops_solido.py` y `ops_superficie.py` |
| API (MCP y CLI) | `create_coil` en `clon/omnicad/api/herramientas_solido_extra.py:79` y `create_surface_coil` en `clon/omnicad/api/herramientas_superficie.py:650` |
| Interfaz | `clon/omnicad/ui/comandos/crear.py` y `clon/omnicad/ui/comandos/superficie.py` |
| Malla de la vista | el mallado de tubos largos (P-226) y su respaldo (B-516) |
| Tests de hoy | `clon/tests/test_b391_bobina.py`, `test_b516_bobina_grande.py` y `test_bobina_espiral.py` |

## 2. Lo que tiene que hacer, igual que Fusion

1. **Plano o cara plana** donde se apoya, y el centro elegido en la vista.
2. **Tipo:** Revolución y altura, Revolución y paso, Altura y paso, y **Espiral** (plana, sin ángulo).
3. **Giro:** horario o antihorario.
4. **Diámetro, Revoluciones, Altura, Paso y Ángulo** (cónica). En cada tipo se muestran solo los que usa.
5. **Sección:** Circular, Cuadrada, Triangular (externa) y Triangular (interna).
6. **Posición de la sección:** Adentro, En el centro o Afuera del diámetro.
7. **Tamaño de la sección.**
8. **Operación:** Cuerpo nuevo, Unir, Cortar e Intersecar, con «Objetos a cortar» (selección automática o los
   cuerpos elegidos), y Componente nuevo si Fusion lo tiene. En Superficie, el cuerpo de superficie.
9. **Uso típico que tiene que salir bien:** un resorte, y una **rosca** cortada en un cilindro con sección triangular
   interna, con el paso justo para que las vueltas no se toquen.

## 3. Casos que tienen que andar (la tabla de pruebas)

Cada caso tiene su test con un **número** (volumen, largo del alambre o caja envolvente, contra la fórmula o contra
Fusion) y `geo.es_valida`.

| # | Caso |
|---|---|
| 1 | los 4 tipos con valores de fábrica |
| 2 | giro horario y antihorario |
| 3 | las 4 secciones en las 3 posiciones |
| 4 | ángulo −20, 0 y 20 (cónica) |
| 5 | paso menor que la sección: Fusion avisa o se autointerseca; hacé lo que hace Fusion, nunca un sólido roto |
| 6 | 0,5 vueltas, 1 vuelta y 200 vueltas |
| 7 | bobina grande, un alambre de 1,5 m (B-516 y P-226): la malla de la vista ≤ 40 mil triángulos y sin caras oscuras (B-945) |
| 8 | cortar una rosca en un cilindro y unir un resorte a una placa |
| 9 | sobre una cara plana de un cuerpo inclinado |
| 10 | bobina de superficie: las mismas opciones y Aceptar sin trabar la ventana (B-1041 cerrada el 22/12: 0,12–0,15 s en Windows) |
| 11 | valores raros: diámetro 0 o negativo, vacío o enorme; 0 vueltas; sección más grande que el diámetro; paso 0 |
| 12 | editar desde el timeline y recalcular tras cambiar un parámetro del que dependa |
| 13 | pedir propiedades, empalmar o exportar STL el resultado justo después: nada se cierra |

Para los valores raros: nada se cierra ni se cuelga. El error va en 1 renglón en español y dice qué cambiar.

## 4. Velocidad, interfaz y MCP

- **Velocidad**, medida en Windows antes y después:
  - previa de 5 vueltas ≤ 0,3 s;
  - previa de 200 vueltas ≤ 1,5 s;
  - Aceptar ≤ 2 s;
  - la bobina de superficie no traba la ventana más que `UMBRALES["bloqueo_ui_ms"]` (B-1041);
  - `tests/test_fluidez.py` en verde.
- **Interfaz** (regla 14):
  - La tarjeta de la captura hoy muestra 11 filas. Dejá **5 campos visibles como máximo**: Plano, Tipo, Diámetro,
    Sección y Operación. Lo demás va en «Más opciones»: Giro, Revoluciones, Altura, Paso, Ángulo, Posición y Tamaño
    de la sección. Si Fusion muestra alguno siempre, seguí a Fusion y anotalo.
  - Cada tipo muestra solo sus campos (`visible_si=`).
  - Las secciones, con un ícono que muestra la forma.
  - Asas para el diámetro y la altura.
  - El error se ve en el dibujo y en 1 renglón.
- **MCP y CLI** (regla 10): `create_coil` y `create_surface_coil` con las mismas opciones (giro, posición, objetos a
  cortar), nombres en inglés y textos en español. `edit_feature` acepta los mismos nombres. Regenerá la doc.

## 5. Fases y cierre

| Fase | Qué | Filas que cierra |
|---|---|---|
| 1 | Línea de base | — |
| 2 | Geometría y opciones: casos 1 a 6, 8 y 9 | — |
| 3 | Malla de la vista de bobinas grandes (caso 7) | P-234 y B-945 |
| 4 | Superficie y velocidad (caso 10 y la tabla de velocidad) | B-1041 |
| 5 | Valores raros y robustez: casos 11 a 13 | — |
| 6 | Interfaz y asas | — |
| 7 | Repaso: los 13 casos en Sólido y en Superficie | — |

**Fuera de este plan:** la Tubería y la Rosca (tienen su propio comando).

En cada fase:
1. Desde `clon/`: `ruff check .` y `../scripts/tests_afectados.py --correr` en verde, con la salida real. Si elige
   más de 15 grupos, los tests de la fase y los de los archivos que importan directo lo que tocaste (regla 4).
2. Si tocó la interfaz: la lista de control de `docs/protocolo_ux.md` con evidencia, y una captura en Windows a 100 %
   comparada con la de Gerardo (11 filas) y con la de la ayuda de Fusion. Decí en 1 línea qué se parece y qué no.
3. Seguimiento al día:
   - la fila se borra **solo** si llegó a su meta;
   - una entrada de 300 caracteres como mucho en el Registro de `PROJECT_LOG.md`;
   - una línea en `CHANGELOG.md` › «No publicada».
4. Sin commit y sin push: un parche por fase (`evidencias/bobina_fase<N>.patch`) y un informe de 10 líneas con la
   tabla antes → después y los hallazgos de `ponytail-review`.
5. **Nada queda en Parcial:** al tope (6 iteraciones por problema, 3 intentos distintos) parás. Anotás qué se probó en
   el Registro y la fila sigue abierta hasta llegar a la meta.
