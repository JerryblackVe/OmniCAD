# Ahora y Sigue

**Gerardo, 10/12:** B-1104, B-1105 y P-422 hechos (aviso nocturno de kernel nuevo). Sigue P-421 (reorganizar los botones desde la cinta).
La única cola de trabajo (plan de reorganización del 2026-11-13). Lo que no está acá no se toma.
Una sesión toma el siguiente de «Sigue» recién cuando cerró el suyo (integrado o devuelto a su lista con una nota).
La columna «Prioridad» de las listas ya no ordena: ordena este archivo. Lo actualiza el coordinador al integrar.

## Ahora

Un ítem por sesión. El cupo (color, sesiones a la vez) no se anota acá: lo mide el coordinador con `get_usage` al cerrar cada ítem (CLAUDE.md › Protocolo de ahorro, punto 2).

| Sesión | Ítem | Qué |
|---|---|---|
| sdk-asas | B-1257 + B-1259 | Cajas de valor de las asas: esquivar copias de la previa y el `Relleno` de plugins (servidor de Oracle) |
| sdk-motor | B-1266 | Una vista lenta mata al plugin aislado (Oracle) |
| sdk-resto | B-337 | Velocidad: abrir más rápido un STEP grande (Oracle) |
| oracle-prueba | B-1253 | `suppress_feature` de un tubo dentro de un componente falla (sesión SSH en Oracle; B-1249 cerrado como repetido) |
| componentes-graves | B-972 | Unir lento en «paleta lucia»: primera mejora en main; falta descartar vecinos sin mallar la tapa entera (Oracle) |
| e11-componentes | Mover, prueba con mouse real | Probar todo Mover/copiar con mouse real y vistas (sin código); Fusion + B-1072 y Solevación quedan para el final |
| sin sesión | P-268 (VM limpia), B-1119 (Ubuntu 22.04) | Esperan hardware de Gerardo |

## Sigue (en orden)

**17/12:** B-1242, B-1245 y B-1246 + B-1247 en main. B-1257 + B-1259 hechos en `item/B-1257` (servidor de Oracle), sin integrar: el chat maestro mira la captura de Windows.

**Idea 16 (Gerardo, 17/12): bocetos sobre caras curvas** (P-76, cierra P-543), fases F0 a F3 del [plan](../plan_boceto_caras_curvas.md). Entra después de los bugs, Mover y la velocidad (B-337, B-972), antes de los pedidos de SDK. Por defecto: se dibuja en hoja plana con vista en vivo sobre la pieza; esfera y forma libre (F4) al final. Dibujar directo sobre la curva (F5, P-552) va después de F0 a F3.

**Gerardo, 12/12, informe «Cómo mejorar el lienzo y la vista 3D»** (fuera del repo, en el Escritorio): P0 = P-467 (cámara del cubo), P-468 (plano de boceto), P-469 (tarjeta vs medidas); P1 = P-470 a P-475; P2 = P-476 y P-477. Entran después de lo congelado.

**Gerardo, 10/12:** B-1104, B-1105 y P-421 hechos. Sigue P-422 (avisar cuando haya kernel nuevo), después del SDK.

**Gerardo, 10/12: el SDK 3.0 va primero** ([plan](../plugins/SDK_3.0_plan.md)): en main P-401, P-403, P-404, P-407, P-395 (SDK 1.14), P-396 (SDK 1.15), P-406 (SDK 1.16), P-409, P-424, P-425 (SDK 1.19). P-426…P-430 (SDK 1.24) en main desde el 11/12. Después del SDK: P-399 (render, animación, colores y texturas; primero revisar) y después Solevación.

**Gerardo, 7/12: «terminar con todo lo pendiente de la herramienta Solevación».** Lo de la tabla espera a que él diga.


| # | Ítem | Qué |
|---|---|---|
| 0 | B-1189 a B-1194 | Refinar Mover (Gerardo, 13/12, mouse real): gizmo al centro, puntos de giro por vista, preferencias, cilindro, no mover al definir giro, previa más tenue. Tras B-1257 |
| 3 | B-738 | Parcial: largo automático de la manija al girar (datos de E11 en `~/coordinador/casos/b463/e11_b738_giros.md`) |
| 4 | PRUEBA-PROY (hecha por E7: B-684, B-685, B-686 a OpenCode) | Probar como usuario los 5 tipos de PROYECTAR del boceto (Proyectar, Intersecar, Incluir geometría 3D, Perfil giratorio, Curva isoparamétrica): mouse simulado y valores raros contra `docs/fusion_docs` (E7, Sonnet medio; cada falla = fila nueva de boceto; antes, OpenCode prepara los tests que falten) |
| 16 | B8 | Smart Gizmo (Gerardo 11/12): Mover/copiar con los ejes de la pieza |
| 17 | B7 | Smart Gizmo (Gerardo 11/12): Enganche al arrastrar la tríada |
| 19 | P-436 | Smart Gizmo (Gerardo 11/12): Aviso de choque o contacto al mover |
| 20 | B-1172 + B-1187 | Revisión de UI (Gerardo 13/12, detrás del SDK): Aceptar sin editar borra atajos y cinta; Exportar/Importar sin selector (se arreglan juntos) |
| 21 | B-1174 + B-1176 + B-1177 | Revisión de UI: página Atajos (filtro, «Volver al de fábrica», mensajes de choque) |
| 22 | B-1178, B-1175, B-1180, B-1181, UX-6, H-123 a H-125 | Revisión de UI: Aceptar sin selección, Cancelar tras Aplicar, ayuda en Alto contraste, accesibilidad. B-1173 y B-1179 los decide Gerardo |
| 23 | P-495 → P-496 → P-497 | Modo simple («Diseño C», Gerardo 13/12): nombres cotidianos, tarjeta simple, íconos; después del SDK probado |
| 99 | B-478 → H-121 → B-1077 → H-122 | **Solevación, la última de la cola (Gerardo, 12/12)**: no se toma hasta terminar todo lo demás |

Esperan a E11 en Windows (sin código por ahora): B-48 (caída nativa con la previa en paralelo).

**Meta 30/11 (Gerardo, regla 13): app usable.** Fuera de la cola hasta esa fecha (siguen en sus listas): FL-14, P-159, B-405, B-389, P-134 y todo P2 (P-156 sí entra, Gerardo 15/11).

Sin ítem de prioridad 1 libre: caza automática (`scripts/caza/cazar.py tema` sobre bocetos, sólido, superficie y construir) y `scripts/prueba_ui` de las mismas áreas; lo rojo entra con su ID (chat maestro, 14/11). Los P2 del lote de las 19 h (B-471 a B-479, B-481) y los del lote de las 13 h del 15/11 (B-511 a B-515) quedan en bugs.md sin cola; B-516 cerrado (29/11: la bobina Ø200 × 200 sobre el vaciado cónico ya no cuelga).

Hechos y esperando integrar (no ocupan cola): ninguno. Lo integrado va al Registro de `PROJECT_LOG.md`, no acá.
