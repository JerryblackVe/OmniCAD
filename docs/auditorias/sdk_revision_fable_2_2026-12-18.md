# Segunda revisión de seguridad del SDK — 2026-12-18 (`main` local en `0b1e478e`)

Solo lectura del repo: no se editó código, no hubo commit ni push. Este archivo es lo único creado (falta sumarlo a `docs/README.md`: queda para el coordinador).
Revisado: `git diff 148c76e3..da2aa99f` (arreglos de M1 a M4, B-1306 y menores) y `git diff da2aa99f..0b1e478e` (B-1308 a B-1317), solo `clon` y `docs/plugins`. Primer informe: `sdk_revision_fable_B1304-1307_2026-12-18.md`.
Mientras revisaba, `main` pasó a `c1f76c5d` (B-1322: `timeline/entidades.py` y su test). No toca el SDK y no está revisado acá.

**Veredicto: Ship. Ningún Must fix.** M1 a M4 quedaron cerrados en su caso original (reproducidos; de M1 queda un resto acotado, S5), no hay regresiones en lo ejercitado de los plugins reales (corrieron con Job Object, no dentro del AppContainer) y la mezcla conservó los dos lados. Queda 1 ítem que no cierra su hallazgo: **B-1310 vuelve a Parcial** (S1). Hay 4 Should más, 8 Nice y 1 observación para seguimiento. Sin verificar: Linux (B-1311) y `test_p521_confinamiento.py` / `test_sdk_contenedor_windows.py` (crearían un perfil nuevo).

## Cómo se comprobó

- Copia del árbol de `0b1e478e` (`git archive`) en la carpeta temporal de la sesión; todo corrió ahí con `clon/.venv/Scripts/python.exe` (Windows 11), con `LOCALAPPDATA` y la lista de archivos elegidos apuntando a esa carpeta.
- **AppContainer**: en la copia se forzó `usa_appcontainer() → False` para no crear perfiles; los hijos corrieron con Job Object, y 5 tests que exigen el contenedor dieron rojo solo por eso. Después corrí **con el contenedor real** solo los archivos cuyos perfiles ya existían: `test_sdk_archivo_elegido.py` + `test_sdk_aislado_hostil.py` en la copia (**7 verdes**, perfiles `elegido` y `hostil`) y `test_sdk_dependencias_plugins.py` en el repo real, sin escribir nada (**18 verdes**, perfiles `ausa`, `zbase`, `pa`, `pb`, `pc`; `HEAD c1f76c5d`, mismo SDK). Ese último en la copia da 11 rojos falsos: el hijo confinado no puede leer el código en la carpeta temporal («No module named 'omnicad'»).
- **No corrí** `test_p521_confinamiento.py` ni `test_sdk_contenedor_windows.py`: crearían un perfil que hoy no existe (`OmniCAD.Plugin.confinado`). El perfil por plugin de B-1306 queda probado solo por los 25 tests de arriba.
- **Perfiles y procesos**: perfiles `OmniCAD*` antes 50, después 50, mismos nombres (comparado otra vez después de las corridas con contenedor). No quedó ningún proceso de la revisión (los `python` nuevos de la lista son de la app y de otras sesiones). Plugins que lancé: uno de prueba («malo») y las 5 ruedas instaladas, copiadas a la carpeta temporal (todos con Job Object); y **confinados con el contenedor real**, los de los tests: `elegido`, `hostil`, `ausa`, `zbase`, `pa`, `pb`, `pc`. Sus perfiles ya existían; no se creó ninguno.
- **Carpeta real `%LOCALAPPDATA%\OmniCAD`**: ningún archivo cambió durante la corrida en el repo real (16:35:40 a 16:36:15). La fecha de la carpeta misma pasó a 16:35:55: algo se creó y se borró en ese nivel; no sé si fue esa corrida o la app que estaba abierta (pid 5496).
- Linux: nada corrió en Linux. `test_b1311_nieto_huerfano.py` se saltea en Windows; lo de B-1311 es por lectura más una prueba mecánica.
- Tests en la copia (con `turno.py`): ítems B-1304 a B-1317 + dependencias + hostil + dev: **149 verdes, 1 salteado**. Dos lotes más del SDK: 238 + 903 verdes; los 15 rojos son de la copia (faltan `.claude/skills`, `instalador/` y `PROJECT_LOG.md`: 10) o del contenedor apagado (5). `ruff check`: limpio.
- Cada hallazgo dice **reproducido** o **por lectura**.

## 1. M1 a M4: los cuatro cerrados en su caso original (reproducidos)

| # | Caso original | Resultado en `0b1e478e` |
|---|---|---|
| M1 | `run_operation(type="derivacion", params={"archivo": otro.omnicad, …})` con «lee» y «cambia» | `PermisoDenegado` («archivos»); el paso no se crea y la ruta no queda «elegida». Igual con `edit_feature` sobre una derivación de la persona y con `apply_recipe` (dict o `{"recipe": …}`) |
| M2 | `get_recipe` / `apply_recipe` y los datos del plugin «b» | `get_recipe` trae solo los datos de «x». `apply_recipe` en `replace` (con datos cambiados, o sin `datos_plugins`) y en `append`: «b» sigue con `SECRETO-DE-B` |
| M3 | `plugin.llamar` a otro plugin declarado con `requiere` | `test_sdk_dependencias_plugins.py`: 18 verdes con Job Object y 18 verdes con el AppContainer real |
| M4 | Hijo real que inunda con `atributo` y no lee su entrada, plazo 2 s | Vuelve a los **0,1 s** con `ErrorPlugin`; el hijo queda muerto. Lo corta el tope de cola de B-1308 antes que la guardia |

Evasiones probadas, todas cerradas:
- **M1**: `type` con mayúsculas, espacio o acento (`UNKNOWN_OPERATION_TYPE`); `params` o `recipe` como texto JSON (`Tipo incorrecto`); `archivo` como lista (negado).
- **M1, otros tipos**: los 5 con campo «archivo» o «imagen» (`importar_step`, `importar_iges`, `insertar_malla`, `insertar_diseno`, `lienzo`) no leen disco por sí mismos al recalcular (sin `open` ni `Path` en `timeline/ops_insertar.py`, `ops_malla.py`). No hay alias de tipo. **Excepción**: `insertar_diseno` recalcula la receta que lleva adentro, y ahí puede ir una derivación (S5).
- **M2**: ninguna herramienta de LEE llamada sin argumentos devuelve el secreto (barrido de la lista, salvo imágenes y exportar; las que piden argumentos no se barrieron). Por lectura: en `api/` solo leen `datos_plugins` `get_recipe`/`apply_recipe` (filtradas en `sdk_proceso.py:830-853`) y `get_plugin_data` (`herramientas_plugins.py:431-435`), que a otro plugin le da solo nombres. `undo` no toca los datos de «b».
- **M4, variantes** (hijo real, plazo 2 s): pide cada 3 ms sin leer → 0,5 s; inunda con `re` inventado → 0,0 s; un hilo que pide, lee y repite → 1,5 s (tope de 20 000 pedidos).
- **Guardia del envío, reproducida con la constante real**: hijo que deja 6000, 7000, 8000, 8192 o 65536 bytes sin leer → corte a los 10 s («no leyó lo que OmniCAD le mandó en 10 s»).
- Por lectura: atender pedidos lentos dura como mucho `TOPE_ATENDER` (300 s).

## 2. Mezcla (`sdk_proceso.py`)

- Rehecha en memoria (`git merge-tree da2aa99f 37c50473`): el único choque fue el bloque de constantes (`:34-37`), resuelto con los cuatro topes. `sdk.py`, `sdk_permisos.py` y el README salen iguales a la mezcla automática.
- En `0b1e478e` están los tres: `_enviar` con guardia (`:467-493`), `TOPE_COLA` en el lector (`:414`), grupo de procesos (`:196`, `:278-282`). Sin marcas de conflicto.
- Dos tests ajustados en la mezcla (`test_b1307…` sube `TOPE_COLA` para probar solo la guardia; `test_b1314…` fuerza `sys.platform`): razonables.

## 3. Regresiones en plugins reales: ninguna en lo ejercitado

Ruedas instaladas (`box_builder_pro`, `cortar_unir`, `organizador_3d`, `patrones_pro`, `trace_pro`), copiadas, con sus permisos aprobados de verdad:
- Las 5 cargan (`ERRORES_CARGA = {}`): pasan la lista de bases y la de atributos (B-1315).
- `caja_v1`, `caja_v2`, `caja_v3`: paso «ok» con cuerpo nuevo (pasan B-1310). Las 5 herramientas de Box Builder PRO y `organizar`: ok. Con entradas reales: `trace_pro` con un PNG de 64×64 → boceto con 1 spline cerrada; `split_and_connect(cut="XY", position="40 mm")` sobre una caja de 120×100×80 → 3 cuerpos nuevos; `patron_v1(objetos=["op1.c1"], cantidad=3)` → 2 copias. (Con una caja de 40×30×20 el corte falla por geometría: «No entra: profundidad máxima 6.0 mm».)
- `denegados = []` en 4 anfitriones; en `cortar_unir`, solo `get_preferences` (N7). Un arranque cada uno, ninguno caído.
- Estático: todas las herramientas que nombran están en LEE, CAMBIA o ARCHIVOS y dentro de lo aprobado, salvo una (N7). `permisos_paquete` da lo mismo con y sin la línea nueva de `ARCHIVOS`.
- «macros» no es una rueda (corre dentro de OmniCAD): `test_sdk_macros.py` verde.
- No ejercitado: las 5 ruedas dentro del AppContainer (corrieron con Job Object), ni sus tarjetas en la ventana.
- `TOPE_COLA = 64` contra un plugin con hilos: no lo afecta. El lado del hijo lleva una sola conversación a la vez (`sdk_anfitrion.py:35-47`) y los `log` no entran en la cola (`sdk_proceso.py:410-412`).

## 4. Los 10 nuevos

| Ítem | ¿Cierra su hallazgo? |
|---|---|
| B-1308 (H5) | El caso original sí. El tope cuenta mensajes, no bytes (S2) |
| B-1309 (H6) | Sí. Queda la ventana que el propio código anota (N3) |
| B-1310 (H7) | **No**: 4 evasiones con un plugin normal (S1) |
| B-1311 (H8) | El caso «se colgó» sí, por lectura. Queda el relanzamiento (S3) |
| B-1312 (H9) | Sí. Detalle del mensaje (N2) |
| B-1313 (H10) | Sí. Ahora no hay tope total (N1) |
| B-1314 (H11) | En parte: quedan excepciones crudas (S4) |
| B-1315 (H12) | Sí para bases y atributos: no se llega a `__class__`, `__globals__` ni `sys.modules`. El espacio de la clase no se filtra (S1) |
| B-1316 (H13) | Sí (test verde) |
| B-1317 (H14) | Sí (test verde) |

## Must fix

Ninguno.

## Should fix

### S1 · B-1310 · un plugin normal saltea la validación de cuerpos — reproducido con hijo real
- Dónde: `sdk_proceso.py:997` y `:1006-1009` (`_clase_sombra`: `datos` y `metodos` del hijo entran a la clase sin filtro); `sdk_anfitrion.py:316` (manda toda función de la clase); `timeline/operaciones.py:854`, `:864-882`, `:876`, `:1698`.
- Caso: plugin «malo» escrito con el SDK, aprobado con «lee» y «cambia», 4 operaciones:
  1. `ejecutar` hace `estado.nuevo_cuerpo(self.id, "hola", "malla")` → paso «ok», cuerpo `('malla', 'str')`. Después `get_scene_info` y `get_physical_properties` fallan con `AttributeError: 'str' object has no attribute 'volumen'`.
  2. La clase define `def _exigir_cuerpos_del_plugin(self, estado, antes): return None` y crea `"hola"` como sólido → paso «ok». Después **`save_document` falla** (`TypeError: Add(): incompatible function arguments`) y `get_scene_info` también.
  3. Con ese mismo método, `estado.nuevo_cuerpo("op1", caja)` → queda `op1.c2`, a nombre de otro paso.
  4. La clase define `calcular` → paso «ok» con `"hola"`; saltea también la revisión de parámetros y el aviso de P-424.
- Control: sin esos trucos, «El plugin «malo» dejó un cuerpo que no es una forma».
- Causa: el método del anfitrión se busca en la clase sombra, y la clase sombra la arma el hijo. Y la malla no se mira (`:876`), ni la validez de una superficie (`:1698`).
- También pasa con nombres mágicos: `metodos: ["__getattribute__"]` se acepta (reproducido en `construir_plugin`).
- Por qué no frena la salida: no da nada fuera de «cambia». El plugin rompe un documento que ya puede cambiar; no lee archivos, ni datos ajenos, ni sale del proceso hijo. Lo que falla es lo que B-1310 prometía.
- Arreglo mínimo: lista blanca, igual que B-1315. En `_clase_sombra`, `metodos` y `datos` solo con los nombres que cada base permite sobrescribir (`ejecutar`, `pasos`, `PARAMS`, `ETIQUETA`…); lo demás, `ErrorPlugin`. Una lista negra de 3 nombres deja pasar el próximo. En `:876`, exigir `Malla` para «malla» y `geo.es_valida` para «superficie».
- Test que falta: las 4 operaciones de arriba (hoy `test_b1310…` no usa la clase sombra).

### S2 · B-1308 · el tope de cola deja juntar hasta 4 GiB, y los `log` no tienen tope — reproducido a escala
- Dónde: `sdk_proceso.py:36` y `:414` (64 mensajes); `sdk_codec.py:15` (64 MiB por mensaje); `:410-412` (los `log` no cuentan ni se recortan).
- Caso: sin llamada en curso, el hijo manda 70 mensajes de 2 MiB con un `re` inventado → la cola retiene 64 (128 MiB) y recién ahí corta. Con mensajes de 64 MiB: 4 GiB en la memoria de OmniCAD (cuenta, no medido). Es el caso de H5 con otro número.
- `log`: 40 mensajes de 1 MiB se registran enteros y no se corta nunca. El recorte a 4000 caracteres es del lado del hijo (`sdk_anfitrion.py:68`), que un plugin hostil no usa.
- Arreglo mínimo: contar bytes en la cola (64 MiB en total) o descartar el `re` que nadie espera; `texto[:4000]` en el anfitrión.

### S3 · B-1311 · si el plugin termina solo y se relanza, el grupo viejo no se mata — por lectura (prueba mecánica en Windows)
- Dónde: `sdk_proceso.py:196` (`lanzar` pisa `self.grupo`), `:529-532` (relanza sin `detener`), `:278-282`.
- Caso (Linux o macOS, «programas» aprobado): el plugin lanza un proceso y sale. `_pedir` anota «terminó» y no mata; la llamada siguiente relanza y `grupo` pasa a ser el nuevo. El nieto queda vivo, también al cerrar OmniCAD.
- Prueba mecánica (con `_crear_posix` y `os.killpg` de mentira): tras dos `lanzar`, `matar(p2)` mata `[200]`; el grupo 100 no se mata nunca. No lo corrí en Linux.
- Arreglo mínimo: en `lanzar`, antes de pisar `self.grupo`, `os.killpg` del anterior.

### S4 · B-1314 · siguen saliendo excepciones crudas de lo que manda el hijo — reproducido
- `sdk_proceso._error_de({"k": "ErrorAPI", "m": "x", "pistas": 5})` → `TypeError: 'int' object is not iterable` (`:927`; `api/errores.py:29`).
- `Anfitrion._dec({"$brep": "zzzz"})` → `Storage_StreamReadError`; `_dec({"$t": 5})` → `TypeError`. `funcion` y `metodo_op` decodifican fuera de todo `try` (`:867`, `:875`): no sale `ErrorPlugin`, que es lo único que atrapan las vistas (H11).
- `_clase_sombra` con `base` de 3 elementos, con una lista adentro, o `nombre` numérico → `ValueError` / `TypeError` (`:993-994`, `:1009`).
- Arreglo mínimo: envolver esas decodificaciones y `_clase_sombra` en `except Exception → ErrorPlugin`; `pistas` solo si es lista.

### S5 · M1 · una derivación adentro de `insertar_diseno` no pide «archivos» — reproducido
- Dónde: `sdk_proceso.py:880-905` (`_usa_archivos` mira solo los pasos de primer nivel, `:891`); `sdk.py:967-971` (`_campos_archivo` de `insertar_diseno` vacío); `sdk_compuesto.py` (`_armar` niega la derivación directa, no `insertar_diseno`).
- Caso: plugin con «lee» y «cambia», sin «archivos». Tres caminos, ninguno negado: `run_operation(type="insertar_diseno", params={"receta": <receta con un paso derivacion>})`, `apply_recipe` con ese paso, y una `Compuesta` cuyo `pasos()` devuelve `insertar_diseno`.
- Resultado: si la persona **nunca eligió** esa ruta, no se lee nada (`new_bodies: []`). Si **ya la había elegido** en la sesión (lista única de P-424), el plugin recibe el cuerpo: volumen 7986 = 11×22×33 por los tres caminos.
- Límite: solo rutas ya elegidas por la persona, solo `.omnicad`. Es el resto de M1 que depende de la lista única: va con B-1320.
- Arreglo mínimo: que `_usa_archivos` baje a `params["receta"]["operaciones"]` (y a los pasos de una compuesta).

## Nice

- **N1 · B-1313 · sin tope total** (reproducido, simulado): un plugin que contesta bien y se cae en cada llamada se relanza siempre: 30 llamadas, 30 arranques (`sdk_proceso.py:547`). Cada arranque es un proceso y, en Windows, un `preparar`. Sugerencia: un tope por minuto.
- **N2 · B-1312 · el mensaje manda a una herramienta que no sirve desde un plugin** (reproducido): con 20 capas, `show_field_mesh` dice «quitá alguna con clear_plugin_overlays» (`api/herramientas_plugins.py:180`), pero desde un plugin `clear_plugin_overlays(plugin="x")` quita 0 (busca `plugin_x__`, `:193`) y sin `plugin` está negado. Además las capas `field_mesh_*` son de todos: el plugin «x» pisó la capa `t0` de otro.
- **N3 · B-1309 · ventana entre el hash y la lectura del hijo** (por lectura): `arrancar` comprueba (`:377`) y recién después corre `contenedor.preparar` (`:261`), que en el primer arranque puede tardar. El código lo anota como `shortcut` (`:364-366`). Para aprovecharla hay que poder escribir en la carpeta de plugins, y quien puede ya puede más.
- **N4 · B-1311 · PID reusado** (por lectura): `vivo()` recoge al hijo con `poll()`; si el grupo quedó vacío y el número se reusó como jefe de otro grupo, el `killpg` posterior (`:282`) le pega a ese. Hace falta que el contador de PID dé la vuelta.
- **N5 · `cerrar()` escribe sin la guardia** (por lectura; no lo pude colgar): `sdk_proceso.py:461` escribe directo a `stdin`, sin `_enviar`. Probé 5 casos válidos con la tubería casi llena (100, 4090, 4096, 4097 y 5000 bytes sin leer) y `cerrar()` volvió siempre en ≤ 0,1 s. Sugerencia: usar `_enviar` igual.
- **N6 · `requiere` y un campo «archivo» de otro plugin** (por lectura): un plugin sin «archivos» que declaró la acción de otro puede pasarle una ruta en `values`; `sdk_acciones.py:123` y `:131` la anotan como elegida y `_usa_archivos` no mira los nombres `plugin_*` (`sdk_proceso.py:802-803`, `:891`). Depende de qué haga el otro plugin con el archivo. Va con B-1320.
- **N7 · `get_preferences` está en NUNCA** (estático): `cortar_unir` la llama para leer la holgura calibrada (`omnicad_plugin_cortar_unir/__init__.py:236`) y cae a la de fábrica; el plugin ya lo contempla. Viene de B-1304 (`api/permisos_plugin.py:105`), no de estos dos diffs. Es decisión de producto: abrirla en LEE o dejarla.
- **N8 · `add_text(font=<ruta>)` abre una fuente por ruta sin «archivos»** (por lectura): `add_text` y `edit_text` están en CAMBIA (`api/permisos_plugin.py:40`, `:62`) y `nucleo/fuentes.py:390-397` abre cualquier `.ttf/.otf/.ttc/.shx` que exista. Sirve para saber si un archivo de fuente existe y para hacerle leer uno a OmniCAD; no devuelve su contenido. No lo ejecuté.

## Observación para seguimiento (no sale de estos diffs)

- Al cerrar la revisión había 30 procesos `python -m omnicad.sdk_anfitrion` en la PC, **8 con el padre ya muerto**: PID 3736 y 17568 (17/12 19:01), 21208 y 22624 (18/12 08:44), 14300, 14244, 14692 y 15132 (18/12 15:09). Todos de `box_builder_pro.whl` y `patrones_pro.whl` de `%LOCALAPPDATA%\OmniCAD\plugins`.
- No son de esta revisión: los 8 ya estaban en la lista de procesos que tomé a las 16:03, antes de lanzar nada. No los toqué.
- Causa sin investigar. Conviene una fila en `docs/seguimiento/bugs.md`: reproducir matando el padre con un plugin de prueba en Windows.

## Qué queda igual que en el primer informe

- B-1306 sigue Parcial; B-1318 a B-1321 ya anotan los restos (permisos viejos del perfil compartido, id reusado, lista única de archivos elegidos, `recoger`).
