# Revisión de seguridad de B-1304 a B-1307 — 2026-12-18 (merge `148c76e3`)

Solo lectura del repo: no se editó código, no hubo commit ni push. Este archivo es lo único creado.
Diff revisado: `git diff 32a8ab58..148c76e3 -- clon/ docs/plugins`. Hallazgos originales: `docs/auditorias/sdk_2026-12-18.md` (H1 a H4).

**Veredicto: no Ship. Arreglar 4 primero (M1 a M4).** B-1305 cierra el hallazgo para plugins; le queda un resto menor (S7). B-1304 y B-1307 cierran el caso original pero dejan un camino de evasión reproducido. B-1306 sigue Parcial.

## Cómo se comprobó

- Copia del árbol de `148c76e3` (`git archive`) en la carpeta temporal de la sesión; las pruebas y las repros corrieron ahí con `clon/.venv/Scripts/python.exe` (Windows 11), no en el repo.
- «Sin el arreglo»: en la copia se volvió cada archivo a `32a8ab58` y se corrieron los tests del ítem.
- Las repros llaman `Anfitrion._herramienta` igual que `tests/test_b1304_permisos_herramientas.py` (`_llamar`), o `Anfitrion._pedir` con un proceso hijo real.
- Cada hallazgo dice si está **reproducido** o es **por lectura**.
- Límite del barrido de B-1304: las 392 herramientas de LEE y CAMBIA se miraron por nombre de parámetro y por el cuerpo de cada función, no por todo lo que esa función llama. Puede quedar otra puerta más adentro.

| Ítem | Tests del ítem con el arreglo | Sin el arreglo | ¿Cierra el hallazgo original? |
|---|---|---|---|
| B-1304 (H1) | 16 verdes | 11 rojos (`sdk_proceso.py` viejo) | Los casos nombrados sí. Quedan 2 puertas (M1, M2) y una regresión (M3) |
| B-1305 (H2) | 13 verdes | 13 rojos (`herramientas_dev.py` viejo) | Sí para plugins (`run_checks` es NUNCA). La validación deja pasar `@archivo` (S7) |
| B-1306 (H3) | 13 verdes | 13 rojos (contenedor, `sdk.py` y `sdk_acciones.py` viejos) | Por lectura sí para plugins Python; sin prueba real, y con S1 a S3 |
| B-1307 (H4) | 4 verdes | 3 rojos (`sdk_proceso.py` viejo) | El giro infinito sí. Queda el bloqueo al escribir (M4) |

## Must fix

### M1 · B-1304 · `run_operation` lee cualquier `.omnicad` sin «archivos» — reproducido (`edit_feature`: misma causa, por lectura)
- Dónde: `api/permisos_plugin.py:75` (`run_operation` en CAMBIA) y `:62` (`edit_feature`); `api/herramientas_avanzado.py:582`; `api/herramientas_documento.py:876`; `sdk.py:962-974` (`_campos_archivo`, `_permitir_archivos`); `timeline/ops_derivacion.py:19-30,76-106`.
- Caso: plugin aprobado con «lee» y «cambia», sin «archivos».
  `sdk.llamar(sesion, "run_operation", {"type": "derivacion", "params": {"archivo": "C:/Users/x/otro.omnicad", "cuerpos": ["op1.c1"]}})`.
- Resultado: `status: ok`, `new_bodies: ['op1.c1']`; después `get_physical_properties` devuelve el cuerpo del otro proyecto (caja 11×22×33, volumen 7986). En la misma corrida `insert_derive` sí se negó con `PermisoDenegado`.
- Causa: `run_operation` llama `_permitir_archivos`, que anota la ruta en la lista de archivos «elegidos por la persona» (P-424) y la operación la lee en cada recálculo. Es el caso de H1 «`insert_derive(source_path)` lee cualquier `.omnicad`», por otra puerta.
- Además (por lectura): la misma línea deja «elegida» cualquier ruta en un campo «archivo» de una operación de plugin (`plugin_<id>__<op>`); la lista es una sola para todos.
- Arreglo mínimo: en `Anfitrion._herramienta`, para `run_operation`, `edit_feature` y `apply_recipe`, exigir «archivos» si el tipo tiene campos de archivo (`sdk._campos_archivo(tipo)`); y no llamar `_permitir_archivos` cuando quien llama es un plugin.
- Test que falta: el de arriba, con `PermisoDenegado`.

### M2 · B-1304 · `get_recipe` y `apply_recipe` leen y pisan los datos de otro plugin — reproducido
- Dónde: `api/permisos_plugin.py:25` (`get_recipe` en LEE), `:40` (`apply_recipe` en CAMBIA); `api/herramientas_avanzado.py:642-654,692-739`.
- Caso: el plugin «b» guardó `{"licencia": "SECRETO-DE-B"}` (`set_plugin_data`). El plugin «x» tiene «lee» y «cambia», sin «datos».
- Resultado: `get_plugin_data(plugin="b")` se niega, pero `get_recipe` devuelve `datos_plugins: {'b': {'documento': {'licencia': 'SECRETO-DE-B'}}}`. Con `apply_recipe(mode="replace")` y la receta cambiada, `get_plugin_data("b")` pasa a devolver `PISADO-POR-X`.
- H1 nombraba esto mismo («`get_plugin_data(plugin="b")` los lee sin «datos»… `set_plugin_data` los pisa»). Leer alcanza con «lee».
- Arreglo mínimo: cuando llama un plugin, `get_recipe` quita de `datos_plugins` lo que no es suyo y `apply_recipe` conserva lo ajeno que ya tenía el documento.

### M3 · B-1304 · regresión: `plugin.llamar` a otro plugin quedó negado en los plugins aislados — reproducido
- Dónde: `sdk_proceso.py:730-733`; `api/permisos_plugin.py:118-120`; función afectada `sdk.py:1727-1741` (SDK 1.34, README `docs/plugins/README.md:400-412`).
- Causa: las herramientas `plugin_<id>__<nombre>` no están en ninguna lista, así que valen «nunca».
- Resultado: `tests/test_sdk_dependencias_plugins.py` da 3 rojos de 18 (`…carga_primero_lo_que_otro_necesita…`, `…una_accion_que_usa_otro_plugin_es_un_solo_deshacer`, `…un_ciclo_no_carga_a_ninguno`) con `ErrorPlugin: «plugin_zbase__doble» no se puede usar desde un plugin aislado`. Con el `sdk_proceso.py` de `32a8ab58`: 18 verdes.
- ⚠ La primera corrida dio 11 rojos; las dos siguientes, 3. No investigué los otros 8 (hipótesis sin comprobar: la primera preparación del perfil nuevo de cada plugin).
- Arreglo mínimo: en `_herramienta`, un nombre `plugin_<id>__<h>` se abre si el plugin lo declaró con `requiere` (ya hay un pedido `dependencia`), con la regla `lee`/`cambia` según `h.modifica`.
- Va junto: `test_el_catalogo_y_las_listas_coinciden…` no filtra `plugin_*`. Con un `plugin_x__y` puesto en `_CATALOGO` falla con «herramientas nuevas sin decidir… ['plugin_x__y']» (reproducido): depende de que ningún test anterior deje un plugin cargado.

### M4 · B-1307 · el plazo no corta si el plugin inunda y no lee su entrada — reproducido
- Dónde: `sdk_proceso.py:424-426` (`_enviar`: escritura que bloquea), `:517` y `:572` (`_atender` dentro del bucle), `:631-635`; también `:490` (el primer `_enviar` corre antes de armar `limite`).
- Caso: el plugin, en `ejecutar`, lanza un hilo que manda pedidos `atributo` sin parar y nunca lee su `stdin`.
- Resultado: con plazo de 2 s, a los 25 s `_pedir` seguía sin volver y `caido` era `None`. Pila del hilo: `_pedir:517 → _atender:635 → _enviar:426 (stdin.flush)`. Control: el mismo hijo leyendo su entrada corta a los 2,0 s con «no respondió en 2 s».
- Causa: OmniCAD contesta cada pedido; la tubería se llena y la escritura bloquea para siempre antes de llegar a los 20 000 pedidos. El reloj no se vuelve a mirar. Es el mismo daño que H4: el hilo que llamó no vuelve nunca.
- Por qué los tests no lo ven: `test_b1307_plugin_que_no_para.py:16-17` reemplaza `_enviar` y `_atender` por funciones vacías.
- Arreglo mínimo: un guardián por llamada (`threading.Timer` hasta `limite`) que llame `detener`; matar el proceso cierra la tubería y destraba la escritura. O escribir desde un hilo con cola acotada.
- Test que falta: el de arriba, con un proceso hijo real.

## Should fix

### S1 · B-1306 · tres tests de Windows quedaron rojos por el cambio de firma — reproducido
- `tests/test_sdk_campos.py:485` y `:498` (lambdas de 2 argumentos; ahora llegan 3) y `tests/test_sdk_contenedor_windows.py::test_si_falla_la_salida_no_queda_un_proceso_suspendido` (`anota()` recibe 4).
- Los tres dan `TypeError` en Windows. En Linux se saltean, por eso no se vieron en el servidor.

### S2 · B-1306 · nada prueba que el plugin se lance con su perfil — reproducido
- Con el `sdk_proceso.py` viejo (sin `plugin=confinar["nombre"]`, líneas `:252` y `:254`) los 13 tests de `test_b1306_perfil_por_plugin.py` siguen verdes.
- Si alguien borra esos dos argumentos, todos los plugins vuelven al perfil compartido y ningún test avisa.
- Falta además el cruce real entre dos plugins (ya anotado como Parcial). No lo corrí: deja perfiles y permisos en la PC. Receta: plugin A confinado intenta `open("..\\b\\cache.json")` y leer la rueda de B; los dos deben dar «acceso denegado».

### S3 · B-1306 · los permisos viejos del perfil compartido no se retiran — comprobado en esta PC
- Dónde: `sdk_contenedor_windows.py:178-202` (`_dar_permiso` solo suma; no hay ningún `REVOKE` en el módulo).
- Evidencia: `icacls C:\Users\<usuario>\AppData\Local\OmniCAD\plugins_trabajo\box_builder_pro` muestra «modificar» heredable para dos SID: `S-1-15-2-3428197970-…` (`OmniCAD.Plugin.box_builder_pro`) y `S-1-15-2-3789918048-…` (`OmniCAD.Motor.Nativo`, el compartido). Los nombres salen de `DeriveAppContainerSidFromAppContainerName`.
- Caso: en una instalación que ya corrió una versión anterior, un motor nativo (`.omplugin`) sigue leyendo y reescribiendo la carpeta de trabajo de cada plugin Python, su rueda y los archivos que la persona eligió antes.
- El README (`docs/plugins/README.md:1933-1937`) dice que un plugin confinado no lee lo de otro; no avisa de este resto.
- Arreglo mínimo: en `preparar(..., plugin=...)`, retirar del trabajo y de la rueda la entrada del SID compartido (una vez). O decirlo en el README.

### S4 · B-1304 · `bake_graph` abre una ruta sin «archivos» — reproducido en parte
- Dónde: `api/permisos_plugin.py:41` (CAMBIA); `api/herramientas_grafo.py:86-101`. `run_graph` sí está en ARCHIVOS.
- Caso: `bake_graph(graph="C:/…/privado.json")` con «lee» y «cambia».
- Probado: delata si el archivo existe (`FILE_NOT_FOUND` contra otro error) y sus claves de primer nivel (`Grafo inválido: Claves desconocidas en el grafo: clave.`). No probé una lectura completa.
- Por lectura: una ruta `\\servidor\recurso\x.json` hace que OmniCAD (fuera del aislamiento, sin el permiso «red») toque la red.
- Arreglo mínimo: pasar `bake_graph` a ARCHIVOS, o negar `graph` como ruta cuando llama un plugin.

### S5 · B-1304 · dos herramientas de CAMBIA tocan cosas de la persona fuera del documento — por lectura
- `manage_appearance` (`permisos_plugin.py:66`; `api/herramientas_aspecto.py:409-420`): `copy_to_mine`, `delete_mine`, `add_favorite` y `remove_favorite` escriben y borran en «Mis aspectos» y Favoritos. Sus hermanas `edit_appearance`, `define_material` y `delete_material` están en ARCHIVOS.
- `reset_overlay_style` (`permisos_plugin.py:74`; `api/herramientas_preferencias.py:178-188`): borra preferencias de la aplicación; el decorador dice «No modifica el documento». `set_preference` está en NUNCA.
- No las corrí: habrían cambiado la biblioteca y las preferencias reales de esta PC.
- Arreglo mínimo: `manage_appearance` a ARCHIVOS y `reset_overlay_style` a NUNCA.

### S6 · B-1307 · el tiempo de atender no tiene tope — por lectura
- Dónde: `sdk_proceso.py:516-518` y `:571-574` (`limite += tiempo atendido`).
- Caso: una acción con solo «lee» llama 20 000 veces una herramienta lenta (`parameter_sweep`, `get_viewport_image`). Nada de ese tiempo cuenta: el hilo que llamó queda ocupado 20 000 × lo que tarde cada una.
- Ningún pedido atendido tiene tope propio en este archivo. No medí si un plugin legítimo (un `atributo` por arista de una pieza grande) pasa de 20 000 pedidos en una llamada.
- Arreglo mínimo: un tope duro por llamada (por ejemplo 10 × `tope`) además del de pedidos.

### S7 · B-1305 · `pytest_args` acepta un archivo de argumentos `@…` — reproducido
- Dónde: `api/herramientas_dev.py:119` (la rama de rutas solo mira que el texto no empiece con `-` y resuelva dentro de `tests/`).
- Caso: `argumentos_pytest("@tests/../tests/x")` devuelve el token tal cual (también `tests/@x`). pytest 9.1.1 (el del venv) lee opciones de un `@archivo`: con `--collect-only` adentro, `pytest "@tests/../tests/zz_args.txt"` terminó en «13 tests collected» sin correr nada. Ese archivo puede traer `-p`, `-c` o una ruta de afuera.
- Alcance: hace falta poder escribir un archivo dentro de `clon/tests`, y desde un plugin `run_checks` ya está negado. Por eso no es Must.
- Arreglo mínimo: rechazar todo token que empiece con `@`.

## Nice

- **N1 · B-1304 · fuente como ruta** (por lectura): `add_text`, `edit_text` y `draw_text_3d` (CAMBIA) aceptan en `font` una ruta `.ttf`/`.otf` y preguntan si existe (`nucleo/fuentes.py:388-395`): sirve para saber si un archivo existe y, con ruta de red, toca la red.
- **N2 · B-1304 · `clear_plugin_overlays(plugin="otro")`** (CAMBIA, `api/herramientas_plugins.py:188`) borra los dibujos de otro plugin; la regla del módulo dice que «otros plugins» es NUNCA.
- **N3 · B-1304 · con solo «lee» se cambia estado visible**: `activate_component` (lo que se cree después entra en otro componente, `api/herramientas_ensamble.py:397-402`), `set_browser_visibility`, `set_clean_inspection`. No tocan archivos ni otros plugins.
- **N4 · B-1304 · `sdk_permisos.py:34-37`** sigue deduciendo «archivos» por nombre de parámetro (`_PARAMETROS_DE_ARCHIVO`), no por la lista blanca: un plugin que llama `get_bill_of_materials(csv_path=…)` no muestra «archivos» en la tarjeta y la llamada se le niega al correr.
- **N5 · B-1307 · `recoger()`** («sin esperar», `sdk_proceso.py:537-574`): con la cola inundada sigue sacando pedidos hasta el tope o 30 s. Antes era para siempre; ahora puede frenar la ventana hasta 30 s antes de detener al plugin.
- **N6 · B-1306 · un id reusado hereda** la carpeta de trabajo y los archivos elegidos del plugin anterior con ese id (el perfil sale solo del nombre, `sdk_contenedor_windows.py:118-126`).
- **N7 · B-1306 · cada plugin suma su permiso al árbol del intérprete** (`sdk_proceso.py:252`): el primer arranque de cada plugin vuelve a recorrerlo (el comentario de `sdk_contenedor_windows.py:161` habla de decenas de segundos). No lo medí.

## Lo que se buscó y está bien

- **Alias y mayúsculas (B-1304):** el portón y la llamada usan el mismo `nombre` exacto (`sdk_proceso.py:726-738`); un nombre que no está en el catálogo o en las listas se niega. `test_una_herramienta_nueva_sin_clasificar…` lo cubre.
- **Catálogo contra listas:** 515 herramientas, cada una en una sola lista (el test es frágil con un plugin cargado: ver M3).
- **Operaciones con archivo:** `importar_step`, `importar_iges`, `insertar_malla` e `insertar_diseno` exigen el contenido copiado en `run_operation` (`api/herramientas_avanzado.py:32-33,573-576`); `lienzo` guarda la imagen en el paso. Un grep de lecturas en `timeline/*.py` (`open(`, `read_text`, `read_bytes`, `proyecto.abrir`, `buscar_fuente`, `is_file`) da solo `ops_derivacion.py:30` (M1) y `ops_superficie.py:37` (fuente, N1); no seguí las llamadas hacia `nucleo/`. En `grafo/*.py` el mismo tipo de grep no da lecturas de archivo ni `eval`/`exec`.
- **`get_guide`:** el tema pasa por `[a-z0-9_]+` (`api/herramientas_avanzado.py:978-980`).
- **B-1305, `argumentos_pytest`** (salvo S7)**:** se rechazaron `-p`, `-c`, `--rootdir`, `--import-mode`, `-o`, `--co`, `--pyargs`, `-xq`, `-rfE`, `--lf=1`, `-k -p`, `-m -p`, `-k=x`, `-`, `--`, `@tests/args.txt`, `tests\..\..\x.py`, una ruta absoluta y una unión (junction) dentro de `tests/` que apunta afuera. `_correr` usa `cwd=RAIZ`, la misma base que la validación. H2 queda cerrado sobre todo porque `run_checks`, `run_bench` y `app_screenshot` están en NUNCA.
- **B-1306, nombre del perfil:** el id pasa por `[a-z][a-z0-9_]{0,23}`; el nombre mide 39 caracteres como mucho (tope de Windows: 64); solo minúsculas, así que dos ids distintos no chocan. El SID del plugin se usa en el permiso, en el lanzamiento y en la comprobación del token (`sdk_contenedor_windows.py:146-152,167,287,309`).
- **B-1307, mensajes de otro tipo:** un `re` inventado no cuenta como pedido, pero el reloj se mira en cada vuelta y corta. Los `log` no entran a la cola.

## No comprobado

- El cruce real entre dos plugins confinados en Windows (S2).
- La suite completa: corrí los tests de los 4 ítems, `test_sdk_dependencias_plugins.py`, `test_sdk_campos.py`, `test_sdk_contenedor_windows.py`, `test_p551_abrir_al_elegir.py` y 3 archivos más que usan `sdk.llamar` desde un plugin aislado (21 verdes).
- Linux y macOS: todo se corrió en Windows.

## Efectos de esta revisión en la PC

- ⚠ El pedido era solo lectura y corrí tests del proyecto que lanzan plugins confinados (`test_sdk_dependencias_plugins.py`, `test_sdk_contenedor_windows.py`). Después vi en el registro del usuario perfiles AppContainer `OmniCAD.Plugin.zbase`, `.dos`, `.trabajo` y `.cortar_unir`. No sé cuáles son previos; por el código (`_sid_de`, `preparar`) esos tests crean el perfil y suman su permiso al intérprete y al venv, pero no miré esos permisos. No borré nada.
- La copia del árbol y las repros están en la carpeta temporal de la sesión, fuera del repo.

## Filas propuestas para `docs/seguimiento/`

| Para | Qué | Sev. |
|---|---|---|
| B-1304 (reabrir) | M1, M2 y M3; después S4, S5 y N1 a N4 | Must |
| B-1307 (reabrir) | M4; después S6 y N5 | Must |
| B-1306 (sigue Parcial) | S1, S2 y S3; N6 y N7 | Should |
| B-1305 | S7 (rechazar `@`) | Should |
