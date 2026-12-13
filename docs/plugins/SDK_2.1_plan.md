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
| Dependencias y bibliotecas nativas incorporadas | **Parcial** | EXE + DLL propia andan (ejemplo `clon/tests/plugins_prueba/motor_nativo`); tope de 2 GiB por paquete y 4 GiB descomprimido (`TOPE_ARCHIVO`, `TOPE_CONTENIDO`); falta resolver runtimes grandes compartidos y el `PATH`/`LD_LIBRARY_PATH` por motor |
| Aislamiento y seguridad de motores | **Parcial** | Windows: AppContainer LPAC dentro del Job Object (P-290); Linux: espacios de nombres y cgroup v2 con `systemd-run --user` (P-271). Topes de tiempo, memoria, CPU, procesos y disco, sin red ni archivos de la persona |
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
| 4 | P-276 | Diagnóstico y autoverificación de motores (revisión al instalar; autoprueba tras autorizar y a pedido) | P-274 |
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
| 16 | P-285 | Cierre del SDK 2.1: plugin de ejemplo de punta a punta, guía para agentes y auditoría de MCP/CLI; skill aparte `omnicad-plugins` (cómo hacer un plugin), instalada por `omnicad setup` junto a `omnicad`, con su test (Gerardo, 8/12) | todos |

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
- Ejemplo: `clon/tests/plugins_prueba/motor_nativo/` (Rust, `src/main.rs` y `empaquetar.py`).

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

## 6. Encargo completo · P-274 · Datos científicos JSON y CSV

**Rama:** `trabajo/chatgpt-P-274` desde el `main` con P-273 integrado (el SHA lo da el mensaje de Claude).

**Objetivo.** Que una tarea reciba y devuelva **datos**, no solo geometría. JSON para parámetros, configuraciones y
resultados estructurados; CSV para tablas (mediciones, curvas, resultados por nodo). Es lo que necesita un motor
científico para recibir sus casos y devolver sus números.

**Base que ya existe (P-273), no se duplica:**
- `sdk_paquetes_nativos.REGISTRO_FORMATOS`, con las claves `extension`, `permiso`, `tope_bytes`, `escribir`, `leer` y
  `aplicable`. P-274 agrega las filas `json` y `csv`.
- `sdk_puertos_nativos.py` tiene `puertos`, `validar_puertos`, `validar_seleccion`, `preparar_archivos`,
  `comprobar_salida` y `leer_salidas`. Las fuentes de una entrada se generalizan: hoy son solo cuerpos.
- `api/herramientas_plugins.start_plugin_task(..., inputs=...)` y `cli/cmd_plugin.py --input`.
- `ui/dialogo_tarea_nativa.py`: un campo por puerto y una fila por salida.

**Contrato:**
- Formatos nuevos:
  - `json`: extensión `.json`, permiso nuevo `datos`, tope de 64 MiB, `aplicable: false`;
  - `csv`: extensión `.csv`, permiso `datos`, tope de 256 MiB, `aplicable: false`.
- El permiso `datos` se agrega a `_PERMISOS` y a la tarjeta «Autorizar», con el texto «Leer y escribir datos (JSON y
  CSV)».
- **Fuentes de una entrada de datos.** En el manifiesto, cada puerto `json`/`csv` declara `"source"` con uno de estos
  valores:
  - `"file"`: la persona elige un archivo;
  - `"parameters"`: OmniCAD escribe los parámetros del documento como
    `{"<nombre>": {"value": <float>, "unit": "<mm|deg|…>", "expression": "<texto>"}}`.
  Solo `json` admite `parameters`.
- **Validación de lo que se escribe y se lee.** Se aplica a la entrada que se copia y a toda salida:
  - JSON: UTF-8; profundidad ≤ 64; sin claves repetidas (reusar `_objeto` de `sdk_paquetes_nativos`); números finitos.
  - CSV: UTF-8 (con o sin BOM); separador `,`; primera fila de encabezados; ≤ 1 000 columnas y ≤ 5 000 000 filas; todas
    las filas con la misma cantidad de columnas.
  - Lo que no cumple se rechaza con un mensaje de 1 renglón que dice el puerto y la fila o la ruta JSON del error.
- **Resultado.** `get_plugin_task_result` › `outputs.<puerto>.summary`:
  - para `json`: `{"bytes", "keys"}` (las claves de primer nivel, 50 como mucho);
  - para `csv`: `{"bytes", "rows", "columns", "header"}`.
- **Herramienta nueva `read_plugin_task_output(job, output, offset=0, limit=100)`:**
  - para `csv`, devuelve filas paginadas;
  - para `json`, devuelve el valor completo si ocupa ≤ 1 MiB; si ocupa más, el error `OUTPUT_TOO_LARGE`, con la pista
    «exportalo».
  - Es lo que usan el Asistente y MCP para leer números sin exportar.
- **Aplicar parámetros (opcional, permiso aparte `parametros`).** Una salida `json` declarada con `"apply": "parameters"`
  actualiza los parámetros del documento que ya existen y tienen el mismo nombre:
  - todo junto, en UN paso de deshacer;
  - sin crear parámetros nuevos;
  - un nombre desconocido o un valor no numérico rechaza todo el cambio, con su mensaje.
- **API y CLI:**
  - `inputs` acepta, por puerto, `["c1", …]` (cuerpos, como hoy), `{"file": "<ruta>"}` o `{"parameters": true}`.
  - CLI: `--input datos=@archivo.csv` (archivo) y `--input caso=@parametros` (parámetros del documento).
  - `--export <puerto>=<ruta>` para guardar una salida de datos.
- **Interfaz:**
  - puerto `file`: un campo de archivo con «Elegir…», que abre en la última carpeta usada;
  - puerto `parameters`: un renglón fijo, «Parámetros del documento (N)»;
  - salida `csv`: vista previa de 20 filas en «Más opciones» y Exportar;
  - salida `json`: vista previa con sangría, de 200 renglones como mucho, y Exportar.
- **Ejemplo Rust.** Tarea `estadisticas`:
  - entrada `tabla` (csv, `file`);
  - salida `resumen` (json: cantidad de filas, y mínimo, máximo y promedio por columna numérica);
  - salida `normalizada` (csv: cada columna numérica llevada a 0..1).
  Más una tarea `escalar_parametros`: entrada `caso` (json, `parameters`) y salida `nuevos` (json, `apply:
  "parameters"`), que multiplica cada valor por el argumento `factor`.

**Criterios de aceptación (medibles):**
1. Los paquetes `format: 1` y los `format: 2` que ya existen corren igual. Todos los tests `test_sdk_*.py` que existen
   siguen pasando.
2. `estadisticas` con un CSV de 3 columnas y 1 000 filas conocidas devuelve min, max y promedio exactos (tolerancia
   1e-9). `normalizada` tiene 1 000 filas, con cada columna en [0, 1].
3. `escalar_parametros` con `factor=2` sobre un documento con `largo=10 mm` deja `largo=20 mm` en UN paso. Ctrl+Z vuelve
   a 10. Sin el permiso `parametros`, Aplicar queda en gris y dice por qué.
4. Se rechazan, cada uno con su test y su mensaje: JSON con clave repetida, profundidad 65, `NaN`, CSV con filas
   desparejas, CSV sin encabezado, salida mayor que el tope, y `source: "parameters"` en un puerto `csv`.
5. `read_plugin_task_output` pagina un CSV de 10 000 filas (offset 9 990 y limit 100 → 10 filas). Un JSON de 2 MiB da
   `OUTPUT_TOO_LARGE`.
6. CLI: `omnicad plugin-task motor_nativo estadisticas --input tabla=@t.csv --export resumen=r.json` devuelve 0 y
   `r.json` coincide con el criterio 2.
7. Los tests pasan en Windows y en Linux (WSL con usuario común). `herramientas.md` y `cli.md` están regenerados. La guía
   `docs/plugins/README.md` tiene la sección «Datos JSON y CSV». `CHANGELOG.md` lleva su línea.

**Casos límite con test:**
- CSV vacío con encabezado: 0 filas, válido;
- CSV con BOM;
- un campo entre comillas con una coma adentro;
- JSON `[]` y `{}`;
- un documento sin parámetros con `source: "parameters"`: `{}`, válido;
- un archivo de entrada que se borra entre elegirlo y correr: mensaje claro, sin lanzar;
- una ruta de entrada con caracteres no ASCII.

**Seguridad:**
- El archivo de entrada se **copia** a `entrada/`: el motor nunca recibe la ruta original de la persona.
- Los parámetros se escriben como datos, nunca como código.
- La vista previa no interpreta HTML ni fórmulas (un CSV con `=CMD(...)` se muestra como texto).
- `read_plugin_task_output` lee solo de la carpeta del trabajo.

## 7. Encargo completo · P-275 · Formatos 3MF, BREP, G-code, VTK y VTU

**Rama:** `trabajo/chatgpt-P-275` desde el `main` con P-274 integrado (el SHA lo da el mensaje de Claude).

**Objetivo.** Que una tarea intercambie los formatos que usan la impresión 3D, OpenCascade y el cálculo científico.
- **3MF** se aplica como **malla**.
- **BREP** se aplica como **cuerpo** exacto.
- **G-code, VTK y VTU** quedan como **datos**, con su resumen y su vista previa. Verlos en el visor es P-283.

**Qué hace OpenCascade con cada formato (comprobado el 8/12 en `cadquery-ocp`):**
- BREP es el formato nativo de OCC: `BRepTools.Read_s` y `Write_s`, ya envueltos en `nucleo/intercambio.py`.
- OCP no trae lector de 3MF, G-code, VTK ni VTU: sus únicos módulos de malla son `RWMesh` y `RWGltf`.
  `IVtk*` es solo para mostrar con VTK, no para leer archivos.
- 3MF ya lo lee y lo escribe `nucleo/malla.py`, con `zipfile` y `xml.etree` de la biblioteca estándar.
- El paquete `vtk` 9.6.2 está en el venv solo porque lo arrastra `cadquery-ocp`. El instalador lo excluye
  (`instalador/omnicad.spec:38`, `EXCLUIR`), así que **OmniCAD no puede importar `vtk`**.

**Dependencias nuevas: ninguna.**
- 3MF reusa el lector y el escritor que ya existen.
- BREP usa OCC.
- G-code se lee como texto.
- VTK y VTU se leen con `struct`, `base64`, `zlib`, `xml.etree` y `numpy`, que ya están.
- Los tests pueden usar `vtk` solo para comparar resultados, con `pytest.importorskip("vtk")`, nunca el código de la
  app.
- `lib3mf`, `trimesh` y `meshio` no están instalados y no se agregan.

**Base que ya existe (P-273 y P-274), no se duplica:**
- `sdk_paquetes_nativos.REGISTRO_FORMATOS`, con las filas `step`, `stl`, `json` y `csv`. P-275 agrega cinco filas.
- `sdk_datos_nativos.Datos`, con `formato`, `contenido`, `resumen`, `leer` y `exportar`; también `leer_datos` y
  `copiar_datos`. Las salidas de datos nuevas son `Datos`, así `leer_resultado` no les aplica el control de caja.
- `sdk_tareas_nativas`: `leer_resultado`, `aplicar` (`ml.Malla` → `OpInsertarMalla`, forma OCC → `OpOperacionBase`) y
  `exportar_resultado`.
- `io_archivos/exportar.py`: `exportar_malla(..., formato="3mf")` y `exportar_brep(cuerpos, ruta)` para escribir las
  entradas. No se escribe un escritor nuevo.
- `nucleo/malla.leer_3mf` (unidades del archivo, transformadas, un grupo por objeto, tope `TOPE_MIEMBRO_3MF`).
- `nucleo/intercambio.leer_brep` y `escribir_brep`.
- `herramientas_plugins.get_plugin_task_result` y `read_plugin_task_output`, más `cli/cmd_plugin.py` con `--input`,
  `--export` y `--read`.

**Contrato:**
- **Manifiesto `format: 4`.** Lo exige la regla de la sección 4: un formato nuevo va con `format: <n+1>`.
  - `format: 3` acepta solo `step`, `stl`, `json` y `csv`.
  - `format: 4` acepta todo el registro.
  - Los formatos 1, 2 y 3 siguen igual.
  - Un `format: 3` con un puerto `3mf` se rechaza con «Formato de puerto desconocido».
  - Hoy la línea 161 de `sdk_paquetes_nativos.py` habilita todo el registro desde el 3. Eso se reemplaza por una tupla
    `FORMATOS_V3`, junto a `FORMATOS_ANTERIORES`.
- **Filas nuevas de `REGISTRO_FORMATOS`:**

  | Clave | `extension` | `permiso` | `tope_bytes` | `escribir` (entrada) | `leer` (salida) | `aplicable` |
  |---|---|---|---|---|---|---|
  | `3mf` | `3mf` | `mallas` | 256 MiB | `exportar_malla(cuerpos, ruta, formato="3mf")` | `ml.leer_3mf` + tope de triángulos + caja | `True` |
  | `brep` | `brep` | `solidos` | 256 MiB | `exportar_brep(cuerpos, ruta)` | `intercambio.leer_brep` + `geo.caras` + `geo.es_valida` + caja | `True` |
  | `gcode` | `gcode` | `datos` | 256 MiB | `copiar_datos(..., "gcode")` | `Datos` con `resumen_gcode` | `False` |
  | `vtk` | `vtk` | `datos` | 256 MiB | `copiar_datos(..., "vtk")` | `Datos` con `leer_vtk` | `False` |
  | `vtu` | `vtu` | `datos` | 256 MiB | `copiar_datos(..., "vtu")` | `Datos` con `leer_vtu` | `False` |

  - Los topes viven como constantes en `sdk_datos_nativos.py`, igual que `TOPE_JSON` y `TOPE_CSV`.
  - El registro las nombra; no se repiten números.
- **Permisos.** No hay permisos nuevos.
  - 3MF usa `mallas` y BREP usa `solidos`.
  - G-code, VTK y VTU usan `datos`.
  - La etiqueta de `ui/dialogo_plugins.py:21` pasa a «Leer y escribir datos (JSON, CSV, G-code, VTK y VTU)».
- **Fuentes de una entrada:**
  - `3mf` y `brep`: cuerpos del documento, como `step` y `stl`, sin `source`. Un archivo de la persona entra por
    Insertar, no por la tarea.
  - `gcode`, `vtk` y `vtu`: `"source": "file"` obligatorio.
  - En `sdk_puertos_nativos.validar_puertos`, `es_dato` deja de comparar contra `("json", "csv")` y pasa a ser
    `formato_manifiesto >= 3 and not REGISTRO_FORMATOS[formato]["aplicable"]`.
  - `"parameters"` sigue siendo solo de `json`.
- **Partes del código que hoy solo conocen los formatos viejos, y qué hacen con P-275:**
  - `sdk_datos_nativos.leer_datos`: tiene el dict de topes `{"json", "csv"}`, que suma `gcode`, `vtk` y `vtu`. Cada
    formato valida y resume con su función.
  - `Datos.leer`: suma `gcode` (renglones paginados) y `vtk`/`vtu` (filas paginadas).
  - `Datos.rejilla()`: método nuevo. Devuelve la `Rejilla` de un `vtk`/`vtu` y es lo que usará P-283.
  - `sdk_tareas_nativas.exportar_resultado`:
    - malla → `.stl` o `.3mf` (`ml.escribir_3mf`);
    - forma → `.step`/`.stp` o `.brep` (`intercambio.escribir_brep`);
    - `Datos` → su extensión.
  - `sdk_tareas_nativas`: suma `_leer_3mf` y `_leer_brep` al lado de `_leer_stl` y `_leer_step`, con los mismos
    controles. Lo que pasa de `TOPE_TRIANGULOS` o queda a más de 1 km se rechaza.
  - `herramientas_plugins.read_plugin_task_output`: el control «no es JSON ni CSV» pasa a aceptar todo `Datos`. Los
    docstrings de `get_plugin_task_result` (`export_path`) y `read_plugin_task_output` nombran los formatos nuevos.
  - `cli/cmd_plugin.py`: cambian los textos de ayuda de `--export` y `--read`.
- **Módulo nuevo `clon/omnicad/sdk_formatos_ciencia.py`**, sin Qt y sin OCC:
  - `resumen_gcode(contenido) -> dict`;
  - `leer_vtk(contenido) -> Rejilla`;
  - `leer_vtu(contenido) -> Rejilla`;
  - `@dataclass Rejilla`, con estos campos:
    - `puntos`: `(N, 3) float64`;
    - `conectividad`: `int64`;
    - `desplazamientos`: `int64`, de largo `celdas + 1`, empezando en 0;
    - `tipos`: `uint8`, con los códigos de celda de VTK;
    - `campos`: `{nombre: Campo(asociacion="point"|"cell", valores=(n, k) float64)}`.
  - Más `Rejilla.resumen()`.
- **G-code (texto):**
  - UTF-8, con o sin BOM; renglones de 64 KiB como mucho; 20 000 000 renglones como mucho.
  - Comentarios `;…` y `(…)`.
  - Se interpretan `G0`, `G1` y `G2`/`G3` (los arcos cuentan; su caja usa los extremos), `G20`/`G21` (pulgadas o mm;
    todo se informa en mm), `G90`/`G91`, `M82`/`M83` y `G92` (reinicio de E y de ejes).
  - Lo demás se ignora sin error: un G-code no se ejecuta, se describe.
  - Resumen: `{"bytes", "lines", "moves", "arcs", "extrude_mm", "layers", "bbox", "units"}`, donde:
    - `extrude_mm` suma solo lo que avanza el E;
    - `layers` es la cantidad de Z distintas con extrusión;
    - `bbox` es la caja de los movimientos que extruyen (`null` si no hay);
    - `units` es la unidad declarada en el archivo.
- **VTK legacy (`.vtk`):**
  - Versiones 2.0 a 5.1.
  - `ASCII` o `BINARY`; el binario es big-endian, según la página oficial de VTK.
  - `DATASET UNSTRUCTURED_GRID` o `POLYDATA`:
    - POLYDATA convierte `VERTICES`, `LINES`, `POLYGONS` y `TRIANGLE_STRIPS` en celdas con los tipos 1, 4, 7 y 6;
    - `CELLS` + `CELL_TYPES` en el diseño viejo (`n size` con el conteo adelante);
    - en el 5.1, `CELLS n_offsets n_conn` + `OFFSETS <tipo>` + `CONNECTIVITY <tipo>`. Así lo escribe VTK 9.6, comprobado
      el 8/12.
  - `POINT_DATA` y `CELL_DATA` con `SCALARS` (con `LOOKUP_TABLE`, que se ignora), `VECTORS`, `NORMALS` y `FIELD`.
  - Se saltean los bloques `METADATA`, que VTK 9 escribe.
  - Tipos de dato: `bit`, `unsigned_char`, `char`, `unsigned_short`, `short`, `unsigned_int`, `int`, `unsigned_long`,
    `long`, `float`, `double` y `vtktypeint64`/`vtktypeint32`.
  - Cualquier otro `DATASET` (`STRUCTURED_POINTS`, `STRUCTURED_GRID`, `RECTILINEAR_GRID`, `FIELD` suelto) se rechaza
    con «No disponible: VTK <tipo>; usá UNSTRUCTURED_GRID o POLYDATA».
- **VTU (XML, `.vtu`):**
  - Solo `VTKFile type="UnstructuredGrid"`. Otro `type` (`PolyData`, `ImageData`, `P…` paralelos) se rechaza con
    «No disponible».
  - Atributos `byte_order` (`LittleEndian`/`BigEndian`), `header_type` (`UInt32` o `UInt64`; si falta, `UInt32`) y
    `compressor` (ausente o `vtkZLibDataCompressor`; otro se rechaza).
  - `DataArray` con `format`:
    - `ascii`;
    - `binary`: base64 en línea;
    - `appended`: con `offset`, sobre `AppendedData encoding="base64"` o `"raw"`, cuyo primer carácter `_` no es dato.
  - Tipos `Int8` a `UInt64`, `Float32` y `Float64`.
  - `Points`, más `Cells` con `connectivity`, `offsets` y `types`, más `PointData` y `CellData`.
  - Varias `Piece` se concatenan, desplazando los índices.
  - ⚠ La página oficial no describe el encabezado de los bloques binarios. Se toma el que escribe VTK 9.6:
    - sin compresión, un entero con la cantidad de bytes;
    - con zlib, `[bloques, tamaño de bloque, tamaño del último, tamaños comprimidos…]`, en el `header_type`;
    - en `binary` en línea comprimido, el encabezado y los datos van en dos base64 seguidos.
  - Se fija con los tests contra archivos escritos por `vtk`.
  - `AppendedData` en `raw` no es XML válido. Se separa por bytes antes de parsear: se parsea el XML hasta
    `<AppendedData` y los datos se toman de los bytes que siguen al `_`.
- **Topes de VTK y VTU** (constantes en `sdk_formatos_ciencia.py`):
  - 20 000 000 puntos y 20 000 000 celdas;
  - 64 campos por asociación y 9 componentes por campo;
  - 1 GiB descomprimido en total en un VTU, controlado bloque por bloque con `zlib.decompressobj(...).decompress(dato,
    resto)` **antes** de reservar memoria;
  - índices de conectividad dentro de `[0, N)`, desplazamientos crecientes y números finitos.
- **XML hostil.** Antes de parsear un VTU, y antes de parsear un 3MF devuelto por un motor o insertado por la persona,
  se rechaza todo `<!DOCTYPE` o `<!ENTITY`, solo con la biblioteca estándar, sin `defusedxml`.
  - Va en `nucleo/malla.leer_3mf` mismo, así también protege Insertar malla.
  - En el mismo lugar, un índice de triángulo fuera de rango o un número no válido dan `geo.ErrorGeometria`, no
    `IndexError` ni `ValueError` sueltos.
- **Resultado.** `get_plugin_task_result` › `outputs.<puerto>.summary`:
  - `3mf`: como `stl`, `{"kind": "mesh", "bbox", "bytes", "triangles"}`, más `"objects"`;
  - `brep`: como `step`;
  - `gcode`: el resumen de arriba;
  - `vtk`/`vtu`: `{"bytes", "points", "cells", "cell_types": {"<código>": n}, "bbox", "point_fields": [...],
    "cell_fields": [...]}`, donde cada campo es `{"name", "components", "min", "max"}`.
- **`read_plugin_task_output(job, output, offset=0, limit=100, field=None)`:**
  - `gcode`: `{"lines": [...], "total"}`, paginado.
  - `vtk`/`vtu` sin `field`: filas `[x, y, z]` de los puntos.
  - `vtk`/`vtu` con `field`: las filas de ese campo, más `"association"`.
  - `limit` va de 1 a 1000, como en CSV.
  - Un `field` que no existe da `INVALID_ARGUMENTS`, con la lista de nombres en la pista.
- **Aplicar:**
  - `3mf` → `OpInsertarMalla`: un cuerpo de malla; los objetos del 3MF quedan como grupos de caras, igual que Insertar
    malla.
  - `brep` → `OpOperacionBase` (sólido o superficie).
  - Los dos en UN paso de deshacer y con el permiso `aplicar_resultados`, como hoy.
  - `gcode`, `vtk` y `vtu` no se aplican: Aplicar queda en gris con «No disponible: se ve en P-283; por ahora,
    Exportar».
- **API y CLI:**
  - `inputs` acepta `{"file": "<ruta>"}` para `gcode`, `vtk` y `vtu`, y cuerpos para `3mf` y `brep`.
  - CLI:
    - `--input campo=@malla.vtu`;
    - `--export trayectoria=t.gcode`;
    - `--read campo --field altura --offset 0 --limit 100`, donde `--field` es nuevo.
- **Interfaz** (`ui/dialogo_tarea_nativa.py`):
  - salida `3mf`/`brep`: la misma fila que `stl`/`step`, con Aplicar y Exportar;
  - salida `gcode`: el resumen en 1 renglón (capas, mm de filamento, caja), más una vista previa de 200 renglones como
    mucho, sin cortar renglones, en «Más opciones», y Exportar;
  - salida `vtk`/`vtu`: el resumen en 1 renglón (puntos, celdas, campos), más una tabla de campos (nombre, de puntos o
    de celdas, componentes, mínimo, máximo) en «Más opciones», y Exportar;
  - entrada `gcode`/`vtk`/`vtu`: el mismo campo de archivo con «Elegir…» de P-274.
- **Ejemplo Rust** (`clon/tests/plugins_prueba/motor_nativo`, sigue **sin crates**, solo `std`):
  - Tarea `campo_altura`: entrada `pieza` (stl, cuerpos). Lee el STL binario y no une vértices. Tiene dos salidas:
    - `campo` (vtk legacy ASCII, `POLYDATA`), con el campo de puntos `altura` (= z) y el campo de celdas `area`;
    - `campo_xml` (vtu, `format="ascii"`), con los mismos datos.
  - Tarea `espiral`: argumentos `radio`, `altura` y `capa`, y salida `trayectoria` (gcode). Hace un vaso por capas:
    `G21`, `G90`, `M83`, una vuelta circular de 72 segmentos `G1` por capa a Z constante (así cada capa es una sola
    Z) y extrusión fija por mm.
  - 3MF y BREP **no** van en Rust: un 3MF necesita escribir un ZIP y un BREP, la topología de OCC; los dos piden una
    biblioteca. Se prueban con el motor de prueba de los tests (el patrón de `test_sdk_tareas_nativas.py`), en Python
    con `zipfile` y OCC.

**Criterios de aceptación (medibles):**
1. Los paquetes `format: 1`, `2` y `3` que ya existen corren igual, y todos los `test_sdk_*.py` siguen pasando. Un
   `format: 3` con un puerto `3mf` se rechaza, y el mismo paquete con `format: 4` se acepta.
2. **3MF.** Una entrada `3mf` del cuerpo `c1` (caja de 10 × 20 × 30 mm) llega al motor con esa caja (tolerancia 1e-6).
   - Un motor que devuelve un cubo de 10 mm en 3MF (12 triángulos, 2 objetos) se aplica en UN paso: 1 cuerpo de malla
     de 12 triángulos y 2 grupos, caja `[0, 10]³` (1e-9) y volumen 1000 (1e-6).
   - Ctrl+Z lo saca. Exportar `.3mf` y volver a leerlo da los mismos 12 triángulos.
3. **BREP.** Una entrada `brep` de un cilindro de r = 5 y h = 10 vuelve del motor eco con un volumen de `250π`
   (relativo 1e-9). Se aplica como sólido en UN paso. Exportar `.brep` y releerlo da el mismo volumen.
4. **G-code.** `espiral` con `radio=20 altura=10 capa=0.2` da `layers = 50`, `units = "mm"`, `arcs = 0` y una `bbox` en
   `[-20, 20]² × [0.2, 10]` (1e-6). `moves` y `extrude_mm` son exactos contra la fórmula de la tarea (1e-9).
   - Un archivo fijo en `M82` con `G92 E0` y el mismo en `M83` dan el mismo `extrude_mm` (1e-9).
   - CLI: `omnicad plugin-task motor_nativo espiral radio=20 altura=10 capa=0.2 --export trayectoria=t.gcode` devuelve
     0, y `t.gcode` tiene ese resumen.
5. **VTK y VTU.** `campo_altura` sobre el cubo de 10 mm da 36 puntos y 12 celdas en los dos formatos, `altura` en
   [0, 10] y la suma de `area` = 600 (1e-9).
   - Con `vtk` disponible, una rejilla de 2 tetraedros con un campo de puntos y uno de celdas escrita por VTK en estos
     modos da los mismos puntos, celdas y campos (1e-12):
     - legacy ASCII 5.1;
     - legacy BINARY 4.2;
     - VTU `ascii`;
     - VTU `binary` sin compresión;
     - VTU `binary` zlib;
     - VTU `appended` base64;
     - VTU `appended` raw.
   - `read_plugin_task_output` con `field="altura"`, `offset=30` y `limit=100` devuelve 6 filas.
6. **Rechazos.** Cada uno con su test y su mensaje de 1 renglón, sin `Traceback`:
   - VTU con `<!DOCTYPE` o `<!ENTITY`;
   - 3MF con `<!ENTITY`;
   - VTU zlib que pasa de 1 GiB descomprimido, cortado antes de reservar memoria;
   - VTU que declara más puntos que el tope;
   - índice de celda fuera de rango;
   - 3MF con índice de triángulo fuera de rango;
   - 3MF por encima de `TOPE_TRIANGULOS`;
   - BREP a más de 1 km;
   - G-code con un renglón de más de 64 KiB;
   - G-code que no es UTF-8, con el número de renglón;
   - VTK `STRUCTURED_POINTS`;
   - VTU `type="PolyData"`;
   - `source` que falta en un puerto `gcode`.
7. Los tests pasan en Windows y en Linux (WSL con usuario común). `herramientas.md` y `cli.md` están regenerados. La
   guía `docs/plugins/README.md` tiene la sección «Formatos 3MF, BREP, G-code, VTK y VTU», con la tabla de qué se aplica
   y qué queda como dato. `CHANGELOG.md` lleva su línea.

**Casos límite con test:**
- G-code vacío: 0 renglones, válido, con `bbox: null`.
- G-code solo con `G0` (viajes sin extruir): `layers = 0`.
- G-code en `G20`: la `bbox` sale en mm (× 25,4).
- VTK y VTU con 0 celdas y puntos sueltos: válidos.
- VTU con varias `Piece`: índices desplazados bien.
- VTU `BigEndian`.
- VTU con `header_type="UInt64"`.
- Campo de 9 componentes (tensor).
- 3MF con unidad `inch`.
- 3MF con componentes anidados: las transformadas se aplican.
- BREP de una superficie abierta: se aplica como superficie.
- Un archivo de entrada que se borra entre elegirlo y correr: mensaje claro, sin lanzar.

**Seguridad:**
- Un G-code nunca se manda a una máquina ni a un puerto: OmniCAD solo lo describe, lo muestra como texto y lo exporta.
- Todo XML (VTU y 3MF) se rechaza con DTD o entidades antes de parsear.
- Los tamaños declarados en encabezados binarios se controlan contra el tope y contra los bytes que de verdad hay antes
  de reservar memoria.
- Los topes de bytes, puntos, celdas, triángulos y descompresión se controlan siempre, aunque el archivo venga del motor
  autorizado.
- `read_plugin_task_output` y la vista previa leen solo de la carpeta del trabajo y no interpretan nada: el texto se
  muestra como texto.

## 8. Encargo completo · P-276 · Diagnóstico y autoverificación de motores

**Rama:** `trabajo/chatgpt-P-276`, desde `e95103aaa5f4df9eaf6e65fa49bd978e364fd659`
(P-275, excepción indicada por Gerardo; OpenCode verifica P-275 en su rama). Solo P-276.

**Objetivo.** Saber si un motor instalado conserva sus archivos, puede arrancar y supera una prueba propia.
Un paquete profesional debe poder comprobar sus bibliotecas y cálculos mínimos sin abrir un documento.

**Base y dependencias:** reusa los puertos de P-273 y la salida JSON de P-274; no agrega dependencias externas.
Reusar `sdk_paquetes_nativos.inspeccionar`, el inventario
SHA-256, el gestor y la autorización vinculada a la identidad; `sdk_ejecutor_nativo.iniciar_tarea`,
Job Object/systemd del usuario, límites, cancelación, salida acotada y carpeta temporal.
Reusar `sdk_puertos_nativos.comprobar_salida` y el lector JSON estricto. Sin Qt en SDK.
No agregar aislamiento de red/archivos (P-271), firma, persistencia de trabajos ni runtimes.

**Contrato:**
- Manifiesto `format: 5`. Conserva los formatos 1–4 sin cambio; estos rechazan la nueva clave.
  Clave raíz opcional `"self_tests": {"motor": "autoprueba"}`, mapa de ID de motor declarado a ID de
  tarea declarada; máximo 8, sin motor ni tarea desconocidos. La tarea corresponde al mismo engine,
  tiene inputs {}, args ausentes o {}, una sola salida obligatoria `report` JSON (sin apply),
  y usa el marcador {report}. Requiere los permisos existentes motores y datos. Sin nuevas rutas
  ni comandos especiales: se aplican todas las reglas normales de la tarea. Formato 5 acepta los
  mismos nueve formatos que 4. Un motor sin prueba declarada sigue siendo válido.
- Límites adicionales de una prueba: seconds <= 10, memory_mb <= 256, disk_mb <= 16 (declarados
  explícitamente, no ampliar los límites del ejecutor). Una prueba a la vez dentro del diagnóstico.
- Informe del motor: archivo report.json, máximo 64 KiB, UTF-8, JSON estricto, objeto exacto
  `{"ok": true, "checks": [{"name": "calculo", "ok": true, "message": "2+2=4"}]}`.
  De 1 a 32 comprobaciones, nombre único no vacío de hasta 64 caracteres, mensaje de hasta 200;
  sin saltos ni controles, booleanos reales, ok equivale a all(checks.ok). Claves extra o faltantes,
  duplicados, datos no finitos, salida ausente o excesiva: fallo. Exit 0 no basta para aprobar.
- Diagnóstico estático al instalar/actualizar: ya se comprueba inventario, plataforma, hashes y
  declaración; se informa la prueba declarada pendiente de autorización. **Nunca ejecutar al
  instalar sin autorización** (incluida instalación por API/CLI). La ventana ejecuta automáticamente
  las pruebas declaradas después de la primera autorización de esa identidad; no autoriza a pedido
  del motor. A pedido también se comprueba el SHA-256 actual de los archivos de la extracción
  antes de arrancar. No confiar solo en fecha y tamaño. Sin prueba: estado not_declared.
- Nuevo `sdk_diagnostico_nativo.py`: `diagnosticar(plugin, motor=None, *, ejecutar=True, cancelacion=None)`.
  Obtiene registro instalado, valida identidad/integridad, plataforma y autorización; no necesita
  documento. Para cada motor elegido: usa la misma tarea y ejecutor, espera, valida report solo
  dentro de la carpeta del trabajo, elimina temporales incluso al fallar. La cancelación corta
  el proceso y no lanza los siguientes. Si cambia la versión durante la prueba, no dar aprobado.
  Sin almacenar resultados persistentes; la prueba es una instantánea informativa, no certifica
  seguridad ni bloquea automáticamente tareas normales. Una falla no concede ni revoca permisos.
- Resultado API: `{"plugin": id, "sha256": hash, "integrity": bool, "granted": bool,
  "available": bool, "motors": [{"engine": id, "state": "...", "message": "...",
  "checks": [...], "engine_output": "..."}]}`. Estado passed/failed/not_declared/not_granted/
  unavailable/not_run/canceled/changed (fallo de límites mantiene el motivo del ejecutor
  en message). Salida del motor solo últimos 2000 caracteres como texto. Resultado no contiene
  rutas de la máquina salvo las ya presentes en el log del motor. Mensajes de estado propios
  en un renglón, máximo 45 caracteres. No prometer que una autoprueba comprueba todo el motor.
- API/MCP: `diagnose_native_plugin(plugin, engine=None, run=True)` síncrona y sin documento.
  run=false solo inventario, nunca inicia motor; ID inexistente o engine inválido da INVALID_ARGUMENTS.
  El diagnóstico no cambia el documento ni la concesión. Agregar declaración de pruebas a
  list_plugins/check_plugin_package sin ejecutar. CLI `omnicad plugin-diagnose <plugin>
  [--engine <id>] [--static] [--json]`, espera, 0 si todos los motores elegidos passed,
  not_declared o not_run; 1 si falla, no autorizado para ejecutar, no disponible o cambió;
  130 si Ctrl+C cancela. No ejecutar un motor sin sus controles.
- UI: en Archivo › Plugins, botón «Diagnosticar» para nativos, con estado resumido y detalle
  de comprobaciones como texto plano; sin bloquear la ventana, con cancelación. Después de
  autorizar por primera vez, ejecutar automáticamente si declaró pruebas. Antes de autorizar,
  permitir solo revisión estática. No mostrar una falla como aprobación. No abrir otra tarjeta
  mientras una prueba corre. Controles en gris con motivo cuando correspondan. La tarjeta
  «Autorizar» indica que la prueba se ejecutará tras conceder.
- Ejemplo Rust: formato 5, tarea autoprueba, comando ["autoprueba", "{report}"]. Carga su DLL/SO
  por el mecanismo existente, comprueba versión y escala un punto [1,2,3] por 2 (espera [2,4,6]),
  devuelve reporte válido con comprobaciones. No requiere proyecto, recursos externos, red ni crates.
  El empaquetador conserva explícitamente los formatos 1–4.
- Guía, CHANGELOG, catálogo MCP/CLI regenerado y lista UX. No tocar PROJECT_LOG.md (lo hace quien integra).

**Criterios de aceptación (medibles):**
1. Paquetes 1–4 y tareas anteriores intactos; formato 4 rechaza self_tests, formato 5 acepta
   el ejemplo. Rechazar cada contrato inválido (motor/tarea, puertos, permiso, apply, límites, extra).
2. Instalar/actualizar sin conceder no inicia ningún proceso. Diagnóstico run=false no inicia
   ninguno. Sin permiso o controles de plataforma disponibles, no arranca. Al autorizar en UI,
   la prueba declarada se lanza una vez; sin declaración, no se lanza.
3. Un archivo de motor o biblioteca alterado, incluso conservando tamaño y fecha, falla por SHA-256
   antes de lanzar. Actualización cambia identidad y no hereda autorización ni diagnóstico previo.
4. Autoprueba real Rust pasa en Windows y WSL; devuelve comprobaciones de versión y punto
   [2,4,6], exit 0 y report ok. Pruebas falsas: exit no cero, report ausente, JSON inválido,
   ok incoherente, check falso, tamaño >64 KiB y symlink/hardlink rechazados.
5. Motor que excede tiempo/límite, cancelación o error de arranque: no queda aprobado; se limpia
   su carpeta, no cambia documento ni permisos; cancelación impide iniciar otro motor.
6. MCP y CLI devuelven estados y checks equivalentes; CLI respeta códigos 0/1/130,
   --engine y --static. UI no se congela y muestra resultado y fallo como texto plano;
   lista UX completa, sin prometer seguridad.
7. Pruebas afectadas y Ruff en verde; ejemplos sin crates, guía y CHANGELOG al día,
   catálogos generados, pruebas reales Windows/Linux usuario común y prueba UX.

**Casos límite:** sin motores, sin declaración, ocho pruebas, nombre desconocido,
informe vacío, checks repetidos, booleano 1, mensaje multilineal, archivo eliminado,
versión cambiada durante ejecución, cancelación antes del lanzamiento.

**Seguridad:** no ejecutar al inspeccionar/instalar ni obtener permiso desde una herramienta;
no enviar documento, no usar shell, no aceptar rutas del reporte, validar límites y salida
antes de leer, reutilizar exactamente el ejecutor con sus controles. La autoverificación
no reemplaza P-271 ni P-269. Si falta un control, denegar el lanzamiento.

## 9. Encargo completo · P-271 · Aislamiento de motores

**Rama:** `trabajo/chatgpt-P-271`, base `60ed9b84ed4c99c0be2e4bf78f7948a662ef5ecf`.
El aislamiento se aplica también a las autopruebas de la sección 8.
Este encargo sustituye la salida insegura de la fila P-271: nunca volver a Job/cgroup solo.

**Objetivo.** Un motor nativo autorizado no puede leer archivos ajenos, comunicarse por red
ni salir de los límites existentes. Si falta un control, no se ejecuta. Instalar/inspeccionar
sigue sin ejecutar código. No cambia la autorización ni el formato del paquete.

**Contrato exacto:**
- Todos los formatos de manifiesto admitidos pasan por el mismo control al lanzar;
  sin permiso adicional, configuración de excepción, ruta libre ni opción «sin aislamiento».
  `iniciar_tarea` es la única entrada de producción, incluidas tareas antiguas y futuras.
- Linux x86-64: espacios de nombres de usuario, montaje privado, PID, IPC, UTS y red,
  usando util-linux presente en el sistema, sin instalar nada. Raíz nueva, solo versión
  extraída de lectura, trabajo de lectura/escritura, bibliotecas del sistema de lectura,
  proc de PID aislado solo si el núcleo lo admite (si no, sin proc) y /dev/null.
  No montar HOME, /etc, /run, /sys ni discos.
  Bibliotecas limitadas a /lib/x86_64-linux-gnu, /usr/lib/x86_64-linux-gnu y /lib64,
  de dueño root, sin directorios de usuario. Solo usuario común (no root).
  No conservar descriptores ajenos; sin capacidades y no_new_privs; filtro seccomp
  nativo, deniega sockets, cambios de espacios de nombres, montaje y syscalls no admitidas.
  Trabajo y raíz temporal limitados; conservar cgroup v2, muerte de hijos, CPU, memoria,
  disco, tiempo y cancelación. Las rutas de argumentos de puertos se traducen a la vista
  aislada sin evaluar texto de usuario. No se permite un modo de reserva.
- Windows: AppContainer de privilegios reducidos (LPAC), SID propio, sin capacidades de red,
  sin excepciones de loopback, permisos mínimos sobre copia de versión y trabajo,
  sin handles de usuario; proceso suspendido hasta verificar token y Job Object.
  No considerar suficiente un AppContainer normal ni ACL abiertas a todas las aplicaciones.
  Si no se puede implementar y comprobar el conjunto en Windows real, dejar el lanzamiento
  deshabilitado con «No disponible: AppContainer sin verificar». El Job Object anterior
  permanece como mecanismo de límites, no como alternativa de seguridad.
- Nuevo módulo de aislamiento sin Qt, `estado_aislamiento()` devuelve
  `{"platform": ..., "available": bool, "backend": "linux-namespaces"|"appcontainer"|null,
  "reason": string|null}`. Un resultado positivo exige una comprobación real del backend
  de confianza, no solo comprobar que existe un binario. Se conserva el resultado
  en sesión para no repetir al refrescar; el lanzamiento comprueba los controles de nuevo.
  No ejecutar motores para comprobar disponibilidad. Los fallos de preparación o ejecución
  de los controles abortan; mensajes propios cortos en español.
- MCP: `get_native_isolation_status()`, sin documento, muestra el resultado; list_plugins
  y list_plugin_tasks reflejan disponibilidad y motivo, start_plugin_task rechaza con
  NATIVE_UNAVAILABLE si falta aislamiento. CLI `omnicad plugin-isolation [--json]`,
  0 disponible, 1 no disponible. No agrega forma de activar un modo inseguro.
- UI: Archivo › Plugins y tarjeta de tarea conservan la autorización e instalación.
  Correr tarea/Aceptar queda gris con motivo cuando falta aislamiento. La tarjeta Autorizar
  explica qué se expone y qué no; no promete seguridad en un backend no verificado.
- Ejemplo Rust sin crates: tarea de prueba que intenta abrir archivo ajeno sintético,
  abrir socket, escribir en su propia versión y escribir resultado en trabajo.
  Informe de resultados; las pruebas del anfitrión crean datos sintéticos, no archivos
  reales de la persona. El ejemplo no cambia formatos ni permisos de otros motores.
- Guía, CHANGELOG, catálogo MCP/CLI generado, lista UX. No tocar PROJECT_LOG.md.

**Criterios de aceptación (medibles):**
1. Formatos previos se inspeccionan/instalan igual, sin procesos; autorización no evita
   el aislamiento. Un control ausente deja cero procesos del motor y cero temporales.
2. Linux usuario común/WSL: lectura de un archivo sintético fuera de trabajo y versión
   falla, incluso con ruta absoluta, relativa y enlace; lectura de paquete y entrada funciona.
3. Linux: conexión IPv4, IPv6, loopback y socket Unix fallan; cambiar namespace/montaje
   o recuperar privilegios no funciona; los hijos heredan el mismo aislamiento.
4. Decisión de Gerardo (8/12, opción A): mientras AppContainer/LPAC no exista y se verifique en P-290,
   Windows usuario común corre con el Job Object, `available=true`, sus límites y el aviso de un renglón
   «Sin aislamiento de red ni de archivos en Windows». LPAC, sin capacidades ni excepciones de red, y las
   pruebas equivalentes de archivos/red/hijos quedan pendientes para P-290; Linux sin aislamiento sigue denegado.
   **Cerrado el 9/12 por P-290:** LPAC verificado en Windows real (token, archivos, red, hijos, Job Object); el
   aviso solo aparece si una PC no puede aislar. Evidencia: `docs/plugins/P-271_verificacion.md` › «P-290».
5. La versión no puede modificarse; el trabajo sí y solo sus resultados se importan;
   los límites previos, cancelación y limpieza siguen funcionando con el backend aislado.
6. MCP, CLI y UI informan el mismo estado y motivo; código CLI 0/1; botón gris si no disponible,
   no congelar cada refresco; captura y prueba a 150 %, lista UX.
7. Pruebas afectadas, Ruff y ejemplos Rust sin dependencias; catálogos regenerados,
   guía, CHANGELOG y evidencia real de Windows/Linux. No aceptar un backend por mocks.

**Casos límite y seguridad:** espacios de nombres deshabilitados, systemd sin delegación,
ruta no ASCII, ruta larga, paquete con enlaces, entorno con secretos, PID hijo, errores de
montaje, falta de seccomp, red local, cierre del proceso, permisos de archivos amplios.
No afirmar protección contra fallas del núcleo ni frente a un administrador malicioso;
no exponer carpetas personales como bibliotecas del sistema. Cualquier ampliación de las
rutas montadas requiere revisión de seguridad. No iniciar P-269.

## 10. Encargo completo · P-269 · Firma digital del publicador

**Rama:** `trabajo/chatgpt-P-269`, base `adb1cbd307064ad6874844fbc22a0f290ef256a3`.
No depende de P-271 (sección 9 en su rama). Solo P-269.

**Objetivo.** Distinguir integridad del paquete de procedencia: demostrar posesión de una
clave de firma, mostrar su huella y conservar continuidad de publicador en las actualizaciones.
Una clave entregada por el paquete no certifica por sí sola el nombre de una persona o empresa.

**Biblioteca:** ECDSA P-256 (secp256r1) con SHA-256 de `cryptography` (46.0.4 instalada en el entorno de ChatGPT).
SHA-256 de hashlib para huella e inventario. Se descartó Ed25519: la prueba local de esta biblioteca aceptó una clave pública identidad con firma degenerada. P-256 valida el punto con la biblioteca, sin controles criptográficos propios. Sin nuevas dependencias ni criptografía propia.
No figura como dependencia directa en requirements.txt: si no está disponible en la PC,
rechazar paquetes firmados; los anteriores se identifican explícitamente como sin firma.

**Contrato exacto:**
- Manifiesto `format: 6`, conserva los contratos 1–5 y sus tareas. En 6 se exige
  `"publisher": {"name":"Nombre declarado","public_key":"<130 hex minúscula>","signature":"<DER hex minúscula>"}`.
  Clave pública P-256 X9.62 sin compresión (65 bytes, prefijo 04), firma ECDSA DER (8–72 bytes). Nombre de 1–100 caracteres
  visibles, sin controles ni saltos. Claves extra o faltantes: rechazo.
  Formatos 1–5 rechazan publisher; formato 6 conserva self_tests opcional.
- Bytes firmados: UTF-8 de json.dumps del objeto completo, con publisher.signature omitido,
  sort_keys=True, separators=(",",":"), ensure_ascii=True, allow_nan=False.
  Sin BOM ni salto final. Incluye ID, versión, plataforma, permisos, motores, tareas,
  nombre, clave e inventario SHA-256 de todos los archivos. La firma no cubre metadatos ZIP
  irrelevantes. JSON duplicado o no finito se rechaza. Verificar con EllipticCurvePublicKey.from_encoded_point y verify con ECDSA(SHA256);
  error claro y ningún cambio de instalación si es inválida o falta en formato 6.
- Formatos 1–5 sin firma siguen instalables e inactivos; cada inspección, instalación,
  actualización, listado y autorización los identifica como «Sin firma del publicador».
  No presentar clave propia del paquete como identidad certificada.
  Firma válida: «Firma válida; identidad no certificada». Mostrar nombre declarado y
  SHA-256 completo (64 hex) de los 65 bytes de la clave pública X9.62, para comparar por canal independiente.
  La autorización local de la versión sigue siendo la única decisión de confianza;
  no existe CA, confianza global automática, red, claves privadas guardadas ni revocación remota.
- Antes de actualizar un paquete firmado, exigir la misma clave pública y firma válida
  del nuevo paquete, sin degradación a formato anterior. Cambio de clave se rechaza;
  migración de clave requiere decisión local explícita (desinstalar y reinstalar, fuera de este flujo).
  Desde paquete sin firma se admite uno firmado. La autorización nunca se hereda.
  Revalidar la firma del manifiesto instalado al conceder y comprobar la concesión;
  un registro firmado inválido/no verificable no puede correr. No sustituye aislamiento P-271.
- Resultado común `publisher`: {state: "unsigned"|"valid"|"invalid"|"unavailable",
  name: string|null, fingerprint: string|null, message: string}. valid = firma correcta,
  no identidad certificada. En inspección/instalación el error de firma rechaza la operación;
  en listado de registros dañados se muestra invalid/unavailable y no se autoriza.
- MCP: `get_native_publisher_status(plugin)` consulta registro sin ejecutar; resultados de
  check_plugin_package, install/update_native_plugin y list_plugins incluyen publisher;
  estados inválidos de paquetes se informan como INVALID_PLUGIN_PACKAGE. No se añade
  ninguna herramienta de firma, concesión ni importación de clave privada a MCP.
- CLI: `omnicad plugin-publisher <plugin> [--json]`, 0 si válida, 1 si ausente,
  inválida o biblioteca no disponible. La comprobación de paquetes sigue en check_plugin_package.
  Ejemplo de publicador: script local del ejemplo motor_nativo, recibe PEM P-256 privada
  existente por ruta y firma manifiesto en formato 6; no guarda ni muestra la clave privada.
  Sin clave el empaquetador conserva formato anterior y avisa que no está firmado.
  Pruebas crean claves efímeras en memoria; ninguna clave privada en Git.
- UI: aviso en instalación/actualización y tarjeta Autorizar, texto plano, nombre y huella
  seleccionable. Confirmación local explícita de haber leído el aviso para firma válida
  no certificada o sin firma; botón gris si firma inválida/no verificable. Conservar aviso
  de autoprueba y autorización atada a SHA exacto. Sin cambios en ruedas .whl.
- Guía, CHANGELOG, catálogos regenerados, lista UX. No tocar PROJECT_LOG.md.

**Criterios de aceptación (medibles):**
1. Formatos 1–5 intactos y aviso explícito; formato 6 válido con ECDSA, rechaza ausencia,
   claves desconocidas, firma mal formada, duplicados, NaN, nombre inválido.
2. Alterar un byte de motor o modificar ID, versión, permiso, tarea, nombre, clave o hash
   sin firmar otra vez produce rechazo antes de publicar, incluso recalculando inventario.
3. Misma clave y versión nueva válida permite actualizar y pide autorización otra vez;
   clave distinta, firma incorrecta o degradación a sin firma conserva la versión anterior.
4. Biblioteca ausente: firmado no se instala ni autoriza; antiguos muestran sin firma.
   Registro firmado alterado no se concede ni corre. Ningún paquete ejecutado al inspeccionar.
5. Huella coincide con SHA-256 de clave X9.62; MCP/CLI/instalación/listado muestran estado
   consistente, códigos CLI 0/1, no devuelven secretos ni certifican identidad falsa.
6. Tarjeta muestra aviso incluso sin firma, huella completa y confirmación; firma inválida
   deja Autorizar gris. Probar texto plano, cambio de versión mientras abierta, 150 % y lista UX.
7. Ejemplo firmado con clave efímera pasa verificación, sin dependencias nuevas;
   Ruff, tests afectados, catálogos generados y pruebas Windows/Linux usuario común.

**Casos límite:** claves de otro algoritmo, clave/firma truncada, mayúsculas,
firma de otra versión, reordenar JSON, Unicode, archivo enorme, biblioteca ausente,
actualización concurrente, registro anterior sin metadatos de firma. No iniciar P-277.

## 11. Encargo completo · P-279 · Trabajos persistentes y recuperación

**Rama:** `trabajo/chatgpt-P-279`, desde `adb1cbd307064ad6874844fbc22a0f290ef256a3`.
No depende de P-271 ni P-269. Solo P-279; las secciones 9 y 10 están en otras ramas.

**Objetivo.** Conservar resultados revisados, aun después de cerrar OmniCAD, y ofrecer
volver a correr una tarea interrumpida con las mismas entradas. No reanudar ni ejecutar
un motor automáticamente después de un cierre o caída.

**Contrato:**
- Sin nuevo formato de paquete, permiso o dependencia. Almacén privado separado del
  directorio temporal del ejecutor: `<datos>/trabajos_persistentes/<job>/`.
  ID hexadecimal de 12 caracteres, metadatos JSON con versión de registro 1, ID de plugin,
  tarea, SHA-256 de paquete, declaración de tarea, argumentos efectivos, configuración,
  estado y mensaje. Copias de las entradas reales preparadas (incluye cuerpos y parámetros)
  y de las salidas revisadas, no referencias al proyecto, rutas originales ni pickle.
- Antes de lanzar: guardar entradas y sus hashes por bloques, fsync de archivos y
  publicación atómica del registro. Si no hay espacio o no puede guardarse, no arrancar.
  Una exclusión del SO por trabajo en el almacén, no en la carpeta accesible al motor,
  permanece hasta finalizar. No confundir un trabajo de otra sesión viva con una caída.
- Al terminar correctamente: verificar las salidas por los lectores actuales, copiar
  solo puertos declarados y válidos, hashes y tamaños, publicar estado listo al final.
  Solo entonces descartar temporales. Si falla la escritura del registro o las salidas,
  preservar los archivos que aún existan y avisar, sin mostrar un resultado incompleto.
  Los fallos, cancelación y topes guardan estado y entradas, no publican salidas parciales.
- Al consultar después de reiniciar: leer metadatos acotados; verificar rutas, esquema,
  tipos, tamaños y SHA-256 de las salidas antes de volver a parsearlas. Un registro
  corriendo sin dueño pasa a interrumpido («Trabajo interrumpido: volvé a correrlo»).
  No confiar en PID ni recuperar resultados parciales. Daño de registro/archivo: estado
  no_recuperable («No se recuperó: volvé a correrlo»); no borrar datos. La limpieza
  del ejecutor no borra trabajos persistentes ni restos de un trabajo archivado.
  No purgar por antigüedad, cierre, aplicar o exportar. La caché de objetos en RAM conserva
  el tope actual; historial en disco, lectura de resultados a pedido. No agregar cuota
  con borrado automático, encadenamiento o cola; advertir que el historial ocupa disco.
- Repetir explícitamente crea otro ID; conserva el anterior y usa las copias originales,
  mismos argumentos, configuración, declaración y SHA exacto de paquete, con autorización
  vigente y controles normales. Si faltan entradas o cambió plugin/configuración, rechazar
  repetición exacta y ofrecer abrir la tarea con selección nueva. No aplicar resultados
  automáticamente; aplicar exige versión y permisos vigentes; exportar no exige plugin
  instalado. No recuperar documentos ni duplicar pasos del timeline.
- MCP: get_plugin_task(job=None) lista también archivados, añade recovered y can_retry;
  get_plugin_task_result/read_plugin_task_output funcionan con un job recuperado;
  nuevo retry_plugin_task(job) crea otro trabajo sin modificar documento. Cancelar
  otro proceso no está disponible; jamás enviar señales a un PID tomado de disco.
- CLI: `omnicad plugin-jobs [--json]`, `omnicad plugin-retry <job> [--json]` (espera,
  Ctrl+C cancela), más consulta/exportación/lectura por el call existente. Sin borrado.
- UI: en la tarjeta de tarea, selector de trabajos guardados del plugin en Más opciones;
  mostrar estado y salidas recuperadas con los controles existentes; botón «Volver a correr»
  usa copias verificadas, y si no se puede, permite selección nueva. Cargar fuera del hilo
  de ventana. No mostrar avance ficticio de otra sesión ni aplicar dos veces sin acción.
- Ejemplo: usar tarea estadisticas del ejemplo Rust (CSV → JSON/CSV), cerrar/reabrir y
  exportar ambas salidas con el mismo job, y repetir con las entradas guardadas.
  No cambiar binarios ni inventar formato. Guía, CHANGELOG, catálogos y lista UX.

**Criterios de aceptación (medibles):**
1. Después de ejecutar estadisticas, reiniciar proceso y recuperar mismo ID,
   dos salidas y contenido exacto; exportar con plugin desinstalado.
2. Simular caída antes del lanzamiento, durante motor y antes de publicar resultado:
   sin salidas parciales, estado explícito, entradas preservadas, sin arranque automático.
3. Dos procesos: mientras el dueño tiene el cerrojo, no marcar interrumpido ni borrar;
   tras liberar, recuperación de estado. No cancelar un proceso ajeno.
4. Repetir con CSV, STEP/STL y parámetros capturados conserva bytes/argumentos/config;
   nuevo ID, anterior intacto. Rechazar SHA/config distintos, revocación y datos dañados.
5. Discos llenos, JSON truncado, enlace, ruta inválida, archivo alterado, salida opcional
   ausente: sin falso listo, sin sobrescribir ni eliminar datos; tope de memoria vigente.
6. MCP, CLI y UI muestran estados consistentes; exportar y aplicar explícitamente,
   permiso/version comprobados, Ctrl+Z en un paso; aviso corto y repetición visible.
7. Tests afectados y Ruff, Windows/WSL reales con caída de proceso, ejemplo Rust,
   catálogos regenerados, lista UX y prueba a 150 %. Sin dependencias nuevas.

**Casos límite:** sin salida, tarea antigua, varios puertos, sesión CLI separada, rutas
no ASCII, cierre antes de fsync, dos consultas simultáneas, más de diez trabajos listos.
El archivo del historial no es copia de seguridad frente a pérdida física del disco.

## 12. Encargo completo · P-283 · Visualización científica

**Rama:** `trabajo/chatgpt-P-283`, desde `adb1cbd307064ad6874844fbc22a0f290ef256a3`
(P-275 ya integrado). Independiente de P-279. Solo P-283.

**Objetivo.** Ver valores científicos de un resultado VTK/VTU o CSV sin salir de OmniCAD:
un mapa de color escalar y un gráfico de pares numéricos. No convertir datos en geometría
del diseño ni aplicar resultados automáticamente.

**Contrato exacto:**
- Sin cambiar formatos, permisos ni lectores. Reusar `Datos` y `Rejilla` validados de P-274/P-275,
  numpy ya presente, y SVG generado por la biblioteca estándar. Sin matplotlib, vtk ni crates.
- Nuevo `sdk_visualizacion_nativa.py` sin Qt. `visualizar(resultado, *, field=None,
  projection="iso", x_column=None, y_column=None, limit=2000)`. Limit entero 1–5000.
  Resultado VTK/VTU: campo escalar (una componente) de puntos o celdas, por nombre exacto.
  Por defecto primero escalar no vacío en el orden declarado. Puntos se dibujan en su posición;
  celdas se dibujan en el promedio aritmético de sus vértices, sin interpolación ni fingir
  superficie continua. Proyección ortográfica iso/xy/xz/yz, misma escala espacial en los ejes.
  Muestra determinista acotada de índices; total y mostrado explícitos. Rango del campo completo,
  no solo de muestra; constante en color medio. Paleta secuencial de cinco anclas RGB y
  gradiente lineal, leyenda mínimo/máximo. Coordenadas escaladas de modo robusto para finitos enormes.
- CSV: X fila (desde 1, x_column=None) o columna numérica por índice desde 0; Y columna por
  índice (por defecto 0). Encabezados repetidos distinguibles por índice. Gráfico de dispersión
  (no unir puntos ni inventar interpolación). Omitir pares no numéricos, vacíos o no finitos;
  informar total, valid, omitted y shown. Sin pares válidos: error corto. Muestra determinista
  acotada de pares válidos mediante reservorio con semilla fija; rango X/Y de todos los válidos,
  no de la muestra. Mantener valores originales y coordenadas normalizadas; no mutar datos.
- Modelo JSON: kind field/csv, total, shown, sampled, samples. Field: field, association,
  projection, range [min,max], samples [[index,u,v,value,[r,g,b]],…], u/v centrados con escala
  común. CSV: x_column, y_column, x_label, y_label, x_range, y_range, valid, omitted,
  samples [[row,x,y,u,v],…], u/v en [0,1]. Los índices de rejilla son desde 0; filas CSV
  desde 1. Datos no escalares, formatos distintos, selecciones inválidas: rechazo.
- SVG autónomo de modelo acotado (sin scripts, recursos externos, HTML ni texto interpretado):
  puntos, ejes/leyenda y etiquetas numéricas. Escapar y acotar textos de datos. En UI usar colores
  de tema para fondo/texto/borde; la paleta de datos no cambia con el tema. Mantener original
  exportable; SVG es vista, no geometría ni datos completos.
- MCP: `visualize_plugin_data(job=None, output=None, path=None, field=None, projection="iso",
  x_column=None, y_column=None, limit=2000, svg_path=None)`. Exactamente una fuente: job y
  puerto de resultado listo de la sesión, o ruta explícita a CSV/VTK/VTU validado. Devuelve
  modelo JSON; svg_path opcional genera .svg sin sobrescribir archivos existentes, añade exported.
  No modifica documento ni permisos. CLI `omnicad plugin-plot <archivo> [--field nombre]
  [--projection iso|xy|xz|yz] [--x-column N] [--y-column N] [--limit N] [--svg ruta.svg] [--json]`.
  Lee archivo exportado: no depende del historial P-279. 0 éxito, 1 dato inválido.
- UI: Más opciones de la tarjeta de tarea conserva tabla de campos y previa CSV; añade panel
  gráfico con selector de campo/proyección o X/Y, botón Ver gráfico y leyenda. Renderizar
  el SVG propio con QtSvg, sin navegar ni ejecutar HTML. Trabajo pesado en hilo aparte solo
  a pedido, sin releer archivos ni recorrer datos cada repintado. Campos vectoriales y rejillas
  vacías sin opción escalar quedan en gris con motivo; CSV sin pares válidos avisa y permite
  elegir otras columnas. Los datos siguen sin botón Aplicar. G-code no es parte de este ítem.
- Ejemplo: motor_nativo campo_altura (mapa altura por puntos y area por celdas en VTK/VTU)
  y estadisticas (CSV normalizada). Guía, CHANGELOG, catálogos, lista UX.

**Criterios de aceptación (medibles):**
1. VTK/VTU del mismo triángulo producen el mismo mapa escalar de tres puntos, rango
   y colores; celda con valor conocido en su centro; proyecciones preservan escala.
2. Constantes, un punto, rejilla vacía, campo vectorial, índices inválidos, valores extremos:
   sin NaN/infinito ni falsa interpolación; leyenda coincide con rango completo.
3. CSV 1000 filas, valores conocidos, x por fila/columna, Y seleccionable, duplicados,
   celdas no numéricas y no finitas; total/valid/omitted y rangos exactos.
4. Datos grandes: máximo 5000 muestras y SVG acotado, determinismo, rango completo,
   sin copiar arrays completos adicionales ni cargar todas las filas; medir latencia/memoria.
5. MCP/CLI con mismo archivo o resultado producen modelo equivalente; SVG válido sin HTML,
   sin sobrescribir destino, errores claros, no modifica documento, exportación original intacta.
6. UI: cambiar campo, proyección y columnas, gráfico visible con leyenda, controles grises
   si no disponibles, no bloquear durante cálculo ni recalcular al repintar; prueba 150 % y UX.
7. Tests afectados, Ruff, ejemplo Rust real Windows/WSL, catálogos regenerados, guía y
   CHANGELOG al día. No agregar dependencias ni modificar P-279.

**Casos límite:** filas sin números, encabezado solo, nombres Unicode/HTML, rango constante,
puntos coincidentes, muestras recortadas, celdas grandes, archivos con tamaño máximo.

## 15. Encargo completo · P-270 · Caché de resultados por hash

**Rama:** `trabajo/chatgpt-P-270` desde `bb86c284bc87b89c19793a2ac6825bf8d61e490a` (P-279 integrado).
Depende de P-273 y P-279; no depende de P-280/P-281.

**Objetivo.** Reusar resultados persistentes validados de una tarea determinista sin
lanzar otra vez el motor. No confundir caché con repetir un trabajo explícitamente.

**Archivos:** sdk_cache_nativa (nuevo), sdk_historial_nativo, sdk_tareas_nativas,
sdk_ejecutor_nativo, API, CLI, tarjeta, tests, guía, CHANGELOG y Registro.
**Reusar:** preparación de entradas y argumentos efectivos, concesión por SHA,
historial P-279 y sus hashes, lectores y topes actuales. Sin Qt en SDK ni dependencias.

**Contrato:**
- Opt-in por ejecución (el usuario confirma que la tarea es determinista y sin
  efectos externos): `use_cache: bool = false`, CLI `--use-cache`, casilla
  «Reusar resultado idéntico» en Más opciones. Sin manifiesto o permiso nuevo.
  No usar caché para tareas sin salidas declaradas, autopruebas ni repetición
  explícita. Por defecto se conserva la ejecución actual.
- Clave SHA-256 de JSON canónico versionado: ID del plugin y tarea, SHA del paquete,
  declaración, argumentos efectivos (incluidos defaults), configuración efectiva,
  inventario de entradas preparado (nombre, tamaño y hash de bytes; ausencia de
  opcionales), plataforma/arquitectura y versión del SDK/app. No usar rutas,
  nombres de cuerpos, mtime ni objetos vivos. No prometer aciertos si un exportador
  genera bytes diferentes. No compartir entre usuarios. GPU u otro recurso no
  incluido en la clave deberá invalidarla al integrar P-284.
- Solo candidatos previamente opt-in, listos y persistentes con alguna salida
  publicada. Buscar en el historial privado, sin índice mutable ni purga automática.
  Comprobar clave recalculada, contrato, tamaños y SHA, copiar a la nueva carpeta
  privada, validar con lectores actuales y comprobar los hashes de las copias.
  Ausencia, corrupción o incompatibilidad: omitir candidato y correr normalmente.
  Nunca entregar salida parcial o tocar origen; cancelar antes de arrancar.
- Acierto tiene ID nuevo, propias entradas/salidas persistentes y mismo camino
  de revisión, lectura, exportación y aplicación explícita. Registrar `cache_key`
  y opcional `cache_source` en registro P-279 compatible con los anteriores;
  estado devuelve `cache_hit` y `cache_source` solo al acertar. El resultado
  no se aplica solo. En pantalla/CLI, un renglón «Resultado reutilizado de caché».
- Revalidar instalación, autorización, integridad del paquete y argumentos antes
  de consultar; conservar cancelación y límites de lectura. Repetir siempre
  ejecuta el motor. No eliminar historial, ni modificar tareas existentes.
  No deduplicar ejecuciones concurrentes; la cola corresponde a P-281.

**Criterios de aceptación:**
1. Misma tarea, bytes, argumentos efectivos y configuración: segundo opt-in crea
   ID nuevo y resultado idéntico sin lanzar motor; recuperable tras reiniciar.
2. Cambiar un byte, argumento, configuración, paquete, tarea, nombre de puerto
   o ausencia opcional cambia clave. Sin opt-in o sin salidas, motor normal.
3. Revocación, archivo alterado, enlaces, tamaño/hash incorrectos, cancelación:
   sin reutilización indebida; error o ejecución normal según corresponda.
4. Salidas múltiples, optional ausente, copia independiente y repetición real;
   no modificar documento hasta aplicar y Ctrl+Z.
5. API/CLI/UI coherentes, tests y Ruff, catálogos y lista UX Windows/WSL.

**Casos límite:** historial viejo sin clave, caché dañada, dos sesiones, JSON
Unicode y orden distinto de claves, argumentos por defecto, disco lleno.
La caché depende de determinismo declarado por quien la pide; no aísla al motor
ni detecta dependencias externas o aleatoriedad.

## 14. Encargo completo · P-280 · Encadenamiento de tareas

**Rama:** `trabajo/chatgpt-P-280` desde `bb86c284bc87b89c19793a2ac6825bf8d61e490a` (P-279 integrado).
Solo P-280; depende de P-273 y P-279. No toma cola, paralelismo ni caché de P-281/P-270.

**Objetivo.** Usar una salida validada de una tarea terminada como entrada de otra, incluso
de otro plugin y tras reiniciar OmniCAD, sin exportar/importar a mano ni pasar por el documento.
Una cadena se arma por trabajos explícitos: A, luego B que recibe A, luego C que recibe B.
No iniciar dependientes automáticamente en esta etapa.

**Base que ya existe, no se duplica:** puertos y formatos de P-273–P-275, historial y copias
verificadas por SHA-256 de P-279, `sdk_historial_nativo`, `sdk_tareas_nativas.iniciar`,
`sdk_puertos_nativos.preparar_archivos`, lectores estrictos y ejecutor con autorización
por identidad, límites y cancelación. Sin Qt en SDK, sin dependencias.

**Contrato:**
- Sin cambiar el formato del manifiesto ni agregar permisos. En `start_plugin_task.inputs`,
  un puerto admite además `{"job":"abcdef012345","output":"informe"}`, objeto exacto
  (ID hexadecimal minúsculo de 12 caracteres, puerto declarado). Se admite con puertos de
  geometría o datos de archivo y el mismo formato de entrada y salida; no con `source: parameters`
  que siempre captura parámetros actuales. Un enlace aporta un único archivo, no una lista
  de cuerpos; no convierte formatos, no mezcla fuentes en un puerto. Distintos puertos
  pueden usar diferentes trabajos o repetir la misma salida. Formato 1 usa entrada/salida.
- Solo trabajos persistentes en estado listo, salidas realmente publicadas; sin depender
  de que el plugin productor siga instalado, igual que exportar. Un trabajo activo,
  interrumpido, fallido, archivo ausente/dañado o puerto opcional no producido no se puede enlazar.
  Se consulta por ID, nunca por una ruta dada por el llamador ni por rutas del manifiesto.
- Antes de arrancar el consumidor, dentro de su preparación normal, recuperar metadatos,
  exigir mismo formato, comprobar tipo de archivo, enlaces y tamaño con las reglas P-279;
  copiar por bloques a su ruta de entrada y comparar tamaño y SHA-256 de la copia con el
  inventario publicado. Validar el contenido copiado con los lectores actuales (datos por
  la preparación normal; geometría por leer_resultado). No pasar al motor la ruta del historial
  ni modificar el origen. Cancelar durante copia impide lanzar. Fallo de cualquier puerto
  elimina la carpeta temporal por el ejecutor, sin resultados parciales ni cambio de documento.
- El consumidor guarda sus propias copias de las entradas por P-279. Guardar también
  el mapa opcional `links` puerto → {job, output} en el registro, validado estrictamente,
  como procedencia informativa; los registros anteriores siguen válidos. Mostrarlo en
  get_plugin_task cuando exista. Repetir usa las copias propias, no vuelve a depender
  de los trabajos origen; conserva procedencia y exigencias de SHA/config/autorización de P-279.
- MCP: se amplía start_plugin_task, sin herramienta nueva; get_plugin_task y
  get_plugin_task_result permiten descubrir ID/puerto/formatos; no se concede permiso por MCP.
  CLI: `omnicad plugin-task motor analizar --input tabla=@job:abcdef012345:informe`.
  Se conservan @archivo, @parametros, --bodies y múltiples --input.
- UI: en Más opciones, un selector de salida guardada por puerto elegible, filtrado
  por formato, con nombre de tarea, puerto y job, incluido otro plugin. Por defecto
  usa la entrada normal. Al elegir una salida se desactiva el control manual de ese
  puerto; volver a entrada normal lo habilita. Leer solo metadatos fuera del hilo Qt,
  verificar y copiar al correr. Sin nuevas ventanas ni cambios de estilo. Un aviso
  de un renglón si el origen ya no es utilizable. Lista UX a verificar.
- Guía, CHANGELOG, catálogos generados por verificador, Registro de avance. No cerrar
  seguimiento hasta verificar.

**Criterios de aceptación (medibles):**
1. A produce JSON/CSV, B consume exactamente los mismos bytes y devuelve un valor
   comprobable; C encadena la salida de B. Dos puertos de B reciben A y otro trabajo.
   Conservar bytes y SHA, sin tocar documento ni origen; repetir B usa copias propias.
2. STEP/STL y demás formatos admitidos enlazan por coincidencia exacta, también entre
   formato 1 y 2+; jamás conversión implícita. Entradas manuales y enlaces se combinan
   en distintos puertos. Un enlace a parámetros o formato distinto se rechaza.
3. Reiniciar y encadenar desde un trabajo guardado; productor desinstalado sigue
   utilizable. Sin autorización del consumidor no se copia ni lanza. Rechazar ID,
   claves extra, puerto desconocido/opcional ausente, activo, fallido, ruta manipulada,
   enlaces y archivos alterados, incluso de igual tamaño. Cancelación no inicia motor.
4. MCP, CLI y ventana usan exactamente el mismo camino; selección visible y reversible,
   mismos avisos; al aplicar se conserva la acción explícita y Ctrl+Z de P-279.
5. Tests SDK anteriores, nuevos tests de contrato/copia/ejecución, Ruff, catálogos,
   Windows/WSL y lista UX; informar verificaciones no realizadas.

**Casos límite:** mismo origen en dos puertos, trabajos anteriores sin procedencia,
nombres de puerto inválidos, archivo cambiado durante copia, fuente no lista,
salida opcional ausente, cancelación durante copia, repetición tras dañar el origen,
trabajo histórico de otra sesión. No hay ciclos: solo se referencia un trabajo ya
terminado; no hay grafo de tareas pendiente ni reanudación automática.

**Seguridad:** los IDs no son rutas; no usar shell, no pasar archivos históricos vivos
a motores ni permisos del productor al consumidor. Reusar los controles existentes,
validar el archivo copiado antes de ejecutar y conservar los topes y concesiones.

## 16. Encargo completo · P-281 · Cola y tope global

**Rama:** `trabajo/chatgpt-P-281` desde `3e7623c73964a87ca0e5c3aa81249e48da64f961` (trabajo/chatgpt-P-280).
Depende de P-280; no integra P-270 en esta rama.

**Objetivo.** Encolar trabajos sin bloquear ventana o MCP, ejecutar varios en paralelo
dentro del tope global o uno en exclusiva, sin perder entradas ni permisos.

**Archivos:** sdk_cola_nativa (nuevo), sdk_cerrojos_nativos (extrae el cerrojo
existente), sdk_almacen_nativo, ejecutor, historial, tareas, diagnóstico, MCP, CLI,
ventana, pruebas, guía, CHANGELOG y Registro. No cambiar manifiesto ni dependencias.

**Contrato:**
- Tope de dos motores activos y 32 trabajos en espera por almacén local del usuario,
  compartido por ventana, MCP, CLI, autopruebas y sesiones simultáneas de la misma
  instalación de datos. FIFO por orden de admisión tras preparar entradas; no por
  hora del reloj. Cada trabajo tiene ID propio. El modo exclusivo (`sequential: true`,
  CLI `--sequential`, casilla «Correr en exclusiva») espera a que no quede otro motor
  y bloquea nuevos motores hasta terminar; por defecto paralelo. No adelantarse a
  un exclusivo que espera. No sumar límites de CPU/memoria en esta etapa.
- Cola privada junto al historial, cerrojo global breve y un cerrojo de dueño por
  ticket, sin PID ni archivos de control del motor. Orden asignado bajo exclusión,
  tickets activos/en espera, recuperación de tickets huérfanos por el SO.
  Si no se puede garantizar el control, no lanzar. No sostener el cerrojo de
  instalación mientras se espera el turno. Liberar el cupo después de terminar
  el ejecutor y sus hijos, aun si falla. Diagnóstico comparte cupos.
- Preparar y archivar las entradas/argumentos/configuración antes de devolver ID;
  estado `en_cola`, progreso nulo, mensaje corto. Revalidar SHA, permiso,
  integridad del paquete y configuración antes de lanzar; verificar las copias
  preparadas contra el historial. El tiempo de motor empieza al arrancar,
  no mientras espera. Cancelación en cola libera turno, no inicia proceso y
  preserva historial; durante ejecución se usa la cancelación normal.
- Caída: cerrojo liberado por SO, registro sin dueño pasa a interrumpido
  (P-279); no reanudar automáticamente ni cancelar proceso de otra sesión.
  Repetición explícita crea nuevo trabajo, con copias originales.
- MCP: start_plugin_task acepta sequential, get_plugin_task informa en_cola,
  cancelar y repetir funcionan como hasta ahora. CLI espera en ambos estados,
  Ctrl+C cancela; plugin-jobs muestra la cola. UI: Más opciones, estado «En cola»,
  sin avance inventado, Cancelar disponible; reutilizar controles de historial.
- P-280 sigue enlazando solo salidas listas; no programar un grafo de
  dependencias pendientes ni aplicar resultados automáticamente. Catálogos
  y lista UX para verificador.

**Criterios de aceptación:**
1. Con tres motores, solo dos simultáneos; tercero en cola y arranca al terminar
   uno. Dos sesiones comparten cupos; exclusivo espera a ambos y corre solo.
2. Cancelar antes de turno no ejecuta; liberar tras éxito, fallo o cancelación.
   Más de 32 en espera: rechazo explícito, no crecimiento sin límite.
3. Revocar, actualizar o cambiar configuración mientras espera: no arrancar;
   conservar entradas y estado explícito. Cambiar archivo original no cambia
   la copia ya guardada. Caída no reanuda; recuperación sin matar PID ajeno.
4. MCP/CLI/ventana/diagnóstico consistentes; progreso nulo en cola, aplicación
   y exportación igual que antes. Tests de concurrencia, recuperación, UX,
   Windows/WSL y Ruff; informar lo no probado.

**Casos límite:** cola de otra sesión, cancelación al conceder turno, fallo al
adquirir cerrojo, sesión cerrada mientras espera, exclusivo intercalado, cola
llena, motor que falla al iniciar, enlaces de P-280 y repetición de P-279.
## 13. Encargo completo · P-284

**Rama:** `trabajo/chatgpt-P-284` desde `6c2a38131b1bd0ec8bc334f68788a9a8cfc79e4a`.
Solo P-284; depende de P-276. No integrar ni tocar los otros ítems.

**Objetivo.** Permitir que un motor declare aceleración GPU opcional y conserve una vía CPU. OmniCAD elige el dispositivo antes de lanzar, informa la elección y nunca exige GPU para instalar ni ejecutar una tarea.

**Base que ya existe, no se duplica:** el manifiesto estricto, permisos y concesión por identidad; la firma P-269, los puertos y marcadores de P-273, el ejecutor con límites y la autoprueba P-276. Sin Qt en el SDK ni paquetes nuevos.

**Contrato:**
- Manifiesto `format: 7`, firmado con el mismo contrato de 6. Formatos 1–6 intactos; rechazan el permiso y la clave nuevos. La firma cubre ambos. `gpu` es un permiso explícito, mostrado antes de autorizar.
- Una tarea opcionalmente declara `"gpu": "cuda"` y usa el token completo `"{device}"` en su comando. Es reservado solo en tareas GPU, no puede coincidir con un argumento ni un puerto, y no lo elige el llamador. Sin declaración, comando anterior intacto. El motor debe implementar ambas vías (`cuda` y `cpu`) y mantener iguales puertos y significado de resultados. No se introducen dependencias en OmniCAD.
- Primera vía de detección: NVIDIA CUDA, mediante la herramienta del controlador `nvidia-smi` en rutas conocidas del sistema, sin shell ni búsqueda en el paquete/PATH; consulta acotada a 2 s. Solo una GPU con modo de cálculo utilizable cuenta como candidata. No certifica disponibilidad del runtime particular del motor. Sin herramienta, sin GPU, modo prohibido o error de detección: `cpu`, aviso exacto «Sin GPU CUDA: usando CPU.» No reintentar una tarea que ya arrancó, ni ocultar errores de cálculo. Otros backends quedan fuera de P-284.
- La elección se hace solo al iniciar una tarea autorizada y vinculada a su identidad, antes de preparar los archivos; se reutiliza el ejecutor de siempre, sin ampliar permisos o límites. No ejecutar nada al inspeccionar/instalar. Autoprueba declarada puede usar el mismo marcador, sin un ejecutor nuevo.
- `list_plugin_tasks` y `list_plugins` muestran `gpu` en tareas que lo declaran; `start_plugin_task`, `get_plugin_task`, `get_plugin_task_result` y `diagnose_native_plugin` informan `device` y `device_message` cuando corresponde. CLI `plugin-task` muestra el aviso en un renglón en stderr y mantiene JSON estructurado. La UI reutiliza la línea de estado, no abre otra tarjeta; Autorizar explica el permiso GPU. No se añade un parámetro para forzar GPU ni se inicia una prueba extra.

**Archivos:** `sdk_gpu_nativa.py` (detección y elección), `sdk_paquetes_nativos.py`, `sdk_firmas_nativas.py`, `sdk_ejecutor_nativo.py`, `sdk_tareas_nativas.py`, `sdk_gestor_nativo.py`, `sdk_diagnostico_nativo.py`, `api/herramientas_plugins.py`, `cli/cmd_plugin.py`, `ui/dialogo_plugins.py`, `ui/dialogo_tarea_nativa.py`, tests SDK y documentación. Guía de plugins, CHANGELOG y catálogos regenerados; Registro de avance en PROJECT_LOG, sin cerrar el ítem hasta la verificación.

**Criterios de aceptación (medibles):**
1. Formatos anteriores siguen funcionando sin detectar GPU; formato 7 válido firmado acepta la declaración; GPU en formato antiguo, permiso ausente, backend desconocido, marcador ausente o colisión se rechazan.
2. Con detección positiva se sustituye el marcador por `cuda`; con detección negativa, por `cpu`, una sola vez, sin cambiar los demás argumentos. Ausencia, modo prohibido, fallo y timeout vuelven a CPU con el aviso exacto de un renglón.
3. No se detecta ni lanza sin concesión; cancelación/cambio de identidad durante detección no lanza el motor. Los controles del ejecutor y los límites siguen vigentes; no se relanza un cálculo fallido.
4. MCP, CLI, diagnóstico y ventana informan el dispositivo elegido y el aviso, sin afirmar que se midió aceleración. La tarjeta Autorizar muestra el permiso. Los tests simulan detección positiva y negativa; una prueba real en Windows/Linux con GPU y motor CUDA verifica ambas vías y equivalencia de resultados.
5. Ruff, tests afectados, catálogos y lista UX según sección 4; declarar expresamente lo que no se pudo verificar.

**Casos límite:** sin herramienta, salida vacía o inválida, GPU prohibida, múltiples GPU, timeout, manifiesto firmado alterado, argumento o puerto `device`, tarea sin GPU, cancelación durante detección, error del motor GPU después de arrancar.

**Seguridad:** no ejecutar binarios del paquete para detectar GPU, no tomar comandos ni rutas del manifiesto para la detección, no alterar autorización ni saltar aislamiento. El permiso declara el recurso, no es aislamiento de acceso a GPU. El motor debe gestionar su runtime CUDA; no se promete soporte para AMD/Intel ni aceleración real sin medirla.

## 17. Encargo completo · P-282 · Optimización paramétrica sobre argumentos de una tarea

**Rama:** `trabajo/chatgpt-P-282` desde `82b978b88b60b90c5f4b9875b847ae059af1b1c2` (P-281).
Depende de P-281 y P-270 (incorporar su caché desde 76988961, sin otra clave ni almacén).
Solo P-282; no P-285.

**Objetivo.** Encontrar el mejor conjunto de argumentos de una tarea de motor según una
medida numérica de salida, conservando todas las corridas hechas. Primera versión:
búsqueda exhaustiva en una grilla finita, no optimización continua ni heurísticas.

**Archivos:** sdk_optimizacion_nativa, sdk_barrido_nativo (núcleo sin Qt), integración
de sdk_cache_nativa de P-270 en historial/tareas/ejecutor, API, CLI, tarjeta de tarea,
diálogo de optimización, tests, guía, CHANGELOG, Registro. Sin dependencias nuevas.

**Reutilizar:** P-279 como fuente de entradas capturadas y trabajos recuperables,
P-280 para procedencia, P-281 para turno y cancelación, P-270 para reuso opt-in.
No usar el barrido del documento para cambiar sus parámetros ni copiar el ejecutor.

**Contrato:**
- Elegir un trabajo base guardado con entradas completas, paquete, tarea, argumentos
  efectivos y configuración vigentes y autorizados. Puede haber fallado si sus
  entradas están completas. Así se barre exactamente la misma geometría/datos,
  sin leer el documento vivo ni volver a abrir archivos originales.
- Grilla `grid: {argumento: [valores]}` (1 a 8 argumentos, listas no vacías);
  producto cartesiano en orden de claves y de valores de cada lista. Validación
  tipada de cada valor y argumento con el ejecutor, sin duplicados efectivos.
  Los argumentos no barridos conservan los valores efectivos del trabajo base.
  Máximo 50 corridas (por defecto 20; el producto que excede el tope se rechaza,
  no se trunca). Tiempo total 1–3600 s (por defecto 300), medido con reloj
  monotónico, incluida espera de cola, copias, caché y revisión. Al agotarse
  cancelar el trabajo actual y no iniciar otro; las operaciones de E/S y
  validación en curso pueden demorar la confirmación del corte.
- Objetivo: puerto JSON declarado y clave de primer nivel, numérica finita
  (no bool), dirección min o max. Una fila por intento con args, job, estado,
  valor o mensaje de error. Una corrida fallida o métrica inválida no aporta
  candidato; continúa mientras haya presupuesto y autorización. Empate:
  primera fila válida. Sin candidato: mejor nulo. Sin promesa de óptimo fuera
  de la grilla. Se conserva cada salida y se puede consultar/exportar/aplicar
  por el ID de trabajo normal; nunca aplicar automáticamente.
- Cada optimización tiene ID y registro privado separado del historial de
  motores, escritura atómica antes de lanzar y después de cada cambio de fila;
  estado corriendo/listo/cancelado/tiempo/fallido/interrumpido. Un cerrojo de
  dueño por registro; después de una caída no reanudar automáticamente y
  preservar las filas hechas. Un trabajo en vuelo puede consultarse por su ID.
  Solo cancelar en esta sesión. No purgar ni crear un almacén de salidas nuevo.
- Una corrida a la vez por optimización; otras optimizaciones/tareas comparten
  los dos cupos de P-281. Validar SHA/config/permiso en cada corrida. Copiar
  entradas del trabajo base por bloques verificando tamaños y hashes.
  `use_cache: false` por defecto; true solo si determinista sin efectos externos.
  Reusar la clave y copia de P-270; la búsqueda de caché ocurre tras la
  revalidación del turno, no se cambia el contrato del callback preparado de P-281.
- Cancelación cooperativa desde la preparación y mientras espera/corre el
  motor: señalar al ejecutor, esperar corte sin borrar resultados anteriores.
  No reusar trabajos fallidos, ni deducir valores de texto o salidas parciales.

**API (en inglés):**
- `start_plugin_optimization(job, grid, output, metric, direction="min",
  max_runs=20, max_seconds=300, use_cache=false)` devuelve ID y estado;
  `get_plugin_optimization(optimization=None)` consulta/lista;
  `cancel_plugin_optimization(optimization)` solicita corte.
- Campos `optimization, base_job, state, rows, best, total, message`;
  filas `args, job, state, value, message`; `best` es fila válida o null.
  Los resultados se leen con las herramientas de trabajos existentes.

**CLI:** `omnicad plugin-optimize JOB --grid '{"pasos":[1,2,3]}' --output informe
--metric error --direction min --max-runs 20 --max-seconds 300 [--use-cache]`
espera y muestra el informe, Ctrl+C solicita corte; `omnicad plugin-optimization [ID]`
consulta resultados guardados, también después de reiniciar.

**UI:** en Más opciones › Trabajos guardados, «Optimizar…» sobre un trabajo
con entradas repetibles. Diálogo con grilla de valores JSON, objetivo, dirección
y topes; hasta cinco campos visibles, demás opciones plegadas. Mostrar avance
por corridas terminadas, tabla de valores/IDs y mejor candidato, cancelación
sin destruir informe. Sin editar documento ni bloquear hilo Qt. Ver/reutilizar
cada resultado por ID en historial; informes guardados consultables por ID
desde CLI/MCP.

**Ejemplo:** un motor que devuelve `{"error": (pasos-3)**2}`: trabajo base
autorizado, grilla pasos=[1,2,3,4,5], min error. Mejor pasos=3, valor=0;
cinco IDs y resultados recuperables. Repetir con caché opt-in y los mismos bytes
y configuración debe reutilizar las corridas compatibles.

**Tests:** núcleo de grilla/objetivo/topes/empate, cancelación/tiempo y fallos
con motor simulado; integración de historial real, cola y caché, API/CLI/UI.

**Criterios de aceptación (7):**
1. Cinco corridas del ejemplo, mejor pasos=3, error=0, documento sin cambios;
   maximizar y empate producen resultados comprobables.
2. Dos argumentos generan producto exacto; inválidos, duplicados, bool fuera de
   tipo, objetivo no JSON, tope de corridas y tiempo fuera de rango se rechazan.
3. Las entradas de todas las corridas son copias exactas de la base, aun si cambia
   archivo original; cambio de paquete/config/permiso impide lanzar más.
4. Caché P-270 opt-in reutiliza solo coincidencias válidas; desactivada corre
   motor; ningún caso evade cola P-281 o validación de salidas.
5. Cancelar en espera, durante motor o por tiempo deja filas terminadas,
   ningún motor nuevo y todos los trabajos anteriores disponibles.
6. Fallo de métrica/ejecución no falsea el óptimo; reiniciar preserva filas
   y marca interrumpido sin volver a lanzar; MCP/CLI/UI muestran mismos datos.
7. Tests afectados, Ruff, catálogos, Windows/WSL, ejemplo y lista UX a 150 %;
   informar salidas reales y pendientes. Sin dependencias nuevas.

**Casos límite:** grilla de una corrida, JSON sin clave, NaN, bool, empate,
cola llena, base dañada, cierre antes de guardar fila, disco lleno, caché corrupta.
No estimar convergencia ni mezclar resultados de distintas versiones.

## 18. Encargo completo · P-277 · Entornos Python externos autosuficientes

**Rama:** `trabajo/chatgpt-P-277` desde `25b45f4431837ac88076932bd06d574448007e2b` (base/P-271).
Depende de P-276 y P-271, incluido el arreglo de Windows. No requiere P-278.
Sección 18 (la 12 la usa P-283).

**Objetivo.** Una tarea Python corre con su propio CPython y biblioteca estándar
dentro de un único .omplugin; nunca importa su código en OmniCAD ni usa el Python
instalado en la PC. Instalar, autorizar, correr y diagnosticar usa el flujo existente.

**Reutilizar:** inventario SHA-256, extracción regular sin enlaces, permisos
`motores`, topes, argumentos/puertos, Job Object de Windows y aislamiento Linux,
autopruebas P-276. Sin pip, descarga, venv del sistema, shell ni dependencias nuevas.

**Archivos:** sdk_python_nativo (nuevo), sdk_paquetes_nativos, ejecutor, gestor,
diagnóstico, API, CLI, tarjeta de autorización, guía, ejemplo empaquetable,
tests, CHANGELOG y Registro.

**Contrato del manifiesto:**
- En esta base el último formato es 5; P-269 y P-284 ya reservan 6 y 7 en sus
  ramas. Se usa **format: 8** para evitar colisión semántica al integrar.
  Aquí se aceptan 1–5 y 8 (6/7 requieren sus respectivas integraciones).
  `engines` conserva motor → ruta ejecutable, también para Python.
  Formato 8 exige `python_engines` (mapa no vacío, hasta 8 motores):
  `"python_engines": {"calculo": {"version":"3.13.5",
    "runtime":"engines/python", "script":"engines/app/calculo.py"}}`.
  Las claves deben corresponder a motores declarados y cada ruta estar dentro
  de engines/, validada por _ruta_valida e inventariada. Permiso motores existente.
  Versión CPython exacta mayor 3, menor >= 8; sin ejecutar al inspeccionar.
- Windows: runtime/python.exe, pythonXY.dll, pythonXY.zip y pythonXY._pth
  (exactamente entradas relativas pythonXY.zip y punto, sin import site).
  Linux: runtime/bin/python3, runtime/lib/python3.X/os.py y encodings/__init__.py;
  CPython relocatable x86-64 (sin symlinks), dependencias propias resueltas por
  RPATH relativo o ABI permitida de P-271. El script .py debe estar fuera del
  runtime, dentro de engines/. Módulos del autor junto al script; no instalar
  paquetes al correr. Licencia Python y aviso incluidos en inventario.
  Se mantienen los topes ZIP actuales. P-278 tratará runtimes grandes y rutas
  de bibliotecas arbitrarias.
- Inspección verifica estructura e inventario (no afirma que funcione).
  El intérprete es la ruta de engines y conserva validación ELF Linux; en Windows
  comprobar encabezado PE x64 para intérpretes Python. ._pth validado antes de
  instalar, no al ejecutar código. Prohibir pyvenv.cfg en runtime/ y sus padres
  relevantes para no recurrir a una instalación externa.
- Lanzamiento: ruta absoluta del intérprete incluido, flags fijos -I -S -B,
  bootstrap fijo del SDK con versión y runtime esperados, script y argumentos
  tipados/puertos después. Comprueba CPython, versión, prefijo y sys.path
  confinados al runtime antes de agregar la carpeta del script; no importa
  site, ni usa PYTHONPATH, ni escribe bytecode. El script recibe sys.argv como
  si se hubiera invocado directamente. No se admite elegir flags o intérprete
  desde argumentos de la tarea. Se conserva argv de motores anteriores.
- Linux: script/runtime se traducen a /paquete/ antes de envolver; rutas de
  trabajo con traducción P-271; sin desactivar controles ni ampliar montajes.
  Windows: AppContainer LPAC dentro del Job Object (P-290);
  no prometer sandbox Windows. No ejecución en inspección/instalación ni
  diagnóstico estático. Autoprueba declarada obligatoria por motor Python:
  P-276 comprueba ejecución real tras autorización, con los límites existentes.

**API y CLI:** `check_plugin_package`, `list_plugins`, `list_plugin_tasks`,
`diagnose_native_plugin` exponen metadatos python (versión, runtime, script)
cuando corresponda. `start_plugin_task` sigue igual, sin argumentos para elegir
Python. CLI `omnicad plugin-task ...` corre las mismas tareas y
`omnicad plugin-python PLUGIN [--json]` consulta `get_plugin_python_runtimes`
(estático, sin ejecución); diagnóstico existente verifica funcionamiento.

**UI:** autorización muestra «Python incluido X.Y.Z · fuera de OmniCAD» junto
a la tarea; tarjeta de ejecución informa el intérprete y conserva el aviso P-271.
Sin campos nuevos de instalación, sin selector de Python ni de rutas. Licencias
y autoprueba existentes; errores de una línea, sin bloquear Qt.

**Ejemplo:** empaquetador de ejemplo offline recibe carpeta CPython ya preparada
por el autor y licencia PSF, agrega script y módulo propio que calculan el
cuadrado de un argumento y una autoprueba JSON; genera .omplugin con SHA por
archivo. No descarga ni incorpora binarios al repositorio.

**Criterios de aceptación (7):**
1. Formatos 1–5 siguen aceptados; argv de motor anterior idéntico; formato 8
   rechaza claves desconocidas, runtime/script externos, inventario incompleto.
2. En Windows y Linux, paquete de ejemplo ejecuta cuadrado(7)=49 con su CPython
   exacto y módulo propio, sin Python del sistema, ni pip ni red de instalación.
3. Inspección, instalación, diagnóstico estático no ejecutan nada. Autoprueba
   autorizada comprueba versión e importación del módulo; versión errónea falla.
4. No se ejecuta sin concesión, con paquete alterado, o sin controles exigidos
   en Linux; Windows corre en el AppContainer de P-290. Tiempo/cancelación/limpieza
   idénticos a motor nativo.
5. Rechazar rutas inseguras, _pth externo/import site, pyvenv.cfg, intérprete
   de arquitectura incorrecta, script ausente, sin licencia o autoprueba.
6. MCP/CLI/UI muestran Python incluido, y salida JSON de ejemplo se lee por
   los puertos normales. No se cambia el documento ni sys.path de OmniCAD.
7. Suite SDK, Ruff, catálogos, ejemplo real Windows/WSL y UX al 150 %;
   informe de pruebas efectivamente ejecutadas y pendientes.

**Casos límite:** ruta con espacios, argumentos que empiezan por guion, varios
motores con runtime común, script/módulo con Unicode en contenido, runtime
incompleto, biblioteca dinámica no disponible, falta de permisos. No se
garantiza compatibilidad de cualquier distribución Python: el autor prepara
y verifica el runtime para la plataforma. La inspección no sustituye autoprueba.

## 13. Encargo completo · P-278 · Dependencias científicas y bibliotecas nativas incorporadas

**Rama:** `trabajo/chatgpt-P-278` desde `805172ccd4ffc008fe5dae3780f5f473f7f92297` (P-277).
Formato 9; 6, 7 y 8 corresponden a P-269, P-284 y P-277. No iniciar otros ítems.

**Objetivo.** Distribuir paquetes científicos offline de Python o motores nativos
con bibliotecas propias, sin agregar dependencias al proceso de OmniCAD, ni
buscar instalaciones de la persona. Reusar P-277, P-276 y P-271.

**Archivos:** sdk_dependencias_nativas, sdk_zip_nativo (lectura acotada), lector
de paquetes, almacén/gestor, ejecutor y lanzador Linux, bootstrap Python,
diagnóstico, API/CLI/UI, guía, ejemplo y tests.

**Contrato:**
- `format: 9` conserva campos de 8 (Python opcional, mismo contrato si se
  declara) y agrega `dependencies`: mapa no vacío de motores declarados
  (hasta 8) a objetos de claves exactas:
  `{"libraries":["engines/libs"],"python_paths":["engines/site"],
  "components":["NumPy"]}`. Listas de rutas de hasta 16 cada una, únicas
  incluso sin distinguir mayúsculas; al menos una ruta. Las rutas se validan
  con _ruta_valida, son relativas a engines/ o libraries/, son directorios
  no vacíos inferidos del inventario y no admiten separadores de listas
  de entorno (:, ;) ni expansión ($). libraries contiene directamente al
  menos una DLL o .so (también .so.N) de la plataforma; verificar PE/ELF x64.
  python_paths solo en motor Python, no acepta archivos ni procesa .pth/site.
  components (1–50) referencia licencias por component exacto, sin duplicados.
  Autoprueba P-276 obligatoria por motor con dependencias; permiso motores.
- Formatos viejos: sin dependencies, mismos topes y argv. Formato 9: 8 GiB
  ZIP, 16 GiB descomprimidos, 32768 miembros, manifiesto 8 MiB, directorio
  central 32 MiB, registro local 32 MiB. Mantener expansión 100, SHA-256 y
  lectura por bloques. ZIP64 de un disco con EOCD/locator/registro fijo
  comprobados antes de ZipFile; sin comentario global ni extensiones de
  directorio, sin ZIP64 de directorio en formatos anteriores. Límites
  explícitos de tests nunca se amplían. Copia y extracción verificadas,
  espacio libre suficiente antes de copiar y extraer; no borrar versión
  anterior si falla la preparación. No levantar el límite de cada tarea.
- Linux: construir LD_LIBRARY_PATH solo en el entorno final del motor,
  después de chroot, seccomp y pérdida de privilegios. Solo /paquete/rutas
  declaradas; nunca LD_* en unshare/systemd-run/lanzador de confianza,
  sin montajes nuevos ni controles relajados.
- Windows: PATH del proceso hijo = directorio del ejecutable seguido de las
  rutas declaradas; sin PATH heredado. Para CPython >=3.8, bootstrap usa
  os.add_dll_directory y conserva los handles durante el script; las DLL
  necesarias antes de arrancar Python deben estar junto al ejecutable.
  Continúa el AppContainer de P-290 dentro del Job Object. No cambiar PATH, DLL search path o
  sys.path de OmniCAD. No prometer exclusividad de búsqueda de DLL del SO
  ni orden entre directorios de AddDllDirectory; evitar nombres duplicados.
- Python: después de comprobar P-277, añadir python_paths absolutos del
  paquete a sys.path; sin site, pip, .pth ni PYTHONPATH, y sin interpolar
  código del manifiesto. Las rutas Linux se traducen dentro del paquete.
  Los motores antiguos no reciben flags, variables ni argumentos nuevos.
- Metadatos de dependencias son declaración, no prueba de importación.
  Diagnóstico estático no importa ni ejecuta; autoprueba autorizada comprueba
  bibliotecas y cálculo del autor. Dependencia ausente o ABI incorrecta
  falla con el mensaje/salida acotada existente.

**API/CLI:** `get_plugin_dependencies(plugin)` devuelve dependencies, platform,
granted y executed=false. `check_plugin_package`, `list_plugins`,
`list_plugin_tasks`, `diagnose_native_plugin` incluyen dependencias cuando
existan. `omnicad plugin-dependencies PLUGIN [--json]`; ejecución sin flags
nuevos con plugin-task. No se permite alterar rutas desde MCP o CLI.

**UI:** tarjeta Autorizar y Correr tarea muestran componentes declarados y
rutas mediante tooltip; licencias en Más opciones, sin selector de rutas
ni nuevas entradas. Conservar mensaje de aislamiento Windows.

**Ejemplo:** paquete científico offline que usa CPython preparado por el
autor y un directorio de dependencias con NumPy (incluidas sus bibliotecas
y licencias); autoprueba suma de cuadrados [1,2,3] = 14, tarea JSON. No
descargar, incluir binarios en Git ni instalar paquetes en OmniCAD.

**Tests y criterios medibles (7):**
1. Formatos 1–5 y 8 conservan límites/argv; formato 9 admite nativo y Python;
   rechazar dependencies en anteriores y claves desconocidas.
2. Paquete grande con directorio ZIP64 válido se inspecciona por bloques;
   rechazar ZIP64 truncado/multidisco, límites de bytes/miembros/directorio,
   expansión excesiva, rutas/enlaces e inventario corrupto. Probar límites
   con tamaños reducidos y ZIP64 forzado, no crear 16 GiB en tests.
3. Dos motores obtienen rutas distintas, sin heredar PATH/LD_LIBRARY_PATH;
   el lanzador de confianza Linux jamás recibe LD_LIBRARY_PATH del paquete.
   Rutas externas, separadores, duplicados, directorio inexistente y
   binario de arquitectura incorrecta se rechazan.
4. Python importa módulo de python_paths solo en hijo, no ejecuta .pth;
   autoprueba de biblioteca y cálculo 14; ejemplo real NumPy en ambas
   plataformas. Windows registra DLL dirs, Linux conserva P-271.
5. Inspección, instalación y diagnóstico estático no ejecutan; sin concesión
   o con archivo alterado no arranca. Falta de espacio no sustituye
   instalación anterior; siguen límites de tarea/cancelación.
6. MCP/CLI/UI muestran dependencias, componentes y licencias, y permiten
   obtener JSON por puertos existentes; no cambian documento ni entorno
   de OmniCAD.
7. Suite SDK afectada, Ruff, catálogos, Windows/WSL y UX a 150 %;
   reportar resultados reales, pruebas omitidas y limitaciones.

**Casos límite:** runtime con espacios, biblioteca .so versionada, DLL junto
al ejecutable, ruta $ORIGIN, directorios vacíos, motor sin dependencias,
ZIP64 de un disco, falta de espacio, componentes duplicados, carga tardía
de biblioteca. No afirmar que se resuelve toda dependencia transitiva:
el autor prepara un conjunto compatible con el ABI y valida su autoprueba.
