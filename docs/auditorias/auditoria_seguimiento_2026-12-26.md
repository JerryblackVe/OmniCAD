# Auditoría del seguimiento (2026-12-26)

Base: `main` 0ec971a51. Lectura de código, sin probar la ventana. Veredicto de cada fila: [auditoria_seguimiento_2026-12-26_veredictos.tsv](auditoria_seguimiento_2026-12-26_veredictos.tsv).

## Resultado

| Veredicto | bugs | mejoras | faltantes | después | Total |
|---|---|---|---|---|---|
| Resuelta (en main) | 11 | 4 | 1 | 3 | 19 |
| Arreglada, sin integrar | 13 | 3 | 3 | 0 | 19 |
| Vigente | 214 | 129 | 64 | 210 | 617 |
| No se pudo comprobar | 67 | 30 | 1 | 8 | 106 |
| Ya no válida | 2 | 5 | 2 | 9 | 18 |

592 filas se leyeron contra el código. Las otras 187 son control mecánico (puestas o verificadas hace días, sin commit posterior que las nombre).

## Nivel 1

| ID | Veredicto | Qué |
|---|---|---|
| B-1333 | Resuelta (en main) | Tests › en la PC (Windows) fallan 14 pruebas que lanzan un plugin de verdad, también sin… |
| B-478 | Vigente | Solevación: línea central curva −3 a −5,5 % contra Fusion; se rechazan Dirección 90°, pes… |
| B-1085 | Vigente | Asistente › en la app instalada, con Claude Code, Codex u OpenCode, lanzaba `OmniCAD -m o… |
| B-2137 | No se pudo comprobar | Plugins › (Windows, frena publicar) «DLL load failed while importing OCP» al arrancar un… |

Actualizado (maestro, 26/12): en `item/V050` B-478 pasó a 2 y B-2150 a 3. Nivel 1 abierto: B-2137 y B-1085. Los borrados aprobados los hace el maestro en la rama.

## Arreglado en una rama y sin integrar (integra el maestro)

| ID | Nivel | Qué | Evidencia | Nota |
|---|---|---|---|---|
| B-1924 | 3 | Tests › 13 comandos de Boceto no tienen un test que compare un result… | ccf11a84 (item/BOCETO-41) tests/test_boceto_b1924.py; no está en main | Integrar (trae además 2 líneas en ui/ventana.py). |
| B-2138 | 2 | Boceto › cota con 0, negativo o enorme: el campo queda rojo pero el m… | 524b5a32 + 6d519e3c (item/BOCETO-44); main no tiene ANCHO_MOTIVO ni el motivo junto a la caja | Integrar; falta mirarlo en Windows. |
| B-1976 | 2 | Sólido › `geo.volumen`/`geo.area`: las mallas de control y fina acept… | item/B-1976 b4c3f01d (cierre verificado); main revirtió en 69ad9dfac y no tiene _faltan_partes | Integrar item/B-1976 |
| B-2204 | 2 | Sólido › «Solevado: el sólido se autointersecta.» sigue siendo error… | rama oracle/item/B-2204 c0fe9834; main solidos_crear_solevacion.py:930 sigue dando error | Diseño guardado avisa en vez de fallar |
| B-2227 | 2 | Bocetos › el menú radial no dice por qué una herramienta está en gris… | rama oracle/item/BOCETO-44 d1db8d23; ui/menu_radial.py en main sin motivo (git grep) | Globo con el motivo en el menú radial; sin probar en Windows |
| B-2228 | 2 | Bocetos › limpiar un boceto con 10.000 líneas repetidas tarda unos 30… | rama oracle/item/BOCETO-44 2d586c4e; main boceto_transformar.py:268 borra de a una | 10.000 líneas: 30 s a 1,2 s (medido en la rama) |
| B-2234 | 2 | Boceto › tras quitar la Simetría, deformar la original puede mover la… | rama oracle/item/BOCETO-44 30da16ad; main no tiene _cortar_caja (git grep) | Quitar Simetría corta el enlace; en main la ex gemela se mueve sin aviso |
| B-2237 | 2 | Tests (Boceto) › con la máquina cargada `test_boceto_cola_26b` falla… | 06feefdf: esperar_barra en test_boceto_cola_26b; en main el test no lo usa | Integrar. |
| B-2249 | 2 | Boceto › tras Unir 40 mm hacia afuera un dibujo sobre cara curva, `ma… | rama oracle/item/BOCETO-41 295902df; main herramientas_boceto.py:1878+ usa estado_final | map_to_face y get_sketch usan el mapa del paso |
| B-2250 | 2 | Boceto › ángulo por parámetro al seguir una línea (`editor_boceto_cot… | rama oracle/item/BOCETO-44 fb9b85d3; main editor_boceto_cotas.py:724-727 arma «360 - (a)» | Con parámetro queda acos(cos()); sin probar en Windows |
| B-2295 | 2 | SDK › Linux: con varios OmniCAD a la vez (o ventana + MCP/CLI) sobre… | 1f6bdb46 (item/B-2295) + tests/test_b2295…; main sigue en sdk_aislamiento_linux.py:64-65 (mkdir de .aislamiento) | Arreglo completo en rama; integrar. |
| B-2318 | 2 | Booleanas › la segunda medida (`geo._volumen_gk`) no tiene tope: 1 de… | rama oracle/item/B-2318 8578b51e; main geometria.py:1166 VolumePropertiesGK 1e-6 cara entera | Sin tope explícito (la API no deja): cara por cara, 269 s a 10 s; ba5568d6 es WIP |
| B-2337 | 2 | Vaciado hacia adentro quitando una cara curva de costado, con un empa… | item/V050 df2b1c6a (no está en main) | Incluye caja r5; falta confirmar el caso [3] en la VM de Windows |
| P-224 | 2 | Crear boceto › clicar el nombre de un plano en el lienzo no elige el… | rama oracle/item/BOCETO-44 8967e1a1; en main no existe _plano_por_su_nombre (git grep) | Clic en el nombre del plano elige el plano; sin probar en Windows |
| P-584 | 2 | Bocetos › dibujar el boceto con la placa de video, para bajar de 72 m… | rama oracle/item/BOCETO-33B 954682c2; main no tiene ui/boceto_placa.py | Ganancia sin medir en PC con placa; si no gana se descarta |
| P-582 | 2 | Boceto › el empalme entre línea y arco borra la cota de largo; entre… | rama oracle/item/BOCETO-44 fe82dbc8; main boceto_esquinas.py _empalme_general llama _sin_cotas_de_largo | Conserva la cota de largo en empalme línea-arco |
| B-2312 | 2 | Plugin «Agujeros imprimibles» de fábrica: gota y holgura según la car… | 05c2a4337 / 18f5dca96 (item/B-2269, en la PC); main no tiene el plugin ni sdk.FlechaVista | PROJECT_LOG: 40/40 verdes; falta integrar e impresión real. |
| BOC-85 | 2 | Arrastrar una elipse o un arco de elipse con el mouse en el editor (m… | cb7b05d2 (item/BOCETO-50) + tests/test_boceto_50_elipse.py; no está en main | Integrar; falta probar en ventana real. |
| BOC-86 | 2 | Boceto 3D: no se puede poner una cota con mouse ni teclado, solo por… | 782eb986 + 398e7980 (item/BOCETO-50): cotas 3D en ui/triada3d.py; no está en main | Integrar; falta Windows y prueba del novato. |

B-1976: `main` revirtió un primer intento (69ad9dfac); el cierre posterior b4c3f01d no está. Probar los Vaciados antes de integrar.
B-2337 está en `item/V050`. B-2312 está en `item/B-2269` (PC).

## Resueltas: se borran

Gerardo aprobó los borrados (26/12). Al releerlas, **SC19 no se borra** (falta el borrador desde el error): quedan 18 resueltas y 18 no válidas. Los hace el maestro en su rama.

19 filas: 15 commiteadas y 4 sueltas sin commitear en `bugs.md` (B-1755, B-1803, B-1804, B-1333; las cuatro ya tienen el arreglo en `main`).
Los tests citados pasaron en el servidor sobre `main` (1242 passed). Eso prueba que pasan, no que cubran todo «Queda»: cada veredicto es de una sola lectura. Antes de borrar, releer las que no cierra ningún commit (B-2067, B-1990 sin test; SC20, ASM-19, P-27-13, T-18, SC19); la que no se ate a un test queda «Sin verificar».
Al borrar: P-35, P-36 y P-40 tienen ficha en «Detalle».

| ID | Nivel | Qué | Evidencia | Nota |
|---|---|---|---|---|
| B-1755 | 2 | Vaciado › caja con todas las aristas empalmadas y la cara de arriba e… | nucleo/solidos_modificar.py:2736-2740 (7e251b996); tests/test_b1755_vaciado_cadena_casi_todo.py::test_b1755_la_cadena_que_se_lleva_el_cuerpo_no_se_ap… | Quita solo lo elegido y avisa «Sin Cadena tangente» |
| B-1803 | 2 | Sólido › Voronoi orgánico (`create_organic_voronoi`): la misma caja d… | nucleo/celosias.py:222 _desde_el_origen (ac7d3d7f3); tests/test_celosias.py::test_b1803_mover_la_pieza_no_cambia_la_celosia | Mover la pieza ya no cambia Voronoi orgánica ni celosía |
| B-1804 | 2 | Sólido › Voronoi (`create_voronoi`, barras de 1 mm) en una pieza vaci… | 9d9f05ac9 (403→76 s) + test_sol24_reconocer_funciones.py::test_b1804_*; 3b81b23fa la cerró; la fila no está en HEAD | Fila reaparecida sin commitear en bugs.md:15; siguen 76 s contra 18 s de la Voronoi |
| B-1335 | 3 | CLI de la app congelada › una orden que sale con error enseguida (p.… | 4e154cc9e; sdk_proceso.py:639-642 no pisa «cerrado»; tests/test_e01_cerrar_durante_el_arranque.py | E01 describe justo este traceback; borrar la fila. |
| B-1333 | 1 | Tests › en la PC (Windows) fallan 14 pruebas que lanzan un plugin de… | 987a9eb6a; sdk_anfitrion.py:423; tests/test_b1333_proceso_del_plugin.py; PROJECT_LOG.md:28 «cerradas» (113 verdes Windows) | Fila sobrante en bugs.md:45; borrarla. |
| B-961 | 3 | Tests › `test_p230_arrastrar_cuerpos.py` falla con `-W error` porque… | tests/test_p230_arrastrar_cuerpos.py:71-81,174 usa QPointF (commit f5218e9fd) | Fila a borrar. |
| B-1919 | 2 | Bocetos › ángulo de 179,999° o 0,001° más Paralela: a veces da «ok» y… | restricciones/solver.py:851-854 (50a8e27e0); tests/test_boceto_rep_calculo.py::test_b1919_una_paralela_sobre_un_angulo_casi_plano_no_quita_otro_grado | Conteo de libertad corregido a 0,001° y 179,999° |
| B-1990 | 3 | Agentes › `run_operation`: un paso nuevo sin las claves `version_*` e… | api/herramientas_avanzado.py:582 completa todas las version_* del paso nuevo (4270e26d3) | Sin test propio de run_operation |
| B-1020 | 3 | Tests › Con `QT_QPA_PLATFORM=xcb` y `xvfb-run` (sin gestor de ventana… | 75771db3c: activateWindow en tests/test_dialogo_parametros.py:393,414, test_caja_herramientas.py, test_animacion.py:523 | Los 6 tests activan la ventana (commit posterior a la fila) |
| B-1021 | 3 | Tests › `test_b423_textos_ventana_chica::test_iconos_enteros_sin_supe… | 75771db3c: clon/tests/test_b423_textos_ventana_chica.py:141-162 mide la silueta sobre grab() (test_iconos_enteros_...) | Fila a borrar; no corrí el test, B-2236 anota 6/6 verdes del archivo el 24/12 |
| B-2067 | 2 | Solevación con rieles › (Menor) si partida por esquinas no cierra, el… | nucleo/superficies.py:1624 vieja = vieja or version < 2 (ffd4af03a) cubre el reintento de :1968 que pasa version | Sin version_solevacion la receta es version 1: el reintento usa el reparto viejo |
| P-40 | 2 | Extruir empieza en 10 mm y Fusion en 0 mm | ui/comandos/solido.py:182 Distancia «0 mm» (483f570ab, P-136); tests/test_p136_distancia_cero_por_defecto.py | Fila vieja para borrar |
| P-35 | 2 | El volumen exacto de cuerpos B-spline cuesta 0,5 s por llamada | nucleo/geometria.py:1891 _recordada y :1990: volumen recordado por forma; tests/test_b578_rosca_rapida.py | El volumen se calcula una vez por forma |
| P-36 | 3 | BRepCheck omite caras con más de 200 contornos | nucleo/geometria.py:1057 y 1080 _cara_reducida (REN-15, 14c480786); tests/test_ren15_validacion_parcial.py | Fila vieja para borrar |
| SC20 | 2 | Mostrar mallas provisionales al abrir mientras se recalcula | proyecto.py:310-375 caché de mallas con tope y hash; :741 vista provisional; test_b914_cache_apertura.py:221, test_ren16_* | Hecho (B-914 y REN-16); colores y cuerpos de malla en la vista provisional son P-221. |
| ASM-19 | 2 | Menú ENSAMBLAR y paneles como Fusion | ui/ventana.py:713,3624 y cinta_datos.py:54-57 contactos activables; tests/test_h119_contactos.py (8ebae1a24) | H-119 hizo «Activar contactos» (lo único que quedaba); contactos en Estudio de movimiento siguen en SC6. |
| P-27-13 | 3 | Disposición en la cama y abrir directo en el slicer | plugins_de_fabrica/organizador_3d (placas); clon/omnicad/ui/ventana.py:4814-4819 abre en slicer; tests/test_guardar_malla.py:255 | Acomodo en la cama y abrir en el laminador ya están |
| SC19 | 3 | Borrador de issue de GitHub desde un error, con contexto y captura | ui/registro_uso.py:338-412 borrador editable, captura y «Abrir issue en GitHub» (3a1e2b78a); tests/test_reportar_problema.py:21 | Nada; borrar la fila. |
| T-18 | 3 | Render y respuestas grandes lentas en la API | nucleo/dibujo.py:366 HLR -> aislado.py:876-884 trabajador persistente (P-125); tests/test_hallazgos_tortura.py:119 | Lo que pedía «Queda» está hecho; borrar la fila. |

## Ya no válidas: esperan el OK de Gerardo

CF-13 y P-172 son inferencia (se sacó Fabricación de la app); CF-14 y F20 también salen de esa decisión. CF-13, CF-14, F20 y PL12 están además en la tabla de «Decisiones» del README.

| ID | Nivel | Qué | Evidencia | Nota |
|---|---|---|---|---|
| B-1243 | 3 | `PROJECT_LOG.md` tiene entradas del Registro repetidas (789 líneas di… | Duplica B-1270 (mismo PROJECT_LOG repetido; B-1270 pide además una sola sección) | Duplicado de B-1270; hoy hay 789 líneas repetidas |
| B-797 | 2 | Velocidad › Boceto: `boceto_modificar_cortes.py` con un `QTest.mouseC… | cb7b05d2: boceto_modificar_cortes.py sola 54/54, peor clic 115 ms (antes 1412); era carga de la VPS | No se reproduce; borrar la fila. |
| P-10b-j | 2 | Bajar el dibujo Qt del boceto (11 ms con 10 000 puntos al mover la cá… | duplica RS-P3 (misma meta: repintado completo del boceto < 5 ms; ambas citan PROJECT_LOG.md:341) | Dejar RS-P3 |
| P-10b-h | 3 | Trabajador Python para teselado y HLR cancelables en paralelo | Duplica CPP-F1 (mismo pool de trabajador para teselado y HLR) | Seguir en CPP-F1 |
| P-10f | 3 | Paso 6: Rust con PyO3 solo si los números lo justifican | Fila paraguas: «implementar R1-R13 según las filas RS-»; duplica RS-* y P-10b-e | Seguir en las filas RS- |
| P-31-lic | 3 | Respetar licencias AGPL-3.0 (PartMode, QymCAD, Chili3D): solo ideas,… | La propia fila: regla de proceso, no tarea; no comprobable en código | Si se quiere, va a AGENTS.md, no a la cola |
| CPP-C5 | 3 | C5 clasificación masiva de puntos contra sólidos | mejoras.md:303 solo dice «Ver CPP-P17» (fila 302, Parcial) | Duplica CPP-P17 |
| P-205 | 2 | Boceto › arrastre con «Desplazamiento incremental»: P-202 hizo saltar… | evidencias/reportes_pc/2026-11-20_incrementos/resumen.md:7: Fusion NO salta al arrastrar puntos; 41e6fc30f «P-205 cerrado» | Fila sobrante; borrarla (centro de círculo sin probar). |
| H-19 | 2 | Vínculo de movimiento solo lineal | tests/test_b71_cadena.py::test_b71_biela_manivela acciona la manivela y la corredera sigue (lazo cerrado) | Biela-manivela sale con lazo cerrado; vínculo no lineal no hace falta. |
| CF-13 | 3 | SÓLIDO: Modelado automatizado | Modelado automatizado es diseño generativo: Gerardo quitó ese espacio (idea 17, 4616c1373); sin código | Descartable por el recorte a impresión 3D (criterio inferido, confirmar) |
| CF-14 | 3 | ELECTRÓNICA: esquemas, placas y biblioteca de componentes | Idea 17 (ideas_gerardo.md:30): ELECTRÓNICA quitada en P-556 (4616c1373); ui/cinta_datos.py:196 | Descartada por Gerardo el 17/12 |
| FU-12 | 3 | Simulación, Fabricación y Forma (T-Splines) | Duplica F19 (simulación), F20 (CAM, descartado) y P-25j (Forma) | Fila repetida |
| F20 | 3 | Fabricación CAM (contorno, bolsillo, taladrado, G-code) | FABRICACIÓN quitada de la cinta por Gerardo (P-556, 4616c1373; ideas_gerardo.md:30) | CAM descartado por el recorte a impresión 3D |
| PL12 | 3 | Soporte de SpaceMouse (3Dconnexion) | despues.md: SC11 pide lo mismo (SpaceMouse) y con más detalle | Duplica SC11; dejar una sola fila. |
| SC2 | 3 | Robustez con semilla: generador de diseños y minimizador | scripts/caza/generador.py (piezas semilla), cazar.py:218 reducir (minimizador), jueces.py:119 juez_numeros (volumen) | Lo cubre la caza (ba1c38fae); solo cambia que la CLI no se llama «omnicad fuzz». |
| P-172 | 3 | Pestaña CNC y láser (trayectorias de corte y grabado, como MitCAD) | CNC/láser es Fabricación, espacio que Gerardo quitó después (idea 17, P-556 4616c1373) | Descartada por el recorte a impresión 3D (criterio inferido, confirmar) |
| AUD-11 | 3 | La CI corre ruff y pytest pero no la prueba de humo | .github/workflows/pruebas.yml:38-42,81: la humo corre en Linux; en Windows no hay OpenGL (d0196a311) | La condición «si corre estable en windows-latest» no se cumple; la humo ya está en CI (Pruebas, a mano). |
| AUD-10 | 3 | El .exe publicado sin probar en una máquina limpia sin Python | despues.md: P-8b pide lo mismo (.exe en PC limpia) | Duplica P-8b. |

## Niveles

Toda fila vigente ya tenía nivel (24/12). Cambié 2 según `seguimiento/README.md` › «Columnas»:

| ID | Antes | Ahora | Por qué |
|---|---|---|---|
| B-2294 | 3 | 2 | Sólido › Patrones da un resultado mal sin avisar |
| B-2237 | 2 | 3 | Es un test, no una herramienta |

Propuestas sin tocar (las decide quien arma la cola):

- B-2150 (test, hoy 2) → 3; `ahora.md` todavía la lista en «Nivel 2».
- Filas de Bocetos, Sólido o Superficie en 3 que no andan o dan mal → 2 (área y gravedad estimadas; revisar una por una): B-1331, B-1129, B-1687, B-1926, B-910, B-940, B-1018, B-1044, B-1204, B-1182, B-1673, B-1860, B-2048, B-2130, B-2308, B-2310, B-2320, B-2325, B-2334, P-598, P-615, P-485, P-250, P-251, P-258, PAT-1, P-262, RH5.

Abiertas por nivel: **1 → 3 · 2 → 235 · 3 → 504**.

## Orden propuesto para `ahora.md` (no se tocó)

1. **Integrar las ramas** de arriba: es trabajo ya hecho.
2. **Nivel 1**: B-2137, B-1085 (y B-478 si sigue en nivel 1).
3. **Nivel 2, gravedad A** (se cuelga, pierde trabajo o da mal sin avisar).
4. **Nivel 2, gravedad B** (no anda o da error en el uso común).
5. **Nivel 2, gravedad C** (interfaz, mensajes, velocidad).
6. **Nivel 3**, y `despues.md` congelado.

Gravedad con `*`: estimada por el título (filas sin lectura de código).

### Nivel 2 · Gravedad A

| Carril | IDs |
|---|---|
| Sólido y Superficie | B-1754 (falta probar), B-678 (falta probar), B-647 (falta probar), B-1622 (falta probar), B-1625 (falta probar), B-1072 (falta probar), B-2022 (falta probar), B-2030 (falta probar), B-2043*, B-2045 (falta probar), B-2074*, B-2124*, B-2240 (falta probar), B-2251*, B-2252*, B-2208 (falta probar), B-2209*, B-2217*, B-2280*, B-2281*, B-2286*, B-2288*, B-2289 (falta probar), B-2264*, B-2290, B-2294, B-2301*, B-2304, B-2305, B-2306, B-2319, B-2335, B-2336 |
| Bocetos | B-2112*, B-2246 |
| Velocidad | B-2313*, B-2314* |
| Resto (ventana, archivos, ensamblar, tests) | B-363, B-2083, T-23 |

### Nivel 2 · Gravedad B

| Carril | IDs |
|---|---|
| Sólido y Superficie | B-1753, B-872, B-619 (falta probar), B-324 (falta probar), B-1983*, B-1994*, B-467 (falta probar), B-481, B-1623 (falta probar), B-548 (falta probar), B-549 (falta probar), B-1743*, B-1864, B-2042*, B-2064*, B-2076 (falta probar), B-2129*, B-2151, B-2152, B-2203, B-2239*, B-2244*, B-2253, B-2270*, B-2210*, B-2212*, B-2282*, B-2283*, B-2284*, B-2287*, B-2256*, B-2257*, B-2265 (falta probar), B-2266*, B-2269*, B-2298*, B-2299 (falta probar), B-2322*, B-2323*, B-2324*, P-581*, P-549*, P-555*, P-208, P-76, P-613, H-83, H-121*, H-122* |
| Bocetos | B-1906*, B-1669*, B-2309*, ASM-17 |
| Velocidad | B-594 |
| Plugins y SDK | B-2158*, B-2328* |
| Resto (ventana, archivos, ensamblar, tests) | B-188 (falta probar), B-405 (falta probar), B-980*, B-2329*, F4, P-219*, ASM-16 |

## Otras cosas encontradas

- En `bugs.md` hay filas **sin commitear** que reaparecieron: B-1755, B-1803, B-1804 y B-1333 ya están resueltas. No commitearlas así.
- Hay ~30 commits de Boceto del 24/12 (`item/BOCETO-44`, `41`, `50`, `33B`) que esperan una «tanda 28» que no entró.
- El ID B-2270 nombra dos cosas: la celosía (fila sin commitear) y el relleno sobre cara curva (`decisiones_14.md`).
- Muchas «No se pudo comprobar» tienen el arreglo en `main` y solo les falta mirarlas en Windows o medir en Fusion.

## Límites

- No se probó la ventana, ni Fusion, ni hardware. No se corrió la suite.
- No se auditaron las filas que existen solo en `item/V050` (B-2339, B-2344 a B-2361, P-617 a P-622).
- Las filas de `despues.md` se comprobaron con un grep por función; varios «vigente» se apoyan en un solo grep.
- Una fila cuyo arreglo no nombra su ID en ningún commit puede haber quedado como vigente.
