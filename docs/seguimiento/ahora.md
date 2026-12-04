# Ahora y Sigue

La única cola de trabajo (plan de reorganización del 2026-11-13). Lo que no está acá no se toma.
Una sesión toma el siguiente de «Sigue» recién cuando cerró el suyo (integrado o devuelto a su lista con una nota).
La columna «Prioridad» de las listas ya no ordena: ordena este archivo. Lo actualiza el coordinador al integrar.

## Ahora

Un ítem por sesión. El cupo (color, sesiones a la vez) no se anota acá: lo mide el coordinador con `get_usage` al cerrar cada ítem (CLAUDE.md › Protocolo de ahorro, punto 2).

| Sesión | Ítem | Qué |
|---|---|---|
| b337-loop (VPS, `~/OmniCAD-B-337b`) | B-337 | Abrir un STEP grande más rápido, en loop |
| VPS «P-10b-f solver…» | B-994 | Arrastrar un vértice de un polígono circunscrito sin cotas lo achica a un punto |
| VPS «B-738 spline…» | B-962 | `es_valida` por partes acepta una booleana pegada rota |
| VPS «B-969 Vaciado…» | B-995 | «LINCES»: al recalcular, el texto da 3 regiones en vez de 15 y la extrusión pierde letras |
| VPS «Herramientas lentas…» | B-972 | Unir lento en «paleta lucia» |

**Del 3 al 5/12 (Gerardo): usar todo el cupo, sin Parcial, todo en main antes del 5/12; foco: velocidad de apertura (B-337, B-914, P-239) y SDK de plugins (P-240).**

## Sigue (en orden)

| # | Ítem | Qué |
|---|---|---|
| 1 | B-738 | Parcial con datos de Fusion de E11 (giros 0/30/60/90°, `~/coordinador/casos/b463/e11_b738_giros.md`): ajustar `escala_manija` a esa dependencia de período 90° (E6 o E1, Opus alto, tras su ítem actual) |
| 2 | PRUEBA-PROY (hecha por E7: B-684, B-685, B-686 a OpenCode) | Probar como usuario los 5 tipos de PROYECTAR del boceto (Proyectar, Intersecar, Incluir geometría 3D, Perfil giratorio, Curva isoparamétrica): mouse simulado y valores raros contra `docs/fusion_docs` (E7, Sonnet medio; cada falla = fila nueva de boceto; antes, OpenCode prepara los tests que falten) |
| 8 | B-840 | Previa de Extruir del logo: 1,120 → 1,065 s en PC al deduplicar la huella de validez. Sigue Parcial: meta ≤ 1 s |

Esperan a E11 en Windows (sin código por ahora): B-48 (caída nativa con la previa en paralelo) y B-172 (sin la pieza original).

**Meta 30/11 (Gerardo, regla 13): app usable.** Fuera de la cola hasta esa fecha (siguen en sus listas): FL-14, P-159, B-405, B-389, P-134 y todo P2 (P-156 sí entra, Gerardo 15/11).

Sin ítem de prioridad 1 libre: caza automática (`scripts/caza/cazar.py tema` sobre bocetos, sólido, superficie y construir) y `scripts/prueba_ui` de las mismas áreas; lo rojo entra con su ID (chat maestro, 14/11). Los P2 del lote de las 19 h (B-471 a B-479, B-481) y los del lote de las 13 h del 15/11 (B-511 a B-515) quedan en bugs.md sin cola; B-516 cerrado (29/11: la bobina Ø200 × 200 sobre el vaciado cónico ya no cuelga).

Hechos y esperando integrar (no ocupan cola): ninguno. Lo integrado va al Registro de `PROJECT_LOG.md`, no acá.
