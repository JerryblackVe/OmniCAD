# Quinta revisión de seguridad del SDK — 2026-12-19 (pila `oracle/item/*`, punta `P-76-f1` en `7fbf0ed9`)

Solo lectura: no se editó código, no hubo merge, commit ni push, y no se cambió de rama. Lo único escrito es este archivo (**falta su fila en `docs/README.md`**: no la agregué porque el encargo permitía un solo archivo).
Revisado: `git diff main...oracle/item/<ID>` de B-1320, B-1326, B-1330, B-1328, B-1332, B-1327, B-1300, P-516-firma y P-76-f1. Las 9 ramas salen de `eb6c47cb` y son acumulativas (cada una trae a las anteriores); 11 commits, 42 archivos. Línea de base: `sdk_revision_fable_4_2026-12-19.md` (y las 2 y 3). Las líneas citadas son las de `oracle/item/P-76-f1`.

**Veredicto: 0 Must fix de seguridad; 1 Must fix de integración, de una línea (M1): no integrar hasta arreglarlo.** Con la escala de las revisiones 2 a 4 (Must = cruzar un permiso o colgar sin tope) sería Ship: ninguna herramienta nueva queda fuera de su permiso, no hay fuga nueva entre documentos ni plugins, la clave privada no está en el repo y nada nuevo escucha en la red. M1 frena porque el portón de permisos (`test_b1304`) está **rojo en la punta de la pila**. Arreglado M1 la pila puede entrar con `tests_afectados.py --correr` verde **sobre el merge** (yo corrí 5 archivos de test en la punta de la rama, no el merge). ⚠ El merge con `main` no es limpio: `git merge-tree main oracle/item/P-76-f1` da conflictos en `clon/omnicad/sdk.py`, `clon/tests/test_sdk_recorrer.py`, `docs/agentes/herramientas.md` y las 3 listas de seguimiento; `main` además tocó `api/permisos_plugin.py` después de `eb6c47cb`, así que `test_b1304` hay que correrlo sobre el merge. Quedan 6 Should y 6 Nice. **B-1327 sigue Parcial** (S3): `_vigilar_padre` no hace nada en Windows cuando el plugin se lanza con el Python del venv.

## Cómo se comprobó

- Windows 11, `clon/.venv/Scripts/python.exe`. El árbol de `oracle/item/P-76-f1` se sacó con `git archive` a la carpeta temporal de la sesión (el repo no se tocó) y se corrió con `PYTHONPATH` a esa copia, `LOCALAPPDATA` a una carpeta temporal y `OMNICAD_SIN_FABRICA=1`: no se usó el `%LOCALAPPDATA%` real ni se arrancó ningún plugin real.
- Tests de la copia, en una corrida: `test_b1304_permisos_herramientas`, `test_p516_firma_whl`, `test_plugins_fabrica`, `test_b1327_padre_muerto`, `test_p76_boceto_envuelto` → **71 verdes, 3 rojos** (M1 y S4).
- 6 guiones propios (firmas, permisos, ancla, `map_to_face`, repujado, vigilancia del padre). Cada hallazgo dice **reproducido** o **por lectura**.
- Búsquedas: `git log -S'PRIVATE KEY' main..P-76-f1` y archivos `.pem/.key/.sig` agregados → nada. Líneas agregadas con `socket`, `bind(`, `0.0.0.0`, `urlopen`, `eval(`, `exec(`, `pickle`, `shell=True`, `os.system`, `subprocess`, `requests.` → ninguna (busqué en `clon/omnicad` y `clon/OmniCAD.py`).
- ⚠ **No miré:** Linux (los 2 rojos de S4 son de Windows; M1 no depende del sistema), la app congelada, la ventana, un anfitrión real dentro del AppContainer, ni si la geometría del Repujado envuelto queda bien (solo entradas y tiempos). No corrí `ruff` ni `tests_afectados.py`.
- Aviso: corrí `test_b1327_padre_muerto` dos veces en Windows antes de ver que no se saltea ahí (S4). No vi efecto; sus hijos terminan solos a los 60 s.

## Respuestas al foco

| Foco | Respuesta |
|---|---|
| 1 · Firma Ed25519 | **Bien lo central.** Se firma `dominio + sha256` y el sha256 se recalcula de los bytes; al instalar, los mismos bytes leídos una vez son los que se verifican y los que se copian (sin ventana entre verificar e instalar, `sdk_paquetes.py:173-181`); el `.sig` se lee una vez, con tope de 4096 B y formato estricto; sin `.sig` instala (es opcional), `.sig` roto o de otra rueda frena. Sin la biblioteca `cryptography` el estado es `unavailable` y se instala igual (`sdk_firmas_whl.py:65-66`); está en el venv (50.0.2), pero no la encontré declarada en ningún `.toml`, `.txt` ni en `instalador/`: conviene confirmar que va en la app congelada. La clave privada no está en el árbol ni en la historia. El `.sig` se escribe con nombre fijo al lado de la rueda: sin zip-slip. Restos: S1, S2, S6, N2, N3, N4 |
| 2 · Fábrica (B-1330, B-1332) | **Un tercero no pasa por de fábrica**: la bandera es el sha256 de la rueda instalada contra el fijado en el código (reproducido: la rueda armada desde la fuente da `3a7e9042…`, igual al fijado, y sale `factory: true`). El caso contrario va por lectura más `test_plugins_fabrica` verde: una rueda ajena con id `patrones_pro` no da el hash, y si ya estaba instalada no se aprueba sola (`sdk_fabrica.py:172`). Resto: N1 |
| 3 · Permisos (B-1320) | **Bien, sin escalada.** `activate_component`, `set_browser_visibility` y `set_clean_inspection` pasaron a CAMBIA (reproducido con `nivel()`); las 6 de firma están en NUNCA. La ruta que pasa un plugin ya no entra a la lista de elegidos, y la derivación solo lee rutas de esa lista (`ops_derivacion.py:23`): aunque `paso_lee_archivo` se esquivara, no lee nada que la persona no haya elegido. Falta clasificar `map_to_face` (M1; cae en «nunca») |
| 4 · `_vigilar_padre` e hijos | **No mata a nadie más**: solo hace `os._exit(0)` de sí mismo; un PID reusado, como mucho, lo hace esperar a otro proceso. Pero en Windows con el venv no se entera de la muerte de OmniCAD (S3). El `killpg` al relanzar de la revisión 4 (S3) sigue igual (N6) |
| 5 · Repujado (P-76) | Muestreo acotado (hasta 128 por tramo), ancho contra la vuelta del cilindro, profundidad con piso. Falta validar `ancla` y `face_point` (S5) y un tope en `map_to_face` (M1). Restos: N5 |
| 6 · Fugas, eval/exec, rutas, red | **Nada nuevo.** Las mallas de campo ahora llevan el id del plugin puesto por OmniCAD (`sdk_proceso.py:869-870`). `--sondeo-anfitrion` solo importa un módulo |

## Must fix

### M1 · `map_to_face` sin clasificar: `test_b1304` rojo en la punta — reproducido
- Dónde: `api/herramientas_boceto.py:1767` (herramienta nueva de P-76); `api/permisos_plugin.py:18` (no está en ninguna lista).
- Caso: `pytest tests/test_b1304_permisos_herramientas.py` → `AssertionError: herramientas nuevas sin decidir qué puede hacer un plugin: ['map_to_face']`. `permisos_plugin.nivel("map_to_face")` da `nunca`: falla cerrado, no cruza ningún permiso.
- Por qué frena: es el portón de permisos y la regla 5 (nada entra con un test rojo). El commit de P-76 se integró a la rama sin ese test verde.
- Arreglo mínimo (rama `item/P-76-f1`): sumar `map_to_face` a `LEE` (no cambia el documento). De paso un tope de puntos: 2 000 000 de puntos tardan **9,25 s** en una llamada (200 000 → 1,04 s; es lineal); con 100 000 queda en medio segundo.

## Should fix

### S1 · Firma · el nombre del publicador no está firmado y es el que se muestra — reproducido
- Dónde: `sdk_firmas_whl.py:42-43` (se firma solo `dominio + sha256`), `:33` y `:73` (el `name` que se devuelve es el `publicador` del `.sig`, también en `trusted`).
- Caso 1: rueda firmada por «Juan», clave de Juan en la lista de confianza. Edito el `.sig` a mano: `"publicador": "OmniCAD oficial"` → `estado_de` da **`trusted`, name «OmniCAD oficial»**.
- Caso 2: cualquiera crea una clave y firma con `publisher="OmniCAD"` → `untrusted`, name «OmniCAD». La rueda de fábrica firmada de verdad sale igual, porque ninguna clave pública de OmniCAD viene fijada (N4).
- Alcance: `trusted` hoy es solo un cartel (`exigir_valida` no mira la lista, `:183`); no da permisos. Pesa cuando P-574 lo muestre en la tarjeta del plugin.
- Arreglo mínimo (rama `item/P-516-firma`, el formato todavía no salió): firmar `dominio + sha256 + publicador`, y en `trusted` devolver el nombre de **la lista de esta PC**, no el del `.sig`.

### S2 · Firma · un agente puede sumar firmantes de confianza — por lectura (la función sí la corrí)
- Dónde: `api/herramientas_plugins.py:623` (`trust_plugin_signer`) y `:635`.
- Caso: instalar o autorizar un `.whl` no tiene herramienta: lo hace la persona (`download_plugin` lo dice en su respuesta). Pero un agente por MCP, o un texto que lo engañe, llama `trust_plugin_signer(public_key=<la del atacante>, name="OmniCAD")` y desde ahí la rueda del atacante se muestra «de un firmante de confianza».
- Para plugins está bien cerrado (las 6 en NUNCA). Para los nativos no existe una herramienta equivalente.
- Arreglo mínimo: decisión de producto, una línea: que confiar y olvidar firmantes sean solo de la persona (pantalla de P-574), y dejar por herramienta `list_plugin_signers` y `verify_plugin_signature`.

### S3 · B-1327 · `_vigilar_padre` vigila al lanzador del venv, no a OmniCAD — reproducido en Windows
- Dónde: `sdk_anfitrion.py:369` (`os.getppid()`), `:379`; `sdk_proceso.py:184` (lanza con `sys.executable`, que en un venv de Windows es un lanzador que abre otro `python.exe`).
- Caso: padre e hijo con el Python del venv; el hijo llama `_vigilar_padre()`. Su `getppid()` es el lanzador (17868), no el padre real (22380). Mato al padre real: **a los 8 s el hijo sigue vivo**. Con el Python base (sin lanzador) muere en 0,0 s. Vale para toda PC donde el plugin se lanza sin AppContainer. Puede ser el caso de los 8 huérfanos, pero no lo sé: ver el punto siguiente.
- ⚠ No verificado, y es el camino real de esta PC: acá `usa_appcontainer()` da `True`, y por ese camino el hijo se lanza con el Python base (`sdk_proceso.py:124`), pero confinado puede no poder abrir al padre (`:380` devuelve sin vigilar). No lancé un anfitrión real.
- POSIX (por lectura): al irse hace `os._exit(0)` sin matar su grupo: un nieto lanzado con «programas» queda vivo.
- Arreglo mínimo (rama `item/B-1327`): OmniCAD le pasa su PID al hijo (variable de entorno) y el hijo vigila ese número; en POSIX, antes de salir, `os.killpg(0, SIGKILL)` si es jefe de su grupo. Sigue sin matar a nadie más. No cubre al hijo confinado si `OpenProcess` le falla: ahí solo queda el Job Object, y eso hay que probarlo con un plugin real. La fila queda Parcial.

### S4 · Dos tests nuevos fallan en Windows; uno manda señales a un PID — reproducido
- `tests/test_b1327_padre_muerto.py:25`, `:28`, `:49`: no se saltea en Windows. Ahí `os.kill(pid, 0)` no pregunta si vive: la señal 0 es `CTRL_C_EVENT`; además usa `ps` y `kill -9`. Falla en `assert _vivo(hijo)`. Arreglo: `pytestmark = pytest.mark.skipif(sys.platform == "win32", …)`, como `test_b1311`.
- `tests/test_p516_firma_whl.py:93`: exige `st_mode & 0o077 == 0`; en Windows el modo es `0o666`. Arreglo: esa mitad del assert solo fuera de Windows.
- De fondo (`sdk_firmas_whl.py:107`): en Windows el `0o600` no protege nada; el `.pem` hereda los permisos de su carpeta y va sin contraseña. La herramienta dice «solo para su dueño» (`herramientas_plugins.py:576`). Arreglo mínimo: decirlo en la descripción y en el README («guardala en tu carpeta de usuario»).
- La suite nocturna de la PC va a dar estos 2 rojos.

### S5 · P-76 · `ancla` y `face_point` sin validar: se guarda un boceto con plano NaN — reproducido
- Dónde: `timeline/operaciones.py:956` y `:1309`; `nucleo/envolver.py:147` (`float(ancla[0]), float(ancla[1])` sin mirar si son finitos); `api/herramientas_boceto.py:142`.
- Caso 1 (`apply_recipe`, o un `.omnicad` ajeno): boceto con `"ancla": [NaN, inf]` → el paso queda **«ok»**; `get_sketch` devuelve `plane_frame` todo NaN (no es JSON válido); se guarda y se reabre igual; el Repujado da «Error inesperado: too many indices for array». Con `[1e300, 1e300]` el origen queda en z = 1e300.
- Caso 2: `ancla` = `"abc"`, `[1]`, `5`, `{"a": 1}` → «Error inesperado» con traza en el registro (se deshace bien, pero el mensaje no es de 1 renglón claro).
- Caso 3: `create_sketch(face_point=[10, 0])` o de 4 números → `INTERNAL_ERROR` con el texto de OpenCascade. Con NaN o 1e308 responde bien («No se pudo proyectar el punto»).
- Arreglo mínimo (rama `item/P-76-f1`): en `_plano_de_cara_asociada`, `ancla` = 2 números finitos o `ErrorOperacion("El boceto perdió su lugar en la cara: recrealo.")`; en `create_sketch`, `face_point` = 3 números finitos o `INVALID_ARGUMENTS`. Es el mismo patrón que el S4 de la revisión 4.

### S6 · Firma · un `.sig` de más de 4096 B rompe `list_plugins` y `verify_plugin_signature` — reproducido
- Dónde: `sdk_firmas_whl.py:80-84`: `estado_de` atrapa `OSError`, pero `leer_firma` lanza `ValueError` (`:95`).
- Caso: `<rueda>.whl.sig` de 5000 B → `verify_plugin_signature` da `INTERNAL_ERROR`. El mismo archivo al lado de una rueda instalada → **`list_plugins` entero da `INTERNAL_ERROR`** (para todos los plugins, y es LEE).
- Precondición del segundo: alguien escribe en la carpeta de plugins (OmniCAD nunca copia un `.sig` grande: `instalar` lo frena antes).
- Arreglo mínimo: `except (OSError, ValueError)` → `invalid`. Una línea.

## Nice

- **N1 · Fábrica: el sha256 se comprueba en la rueda de origen, no en la instalada** (por lectura): `_poner` (`sdk_fabrica.py:135-146`) verifica `rueda`, después `instalar_plugin` la vuelve a leer dos veces y `aprobar` aprueba lo que quedó. Si el archivo cambia en el medio se aprueba solo con «lee, cambia, eventos» (no sale como de fábrica, eso sí). Hace falta escribir en la carpeta de la app. Arreglo: `_verificada(nombre, destino)` antes de `aprobar`.
- **N2 · Actualizar un plugin firmado con una rueda sin firma pasa sin aviso** (por lectura): `copiar_firma` borra el `.sig` viejo (`sdk_firmas_whl.py:193-194`). Los permisos igual se vuelven a pedir (van por hash). Sugerencia: avisar «la versión anterior estaba firmada».
- **N3 · `list_plugins` lee y hashea cada rueda instalada en cada llamada** (`herramientas_plugins.py:563-566`; 20 llamadas = 0,31 s con una rueda chica; una rueda puede pesar 16 MB). Sugerencia: la misma caché por fecha y tamaño de `sdk_fabrica._HASHES`.
- **N4 · Clave de fábrica**: `armar_ruedas` firma «OmniCAD» pero ninguna clave pública viene en el código, así que esa firma sale `untrusted`, igual que la de cualquiera con ese nombre (S1, caso 2). Dónde: `sdk_fabrica.py:67-69`. Cuando exista la clave: fijar su pública en `DE_FABRICA`. Y sumar `*.pem` a `.gitignore` como red.
- **N5 · Visto de paso, sin atribuir a la pila · Repujado: la profundidad no tiene techo** (reproducido, `create_emboss` sobre un cilindro de radio 10 con un círculo de radio 3; `nucleo/solidos_crear_repujado.py:465`): `depth=1e6` da «ok» y un sólido de 1,4e12 mm³; `depth=-1e6` da «ok» **sin cambiar el volumen** (con −10 corta bien, con −25 da «sólido inválido»). No comprobé si es anterior a P-76: va como fila aparte, no en este ítem.
- **N6 · Sigue abierto de la revisión 4 (S3)**: el `killpg` del grupo viejo se hace al relanzar (`sdk_proceso.py:231-234`), no al detectar el fin. Ya está en B-1326 (N4). No es nuevo.

## Qué queda bien y no hay que tocar

- `instalar` verifica y copia los mismos bytes; publicación con `os.link` o `os.replace`; el `.sig` instalado es el que se verificó.
- `generar_clave` no pisa un archivo (`O_EXCL`); `firmar` solo acepta Ed25519.
- Factory por hash con caché por ruta, fecha y tamaño; `plugins.json` ilegible ya no se reescribe; se purga antes de aprovisionar.
- Tope de 10 arranques por minuto; `cerrar()` con la guardia de envío.
- `paso_lee_archivo` mira dentro de `insertar_diseno` hasta 8 niveles y, más hondo, responde «sí».
- Un boceto envuelto solo sirve para relieve y grabado; el resto de los pasos lo rechaza con 1 renglón.

## Re-chequeo — 2026-12-19 (`oracle/item/SDK-fable5`, punta `f5a877c5`)

Solo lectura: lo único escrito es esta sección (sin commit). Revisados los 6 commits de arreglo (`131aaee8` M1, `797f2e82` S1, `35ccb968` S6, `dc670b06` S5, `4219bb65` S3, `135b760a` S4) y el merge `f5a877c5`.

**Veredicto: Ship. 0 Must fix.** Queda 1 Should de una línea (R1, el tope de M1 se saltea) y 4 Nice. Ningún arreglo abrió un permiso, una ruta, una ventana entre verificar y usar, ni un camino a la red.

### Cómo se comprobó
- Windows 11, `clon/.venv/Scripts/python.exe`, árbol de la punta sacado con `git archive` a la carpeta temporal, `PYTHONPATH` a esa copia, `LOCALAPPDATA` temporal y `OMNICAD_SIN_FABRICA=1` (igual que la revisión). El repo no se tocó.
- Tests en la punta `f5a877c5` (que trae `main` hasta `d3207321`, no el `main` de hoy): `test_b1304_permisos_herramientas`, `test_p516_firma_whl`, `test_plugins_fabrica`, `test_b1327_padre_muerto`, `test_p76_boceto_envuelto` → **78 verdes, 1 salteado, 0 rojos** (antes 71 y 3 rojos).
- Un guion propio por hallazgo (abajo, «reproducido») y `git show --remerge-diff f5a877c5` para el merge.

### Hallazgo por hallazgo

| Hallazgo | Estado | Caso concreto |
|---|---|---|
| M1 · clasificación | **Cerrado** (reproducido) | `nivel("map_to_face")` = `lee`; `test_b1304` verde sobre el merge |
| M1 · tope de puntos | **A medias** (reproducido) → R1 | 100 001 filas → `INVALID_ARGUMENTS` en 0,19 s. Pero el tope cuenta filas, no números: ver R1 |
| S1 · publicador | **Cerrado** (reproducido) | Rueda firmada por «Juan», clave de Juan de confianza: edito el `.sig` a `"publicador": "OmniCAD oficial"` → **`invalid`** (antes `trusted`). Juan firma de verdad como «OmniCAD oficial» → `trusted`, name **«Juan»** (el de la lista local). Una firma del formato v1 → `invalid`. `confiar` rechaza nombre vacío |
| S2 | Sin cambio de código, como se acordó | Fila P-578 en `mejoras.md`; las 6 herramientas de firma siguen en `nunca` para plugins (reproducido) |
| S3 · PID de OmniCAD | **Cerrado en el camino del venv** (reproducido) | Padre e hijo con el Python del venv; el `getppid()` del hijo es el lanzador, no el padre real. Mato al padre real: sin el PID el hijo sigue vivo a los 8 s; **con el PID muere en 0,2 s** |
| S3 · PID ajeno | **No se puede matar a otro** (por lectura, `sdk_anfitrion.py:372-399`) | El PID lo arma OmniCAD (`sdk_proceso._argv`, lista de argumentos, sin shell); el plugin no lo elige. El hijo lo abre solo con `SYNCHRONIZE` y lo único que hace es `os._exit(0)` de sí mismo. Un PID equivocado o reusado da, como mucho, un hijo que no se entera (huérfano) o que se va antes. En POSIX el argumento se ignora. La app congelada lo recibe bien: `OmniCAD.py:104` pasa todos los argumentos |
| S4 | **Cerrado** (reproducido) | Los 2 rojos de Windows ya no están: uno se saltea, el otro no mira el modo en Windows |
| S5 · NaN/inf | **Cerrado en todos los caminos** (reproducido) | `create_sketch(face_point=[NaN,0,0])` y `[0,inf,0]` → error de 1 renglón, sin boceto. Receta JSON por `apply_recipe` con `"ancla"` = `[NaN, inf]`, `5`, `"abc"`, `[1]`, `{"a":1}`, `[true,"x"]`, `["1","2"]`, `[[1],[2]]` → las 8 dan `OPERATION_FAILED` «El ancla debe ser dos números finitos», el paso se deshace y el documento queda igual (antes el paso quedaba «ok» con el plano en NaN). Un `.omnicad` con el `ancla` cambiada a mano por `[NaN, Infinity]` dentro del ZIP: `open_document` abre con el aviso «Boceto1 [error]: El ancla debe ser dos números finitos», el paso queda en `error` y `get_sketch` da `plane_frame: null`. Por lectura: todo lector del ancla pasa por `_plano_de_cara_asociada` (`operaciones.py:1128`, antes de guardar `envuelto` en `:1310`) o por `hoja_de_cara` (`get_sketch`, `map_to_face`, Repujado), que repite el chequeo |
| S6 | **Cerrado** (reproducido) | `.sig` de 5000 B, 4000 corchetes, `[]`, `null`, vacío, no UTF-8, `publicador: 5`, publicador con un sustituto suelto, y un `.sig` que es una carpeta, al lado de la rueda **instalada**: `estado_de` = `invalid` y `list_plugins` y `verify_plugin_signature` responden `ok` en los 9 casos; con el de 5000 B y el de corchetes miré además el contenido: `list_plugins` muestra `signature.state = invalid` en `patrones_pro` y `verify_plugin_signature` da `invalid` |

### Merge `f5a877c5`
- `permisos_plugin.py` (conflicto resuelto a mano): calculé `nivel()` de las 526 herramientas en los dos padres y en el merge. **Ninguna quedó más abierta que en su padre más estricto**: `activate_component`, `set_browser_visibility` y `set_clean_inspection` siguen en `cambia` (en `main` estaban en `lee`); `map_to_face` en `lee`; `ray_hit_bodies`, `simplify_stroke`, `calibrate_canvas` y `edit_canvas` entran con el nivel que traían de `main`.
- `sdk.py` (conflicto): dos formas de la misma línea; quedó la de `main`, mismo resultado.
- Cambios que el merge sumó sin que hubiera conflicto, todos para mejor: `isascii()` en `_pid_de_omnicad` y `isinstance(ancla, (list, tuple))` en los dos chequeos de S5 (por eso `ancla=5` da el error claro); el resto son mensajes más cortos. Nada de `sdk_firmas_whl.py` cambió en el merge.
- Lo que vino de `main` (`ray_hit_bodies`, `simplify_stroke`, el pedido «rayo» con `_exigir("lee")`, `sdk_vista.py`) es lo de la 4.ª revisión: no lo volví a revisar.

### Should fix

**R1 · `map_to_face`: el tope cuenta filas, no puntos — reproducido**
- Dónde: `api/herramientas_boceto.py:1784-1787`. `len(points)` se mira antes de `reshape(-1, ancho)`, que acepta filas de cualquier largo par.
- Caso: `points=[[0.0]*4_000_000]` (1 fila) → `ok`, devuelve **2 000 000 de puntos en 6,9 s**. Igual con 100 000 filas de 40 números. Es el cuelgue que M1 quería cortar, con permiso `lee`.
- Alcance (por lectura, sin medir): no es infinito, porque el mensaje de un plugin tiene tope de 64 MiB (`sdk_codec.TOPE_MENSAJE`); no medí cuántos puntos entran ahí ni cuánto tarda, y lo probé llamando a la API directo, no desde un plugin real. No conté con `TOPE_ATENDER`: no comprobé que corte una llamada que ya está corriendo. Va como Should, igual que el tope de `simplify_stroke` en la 4.ª revisión.
- Arreglo mínimo: mover el chequeo después del `reshape` y contar `len(pts)` (o exigir que cada fila tenga `ancho` números). Una línea, más un caso en el test que ya existe.

### Nice
- **S5, largo de `face_point`** (reproducido): `[10, 0]` y `[10, 0, 30, 1]` siguen dando `INTERNAL_ERROR` con el texto de OpenCascade (`gp_Pnt … incompatible constructor arguments`). Falla cerrado y no cambia el documento; falta el `len == 3` → `INVALID_ARGUMENTS`. Era el caso 3 de S5.
- **S5, finito pero enorme** (reproducido): `"ancla": [1e300, 1e300]` por receta → paso «ok», origen del plano en z = 1e300, se guarda. No rompe nada; conviene acotar `v` a la cara.
- **S1, lista local con nombre vacío** (reproducido): si `plugins_firmantes.json` se edita a mano con `"name": ""`, `trusted` vuelve a mostrar el nombre del `.sig`. Hace falta escribir en la carpeta de datos del usuario (quien puede eso ya pone el nombre que quiera). `confiar` no lo permite.
- **S4, texto** (por lectura): la herramienta y el docstring siguen diciendo «solo para su dueño» (`herramientas_plugins.py:609`, `sdk_firmas_whl.py:103`); en Windows vale la carpeta, no el modo. Y de S3: en POSIX el hijo sigue saliendo sin `killpg` (un nieto lanzado con «programas» queda vivo).

### No verificado
- Linux y macOS (el test de padre muerto se saltea en Windows; la rama POSIX de S3 no cambió).
- La app congelada (solo leí `OmniCAD.py:102-104`) y un anfitrión real dentro del AppContainer: si `OpenProcess` le falla al hijo confinado, sigue quedando solo el Job Object. **B-1327 sigue Parcial**, como dice el commit.
- La ventana, la geometría del Repujado, `ruff` y `tests_afectados.py` sobre el merge (corrí 5 archivos de test, no la selección por imports).
- Si la clave de `cryptography` va en el instalador (pendiente de la revisión, sin cambio).
- El merge de `f5a877c5` en el `main` de hoy (`abed797f`): el veredicto vale para `f5a877c5`. Sobre ese merge faltan `test_b1304`, la comparación de `nivel()` y `tests_afectados.py --correr`.
- La fila de este informe en `docs/README.md` ya está (commit `abed797f`): el aviso del encabezado quedó viejo.

## Re-chequeo 2 — 2026-12-19 (`main`, punta `ed377868`; cambios desde `2345bc12`)

Solo lectura: lo único escrito es esta sección (sin commit). Revisado `git diff 2345bc12..HEAD -- clon/omnicad clon/tests` (R1, N1, N2, N3 y P-572).

**Veredicto: Ship. 0 Must fix.** R1, N1, N2 y N3 quedan cerrados y ninguno abre un hueco nuevo. Queda 1 Should que **no nace en este diff** (R2: el costo está antes del tope, en el validador de argumentos) y 4 Nice.

### Cómo se comprobó
- Windows 11, `clon/.venv/Scripts/python.exe` sobre el árbol de `main`, con guiones propios en la carpeta temporal (`api.llamar` directo, no un plugin real). `LOCALAPPDATA` temporal en todos menos el primero, que solo dejó archivos en `cache/apertura` de la carpeta real.
- Tests: `test_p76_boceto_envuelto`, `test_p516_firma_whl`, `test_patron_oculto`, `test_b602_superficie_patron_simetria`, `test_b1304_permisos_herramientas` → **58 verdes, 0 rojos** (con `turno.py`).

### Hallazgo por hallazgo

| Hallazgo | Estado | Caso concreto |
|---|---|---|
| R1 · tope por puntos | **Cerrado** (reproducido) | `[[0.0]*4_000_000]` → `INVALID_ARGUMENTS` en 1,2 s (antes `ok` en 6,9 s); 100 000 filas de 40 → rechazado en 1,5 s; 50 001 filas de 4 → rechazado; 100 000 puntos justos → `ok` en 0,7 s; 100 001 → rechazado. Sin bypass por forma: filas desparejas, anidado de 3 niveles y textos se rechazan; NaN/inf también |
| N1 · `face_point` de 2 o 4 | **Cerrado** (reproducido) | `[20, 0]` y `[20, 0, 20, 1]` → error de 1 renglón, sin paso nuevo. Sale como `UNSUPPORTED_ELEMENT`, no `INVALID_ARGUMENTS` (Nice) |
| N2 · más de 1e6 mm | **Cerrado** (reproducido) | `face_point` `[1e7,0,0]`, `[-1e6-1,0,0]`, `[1e300,0,0]`, NaN, inf → error, documento igual; `[1e6,0,0]` → `ok`. Receta con `"ancla"` `[1e300,1e300]`, `[1e6+1,0]`, `[0,-1e7]`, NaN, `"ab"`, `[[0],[0]]`, 3 números, dict → `OPERATION_FAILED`, paso deshecho. `[1e6,1e6]` pasa (origen en z = 1e6, acotado). El chequeo es uno solo (`envolver.ancla_valida`, `nucleo/envolver.py:134-137`) y lo usan los dos lectores (`envolver.py:162`, `operaciones.py:958`) |
| N3 · firmante vacío o > 100 | **Cerrado** (reproducido) | `plugins_firmantes.json` a mano con `"name": ""`, 101 letras, `5`, `null` o lista → 0 firmantes; la rueda pasa a `untrusted` (falla cerrado, `sdk_firmas_whl.py:153`). 100 letras → vale. Archivo roto (`{}`, `[1,[2],null]`) → 0 firmantes |
| P-572 | Sin superficie de seguridad (por lectura + test) | Solo saca el botón de la cinta (`ui/cinta_datos.py:130`, `api/cinta_personal.py:22`); `circular_pattern` sigue en la API |

### El aviso del integrador (tope después de `np.asarray`) — real, pero el costo grande está en otro lado
- Es cierto que `herramientas_boceto.py:1785` convierte toda la lista antes del tope de `:1788`. Medido: 1 M de filas `[x, y]` → 0,20 s y 16 MB; 5 M → 1,05 s y 80 MB.
- Pero el rechazo completo tarda **2,2 s con 1 M de filas y 10,5 s con 5 M** (pico de memoria +600 MB sobre una lista que ya pesa ~750 MB). El 90 % se va **antes de entrar a `map_to_face`**: `registro._convertir` (`api/registro.py:185-231`, llamado desde `:287`) recorre cada número y arma una copia entera de la lista (`:231`). Perfil de 1 M de filas: todo el tiempo en `_convertir`, 0 en `map_to_face`.
- Entonces el «100 001 filas → 0,19 s» del Re-chequeo 1 no escala: el objetivo de M1 (un plugin con `lee` no cuelga la sesión) no se cumple con muchas filas, ni antes ni después de este diff. Vale igual para toda herramienta que recibe listas.

### Should fix

**R2 · El tope tiene que ir antes de la validación de tipos — reproducido (no lo abrió este diff)**
- Dónde: `api/registro.py:287` (convierte) contra `api/herramientas_boceto.py:1788` (tope).
- Arreglo que prefiero, en dos partes: (1) tope barato **antes de `_convertir`**: un largo máximo de lista por herramienta (o general) que `_argumentos` mire con `len()` antes de recorrer; es lo único que corta los 10 s. (2) En `map_to_face`, cambiar el `reshape(-1, ancho)` por exigir `pts.ndim == 2 and pts.shape[1] == ancho`: hoy `[[0,0,0],[0,0,0]]` con `to_face` da `ok` y **3 puntos** (reagrupa en silencio; reproducido). Con filas exactas, `len(points)` ya es la cuenta de puntos y alcanza un solo tope por `len()` antes del `asarray`; el de después queda de respaldo.
- Solo el `len(points)` antes del `asarray` (lo que propone el integrador) está bien como cinturón de una línea, pero recupera ~10 % del tiempo.
- Alcance: falla cerrado, no cambia el documento. Desde un plugin el mensaje tiene tope de 64 MiB (`sdk_codec.py:15`, JSON): entran unos 11 M de filas `[0,0]`, que por la medida lineal serían ~23 s y ~3 GB. **Extrapolado, no medido** (no lo corrí por la memoria de la PC).

### Nice
- `face_point` malo devuelve `UNSUPPORTED_ELEMENT`; lo natural es `INVALID_ARGUMENTS` (`envolver.py:148-149` lanza `ErrorGeometria`).
- `ancla_valida` acepta `[true, false]` (bool es int): da un plano válido en u=1, v=0, no rompe (`envolver.py:137`). Ya era así.
- N3: `" "` y `"a\nb"` pasan como nombre de la lista a mano (y `confiar` también). No reabre S1: el nombre no vacío de la lista sigue mandando.
- Los puntos de `map_to_face` solo llevan `isfinite`, no el límite de 1e6: `[[1.7e308, 1.7e308]]` da `ok` con z = 1.7e308 (finito, JSON válido). En cono, a nivel núcleo, 1e308 tampoco da inf. Por coherencia con N2 convendría el mismo límite.

### No verificado
- `ruff` y `tests_afectados.py --correr` sobre `ed377868`; Linux y macOS.
- R2 desde un plugin real (proceso hijo, `TOPE_ATENDER`, si la llamada corre en el hilo de la ventana) y con el mensaje máximo de 64 MiB.
- P-572 en la ventana (regla 20: falta mirar la captura de Superficie › Crear) y los cambios de `test_api_solido.py` y `test_cobertura_ui_api.py` (no los corrí).

## Re-chequeo 3 — 2026-12-19 (`oracle/item/SDK-R2`, punta `d4a0a94a`; R2 y P-579)

Solo lectura: lo único escrito es esta sección (sin commit). Revisado `git diff main...oracle/item/SDK-R2 -- clon/omnicad clon/tests`, corrido sobre una copia de la rama (`git archive`) con `LOCALAPPDATA` temporal. Las líneas son de la punta de la rama.

**Veredicto: R2 → Ship (queda 1 Should, R3). P-579 → Must fix 1: P-578 deja de ser «Media» con esta pantalla** (o Gerardo decide por escrito dejarlo así).

| Punto | Estado | Caso concreto (reproducido) |
|---|---|---|
| R2 · tope antes de `_convertir` (`api/registro.py:289`, `:309-316`) | **Cerrado** para listas planas y de 1 nivel | 5 M de filas `[x, y]` → rechazo en 0,008 s (antes 10,5 s); 1 fila de 4 M y tupla de 5 M → 0 s; dict de 1 nivel con 8 M y 3 M de dicts → rechazados |
| R2 · listas legítimas | Pasan, **sin margen** | 500 000 × 3 = 2 000 000 justos → pasa en 0,95 s (pico +52 MB); 500 001 × 3 → rechazado. Ningún test fija ese borde |
| R2 · peor caso bajo el tope | Acotado | 2 M de `[]` → 2,1 s; 1 M × 1 → 1,4 s; es por argumento |
| R2 · `map_to_face` sin `reshape` (`herramientas_boceto.py:1784-1793`) | **Cerrado** | `[[0,0,0],[0,0,0]]` en `to_face`, lista plana, filas desparejas, `None` → `INVALID_ARGUMENTS`; `[]` → `ok` |
| P-579 · un plugin confía | No puede | `trust_plugin_signer` y `untrust_plugin_signer` siguen en `nunca` (`permisos_plugin.py:102`) |
| P-579 · nombre contra huella | Bien | Firmante desconocido: la tarjeta dice «firmante desconocido», su nombre solo en el tooltip como «Dice llamarse» y en texto plano (`<b>` no se interpreta). De confianza: el nombre de la lista local |

### Must fix
**P-578 · un agente confía sin la persona, y ahora queda en verde — reproducido de punta a punta**
- Rueda firmada por un desconocido → tarjeta «Firma: firmante desconocido». `api.llamar("trust_plugin_signer", {public_key, name: "OmniCAD"})` → `ok`, y la tarjeta pasa a **«Firma: de confianza (OmniCAD)»** en verde, sin ningún clic (`api/herramientas_plugins.py:653-663`, `ui/dialogo_plugins.py:243-256`).
- La pantalla nueva afirma lo contrario: «un agente no pasa por acá» (`ui/pagina_firmantes.py:22`) y «Quién firma los plugins en los que confiás».
- Arreglo mínimo: que `trust_plugin_signer` y `untrust_plugin_signer` no escriban la lista y respondan «la persona lo hace en Preferencias › Firmantes» (como `download_plugin`); quedan `list_plugin_signers` y `verify_plugin_signature`. Razón en `docs/brechas_mcp.md`.

### Should fix
**R3 · el tope no cuenta el anidado de 2 niveles o más, y los errores repiten el argumento entero — reproducido**
- `sketch_from_spec` (`cambia`) con `[{"type":"spline","points":[[0,1]]*4 M}]` → 6,2 s (2 M → 3,2 s): `_elementos` ve 1 + 2.
- Con permiso `lee` y 3 M de filas anidadas: `find_snap_points` 2,0 s y mensaje de **36 MB** (`registro.py:304`, `{v!r}`); `motion_study_pose` 2,1 s (`_textos`, `registro.py:338-347`, recorre todo); `suggest_auto_constraints` 2,1 s. Texto de 60 MB en `points` → mensaje de 60 MB (no se escribe a disco).
- Arreglo: `_elementos` recursivo que cuente solo contenedores y corte al pasar el tope, tope de largo para textos, y recortar el `repr` del mensaje a ~200 letras. Con el mensaje máximo de 64 MiB daría ~8 s (extrapolado).

### Nice
- Dos firmantes pueden llamarse igual («OmniCAD» dos veces): la lista los distingue por 16 letras de huella, la tarjeta no (huella solo en el tooltip).
- Un nombre con `<b>` se ve como formato en la pregunta de «Quitar» (`pagina_firmantes.py:121`, `QMessageBox` detecta HTML). Lo escribe quien arma la lista.
- `"1"*5000` en un `int | None` → `INTERNAL_ERROR` (`registro.py:184`, límite de 4300 dígitos de Python); no nace acá y falla cerrado.

### No verificado
- Tests de la copia: `test_p579_firmantes_ui`, `test_p76_boceto_envuelto`, `test_p516_firma_whl`, `test_b1304_permisos_herramientas` → 58 verdes. Sin correr: `ruff`, `tests_afectados.py --correr`, `test_api_modificar.py`, Linux y macOS.
- La pantalla en la ventana real (regla 20: falta la captura de Archivo › Plugins y Preferencias › Firmantes) y la lista de control de `protocolo_ux.md`.
- R3 desde un plugin real (proceso hijo, hilo de la ventana).

## Re-chequeo 4 — 2026-12-19 (`item/SDK-datos-evento`, punta `5630053d`, base `f80f5ba4`; plugin Anotaciones en `aaef9795`)

**Veredicto: Must fix (1, de 3 líneas).** Con M1 arreglado se integra; lo demás es Should.

### Cómo se comprobó
- Solo lectura. Copias de las dos ramas (`git archive`) fuera del repo, con el Python del venv. Corridos ahí: `test_sdk_datos_evento.py` → 2 verdes; `test_p_anotaciones_fabrica.py` (carga el plugin **aislado**, como la app) → 8 verdes; 10 pruebas propias en proceso («reproducido»).
- El camino aislado (`sdk_anfitrion.py:233` → `sdk_proceso.py:826-831`) se revisó por lectura, no con un plugin malicioso propio.
- Sin correr: `ruff`, `tests_afectados.py --correr`, la ventana real.

### Respuestas al foco
- **¿Escribir en OTRO plugin?** No. Aislado: el id lo pone OmniCAD (`self.plugin` del canal, `sdk_proceso.py:831`), no el mensaje del hijo, y exige el permiso «datos» (`:827`). En proceso: `self._id_cargado()` (`sdk.py:1720`); reproducido (el otro plugin lee `{}`).
- **¿Fuera del tope de 1 MiB?** Por guardado, no: `_json_de_plugin` corre igual (`documento.py:229`); 1 MiB + 1 se rechaza sin paso de deshacer (reproducido). El tope es por documento y por cuerpo; con ids inventados deja de estar atado a los cuerpos reales: M1.
- **¿Cuerpo que no es suyo o no existe?** Sí: M1.
- **¿Documento distinto del activo?** `puntero` y `tecla` llegan con `ventana.doc` del momento (`entrada_plugins.py:61`): el activo. Los demás eventos traen el documento que los emitió (otra pestaña, una sesión sin ventana): se escribe en ese, que es lo correcto. Anotaciones lleva su estado por documento (`WeakKeyDictionary`).
- **¿Fallo a mitad?** No deja nada a medias: se valida antes de `_guardar_para_deshacer` (`documento.py:848-854`). Datos de formato más nuevo → `ValueError`, 0 pasos, datos intactos (reproducido). Lo que sí cambia es CUÁNDO cae el paso: S2 y S3.
- **¿Subir la versión?** Sí, a 1.82 (S1).

### Must fix
- **M1 · `cuerpo` sin validar cuando llega un documento.** `sdk.py:1698-1704` (`_doc_y_cuerpo`) lo pasa tal cual y `documento.py:859` lo usa de clave. Con sesión se valida contra `estado_final.cuerpos` (`sesion.py:173-176`, «No existe el cuerpo»); con documento, nada.
  - *Id que no existe* (reproducido en proceso; aislado por lectura: `m.get("cuerpo")` va crudo, `sdk_proceso.py:831`): se acepta. 5 ids inventados × 1 MiB = 5,2 MB en el archivo. Antes, un plugin con solo el permiso «datos» tenía de techo (cuerpos reales + 1) × 1 MiB; ahora no tiene techo.
  - *Clave que no es texto* (reproducido; solo plugins en proceso, los de `entry_points`): pasar el cuerpo en vez de su id, o una tupla, se acepta y desde ahí `Documento._instantanea` falla (`TypeError: keys must be str…`): no anda deshacer, ni otro cambio, ni guardar (`doc.deshacer()` y `proyecto.guardar` probados). Un `int` se guarda y al reabrir queda huérfano.
  - Arreglo: en `Documento.fijar_datos_de_plugin` (también se llama directo), si `cuerpo` no es `None`: tiene que ser `str` y, salvo que `datos == {}` (limpiar un huérfano), estar en `self.estado_final.cuerpos`. Test: id inexistente, objeto, y que después `doc._instantanea()` siga andando.

### Should fix
- **S1 · Versión del SDK.** La rama deja `VERSION_SDK = "1.81"` (`sdk.py:36`) y el plugin declara `sdk_minimo="1.81"` (`omnicad_plugin_anotaciones.py:10`). En un 1.81 sin este cambio el plugin carga y cada «soltar» falla callado (`'Documento' object has no attribute 'doc'`, reproducido contra `main`): el trazo se ve y no se guarda. Subir a 1.82, sumar la capacidad a la tabla (`sdk.py:467`) y `sdk_minimo="1.82"`. No es Must: 1.81 (18/12) no está en ninguna etiqueta publicada.
- **S2 · El permiso quedó para todos los eventos y solo sirve en `puntero`/`tecla` — reproducido.** El texto viejo prohibía guardar en eventos; el nuevo lo permite sin distinguir (`sdk.py:1716-1718`, `docs/plugins/README.md`). Guardar en `paso_agregado` deja 2 pasos de deshacer por acción (el primer Ctrl+Z «no hace nada»); en `documento_abierto` el archivo recién abierto queda modificado y con un paso; en `cambio_deshecho`/`cambio_rehecho` se pierde el rehacer (`documento.py:441`). Decirlo en el docstring y el README («solo al terminar un gesto: `puntero`, `tecla`») o rechazar el resto.
- **S3 · En el plugin aislado el paso puede caer tarde — por lectura.** Un «soltar» que tarda más de `TOPE_VISTA` (0,25 s, `sdk_proceso.py:40,618`) queda atrasado y su `guardar_datos` se atiende después (`recoger`, o al entrar la llamada siguiente: el test lo llama «guardado tardío»). Si esa llamada es una herramienta, el guardado se funde en su paso de deshacer; si esa herramienta falla, la transacción vuelve a la foto de antes (`sesion.py:192`) y el trazo sale del archivo. Raro; anotarlo o drenar lo atrasado antes de abrir la transacción.

### Nice (plugin Anotaciones)
- `omnicad_plugin_anotaciones.py:221-228`: el trazo entra en `nota.hechos` antes de `_guardar`; si `guardar_datos` falla queda dibujado y sin guardar, sin aviso.
- `:51-64`: lo que no valida al cargar se descarta y el próximo guardado lo borra del archivo (trazos de una versión futura); no declara `datos_version`.
- `:16`: `TOPE_JSON` copia el número de `TOPE_DATOS_PLUGIN` (regla 19); el SDK no lo expone.
- Bien: topes de trazos, puntos y JSON antes de guardar (`:218-220`), validación canónica al cargar (`sdk_vista.validar`), texto a 60 letras, guarda solo en «soltar», relee tras deshacer/rehacer, no usa `cuerpo`.

## Re-chequeo 5 — 2026-12-19 (`oracle/item/SDK-R2`, punta `78eb92d0`; `git diff f80f5ba4..`)

**Veredicto: Must fix (1): M1, el tope de texto de R3 rompe una ida y vuelta real (`registro.py:54`). P-578 → Ship, con residuo: Python libre (`execute_code`) sí escribe la lista, por diseño; si eso se acepta lo decide Gerardo. Los dos «nice» → Ship. El conteo de R3 está bien. Quedan 4 Should.**

Solo lectura: lo único escrito es esta sección (sin commit). Copia de la rama (`git archive`) fuera del repo, `LOCALAPPDATA` temporal, Python del venv. «Reproducido» = corrido ahí.

| Punto | Estado | Caso concreto (reproducido) |
|---|---|---|
| P-578 · `trust`/`untrust_plugin_signer` (`api/herramientas_plugins.py:653-668`) | **Cerrado** | Rueda firmada por un desconocido → tarjeta «Firma: firmante desconocido». `trust_plugin_signer` por `api.llamar`, por la CLI (`omnicad call`) y por `llamar` dentro de `execute_code` → `USER_ACTION_REQUIRED`; `plugins_firmantes.json` no se crea; la tarjeta **sigue «firmante desconocido»**. `untrust` igual (la lista queda en 1). Plugin aislado: las dos y `execute_code` siguen en `NUNCA` (`permisos_plugin.py:102-104`), y `requiere` solo abre `plugin_<id>__*` (`sdk_proceso.py:886-889`, por lectura). MCP: mismo catálogo (`servidor.py:138`), por lectura |
| P-578 · residuo: Python libre | Por diseño, no es de esta rama | `execute_code` con `from omnicad import sdk_firmas_whl; confiar(...)` → tarjeta «de confianza (OmniCAD · 50ad778f)». El mismo código también escribe los plugins autorizados (`sdk.guardar_autorizados`, reproducido): es la clase ya aceptada (`execute_code` y plugin en proceso corren Python entero), no una puerta nueva |
| R3 · conteo (`api/registro.py:317-336`) | **Cerrado** | Spline de 4 M de puntos en `sketch_from_spec` → rechazo en 0,000 s y +0 MB (antes 6,2 s); 3 M anidados en `find_snap_points`, `motion_study_pose`, `suggest_auto_constraints` → 0,000 s; dict de dicts con 3 M de claves → 0 s; 1000 × 3000 dicts → 0,2 s; tupla de 5 M → 0 s; lista cíclica → 0,46 s; `__len__` mentiroso (0 con 5 M de filas) → rechazado en 0,8 s; 5000 y 200 000 niveles → 0,002 s y 0,05 s, sin recursión |
| R3 · mensaje recortado (`registro.py:56-59`, `:310-312`) | Cerrado **solo para los errores del registro** | Texto de 16 M + 1 → rechazo con mensaje de 53 letras; 4 textos de 15 M → mensaje de 158 letras; `bytes` de 60 MB → 0,14 s y 142 letras. Lo que citan las herramientas no: ver S1 |
| R3 · listas legítimas | Borde justo, sin margen | 500 000 × 3 directo → pasa (1,45 s); 500 001 × 3 → rechazado; el borde ya tiene test. 500 000 × 3 **dentro** de un spec → rechazado (1 + 2 + 2 M) |
| Nice · «Quitar» en texto plano y con huella (`ui/pagina_firmantes.py:122-124`) | **Cerrado** | `setTextFormat(Qt.PlainText)`, 8 letras de huella, «No» por defecto; su test pasa |
| Nice · huella en la tarjeta (`ui/dialogo_plugins.py:249`) | **Cerrado** | «Firma: de confianza (nombre · 8 letras)»; etiqueta en texto plano; huella entera en el tooltip |

### Must fix
**M1 · `TOPE_TEXTO_ARGUMENTO` = 16 M de letras (`registro.py:54`) rechaza recetas reales — regresión, reproducida**
- `insert_file` de un STL de 400 000 triángulos (20 MB) → `get_recipe` → `apply_recipe`: **«'recipe' pasa de 2000000 elementos o 16000000 letras»** (la malla va embebida: 21,9 M de letras; el corte cae cerca de 290 000 triángulos, calculado). Lo mismo con un STEP de 17 MB (embebido, `timeline/operaciones.py:2041`). Con el tope levantado, la misma receta se aplica en 0,5 s.
- Antes el límite era el del transporte (64 MiB, `protocolo_puente.py:34`). `get_recipe`/`apply_recipe` es el atajo documentado de «foto y restauración».
- Arreglo: subir el tope de texto al del transporte (64 MiB) y recortar el mensaje en un solo lugar (S1); test con una receta de un texto de 17 M.

### Should fix
- **S1 · El eco y el costo siguen por tres lados que el tope no mira — reproducido.** (a) Clave de un dict anidado de 60 MB → `JOINT_NOT_FOUND` con mensaje de **60 MB** (`_demasiado_grande` no mide claves). (b) Lo que corre antes del tope: 2 M de nombres de argumento desconocidos → **13,7 s** y mensaje de 19 MB (`registro.py:284-289`, `difflib` por nombre; ~35 s al tope de 64 MiB, extrapolado); un nombre de 60 MB → 5,1 s y 60 MB; nombre de herramienta de 60 MB → 5,2 s (`:397-398`). Los nombres de argumento llegan desde un plugin aislado con permiso `lee` (`sdk_proceso.py:879`, por lectura); el nombre de herramienta no (lo corta antes, `:856-858`). (c) Los mensajes de las propias herramientas: texto de 16 M en `find_snap_points` → mensaje de 16 MB y 1,6 s; 2 M de números → 10 MB. Arreglo: recortar `mensaje` y pistas en `ErrorAPI` (un lugar), medir también las claves, y cortar `desconocidos` a los primeros 5 antes de `difflib`. No es de este diff, es la misma clase.
- **S2 · `llamar` lanza con 1200 niveles o más — reproducido.** `motion_study_pose` con `values` de 1200 a 2500 dicts anidados (`json.loads` acepta 2500, probado) → `RecursionError` cruda: `_textos` (`registro.py:358-367`) recurre dentro del `except` (`:429`). Rompe «llamar nunca lanza». El puente (`ui/puente.py:333`) y el plugin aislado (`sdk_proceso.py:757`) la atajan (por lectura); MCP sin ventana, no verificado. La sesión sigue viva. `_textos` no es de este diff; el test nuevo solo prueba `_demasiado_grande`. Arreglo: tope de hondura en `_demasiado_grande` (p. ej. 100).
- **S3 · `show_field_mesh` pierde su propio tope.** 300 000 triángulos (`sdk_vista.py:20`) sin compartir vértices → rechazado desde 170 000 (900 000 vértices × 3 > 2 M); sin el tope pasa en 4,4 s. Con vértices compartidos (lo normal en FEA) entra (calculado: 150 000 × 4 y 300 000 × 4). Por eso es Should y M1 no: acá hay salida, una receta con la malla embebida no la tiene.
- **S4 · Textos.** `ui/pagina_firmantes.py:22` dice «un agente no pasa por acá»: vale para las herramientas, no para `execute_code`. `docs/brechas_mcp.md` sigue sin la razón (sí está en `docs/plugins/README.md:110`).

### Fuera del diff (fila nueva, no se arregla acá)
- Una spline con muchos puntos pide memoria al cuadrado: 1000 puntos → 403 MB, 2000 → 1,6 GB (1,9 s), medido en `sketch_from_spec`; 4000 serían ~6,4 GB (extrapolado, no corrido en esta PC); 600 000 → falla cerrado («Unable to allocate 65.5 TiB», 4,9 s). Sin ubicar la línea. Vale para un agente y para un trazo calcado.
- Cualquier herramienta que guarda en una ruta (`get_import_report save_to` + `overwrite`) puede pisar `plugins_firmantes.json`: un archivo roto «no confía en nadie» (falla cerrado; por lectura).

### No verificado
- Tests de la copia: `test_p579_firmantes_ui`, `test_p516_firma_whl`, `test_p76_boceto_envuelto`, `test_b1304_permisos_herramientas` y `test_doc_agentes` → 94 verdes, 5 rojos de enlaces de `test_doc_agentes` (probable efecto de la copia parcial, sin confirmar). `ruff` limpio solo en los 10 archivos tocados. Sin correr: `tests_afectados.py --correr`, Linux, macOS.
- MCP y puente en vivo: solo por lectura. S1 y S2 desde un plugin aislado real: por lectura (`sdk_proceso.py:862-879`).
- La pantalla en la ventana real (regla 20) y la lista de control de `protocolo_ux.md`.
