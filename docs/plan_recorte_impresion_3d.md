# Plan: quitar lo que no sirve para impresión 3D (fase 1)

Pedido de Gerardo el 2026-12-17 (idea 17 de `docs/seguimiento/ideas_gerardo.md`): la app se enfoca en herramientas para
crear cosas con impresión 3D. Base: [auditoria del recorte](auditorias/recorte_impresion_3d_2026-12-17.md) (subagente, solo
lectura). Las líneas citadas se comprobaron con grep el 2026-12-17; antes de editar, se vuelven a mirar.

## Alcance cerrado (lo que Gerardo eligió)
1. Espacios de la cinta sin código: **DISEÑO GENERATIVO, FABRICACIÓN, ELECTRÓNICA**.
2. **Sustentabilidad / huella de carbono**.
3. **Chapa metálica** (pestaña, dobladillo, plegar, desplegar, patrón plano y su DXF).
4. **Fuentes AutoCAD `.shx`**.

**Fuera de esta fase** (sin decidir): Dibujo 2D, animación, ventana Render, reglas de plástico, grafo, importar `.f3d`,
asistente de IA, vectorizar imagen, análisis de carrocería. El espacio **SIMULACIÓN** también está vacío, pero Gerardo no lo
nombró: se queda hasta que lo diga. Se mantienen: estudio de movimiento y contactos, malla, SVG/DXF a boceto, texto, registro de uso.

## Las dos condiciones de Gerardo
**Sin huecos en la UI.** Cada fase, antes de cerrar:
- Cinta: ningún grupo vacío, separador colgado ni pestaña de más; si la pestaña activa o una guardada ya no existe, abre la primera sin error.
- La cinta personal y las preferencias guardadas con claves quitadas (`api/cinta_personal.py:45-46` tiene `CHAPA/…`) se ignoran sin error ni aviso.
- Menús, menú de espacios, menús contextuales, atajos (`api/catalogo_atajos.py`), íconos (`ui/iconos_extra.py`), ayuda y tarjetas: cero nombres que apunten a lo quitado.
- Captura de Windows al 100 % antes y después, mirada como un usuario (regla 20); prueba como usuario con eventos simulados (regla 7).

**Sin dañar el código.** Cada fase, antes de cerrar:
- `ruff check .` y `tests_afectados.py --correr` en verde, con la salida real; `ponytail-review`.
- Los guardianes: `test_doc_agentes` (regenerar `docs/agentes/herramientas.md`), `test_claves_comandos` (`scripts/claves_comandos.py`), `test_seguimiento`, `test_deshabilitado`, `test_reglas_coherentes`, `test_cobertura_ui_api`, `test_iconos_extra`, `test_p158_mensajes_cortos`.
- `grep -rniE` del tema en `clon/omnicad`, `clon/tests` y `docs/` (menos `docs/fusion_docs/` e historial): solo quedan menciones de historia (`CHANGELOG.md`, `docs/historial/`).
- Lo que se saca se borra, no se comenta ni queda atrás un módulo huérfano. Cada tarea deja una entrada en `PROJECT_LOG.md` con lo medido (archivos, líneas, herramientas, tests que salieron).

## Orden (de menor a mayor riesgo; un ítem por sesión, cada uno cerrado antes del siguiente)

### R1 · P-556 · Espacios vacíos (S)
1. `ui/cinta_datos.py:210`: sacar los 3 nombres de `ESPACIOS`. Los recorren `ui/cinta.py:482`, `ui/dibujo.py:500` y `ui/render.py:1253`: ninguno tiene los 3 nombres escritos aparte.
2. Menú de espacios sin huecos; `docs/` y ayuda que los nombran (no `scripts/fusion_docs.py:46-48`: es el mapa de la ayuda de Fusion).
- **Listo cuando:** el menú de espacios muestra DISEÑO, SIMULACIÓN, RENDERIZAR, ANIMACIÓN, DIBUJO y cada uno abre como antes; captura a 100 %.

### R2 · P-557 · Sustentabilidad (S)
1. **Antes de borrar:** `escribir_biblioteca_json` y `leer_biblioteca_json` viven en `nucleo/chapa.py:14` y los usan `nucleo/analisis.py:147,159,165` (materiales propios) y `nucleo/plastico.py:17`. Mudarlos a un módulo neutro (p. ej. `nucleo/biblioteca_json.py`) y apuntar los tres usos ahí.
2. Borrar `nucleo/sustentabilidad.py`, `ui/comandos/sustentabilidad.py`, `api/herramientas_sustentabilidad.py` (`estimate_carbon_footprint`, `manage_carbon_materials`).
3. Sacar: el ítem de INSPECCIONAR en `ui/cinta_datos.py:37`, `ui/comandos/__init__.py:28`, `api/claves_comandos.py:171`, `api/catalogo_atajos.py:323`, `_sustentabilidad` y su entrada en `ui/iconos_extra.py:1412,2705`, `manage_carbon_materials` en `asistente/herramientas.py:32`.
4. Tests: solo secciones de `test_inspeccionar_fusion`, `test_cobertura_ui_api`, `test_iconos_extra` y `test_p158_mensajes_cortos` (no hay archivo de test propio). El archivo de materiales de carbono que una persona ya tenga en su carpeta de datos no se toca.
- **Listo cuando:** INSPECCIONAR no queda con un hueco entre sus ítems; materiales propios de `analisis.py` y reglas de plástico siguen guardando y leyendo; 2 herramientas menos en `herramientas.md`.

### R3 · P-558 · Fuentes `.shx` (S)
1. Borrar `nucleo/shx.py` (299 líneas; solo lo importa `nucleo/fuentes.py`). En `nucleo/fuentes.py`: sacar `.shx` de `EXTENSIONES` (`:28`, usada en `:97` y `:395`), `_registro_shx` (`:153`), `_datos_shx` (`:344`) y sus llamadas (`:116-117`, `:631-633`), y el texto del docstring (`:14`).
2. Textos de `add_font_folder` y de la lista de fuentes en `api/herramientas_vectores.py:51,81` (hoy dicen «y las .shx de AutoCAD»).
3. Se quedan las tres fuentes de una línea propias (Trazo, Cursiva, Extendida) y todas las `.ttf/.otf`.
4. Tests: borrar `test_boceto_fase9_revision_shx.py`; editar lo que cite `.shx` en `test_boc28_rust`, `test_boceto_fase7`, `test_boceto_fase9_fuentes` y `test_superficie_fusion`.
- **Riesgo a probar:** un documento ya guardado con texto en una fuente «… SHX» tiene que abrir, usar la fuente de reemplazo que hoy usa el programa cuando falta una fuente, y no fallar (si hoy falla con fuente faltante, es un bug aparte con su fila). Una carpeta de fuentes con `.shx` se escanea sin error y las ignora.
- **Listo cuando:** ese documento abre en prueba real; `.shx` en la carpeta de fuentes no rompe nada; el catálogo de fuentes igual que antes menos las `.shx`.

### R4 · P-559 · `.omnicad` viejos con chapa (S/M; requisito de R5)
Hoy un paso de tipo quitado hace que el archivo entero no abra (`timeline/operaciones.py:2221-2224`) y `io_archivos/proyecto.py:499-502` lo explica mal («versión más nueva»). `OpCongelada` (`timeline/congelado.py`) sirve solo a pasos de plugin con foto: no sirve acá.
- **Decisión por defecto (Gerardo puede cambiarla):** no se migra. Un archivo con pasos de chapa **no abre** y dice, en 1 renglón y con el nombre de los pasos: «Este proyecto usa chapa metálica, que ya no está en OmniCAD». Es lo más simple y no deja cuerpos a medias. La alternativa (abrir descartando esos pasos) rompe todo lo que dependa de ellos.
- Cambiar el texto de `proyecto.py:499` para que distinga «tipo quitado» de «versión más nueva». Sin esto, R5 no se integra.
- **Listo cuando:** un `.omnicad` con un paso `pestana` da el mensaje nuevo (test), y uno con un tipo desconocido cualquiera sigue dando el de versión más nueva.

### R5 · P-560 · Chapa metálica (L; la última, por lo que la toca)
**5a · Mudar lo que se queda** (los demás módulos lo importan hoy de `ops_chapa`):
- `cuerpos_del_modelo` (`timeline/ops_chapa.py:47`) → lo usan `api/herramientas_ensamble.py:36`, `herramientas_guardar_malla.py:7`, `herramientas_material.py:206`, `herramientas_vectores.py:716`, `ui/comandos/inspeccionar.py:14` y `ui/comandos/revision.py:15`. Va a un módulo neutro del timeline.
- `es_patron_plano` (`:40`) y `CuerpoChapa` (`:22`): sus usos (`api/herramientas_solido.py:25`, `timeline/analisis_vista.py:102`, `ui/administrar.py:25`, `ui/ventana.py:56`, `timeline/calculo_aislado.py:48-50`) dejan de preguntar por chapa; se saca la clase de la lista blanca del cálculo aislado y de su caché.
- Revisar `ops_chapa` en `api/herramientas_animacion.py:23`, `herramientas_documento.py:17`, `herramientas_inspeccion.py:21`, `herramientas_visor.py:10`.
- El helper JSON ya se mudó en R2.
- NO VERIFICADO: si `solevacion_plegada` (Solevación) usa chapa; leerlo antes y decidir qué se queda.

**5b · Interfaz:** la pestaña CHAPA (14 ítems; `ui/cinta_datos.py:147` y `PESTANAS`), `ui/comandos/chapa.py` y su alta en `ui/comandos/__init__.py:20`, la opción «Chapa» al crear un componente (`ui/comandos/ensamblar.py:171`), `deshabilitado.py:21`, `ui/ventana.py:3961`, `api/cinta_personal.py:45-46`, `api/catalogo_cinta.py` (8 menciones), íconos de chapa en `ui/iconos_extra.py` (11), `api/catalogo_atajos.py`, `api/claves_comandos.py`, `prueba_humo.py`, `ui/asistente.py`, `cli/cmd_atajos.py`. Pestañas que quedan sin huecos y con el ancho de cinta intacto (tests `b423` y `b495`).

**5c · API y doc:** borrar `api/herramientas_chapa.py` (16 herramientas) y `set_flat_pattern_view` (`api/herramientas_visor.py:181`); el DXF del patrón plano en `api/herramientas_documento.py` (~`:597`; el import de DXF a boceto **se queda**); el grupo «chapa» de `api/errores.py:167`, `servidor_mcp/servidor.py:40` y `api/doc_markdown.py:28`; `asistente/herramientas.py`.

**5d · Núcleo:** borrar `nucleo/chapa.py` (1 662), `timeline/ops_chapa.py` (444) y sus 8 tipos de operación (`pestana`, `dobladillo`, `plegar`, `desplegar`, `patron_plano`, `convertir_chapa`, `desgarro`, `unir_plegando`); el import de `timeline/operaciones.py:2244`.

**5e · Ejemplo y tests:** el ejemplo «Escuadra de chapa» (`ejemplo.py:13,129,141`) se quita de la lista de ejemplos o se rehace como una escuadra en L con Extruir; ajustar los tests que cuentan ejemplos o lo abren. Borrar `test_chapa.py`, `test_api_chapa.py`, `test_b173_solevacion_plegada.py`; editar a mano los ~13 archivos que solo lo mencionan.
- **Listo cuando:** `grep -rniE "chapa|sheet.?metal|OpPestana"` en `clon/omnicad` y `clon/tests` no encuentra nada vivo; la cinta no tiene pestaña CHAPA ni hueco; todos los guardianes en verde; 17 herramientas y 8 operaciones menos; abrir y recalcular la pieza de ejemplo de cada tipo que queda anda igual.

### R6 · P-561 · Cierre (S)
`docs/README.md` y los dos README (hoja de ruta) sin chapa ni sustentabilidad; `CHANGELOG.md › No publicada › Cambiado` (una línea para el usuario: «Se quitó chapa metálica, sustentabilidad, fuentes .shx y tres espacios de la cinta vacíos»); `PROJECT_CONTEXT.md`; `CLAUDE.md` deja de nombrar chapa en la prioridad 2; las filas de seguimiento que ya no tienen sentido (≈11 por palabra clave: aproximado) se borran con su ID en el Registro; la suite completa y la humo corren esa noche.

## Estimación (de la auditoría; aproximada)
≈3 900 líneas de código (chapa ≈3 470, sustentabilidad 411, `.shx` 299), ≈19 herramientas MCP/CLI, 8 operaciones, 3 archivos de test enteros (46 tests) y ≈20 que se editan.

## Riesgos
1. Chapa cosida al núcleo (R5a): se mudan los helpers primero, con tests antes de borrar.
2. Archivos viejos con chapa dejan de abrir (R4): decisión por defecto arriba.
3. Muchas sesiones tocan los mismos módulos: un worktree por ítem (`item/RECORTE-n`) y el maestro ordena la cola; no es prioridad 1, entra cuando lo decida el maestro con Gerardo.
