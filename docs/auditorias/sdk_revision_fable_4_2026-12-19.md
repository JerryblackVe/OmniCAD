# Cuarta revisión de seguridad del SDK — 2026-12-19 (`main` local en `478fd592`)

Solo lectura: no se editó código ni hubo commit o push. Lo único escrito es este archivo y su fila en `docs/README.md`.
Revisado: `git diff 909d8d6a..478fd592` en `sdk*.py`, `api/permisos_plugin.py`, `api/herramientas_plugins.py`, `api/herramientas_inferencia.py`, `api/herramientas_construccion.py` (lienzo), `timeline/operaciones.py` (B-1310), `ui/visor3d.py`, `ui/vista_plugins.py` y sus tests. Revisiones anteriores: `sdk_revision_fable_2…` y `…_3_fabrica_2026-12-18.md`.

**Veredicto: Ship. Ningún Must fix.** Con la escala de las revisiones 2 y 3 (Must = cruzar un permiso o colgar sin tope) nada bloquea: no hay fuga nueva entre documentos ni entre plugins, ni herramienta fuera de su permiso. **S1 va primero en la cola**: son 3 líneas y conviene que entren antes de subir, pero no cambia la línea de base (atender a un plugin ya podía durar 300 s por llamada, `TOPE_ATENDER`, aceptado en la revisión 2). **B-1310 sigue Parcial** (S2). Quedan 3 Should más y 8 Nice.

## Cómo se comprobó

- Windows 11, `clon/.venv/Scripts/python.exe`, guiones en la carpeta temporal de la sesión (nada en el repo).
- Tests, de a uno: `test_b1310_clase_sombra` 14, `test_b1323_cola_en_bytes` 3, `test_b1325_datos_crudos_del_hijo` 8, `test_p573_anotaciones` 13, `test_p179_lienzo_calibrar` 5, `test_b1304_permisos_herramientas` 25, `test_sdk_firmas` 8, `test_doc_agentes` 38, `test_b1315…` 9, y los vecinos de la cola: `test_b1266…` 5, `test_b1307…` 6, `test_b1308…` 3, `test_b1313…` 2, `test_b1314…` 9, `test_sdk_aislado_hostil` 5. **Todos verdes.** `ruff check` de los 5 archivos tocados: limpio.
- **Linux** (servidor de Oracle, Ubuntu): copia de `item/B-1323` (`eb6c47cb`, trae B-1310, B-1325, B-1324 y B-1323) en `/tmp`, con turno: `test_b1311_nieto_huerfano` + `test_b1323_cola_en_bytes` → **5 verdes**; la copia se borró. El test nuevo de B-1324 relanza con un nieto vivo y comprueba que muere. En Windows esos 2 tests se saltean. No es el árbol de `478fd592`: su `sdk_proceso.py` difiere solo en las 6 líneas de P-573 (`mostrar` con `fija` y el pedido `rayo`).
- ⚠ **No miré la ventana**: el pintado de 1 000 000 de puntos, `alfa`, `Rotulo` con letra y «Mostrar a través» son por lectura (más `test_p573…`).
- Tests cambiados: `conftest.py` (borrados pendientes, B-1342), `test_b1315…` (`TypeError` → `ErrorPlugin`, coherente con B-1325) y `test_sdk_firmas.py` (firmas nuevas). Ninguno debilitado.
- `instalador/` no cambió en el rango. **P-572** («Patrón circular» fuera de la cinta, `3276a52e`) **no está en `478fd592`**: sigue en `oracle/item/P-572`. No se revisó.
- Aviso: mis dos primeras tandas (7 corridas, 23:20) usaron el `%LOCALAPPDATA%` real y `api.Sesion()` arrancó `box_builder_pro` y `patrones_pro`; se cerraron al salir. Después usé una carpeta temporal. Control a las 23:42: ningún `sdk_anfitrion` creado después de las 23:19 (los 18 que hay son de 17:06 a 22:11) y ningún archivo de `%LOCALAPPDATA%\OmniCAD` cambiado después de esa hora.
- Cada hallazgo dice **reproducido** o **por lectura**.

## Respuestas a las preguntas

| Pregunta | Respuesta |
|---|---|
| ¿`rayo_contra_cuerpos` o `mostrar(fija=True)` filtran o escriben entre documentos o plugins? | **No.** `_CORTADORES` se indexa por `id(forma)` y guarda la forma (el id no se reusa); el rayo solo recorre los cuerpos del `doc` pedido (reproducido: documento vacío → `None` con la caché llena de otro). `mostrar` sigue con el prefijo `plugin_<id>__` puesto del lado de OmniCAD. Las dos aceptan cualquier asa de documento que el plugin ya tenga (`_estables`, `sdk_proceso.py:382`: dura lo que el documento), igual que antes: no le dan un documento que OmniCAD no le haya pasado. Lectura: otro plugin con «lee» ve los dibujos por `get_plugin_overlays` (N8, anterior). Restos: N1, N2 y N8 |
| ¿`simplify_stroke` con 100 000 puntos cuelga? | **Sí: 159 s** en una llamada (S1). Los «~2,5 s» del comentario valen solo para un trazo curvo normal (medí 0,16 s) |
| ¿`TOPE_PUNTOS` es por dibujo o por llamada? | **Por llamada**: suma todos los dibujos de la capa (`sdk_vista.py:445`). El README dice «por dibujo» (S5) |
| ¿`calibrate_canvas` guarda NaN o inf? | **No**, pero por casualidad. Sí guarda escalas absurdas (S4) |
| ¿Las 4 clasificaciones son las mínimas? | **Sí.** `ray_hit_bodies` y `simplify_stroke` en LEE (no hay nivel menor), `calibrate_canvas` en CAMBIA, `edit_canvas` en ARCHIVOS (lee una ruta, como `insert_canvas`). Detalle en N6 |
| ¿B-1310, B-1323, B-1324, B-1325 traen regresiones? | **Ninguna hallada.** Las 23 clases de operación de `plugins_de_fabrica/`, `tests/plugins_prueba/`, `ejemplos/` y las 5 ruedas instaladas pasan la lista nueva (barrido estático del cuerpo de cada clase; no cargué las ruedas), y los 3 ejemplos del README también. `_ColaMedida` cubre `put(None)`, `get_nowait` y los tests que meten mensajes a mano. Restos: S2, S3, N3 |

## Must fix

Ninguno.

## Should fix

### S1 · `simplify_stroke` · 159 s de cuelgue con «lee» — reproducido
- Dónde: `sdk_vista.py:642` y `:645-678` (Douglas-Peucker es cuadrático en el peor caso); `api/herramientas_plugins.py:178`; `sdk_proceso.py:866` (`_herramienta` corre en el hilo que atiende al plugin, sin plazo propio).
- Caso: `points = [[i, i·(−1)^i] …]` (sierra de amplitud creciente), `tolerance = 0`: cada corte pela un solo punto. Medido: 10 000 → 1,5 s; 20 000 → 5,5 s; 40 000 → 21,4 s; **100 000 por `api.llamar(s, "simplify_stroke", …)` → 159,3 s** (≈ 1,5e-8·n² s).
- Desde un plugin (por lectura): `TOPE_ATENDER` (300 s) se mira entre pedidos, no durante uno: lo nuevo es una llamada sola que no se corta y un exceso hasta unos 300 + 159 s. La línea de base (300 s) ya existía.
- Servidor MCP (por lectura): las herramientas corren en un solo ejecutor sin plazo por llamada (`servidor_mcp/servidor.py:106`, `:138`); mientras dura, las demás llamadas esperan. El plazo de `CODE_TIMEOUT` es solo de `execute_code`.
- Arreglo mínimo (elegir uno):
  - presupuesto de trabajo en el bucle: `trabajo += b - a` y, pasado 50 000 000, `ValueError` («trazo demasiado enredado»). Peor caso ≈ 1,5 s y el trazo normal de 100 000 sigue entrando;
  - o `TOPE_PUNTOS_TRAZO = 10000` (peor caso 1,5 s).
- Corregir el comentario «~2,5 s». Test de una línea: la sierra de 100 000 con `pytest.raises(ValueError)` en menos de 3 s.

### S2 · B-1310 · la lista cerrada no cubre los nombres que la base no trae — reproducido (manifiesto a mano)
- Dónde: `sdk_proceso.py:1059` (`hasattr(base, n) and n not in SOBREESCRIBIBLES`: lo que la base no define pasa); `timeline/documento.py:2004` (`o.boceto.objetos`), `:1436`, `:1945` (`pasos_repetidos`); `timeline/calculo_aislado.py:688` (`previa_barras`), `:736`; `api/herramientas_documento.py:189`, `:781` (`CAMPOS`).
- Caso: clase sombra con `datos = {"TIPO": "plugin_x__op", "ETIQUETA": "X", "PARAMS": {}, "boceto": 5}` → `construir_plugin` la acepta; el paso queda «ok» con su cuerpo; **`save_document` y `get_recipe` fallan** con `INTERNAL_ERROR AttributeError: 'int' object has no attribute 'objetos'`. Control sin `boceto`: guarda bien.
- También se aceptan `CAMPOS`, `previa_barras` y el método `pasos_repetidos`.
- Límite de la prueba: armé el manifiesto y puse un `metodo_op` de mentira; no usé un hijo real. `sdk_anfitrion.py:310-325` manda todo atributo no invocable de la clase, así que un plugin normal llega igual.
- Por qué no frena: es la misma consecuencia que el S1 de la revisión 2 (rompe un documento que ya puede cambiar; se sale borrando el paso).
- Arreglo mínimo: que la clase sombra solo lleve nombres de `SOBREESCRIBIBLES` más los privados del plugin (empiezan con un guion bajo), salvo los que el anfitrión busca con `getattr` (vi `_herramienta_previa` y `_textos_parametricos`; conviene un test que los liste solo). Un nombre público nuevo (`boceto`, `CAMPOS`…) → `ErrorPlugin`. Test: el caso de arriba.
- Comprobado para ese arreglo: ninguna de las 23 clases conocidas define un nombre público fuera de `SOBREESCRIBIBLES` (barrido estático), así que no rompe plugins de fábrica.
- No miré: qué puede torcer un plugin con los 15 nombres ya permitidos, salvo `MOTOR` (N4). `MEMORIZABLE` y `CALCULO_APARTE` cambian cómo calcula OmniCAD (caché de pasos y proceso aparte) y quedan sin revisar.

### S3 · B-1324 · el `killpg` del grupo viejo llega tarde y agranda N4 — por lectura (el caso del nieto vivo sí pasa en Linux)
- Dónde: `sdk_proceso.py:229-232`. Cumple el S3 anterior (lo pedí así), pero mata **al relanzar**: entre que el plugin terminó y la llamada siguiente pueden pasar horas, y `vivo()` (`:485`) ya recogió al hijo con `poll()`.
- Caso: plugin sin nietos termina solo a las 10:00; su PID queda libre. A las 15:00 otro proceso de la persona es jefe de grupo con ese número; la llamada siguiente al plugin hace `killpg(SIGKILL)` sobre ese grupo. Hace falta que el contador de PID dé la vuelta (cuánto tarda depende del sistema; no lo medí).
- `matar` (`:316`) ya anota este riesgo («el número podría ser de otro más tarde»); `lanzar` no.
- Arreglo mínimo: matar el grupo **cuando se detecta** el fin, no al relanzar: en el `finally` de `_leer` (`:461`), `if proceso is self.proceso: self.trabajo.matar(proceso)`. Así `lanzar` ya encuentra `grupo = None`.

### S4 · `calibrate_canvas` · guarda escalas absurdas; NaN e inf no entran solo por casualidad — reproducido
- Dónde: `api/herramientas_construccion.py:430-452`; `timeline/ops_insertar.py:79-86`.
- NaN e inf (no se guardan): `point_a = [nan, 0]` → escala `"nan"` → «Nombre desconocido: 'nan'» y se deshace; `[inf, 0]` → factor 0 → «El factor de escala debe ser positivo» y se deshace; `distance` NaN, inf o `"1e308*10"` → `INVALID_ARGUMENTS`. Lo frena el recálculo, no la herramienta.
- Sí se guarda: puntos a 1e-8 mm con `distance = 1000` → `factor = 1e11`, lienzo de **4e12 × 2e12 mm**; `distance = 1e-300` → lienzo de **4e-300 mm**. Encadenando llamadas la escala sigue creciendo (cuenta, no corrido).
- Arreglo mínimo: en `factor_de_calibracion`, `math.isfinite` de las dos medidas y de la escala, y el tamaño que resulta dentro del rango de una longitud (hasta 1 000 000 mm, piso 0,001 mm); si no, `ErrorOperacion`. La tarjeta de la ventana usa la misma función (`ui/comandos/insertar.py:296-298`): un solo arreglo cubre las dos.

### S5 · `TOPE_PUNTOS` · la doc dice «por dibujo» y el código es por capa; el total sube a 1 000 000 y ya no vence — reproducido
- Dónde: `sdk_vista.py:16`, `:445`; `docs/plugins/README.md:910`; `sdk.py:90` (`_TOPE_CAPAS = 20`).
- Caso: dos polilíneas de 50 000 y 2 puntos en una llamada → «Demasiados puntos: hasta 50000». 20 capas `fija=True` de 50 000 puntos → aceptadas (1 000 000 puntos, antes 400 000) y **siguen tras cambiar el diseño**.
- No medí el pintado de 1 000 000 de puntos en la ventana.
- Arreglo mínimo: README «por capa (por llamada a `mostrar`)». Si el pintado no aguanta, un tope de puntos por plugin y documento.

## Nice

- **N1 · `_CORTADORES` se vacía entero al pasar de 16** (reproducido, solo con cajas): con 17 cuerpos cada rayo rehace cortadores (200 rayos: 94 ms con 16 cuerpos, 222 ms con 17); con piezas complejas será más. Además retiene hasta 16 formas de documentos ya cerrados. `sdk_vista.py:704`. Sugerencia: echar solo las formas que ya no están en `doc`, o un tope mayor con orden de uso.
- **N2 · las capas fijas sobreviven al plugin** (por lectura): `quitar_capas` solo corre al recargar (`ui/recarga_plugins.py:28`) y con «✕ Quitar dibujos». Al desactivar o desinstalar un plugin, sus capas fijas quedan hasta cerrar el documento. Sugerencia: `quitar_capas(doc, f"plugin_{id}__")` ahí también.
- **N3 · B-1323 cuenta bytes del cable, no memoria** (por lectura): un JSON de listas vacías `[[],[],…]` ocupa bastante más ya decodificado que en el cable (cuenta gruesa: unas 20 veces; no medido), y un solo mensaje de 64 MiB se decodifica antes de mirar el tope. Mejora el caso anterior (4 GiB de cable). `str(texto)[:4000]` (`:452`) arma antes el texto entero de un `log` que no sea texto: aceptar solo `str`.
- **N4 · `MOTOR` de otro plugin** (por lectura; reproducido solo que la clase se acepta): una rueda puede declarar `OperacionMotor` con `MOTOR = ("otro_omplugin", "tarea")` y correr la tarea de un plugin nativo ajeno sin `requiere` (`sdk_motor.py:175`, `:202`). Es anterior a este diff; B-1310 lo deja en la lista. Decisión de producto: exigir `requiere` o el mismo autor.
- **N5 · el texto de un `Rotulo` va a `QLabel` sin `setTextFormat(Qt.PlainText)`** (por lectura): Qt lo trata como HTML si lo parece (`ui/visor3d.py:1901`, `ui/vista_plugins.py:93`). Es anterior; con `letra` de hasta 96 px y `fondo` libre un cartel de pantalla se parece más a la interfaz. Los colores y el QSS nuevos sí están cerrados (reproducido: `"#123456; }"`, `"red"`, lista, NaN y `letra = 7` se rechazan).
- **N6 · `edit_canvas` pide «archivos» también para cambiar solo «Mostrar a través»** (por lectura): es lo seguro. `"image"` no está en `_PARAMETROS_DE_ARCHIVO` (`sdk_proceso.py:46`), así que el aviso estático de `sdk_permisos.py:36` no ve ese parámetro; sí ve el nombre de la herramienta.
- **N7 · `rayo_contra_cuerpos` mira también los cuerpos ocultos** (lo dice su docstring): un trazo «sobre lo que hay bajo el cursor» puede apoyarse en algo que no se ve. Es de uso, no de seguridad.
- **N8 · `get_plugin_overlays` (LEE) devuelve los dibujos de todos los plugins** (por lectura, `api/herramientas_plugins.py:151-154`): puntos y textos de las capas de otro plugin. Es anterior y lo mismo se ve en una captura de la vista (`capture_viewport` también está en LEE), pero con `fija=True` las anotaciones de otro plugin quedan legibles toda la sesión. No lo clasifico como M2 de la revisión 2: no son datos guardados del plugin sino lo que está pintado. Sugerencia: a un plugin, solo sus capas.

## Qué queda igual

- B-1323 y B-1325 cierran su hallazgo (S2 y S4 de la revisión 2): cola con tope en bytes, `log` recortado del lado de OmniCAD, `_dec`, `_clase_sombra` y `pistas` devuelven `ErrorPlugin`.
- B-1310: cerradas las 4 evasiones originales (método vedado, `calcular`, malla falsa, superficie inválida); abierta la de S2.
- Sin tocar: S5 de la revisión 2 (derivación adentro de `insertar_diseno`) y N1 a N8.
