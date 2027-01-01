# Índice de la documentación

Mapa de todos los documentos del proyecto: uno por línea, con qué hay en cada uno.
Al agregar, mover o borrar un documento se actualiza este índice en el mismo commit.

## Estado del proyecto

| Documento | Qué tiene |
|---|---|
| [seguimiento/README.md](seguimiento/README.md) | Método: dónde se anota cada cosa y cómo se borra al resolverse |
| [seguimiento/bugs.md](seguimiento/bugs.md) | Bugs pendientes, verificados contra el código |
| [seguimiento/preparado/](seguimiento/preparado/README.md) | Bugs preparados para Opus: repro, ayuda de Fusion y archivo sospechoso |
| [seguimiento/agenda.md](seguimiento/agenda.md) | Tareas que Gerardo programa para una fecha (AG-n) |
| [seguimiento/faltantes.md](seguimiento/faltantes.md) | Funciones pendientes (todavía no existen) |
| [seguimiento/mejoras.md](seguimiento/mejoras.md) | Mejoras pendientes de lo que ya existe: rendimiento, interfaz, instalador |
| [seguimiento/ideas_gerardo.md](seguimiento/ideas_gerardo.md) | Registro de ideas de Gerardo en revisión (chat «IDEAS OMINCAD»): estado y veredicto de cada una antes de pasarla al chat maestro |
| [seguimiento/despues.md](seguimiento/despues.md) | Prioridad 2 congelada (render, animación, simulación, malla, plástico, dibujo, IA, escaneo, extensiones…): no se toma sin que Gerardo la descongele |
| [seguimiento/preparado/](seguimiento/preparado/) | Fichas de preparación de un bug para otra sesión: repro, ayuda de Fusion y archivo:línea sospechoso, sin arreglo |
| Página de seguimiento (Artifact) | Vista web de bugs, faltantes, mejoras, lo último resuelto y los prompts para agentes; se refresca con `scripts/seguimiento_json.py` (pasos en `CLAUDE.md`). No es fuente de verdad |
| [../PROJECT_LOG.md](../PROJECT_LOG.md) | Bitácora: estado en una tabla, registro de cada tarea y lecciones aprendidas |
| [historial/](historial/) | Registro histórico de tareas de PROJECT_LOG.md, archivado por mes, [lecciones archivadas](historial/lecciones_archivo.md) y [la VPS de Google](historial/vps_google_2026.md), fuera de uso y [pruebas nocturnas ya verdes](historial/prueba_nocturna_verde_2026-11.md) |
| [../CHANGELOG.md](../CHANGELOG.md) | Cambios de cada versión publicada |

## Para programar

| Documento | Qué tiene |
|---|---|
| [../AGENTS.md](../AGENTS.md) | Manual para agentes: reglas, mapa de carpetas, cómo verificar, recetas A, B y C |
| [../CONTRIBUTING.md](../CONTRIBUTING.md) | Cómo contribuir |
| [arquitectura.md](arquitectura.md) | Capas de la app, flujo de datos y motores de geometría |
| [guia_comandos.md](guia_comandos.md) | Cómo se agrega un comando de diseño |
| [grafo.md](grafo.md) | Grafo de nodos (programación visual sin ventana) |
| [boceto_organizacion.md](boceto_organizacion.md) | Organización del boceto: categorías, grupos, visible / bloqueado / en perfiles, aislar, solver, API y cómo sumar un tipo de objeto |
| [registro_uso.md](registro_uso.md) | Registro local optativo de uso: privacidad, activación, archivos, detector, herramientas e informe |
| [f3d_formato.md](f3d_formato.md) | Archivos `.f3d` de Fusion: qué se lee (cuerpos, ocultos, bocetos, tabla del historial), qué no y la evidencia de por qué; rendimiento medido de BINCHA |
| [../clon/rust/README.md](../clon/rust/README.md) | Módulo Rust del render: compilar y probar |
| [../instalador/README.md](../instalador/README.md) | Cómo se arman el instalador de Windows y el AppImage |
| [../SECURITY.md](../SECURITY.md) | Cómo reportar una vulnerabilidad |

## Para agentes de IA (MCP y CLI)

| Documento | Qué tiene |
|---|---|
| [agentes/README.md](agentes/README.md) | Punto de entrada |
| [agentes/conectar.md](agentes/conectar.md) | Conectar cada cliente al MCP |
| [agentes/cli.md](agentes/cli.md) | La CLI `omnicad` |
| [agentes/puente.md](agentes/puente.md) | Modo en vivo con la ventana abierta |
| [agentes/guia_diseno.md](agentes/guia_diseno.md) | Dónde está la guía de diseño (`clon/omnicad/api/guia/`) |
| [agentes/herramientas.md](agentes/herramientas.md) | Lista de herramientas. **Generado**: `omnicad tools --markdown` |
| [../ejemplos/agentes/README.md](../ejemplos/agentes/README.md) | Ejemplos ejecutables |
| [../.claude/skills/omnicad/SKILL.md](../.claude/skills/omnicad/SKILL.md) | Skill `omnicad` que instala `omnicad setup` |
| [plugins/README.md](plugins/README.md) | Cómo hacer plugins: herramientas, operaciones paramétricas, tarjetas, paneles, eventos, preferencias y paquetes; ejemplos en [../clon/tests/plugins_prueba/](../clon/tests/plugins_prueba/) |
| [plugins/SDK_3.0_plan.md](plugins/SDK_3.0_plan.md) | Plan del SDK 3.0 por ítems (P-391 a P-397): selección universal, asas para plugins, catálogo único, protocolo multilenguaje; qué se posterga. |
| [plugins/mapa_limitaciones_sdk.md](plugins/mapa_limitaciones_sdk.md) | Mapa de limitaciones del SDK 1.39: qué paredes encuentran 12 tipos de plugin, qué ya existe sin documentar, topes y paridad con la app; orden recomendado. |
| [plugins/SDK_2.1_prueba_novato.md](plugins/SDK_2.1_prueba_novato.md) | Prueba del novato del SDK 2.1 (tarjetas de plugins nativos al 100 y 150 %): resultado por ítem, fallas y lista UX. |
| [plugins/P-274_verificacion.md](plugins/P-274_verificacion.md) | Verificación pendiente de datos científicos JSON/CSV y lista UX. |
| [plugins/P-271_verificacion.md](plugins/P-271_verificacion.md) | Pruebas de aislamiento real (Linux y LPAC de Windows, P-290) y lista UX. |
| [plugins/P-269_verificacion.md](plugins/P-269_verificacion.md) | Firma del publicador, verificación pendiente y lista UX. |
| [plugins/P-279_verificacion.md](plugins/P-279_verificacion.md) | Historial persistente y recuperación; pruebas y lista UX. |
| [plugins/P-276_verificacion.md](plugins/P-276_verificacion.md) | Diagnóstico y autopruebas de motores; pruebas y lista UX. |
| [plugins/P-283_verificacion.md](plugins/P-283_verificacion.md) | Visualización científica, pruebas y lista UX. |
| [plugins/P-284_verificacion.md](plugins/P-284_verificacion.md) | GPU CUDA opcional, vuelta a CPU, convivencia con el historial y lista UX. |
| [plugins/P-275_verificacion.md](plugins/P-275_verificacion.md) | Verificación de formatos científicos, geometría y lista UX de P-275. |
| [plugins/SDK_2.1_plan.md](plugins/SDK_2.1_plan.md) | SDK 2.1: auditoría, 16 ítems en orden, reparto ChatGPT/Claude y encargo de P-273 |
| [plugins/P-268_plan.md](plugins/P-268_plan.md) | Plan por etapas del SDK 2.0 (`.omplugin` con motores nativos); [plugins/P-268_avance.md](plugins/P-268_avance.md), avance previo de ChatGPT |
| [../.claude/skills/omnicad-plugins/SKILL.md](../.claude/skills/omnicad-plugins/SKILL.md) | Skill `omnicad-plugins` que instala `omnicad setup`: hacer, empaquetar, instalar y correr plugins |
| [../.claude/skills/omnicad-lazy/SKILL.md](../.claude/skills/omnicad-lazy/SKILL.md) | Skill `omnicad-lazy` que instala `omnicad setup`: trampas comunes y `control.py` (PASS/FAIL) para modelos chicos o gratis |
| [../.claude/skills/omnicad-test/SKILL.md](../.claude/skills/omnicad-test/SKILL.md) | Skill `omnicad-test`: probar el programa y anotar lo que falla en `seguimiento/` (Claude Code y OpenCode la leen del repo) |

## Documentación externa local

| Ruta | Qué tiene |
|---|---|
| [fusion_docs/](fusion_docs/LEEME.txt) | **Recurso indispensable.** Documentación oficial completa de Fusion 360 con imágenes (3473 artículos distintos en 24 carpetas; SUPERFICIE está en `fusion-patch`, el boceto en `fusion-sketch`). Se consulta antes de corregir un bug o agregar un faltante. No se sube a git (4,4 GB). Buscar con `scripts/fusion_docs.py buscar <palabras>` (índice de texto completo); árbol oficial por libro en `fusion_docs/indice/<carpeta>.md`; tabla pestaña → carpeta en `CLAUDE.md` |

## Planes

| Documento | Qué tiene |
|---|---|
| [vision.md](vision.md) | Norte del proyecto (Gerardo, 10/12): una app que cada usuario arma a su medida, sin descuidar la base |
| [plan_mcp_cli.md](plan_mcp_cli.md) | Plan de la capa para agentes (paquetes A–L) |
| [coordinacion.md](coordinacion.md) | Procedimientos de coordinación movidos de `CLAUDE.md` (dónde se trabaja, página de seguimiento, prueba como usuario, ayuda de Fusion, loop por fases, caza, contexto, modelos, memoria de la PC); `brief.md`: plantilla de brief |
| [chatgpt/PROMPT_MAESTRO_OMNICAD.md](chatgpt/PROMPT_MAESTRO_OMNICAD.md) | Prompt maestro y reglas permanentes para trabajar OmniCAD desde un proyecto de ChatGPT conectado a GitHub (rama `trabajo/*`, nunca `main`) |
| [brief.md](brief.md) | Plantilla fija de brief a una sesión o a OpenCode (skills, Fusion, informe); el brief solo nombra ID, archivo y «seguí docs/brief.md» |
| [seguimiento/secciones.md](seguimiento/secciones.md) | Qué sesión toma cada sección de la app; una sola tabla y sus reglas |
| [seguimiento/ahora.md](seguimiento/ahora.md) | La única cola de trabajo: «Ahora» (uno por sesión) y «Sigue» (lo que viene, en orden) |
| [plan_fluidez.md](plan_fluidez.md) | Plan de fluidez (2026-11-13): que la ventana nunca se congele; paquetes F0–F11 (filas FL-*) |
| [plan_boceto_perfecto.md](plan_boceto_perfecto.md) | Plan integral de Boceto y Restricciones (2026-11-19): quién hace qué y cuándo está listo |
| [protocolo_ux.md](protocolo_ux.md) | Reglas UX-1…UX-20 y lista de control de toda interfaz de OmniCAD (obligatorio desde 2026-11-20) |
| [DESIGN.md](DESIGN.md) · [PRODUCT.md](PRODUCT.md) | Sistema de diseño e identidad del producto (tokens, tono y anti-referencias; sesión impeccable 2026-12-15) |
| [plan_ux.md](plan_ux.md) | Plan UX por fases F0–F5 (no ejecutar hasta el OK de Gerardo) |
| [plan_rust.md](plan_rust.md) | Qué pasa a Rust (R1–R13) y arreglos de Python (P1–P24) |
| [plan_cpp.md](plan_cpp.md) | Qué pasa a C++ (C1–C5) |
| [plan_boceto_organizar.md](plan_boceto_organizar.md) | Organización, agrupación y manipulación de objetos en Boceto (prompt maestro de Gerardo); se borra al terminarla |
| [plan_velocidad_tests.md](plan_velocidad_tests.md) | Pruebas y procesos más rápidos: medir, suite en paralelo, tests por impacto, humo sin cursor real (A–G) |
| [viewcube.md](viewcube.md) | ViewCube: tabla «zona → qué hace» (26 vistas, triángulos, flechas de rodar, casita, menú ▽, animación) y su API |
| [plan_caza_errores.md](plan_caza_errores.md) | Programa que busca errores solo (`scripts/caza/`): capas, jueces automáticos, comandos y cómo quedó |
| [plan_celosias.md](plan_celosias.md) | Celosía (P-263): un solo comando con Voronoi, Voronoi orgánico, Gyroid, Schwarz P, Diamond, Spinodoid, Delaunay y Honeycomb |
| [plan_ia2.md](plan_ia2.md) | IA-2: proveedores por API con streaming y razonamiento de Claude (para OpenCode) |
| [plan_plugins.md](plan_plugins.md) | Arreglos de plugins: B-954, B-956, B-938, B-968 y B-1012 (para OpenCode) |
| [plan_plugin_uniones.md](plan_plugin_uniones.md) | Plan del plugin «Cortar y unir»: una tarjeta (corte, tipo, ancho, profundidad, holgura) y conectores imprimibles sin soportes (solo plan) |
| [plan_boceto_caras_curvas.md](plan_boceto_caras_curvas.md) | Boceto sobre caras curvas (P-76, cierra P-543): hoja tangente + mapa hoja ↔ cara en cilindro, cono y extrusión; fases F0–F4 con lo medido |
| [plan_recorte_impresion_3d.md](plan_recorte_impresion_3d.md) | Quitar lo que no sirve para impresión 3D, fase 1 (idea 17): espacios de cinta vacíos, sustentabilidad, fuentes .shx y chapa metálica; orden R1–R6 y condiciones sin huecos en la UI y sin dañar el código |
| [auditorias/p561_reglas_a_cambiar.md](auditorias/p561_reglas_a_cambiar.md) | P-561: la única línea de `CLAUDE.md` que nombra chapa (prioridad 2) y por qué `AGENTS.md` no cambia; qué menciones de chapa quedan a propósito |
| [plan_b1056.md](plan_b1056.md) | B-1056: dibujar en 3D enganchado a cualquier punto del modelo y Solevación con guía, como Fusion (para OpenCode) |
| [plan_solevacion.md](plan_solevacion.md) | Solevación completa y rápida en Sólido, Plástico y Superficie, como Fusion (para OpenCode) |
| [plan_barrido.md](plan_barrido.md) | Barrido completo y rápido en Sólido, Plástico y Superficie, como Fusion (para OpenCode) |
| [plan_nervio.md](plan_nervio.md) | Nervio completo y rápido en Sólido y Plástico, como Fusion (para OpenCode) |
| [plan_red.md](plan_red.md) | Red completa y rápida en Sólido y Plástico, después del Nervio (para OpenCode) |
| [plan_bobina.md](plan_bobina.md) | Bobina completa y rápida en Sólido y Superficie, como Fusion (para OpenCode) |
| [plan_navegador_tipos.md](plan_navegador_tipos.md) | El Navegador distingue sólidos, superficies y mallas, como Fusion (para OpenCode) |
| [plan_reconstruir_solido.md](plan_reconstruir_solido.md) | De una malla a una pieza paramétrica (RI-1–RI-6, F10, F11) |
| [plan_escaneo_celular.md](plan_escaneo_celular.md) | Escanear una pieza con el celular (ESC-1–ESC-7) |
| [plan_texto_vectores.md](plan_texto_vectores.md) | Plan de texto y vectores |
| [plan_boceto.md](plan_boceto.md) | Plan por fases para llevar el boceto al nivel de Fusion (auditoría 2026-10-23) |
| [plan_iconos.md](plan_iconos.md) | Plan de íconos, hecho el 2026-10-26: timeline con ícono propio por paso, insignias, gramática visual medida y tema en vivo; con el resultado de la prueba como usuario |
| [plan_asistente_ia.md](plan_asistente_ia.md) | Plan del Asistente IA: chat dentro de la app que diseña con el usuario, por API o con su suscripción (IA-1–IA-8) |

## Especificación de faltantes (brechas)

Describen cada función de otro programa que queremos tener. Lo que falta de cada ID está en
[seguimiento/faltantes.md](seguimiento/faltantes.md); si un ID no figura allá, ya está resuelto.

| Documento | IDs |
|---|---|
| [brechas_fusion.md](brechas_fusion.md) | Fusion 360 |
| [brechas_texto_curva.md](brechas_texto_curva.md) | Texto en curva: B-132–B-137, TXT-8 y TXT-9, con prompt |
| [brechas_superficie.md](brechas_superficie.md) | SUP-27–SUP-31: SUPERFICIE contra capturas de Fusion, con prompt |
| [brechas_ensamblar.md](brechas_ensamblar.md) | ASM-17–ASM-20: ENSAMBLAR contra capturas de Fusion; los toma la [auditoría de ENSAMBLAR](auditoria_ensamblar.md) |
| [brechas_animacion.md](brechas_animacion.md) | ANI-1–ANI-5: ANIMACIÓN contra capturas de Fusion, con prompt |
| [brechas_extensiones.md](brechas_extensiones.md) | PLA-1–PLA-14 y EXT-1–EXT-4: plástico y extensiones contra capturas de Fusion, con prompt |
| [brechas_parametros.md](brechas_parametros.md) | PAR-1–PAR-11: Parámetros contra Fusion |
| [brechas_aspecto.md](brechas_aspecto.md) | Aspecto, materiales y colores contra Fusion; el video de la placa del 2026-11-05 (B-198–B-202, H-72–H-76) |
| [brechas_gizmos.md](brechas_gizmos.md) | H-60 (cerrado el 2026-11-02): asas que se vean y se entiendan |
| [brechas_previa_aislada.md](brechas_previa_aislada.md) | B-155 y RS-X6: error oculto y demora de la vista previa aparte |
| [brechas_inspeccionar.md](brechas_inspeccionar.md) | Especificación de INSPECCIONAR contra capturas de Fusion (resuelta, ver su auditoría) |
| [brechas_construir.md](brechas_construir.md) | CON-1–CON-8: CONSTRUIR contra capturas de Fusion |
| [brechas_proyeccion.md](brechas_proyeccion.md) | Proyectar/Incluir del boceto contra la ayuda de Fusion (B-119, B-203, B-204, H-77 a H-80) |
| [brechas_herramientas_solido.md](brechas_herramientas_solido.md) | CAP-1–CAP-14: herramientas de SÓLIDO contra capturas de Fusion |
| [brechas_freecad.md](brechas_freecad.md) | F1–F23 |
| [brechas_mcp.md](brechas_mcp.md) | MCP-0a–MCP-94: especificación de las herramientas para agentes (todas hechas; B-80 cerrado) |
| [brechas_solidcraft.md](brechas_solidcraft.md) | SC1–SC17 |

## Referencia (sin tocar desde el 2026-10-20)

Brechas de programas que se usan solo de inspiración, hoy en `docs/referencia/`. Las filas pendientes están en [seguimiento/despues.md](seguimiento/despues.md) o en las listas activas.

| Documento | Qué tiene |
|---|---|
| [brechas_plasticity.md](referencia/brechas_plasticity.md) | PL1–PL13 |
| [brechas_blender.md](referencia/brechas_blender.md) | B1–B19 (no confundir con los bugs B-n) |
| [brechas_rhino.md](referencia/brechas_rhino.md) | RH1–RH22 |
| [brechas_grasshopper.md](referencia/brechas_grasshopper.md) | GH1–GH12 |
| [brechas_keyshot.md](referencia/brechas_keyshot.md) | KS1–KS15 |
| [brechas_vray.md](referencia/brechas_vray.md) | VR1–VR13 |
| [brechas_cad_libres.md](referencia/brechas_cad_libres.md) | CL1–CL8 |

## Informes (fotos de un momento: no se actualizan)

| Documento | Qué tiene |
|---|---|
| [auditorias/](auditorias/) | Auditoría total del 2026-10-14 (cuatro informes: [audit-report](auditorias/audit-report-2026-10-14.md), [pipeline-review](auditorias/pipeline-review-2026-10-14.md), [uar-loop](auditorias/uar-loop-2026-10-14.md), [ultimate-audit-review](auditorias/ultimate-audit-review-2026-10-14.md)) y [fluidez del 2026-10-28](auditorias/fluidez-2026-10-28.md) (por qué la extrusión interactiva se ve a saltos; mediciones y plan) |
| [auditorias/auditoria_seguimiento_2026-12-26.md](auditorias/auditoria_seguimiento_2026-12-26.md) | Veredicto de las 779 filas del seguimiento (resueltas, sin integrar, vigentes, ya no válidas), niveles y orden propuesto; el detalle por fila está en el `.tsv` de al lado |
| [auditorias/organizacion_2026-12-22.md](auditorias/organizacion_2026-12-22.md) | Cómo está organizado el trabajo (sesiones, coordinación, cola, reglas, servidor y ciclo de entrega): 26 hallazgos con evidencia, capacidad medida, reparto propuesto y plan ORG-1 a ORG-20, más lo que pide el «sí» de Gerardo |
| [auditorias/previa-comandos-2026-10-28.md](auditorias/previa-comandos-2026-10-28.md) | Costo de las previas de Empalme, Chaflán, Cortar, Unir, Intersecar, Vaciado y patrones: 32 casos, 96 corridas, kernel/teselado/dibujo y límites; banco reproducible sin arreglos de producción |
| [auditorias/previa-asincrona-2026-10-29.md](auditorias/previa-asincrona-2026-10-29.md) | Previa en proceso aparte para Empalme, Chaflán, booleanas, patrones y Vaciado: cuadros, asas y latencia hasta el sólido exacto por comando, y la causa del «piso» del Vaciado (P-55). |
| [auditorias/render_animacion_2026-12-12.md](auditorias/render_animacion_2026-12-12.md) | Auditoría de render, animación, aspectos y texturas contra Fusion (P-399): qué anda, qué falla y las filas B-1183 y P-482 a P-485. |
| [auditorias/recorte_impresion_3d_2026-12-17.md](auditorias/recorte_impresion_3d_2026-12-17.md) | Qué quitar para enfocar la app en impresión 3D (idea 17): temas, tamaño, dependencias y riesgos; nada borrado todavía |
| [auditorias/review_sdk2_2026-12-10.md](auditorias/review_sdk2_2026-12-10.md) | Review del SDK de plugins 2.0 (Opus, ponytail-audit): 7 hallazgos con evidencia y lo que no se verificó; filas B-1087 a B-1093 |
| [auditorias/sdk_2026-12-18.md](auditorias/sdk_2026-12-18.md) | Auditoría del SDK de plugins 1.79 (Fable): 14 hallazgos (1 Crítico, 3 Altos de seguridad) con archivo:línea, lo bien resuelto y lo que falta probar; filas B-1304 a B-1317 |
| [auditorias/sdk_revision_fable_B1304-1307_2026-12-18.md](auditorias/sdk_revision_fable_B1304-1307_2026-12-18.md) | Revisión de Fable de los arreglos B-1304 a B-1307: 4 Must (M1 a M4), 7 Should y 7 Nice con casos reproducibles; lo que sigue abierto quedó en B-1318 a B-1321 |
| [auditorias/sdk_revision_fable_2_2026-12-18.md](auditorias/sdk_revision_fable_2_2026-12-18.md) | Segunda revisión de Fable del SDK (arreglos y B-1308 a B-1317): Ship, 0 Must fix; M1 a M4 cerrados, B-1310 vuelve a Parcial (S1) y quedan S2 a S5, 8 Nice y los plugins huérfanos; filas B-1310 y B-1323 a B-1327 |
| [auditorias/sdk_revision_fable_3_fabrica_2026-12-18.md](auditorias/sdk_revision_fable_3_fabrica_2026-12-18.md) | Tercera revisión de Fable (P-570, plugins de fábrica y «Patrón» oculto): 1 Must (M1) y 6 Should; arreglados M1, S1, S3 y S5 y la mitad de S2; filas B-1330 a B-1332 y P-571 |
| [auditorias/sdk_revision_fable_4_2026-12-19.md](auditorias/sdk_revision_fable_4_2026-12-19.md) | Cuarta revisión de Fable (SDK 1.81 / P-573, pila B-1310, B-1323, B-1324, B-1325 y lienzo P-179): Ship, 0 Must; S1 primero en la cola (`simplify_stroke` cuelga 159 s); B-1310 sigue Parcial (S2); 3 Should más y 8 Nice |
| [auditorias/sdk_revision_fable_5_2026-12-19.md](auditorias/sdk_revision_fable_5_2026-12-19.md) | Quinta revisión de Fable (pila P-516 firma de ruedas, B-1320…B-1332, P-76 F1): 0 Must de seguridad; M1 `map_to_face` sin clasificar; S1 publicador sin firmar, S3 `_vigilar_padre`, S5 ancla sin validar, S6 `.sig` grande; se arregla en `item/SDK-fable5` antes de integrar. |
| [auditorias/inspeccionar_2026-11-01.md](auditorias/inspeccionar_2026-11-01.md) | Las 15 herramientas de INSPECCIONAR probadas como persona: antes y después con mediciones, comparación con Fusion por panel y fuentes de los factores de CO₂ |
| [auditorias/patrones-solidos-2026-10-31.md](auditorias/patrones-solidos-2026-10-31.md) | Patrón rectangular, circular, en trayectoria, en puntos y Multitransformación: qué dice la ayuda de Fusion, matriz por herramienta (problema, evidencia, causa, corrección, prueba, pendiente) y las filas PAT-1 a PAT-6 del seguimiento |
| [auditorias/reparacion_boceto_2026-12.md](auditorias/reparacion_boceto_2026-12.md) | Registro vivo de la reparación de los 132 hallazgos (H1 a H132) de la auditoría de Boceto: estado, causa, test y commit de cada uno; se actualiza hasta cerrarlos |
| [auditorias/deshabilitar_2026-11-16.md](auditorias/deshabilitar_2026-11-16.md) | P-169 (2): candidatos a «No disponible» (regla 16): lo que ya está en gris sin motivo y lo activo que falla, con motivo de 1 renglón e ID; lo descartado y por qué |
| [auditorias/auditoria_patrones_2026-11-16.md](auditorias/auditoria_patrones_2026-11-16.md) | P-168: Patrón rectangular y circular contra Fusion en Boceto, Sólido, Superficie, Ensamblar, Chapa y Plástico: tabla entorno × opción, valores raros, 1000 copias, ventana chica, Ctrl+Z y lo que necesita mouse real |
| [auditorias/avance_seleccion_2026-11-12.md](auditorias/avance_seleccion_2026-11-12.md) | Cómo avanza la selección entre campos en cada comando de OmniCAD contra la ayuda de Fusion (qué clic se suma, cuál cambia de rol) y la prueba en la ventana; origen de B-339, B-340 y P-138 |
| [auditorias/asas_y_paneles_2026-11-12.md](auditorias/asas_y_paneles_2026-11-12.md) | Si los problemas de Extruir (topes del asa, operación por defecto, forma del gizmo del ángulo, campos escondidos) pasan en otras 22 herramientas, con la prueba en la ventana; origen de B-345, B-346, P-141 y P-142 |
| [auditorias/revision_pre_version_2026-11-12.md](auditorias/revision_pre_version_2026-11-12.md) | Revisión de las 31 fusiones del 2026-11-12 antes de la versión (workflow con juez por hallazgo); origen de B-349 a B-361 |
| [auditorias/desfase_boceto_2026-10-31.md](auditorias/desfase_boceto_2026-10-31.md) | Matriz de equivalencia del Desfase del boceto contra Fusion (31 filas, con su evidencia: video, ayuda, código, pruebas) y lo que no se pudo verificar |
| [auditorias/boceto_crear_modificar_inventario.md](auditorias/boceto_crear_modificar_inventario.md) | Inventario de los 55 comandos de CREAR y MODIFICAR del boceto, comparación con Fusion y hallazgos (fase 1 de la [auditoría de CREAR y MODIFICAR](auditoria_boceto_crear_modificar.md)) |
| [auditorias/boceto_crear_modificar_referencia.md](auditorias/boceto_crear_modificar_referencia.md) | Diferencias reales de CREAR y MODIFICAR del boceto contra la ayuda de Fusion 360 y de SOLIDWORKS (fase 2 de la misma auditoría) |
| [auditorias/restricciones_inventario_2026-11-06.md](auditorias/restricciones_inventario_2026-11-06.md) | Inventario de las 16 restricciones y 7 cotas del boceto (fase A de la [auditoría de restricciones](auditoria_restricciones.md)): entidades, ecuación del solver, GDL, botón, herramienta MCP, comparación con Fusion y sospechas a verificar |
| [auditorias/ui_paneles_2026-10-31.md](auditorias/ui_paneles_2026-10-31.md) | Paneles de herramienta: sistema común (cabecera por modo, jerarquía «Más opciones», selección legible, ancho fijo, mensajes tipados), matriz de los 148 comandos y 16 diálogos (antes/después, verificación) y límites; filas `UI-2` y `UI-6` del seguimiento (las demás `UI-n` ya se resolvieron) |
| [auditorias/rust-pipeline-2026-10-31.md](auditorias/rust-pipeline-2026-10-31.md) | Pipeline de rendimiento: qué pasa a Rust y qué no, estado de los planes anteriores, mediciones de hoy (proyectos de 292 pasos, `.f3d`, mallas, rayos, boceto), fases, permisos y pruebas de aceptación (filas `RS-X*`) |
| [auditoria_extruir.md](auditoria_extruir.md) | Extruir en SÓLIDO, SUPERFICIE, PLÁSTICO, CHAPA, FORMA y MCP/CLI contra la ayuda de Fusion: matriz por opción, bugs hallados (B-205, B-206, B-207, B-197) con su informe de arreglos (B-206 quedó en Parcial), faltantes (H-81 a H-85) y mejoras (H-86, H-87) |
| [auditoria_restricciones.md](auditoria_restricciones.md) | Auditoría y corrección de todo el sistema de restricciones del boceto (B-223: Coincidente con el origen no mueve la geometría); corridas de los agentes e informe final (completo: H-106 y B-231 cerrados el 2026-11-12) |
| [auditoria_boceto_crear_modificar.md](auditoria_boceto_crear_modificar.md) | Auditoría y reparación de todos los comandos de CREAR y MODIFICAR del boceto contra Fusion y SOLIDWORKS; arranca después de la de restricciones |
| [auditoria_revolucion_barrido_solevacion.md](auditoria_revolucion_barrido_solevacion.md) | Revolución, Barrido y Solevación en todos los espacios contra la ayuda de Fusion: matriz, bugs (B-208 a B-212), faltantes (H-88 a H-91) y mejoras (H-92 a H-94) |
| [auditoria_nervio_red_repujado.md](auditoria_nervio_red_repujado.md) | Nervio, Red y Repujado en todos los espacios contra la ayuda de Fusion: matriz, bugs (B-213 a B-217), faltantes (H-95 a H-97) y mejoras (H-98 a H-100) |
| [auditoria_herramientas_3d.md](auditoria_herramientas_3d.md) | Auditoría y reparación de Agujero, Rosca, primitivas, Bobina, Tubería, Engranaje, Eje, Patrón, Simetría, Engrosar, Llenado de contorno, Sólido delimitador y Volumen de fluido en todos los espacios, contra la ayuda de Fusion. Solo el prompt guardado: se hace otro día (agenda AG-2). |
| [auditoria_renderizar.md](auditoria_renderizar.md) | Auditoría, reparación y mejora de todo el espacio RENDERIZAR (interfaz, materiales, escena, cámara, render en el lienzo y final, galería, exportación, API) contra la ayuda de Fusion. Solo el prompt guardado: se hace otro día (agenda AG-3). |
| [auditoria_modificar.md](auditoria_modificar.md) | Auditoría, reparación y paridad de las 27 herramientas de MODIFICAR (Pulsar/tirar a Lista de materiales) en SÓLIDO, SUPERFICIE, PLÁSTICO, CHAPA, MALLA y ENSAMBLAR, contra la ayuda de Fusion. Solo el prompt guardado: se hace otro día (agenda AG-4). |
| [auditoria_mensajes_paneles.md](auditoria_mensajes_paneles.md) | P-158: auditoría de los mensajes de los paneles de Bocetos y Sólido (los acortados y los que pasan de 45 caracteres); lo hace cumplir `tests/test_p158_mensajes_cortos.py` |
| [auditoria_ensamblar.md](auditoria_ensamblar.md) | Auditoría, reparación y paridad del sistema ENSAMBLAR (componentes, uniones, solver, movimiento, contactos y estudio de movimiento) en todos los espacios, contra la ayuda de Fusion. Solo el prompt guardado: se hace otro día (agenda AG-5). |
| [auditoria_insertar.md](auditoria_insertar.md) | Auditoría, reparación y paridad de la sección INSERTAR (Calcomanía, Lienzo, SVG, Vectorizar imagen, DXF, malla, STEP, fijador, Duplicar con uniones, componente y derivación) en todos los espacios, contra la ayuda de Fusion. Solo el prompt guardado: se hace otro día (agenda AG-6). |
| [auditoria_construir.md](auditoria_construir.md) | Auditoría, reparación y paridad del sistema CONSTRUIR (SCU y los 19 planos, ejes y puntos de construcción) en todos los espacios, contra la ayuda de Fusion. Solo el prompt guardado: se hace otro día (agenda AG-7). |
| [auditoria_tiempos.md](auditoria_tiempos.md) | Auditoría de tiempos de toda la app: banco de tiempos de cada herramienta, latencia en la ventana, ranking y arreglos (pedido de Gerardo tras el video de Extruir). Prompt guardado (agenda AG-8). |
| [apariencia_materiales.md](apariencia_materiales.md) | Rediseño de color, aspecto, material físico y texturas: maqueta de la interfaz primero (fase 0), después seis fases. Prompt guardado (agenda AG-9). |
| [prompt_b271.md](prompt_b271.md) | Prompt para que un agente arregle B-271 (Parámetros toca un árbol ya borrado) y deje reporte en `evidencias/manual/`. |
| [auditorias/porton_auditoria.md](auditorias/porton_auditoria.md) | Portón de cierre de toda auditoría: matriz de combinaciones, ventana, pieza real, juez independiente y cerrar la clase de cada bug |
| [modelos_gratis.md](modelos_gratis.md) | Modelos gratis de Cline, OpenCode, Kiro, Qoder, Kilo y CodeBuddy: cuáles responden, cuáles sirven para OmniCAD y cómo repetir la prueba |
| [modelos_opencode_vps.md](modelos_opencode_vps.md) | Prueba (2026-11-11) de 40 modelos de OpenCode — histórica: la VPS dejó de usarse el 2026-11-23; cuáles responden, tiempos, código y para qué sirve cada uno |
| [arreglos_qwen.md](arreglos_qwen.md) | Arreglos con Qwen3.8-Flash en OpenCode: por qué el prompt es así, tandas de dos bugs con gemelos y tests obligatorios, prompt e informes |
| [corrida_nocturna_2026-11-05.md](corrida_nocturna_2026-11-05.md) | Corrida nocturna: Qwen (Qoder) en las tandas de `arreglos_qwen.md` y Sol (OpenCode, rama aparte) en la geometría difícil; plan, uso de tokens e informe de la mañana |
| [auditorias/informe_tortura_2026-10-17.md](auditorias/informe_tortura_2026-10-17.md) | Prueba de tortura del reductor y bugs T-01 a T-18 |
| [auditorias/asas_2026-11-01.md](auditorias/asas_2026-11-01.md) | Asas de 35 comandos en 4 vistas, antes y después: largo visible de las flechas y cajas de valor sobre las asas; Análisis de sección con la tríada |
| [auditorias/construir_2026-11-01.md](auditorias/construir_2026-11-01.md) | Las 20 herramientas de CONSTRUIR en la ventana, antes y después, contra las capturas de Fusion |
| [auditorias/rendimiento_2026-11-26.md](auditorias/rendimiento_2026-11-26.md) | Auditoría de rendimiento medida en la PC (uso real, bancos, boceto, previa, mallado, booleanas, abrir) y plan P0/P1/P2 con ítems REN-01 a REN-27; continúa a `plan_fluidez.md` |
| [auditorias/render_2026-12-31.md](auditorias/render_2026-12-31.md) | Auditoría del espacio Render (ventana, API y CLI, con mouse en Windows): 11 fallas y 12 mejoras o faltantes, con su prueba |
| [auditorias/asistente_2026-12-31.md](auditorias/asistente_2026-12-31.md) | Auditoría del Asistente de IA: cada control del panel, los programas de IA en una PC limpia (Linux y Windows), 12 fallas (B-2535 a B-2546), 6 mejoras (P-675 a P-680) y la propuesta de ventana flotante con IA, modelo y esfuerzo a mano |
| [auditorias/barra_vista_2026-12-31.md](auditorias/barra_vista_2026-12-31.md) | Auditoría de la barra de vista: qué hace cada botón y opción, tabla dejar / juntar / sacar y la muestra «antes y después» ([barra_vista_2026-12-31_muestra.html](auditorias/barra_vista_2026-12-31_muestra.html)) |
| [auditorias/limpieza_filas_2026-12-31.md](auditorias/limpieza_filas_2026-12-31.md) | Limpieza de las filas de nivel 2 y 3 de `bugs.md`: 361 revisadas, 9 sacadas con su prueba, qué mirar |
| [auditorias/plugins_2026-12-31.md](auditorias/plugins_2026-12-31.md) | Auditoría de los 5 plugins de fábrica usados como una persona (MCP/CLI y ventana de Linux): 35 fallas (B-2547 a B-2581) y 24 mejoras (P-681 a P-704), con capturas en `auditorias/plugins_2026-12-31/` |
| [auditorias/mover_2026-12-31.md](auditorias/mover_2026-12-31.md) | Revisión de Mover/copiar y de todo lo que desplaza piezas, usado como una persona: 3 fallas (B-2582 a B-2584), 6 mejoras (P-705 a P-710) y la propuesta «Mover fácil» con su muestra para aprobar |
| [auditorias/mover_facil_2026-12-31.md](auditorias/mover_facil_2026-12-31.md) | Auditoría de «Mover fácil» con el video de Gerardo: dónde se trabó y por qué, 5 fallas (B-2597 a B-2601) y una propuesta para girar (P-735) |
| [auditorias/modificar_2026-12-31.md](auditorias/modificar_2026-12-31.md) | Auditoría de Empalme, Vaciado, Combinar y Dividir cuerpo (API, ventana, mouse real en Windows, esfuerzo y tiempos): 12 fallas (B-2585 a B-2596), 3 faltantes y 3 mejoras para impresión 3D |
| [auditorias/prueba_nocturna_2026-10-31.md](auditorias/prueba_nocturna_2026-10-31.md) | Todo lo que falta probar sobre el código final y en qué orden correrlo de noche (se borra a medida que queda verde). Script: `scripts/cierre_completo.sh` |
| [novedades/](novedades/) | Novedades mensuales de Fusion, Blender y Rhino. **Generado**: `scripts/novedades.py` |
| [diseno/](diseno/), [img/](img/) | Imágenes de referencia y del README |
