# Auditoría de rendimiento y plan de optimización (2026-11-26)

Pedido de Gerardo: encontrar por qué OmniCAD tarda al calcular y dejar un plan medible. **Solo investigación,
medición y plan: no se tocó código.** Continúa a [plan_fluidez.md](../plan_fluidez.md) (13/11, medido en la VPS):
no lo reemplaza; lo vuelve a medir en la PC y le agrega causas con número.

- **Commit medido:** `03d9e5e1` (`main`). **Entorno:** PC de Gerardo, Ryzen 5 5600GT (6 núcleos), 13 GB de RAM,
  gráficos integrados AMD, Windows 11, Python 3.12.10, PySide6 6.12.0, cadquery-ocp 8.0.1.1.0, módulo Rust cargado.
- **Evidencia cruda:** `evidencias/rendimiento_2026-11-26/` (fuera de git, solo en la PC): `entorno.txt`, `salida.txt`
  y `salida_2.txt` (uso real), `fluidez_*.json`, `boceto/RESUMEN.md`, `solido/` (previas, mallado, IPC, abrir).
- **Los ID `REN-nn` son provisorios.** Al entrar a la cola, el coordinador les da ID o los cuelga de la fila que ya
  existe (columna «Fila que ya existe»): no se duplican ítems.
- **Clases:** *Confirmada* = medida; *Probable* = el código lo hace y un dato lo apoya; *Pendiente* = sin medir.
- Toda «mejora esperada» es **estimación** hasta medirla con el comando del ítem.

## 1. Resumen

1. El tiempo no se va donde se creía. **El solver no es el cuello del boceto** (8–11 % del arrastre): lo es el
   repintado. **Mandar la receta entera por tecla tampoco** (menos del 1 %).
2. Lo que más se siente: (a) cada edición del boceto resuelve todos los grupos y repinta todo; (b) al teclear un
   valor, una previa de más de 1 s **mata al proceso de cálculo** y paga 1,5 s de reinicio; (c) el mallado es el
   40–70 % de la previa en formas curvas; (d) en booleanas grandes, la verificación cuesta 6 a 10 veces el kernel;
   (e) abrir no usa la caché si cambió la versión.
3. **El 91 % de los congelamientos reales no dice quién los causó.** Sin eso no se puede medir ninguna mejora en
   uso real: es el primer ítem del plan.

## 2. Lo medido

### 2.1 Uso real de Gerardo (registro de uso, 19 al 26/11, 43 sesiones humanas)

Regla humano/automático aproximada (el registro no marca el origen). Repetir:
`clon/.venv/Scripts/python.exe evidencias/rendimiento_2026-11-26/registro_uso_2.py`.

| Dato | Valor |
|---|---|
| Congelamientos de más de 100 ms | 969, 341 s en total |
| Sin nombre de comando | 877 (91 %); 293 sin ningún contexto |
| Dentro de un boceto, sin comando abierto | unos 290 eventos, mediana 150–520 ms |
| Extruir | 47 congelamientos, todos con CPU en la ventana; p95 586 ms (19–20/11) → 5723 ms (21–26/11); máx. 10,2 s |
| Previa de Solevación (kernel) | mediana 901 ms, p95 13,4 s |
| Abrir `.omnicad` | mediana 588 ms, p95 10,3 s |
| Guardar `.omnicad` | mediana 456 ms, máx. 3,0 s |
| Tras iniciar la sesión | 28 congelamientos, p95 5,7 s |
| Visor | 659 cuadros/s de mediana (peor 5 %: 310). **No es un problema hoy** |
| Memoria del proceso | mediana 712 MB, máx. 1859 MB |

### 2.2 Banco de fluidez en la PC (`scripts/bench_fluidez.py`, mediana de 3)

| Escenario | Bloqueo máx. (meta < 250 ms) | Primera previa (meta < 300 ms) | Aceptar (meta < 1000 ms) |
|---|---|---|---|
| a · Texto, 8 perfiles, Unir | 144 | **476** | 345 |
| b · Rosca M20 × 60 | 184 | **2500** | 300 |
| c · Empalme R2, 200 caras | 34 | **513** | 243 |
| d · Desfase de cara | 34 | 81 | 122 |
| e · Barrido / bobina / solevación | 41 | **3506** | 534 |
| f · Combinar | 28 | 91 | 129 |
| h · Abrir proyecto pesado (sustituto) | **1412** | — | — |
| i · Preferencias | **3176** | — | — |
| j · Arrastrar punto, 200 entidades | **54 por evento** (meta < 33) | — | — |
| k · Órbita, 300 000 triángulos | **37 por evento** (meta < 33) | — | — |

Repetir (desde `clon/`, con `OMNICAD_PRUEBA_VENTANA=minimizada`):
`.venv/Scripts/python.exe ../scripts/turno.py --plazo 1000 -- .venv/Scripts/python.exe ../scripts/bench_fluidez.py <letra> --rep 3 --json <archivo>`.

### 2.3 Boceto, evento por evento (`evidencias/.../boceto/RESUMEN.md`)

Bocetos de prueba: CHICO 20 entidades / 1 grupo; MEDIO 200 / 10 grupos; GRANDE 1004 / 50 grupos.
Repetir: `bash evidencias/rendimiento_2026-11-26/boceto/correr.sh <chico|medio|grande> <limpio|instr|perfil>`.

| Arrastre de un punto, por evento | CHICO | MEDIO | GRANDE |
|---|---|---|---|
| Total (mediana) | 19,1 ms | 30,0 ms | 55,7 ms |
| `Lienzo.paintEvent` | 4,7 ms · 20 % | 13,7 ms · 38 % | 32,3 ms · 51 % |
| Navegador + cubo de vistas (repintados enteros) | 5,0 ms · 27 % | 5,1 ms · 16 % | 5,2 ms · 7 % |
| Solver completo (`_jacobiano` + `least_squares` + resto) | ~8 % | ~11 % | ~8 % |
| `Indice` de snaps | 0,5 % | 1,9 % | 9,7 % |
| Tiempo nativo de Qt sin atribuir | 40 % | 29 % | 22 % |

| Otras acciones (ms en la ventana) | CHICO | MEDIO | GRANDE |
|---|---|---|---|
| Arrastrar un **radio**, por evento (`least_squares` por evento) | 55 (2) | 64 (20) | 198 (100) |
| Soltar el punto | 38 | 57 | 187 |
| Agregar una restricción (2 resoluciones del solver) | 44 | 100 | 401 |
| Editar una cota | 41 | 63 | 196 |
| Borrar una entidad / agregar una línea | 38 / 43 | 84 / 86 | 250 / 249 |
| Grupos resueltos de grupos tocados | 1 de 1 | **10 de 1** | **50 de 1** |
| Entrar al boceto (frío / tibio) | 162 / 80 | 395 / 121–300 | 1999 / 345 |
| Terminar el boceto | 24 | 72 | 1146 |

### 2.4 Previa y Aceptar por etapa (`evidencias/.../solido/`)

Primera previa en ms, documento sin pasos extra (con 300 pasos baratos antes, el total sube 40–200 ms).
Repetir: `solido/previa_ventana.py <op> <0|100|300>` con turno, después `solido/analizar.py <op> <extra>`.

| Operación | Total 1.ª / 2.ª | Kernel | Malla (hijo) | Codificar + volver + leer | Serializar la receta |
|---|---|---|---|---|---|
| Empalme (200 caras) | 462 / 408 | 324 | 76 | 41 | 7 |
| Extruir con Unir | 552 / 471 | 219 | 60 | 118 (70 son mallado en la ventana) | 5 |
| Barrido | 314 / 300 | 18 | **211** | 47 | 5 |
| Solevación | 588 / 428 | 276 | **244** | 47 | 5 |
| Rosca M20 × 60 modelada | 1094 / 997 | 506 | 294 | 229 (122 en la ventana) | — |
| **Bobina** | **3570 / 1623** | 585 | **1053** | 116 | 8 |

- Arranque en frío del proceso de cálculo: **762–1064 ms** (importar OpenCascade: 560–690 ms). Con el proceso
  caliente, ida y vuelta de una operación trivial: 10–22 ms (53 ms con 300 cuerpos).
- Aceptar: Barrido 335–505 ms y Solevación 552–736 ms (recalculan y vuelven a mallar); Empalme 190–309 ms (reusa).
- Memoria de pasos: recalcular 100 pasos con todo en memoria, 15 ms (0,16 ms por paso).

### 2.5 Mallado (`solido/mallado.json`)

| Cuerpo | Total | `BRepMesh` (kernel) | Sacar nodos y triángulos en Python | Normales por nodo (`_props_nodos`) |
|---|---|---|---|---|
| Esfera, 100 520 triángulos, 1 cara | 2416 ms | 1646 (68 %) | ~330 (`_indices_cara` se llama 2 veces: 311) | 282 |
| Cilindro con rosca M20 × 60, 21 438 triángulos, 85 caras | 278 ms | 39 (14 %) | 87 (31 %) | 107 (39 %) |

### 2.6 Booleanas (`scripts/bench_booleana.py`, en segundos)

| Caso | Unir | Cortar | Intersecar | Del Unir: kernel / verificación |
|---|---|---|---|---|
| placa500 | 0,56 | 4,51 | 1,88 | 0,19 (35 %) / 0,36 (`es_valida` 0,25–0,28) |
| placa3000 | 10,7–19,8 | 21,8–27,8 | 23–28 | 1,6–1,7 (8–15 %) / `es_valida` 8,4–17,3 |
| bspline500 | 2,27 | 13,95 | 3,21 | sin dato |

Cortar e Intersecar no traen el reparto por etapa (el banco guarda `{}`): **pendiente**.

### 2.7 Abrir

- `motor_impreso` real (292 pasos): **34 s**. No usó la caché B-Rep: la huella guardada no coincide con la actual,
  así que recalculó todo. Una corrida anterior pasó de 300 s sin terminar; no se reprodujo.
- Escenario h: el bloqueo de 1,3–1,4 s coincide con un solo `BRepTools.Write_s` de 1,32 s en la ventana (*Probable*).

## 3. Causas

### 3.1 Confirmadas (medidas)

| # | Causa | Dónde | Evidencia |
|---|---|---|---|
| C1 | Cada edición del boceto resuelve todos los grupos, no solo el tocado | `restricciones/solver.py:1271-1299` (`resolver`), `ui/editor_boceto_base.py:213` | 10 de 1 y 50 de 1 grupos; 187–401 ms en GRANDE |
| C2 | Arrastrar un radio resuelve el boceto entero en cada evento (va sin `rapido`) | `ui/editor_boceto_interaccion.py:524-550` | 20 y 100 `least_squares` por evento; 64 y 198 ms |
| C3 | El lienzo se repinta entero en cada evento: recorre todas las entidades en Python | `ui/editor_boceto_dibujo.py:89` (`paintEvent`), `_dibujar_glifos`; 140 `drawPolyline` y 527 `a_px` por evento en MEDIO | 20 / 38 / 51 % del evento |
| C4 | El navegador y el cubo de vistas están encima del lienzo (hermanos en `AreaVisor`): Qt los repinta enteros con cada `lienzo.update()` sin rectángulo | `editor_boceto_base.py:236`, `editor_boceto_interaccion.py:719` | 0 llamadas desde Python; 23 filas + cubo = 5 ms por evento |
| C5 | Agregar una restricción hace 2 resoluciones completas | `ui/editor_boceto_base.py:348-389` | contador: 2 en los tres tamaños |
| C6 | Entrar a un boceto malla de una vez todas las caras de perfil detectadas | `ui/modo_boceto.py:1870` → `ui/visor3d.py:968 set_perfiles` → `nucleo/geometria.py:2004 teselar` (1450 llamadas a `_triangulaciones`) | ~700 ms de los 2 s en GRANDE |
| C7 | Al teclear, la previa del primer dígito se corta matando al proceso de cálculo si lleva más que `costo_reinicio()` (~0,97 s); el reinicio cuesta ~1,5 s (espera 700 + importar 560 + sincronizar 230) y se vuelve a calcular | `ui/comando.py:2268-2280` (`_cortar_previa_vieja`), `nucleo/aislado.py:718-722`, `:876` | Bobina 1.ª previa 3570 contra 1623; pasa igual con el proceso caliente y ocioso |
| C8 | La primera previa de la sesión, y cada una tras un reinicio, paga el arranque en frío | `nucleo/aislado.py` (`_Trabajador`) | 762–1064 ms; Empalme de una caja: 766 la 1.ª, 25 la 2.ª |
| C9 | El mallado es la etapa más cara de la previa en formas curvas; la previa tecleada usa malla fina (la gruesa solo sale al arrastrar un asa) | `timeline/calculo_aislado.py:240`, `nucleo/render_cpu.py:614-623` | Barrido 211 de 314 ms con kernel de 18; Bobina 1053 de 1623 |
| C10 | Dentro del mallado, lo que no es kernel pesa hasta el 70 %: nodos y triángulos uno por uno desde Python, y una consulta de superficie por nodo para la normal; `_indices_cara` se calcula 2 veces por cara | `nucleo/geometria.py:1970-1988`, `nucleo/analisis.py:533-563` y `:649`, `nucleo/render_cpu.py:642` | Rosca: 14 % kernel, 31 % extracción, 39 % normales |
| C11 | Barrido, Solevación, Tubería, Labio y Engrosar no reusan la previa al Aceptar: recalculan y vuelven a mallar | `timeline/documento.py:1139`, `:1360` (`REVISA_AUTOINTERSECCIONES`) | Aceptar 335–736 ms contra 190–309 del Empalme |
| C12 | En Unir, la validación del resultado cuesta más que la booleana, y crece con las caras | `nucleo/geometria.py:1561-1572` (`es_valida`), `:979-1093` | placa3000: kernel 1,7 s, `es_valida` 8,4–17,3 s |
| C13 | La caché de apertura se invalida entera si cambia la versión o el formato de la receta | `io_archivos/proyecto.py:80-82`, `:183-186` | `motor_impreso`: huellas distintas, 34 s recalculando |
| C14 | El registro de uso no sabe quién congela: mide el hueco con un `QTimer` del hilo de la ventana; `boceto_solver` no guarda tiempo ni tamaño | `ui/registro_uso.py:52`, `:221-261` | 91 % sin comando |
| C15 | Los datos de selección por cuerpo (BVH, cajas, mapas) se tiran en cada cambio de modelo: el filtro compara enteros contra claves que son tuplas | `ui/visor3d.py:750-751` | leído y comprobado en el código; costo sin medir |

### 3.2 Probables

| # | Causa | Dónde | Qué falta medir |
|---|---|---|---|
| P1 | Preferencias arma todas sus páginas en cada apertura (~1,6 s de construcción de Qt) | diálogo de Preferencias | perfil limpio (el de hoy salió mezclado con la preparación) |
| P2 | Al abrir, un `BRepTools.Write_s` de 1,3 s corre en el hilo de la ventana | `nucleo/intercambio.py:299` (`escribir_brep`) | quién lo llama y para qué |
| P3 | `_brepcheck_estable` repite en serie cuando el análisis en paralelo falla o lanza: doble costo | `nucleo/geometria.py:1561-1568` | contar construcciones de `BRepCheck_Analyzer` por llamada |
| P4 | Congelamientos de Extruir en uso real: mallado u otro trabajo en la ventana con muchos perfiles o cuerpos | ver B-840, B-841, B-546, B-598 | no se reprodujo con el banco (144 ms); lo dirá REN-01 |
| P5 | Parte del 22–40 % «nativo de Qt» del arrastre es componer la ventana entera por tener un visor OpenGL debajo | — | medido con la ventana minimizada: hay que medir con la ventana a la vista |

### 3.3 Descartadas por medición (no optimizar)

| Hipótesis | Medido |
|---|---|
| Mandar la receta entera por tecla (`comando.py:2203`) | `a_dict` + `json.dumps`: 1–5 ms, menos del 1 % |
| `_memo.clear()` y `recalcular` recorriendo todos los pasos | 15 ms por 100 pasos; el padre no recalcula ningún paso |
| Doble cálculo dentro del proceso hijo al Aceptar | 1 solo `op.calcular` |
| `_conservar_formas` y `huella_visual` en la ventana | 0–1 ms en el caso normal |
| En el arrastre: `_Sistema` nuevo, `puntos_fijos`, `evaluar_patrones`, `valores_cotas`, `_ajustar` | cada uno bajo el 2 % |
| El solver como cuello del arrastre de un punto | 8–11 % del evento |
| Dibujo del visor en uso real | 659 cuadros/s de mediana |
| `geometria._explorar` como 45 % de Cortar | artefacto del perfilador con generadores (tiempo propio mayor que el acumulado): no vale como evidencia |

### 3.4 Pendientes de verificar

Reparto por etapa de Cortar e Intersecar; qué hace lento a Terminar un boceto grande (1146 ms); cola por haber un
solo proceso de cálculo con candado (`aislado.py:520`, `:647`); cierres del proceso al pasar 2048 MB; congelamientos
del arranque (p95 5,7 s); costo de dibujo con cientos de cuerpos.

## 4. Plan

Modelo según CLAUDE.md › Protocolo de ahorro: Opus alto en solver, geometría, núcleo y concurrencia; Sonnet medio
en UI, registro y bancos. Cada ítem cierra con ruff, `tests_afectados.py --correr`, `ponytail-review` y su banco.
Regla de vías rápidas: toda caché o atajo cae solo al camino normal y lleva un test sobre un cuerpo ya modificado.

### P0 · Cuellos críticos y arreglos inmediatos

**REN-01 · El registro dice quién congela.** (C14)
- Solución: un hilo vigía que, si el latido de la ventana se atrasa más de 100 ms, toma la pila del hilo principal
  (`sys._current_frames`, 8 marcos de `omnicad/`, una vez por congelamiento) y la agrega a `bloqueo_ui`.
  `boceto_solver` guarda `ms`, entidades, restricciones y grupos resueltos. `sesion_inicio` guarda `origen`
  (persona, API o prueba). Los campos nuevos salen por `get_usage_log` y `get_usage_summary` (regla 10).
- Mejora esperada: ninguna de velocidad; habilita medir todo lo demás. Complejidad: baja.
- Riesgos: el vigía no puede costar más del 1 %; solo nombres de función y línea, nunca rutas del usuario.
- Modelo: Sonnet medio. Pruebas: un bloqueo forzado de 300 ms deja `pila` con la función culpable; test de costo.
- Listo cuando: en una sesión nueva, el 90 % o más de los `bloqueo_ui` trae `comando` o `pila`.
- Fila que ya existe: FL-0 (Parcial), FL-11.

**REN-02 · Arrastrar un radio por la vía rápida.** (C2)
- Solución: `_mover_curva` en modo radio resuelve solo el grupo del círculo con `rapido=True`, como `_mover_punto`.
- Hoy: 64 ms (MEDIO) y 198 ms (GRANDE) por evento. Esperado: como el arrastre de un punto (30 y 56 ms).
- Complejidad: baja. Riesgo: restricciones de radios iguales o tangencias que cruzan grupos; al soltar va la
  resolución completa. Modelo: Opus alto (solver).
- Pruebas: arrastrar un radio con «igual» contra otro círculo deja el boceto resuelto al soltar; contador.
- Listo cuando: `least_squares` por evento ≤ 2 en MEDIO y GRANDE; evento < 35 ms en MEDIO.

**REN-03 · Resolver solo los grupos tocados.** (C1)
- Solución: `resolver` recibe qué entidades, restricciones o cotas cambiaron y resuelve solo sus grupos; el resto
  reusa `previo`. Si `previo` falta, si un grupo se parte o se une, o si cambió un parámetro compartido: todos
  (camino normal).
- Hoy (GRANDE): soltar 187, cota 196, borrar 250, línea 249, restricción 401 ms. Esperado: < 70 ms cada una.
- Complejidad: media. Riesgo: cotas con expresiones que tocan varios grupos; patrones. Modelo: Opus alto.
- Pruebas: equivalencia (N ediciones al azar: incremental = completo, posiciones a 1e-9, mismo estado y GDL),
  también sobre un boceto ya editado.
- Listo cuando: grupos resueltos = grupos tocados en el banco de `boceto/`; tiempos de arriba.
- Depende de: REN-02 (mismo archivo, mismo carril). Fila que ya existe: RS-X3 (Parcial).

**REN-04 · Previa: no matar al proceso por un dígito.** (C7)
- Solución, en este orden: (1) la primera previa de un comando espera 220 ms como las demás (hoy sale con 0 ms y
  calcula «3» antes de «30»); (2) `costo_reinicio()` usa el costo real medido (espera + importar + sincronizar);
  (3) se corta solo si lo que falta del cálculo viejo, estimado con la última duración de ese comando, supera ese
  costo.
- Hoy: Bobina 1.ª previa 3570 ms. Esperado: como la 2.ª (1623 ms).
- Complejidad: media. Riesgo: una previa vieja muy lenta que nadie corta (queda el tope `TOPE_PREVIA`). Modelo: Opus alto.
- Pruebas: teclear «30» en Bobina, Rosca y Solevación no reinicia el proceso (contador de pids); un cálculo de 20 s sí se corta.
- Listo cuando: en los comandos de prioridad 1, la 1.ª previa ≤ 1,3 × la 2.ª.
- Fila que ya existe: B-759 (Parcial); es el «última gana» del paquete F1 de `plan_fluidez.md`, que no tiene fila.

**REN-05 · Proceso de cálculo siempre caliente, con uno de repuesto.** (C8)
- Solución: arrancarlo al abrir la app y reponerlo en segundo plano apenas uno se cierra; un segundo proceso
  caliente y sincronizado recibe el pedido nuevo mientras el viejo se descarta. Tope: 2 procesos.
- Hoy: 762–1064 ms en frío. Esperado: la 1.ª previa de la sesión igual a la 2.ª (Empalme de una caja: 766 → < 100 ms).
- Complejidad: media. Riesgo: memoria (medir el RSS de un proceso ocioso; la PC tiene 13 GB). Modelo: Opus alto.
- Pruebas: primera previa tras abrir la app y tras un corte; sin procesos huérfanos al cerrar.
- Listo cuando: ningún pedido paga importar OpenCascade; RSS extra medido y anotado.
- Depende de: REN-04. Fila que ya existe: FL-9 (Parcial), CPP-F1.

**REN-06 · Mallado: no calcular dos veces los índices de cada cara.** (C10)
- Solución: `_indices_cara` se calcula una vez por cara y se pasa a quien lo necesita.
- Hoy: 311 de 2416 ms (esfera) y 67 de 278 ms (rosca). Esperado: la mitad de eso.
- Complejidad: baja. Modelo: Sonnet medio. Pruebas: malla idéntica (mismos arrays) antes y después; contador.
- Listo cuando: 1 llamada por cara. Fila que ya existe: FL-10.

**REN-07 · No tirar los datos de selección al cambiar el modelo.** (C15)
- Solución: el filtro de `visor3d.py:751` mira el id del cuerpo dentro de la clave.
- Mejora esperada: sin medir; el primer hover tras cada cambio deja de rehacer BVH y cajas de todos los cuerpos.
- Complejidad: baja. Modelo: Sonnet medio.
- Pruebas: tras un `set_modelo` sin cambios, 0 BVH reconstruidos; un cuerpo borrado sí pierde sus datos.

**REN-08 · Preferencias sin rearmar el diálogo.** (P1)
- Solución: primero un perfil limpio; después reusar la instancia y armar cada página al mostrarla.
- Hoy: 3176 ms de bloqueo. Esperado: < 250 ms desde la segunda apertura, < 800 ms la primera.
- Complejidad: baja. Modelo: Sonnet medio. Pruebas: banco `i`; cada preferencia sigue aplicando.
- Fila que ya existe: FL-8 (Parcial).

### P1 · Estructurales, alto impacto

**REN-09 · Repintar solo lo que cambió del boceto.** (C3, C4)
- Solución: (1) `update(rect)` con la caja de lo que se movió (antes y después), para que Qt no repinte el
  navegador ni el cubo; (2) durante un arrastre, capa fija (grupos quietos, en un `QPixmap` hecho al empezar) y capa
  viva (el grupo arrastrado, sus cotas y glifos); (3) proyectar los puntos en bloque en vez de 527 `a_px`.
- Hoy: 30 ms (MEDIO) y 56 ms (GRANDE) por evento. Esperado: < 20 y < 33 ms.
- Complejidad: media. Riesgo: restos viejos en pantalla; invalidar con zoom, paneo, selección y hover. Modelo: Sonnet medio.
- Pruebas: tras N eventos, la imagen incremental es igual a un repintado completo; 0 pintados del navegador en un arrastre.
- Listo cuando: banco `j` < 33 ms. Fila que ya existe: RS-P3, RS-X3 (Parciales).

**REN-10 · Entrar y terminar un boceto grande.** (C6)
- Solución: `set_perfiles` malla los perfiles en un solo compuesto (una llamada al kernel) o a medida que se ven;
  y diagnosticar Terminar (1146 ms, sin causa: empezar por `perfil_grande_terminar_frio.prof`).
- Hoy (GRANDE): entrar 1999 ms en frío, terminar 1146 ms. Esperado: < 600 y < 300 ms.
- Complejidad: media. Modelo: Opus alto. Pruebas: mismos perfiles elegibles antes y después; banco de `boceto/`.
- Fila que ya existe: B-411 (Parcial).

**REN-11 · Una sola resolución al agregar una restricción.** (C5)
- Hoy: 2 resoluciones (401 ms en GRANDE). Esperado: 1. Complejidad: baja tras REN-03. Modelo: Opus alto.
- Pruebas: la restricción que deja el boceto en conflicto se sigue rechazando igual.

**REN-12 · Normales de la malla por lote.** (C10)
- Solución: en plano, cilindro, cono, esfera y toro, la normal sale por fórmula con numpy desde los nodos UV; en el
  resto, una llamada del kernel por cara (probar `BRepLib_ToolTriangulatedShape.ComputeNormals_s`, comprobando
  primero que OCP 8.0.1 la expone). El camino actual queda de respaldo.
- Hoy: 107 de 278 ms (rosca), 282 de 2416 ms (esfera). Esperado: la tercera parte.
- Complejidad: media. Riesgo: polos y costuras; sombreado distinto. Modelo: Opus alto.
- Pruebas: ángulo entre la normal nueva y la exacta < 0,5° en un cuerpo de cada tipo de superficie y en uno ya modificado.
- Depende de: REN-06. Fila que ya existe: FL-10, CPP-C1, CPP-P20 (sin escribir C++).

**REN-13 · Previa con malla gruesa; la fina llega al quedar quieto.** (C9)
- Solución: la previa tecleada o con flechas usa la malla gruesa que hoy solo sale al arrastrar un asa; a los 120 ms
  quieto llega la fina (mecanismo de `visor3d.py:608`, `:854`). Aceptar usa siempre la forma exacta y la malla fina.
- Hoy: malla 211 ms (Barrido), 244 (Solevación), 1053 (Bobina). Esperado: la mitad o menos.
- Complejidad: media. Riesgo: salto visual; que la malla gruesa quede en el cuerpo aceptado. Modelo: Opus alto.
- Pruebas: tras Aceptar, la malla es la fina (mismos triángulos que por API); volumen igual al de la API.
- Depende de: REN-12. Fila que ya existe: FL-2 (Parcial).

**REN-14 · Aceptar reusa la previa aunque revise autointersecciones.** (C11)
- Solución: la revisión corre una vez sobre la forma de la previa; si pasa, Aceptar reusa forma y malla.
- Hoy: Barrido 335–505 ms, Solevación 552–736 ms. Esperado: 200 a 450 ms menos.
- Complejidad: media. Riesgo: aceptar una forma autointersecada: la revisión nunca se saltea. Modelo: Opus alto.
- Pruebas: Aceptar tras la previa hace 0 `op.calcular` y 0 mallados; el barrido autointersecado se sigue rechazando.

**REN-15 · Booleanas: validar lo que cambió, no todo el cuerpo.** (C12, P3)
- Pasos: (1) que `bench_booleana.py` guarde las etapas de Cortar e Intersecar; (2) contar cuántas veces
  `_brepcheck_estable` cae al análisis en serie; (3) validar solo las caras nuevas o modificadas que informa la
  booleana y sus vecinas, con la validación completa como respaldo si falla o si no hay historial.
- Hoy: Unir placa3000 10,7–19,8 s, Cortar 21,8–27,8 s. Esperado: Unir < 4 s; Cortar se fija después del paso 1.
- Complejidad: alta. **⚠ Riesgo alto:** dar por válido un cuerpo roto. Modelo: Opus alto.
- Pruebas: en toda la suite y en la caza, el veredicto parcial es igual al completo (ningún «válido» falso);
  variable de entorno que fuerza la validación completa; la corrida nocturna compara los dos.
- Fila que ya existe: FL-4 (Abierto), CPP-P17 (Parcial), B-594, B-608. Antecedente sin fila: RS-X4 en
  `plan_fluidez.md` § 1.4 (la verificación ya era el 90 % de «combinar»; OBB, paralelo y Glue, descartados).

**REN-16 · Abrir: mostrar la caché y verificar aparte.** (C13, P2)
- Solución: al abrir se muestra el B-Rep guardado aunque la huella no coincida, con aviso «verificando»; el proceso
  aparte recalcula y reemplaza solo lo que difiera. Y sacar `Write_s` del hilo de la ventana (antes, confirmar P2).
- Hoy: `motor_impreso` 34 s; bloqueo de 1412 ms en el sustituto. Esperado: modelo visible en < 3 s, bloqueo < 250 ms.
- Complejidad: alta. **⚠ Riesgo alto:** editar sobre geometría sin verificar: los pasos sin verificar no se editan.
- Modelo: Opus alto. Pruebas: abrir con huella distinta y geometría cambiada termina igual que recalcular;
  cancelar la verificación no rompe el documento.
- Fila que ya existe: RS-X2 (Abierto), FL-3c, B-335, B-337.

**REN-17 · Extruir en uso real.** (P4)
- Solución: con los datos de REN-01, armar el escenario real (logo de 15–17 perfiles, 10 cuerpos) en el banco y
  sacar de la ventana lo que la pila señale.
- Hoy: p95 5723 ms, máx. 10,2 s en uso real; el banco `a` no lo reproduce.
- Modelo: Opus alto. Depende de: REN-01. Fila que ya existe: B-840, B-841, B-546, B-598 (no se crea fila nueva).

### P2 · Avanzadas, con más investigación

| ID | Qué | Dato de hoy | Qué hay que investigar | Fila que ya existe |
|---|---|---|---|---|
| REN-18 | Composición de la ventana durante el boceto (P5) | 22–40 % del evento sin atribuir | medir con la ventana a la vista (E11, con el OK de Gerardo) | — |
| REN-19 | Jacobiano del solver en Rust | 57 % de una resolución completa; un grupo de 400: 84 ms | solo si tras REN-03 y REN-10 una resolución de un grupo pasa de 100 ms | RS-R4 |
| REN-20 | `Indice` de snaps y `_grupos` incrementales | 9,7 % y 5,1 %, solo en GRANDE | solo para bocetos de más de 1000 entidades | RS-R9 |
| REN-21 | Dibujo con cientos de cuerpos; `OpenGL.ERROR_CHECKING`; mallas con índices | órbita 300 mil triángulos: 37 ms | medir 300 cuerpos de 1000 triángulos | FL-10, CPP-C1 |
| REN-22 | Previas limitadas por el kernel (Solevación, Rosca, Vaciado) | Solevación real p95 13,4 s de kernel | previa aproximada, como el prisma de Extruir | FL-2, B-461, B-620 |
| REN-23 | Cola por un solo proceso con candado; cierres por 2048 MB | sin medir | `espera_ms` del registro tras REN-01 | CPP-C3, CPP-C4 |
| REN-24 | Canal con el proceso hijo sin sondeo; sincronizar por número de versión | piso 10–22 ms; 30–37 ms con 300 pasos | bajo impacto (2–6 %) | — |
| REN-25 | Congelamientos del arranque | p95 5,7 s | pila de REN-01 | FL-8 |
| REN-26 | Guardar sin trabar | mediana 456 ms, máx. 3 s | ya diagnosticado: miniatura | FL-14 |
| REN-27 | Copias de malla en memoria (4 o 5 por cuerpo) | máx. 1859 MB en uso real | no urge con 13 GB | RS-X5 |

## 5. Orden y carriles

1. **REN-01 primero** (un ítem, Sonnet): sin él no se mide nada en uso real.
2. En paralelo, sin compartir archivos:
   - **Solver** (`solver.py`, `editor_boceto_base.py`, `editor_boceto_interaccion.py`): REN-02 → REN-03 → REN-11 → REN-10.
   - **Proceso de cálculo** (`aislado.py`, `calculo_aislado.py`, `comando.py`): REN-04 → REN-05 → REN-14.
   - **Malla** (`geometria.py`, `analisis.py`, `render_cpu.py`): REN-06 → REN-12 → REN-13.
   - **UI** (`visor3d.py`, Preferencias, `editor_boceto_dibujo.py`): REN-07, REN-08 → REN-09.
3. Después: REN-17 (necesita datos de REN-01), REN-15 y REN-16 (riesgo alto, de a uno y con noche de pruebas).
4. P2: solo si su condición se cumple.

REN-13 toca también el proceso de cálculo: va después de REN-05. REN-09 y el carril del solver comparten
`editor_boceto_interaccion.py`: REN-09 espera a REN-03.

## 6. Metas del plan (mismos comandos de la sección 2)

| Métrica | Hoy | Tras P0 | Tras P1 |
|---|---|---|---|
| Congelamientos reales sin atribuir | 91 % | < 10 % | — |
| Arrastrar un radio, MEDIO | 64 ms | < 35 ms | — |
| Edición en boceto GRANDE (soltar) | 187 ms | < 70 ms | — |
| Arrastrar un punto, 200 entidades (banco `j`) | 54 ms | — | < 33 ms |
| 1.ª previa de Bobina | 3570 ms | < 1700 ms | < 1100 ms |
| 1.ª previa de la sesión (Empalme de una caja) | 766 ms | < 100 ms | — |
| Preferencias (banco `i`) | 3176 ms | < 250 ms | — |
| Aceptar Solevación | 552–736 ms | — | < 350 ms |
| Unir placa3000 | 10,7–19,8 s | — | < 4 s |
| Abrir `motor_impreso` real | 34 s | — | visible en < 3 s |

## 7. Hallado fuera del alcance (para dar ID; no se arregló nada)

- `bench_fluidez.py a` falla en Windows: no encuentra la fuente «DejaVu Sans» (se midió con una copia con Arial).
- `bench_fluidez.py l`–`o` buscan `~/piezas/*` (rutas de la VPS); `motor_impreso` está en `evidencias/motor_impreso/`.
- `bench_perfiles_interior.py:70`: `AssertionError` del control «malla vacía».
- `bench_boceto_ops.py`, `alargar`: error interno «No hay curva para alcanzar en esa dirección»; su cifra no vale.
- `bench_booleana.py`: etapas vacías en Cortar e Intersecar; el caso `bincha` pide un `.f3d` que no está.
- `bench_reconstruir.py generar` escribe siempre en `evidencias/reconstruir_2026-11-01/` y pisa lo anterior.
- `turno.py` devuelve 127 con un script en ruta relativa.
- El registro de uso nunca escribe `suspension_probable`, aunque el detector lo espera.
- Borrar una entidad del boceto devuelve `False` aunque la borra (sin verificar qué significa).
- `plan_fluidez.md` da F0 por hecho y `mejoras.md` deja FL-0 en Parcial; `ahora.md` trae el cupo del 20/11.
- De REN-02: arrastrar una curva o una cota rehace el índice de enganches en cada evento (el radio ya no).
- De REN-02: `_indice_clave` usa `id(resultado)`, que Python puede reusar (índice viejo); `cambiar_radio` no tiene
  rama para elipse; al arrastrar un radio ya no se dibujan marcas de inferencia (nunca influyeron en el radio).
- De REN-02: `boceto/medir.py` termina con «access violation» al cerrar, después de escribir sus datos.
- De REN-03: al empezar a arrastrar una curva, `editor_boceto_interaccion.py:505` resuelve todas las partes; un
  arrastre sin `rapido` (`:541`, `:560`) no guarda `por_grupo` y al soltar se resuelve todo.
- De REN-03: la firma de una parte de 1500 líneas tarda ~6 ms y pesa ~370 KB (medido por el revisor): un boceto de
  una sola parte la paga sin ganar nada. El total por edición sigue en 100–200 ms por `Lienzo.paintEvent` (REN-09).
- De REN-04: la 1.ª previa de Solevación sigue en ~2× la 2.ª (1.er cálculo del proceso: 610–700 ms contra 380 ms;
  `evidencias/rendimiento_2026-11-26/solido/ren04/etapas_solevacion.md`): sin el proceso siempre caliente no baja; va a
  REN-05.
- De REN-04: los campos que no son de texto (enteros con flechas, listas; `ui/comando.py` › `_cambiar`) no reciben la
  espera de 220 ms de la 1.ª previa aparte: cada clic de flecha lanza un cálculo.
- De REN-04: tras una previa aparte, la espera de las siguientes cae a ~0 ms porque el intervalo se toma de lo que
  tardó la ventana y no del cálculo aparte (ya pasaba antes).
- De REN-04: `costo_reinicio()` mide la sincronización con la caché del documento; un proceso nuevo tras un corte
  arranca sin caché y tarda más (ya pasaba antes).
- De REN-04: un pedido perdido que se reintenta (B-418, `nucleo/aislado.py` › `sondear`) puede dejar una duración
  inflada como estimación; raro, y el error es esperar de más, nunca mostrar un valor viejo.
- De REN-05: la 2.ª previa justo después de un corte tarda ~80 ms más en Bobina (1897–1900 → 1974–1979 ms): el
  repuesto nuevo despierta a baja prioridad mientras se calcula.
- De REN-05: la 1.ª previa «quieta» queda +20 a +125 ms en Bobina y Solevación contra REN-04, dentro de la dispersión del
  banco (2 repeticiones; REN-04 varía 60–220 ms entre repeticiones): ni confirmado ni descartado. La meta «ninguna celda
  más de 60 ms peor» no quedó demostrada.
- De REN-05: `precalentar` abre siempre el segundo proceso (+255 MB con la ventana abierta); no hay chequeo de memoria libre.
- De REN-05: la espera de 220 ms de REN-04 cuesta ~200 ms en la 1.ª previa (Bobina, 150 ms entre teclas: base 1876–1939,
  REN-04 2086–2303) y en ese ritmo el banco no mostró el reinicio que evita (0 procesos nuevos también en la base). Con un
  repuesto despierto cortar ya es barato: candidato a acortar o quitar la espera cuando hay repuesto. Medir antes.
- De REN-05: fuera de Windows el repuesto no baja su prioridad al nacer (sin medir).
- De REN-05: el repuesto importa `scipy.spatial` sin beneficio medido (mutación M4 de la 1.ª verificación: sin detectar).

## 8. Límites de esta auditoría

- Todo se midió con la ventana minimizada: el visor no pinta, así que el costo de componer con OpenGL no está.
- Los bancos son sintéticos; pieza real, solo `motor_impreso`. El congelamiento real de Extruir no se reprodujo.
- Sin medir: cola del proceso único, tope de 2048 MB, arranque, etapas de Cortar e Intersecar, Terminar un boceto grande.
- El perfil de Preferencias salió mezclado con la preparación del banco.
- La separación entre sesiones humanas y automáticas es por comportamiento, no exacta.
- `motor_impreso` pasó de 300 s una vez y tardó 34 s otra: la diferencia no tiene explicación.
- cProfile infla entre 1,5 y 3 veces: los porcentajes salen de relojes propios, no del perfilador.

Actualizado: 2026-11-26 — primera versión.
