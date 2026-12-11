# Ahora y Sigue

La única cola de trabajo (plan de reorganización del 2026-11-13). Lo que no está acá no se toma.
Una sesión toma el siguiente de «Sigue» recién cuando cerró el suyo (integrado o devuelto a su lista con una nota).
La columna «Prioridad» de las listas ya no ordena: ordena este archivo. Lo actualiza el coordinador al integrar.

## Ahora

Un ítem por sesión. El cupo (color, sesiones a la vez) no se anota acá: lo mide el coordinador con `get_usage` al cerrar cada ítem (CLAUDE.md › Protocolo de ahorro, punto 2).

| Sesión | Ítem | Qué |
|---|---|---|
| componentes-graves | B-1134 → B-1135 → B-1136 → B-1137 | Los 4 errores graves de componentes (arrancada 11/12) |
| sdk-motor | P-439 → P-441 → P-440 → P-442 | SDK: motor externo y paquete único (arrancada 11/12) |
| sdk-asas | P-443 → P-404 → detalles | SDK: asas y detalles de tarjetas y mensajes (arrancada 11/12) |
| p268-sdk (worktree P-268) | P-268 | Prioridad 1 · [SDK 2.0 profesional](mejoras.md#p-268--sdk-20-profesional), según el [plan](../plugins/P-268_plan.md). Etapas 0–3c integradas en `main` el 7/12; falta verificar los criterios 1 y 2 en OmniCAD instalado y en máquina limpia sin red, La prueba del novato UX-19 pasó (E11, 8/12: 32 s y 27 s; arreglos en `main`). |
| e4-solev-fusion (PC, Fusion abierto) | B-478 → H-121 → B-1077 | Solevación contra Fusion, uno por uno |
| e5-h83-solevar (worktree H-122) | H-122 | Solevación con línea central y condiciones de borde como Fusion |
| e10-b1072 (worktree B-1072) | B-1072 | Traba tras editar una solevación de superficie |
| sin sesión (VPS fuera de uso) | B-1076 | Vaciado de la tina (círculo → ranura) cortado a los 25 s |

## Sigue (en orden)

**Gerardo, 10/12:** B-1104 y B-1105 hechos. Sigue P-421 (reorganizar los botones desde la cinta). P-422 (avisar cuando haya kernel nuevo), después del SDK.

**Gerardo, 10/12: el SDK 3.0 va primero** ([plan](../plugins/SDK_3.0_plan.md)): en main P-401, P-403, P-404, P-407, P-395 (SDK 1.14), P-396 (SDK 1.15), P-406 (SDK 1.16), P-409, P-424, P-425 (SDK 1.19). P-426…P-430 (SDK 1.24) en main desde el 11/12. Después del SDK: P-399 (render, animación, colores y texturas; primero revisar) y después Solevación.

**Gerardo, 7/12: «terminar con todo lo pendiente de la herramienta Solevación».** Lo de la tabla espera a que él diga.


| # | Ítem | Qué |
|---|---|---|
| 1 | B-337 | Parcial: abrir un STEP grande más rápido |
| 2 | B-972 | Parcial: Unir lento en «paleta lucia» |
| 3 | B-738 | Parcial: largo automático de la manija al girar (datos de E11 en `~/coordinador/casos/b463/e11_b738_giros.md`) |
| 4 | PRUEBA-PROY (hecha por E7: B-684, B-685, B-686 a OpenCode) | Probar como usuario los 5 tipos de PROYECTAR del boceto (Proyectar, Intersecar, Incluir geometría 3D, Perfil giratorio, Curva isoparamétrica): mouse simulado y valores raros contra `docs/fusion_docs` (E7, Sonnet medio; cada falla = fila nueva de boceto; antes, OpenCode prepara los tests que falten) |
| 5 | B-1117 | Smart Gizmo (Gerardo 11/12): Mover/copiar: los anillos giran por otro eje al combinar giros |
| 6 | B-1134 | Componentes (revisión 11/12): Capturar posición mueve el doble a los hijos |
| 7 | B-1135, B-1139, B-1140 | Componentes (revisión 11/12): el componente activo: lo nuevo no sigue a la unión, «Padre» miente y borrar suelta todo |
| 8 | B-1136 | Componentes (revisión 11/12): «Activar componente» no aparece en la ventana |
| 9 | B-1137 | Componentes (revisión 11/12): renombrar no se ve hasta recalcular |
| 10 | B-1138, B-1145 | Componentes (revisión 11/12): «Fijar» no anda con todos los componentes; una sola función que los cree |
| 11 | B-1141, B-1142 | Componentes (revisión 11/12): copias a la raíz; «Uniones de animación» sin todos los movimientos |
| 12 | B-1143, B-1144, B-1146, B-1147, B-1148 | Componentes (revisión 11/12): arreglos chicos (los «Sin verificar», primero reproducir) |
| 13 | P-444 | Componentes (revisión 11/12): velocidad con muchos componentes |
| 14 | P-433 | Smart Gizmo (Gerardo 11/12): Centros de cara, arista y círculo como puntos de Mover/copiar |
| 15 | P-434 | Smart Gizmo (Gerardo 11/12): Centro de un hueco no circular |
| 16 | B8 | Smart Gizmo (Gerardo 11/12): Mover/copiar con los ejes de la pieza |
| 17 | B7 | Smart Gizmo (Gerardo 11/12): Enganche al arrastrar la tríada |
| 18 | P-435 | Smart Gizmo (Gerardo 11/12): Guías punteadas y medidas en vivo |
| 19 | P-436 | Smart Gizmo (Gerardo 11/12): Aviso de choque o contacto al mover |
| 20 | P-437 | Smart Gizmo (Gerardo 11/12): Simetría y ejes principales |
| 21 | P-438 | Smart Gizmo (Gerardo 11/12): Repartir piezas y apoyar en cualquier plano |
| 22 | P-439 | SDK, límites para plugins (Gerardo 11/12): Unir y cortar desde un motor externo |
| 23 | P-440 | SDK, límites para plugins (Gerardo 11/12): Motor externo persistente y previa rápida |
| 24 | P-441 | SDK, límites para plugins (Gerardo 11/12): Geometría exacta hacia el motor externo |
| 25 | P-442 | SDK, límites para plugins (Gerardo 11/12): Un solo paquete instalable |
| 26 | P-443 | SDK, límites para plugins (Gerardo 11/12): Asas que siguen la pieza y enganchan |
| 27 | ASM-21 | Componentes (revisión 11/12): abrir un .f3d conserva los componentes |
| 28 | ASM-22 | Componentes (revisión 11/12): exportar STEP con componentes y nombres |
| 29 | ASM-23 | Componentes (revisión 11/12): insertar un diseño sin aplanarlo |
| 30 | ASM-18 | Componentes (revisión 11/12): «Crear componentes a partir de cuerpos»: uno por cuerpo |
| 31 | P-445 | Componentes (revisión 11/12): marcar «(anclado)» en el Navegador |

Esperan a E11 en Windows (sin código por ahora): B-48 (caída nativa con la previa en paralelo).

**Meta 30/11 (Gerardo, regla 13): app usable.** Fuera de la cola hasta esa fecha (siguen en sus listas): FL-14, P-159, B-405, B-389, P-134 y todo P2 (P-156 sí entra, Gerardo 15/11).

Sin ítem de prioridad 1 libre: caza automática (`scripts/caza/cazar.py tema` sobre bocetos, sólido, superficie y construir) y `scripts/prueba_ui` de las mismas áreas; lo rojo entra con su ID (chat maestro, 14/11). Los P2 del lote de las 19 h (B-471 a B-479, B-481) y los del lote de las 13 h del 15/11 (B-511 a B-515) quedan en bugs.md sin cola; B-516 cerrado (29/11: la bobina Ø200 × 200 sobre el vaciado cónico ya no cuelga).

Hechos y esperando integrar (no ocupan cola): ninguno. Lo integrado va al Registro de `PROJECT_LOG.md`, no acá.
