# Faltantes

- **Historia (movida de la fila, 2026-11-14):** Hecho (2026-11-13): orden y nombres del menú (Uniones de animación, Unión conforme a obra con Mayús+J), movimientos Corredera y Polo-ranura, panel de Unión en pestañas Posición y Movimiento con Componente 1, Componente 2 y Alineación plegables, y «Incluir componentes secundarios» encendido (panel y API; una receta vieja sin la clave sigue apagada). Hecho (2026-12-12): Modo de origen en tres botones con ícono (Simple, Entre dos caras, Intersección de dos aristas) en Unión, Unión conforme a obra y Origen de la unión (`tests/test_asm19_modo_origen.py`). Relación de tangente: la ayuda de Fusion la reemplazó por el tipo Tangente de Restricción de componentes (ASM-17), así que no se agrega comando aparte. Falta: «Activar conjuntos de contactos» y «Activar todos los contactos» grisados hasta SC6. Unión conforme a obra ya tiene sus pestañas Componentes y Movimiento.
- **Historia (movida de la fila, 2026-11-13):** **Qué:** Nuevo componente vacío y con opciones de Fusion **Queda:** Hecho (2026-11-13): componente vacío (sin cuerpos, por API y por el comando), nombre del componente (campo del comando, `name`), Padre (ya estaba) y «A partir de cuerpos» por API (`from_bodies`: un componente por cuerpo, en un solo deshacer). Hecho (2026-12-12): el menú del navegador «Crear componentes a partir de cuerpos» crea un componente por cuerpo (`tests/test_p23_navegador.py`). Falta: «A partir de cuerpos» en el comando de la tarjeta (un paso por cuerpo: el comando devuelve un solo paso), Tipo de componente (Estándar o Chapa: OmniCAD no tiene componentes de chapa, la chapa es de cada cuerpo), Externo con Tipo de diseño (crea otro archivo: decidir el alcance) y Activar (activate_component ya existe; falta la casilla «Activar» en el comando). **Evidencia:** docs/brechas_ensamblar.md § ASM-18; `tests/test_asm18_nuevo_componente.py`
Funciones que todavía no existen. La especificación de cada ID está en el `docs/brechas_*.md` que nombra cada sección. Método y columnas: [README](README.md).

Solo lo que falta resolver: al resolverse, la fila se borra. Verificado contra el código el 2026-10-20 (secciones Boceto, Superficie y Sólido: 2026-10-24). Total 69: Abierto 38 · Parcial 26 · Bloqueado 2 · Sin verificar 3 (2026-12-29: se cerró H-114; 2026-12-26, recontado: se borraron 36 filas resueltas o sin vigencia, con el OK de Gerardo; 2026-12-24, tanda 25, recontado sobre las filas: alta P-612; 2026-12-19: se cerró BOC-84; se cerró H-70, partes internas de SVG/DXF al abrir la fila; 2026-12-12: ASM-16 pasa a Parcial, queda elegir sin capturar; 2026-12-07: se cerraron H-91 y SUP-13, Dirección y pesos como Fusion; entró H-122, línea central con condiciones; 2026-11-19: se cerró SUP-28, Empalme de reglas, Redondo completo, asimétrico y G2 de superficie; 2026-11-19: SUP-28 pasa a Parcial, Empalme y Chaflán de superficie con las opciones del sólido; 2026-11-12: fusión de H-119; 2026-11-12: fusión de H-97; 2026-11-14: se cerró H-69 (nombre, ocultar, bloquear y «en perfiles» por curva suelta); 2026-11-13: se cerraron H-88 (Revolución «A objeto» con Dos lados, con B-384) y H-90 (Punto tangente de la Solevación sólida, ya hecho en B-385); 2026-11-12: fusión de ASM-19; 2026-11-12: fusión de B-392; 2026-11-12: fusión de BOC-84; 2026-11-13: el cambio 3 pasó las filas de prioridad 2 a despues.md; 2026-11-12: fusión de B-385; 2026-11-13: sumó BOC-84 Estrella; 2026-11-13: ASM-18 pasó a Parcial (componente vacío, nombre y «A partir de cuerpos» por API); 2026-11-13: se cerró CF-15 (Gerardo aprobó el ViewCube); 2026-11-12: fusión de GZ-26; 2026-11-12: fusión de CF-15; 2026-11-13: H-115 nuevo (Grosor de tangencia del Empalme, visto en P-141); 2026-11-12: sumó GZ-26 (flecha de radio de la Rosca, E1); 2026-11-12: sumó CF-15 de Gerardo (ViewCube como el de Fusion); 2026-11-10: entraron H-113 y H-114 de los videos de roscas; 2026-11-07: +H-110 de la fase 2 de CREAR y MODIFICAR; H-109 y H-111 ya cerrados).

## Pendientes generales

Abierto 28 · Parcial 5 · Sin verificar 2.

| ID | Nivel | Qué | Estado | Dificultad | Queda | Evidencia | Verificado |
|---|---|---|---|---|---|---|---|
| P-663 | 3 | Render › emparejar pantalla y API: la API no tiene los tamaños Cuadrado, Impresión y ventana, ni elegir motor, ni galería; la ventana no tiene vistas estándar, distancia ni «solo estos cuerpos» | Abierto | Media | Tabla «Pantalla contra MCP y CLI» del informe | `ui/render.py:1533`; `api/herramientas_render.py:27`; `docs/auditorias/render_2026-12-31.md` | 2026-12-31 |
| P-665 | 3 | Render › guardar la imagen también en JPG (hoy solo PNG) | Abierto | Baja | Formato por la extensión en la ventana y en `render_image` | `ui/render.py:1540`; `api/herramientas_render.py:249`; `docs/auditorias/render_2026-12-31.md` | 2026-12-31 |
| P-666 | 3 | Render › marco en el lienzo con la forma de la imagen final: hoy no se ve qué entra en la foto | Abierto | Media | Proponer en imagen a Gerardo antes de hacerlo | sin marco en `ui/render.py`; `docs/auditorias/render_2026-12-31.md` | 2026-12-31 |
| P-668 | 3 | Render › «Foto de la pieza» en un clic para publicar: 4:3, fondo claro o transparente, encuadre con margen y hoja de 4 vistas | Abierto | Media | Proponer en imagen a Gerardo. Ojo: algunos sitios piden foto real en la portada | enlaces en el informe; `docs/auditorias/render_2026-12-31.md` | 2026-12-31 |
| P-669 | 3 | Exportar › 3MF con miniatura hecha con el render (se ve en el explorador y en el laminador) | Abierto | Baja | Agregar `/Metadata/thumbnail.png` y su relación al exportar | `io_archivos/exportar.py` sin miniatura; `docs/auditorias/render_2026-12-31.md` | 2026-12-31 |
| P-629 | 2 | Visor 3D (`export_viewer`) › (hacer en la misma tanda P-634, colores) tocar un punto de la pieza y pedir el cambio ahí; al tocar copia el punto para pegarlo en cualquier agente (sin atarse a Claude) | Abierto | Media | Muestra aprobada 30/12 (`evidencias/visor3d_plan/visor_muestra.html`, con la identidad de OmniCAD): programar así (Python + JavaScript en `io_archivos/visor_html.py`) | Pedido de Gerardo 29/12 («mandamos hacer estos 3»; ideas de 3D Builds y Open Maker, `analisis/open_maker.md`) | 2026-12-29 |
| P-630 | 2 | Visor 3D › análisis de sección (cortar) y vista explotada (separar las piezas, que se conservan con su nombre). Caso de prueba: lámpara de 10 piezas, `D:/DISEÑOS BLENDER/01_EN_PROCESO/lampara-greca/vistas/lampara_greca.glb` | Abierto | Media | Muestra aprobada 30/12 (`evidencias/visor3d_plan/visor_muestra.html`, con la identidad de OmniCAD): programar así (Python + JavaScript en `io_archivos/visor_html.py`) | Pedido de Gerardo 29/12 («mandamos hacer estos 3»; ideas de 3D Builds y Open Maker, `analisis/open_maker.md`) | 2026-12-29 |
| P-631 | 2 | Visor 3D › avisos de impresión pintados sobre la pieza (voladizos, paredes finas) y la cama de la impresora elegida | Abierto | Media | Muestra aprobada 30/12 (`evidencias/visor3d_plan/visor_muestra.html`, con la identidad de OmniCAD): programar así (Python + JavaScript en `io_archivos/visor_html.py`) | Pedido de Gerardo 29/12 («mandamos hacer estos 3»; ideas de 3D Builds y Open Maker, `analisis/open_maker.md`) | 2026-12-29 |
| P-632 | 2 | Visor 3D › animación de armado de las piezas (pedido 30/12); después, la guía paso a paso con la lista de lo que hace falta, solo si queda tiempo | Abierto | Alta | Muestra aprobada 30/12 (`evidencias/visor3d_plan/visor_muestra.html`, con la identidad de OmniCAD): programar así (Python + JavaScript en `io_archivos/visor_html.py`) | Pedido de Gerardo 29/12 («mandamos hacer estos 3»; ideas de 3D Builds y Open Maker, `analisis/open_maker.md`) | 2026-12-29 |
| P-633 | 2 | Visor 3D › simulación de impresión (va en el visor, junto con P-631): antes de mandar a la impresora, ver ahí pieza por pieza si es apta. Capa por capa (isla en el aire, puente, voladizo leve/rugoso/grave, con altura, alcance y área), orientación en la cama con sugerencia mejor, estabilidad (apoyo contra centro de masa, altura, si pide borde/brim), resultado en criollo por pieza y las zonas malas pintadas en rojo | Abierto | Alta | Muestra aprobada 30/12 (`evidencias/visor3d_plan/visor_muestra.html`). Se ve en el visor (`export_viewer`, `io_archivos/visor_html.py`), con el mismo pintado de P-631; el cálculo extiende `check_printability` / `nucleo/revision.py` (no hacer algo paralelo). Solo OpenCascade: el prototipo usa manifold3d, que OmniCAD no tiene | Pedido de Gerardo 30/12 (sesión de la lámpara; aclaró que va en el visor 3D). Prototipo, solo leer: `D:/DISEÑOS BLENDER/01_EN_PROCESO/lampara-greca/herramientas/simular.py` y `v3_imprimir.py`; salida `../vistas/impresion_v3.png` | 2026-12-30 |
| P-635 | 2 | Integrar la skill `omnicad-lazy` (ayuda a modelos flojos: `control.py` da PASS/FAIL sobre una copia) y que `omnicad setup` la instale | Abierto | Media | Copiar de `C:/Users/mosos/.config/opencode/skills/omnicad-lazy/` a `.claude/skills/`, ajustar rutas de `control.py` y de la CLI, y llevar a la fuente la línea que manda cargarla desde la skill `omnicad` (si no, se pisa) | Pedido de Gerardo 30/12, pasado por la sesión «Modelo de reloj en OmniCAD» | 2026-12-30 |
| P-634 | 2 | Visor 3D › mostrar el color de cada cuerpo (el de `set_appearance`, como ya hace el export `.glb`); sin color, el acero de la app. Hoy pinta todo de un solo color | Abierto | Baja | Junto con P-629: `io_archivos/visor_html.py` tiene un color fijo en el shader | Sesión «Modelo de reloj en OmniCAD», 30/12 (leído en el código, sin probar en pantalla; anotado también en `D:/DISEÑOS BLENDER/BUGS_OMNICAD.md`) | 2026-12-30 |
| B-2312 | 2 | Plugin «Agujeros imprimibles» de fábrica: gota y holgura según la cara que apoya en la cama | Parcial | Media | Fase 1 construida y probada en `.worktrees/B-2269` (sin commit); falta integrar, suite en Linux, prueba del novato e impresión real de Gerardo | docs/plan_plugin_agujeros.md; docs/plan_plugin_agujeros_demo.html | 2026-12-24 |
| ASM-24 | 3 | Nuevo componente: Externo desde la tarjeta | Abierto | Baja | La tarjeta lo muestra en gris («No disponible»). Externo ya anda por MCP/CLI (`create_component external=true`: archivo nuevo junto al diseño, copia sin vínculo vivo) pero la tarjeta no lo pide. | `tests/test_asm18_nuevo_componente.py`; docs/brechas_ensamblar.md § ASM-18 | 2026-12-13 |
| P-436 | 3 | Mover › aviso de choque o contacto en vivo | Parcial | Alta | Hecho: aviso en vivo al arrastrar componentes con contactos prendidos (test_b505). Falta: el gizmo Mover de cuerpos sueltos (sin componente) y medir en Windows con piezas reales | pedido «Smart Gizmo» de Gerardo (fuera del repo) | 2026-12-11 |
| P-256 | 3 | Pantalla de Inicio (Gerardo, 4/12): Empezá, Continuá tu trabajo, Recientes y Recuperar | Parcial | Media | **Hecho (15/12):** rediseño integral sin sección de ejemplos en Inicio (quedan en la API y en Archivo), cabecera con logo y versión, acciones sin banda de ícono ni tarjeta teñida, favoritos, filtros, orden y vista cuadrícula/lista persistidas, menú completo por proyecto, soltar archivos sobre Inicio y accesos secundarios; verificado a 150 % y en temas claro y oscuro. Falta: la prueba del novato (UX-19) y que la miniatura guardada salga limpia sin rejilla ni ejes (hoy se captura del visor tal cual) | clon/omnicad/ui/pantalla_inicio.py; clon/tests/test_p256_pantalla_inicio.py; clon/tests/test_pestanas_documentos.py; capturas antes/despues_inicio en MODIFICADO | 2026-12-15 |
| P-196 | 3 | Nuevo documento: diálogo «¿Qué desea diseñar?» como Fusion: 6 tarjetas (Diseño de piezas, Diseño de ensamblaje, Diseño híbrido, Dibujo, Electrónica, Biblioteca de componentes), panel derecho con descripción, Tipo (pieza, con tooltip) y Sistema de unidades (mm g, cm g, m kg, in oz, ft lb, Personalizar), botones Cancelar / Crear nuevo y «Más información» (las pestañas de documento son P-255). Regla 16: lo no implementado (Electrónica, Biblioteca, etc.) en gris con «No disponible: <motivo>»; regla 14 (protocolo UX) | Abierto | Media | Sin programar. Prioridad 2: entra después de la 1 salvo que Gerardo diga «mandá» | Capturas de Gerardo 20/11: `~/coordinador/reportes/2026-11-20_que_desea_disenar/1-3.png` | 2026-11-20 |
| P-198 | 3 | Barra de navegación del visor (prioridad 2): Órbita libre/restringida, Mirar a, Desplazar, Zoom, Ventana de zoom/Ajustar (F6); Pantalla › Estilo visual (6, Ctrl+4..9), Entorno, Valor predefinido de gráficos, Efectos (cúpula, suelo, sombras, oclusión ambiental, anti-aliasing), Visibilidad del objeto (11 casillas), Cámara (ortogonal / perspectiva / perspectiva con caras ortogonales), Desfase de plano de suelo, Pantalla completa (Ctrl+Mayús+F); Varias vistas (Mayús+1). Lo que no ande, en gris (regla 16) | Sin verificar | Media | Comparar con OmniCAD cuando no quede prioridad 1 | Capturas de Gerardo 20/11: `~/coordinador/reportes/2026-11-20_barra_navegacion/4-14.png`; anotado sin auditar | 2026-11-20 |
| P-199 | 3 | Panel de datos (prioridad 2), adaptado a OmniCAD LOCAL (Gerardo: no copiar Fusion, que trabaja en la nube): «Mis datos recientes» con los `.omnicad` recientes (miniatura, nombre, fecha, versión); ficha de la versión con autor, fecha y carpeta donde está; historial de versiones locales (guardados) con Abrir / Crear hito / Copiar versión; alternar rejilla / lista. Sin nube ni caché sin conexión; lo que no ande, en gris con «No disponible: <motivo>» (regla 16); regla 14 | Sin verificar | Media | Anotado sin auditar; ver qué hay hoy (recientes, autoguardado) antes de especificar | Capturas de Gerardo 20/11: `~/coordinador/reportes/2026-11-20_panel_datos/15-18.png` | 2026-11-20 |
| P-22a | 3 | Modo seguro (contador de arranques fallidos) | Abierto | Media | Sin programar. | grep «modo seguro» y «arranques fallidos» en omnicad/: sin resultados | 2026-10-20 |
| P-23c3 | 3 | c) Grupos anidados (mover un grupo dentro de otro) | Abierto | Media | Opción grisada: sin grupos anidados. | omnicad/ui/acciones_navegador.py | 2026-10-20 |
| P-25f | 2 | f) INSPECCIONAR: análisis de pila de fijadores (Fastener Stack Analysis) | Abierto | Media | No existe. No aparece en las capturas de INSPECCIONAR. | docs/brechas_inspeccionar.md | 2026-11-01 |
| P-25h | 3 | h) SELECCIONAR: arrastre de componentes (casilla) | Abierto | Media | No existe la casilla. | grep «Arrastre de componentes» en omnicad/ui: sin resultados | 2026-10-20 |
| P-11g | 3 | d) Nombres de los cuerpos del .f3d (panel, aro_izq, perno_1) | Abierto | Alta | Están en el flujo de diseño pero no se encontró cómo ligarlos a cada cuerpo del SAB. | PROJECT_LOG.md:32; notas en privado/reportes/upgrades3/notas_flujo_diseno.md | 2026-10-20 |
| P-23c2 | 3 | c) Copiar y Cortar en el navegador (hoy grisados) | Abierto | Alta | No hay portapapeles paramétrico de cuerpos/pasos. | omnicad/ui/acciones_navegador.py:92 | 2026-10-20 |
| P-25e | 2 | e) ENSAMBLAR: Restricción de componentes y Relación de tangente | Abierto | Alta | No existen en la cinta. | omnicad/ui/cinta.py (grep «Restricción de componentes» y «tangente» en ENSAMBLAR: sin resultados) | 2026-10-31 |
| P-25e2 | 3 | e) Conjuntos de contacto y «Activar todos los contactos» (grisados) | Abierto | Alta | Botones grisados; misma brecha que SC6. | omnicad/ui/cinta.py:65 | 2026-10-20 |
| P-11h | 3 | Historial de operaciones del .f3d | Parcial | Muy alta | Descifrar las operaciones y sus referencias a perfiles y aristas. | tests/test_f3d_historial.py; omnicad/io_archivos/f3d_historial.py | 2026-10-26 |
| P-11m | 2 | Trazos abiertos, construcción, cotas, restricciones y nombres de los bocetos de un .f3d | Abierto | Muy alta | Leer esos datos del flujo de diseño propietario. | omnicad/io_archivos/f3d_bocetos.py | 2026-10-26 |
| P-11i | 3 | Referencias externas de un .f3z (diseños hijos referenciados) | Abierto | Muy alta | Se identifican las ocurrencias externas pero no se decodifica su disposición interna. | PROJECT_LOG.md:32 (upgrades3, SIN RESOLVER) | 2026-10-20 |
| P-12h | 2 | Hélice de boceto | Parcial | Media | Existe la espiral 2D; falta la hélice 3D (barrer/roscar a lo largo de ella). | omnicad/ui/modo_boceto.py:54; omnicad/ui/editor_boceto.py:1154; omnicad/ui/cinta_boceto.py:32 | 2026-10-20 |
| P-262 | 3 | Voronoi orgánico (Gerardo, 4/12): el sólido pasa a cáscara hueca de malla estanca, con aristas redondeadas y un agujero redondeado por celda de Voronoi, uniones suaves, lista para imprimir | Parcial | Media | Hecho en núcleo, operación, tarjeta (Sólido › Modificar) y `create_organic_voronoi`; cubo de 40 con 120 celdas: previa 2,8 s y Aceptar 2,2 s en la VPS con carga 11 (~180 mil triángulos; Windows midió 7 y 6 s antes de P-262b). P-262b: 1–2 agujeros enormes por cara mezclados con medianos y chicos, piel alisada; anda en esfera, cilindro, pieza con agujero y piezas reales (1 pieza estanca, < 3 s; motor_cohete 6,4 s); «Espesor mínimo» (Preferencias › impresion/pared_min_mm) y avisos de 1 renglón (grilla al tope, pared fina, partes sueltas). Grilla fina solo cerca de la piel: caja de 200×200×40 y cubo de 120 con 3 pasos en la pared de 2 mm, sin avisos (9 y 7,5 s). Falta: nervios más finos como en su foto, medir en Windows, la prueba de novato y que Gerardo lo mire; con su OK se borra la fila. Aristas cóncavas de piezas no convexas: el signo sale de la normal de la muestra más cercana | tests/test_voronoi_organico.py | 2026-12-04 |
| P-27-6 | 3 | Más formas para insertar (cono, pirámide, cuña, cápsula) | Parcial | Media | Agregar cono, pirámide, cuña y cápsula. La holgura en booleanas ya está: Combinar › Cortar › «Dejar holgura». | omnicad/api/herramientas_solido.py:327 (create_box); herramientas create_cylinder/sphere/torus | 2026-10-20 |
| P-612 | 2 | Sólido › Solevación «Suave» contra un cono da «La cara no se prolonga para «Suave»» (la 0.4.0 tampoco la hacía) | Abierto | Baja | Hacerla o explicar por qué no se puede | Auditor, `filas.md` de la tanda 25 | 2026-12-24 |

## Hallazgos de pruebas de uso

Abierto 5 · Parcial 5 · Sin verificar 1 (recontado con el cierre de H-117).

| ID | Nivel | Qué | Estado | Dificultad | Queda | Evidencia | Verificado |
|---|---|---|---|---|---|---|---|
| H-105 | 2 | Extruir superficie: extensión propia del lado 2 | Sin verificar | Media | Confirmar en Fusion Al objeto y Todo por lado antes de construir. | timeline/ops_superficie.py:100-151; ui/comandos/superficie.py:53-58 | 2026-11-06 |
| H-83 | 2 | Componente nuevo al Extruir, Revolucionar, Barrer y Solevar | Parcial | Media | Hechos: Extruir sólido y Solevar sólido y superficie (diálogo, API extrude/loft/create_surface_loft con operation=new_component, tests UI/API, doc regenerada). Falta Revolución, Barrido y superficie extruida. | timeline/operaciones.py (`en_componente_nuevo`); timeline/ops_solido.py (`_OpCrear._aplicar`); timeline/ops_superficie.py (`_OpSuperficie._nuevo`) | 2026-11-05 |
| H-84 | 2 | Extrusión delgada: cadena tangente y conicidad abierta | Parcial | Baja | Confirmar en Fusion real la conicidad de curvas abiertas (la Cadena tangente ya está) | `clon/tests/test_h84_cadena_tangente.py` | 2026-11-05 |
| H-121 | 2 | Solevación: Ángulo de despegue de 90° o más | Abierto | Media | Fusion acepta 100° y 150° desde la normal (medido; 89° también; 20×20 h30, Dirección w1: 100° → 22192,53 mm³; 150° → 18086,56). OmniCAD rechaza 90° o más en tres lugares: el núcleo (usa la tangente del ángulo), la API (`_condicion_borde`) y el anillo (tope 89,9°). Con 120 el núcleo dice «El ángulo de borde va entre −90° y 90°.» (`nucleo/superficies.py:1109`), que contradice el ángulo sin signo de P-147 (E11, `evidencias/reportes_pc/2026-12-07_solevacion/p147_120.jpg`). Va con B-478 (H-91 ya está en main). | `clon/omnicad/nucleo/solidos_crear_solevacion.py`; `clon/omnicad/api/herramientas_solido.py`; `clon/omnicad/ui/comandos/asas_extra.py`; `clon/tests/test_herramientas_solido.py` | 2026-12-07 |
| H-122 | 2 | Solevación con línea central y condiciones de borde como Fusion | Abierto | Alta | Medido en Fusion (cilindro r10 h30, línea central recta, Dirección 30°): peso 1 → 9738,70 mm³, peso 2 → 10072,45, peso 0,5 → 9579,07; r10→8 con 30°/−20° en los dos extremos → 7810,08; OmniCAD da ~+50 % (secciones auxiliares). Punto tangente con línea central: Fusion 3125,59 (peso 1) y 3875,19 (peso 2); OmniCAD da error. Fusion ignora la condición en la solevación cerrada (12880,53, igual que sin condición): OmniCAD da error claro. Siguen aproximados (venían de SUP-13): Dirección en un perfil del medio, perfiles que no se emparejan (rectángulo a círculo), cerrada con línea central y tramos rectos con guías. Meta ±0,5 %. | `clon/tests/test_h91_solevacion_condiciones.py`; `clon/omnicad/nucleo/superficies.py` | 2026-12-07 |
| H-4 | 2 | Insertar: catálogo local y Duplicar con uniones | Parcial | Media | Definir piezas y medidas; ampliar duplicado, asociación y destinos (ver ficha). | tests/test_derivacion.py; tests/test_duplicar_con_uniones.py | 2026-10-31 |
| H-76 | 3 | Exportar STEP y OBJ con colores de cuerpos y caras | Abierto | Media | Confirmar STEP en Fusion y exportar colores en ambos formatos. | clon/omnicad/nucleo/intercambio.py; clon/omnicad/io_archivos/exportar.py | 2026-11-05 |

## Boceto (auditoría contra la ayuda de Fusion, 2026-10-23)

Abierto 3 (H-110 de la fase 2 de CREAR y MODIFICAR; BOC-85 de REN-03b; BOC-86 de la vuelta de mouse). Plan por fases: [plan_boceto.md](../plan_boceto.md). Cada ID incluye su herramienta MCP/CLI, su test y la doc regenerada.

| ID | Nivel | Qué | Estado | Dificultad | Queda | Evidencia | Verificado |
|---|---|---|---|---|---|---|---|

## Superficie (auditoría contra Fusion, 2026-10-24)

Cada fila salió de comparar la pestaña SUPERFICIE con los artículos de la ayuda de Fusion (sección Fusion-Patch de `docs/fusion_docs/`) y de probar las 14 herramientas por MCP/CLI. Los bugs se reprodujeron; los scripts de prueba (`sonda*.py`) están en `evidencias/superficie_2026-10-24/`, fuera de git.

Parcial 3.

| ID | Nivel | Qué | Estado | Dificultad | Queda | Evidencia | Verificado |
|---|---|---|---|---|---|---|---|
| SUP-14 | 2 | Parche: peso de tangencia por arista | Parcial | Media | Implementar peso real G1/G2 por arista, con relleno parametrizado por el borde. | omnicad/nucleo/superficies.py; tests/test_superficie_fusion.py | 2026-10-31 |
| SUP-17 | 2 | Extender: valor por defecto de Fusion | Parcial | Baja | Usar Free Edges por defecto sin alterar recetas viejas. | omnicad/nucleo/superficies.py; tests/test_superficie_fusion.py | 2026-10-31 |
| SUP-32 | 2 | Superficie reglada sin Esquinas en inglete: Fusion redondea las esquinas entre las caras de aristas vecinas («Check Mitered Corners if you want to create sharp corners instead of rounded corners») | Abierto | Media | OmniCAD deja cada cara con su borde: en un lazo las caras solo se tocan en la esquina (desde B-392 comparten el vértice) y, si se cruzan, se rechaza. Falta la cara de esquina redondeada | `nucleo/superficies.reglada`; `scripts/fusion_docs.py ver "Create a ruled surface body" -s fusion-patch` | 2026-11-13 |

## Sólido (auditoría contra Fusion, 2026-10-24)

Cada fila salió de comparar la pestaña SÓLIDO (y PLÁSTICO, CONSTRUIR, INSPECCIONAR, INSERTAR, SELECCIONAR) con los artículos de la ayuda de Fusion (carpeta `fusion-model`) y de probar unas 70 herramientas por API con valores normales, de borde e inválidos. Los bugs se reprodujeron; los scripts (`s*.py`) están en `evidencias/solido_2026-10-24/`, fuera de git. Lo que ya estaba cargado (SC12, SC3, P-25d, P-25f, P-25g2, P-25i, P-25j) no se repite.

Abierto 2 · Parcial 3.

| ID | Nivel | Qué | Estado | Dificultad | Queda | Evidencia | Verificado |
|---|---|---|---|---|---|---|---|
| SOL-8 | 2 | Barrido exacto de un cuerpo sólido | Parcial | Alta | Reemplazar la aproximación por copias por un barrido exacto. | omnicad/nucleo/solidos_crear.py › `barrer`; tests/test_sol08_barrido.py | 2026-10-25 |
| SOL-22 | 3 | Retícula volumétrica dentro de un cuerpo | Parcial | Alta | OctetoTruss, Panal, paneles, asas y Restablecer; mejorar aproximaciones (ficha). | omnicad/nucleo/reticula.py; tests/test_sol22_reticula.py | 2026-11-01 |
| SOL-24 | 3 | Reconocer funciones en cuerpos importados | Parcial | Muy alta | Rehacer simetrías, patrones y revoluciones parciales; ampliar reconocimiento (ficha). | omnicad/nucleo/reconocer_funciones.py; tests/test_sol24_reconocer_funciones.py | 2026-10-25 |

## SUPERFICIE contra capturas de Fusion (2026-11-01)

| ID | Nivel | Qué | Estado | Dificultad | Queda | Evidencia | Verificado |
|---|---|---|---|---|---|---|---|
| SUP-27 | 2 | Cinta de SUPERFICIE como Fusion: ítems y nombres | Abierto | Media | Faltan Derivar, Patrón, Simetría, Llenado, Origen de la unión, Chaflán, Quitar, Material físico, Administrar y Lista de materiales. | docs/brechas_superficie.md § SUP-27; ui/cinta.py:128 | 2026-11-01 |
| SUP-30 | 2 | Valores por defecto de superficie y paneles de material | Abierto | Media | Agrupar, Eje de proyecto, Anular recorte, Alargar y biblioteca de Material físico (el panel Aspecto ya está completo: `tests/test_aspecto_panel.py`). | docs/brechas_superficie.md § SUP-30 | 2026-11-01 |

## ENSAMBLAR contra capturas de Fusion (2026-11-01)

| ID | Nivel | Qué | Estado | Dificultad | Queda | Evidencia | Verificado |
|---|---|---|---|---|---|---|---|
| ASM-17 | 2 | Restricción de componentes | Parcial | Muy alta | Ampliar Tangente (cono, toro o círculo con algo que no sea un plano, curvas libres) y animar/editar límites (ficha). | `tests/test_asm17_alinear.py`; `tests/test_asm17_resolver_todas.py`; `clon/omnicad/timeline/ops_ensamblar.py` | 2026-11-12 |

## Capturas de Fusion sin clasificar (2026-11-02)

Salen de las 674 capturas del escritorio, ya ordenadas en `analisis/capturas_fusion/` (índice: `INDICE.md`; las ya hechas se borraron, ver `borradas.tsv`). Abierto 10 · Bloqueado 2. Especificación: mirar las capturas de su sección y `scripts/fusion_docs.py buscar`.

| ID | Nivel | Qué | Estado | Dificultad | Queda | Evidencia | Verificado |
|---|---|---|---|---|---|---|---|
| CF-6 | 3 | Diálogo «¿Qué desea diseñar?» al crear un diseño | Abierto | Media | Elegir tipo, sistema de unidades y plantilla (H-5). | grep «Qué desea» en omnicad/: sin resultados; capturas `INTERFAZ/Nuevo_diseno*` | 2026-11-02 |

## Ensamblar (auditoría contra Fusion, 2026-10-25)

Cada fila salió de comparar ENSAMBLAR (uniones, componentes, grupo rígido, vínculos, estudio de movimiento) con los artículos de la ayuda de Fusion (carpeta `fusion-assemble`), de probar unas 60 llamadas por API (`evidencias/ensamble_2026-10-25/a*.py`) y de usar la ventana real como una persona (`scripts/prueba_ui/ensamblar.py`, 224 comprobaciones). Lo que ya estaba cargado (P-25e, P-25e2, SC6, SC7, SC8, SC15, H-4, H-5, H-19, F8, P-6d) no se repite.

Abierto 1 · Parcial 1.

| ID | Nivel | Qué | Estado | Dificultad | Queda | Evidencia | Verificado |
|---|---|---|---|---|---|---|---|
| ASM-16 | 2 | Arrastrar componentes: elegir con algo sin capturar | Parcial | Alta | Lazos cerrados, Ctrl+arrastrar para girar un libre y varios a la vez ya andan. Queda: con algo sin capturar, elegir en el visor sigue en pausa hasta Capturar o Revertir (en Fusion se sigue eligiendo). | omnicad/timeline/posicion.py; tests/test_asm16_arrastre.py; tests/test_asm16_ventana.py | 2026-12-12 |


## Asas de arrastre (gizmos) contra la ayuda de Fusion (auditoría 2026-10-26)

Se recorrieron los 148 comandos del catálogo y las cintas: 44 tienen asas (`Comando.manipuladores`) y 104 no. Acá solo están los que **la ayuda de Fusion dice que tienen manipulador** y OmniCAD no (o los tiene incompletos). Los comandos sin asa en Fusion (Alinear, Simetría, Combinar, Dividir, ejes, planos por puntos, análisis de color, etc.) quedan fuera a propósito. Las asas se arman con `ui/manipuladores.py` (Flecha, Angulo, AsaRadial, Posicion, Triada y las de calcomanía: giro, codo de escala y volteos). Cada gizmo lleva su prueba en `tests/` y en la pieza `asas` de `scripts/prueba_ui/`. Ya resueltos (están en el Registro): Lienzo, Calcomanía, las asas de Revolución de superficie y Reglada (SUP-25) y el tope de Extender (SUP-26). El que ya tiene fila propia: FU-4 (asas de Extruir).

| ID | Nivel | Qué | Estado | Dificultad | Queda | Evidencia | Verificado |
|---|---|---|---|---|---|---|---|

## Fusion 360

Abierto 1 · Parcial 1. Especificación: [brechas_fusion.md](../brechas_fusion.md).

| ID | Nivel | Qué | Estado | Dificultad | Queda | Evidencia | Verificado |
|---|---|---|---|---|---|---|---|
| FU-14 | 2 | Timeline: ocultar pasos inactivos y cambiar a modelado directo | Abierto | Alta | Falta el modo sin historial («Cambiar a modelado directo»); el componente activo con su filtro ya está (ASM-9). | ui/panel_timeline.py; ui/acciones_navegador.py:164 | 2026-10-21 |
| FU-8 | 3 | Historial de pasos al abrir un .f3d | Parcial | Muy alta | Descifrar el flujo de diseño o traducirlo con la API de Fusion (P-11h). | omnicad/io_archivos/f3d_historial.py; integraciones/fusion/OmniCADPuente (parámetros con Fusion) | 2026-10-26 |

## FreeCAD

Abierto 1 · Parcial 2 · Bloqueado 1. Especificación: [brechas_freecad.md](../brechas_freecad.md).

| ID | Nivel | Qué | Estado | Dificultad | Queda | Evidencia | Verificado |
|---|---|---|---|---|---|---|---|
| F6 | 3 | Rebanar: N cortes paralelos como curvas, caras o láminas | Abierto | Media | Operación y comando de serie de cortes paralelos con salida a bocetos o cuerpos finos | sin código (grep rebanar/slice); existen dividir_cuerpo y cortar_plano de malla | 2026-10-20 |
| F2 | 3 | Revisar geometría con botón Reparar | Parcial | Media | Lista con clic por problema que resalta la pieza; mapa de color del espesor | 4fca4c7; nucleo/revision.py; ui/comandos/revision.py; api check_geometry, repair_body; tests/test_revision.py; tests/test_api_revision.py | 2026-10-20 |
| F8 | 3 | Uniones de transmisión con relación automática | Parcial | Media | Tipos propios para cremallera-piñón, tornillo y correa. | timeline/ops_ensamblar.py:461; api/herramientas_ensamble.py:642 | 2026-10-20 |
| F21 | 3 | Fragmentos booleanos, XOR, conectar e incrustar forma | Bloqueado | Media | Solo si el usuario lo pide: fragmentos, XOR y conectar/incrustar/recortar forma | sin código (grep xor/fragmento) | 2026-10-20 |

## Plasticity

Parcial 1. Especificación: [brechas_plasticity.md](../referencia/brechas_plasticity.md).

| ID | Nivel | Qué | Estado | Dificultad | Queda | Evidencia | Verificado |
|---|---|---|---|---|---|---|---|
| PL8 | 3 | Instancias que comparten geometría y Realizar instancias | Parcial | Media | Instancias de curvas de boceto y de operaciones del timeline | 4b50c6f; nucleo/solidos_crear.py:2793; api realize_copies; tests/test_pl8_instancias.py | 2026-10-20 |

## Blender

Abierto 2 · Parcial 2. Especificación: [brechas_blender.md](../referencia/brechas_blender.md).

| ID | Nivel | Qué | Estado | Dificultad | Queda | Evidencia | Verificado |
|---|---|---|---|---|---|---|---|
| B12 | 3 | Esparcir copias sobre una superficie | Abierto | Media | Tipo «Sobre superficie» del Patrón con densidad y semilla | timeline/ops_solido.py OpPatron: rectangular, circular, ruta, puntos; sin esparcir | 2026-10-20 |
| B10 | 3 | Ajustar a superficie (Shrinkwrap) | Abierto | Alta | Llevar curvas, mallas o puntos a una superficie (más cercano, eje o normal) | sin código (grep shrinkwrap/ajustar a superficie) | 2026-10-20 |
| B2 | 3 | Revisión de impresión 3D (espesor, voladizos, aristas filosas) | Parcial | Media | Lista con clic por problema y mapa de color sobre la pieza | 4fca4c7; nucleo/revision.py revisar_impresion; api check_printability; tests/test_revision.py; tests/test_api_revision.py | 2026-10-20 |
| B7 | 3 | Imán (snapping) completo en el visor | Parcial | Alta | Barra de imanes: vértice, arista, cara, centro de arista, perpendicular, varios a la vez Gerardo 11/12: enganche al arrastrar la tríada de Mover/copiar (reusar `timeline/enganche.py`). | ui/manipuladores.py:51,297-347 (enganche a centro de cara, esquinas y puntos medios al ubicar); tríada de Mover/copiar con `Modelo` de enganche, esfera y flechas (test_p453_iman_mover); falta la barra de imanes | 2026-10-20 |

## Rhino 8

Abierto 5 · Parcial 3. Especificación: [brechas_rhino.md](../referencia/brechas_rhino.md).

| ID | Nivel | Qué | Estado | Dificultad | Queda | Evidencia | Verificado |
|---|---|---|---|---|---|---|---|
| RH1 | 3 | Mezcla de superficies con continuidad G0 a G3 | Abierto | Alta | Mezclar bordes con continuidad por lado y radio o tensión variable | sin código (grep mezclar/blend en superficies); existen parche, reglada y sup_empalme | 2026-10-20 |
| RH2 | 3 | Igualar superficie o curva (Match) | Abierto | Alta | Mover un borde hasta coincidir en posición, tangencia o curvatura con otro | sin código (grep); solo reemplazar_cara sin continuidad | 2026-10-20 |
| RH4 | 3 | Desenrollar y solevación desarrollable | Abierto | Alta | Aplanar superficies desarrollables con mapa de distorsión y exportar a DXF | sin Unroll ni Squish (grep) | 2026-10-20 |
| RH5 | 3 | Editar agujeros y caras de un cuerpo sin historial | Abierto | Alta | Mover, copiar y cambiar Ø o profundidad de un agujero existente; mover cara o arista | existen desfase_cara y borrar_caras; sin edición de agujeros existentes (grep) | 2026-10-20 |
| RH7 | 3 | Deformar: fluir, doblar, torcer, cónico, jaula, caída suave | Abierto | Muy alta | Operación Deformar con tipos, vista previa viva y manipulador | sin código (grep deformar/flow/bend/twist) | 2026-10-20 |
| RH6 | 3 | Seleccionar por criterio | Parcial | Media | Duplicados, objetos chicos, malos, no manifold, planos, por color o material | ui/ventana.py:420-421; ui/cinta.py:69-70; api find_edges, find_faces con selectores | 2026-10-20 |
| RH8 | 3 | Más superficies: red de curvas, entre curvas, cortina, por puntos | Parcial | Alta | Red, entre curvas, extrusión a un punto, cortina y por puntos. | ui/comandos/superficie.py:311; tests/test_comandos_superficie.py | 2026-10-20 |
| RH9 | 3 | Editar por puntos de control (curvas y caras) | Parcial | Alta | Mover CV de curvas 3D y caras, insertar nudo, cambiar grado, reconstruir, caída suave | restricciones/boceto.py:198 (spline de control en bocetos con pesos y nudos); ui/editor_boceto.py:2654 | 2026-10-20 |

## SolidCraft

Abierto 4 · Parcial 1. Especificación: [brechas_solidcraft.md](../brechas_solidcraft.md).

| ID | Nivel | Qué | Estado | Dificultad | Queda | Evidencia | Verificado |
|---|---|---|---|---|---|---|---|
| SC6 | 3 | Conjuntos de contacto en uniones y estudio de movimiento | Abierto | Alta | Los comandos de contacto ya andan (`tests/test_h119_contactos.py`); falta el contacto en el estudio de movimiento. | omnicad/ui/cinta_datos.py:54-57 | 2026-12-26 |
| SC8 | 3 | Uniones con relación: leva y tornillo | Abierto | Alta | Leva (cuchilla, rodillo, plano) y tornillo; hoy solo engranaje y cremallera. | omnicad/api/herramientas_ensamble.py:645 (create_motion_link solo ratio) | 2026-10-20 |
| SC3 | 3 | Nombres persistentes por historia del kernel | Abierto | Muy alta | Usar Modified/Generated de OpenCascade para nombrar caras y aristas. | omnicad/timeline/entidades.py (firma geométrica tolerante); sin BRepTools_History | 2026-10-20 |
| SC1 | 3 | Suite de piezas de referencia con valores analíticos | Abierto | Media | Faltan esperado.json con fórmulas cerradas (Pappus, Steiner) y la herramienta run_reference_tests. | Los tests comprueban valores sueltos por archivo; [SC1](../brechas_solidcraft.md) | 2026-12-10 |
| SC5 | 3 | Configuraciones: material por cuerpo y renombrado robusto | Parcial | Media | Agregar material/aspecto por cuerpo y robustez al renombrar. | omnicad/timeline/documento.py:168-170,403; tests/test_administrar.py | 2026-10-20 |

## C++

Bloqueado 1. Especificación: [plan_cpp.md](../plan_cpp.md).

| ID | Nivel | Qué | Estado | Dificultad | Queda | Evidencia | Verificado |
|---|---|---|---|---|---|---|---|
| CPP-F2 | 3 | Fase 2 spike C++: módulo que recibe un TopoDS_Shape de OCP | Bloqueado | Media | Falta permiso para bajar cabeceras OCCT 8.0 y pybind11 >= 3. | docs/plan_cpp.md:75-82 | 2026-10-20 |

## Detalle de lo abierto

### P-11h · Historial de operaciones del .f3d

- **Historia (movida de la fila, 2026-11-13):** **Qué:** d) Historial de operaciones del .f3d (traducir el timeline de Fusion) **Queda:** Los cuerpos entran como operación base y los bocetos como pasos; la tabla de tipos del flujo (BINCHA: 44 extrusiones, 14 empalmes, 9 chaflanes…) se declara al abrir. Las operaciones no se descifran: qué perfil usa cada extrusión y qué aristas toca cada empalme son recetas de nombre persistente que solo Fusion resuelve, y el archivo guarda solo el B-rep final (`docs/f3d_formato.md`: dos caminos probados). **Evidencia:** tests/test_f3d_historial.py::test_abrir_un_f3d_con_historial_avisa_lo_que_no_se_tradujo; omnicad/io_archivos/f3d_historial.py

### P-11l · Bocetos de un .f3d con varios componentes

- **Historia (movida de la fila, 2026-11-13):** **Qué:** Bocetos de un .f3d con varios componentes **Queda:** El bloque `.smb` de bocetos no dice de qué componente es y la caja de los cuerpos no alcanza (415 de 418 perfiles de CARTERA GOTICA caen en más de un componente): hoy no se importan y se avisa. Hay que ligar cada `BREP.*.smb` con su componente leyendo los registros del flujo de diseño. **Evidencia:** omnicad/io_archivos/f3d_nativo.py (_bocetos_ubicados); tests/test_f3d_bocetos.py::test_con_varios_componentes_los_bocetos_no_se_importan_y_se_avisa

### P-11m · Datos de los bocetos de un .f3d

- **Historia (movida de la fila, 2026-11-13):** **Qué:** Trazos abiertos, construcción, cotas, restricciones y nombres de los bocetos de un .f3d **Queda:** El `.smb` solo guarda las regiones cerradas: los bocetos importados no traen los trazos que no cierran región, la geometría de construcción, las cotas («4 mm», «120 mm»…) ni las restricciones, y se llaman Boceto1… Todo eso está en el flujo de diseño propietario. **Evidencia:** omnicad/io_archivos/f3d_bocetos.py

### P-27-6 · Más formas para insertar

- **Historia (movida de la fila, 2026-11-13):** **Qué:** Booleanas con holgura y formas listas para insertar (cono, pirámide, cuña, cápsula…) **Queda:** Existen create_box/cylinder/sphere/torus; faltan holgura en booleanas y las demás formas. **Evidencia:** omnicad/api/herramientas_solido.py:327 (create_box); herramientas create_cylinder/sphere/torus

### H-105 · Extruir superficie: extensión propia del lado 2

- **Historia (movida de la fila, 2026-11-13):** **Qué:** Extruir superficie «Dos lados»: tipo de extensión propio del lado 2 (Al objeto, Todo) **Queda:** Gemelo de H-81 (resuelto en el sólido el 2026-11-06). En superficie el lado 2 sigue siendo solo una distancia: `OpSupExtruir`, el panel y `create_surface_extrude` no tienen `extension2`/`hasta2`. La ayuda de Fusion para superficie dice «distances for each side independently» y no aclara si la extensión también va por lado: confirmarlo en Fusion antes de construir. **Evidencia:** timeline/ops_superficie.py:100-151; ui/comandos/superficie.py:53-58; api/herramientas_superficie.py:75-125; docs/fusion_docs (Extrude a surface body)

### H-83 · Componente nuevo al crear sólidos y superficies

- **Historia (movida de la fila, 2026-11-13):** **Qué:** Extruir, Revolución, Barrido y Solevación: operación «Componente nuevo» (sólido y superficie) **Queda:** Fusion crea el cuerpo en un componente nuevo (diseño híbrido) en las cuatro herramientas (ayudas `Revolve reference`, `Sweep reference` y `Loft reference`, también en superficie). Hoy hay cuerpo nuevo, unir, cortar e intersecar; el componente se arma después con `create_component`. **Evidencia:** timeline/operaciones.py:32 (`OPERACIONES_CUERPO`); api/herramientas_solido.py:183
- **2026-12-07 (H-83, Solevación):** «Componente nuevo» en Solevar sólido y superficie. `en_componente_nuevo` (operaciones.py) es común a Extruir, `_OpCrear._aplicar` y `_OpSuperficie._nuevo`: para Revolución, Barrido y superficie extruida falta solo exponer la opción (OPCIONES, diálogo y API) con sus tests. **Evidencia:** tests/test_comandos_crear.py::test_h83_solevacion_crea_componente_en_un_paso; tests/test_api_superficie.py::test_h83_surface_loft_new_component

### H-84 · Extrusión delgada: cadena tangente y conicidad abierta

- **Historia (movida de la fila, 2026-11-13):** **Qué:** Extrusión delgada: Cadena tangente y conicidad con perfil abierto **Queda:** Falta la casilla Tangent Chain (elegir de una vez las curvas tangentes). La conicidad con perfil abierto da error; la ayuda no la restringe al tipo: confirmarlo en Fusion antes de hacerla. **Evidencia:** ui/comandos/solido.py:33-35; nucleo/solidos_crear.py:487

### H-4 · Insertar: catálogo local y Duplicar con uniones

- **Historia (movida de la fila, 2026-11-13):** **Qué:** Insertar: derivación y Duplicar con uniones hechos; falta el catálogo de piezas **Queda:** Falta un catálogo local de piezas estándar más allá de las fijaciones (rodamientos, perfiles, pasadores…; sin servicios en línea): hay que decidir qué piezas y sus medidas. Duplicar con uniones copia un componente por vez, las copias son independientes (sin instancias asociativas) y no tiene los modos de destino «Entre dos caras» e «Intersección de dos aristas» ni «Borrar último duplicado». **Evidencia:** ui/cinta.py:59 (Duplicar con uniones); api/herramientas_ensamble.py (duplicate_with_joints); ui/comandos/derivacion.py:16; api/herramientas_documento.py:322 (insert_derive); tests/test_derivacion.py; tests/test_duplicar_con_uniones.py; nucleo/fijaciones.py (solo fijaciones)

### H-76 · Colores en STEP y OBJ

- **Historia (movida de la fila, 2026-11-13):** **Qué:** Exportar STEP y OBJ con los colores (cuerpos y caras pintadas) **Queda:** El STEP se escribe sin colores (`escribir_step` usa STEPControl, no la versión con XCAF) y el OBJ sin .mtl; el glTF sí los lleva. Comprobar en Fusion qué colores guarda su STEP antes de construir. El 3MF multicolor es P-27-11. Ver docs/brechas_aspecto.md. **Evidencia:** clon/omnicad/nucleo/intercambio.py (`escribir_step`); clon/omnicad/io_archivos/exportar.py (`exportar_obj`)

### SUP-14 · Parche: peso de tangencia por arista

- **Historia (movida de la fila, 2026-11-13):** **Qué:** Parche: peso de tangencia por arista **Queda:** Hecho: continuidad por arista (Agrupar aristas), rieles y puntos interiores e Invertir normal (`create_patch`: group_edges, edge_continuity, interior, flip). Falta el peso de tangencia (Tangency Weight, G1 y G2) por arista. Intento acotado (2026-10-31): `MakeFilling.Add`, `GeomPlate_*Constraint` y `GeomFill_ConstrainedFilling` no tienen peso (los criterios G0/G1/G2 son tolerancias; Coons es de 3 o 4 lados y calcula solo el largo de la derivada). `Plate_Plate` sí acepta una derivada con valor explícito, pero la placa es una altura sobre un plano medio: con G1 la pendiente la fija la cara de soporte y el largo de la tangente no existe en esa parametrización. Un peso real pide un relleno parametrizado por el borde; el atajo (puntos o secciones auxiliares sobre la tangente, como en la solevación) es una aproximación y no se simuló. Ayuda: Patch open areas on a surface body. Evidencia local: `evidencias/sup14_peso_2026-10-31/` (fuera de git). **Evidencia:** omnicad/nucleo/superficies.py (`parche`); tests/test_superficie_fusion.py::test_parche_continuidad_por_arista_y_guias_interiores

### SUP-17 · Extender: valor por defecto de Fusion

- **Historia (movida de la fila, 2026-11-13):** **Qué:** Extender: alineación libre en caras curvas y valor por defecto de Fusion **Queda:** Hecho: Alineación de bordes del tipo Natural (`edge_alignment`): «alinear» (G1, lo de siempre y el valor por defecto) y «libre» (G0: además extiende una cara no rectangular en UV; plana con una franja tangente, curva —esfera, cilindro, cono, toroide, B-spline— sobre su propia superficie; un parche de relleno plegado fuera de sus límites cae a la franja tangente plana). Falta solo que el valor por defecto sea el de Fusion (Free Edges): se dejó «alinear» a propósito, porque cambiarlo haría que las recetas viejas den otro resultado (decisión de la tanda 1). Ayuda: Extend a surface body. **Evidencia:** omnicad/nucleo/superficies.py (`extender`, `_extension_libre`); tests/test_superficie_fusion.py::test_extender_alineacion_libre_en_una_cara_curva_no_rectangular

### SOL-8 · Barrido exacto de un cuerpo sólido

- **Historia (movida de la fila, 2026-11-13):** **Qué:** Barrido sólido: Ruta + Superficie guía, Barrido de cuerpo, orientación Alineada y cadena tangente **Queda:** El barrido de un cuerpo sólido es aproximado: une copias del cuerpo a lo largo de la ruta (error de escalonado ≈2 % en un arco; corregido 2026-11-16: queda 0,7 % ABAJO del volumen real, 575,24 contra 4·(16+41π) = 579,22). Probé dos caminos exactos y ninguno anda: (1) `BRepOffsetAPI_MakePipe` de cada cara del cuerpo más el cuerpo inicial devuelve un sólido nulo e inválido para las caras que contienen la tangente de la ruta (en un cuarto de arco da 535,6 contra 566,65 exactos); (2) `MakePipeShell` con la cara como perfil recoloca el perfil de forma impredecible según la orientación de la cara (se ve en las cajas envolventes de los barridos). Test que lo muestra: `test_barrido_de_cuerpo_en_arco_se_acerca_al_volumen_exacto_y_la_via_por_caras_se_queda_corta`. **2026-11-16 (E2):** tercer camino, también sin éxito: `MakePipeShell` con el vértice del inicio de la ruta reubica la cara igual que MakePipe; una solevación suave por cara entre copias exactas de su borde (con los marcos de las copias) ubica bien las caras que cruzan la ruta, pero las casi tangentes se pliegan y su lámina (r 22→22,09 en el arco) se pierde, y la unión sale inválida. OpenCascade no tiene volumen barrido (envolvente); el camino que queda es partir cada cara por su silueta respecto del movimiento, que es un proyecto grande. Ya están Ruta + Superficie guía, orientación Alineada, `sweep_bodies` (aproximado) y la selección encadenada de aristas de cuerpo. **Evidencia:** omnicad/nucleo/solidos_crear.py › `barrer`; tests/test_sol08_barrido.py

### SOL-22 · Retícula volumétrica dentro de un cuerpo

- **Historia (movida de la fila, 2026-11-13):** **Qué:** Retícula volumétrica (giroide o cruz) dentro de un cuerpo **Queda:** Ya están Cruz, Celda X, X 2.5D y a medida (sólido; solidez hasta donde la geometría de la celda llega: la Celda X llega a 99 %, la Cruz a 90 % y no a 95 %), Gyroid, Schwarz P y Schwarz D (malla, también sobre una malla cerrada), solidez en gradiente por una ruta, zona de desfase con mezcla y mover/girar las celdas. Quedan aproximaciones con su salida: la malla achaflana las aristas vivas un paso de grilla (≈3 % de volumen en un cilindro a 2 mm; se afina con `resolution` a costa de tiempo y memoria); en 2.5D con solidez variable el espesor cambia por capa de celdas, no de forma continua; con solidez variable las barras no se unen punta a punta y se llega antes al tope de 800 barras (subir la celda). Comparado con las capturas de Fusion: faltan OctetoTruss y Panal, las pestañas Configuración, Solidez y Desfase, el manipulador para mover y girar, y Restablecer. **Evidencia:** omnicad/nucleo/reticula.py; tests/test_sol22_reticula.py; docs/brechas_extensiones.md

### SOL-24 · Reconocer funciones en cuerpos importados

- **Historia (movida de la fila, 2026-11-13):** **Qué:** Reconocer funciones (Find Features) en cuerpos importados **Queda:** Rehace como pasos del timeline (`rebuild_features`, verificado por volumen y caja) los agujeros, empalmes y chaflanes. La extrusión (un prisma, con sus agujeros pasantes en el perfil) también se rehace como boceto + extrusión (`rebuild_features types=[extrude]`). La revolución de 360° también se rehace (`rebuild_features types=[revolve]`, 18/12): un plano por el eje corta al cuerpo (proyección «intersecar»), una línea sobre el eje parte el corte en dos mitades y se gira la de un lado; las revoluciones parciales, las simetrías y los patrones se reconocen y se informan, pero no se rehacen: los patrones exigirían quitar copias y rearmarlas con su patrón. Faltan simetría en planos que no sean X, Y o Z por el centro, patrones radiales y extrusiones escalonadas. **Evidencia:** omnicad/nucleo/reconocer_funciones.py; tests/test_sol24_reconocer_funciones.py

### ASM-17 · Restricción de componentes

- **Historia (movida de la fila, 2026-11-13):** **Qué:** Restricción de componentes: Alinear, Ángulo, Centro y Tangente **Queda:** Hechos Alinear, Ángulo, Centro y Tangente (2026-11-12): paso `restriccion` del timeline (`OpRestriccion`), herramienta `constrain_components` (`type` align, angle, center o tangent; `angle_reference`, `geometry1b`/`geometry2b`), comando y botón de ENSAMBLAR: caras coplanares, ejes concéntricos y puntos coincidentes con desfase y voltear; ángulo entre caras, aristas o ejes, con referencia de ángulo opcional; centro de una cara (o del plano medio de dos) entre las dos caras del otro componente, con voltear; tangente entre caras planas, cilíndricas, esféricas, cónicas y toroidales, aristas rectas y circulares, ejes y vértices, con «Todas las caras» (apagado exige que las caras se toquen); tabla de filas (`rows` en la API, «+ Agregar restricción» en el panel): se resuelven todas a la vez y el conflicto se avisa; cada fila lleva su nombre y su desfase (editables en la lista del panel y en `rows`), y un parámetro que solo cita el desfase de una fila extra recalcula el paso; límites de desfase por fila en Alinear y Ángulo (`offset_min`, `offset_max`, `offset_as_rest`; recorta y avisa, con apoyo es error); vista previa al pasar el cursor por la geometría del componente 2 (`PREVIA_SOBRE`, como «Preview On Hover»); y aviso con el nombre de cada unión que une un componente movido con otro que no se movió. Falta: Tangente con curvas libres (hoy error claro) y cono, toro o círculo con otra cosa que un plano, animar los límites («Preview Limits») y editarlos después desde el navegador. Hecho (2026-12-12): «Solve All Constraints» (`resolver_todas`, API `solve_all`, casilla del comando): tras mover, las restricciones anteriores del timeline se vuelven a cumplir hasta que ninguna se mueve (`OpRestriccion._con_anteriores`; sin convergencia, error que las nombra); apagada por defecto y sin vista previa al pasar el cursor mientras está encendida (como Fusion). El conflicto con una unión ya se comprueba en la geometría (2026-11-13): avisa cuánto se separó, y no avisa si la unión sigue cumpliéndose. **Evidencia:** docs/brechas_ensamblar.md § ASM-17; `tests/test_asm17_alinear.py`; `clon/omnicad/timeline/ops_ensamblar.py` (`OpRestriccion`)

### CF-6 · Diálogo al crear un diseño

- **Historia (movida de la fila, 2026-11-13):** **Qué:** Diálogo «¿Qué desea diseñar?» al crear un diseño **Queda:** Tipo (piezas, ensamblaje, híbrido, dibujo), sistema de unidades y plantilla. Hoy `nuevo()` crea siempre un diseño vacío. Relacionada con H-5. **Evidencia:** grep «Qué desea» en omnicad/: sin resultados; capturas `INTERFAZ/Nuevo_diseno*`

### ASM-16 · Arrastrar componentes: elegir con algo sin capturar

- **Qué:** con una posición sin capturar, elegir en el visor (clic, resaltado, ventana de selección, pulsación larga) queda en pausa hasta Capturar o Revertir; en Fusion se sigue eligiendo. **Queda:** que los caminos de elección (`elegir_entidad`, resaltado, banda) lleven el rayo al espacio de cada cuerpo con `transformaciones`, como ya hace `cuerpo_bajo_cursor`. **Hecho (2026-12-12):** lazos cerrados al arrastrar (el lazo sigue cerrado o el movimiento se rechaza), Ctrl+arrastrar gira un componente libre alrededor del punto agarrado y se captura como Posición inicial, y arrastrar un componente de varios elegidos los lleva a todos (`drag_component` con `rotation` y `components`). **Evidencia:** omnicad/ui/visor3d.py (`_sin_capturar`); tests/test_posicion_ventana.py::test_sin_capturar_ni_el_resaltado_ni_el_clic_eligen_la_posicion_vieja

### FU-14 · Timeline: pasos inactivos y modelado directo

- **Historia (movida de la fila, 2026-11-13):** **Qué:** Engranaje del timeline: «Ocultar pasos inactivos» y «Cambiar a modelado directo» **Queda:** Falta un modo sin historial (el componente activo ya filtra el timeline); el engranaje ya existe con «Muestra de color por componente» **Evidencia:** ui/panel_timeline.py (engranaje con una sola opción); ui/acciones_navegador.py:164 («Cambiar al modelado directo» grisado)

### FU-8 · Historial de pasos al abrir un .f3d

- **Historia (movida de la fila, 2026-11-13):** **Qué:** Historial de pasos al abrir un .f3d **Queda:** Los bocetos entran como pasos y el historial se declara al abrir (P-11h). Falta descifrar el flujo de diseño de Fusion o traducirlo con su API pública (el puente con Fusion abierto). **Evidencia:** omnicad/io_archivos/f3d_historial.py; integraciones/fusion/OmniCADPuente (parámetros con Fusion)

### F8 · Uniones de transmisión con relación automática

- **Historia (movida de la fila, 2026-11-13):** **Qué:** Uniones de transmisión (engranaje, cremallera-piñón, tornillo, correa) **Queda:** Tipos de unión propios que calculen la relación solos (cremallera-piñón, tornillo, correa) **Evidencia:** timeline/ops_ensamblar.py:461 OpVinculoMovimiento (factor manual); api/herramientas_ensamble.py:642 create_motion_link; create_gear_pair crea el vínculo con la relación de dientes

### RH6 · Seleccionar por criterio

- **Historia (movida de la fila, 2026-11-13):** **Qué:** Seleccionar por criterio (duplicados, no manifold, planos, color) **Queda:** Duplicados, objetos chicos, malos, no manifold, planos, por color o material **Evidencia:** ui/ventana.py:420-421 (Seleccionar por nombre y por tamaño); ui/cinta.py:69-70; api find_edges, find_faces con selectores

### RH8 · Más superficies

- **Historia (movida de la fila, 2026-11-13):** **Qué:** Más superficies: red de curvas, entre curvas, cortina, por puntos **Queda:** Red de curvas, entre curvas, extrusión a un punto, cortina, superficie por puntos **Evidencia:** timeline/ops_superficie.py:104 OpParche (cubre algo de EdgeSrf); ui/comandos/superficie.py:311; tests/test_comandos_superficie.py

### SC3 · Nombres persistentes por historia del kernel

- **Historia (movida de la fila, 2026-11-13):** **Qué:** Nombres persistentes por historia del kernel **Queda:** Usar Modified/Generated de OpenCascade para nombrar caras y aristas. Ejemplo (2026-10-24): borrar un agujero rompe el empalme de las aristas paralelas a Z que viene después (REFERENCE_LOST). **Evidencia:** omnicad/timeline/entidades.py (firma geométrica tolerante); sin BRepTools_History

### SC5 · Configuraciones: material por cuerpo y renombrado

- **Historia (movida de la fila, 2026-11-13):** **Qué:** Configuraciones: tabla de filas con parámetros, supresiones y material **Queda:** Falta material/aspecto por cuerpo en la fila y robustez al renombrar (la herramienta manage_configurations ya existe). **Evidencia:** omnicad/timeline/documento.py:168-170,403; tests/test_administrar.py::test_configuraciones_aplican_parametros_y_supresion
