# Ahora y Sigue

**Gerardo, 10/12:** B-1104, B-1105 y P-422 hechos (aviso nocturno de kernel nuevo). Sigue P-421 (reorganizar los botones desde la cinta).
La única cola de trabajo (plan de reorganización del 2026-11-13). Lo que no está acá no se toma.
Una sesión toma el siguiente de «Sigue» recién cuando cerró el suyo (integrado o devuelto a su lista con una nota).
La columna «Prioridad» de las listas ya no ordena: ordena este archivo. Lo actualiza el coordinador al integrar.

## Ahora

Un ítem por sesión. El cupo (color, sesiones a la vez) no se anota acá: lo mide el coordinador con `get_usage` al cerrar cada ítem (CLAUDE.md › Protocolo de ahorro, punto 2).

| Sesión | Ítem | Qué |
|---|---|---|
| oracle-sdk | SDK pendientes + P-563 | **En main (18/12):** P-563 (SDK 1.79, malla coloreada por campo escalar), B-1295, P-536…P-541, P-544, P-545, P-548, P-562, P-540 (botones flotantes), P-568 (SDK 1.80, `por_fila`; integrado en main de la PC, **push a oracle retenido** hasta decidir P-569) y P-543 (SDK 1.78, Parcial). **Sigue:** P-564, resto de P-543. **Esperan a Gerardo:** P-542 (A acción / B `sdk.nuevo_boceto`) y P-521 (macOS); P-516 (firma de .whl) la hizo la sesión SDK el 19/12 con la opción A, su pantalla (P-579) la hizo la misma sesión el 19/12 |
| sin sesión | B-972 | Unir lento en «paleta lucia»: paso 2 en main sin cambio en la pieza real (Windows); falta descartar vecinos sin mallar la tapa entera |
| e11-componentes | Mover, prueba con mouse real | Probar todo Mover/copiar con mouse real y vistas (sin código); Fusion + B-1072 y Solevación quedan para el final |
| plugin-anotaciones | P-580 | Anotaciones v2: botones Pincel/Resaltador/Flecha/Texto en la cinta, dibujar libre, en un plano o en una cara; SDK 1.83 (normal en el rayo) pasa por Fable; test del rótulo |
| sin sesión | B-1200 + B-1201 | Tarjeta de Mover y cinta con ventana chica: escrito el 13/12, sin commitear ni verificar en `.worktrees/B-1200` (PC); faltan tests y captura de Windows |
| sin sesión | P-268 (VM limpia) | Espera hardware de Gerardo |

## Sigue (en orden)

**17/12:** B-1242, B-1245 y B-1246 + B-1247 en main. B-1257 + B-1259 en main (capturas de Windows miradas).

**19/12 (integrado en `main` local, sin push a GitHub):** P-187 (cerrada), B-1299, B-1050, SOL-24 (Parcial: quedan simetrías, patrones y parciales), B-1261, B-1265, B-1263, B-1303, B-1260, B-1292 y B-1264 (Parcial: queda el contraste de la carpeta del navegador). B-1119 cerrada (Ubuntu 22.04 real en WSL). **Segunda tanda 19/12 (también en `main` local, sin push):** B-1050 (repaso), B-1035, B-1341, B-1057 (Sin verificar), B-1264 (cerrada), B-1342 (fixture de borrados pendientes; test_b409 de 637 a 22 s), P-179 (Lienzo: calibrar, menú, «Mostrar a través»; falta verlo en Windows real), B-1204 (Parcial, causa hallada) y la pila SDK B-1310, B-1325, B-1324, B-1323 (código de seguridad: lo revisa Fable antes del push). Los gemelos de B-1035 quedaron como B-1343. **Tercera tanda 19/12 (también en `main` local, sin push):** B-1343 y B-1345 (los gemelos: Arco 3p, Círculo 3p, Rectángulo, Polígonos, Estrella, Línea desde el punto medio y Arco por centro conservan los clics), F5 (lo que sobra se marca sin apretar F5), B-1302 (cartel de Girar = tarjeta), B-1301 (tríada en vista superior), B-1296, B-1058, B-1252, B-1340, B-981 (vaciado hacia adentro del perno) y, Parcial, B-619d (falta E11), B-411 (solo medida; falta Windows). B-982 cerrada (el Engrosar agudo de un cuerpo cerrado dice la causa). Falta mirar en Windows real: B-1302 (el visor GL no se probó offscreen), F5 y B-1301. **Cuarta tanda 19/12 (también en `main` local, sin push; la revisa un revisor de seguridad antes del push):** pila SDK de `oracle/item/SDK-fable5`: B-1320, B-1300, B-1328, B-1330, B-1332 (cerradas), B-1310 (resto de S2, Parcial), B-1326 y B-1327 (Parcial: N3, N4, N7 de la primera; la segunda falta probarla en Windows), P-516 y P-579 (firma de `.whl` con su pantalla de Firmantes; P-578 cerrada: `trust_plugin_signer` de un agente no escribe), P-76 F0 y F1 (Parcial) y los arreglos de la 5.ª revisión de Fable (M1, S1, S3 a S6).

**Idea 19 (Gerardo, 18/12): Patrones PRO de fábrica** — P-570 (A: plugins de fábrica, B: «Patrón» fuera de la cinta) integrada en `main` local el 18/12, **sin push** (espera el push). Fable la revisó el 18/12 (M1, S1, S2 en parte y S3 arreglados; B-1329 cerrado). Falta: B-1331, B-1333 y P-571 (B-1328, B-1330 y B-1332 cerrados el 19/12).

**Idea 16 (Gerardo, 17/12): bocetos sobre caras curvas** (P-76, cierra P-543), fases F0 a F3 del [plan](../plan_boceto_caras_curvas.md). Entra después de los bugs, Mover y la velocidad (B-337, B-972), antes de los pedidos de SDK. F0 y F1 hechas el 19/12 (P-76 Parcial). Por defecto: se dibuja en hoja plana con vista en vivo sobre la pieza; esfera y forma libre (F4): el mapa y «En cara» de Patrones PRO por API están hechos (19/12, SDK 1.83); falta la interfaz del boceto. Dibujar directo sobre la curva (F5, P-552) va después de F0 a F3.

**Gerardo, 12/12, informe «Cómo mejorar el lienzo y la vista 3D»** (fuera del repo, en el Escritorio): P0 = P-467 (cámara del cubo), P-468 (plano de boceto), P-469 (tarjeta vs medidas); P1 = P-470 a P-475; P2 = P-476 y P-477. Entran después de lo congelado.

**Gerardo, 10/12:** B-1104, B-1105 y P-421 hechos. Sigue P-422 (avisar cuando haya kernel nuevo), después del SDK.

**Gerardo, 10/12: el SDK 3.0 va primero** ([plan](../plugins/SDK_3.0_plan.md)): en main P-401, P-403, P-404, P-407, P-395 (SDK 1.14), P-396 (SDK 1.15), P-406 (SDK 1.16), P-409, P-424, P-425 (SDK 1.19). P-426…P-430 (SDK 1.24) en main desde el 11/12. Después del SDK: P-399 (render, animación, colores y texturas; primero revisar) y después Solevación.

**Auditoría del SDK (Fable, 18/12): H1–H4 (Crítico/Alto de seguridad) primero** — B-1306 (Parcial: motores nativos y prueba en Windows; B-1304, B-1305 y B-1307 integrados en `main` el 18/12), antes de cualquier otro ítem. H5–H14 (B-1308 a B-1317) terminados en `item/B-13xx` e integrados en `main` local el 18/12 (merge de `oracle/item/B-1317`), revisados por Fable el 18/12 (Ship, 0 Must fix, [informe](../auditorias/sdk_revision_fable_2_2026-12-18.md)): auditoría del SDK cerrada; abiertas S1 a S5 (B-1320 con S5, cerrado el 19/12; Nice en B-1326, huérfanos en B-1327); sin push. B-1322 (referencia «operacion» de un paso de corte/unión automático) integrado en `main` local el 18/12. Sobras de esa revisión: B-1318 a B-1321 ([informe](../auditorias/sdk_2026-12-18.md)).

**Gerardo, 7/12: «terminar con todo lo pendiente de la herramienta Solevación».** Lo de la tabla espera a que él diga.


| # | Ítem | Qué |
|---|---|---|
| 3 | B-738 | Parcial: largo automático de la manija al girar (datos de E11 en `~/coordinador/casos/b463/e11_b738_giros.md`) |
| 4 | PRUEBA-PROY (hecha por E7: B-684, B-685, B-686 a OpenCode) | Probar como usuario los 5 tipos de PROYECTAR del boceto (Proyectar, Intersecar, Incluir geometría 3D, Perfil giratorio, Curva isoparamétrica): mouse simulado y valores raros contra `docs/fusion_docs` (E7, Sonnet medio; cada falla = fila nueva de boceto; antes, OpenCode prepara los tests que falten) |
| 16 | B8 | Smart Gizmo (Gerardo 11/12): Mover/copiar con los ejes de la pieza |
| 17 | B7 | Smart Gizmo (Gerardo 11/12): Enganche al arrastrar la tríada |
| 19 | P-436 | Smart Gizmo (Gerardo 11/12): Aviso de choque o contacto al mover |
| 22 | UX-6 (Parcial) | Revisión de UI: hecho en `item/UX-6` Cancelar a la izquierda en todo y Aceptar gris sin selección (SIN_OP sin `mostrar` propio); falta la captura de Windows a 100 % (regla 20) y que Seccion y los análisis sin plano también queden grises |
| 23 | P-496 → P-497 | Modo simple («Diseño C», Gerardo 13/12): tarjeta simple, íconos (Parcial: 8 herramientas del Sólido hechas; falta el resto y P-534); después del SDK probado |
| 24 | P-560 → P-561 | Recorte para impresión 3D (idea 17, Gerardo 17/12): espacios vacíos, sustentabilidad, .shx, aviso de chapa, chapa, cierre. Un ítem por sesión; no es prioridad 1 |
| 99 | B-478 → H-121 → B-1077 → H-122 | **Solevación, la última de la cola (Gerardo, 12/12)**: no se toma hasta terminar todo lo demás |

Esperan a E11 en Windows (sin código por ahora): B-48 (caída nativa con la previa en paralelo).

**Meta 30/11 (Gerardo, regla 13): app usable.** Fuera de la cola hasta esa fecha (siguen en sus listas): FL-14, P-159, B-405, B-389, P-134 y todo P2 (P-156 sí entra, Gerardo 15/11).

Sin ítem de prioridad 1 libre: caza automática (`scripts/caza/cazar.py tema` sobre bocetos, sólido, superficie y construir) y `scripts/prueba_ui` de las mismas áreas; lo rojo entra con su ID (chat maestro, 14/11). Los P2 del lote de las 19 h (B-471 a B-479, B-481) y los del lote de las 13 h del 15/11 (B-511 a B-515) quedan en bugs.md sin cola; B-516 cerrado (29/11: la bobina Ø200 × 200 sobre el vaciado cónico ya no cuelga).

Hechos y esperando integrar (no ocupan cola): ninguno. Lo integrado va al Registro de `PROJECT_LOG.md`, no acá.
