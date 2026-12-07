# Plan: Solevación completa y rápida en Sólido, Plástico y Superficie

Pedido de Gerardo (5/12): revisar, actualizar y mejorar la Solevación. Tiene que resolver **cualquier caso**, ser
**rápida** y no quedar nada en Parcial. Para OpenCode. Este archivo es la especificación: no lleva estados; el estado
vive en `docs/seguimiento/`.

## 0. Antes de empezar (obligatorio)

1. Invocá con la herramienta Skill las skills de [docs/brief.md](brief.md), punto 1: al empezar `plan-then-do`,
   `tool-calling-guard`, `fable-method` y `ponytail`; antes de cerrar cada fase, `ponytail-review`.
2. Leé `AGENTS.md` (recetas A, B y C), [docs/protocolo_ux.md](protocolo_ux.md) y la ayuda de Fusion (regla 6). Son
   la fuente de verdad del comportamiento:
   - `docs/fusion_docs/contenido/fusion-model/loft-reference-8029ab6fc24.md` y `loft-a-solid-body-5f6fd54753a.md`;
   - `docs/fusion_docs/contenido/fusion-patch/loft-reference-surface-0ea20d24a0a.md` y `loft-a-surface-body-ffec479d037.md`;
   - para Plástico: `scripts/fusion_docs.py buscar "plastic loft"` y `"plastic rule"`.
3. **Dónde se trabaja:** el código y los tests, en la VPS, en la copia de la tarea ([coordinacion.md › Tareas en la VPS](coordinacion.md#tareas-en-la-vps)), con `xvfb-run -a` y `nice`. Las medidas en
   ms y las capturas, en la PC con Windows al 100 %. Tests de a uno con `scripts/turno.py`.
4. No instales paquetes. Pruebas con eventos simulados, nunca con el cursor real.
5. Antes de cambiar algo, medí cómo está hoy: cada caso de la sección 3 con su tiempo y su resultado. Esa tabla es la
   línea de base y va en el informe de la fase 1.

## 1. Dónde está el código

| Capa | Archivo |
|---|---|
| Núcleo | `clon/omnicad/nucleo/solidos_crear_solevacion.py` (`solevar`, `_loft`, `_con_condiciones`, auxiliares) y la parte de superficie en `clon/omnicad/nucleo/superficies.py` |
| Timeline | `clon/omnicad/timeline/ops_solido.py` (`OpSolevacion`) y `clon/omnicad/timeline/ops_superficie.py` (`OpSupSolevacion`) |
| API (MCP y CLI) | `loft` en `clon/omnicad/api/herramientas_solido.py` y `create_surface_loft` en `clon/omnicad/api/herramientas_superficie.py` |
| Interfaz | `clon/omnicad/ui/comandos/crear.py` (Sólido y Plástico usan la clave `solevacion`), `clon/omnicad/ui/comandos/superficie.py` (`sup_solevacion`), asas en `clon/omnicad/ui/comandos/asas_extra.py` |
| Tests de hoy | `clon/tests/test_sol09_solevacion.py`, `test_h91_solevacion_condiciones.py`, `test_solevacion_lisa.py`, `test_b170_solevar_linea_central.py`, `test_b173_solevacion_plegada.py`, `test_b431_*`, `test_b451_*`, `test_b1014_*` |

## 2. Lo que tiene que hacer, igual que Fusion

Copiá las opciones y el comportamiento de la ayuda de Fusion (sección 0); acá va el resumen para no olvidar nada:

1. **Perfiles:** perfiles de boceto, caras planas, aristas y cadenas de aristas (con «Selección de cadena»), y un
   **punto** como primer o último perfil. Cualquier cantidad, en cualquier plano, también en planos que se cruzan. Se
   reordenan arrastrando en la lista.
2. **Condiciones de borde** en cada extremo, según lo que se eligió: Libre, Dirección (con ángulo y peso), Tangente
   (con peso), Suave/curvatura (G2) y, en un punto, Agudo o Tangente (con peso). Las mismas en **secciones
   intermedias** cuando Fusion las permite.
3. **Guías:** Carriles (uno o varios) **o** Línea central. La guía puede ser una curva de un boceto 2D, una polilínea
   o spline de un **boceto 3D**, o una arista de un cuerpo (se cruza con B-1056).
4. **Cerrado**, y **perfiles cerrados con esquinas emparejadas**: la persona elige qué vértice de un perfil va con
   cuál del siguiente para controlar la torsión. Hoy no existe.
5. **Peso de despegue, ángulo de despegue y peso de tangencia**, con sus asas en la vista (P-147).
6. **Aristas tangentes:** unir o conservar.
7. **Operación:** Cuerpo nuevo, Unir, Cortar, Intersecar y **Componente nuevo** (H-83). En Superficie, el cuerpo de
   superficie.
8. **Perfiles abiertos:** en Sólido, lo que haga Fusion (B-478 dice que hoy no hace superficie); en Superficie,
   siempre.
9. **Plástico:** el mismo comando. Leé en la ayuda si en el espacio de Plástico la Solevación aplica la regla de
   plástico (espesor, material) o si es idéntica a Sólido, y hacé eso.
10. **Pestaña Análisis:** Ninguno, Cebra, Mapa de curvatura e Isocurvas sobre el resultado de la previa (reusá
    `manage_analysis`).

## 3. Casos que tienen que andar (la tabla de pruebas)

Cada caso tiene su test con un **número** (volumen, área, caja envolvente o desvío contra Fusion) y `geo.es_valida`.
Si Fusion dio un valor (ver B-478, H-122 y B-1077), el resultado queda a menos de 0,5 % de ese valor.

| # | Caso |
|---|---|
| 1 | 2 círculos paralelos de distinto radio |
| 2 | círculo → rectángulo (distinta cantidad de aristas) |
| 3 | 6 perfiles (B-478: hoy da −3 %) |
| 4 | perfiles en planos que se cruzan (P-181) |
| 5 | punto → círculo y círculo → punto, agudo y tangente |
| 6 | línea central recta, curva (B-478: −3 a −5,5 %) y polilínea 3D |
| 7 | 1 carril y 2 carriles |
| 8 | Dirección −30, 0, 30 y 90 grados (90 hoy se rechaza aunque el mensaje dice que entra) |
| 9 | Tangente y Suave contra una cara vecina |
| 10 | pesos 0,2, 1, 5 y 1000 (1000 hoy tarda 8,3 s; Fusion 0,26 s) |
| 11 | cerrado (3 o más perfiles en anillo) |
| 12 | esquinas emparejadas: rectángulo → rectángulo girado 45° sin torsión y con torsión elegida |
| 13 | perfil con agujero (dos lazos) |
| 14 | perfiles de splines con muchos puntos |
| 15 | unir, cortar e intersecar con un cuerpo existente; componente nuevo |
| 16 | perfil abierto en Sólido y en Superficie |
| 17 | orden de perfiles cruzado (hoy se rechaza: hacer lo que haga Fusion) |
| 18 | valores raros: peso −1, 0, vacío, enorme, ángulo 360, perfiles iguales superpuestos, un solo perfil |
| 19 | editar el paso desde el timeline (doble clic, B-465) y recalcular tras cambiar una cota del boceto |
| 20 | pedir propiedades físicas justo después (B-172: nunca se cierra la app) |

Para los valores raros: nada se cierra ni se cuelga. El error va en 1 renglón en español y dice qué cambiar.

## 4. Velocidad (prioridad 1)

Medí en Windows, en la PC, antes y después; el informe lleva la tabla.

| Qué | Meta |
|---|---|
| Previa de 2 a 4 perfiles sin guías | ≤ 0,3 s |
| Previa con 6 perfiles, carriles o línea central | ≤ 1 s |
| Aceptar cualquier caso de la sección 3 | ≤ 2 s |
| Peso 1000 | ≤ 0,5 s |
| Planos que se cruzan (P-181) | sin el análisis de autointersecciones repetido |
| Ventana | nunca trabada más que `UMBRALES["bloqueo_ui_ms"]` (`registro_uso/detector.py`); `tests/test_fluidez.py` en verde |

Si algo pesado se puede pasar a Rust o hacer en el trabajador aparte, va ahí. Toda vía rápida cae sola al camino
normal si falla, y lleva un test sobre un cuerpo ya modificado por un paso anterior (CLAUDE.md, regla de Rust).

## 5. Interfaz (regla 14)

- Una tarjeta para Sólido y Plástico, y otra para Superficie, con 5 campos visibles como máximo:
  1. Perfiles;
  2. Tipo de guía;
  3. Guías;
  4. Condición de los extremos;
  5. Operación.
  Lo demás va en «Más opciones».
- Asas en la vista para ángulo y peso de despegue (P-147). La convención de signos sale de la ayuda de Fusion. Si la
  ayuda no alcanza, **antes de empezar ese paso** pedile a Gerardo una captura de Fusion y no adivines.
- Esquinas emparejadas: se hace clic en un vértice de cada perfil, y la vista une los pares con una línea.
- El error se ve en el dibujo y en 1 renglón. La previa nunca queda en «Calculando…» si ya terminó (B-759).

## 6. MCP y CLI (regla 10)

- `loft` y `create_surface_loft` suman todo lo nuevo:
  - esquinas emparejadas;
  - ángulo y peso de despegue;
  - análisis;
  - `operation="new_component"`;
  - perfiles abiertos.
- Nombres en inglés y textos en español.
- `describe_operation` lo refleja.
- Regenerá la doc: `omnicad tools --markdown --output docs/agentes/herramientas.md`.

## 7. Fases (una por vez, cada una cerrada antes de la siguiente)

| Fase | Qué | Filas que cierra |
|---|---|---|
| 1 | Línea de base: la sección 3 medida, sin cambiar nada | — |
| 2 | Exactitud contra Fusion: 6 perfiles, línea central curva, condiciones combinadas, superficie | B-478, H-122, B-1077 |
| 3 | Lo que falta: esquinas emparejadas, perfiles abiertos, orden cruzado, componente nuevo, análisis | H-83 (parte de solevación) |
| 4 | Velocidad: la tabla de la sección 4 | P-181 y el peso 1000 de B-478 |
| 5 | Interfaz y asas | P-147, B-465, B-759 (la parte de la solevación) |
| 6 | Robustez: valores raros y propiedades después de solevar | B-172 |
| 7 | Plástico y repaso final: los 20 casos en Sólido, Plástico y Superficie | — |

**Fuera de este plan**, porque no son de la Solevación de Fusion:
- RH4 (solevación desarrollable, de Rhino);
- CHA-1 (pestaña solevada, de Chapa);
- B-1014, B-867 y B-1046 (son del Vaciado, aunque usen una solevación).
Si una fase los toca, se anota y no se arregla (regla 3).

## 8. Verificar y cerrar cada fase

1. Desde `clon/`: `ruff check .` y `../scripts/tests_afectados.py --correr` en verde, con la salida real. Si elige
   más de 15 grupos, los tests de la fase y los de los archivos que importan directo lo que tocaste (regla 4).
2. Si tocó la interfaz:
   - pegá la lista de control de `docs/protocolo_ux.md` con evidencia;
   - una captura en Windows a 100 % de cada tarjeta y asa, comparada con Fusion (la captura de la ayuda), diciendo
     en 1 línea qué se parece y qué no (regla 20).
3. Seguimiento al día:
   - la fila se borra **solo** si llegó a su meta con su test;
   - una entrada de 300 caracteres como mucho en `PROJECT_LOG.md › Registro`;
   - una línea en `CHANGELOG.md › «No publicada»` por cada cambio que se note (AGENTS.md › «Novedades»).
4. Sin commit y sin push: un parche por fase (`git diff > evidencias/solevacion_fase<N>.patch`) y un informe de 10
   líneas:
   - qué cerró;
   - la tabla antes → después;
   - los hallazgos de `ponytail-review`.
5. **Nada queda en Parcial:** la fase termina cuando su meta numérica se cumple. Si llegás al tope (6 iteraciones por
   problema, 3 intentos de prueba distintos), parás. En el Registro anotás qué se probó y qué salió, y en el informe,
   el bloqueo y el próximo paso. La fila sigue abierta hasta llegar a la meta.
