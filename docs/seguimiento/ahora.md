# Ahora y Sigue

La única cola de trabajo (plan de reorganización del 2026-11-13). Lo que no está acá no se toma.
Una sesión toma el siguiente de «Sigue» recién cuando cerró el suyo (integrado o devuelto a su lista con una nota).
La columna «Prioridad» de las listas ya no ordena: ordena este archivo. Lo actualiza el coordinador al integrar.

## Ahora

Un ítem por sesión. El cupo (color, sesiones a la vez) no se anota acá: lo mide el coordinador con `get_usage` al cerrar cada ítem (CLAUDE.md › Protocolo de ahorro, punto 2).

| Sesión | Ítem | Qué |
|---|---|---|
| p268-sdk (worktree P-268) | P-268 | Prioridad 1 · [SDK 2.0 profesional](mejoras.md#p-268--sdk-20-profesional), según el [plan](../plugins/P-268_plan.md). Etapas 0–3c integradas en `main` el 7/12; falta verificar los criterios 1 y 2 en OmniCAD instalado y en máquina limpia sin red, La prueba del novato UX-19 pasó (E11, 8/12: 32 s y 27 s; arreglos en `main`). |
| e4-solev-fusion (PC, Fusion abierto) | B-478 → H-121 → B-1077 | Solevación contra Fusion, uno por uno |
| e5-h83-solevar (worktree H-122) | H-122 | Solevación con línea central y condiciones de borde como Fusion |
| e10-b1072 (worktree B-1072) | B-1072 | Traba tras editar una solevación de superficie |
| OpenCode Sol (VPS) | B-1076 | Vaciado de la tina (círculo → ranura) cortado a los 25 s |
| p404-sin-plugin (worktree P-404) | P-404 | SDK 3.0 · abrir un archivo aunque falte el plugin |
| p411-sin-omnikernel (worktree P-411) | P-411 | Sacar el kernel propio y la sección «Geometría» (pedido de Gerardo, 10/12) |
| p395-eventos (worktree P-395) | P-395 | SDK 3.0 · superposiciones, controles en el visor y comandos de boceto (SDK 1.14) |
| p396-multilenguaje (worktree P-396) | P-396 | SDK 3.0 · protocolo multilenguaje (SDK 1.15) |
| p1104-cinta (worktree B-1104) | B-1104 | El menú de CREAR no tapa la cinta; después B-1105 |
| p407-textos (worktree P-407) | P-407 | Cuadro de Plugins: textos cortos y más prolijo (pedido de Gerardo, 10/12); mostrárselo antes de integrar |

## Sigue (en orden)

**Gerardo, 10/12:** B-1104 y B-1105 en curso. Después, P-421 (reorganizar los botones desde la cinta). P-422 (avisar cuando haya kernel nuevo), después del SDK.

**Gerardo, 10/12: el SDK 3.0 va primero** ([plan](../plugins/SDK_3.0_plan.md)): en main P-401, P-403, P-407 y los eventos de P-395 (SDK 1.13); en curso P-404, el resto de P-395 y P-396; sigue P-406 (después de P-404). Después del SDK: P-399 (render, animación, colores y texturas; primero revisar) y después Solevación.

**Gerardo, 7/12: «terminar con todo lo pendiente de la herramienta Solevación».** Lo de la tabla espera a que él diga.


| # | Ítem | Qué |
|---|---|---|
| 1 | B-337 | Parcial: abrir un STEP grande más rápido |
| 2 | B-972 | Parcial: Unir lento en «paleta lucia» |
| 3 | B-738 | Parcial: largo automático de la manija al girar (datos de E11 en `~/coordinador/casos/b463/e11_b738_giros.md`) |
| 4 | PRUEBA-PROY (hecha por E7: B-684, B-685, B-686 a OpenCode) | Probar como usuario los 5 tipos de PROYECTAR del boceto (Proyectar, Intersecar, Incluir geometría 3D, Perfil giratorio, Curva isoparamétrica): mouse simulado y valores raros contra `docs/fusion_docs` (E7, Sonnet medio; cada falla = fila nueva de boceto; antes, OpenCode prepara los tests que falten) |

Esperan a E11 en Windows (sin código por ahora): B-48 (caída nativa con la previa en paralelo).

**Meta 30/11 (Gerardo, regla 13): app usable.** Fuera de la cola hasta esa fecha (siguen en sus listas): FL-14, P-159, B-405, B-389, P-134 y todo P2 (P-156 sí entra, Gerardo 15/11).

Sin ítem de prioridad 1 libre: caza automática (`scripts/caza/cazar.py tema` sobre bocetos, sólido, superficie y construir) y `scripts/prueba_ui` de las mismas áreas; lo rojo entra con su ID (chat maestro, 14/11). Los P2 del lote de las 19 h (B-471 a B-479, B-481) y los del lote de las 13 h del 15/11 (B-511 a B-515) quedan en bugs.md sin cola; B-516 cerrado (29/11: la bobina Ø200 × 200 sobre el vaciado cónico ya no cuelga).

Hechos y esperando integrar (no ocupan cola): ninguno. Lo integrado va al Registro de `PROJECT_LOG.md`, no acá.
