# La CLI `omnicad`

Todo el catálogo de herramientas desde la terminal. Sirve para agentes que no hablan MCP, para scripts y para probar a mano.
Es la misma API que usa el servidor MCP: lo que hace una herramienta acá lo hace igual en el MCP.

## Cómo se corre

| Forma | Comando |
|---|---|
| Comando instalado | `clon/.venv/Scripts/omnicad.exe` en Windows, `clon/.venv/bin/omnicad` en Linux y macOS (en estos ejemplos, `omnicad`) |
| Sin depender del PATH | `clon/.venv/Scripts/python.exe -m omnicad.cli` (Linux y macOS: `clon/.venv/bin/python -m omnicad.cli`) |

- `omnicad --version` y `omnicad --help` arrancan al instante: la API (que tarda unos 2 s) se carga solo cuando hace falta.
- Todo el texto de la ayuda y de los errores está en español.
- Los ejemplos de abajo se corrieron de verdad (rutas absolutas y alguna línea larga recortadas con `…`). La excepción está marcada: `dev`.

## Formato de salida

| Modo | Qué sale | Dónde |
|---|---|---|
| Corto (por defecto) | `OK <herramienta>` y el resultado resumido (se recorta a 1500 caracteres), `aviso: …` y `guardado: …` | stdout |
| Corto, con error | `ERROR [KIND] mensaje` y una línea `pista:` por cada pista | stderr |
| `--json` | EXACTAMENTE el dict de `api.llamar`, en una línea | stdout, también si hay error |

Los dos dicts posibles con `--json`:

```
{"ok": true, "result": {...}, "avisos": [...]}
{"ok": false, "error_kind": "INVALID_ARGUMENTS", "mensaje": "...", "pistas": ["..."]}
```

- Una herramienta que falla trae `error_kind` fijo y en inglés: decidí con él, no con el texto del mensaje.
- Un error de uso (herramienta que no existe, archivo inexistente, JSON mal escrito) sale como `error: …` en stderr, o con `--json` como `{"ok": false, "error_kind": "CLI_USAGE", ...}`.
- Las imágenes **nunca** salen en base64: se escriben a un PNG y el resultado trae `{"path", "format", "width", "height", "size_bytes"}`.

## Códigos de salida

| Código | Significa |
|---|---|
| 0 | salió bien |
| 1 | la herramienta devolvió un error del diseño (`ok: false`), o un paso de `dev check` falló |
| 2 | error de uso: argumentos, herramienta o archivo inexistente |

(Ctrl+C sale con 130.)

## Reglas de guardado

- `--doc archivo.omnicad` abre ese proyecto. Tiene que existir: para crearlo, `omnicad new`.
- Si la herramienta **modifica** y sale bien, el archivo se guarda de vuelta (de forma atómica) salvo con `--no-save`.
- Si la herramienta falla, el archivo no cambia.
- Sin `--doc`, la herramienta corre sobre un documento vacío y no se guarda nada.
- Cada `omnicad …` es un proceso nuevo: no hay sesión entre un comando y otro. El estado vive en el archivo. Para muchos pasos seguidos, usá `batch` (un solo proceso, mucho más rápido).

## Subcomandos

| Comando | Para qué |
|---|---|
| [`tools`](#tools) | listar las herramientas del catálogo |
| [`describe`](#describe) | ver una herramienta con todos sus parámetros |
| [`call`](#call) | llamar cualquier herramienta |
| [`new`](#new) | crear un proyecto vacío |
| [`info`](#info) | resumen de un proyecto |
| [`export`](#export) | exportar a STL, STEP, OBJ… |
| [`render`](#render) | sacar un PNG de una vista |
| [`run`](#run) | correr un script de Python sobre el proyecto |
| [`batch`](#batch) | correr muchos pasos en un solo proceso |
| [`registro`](#registro) | ver el registro local de uso o seguirlo en vivo (`--seguir`) |
| [`assistant_ask`](#assistant_ask) | pedirle algo al Asistente IA, sin ventana (gasta en la API) |
| [`dev`](#dev) | verificar el programa (para quien lo desarrolla) |
| [`plugin-diagnose`](#plugin-diagnose) | comprobar archivos y ejecutar autopruebas de un plugin nativo autorizado |
| [`plugin-isolation`](#plugin-isolation) | comprobar si se pueden ejecutar motores nativos aislados |
| [`plugin-task`](#plugin-task) | correr una tarea de un plugin nativo y esperar el resultado |
| [`plugin-optimize`](#plugin-optimize) | probar una grilla de argumentos sobre un trabajo base y quedarse con el mejor |
| [`plugin-optimization`](#plugin-optimization) | consultar optimizaciones guardadas |
| [`plugin-python`](#plugin-python) | ver el Python incluido en un plugin nativo, sin ejecutarlo |
| [`plugin-dependencies`](#plugin-dependencies) | ver las bibliotecas científicas incluidas en un plugin nativo, sin ejecutarlo |
| [`plugin-check`](#plugin-check) | revisar un paquete de plugin sin ejecutarlo |
| [`plugin-test`](#plugin-test) | probar un plugin con casos de un archivo JSON (entrada, resultado, volumen, caja) |

### tools

Lista nombre, grupo, si modifica (`M`) y la primera frase.

```
$ omnicad tools --group parametros
get_parameters    parametros  -  Lista los parámetros de usuario: expresión, valor calculado, unidad (mm o deg…
create_parameter  parametros  M  Crea un parámetro de usuario.
set_parameter     parametros  M  Cambia la expresión de un parámetro existente y recalcula el modelo.
delete_parameter  parametros  M  Borra un parámetro que no use ningún paso ni otro parámetro.

4 herramienta(s). M = modifica el documento. Detalle: omnicad describe <herramienta>
```

- `--group G` (`-g`): solo un grupo (`documento`, `parametros`, `boceto`, `vectores`, `solido`, `malla`, `ensamble`, `material`, `inspeccion`, `animacion`, `dibujo`, `render`, `avanzado`, `grafo`, `asistente`, `dev`).
- `--json`: lista de `{nombre, grupo, modifica, descripcion}`.
- `--markdown`: el catálogo entero como Markdown. Así se genera [herramientas.md](herramientas.md). Se combina con `--output ruta.md` (`-o`), que escribe en UTF-8 con saltos `\n`. No se combina con `--group` ni `--json`.

### describe

La descripción completa de una herramienta y sus parámetros (tipo, obligatorio u opcional con su valor por defecto).

```
$ omnicad describe set_parameter
set_parameter  [parametros]  modifica el documento
Cambia la expresión de un parámetro existente y recalcula el modelo. Si algún paso queda con error,
el cambio se descarta.

parámetros:
  name  (string; obligatorio)
      nombre exacto del parámetro.
  expression  (number|string; obligatorio)
      valor nuevo: número (en la unidad del parámetro) o expresión, p. ej. "80 mm" o "ancho * 2".

Uso: omnicad call set_parameter --doc archivo.omnicad name=… expression=…
```

`--json` devuelve la entrada completa del catálogo, con el esquema JSON de los argumentos.

### call

Llama a una herramienta del catálogo. Es el comando principal.

Los argumentos se pasan de tres maneras, que se pueden mezclar (si se repiten, gana `clave=valor`):

- `clave=valor`: el valor se lee como JSON si se puede (números, listas, `true`, `false`); si no, es texto. Si el esquema pide texto, siempre es texto (`name=123` es el texto `"123"`).
- `--args '{"clave": valor}'`: un objeto JSON.
- `--args-file f.json`: el objeto JSON desde un archivo (`-` lee de la entrada estándar).

Otras opciones: `--doc archivo.omnicad`, `--no-save`, `--image-out ruta.png` (dónde escribir la imagen del resultado; si no, un temporal) y `--json`.

```
$ omnicad call create_parameter --doc pieza.omnicad name=ancho expression="60 mm"
OK create_parameter
{"name":"ancho","expression":"60 mm","value":60.0,"unit":"mm","kind":"length","comment":"","used_by":[]}
guardado: …\pieza.omnicad

$ omnicad call create_box --doc pieza.omnicad --args '{"length": "ancho", "width": 30, "height": 10}'
OK create_box
{"feature":{"id":"op1","name":"Caja1","type":"primitiva"},"bodies_created":[{"id":"op1.c1","name":"Cuerpo1","volume":18000.0}],"bodies_modified":[],"bodies_removed":[]}
guardado: …\pieza.omnicad
```

Un argumento que falta o está mal (salida 1):

```
$ omnicad call create_box --doc pieza.omnicad width=-5
ERROR [INVALID_ARGUMENTS] Faltan argumentos obligatorios de create_box: length, height.
  pista: Firma: create_box(length: number|string, width: number|string, height: number|string, x: number|string = 0, ...)
  pista: Revisá nombres y tipos de los argumentos contra el esquema de la herramienta.

$ omnicad call create_box --doc pieza.omnicad length=10 width=-5 height=10 --json
{"ok":false,"error_kind":"INVALID_ARGUMENTS","mensaje":"width tiene que ser positivo (recibió -5.0).","pistas":["Revisá nombres y tipos de los argumentos contra el esquema de la herramienta."]}
```

Una herramienta que no existe (salida 2), con sugerencia:

```
$ omnicad call create_boxx --doc pieza.omnicad
error: No existe la herramienta 'create_boxx'.
  pista: ¿Quisiste decir: create_box, create_hole, create_torus?
```

### new

Crea un proyecto `.omnicad` vacío (`new_document` + `save_document`).

```
$ omnicad new pieza.omnicad
OK new
{"path":"…\\pieza.omnicad","name":"pieza"}
```

- El documento se llama como el archivo (como en Fusion: guardar con otro nombre lo renombra).
- `--overwrite`: reemplazar el archivo si ya existe. Sin esto, si existe falla.

### info

Resumen del proyecto (`get_scene_info`): cuerpos con su volumen y su caja, y parámetros. No modifica el archivo.

```
$ omnicad info pieza.omnicad
OK get_scene_info
Soporte  (pieza.omnicad)
1 cuerpo(s), 0 boceto(s), 1 paso(s), 1 parámetro(s)
  cuerpo op1.c1 «Cuerpo1» solid  vol=18000.0 mm³  caja=60.0 x 30.0 x 10.0 mm
  param ancho = 60 mm  (60.0 mm)
```

`omnicad info pieza.omnicad --json` trae todo: ids, áreas, cajas con `min`, `max` y `size`, bocetos, pasos y parámetros con `used_by`.

### export

Exporta cuerpos (`export`); el formato sale de la extensión: `.stl`, `.obj`, `.3mf`, `.ply`, `.step`, `.stp`, `.iges`, `.igs`, `.brep`, `.glb`, `.gltf`.

```
$ omnicad export pieza.omnicad pieza.stl
OK export
{"path":"…\\pieza.stl","format":"stl","bodies":["op1.c1"],"size_bytes":684,"triangles":12}
```

- `--bodies CUERPO …` (`-b`): ids o nombres; por defecto, todos.
- `--overwrite`: reemplazar la salida si ya existe.

### render

Renderiza con la escena del espacio Render y escribe un PNG (`render_image`, por procesador, sin abrir la ventana). Siempre un archivo: nunca base64.

```
$ omnicad render pieza.omnicad vista.png --view front --size 400x300
OK render_image
{"image":{"path":"…\\vista.png","format":"png","width":400,"height":300,"size_bytes":11548},"width":400,"height":300,"seconds":1.52,"path":null}
```

- `--view V` (`-v`): `iso`, `front`, `back`, `top`, `bottom`, `left` o `right`; sin `--view`, la cámara de Render guardada o `iso`. Con el nombre de una vista guardada dibuja como `get_viewport_image`.
- `--size ANCHOxALTO` (`-s`): por defecto `800x600`.
- La salida tiene que terminar en `.png`. Para una dirección propia de cámara, usá `omnicad call get_viewport_image direction="[1,1.5,1]" --image-out vista.png`.
- Después de renderizar, **mirá la imagen**: es la forma de comprobar que el modelo es lo que se pidió.

### run

Corre un script de Python con `api`, `sesion`, `doc` y `llamar(nombre, args)` ya definidos (herramienta `execute_code`). Todo el script es un solo paso de deshacer; si lanza una excepción, el documento queda igual. `print` va a stdout y `result = …` devuelve un valor. `run` corre sin tiempo máximo (Ctrl+C lo corta).

`llamar` devuelve el dict completo (`{"ok": ..., "result": ...}`).

```
$ cat cambio.py
r = llamar("get_physical_properties")
print("volumen total =", r["result"]["total"]["volume"], "mm3")
result = {"cuerpos": len(doc.estado_final.cuerpos)}

$ omnicad run cambio.py --doc pieza.omnicad
OK execute_code
volumen total = 19570.7963 mm3
result = {"cuerpos":2}
aviso: Sin densidad (pasá density o asignale un material): Cuerpo1, Cuerpo2.
```

- Sin `--save` el archivo no se toca. `--save` lo guarda si el script salió bien (exige `--doc`).
- Sin `--doc`, el script corre sobre un documento vacío.
- Para un script que arma una pieza entera y la guarda, mirá [`soporte_l.py`](../../ejemplos/agentes/soporte_l.py).

### batch

Muchos pasos en un solo proceso (rápido: la API se carga una sola vez). Cada línea del archivo es `{"tool": "nombre", "args": {...}}`.

```
$ omnicad batch pasos.jsonl --doc pieza.omnicad
paso 1 (línea 1) OK create_cylinder
paso 2 (línea 2) OK get_physical_properties
guardado: …\pieza.omnicad
2 ok, 0 con error, de 2 paso(s).
```

- Al final se guarda el `--doc` UNA vez (si algún paso modificó).
- Si un paso falla, el batch **se detiene y no guarda nada** (salida 1). Con `--continue-on-error` sigue con los siguientes. Con `--no-save` no guarda.
- Una herramienta que no existe o una línea que no es JSON es un error de uso (salida 2) y no se ejecuta nada.
- Con `--json`, la salida es la lista de resultados de los pasos ejecutados.
- Entre pasos deja una copia de autoguardado junto al `--doc` (como la ventana): si el proceso se corta, se recupera con `list_recoverable_documents` y `recover_document`. Al guardar o al detenerse por un error se borra.
- Sin `--doc` corre sobre un documento vacío y no guarda. Ejemplo completo: [`soporte_l.jsonl`](../../ejemplos/agentes/soporte_l.jsonl).

Un paso que falla:

```
$ omnicad batch malo.jsonl --doc pieza.omnicad
paso 1 (línea 1) ERROR [AMBIGUOUS_REFERENCE] fillet: Hay 2 cuerpos (Cuerpo1, Cuerpo2): con un selector hay que decir cuál (argumento body), o usar ids de find_faces / find_edges.
  pista: Hay más de uno con ese nombre: usá el id.
Se detuvo en el paso 1 de 1: NO se guardó nada.
0 ok, 1 con error, de 1 paso(s).
```

### registro

Lee el registro local de uso (apagado de fábrica; ver [registro_uso.md](../registro_uso.md)). Sin `--seguir` muestra el resumen de la última sesión: comandos, operaciones lentas, errores y hallazgos del detector. Con `--json` sale `{"ok": true, "session": "...", ...resumen}`.

```
$ omnicad registro --seguir --json
{"t": 0.123, "ts": "2026-10-26T18:03:21.123Z", "tipo": "op_ejecutada", "datos": {...}, "seq": 42}
```

- `--seguir`: imprime los eventos nuevos línea a línea; no termina hasta Ctrl+C (código 130). Con `--since N` primero reproduce los eventos con `seq > N`. Sin `--since` empieza en el final (solo lo nuevo).
- Con `--json`, cada línea es **un evento** (no el sobre `{"ok": ...}`) para que se pueda seguir con `tail` o parsear en vivo. Los encabezados y los cambios de sesión van por stderr.
- `--sesion ID`: sigue una sesión concreta en vez de la última. Si no se indica, al reiniciarse la app pasa solo a la sesión nueva.
- El lector es incremental: no vuelve a leer todo el archivo en cada vuelta y entiende las líneas a medio escribir.
- Estas herramientas también funcionan en vivo por el puente (`get_usage_log`, `get_usage_summary`, `build_usage_report`, `mark_usage_event`): leen los JSONL de la app abierta.

### assistant_ask

Un pedido al Asistente IA sin abrir la ventana: la herramienta `assistant_ask` del grupo `asistente`
([herramientas.md](herramientas.md#grupo-asistente)). **Gasta en la API elegida.** Usa el proveedor y el modelo de
Preferencias › Asistente IA (`omnicad call get_assistant_config` los muestra; `set_assistant_config` los cambia). La
clave sale de la variable de entorno del proveedor; OmniCAD nunca la guarda.

```
$ omnicad assistant_ask --help
uso: omnicad assistant_ask [--json] [-h]
                           [--mode {explicar,mostrar,guiar,hacer}]
                           [--doc archivo.omnicad] [--no-save]
                           prompt
…
```

Sin la clave definida (corrida real del 2026-10-25, sin gasto):

```
$ omnicad assistant_ask "hacé una caja de 40 mm"
ERROR [PROVIDER_ERROR] Falta la clave de API de Anthropic: definí la variable ANTHROPIC_API_KEY.
  pista: Revisá el proveedor y el modelo con get_assistant_config; la clave va en la variable de entorno que dice key_env_var (nunca en OmniCAD).
```

- Con `--doc` trabaja sobre ese proyecto y lo guarda si salió bien (salvo `--no-save`). Todo el pedido es UN paso de
  deshacer.
- `--mode`: `explicar` y `mostrar` no cambian el documento; en `guiar` y `hacer` los cambios se aprueban solos (no hay
  tarjeta de plan) y la respuesta lo dice en un aviso.
- El tope de gasto por pedido (`max_usd`) corta el pedido y deja el documento como estaba (`BUDGET_EXCEEDED`).
- Los proveedores de suscripción (Claude Code, Codex, OpenCode) necesitan la ventana abierta: acá dan `PROVIDER_ERROR`.

### dev

Verificación del programa, para quien lo desarrolla. Son las herramientas `run_checks`, `app_screenshot` y `run_bench` del grupo `dev` ([herramientas.md](herramientas.md#grupo-dev)): la misma fuente que usa el MCP con `--dev`.

> `dev check --json` se corrió el 2026-10-09 (ruff limpio, 1138 passed, humo TODO OK, salida 0). El formato de texto y el de `dev screenshot` salen de leer `clon/omnicad/cli/cmd_dev.py` y `clon/omnicad/api/herramientas_dev.py`.

**`omnicad dev check`**: corre ruff (`--select F,B023,B905`), pytest y la prueba de humo, cada uno en su subproceso con tiempo máximo (ruff 120 s, pytest 900 s, humo 600 s).

```
$ omnicad dev check
ruff    OK    <última línea de ruff>
pytest  OK    <resumen de pytest>
humo    OK    <línea «Resultado: …» de la prueba de humo>
OK: <segundos> s
```

- Un paso que falla muestra `FALLA` y debajo, las primeras líneas `FAILED …` de pytest o las `FALLA …` de la prueba de humo.
- `--no-smoke`: no corre la prueba de humo (no abre la ventana; más rápido).
- `--json`: `{"ok": true, "result": {"ok", "seconds", "ruff": {"ok", "summary"}, "pytest": {"ok", "summary", "failed"}, "smoke": {"ok", "summary", "failures"} o null}, "avisos": []}`.
- Salida: 0 si todo pasa, 1 si algún paso falla.
- No se puede anidar: si ya lo lanzó otro `run_checks`, devuelve el error `NESTED_CHECKS` (existe porque una cadena de pytest anidados llenó la memoria de la PC el 2026-10-09).
- Tarda minutos y usa bastante memoria: no lo corras en paralelo con otra suite.

**`omnicad dev screenshot salida.png`**: abre la ventana REAL de OmniCAD en otro proceso, la captura entera y la cierra. No toca tus preferencias ni tus proyectos recientes.

```
$ omnicad dev screenshot ventana.png --example --size 1600x900
OK captura …\ventana.png  1600x900  <bytes> bytes
```

- `--example`: abre el modelo de ejemplo. `--project ruta.omnicad`: abre ese proyecto (no se combinan).
- `--size ANCHOxALTO`: por defecto `1600x900`.
- `--theme NOMBRE`: tema de la interfaz: `oscuro_moderno` (el de fábrica), `claro_moderno`, `azul_profesional`, `minimalista`, `clasico` o `usuario:<archivo>` (un `.json` de la carpeta de temas). Un nombre que no existe falla con `INVALID_ARGUMENTS`.
- Necesita una pantalla con OpenGL: sin eso falla con `OPERATION_FAILED`.
- Salida: 0 si salió, 1 si falló la captura, 2 si el uso es inválido (la salida no es `.png`, el tamaño está mal, el proyecto no existe).

**`omnicad dev bench`**: mide el rendimiento con la ventana REAL en otro proceso (`python -m omnicad.ui.bench`): arranque, memoria, recálculo de un modelo grande (placa con 8×8 agujeros, 73 pasos) y cuadros por segundo al girar la vista. Repite la medición y da la mediana de cada número. Corrida real del 2026-10-09 (22 s):

```
$ omnicad dev bench
Mediana de 3 corrida(s):
  arranque         1.891 s  (importar: 0.896 s)
  memoria          479.5 MB al arrancar · 517.3 MB con el modelo · pico 531.7 MB
  modelo grande    73 pasos, 19196 triángulos
  recálculo        todo 0.945 s · último paso 0.029 s · cambiar un parámetro 1.056 s
  vista 3D         3.86 ms por cuadro (259.2 cuadros/s posibles) · 60.3 cuadros/s en pantalla
```

Desde el recálculo parcial (2026-10-09), la línea «recálculo» suma el tiempo de cambiar un parámetro que lee solo el último paso, p. ej. `(uno que usa solo el último paso: 0.051 s)`.

Desde el paso 4 de rendimiento (mallas en la placa de video, 2026-10-09), la vista 3D da `1.72 ms por cuadro` en esta misma PC, y hay una línea más, «de lejos»: el modelo a 1/12 de su tamaño en pantalla, con y sin menos detalle a la distancia, p. ej. `7480 triángulos, 1.34 ms por cuadro (sin menos detalle a la distancia: 17326 triángulos, 1.31 ms)`.

Desde el paso 5 de rendimiento (arranque rápido, 2026-10-09), el arranque da `1.92 s (importar: 0.93 s)` y la memoria `493 MB al arrancar` en esta misma PC (antes del paso, con la apertura de `.f3d` sumada: 2.34 s y 531 MB).

- `--repeticiones N` (1 a 10, defecto 3), `--lado N` (agujeros por lado, 1 a 20, defecto 8), `--cuadros N` (10 a 1000, defecto 120).
- «cuadros/s posibles» es el tiempo de dibujo puro (`paintGL` + `glFinish`); «en pantalla» queda limitado por la sincronía vertical del monitor.
- `--json` devuelve todos los números (también `ms_p95` y `mostrar_modelo_s`). Necesita pantalla con OpenGL.

### miniaturas

Hace que el Explorador de Windows muestre la vista del modelo en los `.omnicad` (como Fusion con los `.f3d`). Instala
el lector de miniaturas (DLL en Rust de `clon/rust/miniatura/`, se compila con `cargo build --release`) en
`%LOCALAPPDATA%/OmniCAD/miniaturas` y lo registra solo para el usuario (HKCU, sin administrador).

```
$ omnicad miniaturas instalar
Instalado: C:\Users\yo\AppData\Local\OmniCAD\miniaturas\omnicad_miniatura.dll
```

- `instalar | quitar | estado`; `--dll RUTA` instala otra DLL; `--json` devuelve `{installed, dll, dll_exists}`.
- La miniatura sale de `miniatura.png` dentro del proyecto: la escriben la ventana (captura del visor, también al
  autoguardar) y la API o la CLI al guardar (render de 256 px; un documento sin cuerpos queda sin miniatura).
- Comprobarla sin el Explorador: `powershell -File scripts/miniatura_windows.ps1 pieza.omnicad salida.png`.
- No tiene herramienta en el MCP: configura Windows, no el documento (como `setup`).

### plugin-publisher

Muestra el estado de firma y la huella del publicador declarado de un plugin nativo instalado, sin ejecutar nada.
Una firma válida demuestra posesión de la clave, no certifica el nombre de una persona o empresa: compará la
huella (SHA-256 de la clave X9.62) por un canal independiente.

```
$ omnicad plugin-publisher motor_nativo --json
```

`--json` devuelve el resultado de `get_native_publisher_status` (`state`, `name`, `fingerprint`, `message`).
Estados: `valid`, `unsigned` (formatos anteriores), `invalid` y `unavailable` (falta `cryptography`).
Salida: 0 si la firma es válida, 1 si falta, es inválida o la biblioteca no está disponible, 2 por error de uso.

### plugin-diagnose

```
$ omnicad plugin-diagnose motor_nativo --engine motor --json
$ omnicad plugin-diagnose motor_nativo --static
```

Comprueba el inventario de archivos y, si el plugin está autorizado, corre sus autopruebas declaradas.
No necesita documento ni cambia permisos. `--engine` elige un motor; `--static` revisa solo archivos
y también sirve antes de autorizar. `--json` devuelve el informe de `diagnose_native_plugin`.
Salida: 0 si la comprobación es correcta (incluye motores sin autoprueba), 1 si falla o hay una prueba
que no se pudo ejecutar, 2 por error de uso y 130 si se cancela con Ctrl+C.

### plugin-isolation

```sh
omnicad plugin-isolation --json
```

Comprueba los controles de aislamiento del sistema sin lanzar un plugin ni abrir un documento.
Devuelve el mismo estado y motivo que `get_native_isolation_status`: código 0 si está disponible y 1 si falta un control.

### plugin-check

```sh
omnicad plugin-check mi_plugin-0.1.0-py3-none-any.whl --json
```

Revisa un paquete `.whl` u `.omplugin` sin importarlo ni ejecutarlo (misma revisión que `check_plugin_package`): permisos que pide, formato, firma. Salida: 0 si no hay problemas, 1 si los hay, 2 por error de uso.

### plugin-test

```sh
omnicad plugin-test mi_plugin.whl casos.json --strict --json
```

Prueba un plugin sin escribir tests: lo carga en una carpeta de datos temporal (no toca lo instalado), lo aprueba con lo que su código declara y corre cada caso del JSON (herramienta u operación, resultado esperado, volumen, caja). `--strict` falla si el plugin ofrece algo sin caso; `--allow archivos red programas` concede esos permisos delicados (por defecto no se dan). Salida: 0 todo bien, 1 falló un caso o falta uno con `--strict`, 2 por error de uso. Formato de los casos: [plugins/README.md](../plugins/README.md).

### plugin-plot

Grafica un archivo CSV, VTK o VTU exportado sin abrir un documento ni modificar nada: mapa de color escalar
para rejillas y dispersión para pares numéricos. No necesita el historial de un trabajo: lee el archivo.

```
$ omnicad plugin-plot altura.vtk --field altura --projection xy --svg altura.svg
$ omnicad plugin-plot normalizada.csv --x-column 0 --y-column 1 --json
```

- `--field nombre`: campo escalar exacto de una rejilla; sin `--field` toma el primero no vacío. Si un VTK/VTU tiene el mismo nombre en puntos y en celdas, los campos se llaman `point:nombre` y `cell:nombre` (`--field point:nombre`); los nombres sin repetir no cambian.
- `--projection iso|xy|xz|yz`: vista ortográfica; por defecto `iso`. Solo para VTK/VTU.
- `--x-column N` y `--y-column N`: columnas CSV desde cero; sin X se usa el número de fila (desde 1),
  sin Y la primera columna.
- `--limit N`: máximo de muestras dibujadas, de 1 a 5000 (2000 por defecto).
- `--svg ruta.svg`: guarda la vista en un archivo nuevo; no sobrescribe uno existente.
- `--json` devuelve el modelo de `visualize_plugin_data`.
- Salida: 0 ok, 1 dato inválido o archivo no legible, 2 error de uso.

### plugin-task

Corre la tarea de un plugin nativo autorizado (Archivo › Administrar plugins) sobre una copia de los cuerpos, muestra el avance y
espera el resultado. Requiere que `plugin-isolation` indique que el aislamiento está disponible.

```
$ omnicad plugin-task <plugin> <tarea> espesor=2 --doc pieza.omnicad --bodies c1 --apply
```

- `clave=valor`: los argumentos de la tarea (`omnicad call list_plugin_tasks` los lista con sus tipos y topes).
- `--bodies`: los cuerpos que recibe el motor (id o nombre), atajo para una tarea de un solo puerto de entrada.
- `--input puerto=c1,c2` (repetible): los cuerpos de cada puerto de entrada; no se mezcla con `--bodies`.
  Un puerto de datos recibe un archivo JSON, CSV, G-code, VTK o VTU (`puerto=@archivo.vtu`, por ejemplo);
  un puerto JSON también puede recibir `puerto=@parametros` (los parámetros del `--doc`), y cualquier puerto de
  archivo o geometría una salida guardada del mismo formato (`puerto=@job:abcdef012345:informe`).
- `--apply [puerto,…]`: suma las salidas elegidas (sin lista, todas las aplicables) como pasos y guarda el `--doc`
  (salvo `--no-save`); va al final, para que no tome un `clave=valor` como lista de puertos. `--name` nombra el paso.
- `--export [puerto=]ruta` escribe el resultado. Las mallas se exportan como STL o 3MF, las formas como STEP o BREP,
  y los datos en su formato. Con varias salidas, `puerto=` o `--export-port` dice cuál.
- `--read puerto` muestra el JSON entero (hasta 1 MiB) o una página de CSV, G-code, VTK o VTU: `--offset` empieza
  en 0 y `--limit` acepta de 1 a 1000 (100 por defecto). En VTK/VTU muestra los puntos; `--field nombre` lee un campo.
- `--sequential`: espera un turno exclusivo, sin otros motores corriendo a la vez.
- `--use-cache`: reutiliza un resultado idéntico solo si la tarea es determinista y no tiene efectos externos.
- Si la tarea declara GPU y no hay una CUDA utilizable, elige CPU y avisa «Sin GPU CUDA: usando CPU.» en un renglón de
  stderr; con `--json` el resultado trae `device` y `device_message` en vez del renglón.

```
$ omnicad plugin-task motor_nativo unir_mallas --doc pieza.omnicad --input a=c1 --input b=c2 --apply union
$ omnicad plugin-task motor_nativo estadisticas --input tabla=@medidas.csv --export resumen=r.json
$ omnicad plugin-task motor_nativo campo_altura --doc pieza.omnicad --input pieza=c1 --read campo --field altura --offset 30
```
- Ctrl+C cancela: corta el motor y sus hijos y borra la carpeta del trabajo.
- Salida: 0 ok, 1 la tarea falló o pasó un tope, 2 error de uso, 130 cancelada.
- `start_plugin_task` no anda en `call` ni en `batch` (el trabajo vive en el proceso): para eso está este subcomando.

### plugin-optimize

Repite un trabajo base probando todas las combinaciones de una grilla de argumentos y se queda con la mejor según una
métrica numérica de una salida JSON. Cada prueba corre sobre copias exactas y respeta los cupos y la cola de motores.

```
$ omnicad plugin-optimize <job> --grid '{"espesor":[1,2,3]}' --output informe --metric masa --direction min
```

- `job`: ID del trabajo base (`omnicad plugin-jobs`).
- `--grid`: objeto JSON, argumento a lista de valores (tope de corridas en `--max-runs`).
- `--output` y `--metric`: el puerto JSON y la clave numérica que se mide; `--direction min|max` elige el mejor.
- `--max-runs` (20 por defecto) y `--max-seconds` (300): topes de corridas y de tiempo.
- `--use-cache`: reutiliza resultados idénticos solo si la tarea es determinista y no tiene efectos externos.
- Ctrl+C cancela: conserva el mejor resultado hallado hasta ese momento y no lanza más corridas.
- Salida: 0 ok, 1 falló o pasó un tope, 2 error de uso, 130 cancelada.

### plugin-optimization

Lista las optimizaciones guardadas o muestra una con todas sus corridas y la mejor.

```
$ omnicad plugin-optimization
$ omnicad plugin-optimization <optimization> --json
```

### plugin-python

Muestra los intérpretes Python que trae un plugin nativo instalado (formato 8): versión, carpeta del intérprete y
script. No ejecuta nada ni concede permisos; el motor siempre corre fuera de OmniCAD, con el Python del propio paquete.

```
$ omnicad plugin-python <plugin>
$ omnicad plugin-python <plugin> --json
```

- `plugin`: ID del plugin nativo instalado (`omnicad plugin-jobs` no, sino `omnicad call list_plugins`).
- Sin intérpretes incluidos, dice «Sin intérpretes Python incluidos».

### plugin-dependencies

Muestra las bibliotecas y módulos Python que trae un plugin nativo instalado (formato 9, p. ej. NumPy): componentes,
directorios de bibliotecas y rutas de módulos por motor. No ejecuta nada ni concede permisos.

```
$ omnicad plugin-dependencies <plugin>
$ omnicad plugin-dependencies <plugin> --json
```

### plugin-jobs

```
$ omnicad plugin-jobs --json
```

Lista los trabajos del plugin: los activos de esta sesión y los guardados en disco, con su estado, el resultado
recuperable y si se pueden repetir. No necesita documento. `--json` devuelve la lista de `get_plugin_task`.
Salida: 0 si respondió, 1 si falla, 2 por error de uso.

### plugin-retry

```
$ omnicad plugin-retry <job> --json
```

Vuelve a correr un trabajo guardado con sus entradas originales, siempre que conserven la versión y la configuración
autorizadas; crea otro ID y no cambia el documento. Espera el resultado como `plugin-task`. Ctrl+C cancela el motor.
Salida: 0 si termina listo, 1 si falla o no se puede repetir, 2 por error de uso, 130 cancelada.

### setup

Registra el MCP y copia la skill `omnicad` en Claude Code, OpenCode, Cline CLI y Codex, e instala en Fusion 360 el complemento OmniCADPuente (opcional: los `.f3d`/`.f3z` se abren sin Fusion; el complemento es el respaldo y trae los parámetros). Detalle y rutas: [conectar.md](conectar.md).

```
$ omnicad setup --cliente todos
omnicad setup: PLAN, no se escribió nada. Para aplicarlo agregá --aplicar.
…
```

- Sin `--aplicar` solo muestra el plan. Con `--aplicar` escribe, respalda cada archivo con `.bak` y no borra otros servidores; correrlo dos veces no duplica.
- `--cliente claude-code | opencode | cline | codex | fusion | todos` (por defecto `todos`; con `todos`, Cline, Codex y Fusion solo si están instalados).
- `--inicio CARPETA`: usa otra carpeta como la del usuario (para pruebas; nunca toca la real).

## Recetas rápidas

| Quiero | Comando |
|---|---|
| Empezar una pieza | `omnicad new pieza.omnicad` |
| Muchos pasos de una vez | `omnicad batch pasos.jsonl --doc pieza.omnicad` |
| Cambiar una medida | `omnicad call set_parameter --doc pieza.omnicad name=ancho expression="80 mm"` |
| Ver cómo quedó | `omnicad render pieza.omnicad vista.png` y mirar el PNG |
| Medir | `omnicad call get_physical_properties --doc pieza.omnicad --json` |
| Entregar a impresión 3D | `omnicad export pieza.omnicad pieza.stl` |
| Saber qué parámetros tiene una herramienta | `omnicad describe <herramienta>` |
| Verificar un cambio al programa | `omnicad dev check` |

Guía de diseño (ciclo de trabajo, selectores, errores): [guia_diseno.md](guia_diseno.md).
