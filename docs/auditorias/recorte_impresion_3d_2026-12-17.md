# Auditoría de recorte: enfoque solo impresión 3D (2026-12-17)

Solo lectura. No se tocó código ni se corrió nada. Todo es lista para que Gerardo decida; **no se borra nada ahora**.
Base medida: paquete `clon/omnicad` = 462 archivos `.py`, 213 534 líneas; 514 herramientas MCP/CLI (`@herramienta`); 114 tipos de operación del timeline (`timeline/ops_*.py`); `clon/tests` = 1 197 archivos, ~9 436 tests, ~194 000 líneas; `docs/seguimiento/` = 399 filas con ID.

**Cómo leer los números.** Líneas = `wc -l` de los archivos que viven solo para ese tema. Tests = archivos cuyo NOMBRE es del tema (se borran enteros) y, aparte, los que «solo lo mencionan» (hay que editarlos, no borrarlos). Filas de seguimiento = búsqueda por palabra clave: **aproximado** (un mismo ID cae en varios temas; p. ej. P-196). Lo que no pude comprobar dice **NO VERIFICADO**.

Evidencia previa: `CLAUDE.md` ya deja «render, animación, simulación, malla, plástico, chapa, dibujo y el resto» como **prioridad 2**. Una excepción: **malla** está en esa lista y sirve a impresión (ver sección 3).

---

## 1) Tabla resumen

| Tema | Veredicto | Tamaño (src · herramientas MCP · tests · cinta · seguimiento) | Por qué | Riesgo al quitarlo |
|---|---|---|---|---|
| Espacios de la cinta sin código: DISEÑO GENERATIVO, SIMULACIÓN, FABRICACIÓN, ELECTRÓNICA | **QUITAR** | 4 cadenas en `ui/cinta_datos.py:210`; 0 líneas de código detrás; ~4 filas (CF-13, CF-14, P-25i…) | `ui/cinta.py:490` los deja apagados; no hay FEM ni fluidos en el código | Nulo |
| Sustentabilidad / huella de carbono | **QUITAR** | 411 líneas (3 archivos) · 2 tools · 1 comando · sin archivo de test propio (solo una sección de `tests/test_inspeccionar_fusion.py`) · 1 ítem en INSPECCIONAR · ~4 filas | Es de otra industria; nadie lo importa | Muy bajo (usa `leer/escribir_biblioteca_json` de `chapa.py:14`: mudar antes) |
| Dibujo (planos 2D, vistas, cotas, globos, tablas, hoja) | **QUITAR** | ≈4 760 líneas (6 archivos) · 18 tools · 4 archivos de test (55 tests) · espacio DIBUJO · ~21 filas | Planos para taller; no sirve para imprimir | Bajo |
| Exportar SVG de líneas ocultas (`export_hidden_line_svg`) | **QUITAR** (va con Dibujo) | 1 tool en `api/herramientas_vectores.py` | Depende de `nucleo/dibujo` | Bajo |
| Animación / storyboards / explosión / exportar GIF | **QUITAR** | ≈2 360 líneas (3 archivos) · 15 tools · 3 archivos de test (≈46 tests) · espacio ANIMACIÓN · ~23 filas | Presentación, no impresión | Bajo-medio: `ui/visor3d.py:1384` usa 2 funciones de ahí |
| Chapa metálica (pestaña, dobladillo, plegar, patrón plano, DXF) | **QUITAR** | ≈3 470 líneas (4 archivos) · 17+1 tools · 8 tipos de operación · 3 archivos de test (46 tests) + ~13 que lo mencionan (~130 tests) · pestaña CHAPA (14 ítems) · ~7 filas | Industria de corte y plegado | **Medio-alto**: helpers compartidos y ejemplo del programa (sección 2) |
| Ventana RENDERIZAR (trazado de rayos, entornos, cámara de render) | **REVISAR** (quitar la ventana; mantener el rasterizador) | `ui/render.py` 2 251 + `api/herramientas_render.py` 292 · 5 tools · ≈10 archivos de test (≈85 tests) · ~15 filas | La ventana de render no sirve; pero `render_cpu.py` es núcleo (23 importadores) | Medio |
| Apariencias / calcomanías / veta de madera | **REVISAR** (partir) | ≈3 590 líneas (8 archivos) · ~8 tools · ≈12 archivos de test (≈159 tests) · ~14 filas | Se queda el color por cuerpo y la densidad; sobran calcomanías, veta, entornos | Medio |
| Reglas de plástico de inyección (asignar/administrar reglas) | **REVISAR** (partir) | `nucleo/plastico.py` 122 + `ui/comandos/plastico.py` 258 + `api/herramientas_plastico.py` 135 · 4 tools · 3 archivos de test (22 tests) · pestaña PLÁSTICO (13 ítems) · ~6 filas | Saliente, grampa, labio, apoyo y consejos de espesor SÍ sirven; las reglas de molde no | Bajo-medio: `timeline/operaciones.py:84-104` |
| Grafo / programación visual | **REVISAR** (inclino a QUITAR) | `grafo/` 2 303 + `ops_grafo.py` 113 + `api/herramientas_grafo.py` 367 = ≈2 780 líneas · 3 tools · 1 tipo de operación · 2 archivos de test (47 tests) · `docs/grafo.md` 212 · `ejemplos/agentes/grilla_cajas.grafo.json` · ~2 filas | Sin ventana (solo MCP/CLI); lo cubren `execute_code`, macros y plugins | Medio (un tipo de operación guardado en archivos) |
| Importar `.f3d` de Fusion | **REVISAR** (inclino a MANTENER) | ≈3 000 líneas (`f3d_nativo/bocetos/escena/historial`, `zstd_puro`, `puente_fusion`, `sab`, `nucleo/acis_occ.py`, `integraciones/fusion` 334, `rust/src/zstd.rs` 95) · 1 tool (`inspect_f3d`) · 14 archivos de test (204 tests) · ~11 filas | No es de impresión; sí es la puerta de entrada de quien viene de Fusion | Alto en producto, bajo en código |
| Asistente de IA integrado | **REVISAR** (no estaba en tu lista) | `asistente/` 2 012 + `ui/asistente.py` 1 352 + `api/herramientas_asistente.py` 356 + `cli/cmd_asistente.py` ≈ 3 700 líneas · 9 tools · 11 archivos de test (206 tests) · ~8 filas | No es de otra industria: es una decisión de producto | Medio |
| Vectorizar imagen (`trace_image`) | **REVISAR** | `io_archivos/vectorizar.py` 214 · 1 tool · 1 ítem de cinta | Sirve a logos/litofanías; no es central | Bajo |
| Fuentes AutoCAD `.shx` | **REVISAR** | `nucleo/shx.py` 299 (solo lo importa `fuentes.py`) · test `boceto_fase9_revision_shx` | Casi nadie lo usa para imprimir | Bajo |
| Análisis de superficie tipo carrocería (cebra, peine de curvatura, mapa de entorno, isocurvas, mapa de curvatura, accesibilidad, ángulo de desmoldeo) | **REVISAR** | 7 ítems de INSPECCIONAR; líneas exactas **NO VERIFICADO** (viven dentro de `nucleo/analisis.py` 1 417 y `timeline/analisis_vista.py` 263) | Estilismo de superficies y moldes | Bajo-medio |
| Volumen de fluido (`create_fluid_volume`) | **REVISAR** (inclino a MANTENER) | Solo la función `volumen_fluido` (`nucleo/solidos_crear_volumenes.py:233`, ~50 líneas); el resto del archivo (`engrosar`, etc.) se queda · 1 op · 1 tool · 1 test (4 tests) | Vale para medir capacidad de un recipiente | Bajo |
| Estudio de movimiento, conjuntos de contacto, vínculo de movimiento | **MANTENER** (solo REVISAR el panel) | `ui/estudio_movimiento.py` 288 · `timeline/contactos.py` 88 · 6 tools | Barrido cinemático con choques: valida bisagras/engranajes imprimibles | — |
| Registro de uso local | **MANTENER** | 1 084 + 428 líneas · 8 tools · 66 tests (+101 que lo mencionan) | Local, apagado de fábrica, sin envío; es parte de la «definición de terminado» | — |
| Texto y fuentes, SVG/DXF a boceto, objetos del boceto | **MANTENER** | — | Relieve y logos sobre piezas; base del boceto | — |

---

## 2) Detalle por tema (QUITAR y REVISAR)

### 2.0 Antes de quitar nada: los `.omnicad` viejos NO abren (riesgo mayor)
- `timeline/operaciones.py:2221-2224`: un paso con `tipo` que ya no existe lanza `ErrorOperacion("Tipo de operación desconocido: …")`.
- `io_archivos/proyecto.py:499-502`: lo convierte en `ErrorProyecto` con el texto «guardado con una versión más nueva…». **Es un mensaje equivocado** para este caso.
- Solo hay una salida suave: `operaciones.py:2211-2218` (`clase_de_paso`) abre «congelado» un paso de **plugin** cuyo plugin falta (`OpCongelada`, `timeline/congelado.py`). Para tipos propios quitados no existe: **el archivo entero deja de abrir**.
- Hace falta, antes de borrar un tipo: una migración que abra el paso como congelado o lo descarte con aviso, y cambiar el texto del error. NO VERIFICADO: el diseño exacto (hoy `OpCongelada` exige un campo `congelado` en el paso).
- Datos de espacios: `Documento.espacios` (`timeline/documento.py:317`) es un `dict` abierto con claves `"dibujo"`, `"animacion"`, `"render"`, `"contactos"`, `"visor"`. `apply_recipe` lo copia como dict (`api/herramientas_avanzado.py:713`), así que sobrantes parecen inofensivos. NO VERIFICADO en `Documento.desde_dict`.
- Tipos de operación que se irían: chapa 8 (`pestana`, `dobladillo`, `plegar`, `desplegar`, `patron_plano`, `convertir_chapa`, `desgarro`, `unir_plegando`); si se quitan también: `grafo`, `volumen_fluido`, `regla_plastico`. De 114 tipos: 8 firmes, hasta 11.

### 2.1 Espacios de cinta vacíos
- Dónde: `ui/cinta_datos.py:210` (`ESPACIOS`), el menú de `ui/cinta.py:476-490`.
- Dependencias: ninguna. `ui/dibujo.py:500` y `ui/render.py:1253` recorren `ESPACIOS` para armar su propia cinta: tocar la lista junto con ellos.

### 2.2 Sustentabilidad
- Archivos: `nucleo/sustentabilidad.py` (146), `ui/comandos/sustentabilidad.py` (171), `api/herramientas_sustentabilidad.py` (94). Se registra en `ui/comandos/__init__.py:28`; la lista del asistente lo nombra en `asistente/herramientas.py:32`.
- Dependencia: importa `escribir_biblioteca_json/leer_biblioteca_json` de `nucleo/chapa.py:14`; **ese helper también lo usan `nucleo/analisis.py:147-165` (materiales propios) y `nucleo/plastico.py:17`**. Mudarlo a un módulo neutro antes de tocar `chapa.py`.

### 2.3 Dibujo
- Archivos: `nucleo/dibujo.py` 1 860; `ui/dibujo.py` 1 916; `api/herramientas_dibujo.py` 387, `…_notas.py` 263, `…_salida.py` 194; `io_archivos/pdf_salida.py` 139 (solo lo usa `herramientas_dibujo_salida.py`).
- Se carga perezoso desde `ui/ventana.py:1039` (`VistaHoja`) y `:2209` (`VentanaDibujo`): bien separado.
- Tarea aislada: `nucleo/aislado.py:146-171` (`_proyeccion_exacta` → `dibujo._hlr`), solo la usa Dibujo.
- `io_archivos/svg_salida.py` (148) lo usan también `api/herramientas_vectores.py` y `ui/dibujo.py`: **no borrar** hasta ver qué conserva `export_sketch`. NO VERIFICADO.
- Tests que mencionan `inferencias_dibujo`, `p122_…redibujo`, `p124_…redibujo`, `p462_ayuda_dibujos_mover` son de **bocetos**, no de Dibujo: no tocar.
- Datos guardados: `doc.espacios["dibujo"]`.

### 2.4 Animación
- Archivos: `nucleo/animacion.py` 414, `ui/animacion.py` 1 393, `api/herramientas_animacion.py` 552. `docs/brechas_animacion.md` (150 líneas).
- **Dependencia que se queda:** `ui/visor3d.py:1384` importa `interpolar_camara` y `suavizado` de `nucleo/animacion.py` (animación de cámara del visor/ViewCube). Mudar esas 2 funciones antes.
- `api/herramientas_animacion.py:23` importa `ops_chapa` (helper `cuerpos_del_modelo`, ver 2.7).
- Exporta GIF/secuencia PNG, sin ffmpeg: quitarlo no libera dependencias de `requirements.txt`.
- `auto_explode` (vista explosionada) se va con esto.

### 2.5 Render y apariencias (REVISAR, hay que partir)
- **`nucleo/render_cpu.py` (1 310 líneas) NO se puede borrar.** Lo importan 23 archivos: malla del visor (`ui/visor3d.py` ×4, `ui/ventana.py` ×2), `io_archivos/exportar.py:94` (colores en 3MF/OBJ/GLB), `io_archivos/proyecto.py:514`, `io_archivos/gltf.py`, `nucleo/aislado.py`, `timeline/calculo_aislado.py` (×6), `sdk.py:2199-2208` y varias herramientas (`herramientas_inspeccion.py` ×2: NO VERIFICADO si `get_viewport_image` usa el sombreado). Mezcla teselado (`deflexion_para`, `malla_suave`, `es_malla`, `normales_suaves`, caché de caras) con sombreado (`MapaSombras`, `sombrear`, `_ssao`, `_Escena`). Solo se puede recortar el sombreado, si nadie lo usa.
- `nucleo/render_estilos.py` (216): también lo importan `sdk.py`, `herramientas_analisis`, `herramientas_inspeccion`, `timeline/analisis_vista.py`, `ui/superposiciones.py`, `ui/ventana.py`: es estilo visual del visor. **Se queda.**
- Quitable: `ui/render.py` (2 251) + `api/herramientas_render.py` (292; `render_image`, `set_render_scene`, `set_render_camera`, `get_render_scene`, `list_render_environments`). Hay que ver el SDK: `test_render_nativo` y `sdk.py:2199` validan `style`/`environment` de una tarea nativa de render de plugin (NO VERIFICADO si es API pública del SDK).
- Apariencias: `nucleo/aspectos.py` 294, `timeline/aspectos_doc.py` 422, `ui/aspectos_ui.py` 1 402, `ui/pagina_apariencia.py` 359, `ui/comandos/aspecto.py` 452, `nucleo/calcomanias.py` 93, `api/herramientas_aspecto.py` 423, `…_calcomania.py` 144. `ops_insertar.py` importa `calcomanias` ×2 (decal ligado a una operación); `docs/auditoria_renderizar.md` tiene 1 090 líneas.
- Se queda: color por cuerpo (va a 3MF/GLB) y material con densidad (masa): `nucleo/analisis.py:117-163`, `api/herramientas_material.py:6`.
- Tests: `render_aspecto` y `calcomania_render` son compartidos entre ambos temas.

### 2.6 Plástico (REVISAR, partir)
- Quitable: reglas de molde: `nucleo/plastico.py`, `ui/comandos/plastico.py`, `api/herramientas_plastico.py` (4 tools), tipo de operación `regla_plastico` (`ops_solido.py:1717`).
- Cosido al núcleo: `timeline/operaciones.py:70-104` (`_regla_plastico`, `espesor_plastico`, `angulo_desmoldeo_plastico`, `radio_nominal_plastico`) da valores por defecto a Nervio y Red. Se reemplazan por constantes.
- **Se queda:** `saliente`, `grampa`, `labio`, `apoyo` (snap-fit y carcasas; `ops_solido.py`), `patron_geometrico`, vaciado, desmoldeo, `design_advice` en su parte de espesor y filo (`nucleo/consejos_diseno.py`).
- `nucleo/plastico.py:17` importa el helper de JSON de `chapa.py` (ver 2.2).

### 2.7 Chapa
- Archivos: `nucleo/chapa.py` 1 662, `timeline/ops_chapa.py` 444, `ui/comandos/chapa.py` 572, `api/herramientas_chapa.py` 791 (17 tools) + `set_flat_pattern_view` (`api/herramientas_visor.py:181`).
- **No es un quitado limpio.** Lo que usan módulos que se quedan:
  - `timeline/ops_chapa.py:47` `cuerpos_del_modelo` → importado por `api/herramientas_ensamble.py:36`, `herramientas_guardar_malla.py:7`, `herramientas_material.py:206`, `herramientas_vectores.py:716`.
  - `ops_chapa.py:40` `es_patron_plano` → `api/herramientas_solido.py:25`, `timeline/analisis_vista.py:102`, `ui/administrar.py:25`.
  - `ops_chapa.py:22` `CuerpoChapa` → `timeline/calculo_aislado.py:48-50` (lista blanca de clases del cálculo aislado y su caché).
  - `nucleo/chapa.py:147-165` helper de JSON (ver 2.2).
  - `ejemplo.py:13,129,141`: el ejemplo «Escuadra de chapa» del programa usa `OpPestana`.
  - `ui/comandos/ensamblar.py:171` (opción «Chapa» al crear componente), `deshabilitado.py:21`, `ui/ventana.py:3961`, `api/herramientas_documento.py:597` (DXF del patrón plano), `api/errores.py:167`, `servidor_mcp/servidor.py:40` y `api/doc_markdown.py:28` (listas centrales de grupos).
- Primero mudar, después borrar. Tests: `test_chapa`, `test_api_chapa`, `test_b173_solevacion_plegada` (46 tests); ~13 más lo mencionan (~130 tests).
- `solevacion_plegada` sugiere que Solevación toca chapa: NO VERIFICADO.

### 2.8 Grafo
- Dónde: `clon/omnicad/grafo/` (8 archivos, 2 303 líneas), `timeline/ops_grafo.py`, `api/herramientas_grafo.py`. Solo lo importan esos dos (`herramientas_grafo.py` ×2, `ops_grafo.py` ×1). No hay UI.
- Decisión: sirve a diseño paramétrico en lote, pero `execute_code`, macros, `parameter_sweep` y los plugins hacen lo mismo y sí tienen ventana. Se pierde un tipo de operación guardado en archivos.

### 2.9 F3D y Asistente (producto, no técnica)
- F3D: `io_archivos/f3d_*.py`, `zstd_puro.py` (solo lo usa `.f3d`; `.omnicad` no usa zstd), `sab.py`, `puente_fusion.py`; `nucleo/acis_occ.py` (584; `io_archivos/acis_occ.py` son 7 líneas, un reenvío); `integraciones/fusion/OmniCADPuente` (334). Docs: `f3d_formato.md` 84, `brechas_fusion.md` 53. El carril E10 lo tiene como prioridad 1.
- Asistente: `asistente/` (14 archivos), `ui/asistente.py`, `cli/cmd_asistente.py`, `prueba_humo.py` y `ui/preferencias.py` lo importan. Docs: `plan_asistente_ia.md` 334, `plan_ia2.md` 72.

---

## 3) Lo que NO conviene quitar aunque parezca de otra industria

1. **`nucleo/render_cpu.py` y `render_estilos.py`**: teselado y estilo del visor, color de exportación 3MF (`exportar.py:94-98`).
2. **Estudio de movimiento (`motion_study`)**: no es simulación física; recorre una unión y con `check_interference=true` dice qué choca (`api/herramientas_ensamble.py:1274`). Es la prueba de una bisagra o engranaje imprimible en una pieza. Lo mismo para `create_motion_link` (engranajes) y los conjuntos de contacto (`timeline/contactos.py`, frena la unión al choque). Quitarlos le haría daño al enfoque.
3. **Color por cuerpo y densidad del material**: dan 3MF a color y masa/peso del filamento.
4. **Texto y fuentes (`nucleo/fuentes.py` 1 055)**: lo usan boceto, `ops_superficie.py`, perfiles. Es texto en relieve. Solo el lector `.shx` es dudoso.
5. **SVG y DXF a boceto** (`io_archivos/boceto_archivos.py`, `svg.py`, `dxf.py`): logos y siluetas para extruir o repujar; el DXF no es solo de corte láser. Se queda `dxf` también porque `nucleo/chapa.py` lo importa hoy.
6. **«Objetos vectoriales»**: no es una función aparte; `restricciones/objetos.py` (80 referencias a `.objetos`) es el modelo del boceto (`editor_boceto_interaccion`, `navegador_boceto`, `perfiles`). Solo se discute el panel `ui/objetos_vectoriales.py` (1 079) y sus 20 tools.
7. **Malla** (reparar, reducir, remallar, vaciar, celosías, Voronoi, `reconstruct_from_mesh`, `compare_to_mesh`): es impresión pura. `CLAUDE.md` la pone en «prioridad 2» junto con chapa y dibujo: **conviene subirla**.
8. **Registro de uso local** (`registro_uso/` 1 084): apagado de fábrica y sin envío (`docs/registro_uso.md`). Tiene ganchos en `api/registro.py:48`, `io_archivos/proyecto.py:375`, `exportar.py:301`, `abrir_externo.py:35`, y `detector.UMBRALES` es parte de la definición de terminado de `AGENTS.md`.
9. **Superficies** (`ops_superficie.py`, 21 tools): modelar piezas orgánicas; es prioridad 3 del proyecto.
10. **Fijaciones, roscas (`tablas_rosca.py` 5 036), engranajes, calibración de holguras, ajustes ISO, reconocer funciones**: todos para impresión.
11. **SDK de plugins** (52 archivos `sdk*.py`, 24 000 líneas de tests): es «lo más importante» según `AGENTS.md`. Los plugins de ejemplo de `clon/tests/plugins_prueba` casi no dependen de los temas a quitar (1 mención en `19_motores`).
12. **Alerta:** el recorte «simulación de movimiento» de tu lista **no existe como tal**; no hay FEM ni fluidos en el código (solo etiquetas en `ESPACIOS`). Lo que existe es cinemática con choques: mantener.

---

## 4) Estimación de lo que se saca

| Escenario | Líneas de código | Herramientas MCP/CLI | Tipos de operación | Tests | Pestañas / espacios de cinta |
|---|---|---|---|---|---|
| **A. Solo QUITAR firme** (espacios vacíos, sustentabilidad, dibujo, animación, chapa) | ≈11 000 (≈5 % de 213 534) | ≈54 (10,5 % de 514) | 8 (de 114) | ≈150 tests en ≈10 archivos por nombre, más ≈200 tests de ≈15 archivos para editar | pestaña CHAPA (14 ítems), espacios DIBUJO y ANIMACIÓN, 4 espacios vacíos, 1 ítem de INSPECCIONAR |
| **B. A + REVISAR en «quitar»** (render ventana, apariencias parcial, plástico reglas, grafo, F3D, asistente, vectorizar, shx, análisis de carrocería) | ≈26 000 a 28 000 (≈12-13 %) | ≈87 (17 %) | hasta 11 | ≈+700 tests (F3D 204, asistente 206, grafo 49, render ≈85, apariencias ≈159…) | + pestaña PLÁSTICO (parcial), espacio RENDERIZAR |

Más allá del código:
- `docs/agentes/herramientas.md` (7 668 líneas, **generado**: `omnicad tools --markdown`) baja en proporción; `test_doc_agentes.py` falla si queda viejo.
- `docs/` con hasta ≈2 600 líneas de planes/brechas del tema (`auditoria_renderizar` 1 090, `plan_asistente_ia` 334, `grafo` 212, `brechas_animacion` 150…).
- `docs/seguimiento/`: ≈50 filas (escenario A) y ≈100 (B), aprox. por palabra clave.
- `CHANGELOG.md` (535 líneas) nombra los temas (render ×11, dibujo ×13, f3d/fusion ×38); es historia: no se reescribe.
- Tests guardianes que van a reclamar: `test_doc_agentes`, `test_claves_comandos` (regenerar con `scripts/claves_comandos.py`), `test_seguimiento`, `test_deshabilitado`, `test_reglas_coherentes`.
- Listas centrales con nombres de herramientas que hay que podar a mano: `servidor_mcp/servidor.py:40`, `api/doc_markdown.py:28`, `asistente/herramientas.py:32`.
- El README y su par en inglés citan render, animación y chapa 1-2 veces cada uno; la hoja de ruta pública habría que reescribirla.

### Orden sugerido (de menor a mayor riesgo)
1. Migración de `.omnicad` viejos y arreglo del mensaje de `proyecto.py:499` (requisito de todo lo demás).
2. Espacios vacíos de la cinta.
3. Sustentabilidad (mover antes el helper JSON a un módulo neutro).
4. Dibujo + `export_hidden_line_svg` + `aislado._proyeccion_exacta`.
5. Animación (mover antes `interpolar_camara` y `suavizado` fuera de `nucleo/animacion.py`).
6. Ventana RENDERIZAR + calcomanías y veta (dejar `render_cpu`, `render_estilos`, color, densidad).
7. Reglas de plástico (reemplazar los 3 helpers de `operaciones.py:84-104` por constantes).
8. Chapa (último de los firmes: mover `cuerpos_del_modelo`, `es_patron_plano`, `CuerpoChapa`; rehacer el ejemplo «Escuadra»).
9. Decisión de Gerardo, sin urgencia: grafo, F3D, asistente, vectorizar, shx, análisis de carrocería, volumen de fluido.

---

## 5) Alternativa: OCULTAR en la UI en vez de borrar

Mecanismos que ya existen (no se probó ninguno):
- **Cinta**: se quitan los ítems de `ui/cinta_datos.py` (listas `CHAPA`, `PLASTICO`, ítems de `INSPECCIONAR`) y de `ESPACIOS` (línea 210). Hay además ocultar por persona: `set_tool_visibility` (`api/herramientas_cinta.py:73-87`; «sin desregistrarlas: siguen su atajo, la API y editar sus pasos») y `self._ocultas` en `ui/cinta.py:504`. Habría que sembrar esa lista de fábrica. NO VERIFICADO que haya un valor de fábrica.
- **`deshabilitado.py`**: no sirve para esto. Pone el comando en gris con «No disponible» y exige un ID de bug abierto (`test_deshabilitado` falla si el ID desaparece del seguimiento); es de bugs, no de alcance.
- **MCP/CLI**: no hay un interruptor por grupo que haya podido verificar. `GRUPOS_CONOCIDOS` (`servidor_mcp/servidor.py:40`) lista grupos, pero no leí si filtra. NO VERIFICADO.

| | Ocultar | Borrar |
|---|---|---|
| Archivos `.omnicad` viejos | Abren igual (los pasos siguen existiendo) | **No abren** sin migración (sección 2.0) |
| Riesgo de regresión | Casi nulo: nada del núcleo cambia | Medio: helpers compartidos (chapa, animación, render_cpu, plástico) |
| Reversible | Sí, en un commit | Solo con git |
| Costo de mantenimiento | Sigue: los tests, la CI y las ~50-100 filas de seguimiento siguen vivos | Se acaba |
| Costo para agentes (tokens) | **Sigue**: 514 herramientas en el catálogo MCP | Baja un 10-17 % |
| «App enfocada» | Se ve enfocada en pantalla | Lo es |
| Esfuerzo | Horas | Días (los tests guardianes y las listas centrales exigen mucho arrastre) |

Recomendación: **dos fases**. Ahora, ocultar (cinta + espacios) lo del escenario A; es reversible y no rompe archivos. Después, borrar el escenario A en el orden de la sección 4 cuando exista la migración de `.omnicad`. El escenario B se decide tema por tema, no junto.

---

## Pendientes que dejo anotados (no se tocaron)
- `docs/README.md` (índice) pide actualizarse al crear un documento (AGENTS.md › «Registrar el trabajo»). Esta auditoría es un documento nuevo y la tarea solo permitía escribir el informe: **falta la línea del índice**.
- NO VERIFICADO: tolerancia de `Documento.desde_dict` a claves sobrantes de `espacios`; uso del sombreado de `render_cpu` por `get_viewport_image`; qué conserva `export_sketch` de `svg_salida.py`; si Solevación usa chapa; filtro por grupo del servidor MCP; líneas exactas del análisis de carrocería.
