# SDK 2.1 · Plan, reparto con ChatGPT y encargo del primer ítem (2026-12-08)

Pedido de Gerardo (8/12): llevar el SDK a un formato universal. Un plugin profesional y autosuficiente se distribuye en un
solo `.omplugin`, con todos sus motores y dependencias. Así, OmniEngineering se puede hacer después sin volver a tocar el
núcleo de OmniCAD por cada motor.

**Reparto.** ChatGPT diseña, programa, prueba y documenta cada ítem en su rama `trabajo/chatgpt-<ID>` y entrega el SHA.
Claude verifica lo que entregó ChatGPT: ruff, tests afectados, Windows real, Linux (WSL) y UX, e integra en `main` y
actualiza el seguimiento. Los dos nunca trabajan a la vez sobre el mismo ítem. ChatGPT trabaja de a un ítem: no toma el
siguiente hasta que Claude cierra o rechaza el anterior.

**Base:** `main` = `6487b3ba400aa33b8829f9c480a8b53057e68f05` (en GitHub, 8/12). Incluye SDK 2.0 (P-268) y Linux (P-272).

## 1. Auditoría del SDK actual (comprobada en el código el 8/12)

| Pedido | Estado hoy | Dónde está / qué falta |
|---|---|---|
| Datos científicos JSON y CSV | **Falta** | `sdk_paquetes_nativos.FORMATOS = ("step", "stl")`: solo geometría |
| Múltiples entradas y salidas por tarea | **Falta** | Una entrada y una salida: claves `input`/`output` de `_tarea()` y marcadores `{entrada}`/`{salida}` |
| 3MF, G-code, VTK, VTU, BREP | **Falta en el SDK** | OmniCAD ya lee y escribe 3MF (`io_archivos/exportar.py`, `abrir_externo.py`) y BREP (`proyecto.py`); G-code, VTK y VTU no existen |
| Entornos Python externos autosuficientes | **Falta** | Los `.whl` corren DENTRO de OmniCAD (`sdk.py`); el `.omplugin` decidió no llevar Python adentro del proceso (plan P-268) |
| Dependencias y bibliotecas nativas incorporadas | **Parcial** | EXE + DLL propia andan (ejemplo `ejemplos/plugins/motor_nativo`); tope de 2 GiB por paquete y 4 GiB descomprimido (`TOPE_ARCHIVO`, `TOPE_CONTENIDO`); falta resolver runtimes grandes compartidos y el `PATH`/`LD_LIBRARY_PATH` por motor |
| Aislamiento y seguridad de motores | **Parcial** | Windows: Job Object; Linux: cgroup v2 con `systemd-run --user` (`sdk_ejecutor_nativo.py`). Ponen topes de tiempo, memoria, CPU, procesos y disco. Falta cortar la red y la lectura de archivos de la persona: **P-271** |
| Firma digital | **Falta** | Hoy hay SHA-256 por archivo y la concesión atada a la identidad del paquete (`sdk_gestor_nativo.identidad`); falta el publicador: **P-269** |
| Encadenamiento de tareas | **Falta** | — |
| Ejecución secuencial y paralela | **Parcial** | Se pueden lanzar varios trabajos (`sdk_tareas_nativas.iniciar`), pero sin cola, sin orden y sin tope global |
| Trabajos persistentes y recuperación | **Parcial** | `estado.json` solo sirve para limpiar tras una caída (`sdk_ejecutor_nativo.py:499`); el estado vive en memoria y se pierde al cerrar |
| Visualización científica | **Falta** | El visor no muestra campos ni mapas de color |
| Diagnóstico y autoverificación de motores | **Falta** | — |
| Optimización paramétrica | **Parcial** | `parameter_sweep` (`api/herramientas_barrido.py`) barre parámetros del documento; no sabe correr tareas de plugins |
| Caché de simulaciones | **Falta** | **P-270** |
| Aceleración GPU opcional | **Falta** | — |
| IA, MCP y CLI | **Hecho para lo que existe** | 9 herramientas (`install/update/uninstall_native_plugin`, `list/start/get/cancel_plugin_task`, `get_plugin_task_result`, `list_plugins`), el Asistente y `omnicad plugin-task`; cada ítem nuevo trae su herramienta (regla 10) |

## 2. Ítems, orden y dependencias

Las filas viven en [docs/seguimiento/mejoras.md](../seguimiento/mejoras.md) (P-269, P-270 y P-271 ya existían y siguen en
[despues.md](../seguimiento/despues.md), ahora con su lugar en este orden). El orden sigue las dependencias técnicas: nada se programa antes que lo que necesita.

| Orden | ID | Ítem | Depende de |
|---|---|---|---|
| 1 | **P-273** | Entradas y salidas múltiples con nombre por tarea, y registro de formatos (manifiesto `format: 2`) | — |
| 2 | P-274 | Datos científicos JSON y CSV (tablas y parámetros, de entrada y de salida) | P-273 |
| 3 | P-275 | Formatos 3MF, BREP, G-code, VTK y VTU | P-273 |
| 4 | P-276 | Diagnóstico y autoverificación de motores (prueba propia al instalar y a pedido) | — |
| 5 | P-271 | Aislamiento: sin red y sin leer archivos de la persona (AppContainer en Windows; espacios de nombres en Linux) | — |
| 6 | P-269 | Firma digital del publicador | — |
| 7 | P-277 | Entornos Python externos autosuficientes (intérprete propio dentro del paquete, fuera de proceso) | P-276, P-271 |
| 8 | P-278 | Dependencias científicas y bibliotecas nativas incorporadas (runtimes grandes, rutas de bibliotecas por motor) | P-277 |
| 9 | P-279 | Trabajos persistentes y recuperación tras cerrar o caerse OmniCAD | — |
| 10 | P-280 | Encadenamiento de tareas (la salida de una es la entrada de otra) | P-273, P-279 |
| 11 | P-281 | Ejecución secuencial y paralela con cola y tope global | P-280 |
| 12 | P-270 | Caché de resultados por hash de entradas, argumentos y paquete | P-273, P-279 |
| 13 | P-282 | Optimización paramétrica sobre los argumentos de una tarea | P-281, P-270 |
| 14 | P-283 | Visualización científica (campos escalares de VTK/VTU con mapa de color; tablas CSV en gráfico) | P-275 |
| 15 | P-284 | Aceleración GPU opcional (recurso declarado, detección y vuelta a CPU) | P-276 |
| 16 | P-285 | Cierre del SDK 2.1: plugin de ejemplo de punta a punta, guía para agentes y auditoría de MCP/CLI | todos |

## 3. Asignación formal

- **ChatGPT**, de a uno, en este orden: P-273, P-274, P-275, P-276, P-271, P-269, P-277, P-278, P-279, P-280, P-281,
  P-270, P-282, P-283, P-284, P-285.
- **Claude**: verifica e integra cada uno apenas llega su SHA, en Windows (PC) y en Linux (Ubuntu 24.04 en WSL); prueba
  la UI como usuario (E11); actualiza el seguimiento y la página. Si el rechazo de un ítem necesita un arreglo chico,
  Claude lo hace y lo dice; si es grande, vuelve a ChatGPT con la lista exacta.
- Nadie toma el ítem que tiene el otro. ChatGPT no empieza el siguiente sin el «integrado» de Claude.

## 4. Reglas para todos los ítems (ChatGPT las cumple sin que se repitan)

- **Idioma:** todo en español (código, docstrings, mensajes, nombres), salvo los nombres de herramientas MCP, de sus
  parámetros y de las claves del resultado, que van en inglés.
- **Sin Qt** en `sdk_*.py`, `nucleo/`, `timeline/` ni `io_archivos/`: solo `ui/` conoce Qt.
- **Sin dependencias nuevas** en `clon/requirements.txt` sin el OK de Gerardo. Lo que un plugin necesita viaja dentro de
  su `.omplugin`, no en OmniCAD.
- **Manifiesto estricto:** una clave desconocida es rechazo (`_claves`). Un formato nuevo se agrega con
  `format: <n+1>`, y todo paquete de formato viejo sigue andando igual, con su test.
- **Seguridad:** se deniega por defecto; las rutas del paquete pasan por `_ruta_valida`; nada fuera de la carpeta del
  trabajo; nunca `shell=True`; los argumentos son tipados; cada formato o permiso nuevo lleva su permiso y aparece en la
  tarjeta «Autorizar». Un control que falta deja la tarea sin arrancar, con su mensaje.
- **MCP y CLI (regla 10):** toda función nueva lleva su herramienta en `api/` (receta C de `AGENTS.md`) y su comando de
  CLI. Después se regeneran `docs/agentes/herramientas.md` y `docs/agentes/cli.md`.
- **UI (regla 14):** tarjetas según [protocolo_ux.md](../protocolo_ux.md): máximo 5 campos visibles, Aceptar abajo a la
  derecha, errores en 1 renglón, tooltips y estilos solo de `ui/temas.py`.
- **Tests:** cada función nueva lleva su test con un resultado numérico o de contenido. No se rompen
  `clon/tests/test_sdk_*.py`, `test_seguimiento.py`, `test_doc_agentes.py`, `test_claves_comandos.py` ni
  `test_b951_plugin_apagado.py`. ruff limpio con `clon/pyproject.toml`.
- **Docs:** guía `docs/plugins/README.md`, `CHANGELOG.md` › «No publicada» (una línea, en palabras del usuario) y el
  Registro de `PROJECT_LOG.md` (300 caracteres como mucho).
- **Entrega:** rama `trabajo/chatgpt-<ID>` desde el SHA indicado, publicada en GitHub. El informe lleva el SHA, los
  archivos tocados, la salida REAL de ruff y pytest, y lo que no pudo probar. Nada de «listo» sin esa salida.

## 5. Encargo completo · P-273 · Entradas y salidas múltiples con nombre por tarea

**Rama:** `trabajo/chatgpt-P-273` desde `6487b3ba400aa33b8829f9c480a8b53057e68f05`.

**Objetivo.** Hoy una tarea recibe UNA entrada y devuelve UNA salida (`input`/`output`, `{entrada}`/`{salida}`). P-273
le da a cada tarea **puertos con nombre**: varias entradas y varias salidas, cada una con su formato. También deja un
**registro de formatos**, una sola tabla, para que P-274 (JSON/CSV) y P-275 (3MF, BREP, G-code, VTK, VTU) solo agreguen
filas. Es la base de todo el SDK 2.1.

**Archivos que se tocan:**
- `clon/omnicad/sdk_paquetes_nativos.py`:
  - `_tarea()`, `FORMATOS`, `_PERMISO_FORMATO`, `MARCADORES`, `inspeccionar()`;
  - el formato del manifiesto pasa de 1 a 2.
- `clon/omnicad/sdk_tareas_nativas.py`:
  - `escribir_entrada()`, `leer_resultado()`, `TOPE_RESULTADO`, `Trabajo`, `iniciar()`;
  - `resultado_listo()`, `exportar_resultado()`, `aplicar()`, `aplicar_trabajo()`.
- `clon/omnicad/sdk_ejecutor_nativo.py`: `iniciar_tarea()` arma las carpetas `entrada/` y `salida/` por puerto y
  resuelve los marcadores.
- `clon/omnicad/api/herramientas_plugins.py`: `list_plugin_tasks`, `start_plugin_task`, `get_plugin_task_result`.
- `clon/omnicad/cli/cmd_plugin.py` (`omnicad plugin-task`).
- `clon/omnicad/ui/dialogo_tarea_nativa.py`: un campo de selección por puerto de entrada y una fila por salida.
- Tests:
  - `clon/tests/test_sdk_paquetes_nativos.py`, `test_sdk_tareas_nativas.py`, `test_sdk_ejecutor_nativo.py`;
  - el helper de paquetes de prueba `clon/tests/_omplugin.py`.
- Ejemplo: `ejemplos/plugins/motor_nativo/` (Rust, `src/main.rs` y `empaquetar.py`).

**Reutilizar, no duplicar:**
- `_claves`, `_exigir`, `_texto`, `_ruta_valida` y `limites_efectivos` (en `sdk_paquetes_nativos.py`).
- El lector actual de STEP/STL de `leer_resultado()`, con `TOPE_TRIANGULOS` y la exigencia de caras.
- `aplicar()` con `OpOperacionBase` u `OpInsertarMalla`: un paso de timeline que se deshace con Ctrl+Z.
- La concesión por identidad de `sdk_gestor_nativo` (no se toca).
- El vigilante de disco, tiempo y cancelación del ejecutor (no se reescribe).

**Contrato del manifiesto `format: 2`.** En cada tarea, `input` y `output` se reemplazan por:

```json
"inputs":  {"pieza": {"format": "step", "label": "Pieza", "required": true, "multiple": false}},
"outputs": {"resultado": {"format": "stl", "label": "Resultado", "required": true}}
```

- Los nombres de puerto siguen `[a-z][a-z0-9_]*`, de 1 a 32 caracteres.
- Un nombre de puerto no puede repetir el de un argumento (`args`), ni ser `entrada` o `salida`.
- Cada tarea tiene como mucho 8 entradas y 8 salidas; puede no tener entradas, y también puede no tener salidas (una tarea
  sin salida es válida: solo diagnostica o exporta).
- `required` vale `true` por defecto. `multiple` (solo en entradas) vale `false` por defecto: con `true`, recibe varios
  cuerpos en un solo archivo, como hoy.
- Cada formato exige su permiso, como hoy `_PERMISO_FORMATO`.
- `format: 1` (con `input`/`output`) se sigue aceptando: se traduce por dentro a los puertos `entrada` y `salida`, y el
  comando que recibe el motor queda **idéntico byte a byte** al de hoy (test obligatorio).

**Registro de formatos.** Una tabla en `sdk_paquetes_nativos.py`, consumida por `sdk_tareas_nativas.py`. Por formato:
`extension`, `permiso`, `tope_bytes`, función de escritura de entrada, función de lectura de salida y `aplicable`
(si puede entrar al documento). P-273 la carga solo con `step` y `stl`; sus valores actuales no cambian.

**Ejecución:**
- Cada entrada se escribe en `<trabajo>/entrada/<puerto>.<ext>`.
- Cada salida se espera en `<trabajo>/salida/<puerto>.<ext>`.
- Los marcadores del comando son `{<puerto>}` y se reemplazan por esas rutas absolutas.
- Si una entrada opcional queda vacía, se **saca del comando el token que tiene su marcador**.
- Al terminar:
  - cada salida declarada se lee y valida con su formato;
  - si falta una salida `required`, el trabajo falla con el mensaje «La tarea no devolvió «<label>»» y no deja nada a
    medias;
  - si falta una opcional, se ignora;
  - cualquier archivo de `salida/` que no fue declarado se ignora y se borra con el trabajo.

**API (en inglés) y CLI:**
- `start_plugin_task(..., inputs: dict[str, list[str]] | None)`: puerto → referencias de cuerpos. `bodies` sigue
  valiendo como atajo cuando la tarea tiene un solo puerto de entrada. Si se dan las dos cosas, o un puerto que no
  existe, falla con `INVALID_ARGUMENTS` y una pista con los puertos válidos.
- `get_plugin_task_result` devuelve `outputs: {puerto: {format, label, summary}}`. `summary` lleva cuerpos, caras o
  triángulos y bytes.
- Aplicar acepta `outputs: list[str]`; sin ese dato, aplica todas las que se pueden aplicar.
- `list_plugin_tasks` muestra los puertos de cada tarea.
- CLI:
  - `--input <puerto>=c1,c2`, que se puede repetir;
  - `--bodies` queda como atajo de un solo puerto;
  - `--apply [puerto,…]`.

**Interfaz («Correr tarea…»):**
- Un campo de selección de cuerpos por cada puerto de entrada, con su `label` y su tooltip.
- Si los campos pasan de 5, los que siguen van a «Más opciones».
- Al terminar: una fila por salida, con Aplicar y Exportar, más un «Aplicar todo».
- Errores en 1 renglón. Estilos solo de `ui/temas.py`.
- Lista de control de `docs/protocolo_ux.md` pegada en el informe.

**Ejemplo.** El motor Rust suma una tarea `unir_mallas` con 2 entradas STL (`a`, `b`) y 2 salidas STL: `union`, que es
la concatenación de triángulos, y `solo_a`, que es una copia. Además, el `empaquetar.py` del ejemplo arma el paquete en
formato 2.

**Criterios de aceptación (medibles):**
1. Un paquete de `format: 1` del ejemplo actual se instala, se autoriza y corre como hoy. Su comando es idéntico byte a
   byte. Todos los tests de `test_sdk_*.py` que ya existen siguen pasando sin cambios en lo que comprueban.
2. `unir_mallas` corre con 2 cuerpos en 2 puertos. Devuelve `union`, con triángulos(a) + triángulos(b) (exacto), y
   `solo_a`, con triángulos(a). Al aplicar `union` aparece 1 paso nuevo en el timeline, y Ctrl+Z lo saca.
3. Si falta una salida `required`, el trabajo falla con el mensaje exacto y la carpeta del trabajo no queda. Si falta
   una salida opcional, el trabajo termina bien sin ella.
4. Se rechazan:
   - un puerto repetido o igual a un argumento;
   - más de 8 entradas o 8 salidas;
   - un formato desconocido, o un formato sin su permiso;
   - un marcador de un puerto no declarado.
   Cada caso tiene su test.
5. Por MCP, `start_plugin_task` con `inputs` de 2 puertos y `get_plugin_task_result` con `outputs`. Por CLI,
   `omnicad plugin-task ... --input a=c1 --input b=c2 --apply union` devuelve 0, y el documento queda con el paso.
6. Los mismos tests pasan en Windows y en Linux (Ubuntu 24.04, systemd `--user`), salvo los marcados «solo Windows».
7. `docs/agentes/herramientas.md` y `cli.md` están regenerados y `test_doc_agentes.py` en verde. La guía
   `docs/plugins/README.md` tiene la sección «Entradas y salidas» con un manifiesto `format: 2` completo. `CHANGELOG.md`
   lleva su línea.

**Casos límite que llevan test:**
- un mismo cuerpo en 2 puertos;
- un puerto `multiple` con 0 cuerpos (si es `required`, se rechaza antes de lanzar);
- una salida que es un symlink o una carpeta: se rechaza;
- una salida más grande que `tope_bytes`: se rechaza sin leerla entera;
- una salida con nombre en otra caja de letras (`Union.STL`): no cuenta;
- 8 entradas exactas: pasan;
- una tarea sin entradas;
- cancelar con 2 entradas ya copiadas: la carpeta no queda.

**Seguridad:** las rutas de los puertos las arma OmniCAD, nunca el paquete. El motor no puede pedir que lean archivos
fuera de `salida/`. La tarjeta «Autorizar» muestra los formatos de cada puerto de lectura y de escritura.
