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
