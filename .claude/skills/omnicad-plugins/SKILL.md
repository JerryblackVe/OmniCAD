---
name: omnicad-plugins
description: "Hacer, empaquetar, instalar, probar y correr plugins de OmniCAD (CAD 3D paramétrico): plugins Python (.whl: herramientas, operaciones del timeline, paneles, tarjetas) y plugins nativos (.omplugin: motores EXE/ELF fuera de proceso, con Python o bibliotecas científicas incluidas, firma, GPU). Usala siempre que el pedido sea crear un plugin o complemento para OmniCAD, armar su paquete, revisar un .whl o .omplugin, correr o depurar una tarea de plugin, o 'make an OmniCAD plugin', 'pack a plugin', 'native engine for OmniCAD', 'extend OmniCAD'. NO la uses para modelar piezas (skill omnicad), para plugins de Fusion 360, Blender o Rhino, ni para arreglar el código del propio OmniCAD."
---

# Plugins de OmniCAD

Guía completa y comprobada en `docs/plugins/README.md`; ejemplos en `clon/tests/plugins_prueba/`. Esta skill es el camino corto.
Todo se hace con `omnicad` (CLI) o con las herramientas del MCP `omnicad`. Respuesta siempre `{"ok": ...}`;
en falla, `error_kind` y `pistas`.

## Lo que vos NO podés hacer (es de la persona, a propósito)

- **Autorizar** un plugin nativo y **instalar o activar** un `.whl`: solo en OmniCAD, Archivo › Administrar plugins. Pedíselo en
  una línea; no hay herramienta ni forma de saltearlo, ni la busques.
- Tocar `~/.claude`, claves privadas del publicador o paquetes que no armaste vos.
- Correr un motor sin aislamiento: en Linux, si falta, la tarea no arranca y lo dice. En Windows, si la máquina no puede aplicarlo, corre solo con el Job Object y el aviso «Sin aislamiento de red ni de archivos en Windows». Nunca hay modo sin topes.

## 1. Elegí el tipo

| Quiero... | Tipo | Ejemplo para copiar |
|---|---|---|
| Una herramienta, un paso del timeline, un panel o una preferencia en Python | **Plugin Python** `.whl` (corre dentro de OmniCAD) | `clon/tests/plugins_prueba/01_simple`, `02_dialogo`, `03_parametrica`, `04_extrusion`, `05_accion`, `06_formato`, `07_eventos`, `08_compuesta`, `09_exportar`, `10_visor_y_boceto`, `12_datos`, `13_enganches`, `14_camara`, `15_arrastre`, `16_manipuladores`, `17_selectores`, `18_interfaz` |
| Un programa propio (Rust, C++, Python incluido, ciencia con NumPy) que lee y escribe datos | **Plugin nativo** `.omplugin` (motor fuera de proceso, con límites) | `clon/tests/plugins_prueba/motor_nativo`, `clon/tests/plugins_prueba/python_externo` |

Ante la duda: Python si el código es chico y confiable; nativo si es pesado, de otro lenguaje o de otro autor.

## 2. Plugin Python (.whl)

1. Copiá el ejemplo más parecido. El ID: minúsculas, números y `_`, empieza con letra, hasta 24 caracteres, sin `__`.
   Cambialo en tres lugares: `pyproject.toml`, nombre `omnicad_plugin_<ID>.py` y prefijo `plugin_<ID>__` de cada `TIPO`.
2. Escribí el código. No importes Qt. Las bibliotecas pesadas se importan dentro de la función que las usa.
   Importá solo desde `omnicad.sdk` (`Operacion`, `aplicar_resultado`, `geo`…; sin boceto: `geo.cara_plana`, `geo.chaflan`, `geo.empalme`, 1.53), con `sdk_minimo="1.8"`; el resto
   es interno (README de plugins › «Qué puede importar un plugin»).
   Tarjeta que elige perfiles, curvas, planos, ejes, puntos o varios tipos: `sdk_minimo="1.2"` y, en `ejecutar`,
   `sdk.resolver_perfiles` / `sdk.resolver_seleccion` (README de plugins › «Selección y referencias»).
   Un campo de selección que se puede dejar vacío lleva `{"opcional": True}` (`sdk_minimo="1.3"`).
   Un campo `opciones` se ve como un mosaico de miniaturas con `"iconos": {clave: nombre de ícono o PNG}` (`sdk_minimo="1.41"`, ejemplo `23_mosaico`).
   Un panel puede devolver `sdk.Boton(texto, accion)` y `sdk.Tabla(..., al_elegir=accion)` (corren una `@plugin.accion` del plugin y el panel se recalcula solo), y un evento de puntero o teclado escribe la tarjeta abierta con `detalle["tarjeta"].escribir(campo=valor)` (`sdk_minimo="1.42"`, ejemplo `clon/tests/plugins_prueba/panel_vivo`).
   `@plugin.trabajo(nombre, titulo, campos, ayuda=…)` corre un cálculo largo en un hilo, sin el diseño: `trabajo.avance(0 a 1, texto)` dice cómo va y corta si se canceló; `get_plugin_job` / `cancel_plugin_job` lo consultan y cortan; la ventana lo muestra en la barra del timeline (`sdk_minimo="1.43"`, ejemplo `clon/tests/plugins_prueba/trabajo_largo`). Campo `"archivo"` con `"modo": "carpeta"` o `"varios"` (lista, hasta 200) y `sdk.recorrer_documentos(origen, funcion, guardar=False)` abren cada diseño en su propia sesión (`sdk_minimo="1.44"`, ejemplo `recorrer_documentos`).
   Preguntar a la persona (`sdk_minimo="1.49"`; README de plugins › «Preguntar y confirmar»; ejemplo `preguntar`): `sdk.preguntar(sesion, texto, ["Sí","No"], defecto="No")` devuelve la opción elegida o `None` si cerró el cuadro; sin persona usa lo que el agente dejó con `answer_plugin_questions`, luego `defecto`, y si no hay falla con NEEDS_ANSWER; pone siempre un `defecto` seguro.
   Usar herramientas de OTRO plugin (`sdk_minimo="1.34"`): `plugin.requiere("otro", ["herramienta"], version_minima="1.2")`
   y `plugin.llamar(sesion, "otro", "herramienta", {...})` en herramientas, acciones y paneles (README de plugins ›
   «Usar herramientas de otro plugin»). El otro tiene que estar activo (lo activa la persona); si falta, tu plugin no carga.
   El diseño guarda el ID y la versión de cada plugin que usa (SDK 1.35): subí la versión del `pyproject.toml` cuando cambie
   lo que hacen tus pasos; sin tu plugin, una tarjeta ofrece instalarlo desde un archivo (nunca descarga). `design_plugins` lo lista.
   Pedir un archivo, un color o un número con deslizador, mostrar un campo según otro o un texto calculado
   (`sdk_minimo="1.12"`; README de plugins › «Campos de archivo, color, deslizador y calculado»; ejemplo `09_exportar`).
   Elegir una cadena tangente o por propiedad con un clic, lista de lo elegido, rango de dos topes y campo en gris con
   motivo (`sdk_minimo="1.20"`; README de plugins › «Selectores y tarjetas avanzadas»; ejemplo `17_selectores`). Que un campo arranque con una preferencia del plugin: `inicial_de` (1.84); filas repetibles: campo `repetible` (1.74; una arista o un eje por fila: subcampos de selección, 1.86); íconos por fila: `por_fila` (1.80); README de plugins › «Tarjetas: el diálogo de la operación».
   Elegir celdas de una rejilla con un clic cada una: campo `celdas` con `columnas` y `filas`, valor `[[columna, fila], …]`
   (`sdk_minimo="1.40"`; `sdk.celdas_validas` para comprobarlo; README de plugins › «Selectores y tarjetas avanzadas»; ejemplo `22_celdas`).
   Asa en la vista para un número: `{"asa": sdk.Flecha("perfiles")}`, `AsaRadial`, `Angulo`, `AnilloAngulo`, `Triada` (SDK 1.28, también `sobre_resultado=True` y `enganche=`) o
   `CajaValor` (`sdk_minimo="1.4"`; README de plugins › «Asas en la vista»). `ancla` puede ser una función de los valores que da el punto (`sdk_minimo="1.87"`; con `direccion` en vector).
   Para que salga junto a las herramientas nativas: `pestana`, `grupo` y `contexto` en `plugin.comando`
   (`sdk_minimo="1.6"`; README de plugins › «Dónde aparece»).
   Guardar datos del plugin dentro del archivo (del diseño o de un cuerpo): `plugin.guardar_datos` / `plugin.datos`
   (`sdk_minimo="1.16"`; README de plugins › «Datos dentro del archivo»; ejemplo `12_datos`). Si cambia su forma:
   `plugin.datos_version(n)` + `@plugin.migrar_datos(desde, hasta)` migran al abrir (1.59; ejemplo `formato_de_datos`).
   Un agente: `get_plugin_data` / `set_plugin_data` / `migrate_plugin_data`, también sin el plugin. Desde un evento `puntero` o `tecla` se guarda con `plugin.guardar_datos(doc, …)` al soltar un gesto (1.82).
   Botón sin paso en el timeline que usa cualquier herramienta (boceto, unión, color, exportar):
   `@plugin.accion` + `sdk.llamar` (`sdk_minimo="1.7"`; README de plugins › «Acciones»).
   Juntar comandos que ya existen en un solo paso editable, sin geometría propia: `sdk.Compuesta` con su método `pasos`
   (`sdk_minimo="1.11"`; `"$cuerpo[N]"` cita el N-ésimo cuerpo del paso, `sdk_minimo="1.52"`; README de plugins › «Herramientas compuestas»; ejemplo `08_compuesta`).
   Guías y medidas sobre el modelo (`vista=`, `plugin.mostrar`: la capa se quita sola si el diseño cambia, SDK 1.31), campos y botones flotantes (`{"visor": …}`),
   herramientas de boceto (`@plugin.boceto`) y eventos de tarjeta y boceto (`sdk_minimo="1.14"`; README de plugins ›
   «La vista y el boceto»; ejemplo `10_visor_y_boceto`). Desde la API, las capas que quedaron se leen con
   `get_plugin_overlays()` y se quitan con `clear_plugin_overlays(plugin="<ID>")`.
   Acciones y paneles en el clic derecho de lo elegido (`contexto=`), barras de botones (`plugin.barra`) y paneles con
   tablas, gráficos e imágenes (`sdk.Tabla`, `sdk.Grafico`, `sdk.Imagen`): `sdk_minimo="1.23"`; README de plugins ›
   «Clic derecho, barras y paneles con datos»; ejemplo `18_interfaz`. Topes de SDK 1.56: tabla 16×1000, gráfico 500 y `puntos`/`area`, barra 12, 1000 dibujos, 16 controles. Clic derecho del timeline, navegador, boceto o vista vacía: `plugin.clic_derecho(herramienta, ["paso", "navegador", "boceto", "fondo"])` (`sdk_minimo="1.58"`). Estilo visual con nombre en el menú Estilo visual, guardado con el archivo: `plugin.estilo_visual(nombre, params)` (`sdk_minimo="1.60"`).
   Enganches como las herramientas nativas dentro de `@plugin.boceto`: `trazo.candidato(punto)` y
   `trazo.enganchar(punto)`; `persistente` False es solo visual (`sdk_minimo="1.19"`; README de plugins ›
   «Enganches»; ejemplo `13_enganches`). Desde la API, el parámetro `snap` (mm) engancha los puntos.
   Cámara: `sdk.llamar` con `get_camera`, `get_cursor_ray`, `fit_view` y `look_at_face` (`sdk_minimo="1.21"`;
   README de plugins › «Cámara y navegación»; ejemplo `14_camara`). Leer una cara libre: `sdk.geo.muestrear_cara(cara, punto)` (punto, normal, derivadas, ¿dentro?) y juntar herramientas con `sdk.geo.compuesto` para UNA booleana (1.88). Dibujar sobre una cara curva: `sdk.geo.mapa_de_cara` la pasa a una hoja plana (cilindro y cono 1.78; esfera y forma libre 1.83; README › «Lo que existe y está escondido»).
   Mouse y teclado propios en la vista y el boceto: eventos `puntero` y `tecla` (devuelven `True` para quedarse con el gesto; Esc manda `cancelar`; `sdk_minimo="1.22"`; ejemplo `15_arrastre`). Se prueban con `send_plugin_input`.
   Tarjeta con más de 5 campos: `"paso": "Nombre"` en cada campo (5 a la vista por paso, hasta 4 pasos y 15 campos por paso) y `siguiente=OtraClase` en `plugin.comando` abre otra tarjeta al aceptar (`sdk_minimo="1.55"`; manifiesto: `step` y `next`; README › «Tarjetas con pasos»; ejemplo `pasos`). `describe_plugin_card(command="...")` dice sus pasos y su `next`.
   Asas armadas por el plugin (`sdk.AsaPropia`, varias por campo), asas de boceto (`asas=(sdk.AsaBoceto(…),)`),
   dibujos de pantalla o de plano, fantasmas, siluetas y controles en grupo (`sdk_minimo="1.24"`; README de plugins ›
   «Asas propias»; ejemplo `16_manipuladores`). `drag_plugin_handle` dice qué escribiría un arrastre.
   Tarjeta y asas en Python con el cálculo en un motor nativo de cualquier lenguaje: `sdk.OperacionMotor` con
   `MOTOR = (id, tarea)` (`sdk_minimo="1.15"`; README de plugins › «Motor externo»; ejemplo `11_motor_externo`). Con los
   campos `operacion` y `objetivos`, el sólido BREP o STEP del motor se une, corta o intersecta (`sdk_minimo="1.25"`). Un puerto `brep`/`step` con el nombre de un campo de selección le da
   además la geometría exacta (`sdk_minimo="1.26"`). Con `PREVIA_APROXIMADA = True` la previa manda `"previa": true`
   en el pedido y el motor puede calcular más grueso (`sdk_minimo="1.27"`); Aceptar pide siempre lo exacto. Una operación `.whl` lee `ctx.previa_aproximada` (`sdk_minimo="1.45"`; antes fallaba con `RuntimeError`). Un campo con `{"oculto": True}` (`sdk_minimo="1.46"`) nunca se dibuja pero es parámetro: lo escriben el `mover` de un `AsaPropia` (también «texto» y «celdas»), `BotonVista.poner`, `tarjeta.escribir` y MCP o CLI.
   Otro formato de archivo: `plugin.formato(".ext", "Nombre", importar=…, exportar=…)` (`sdk_minimo="1.9"`; README › «Formatos de archivo»; ejemplo `06_formato`). `importar` puede devolver `{"cuerpos": [{forma, nombre, color, grupo}], "informe": [...]}` y `exportar` recibe `opciones_exportar` (`sdk_minimo="1.57"`; `formato_con_informe`; `get_import_report`, `export(options)`).
   Si solo quiere repetir lo que hizo, no hace falta plugin: una macro grabada (SDK 1.36; README › «Macros») es un botón con medidas editables: `record_macro` (`start`/`stop`/`from_steps`), `manage_macros`, `run_macro`; en la ventana, UTILIDADES › COMPLEMENTOS › Grabar macro.
   Avisos del ciclo de vida (`sdk_minimo="1.48"`; README de plugins › «Eventos»; ejemplo `ciclo_de_vida`): `arranque` (al cargarse el plugin, `doc` es `None`), `antes_de_guardar` (ruta que se va a escribir), `exportado` y `recalculo_terminado`; y `@plugin.temporizador(segundos)` para repetir una tarea (sin ventana la corre `fire_plugin_timers`).
3. `pack_plugin(folder="/ruta/mi_plugin")` arma el `.whl` sin red; `check_plugin_package(path="...whl")` lo revisa sin
   ejecutarlo. `test_plugin(path="...whl", cases="casos.json", strict=true)` lo prueba con casos declarativos (entrada,
   resultado, volumen, caja) sin tocar los plugins instalados; `get_plugin_capabilities()` dice lo que ofrece esta OmniCAD, `list_plugin_showcase()` la vitrina (oficiales y tema de GitHub `omnicad-plugin`) y `sdk.ofrece("capacidad")` deja que el plugin se degrade. Firma opcional del `.whl` (P-516): `create_plugin_signing_key`, `sign_plugin`, `verify_plugin_signature`, `list_plugin_signers`; `trust_plugin_signer` y `untrust_plugin_signer` no hacen nada desde un agente (`USER_ACTION_REQUIRED`): en quién confía esta PC lo decide la persona en Preferencias › Firmantes de confianza.
4. Pedile a la persona: Archivo › Administrar plugins › Instalar plugin…, marcarlo y Aceptar (si ya estaba activado:
   Actualizar…). No hace falta reiniciar: `reload_plugin(plugin="<ID>")` lo carga en tu sesión.
5. `list_plugins()`: `loaded` tiene que ser `true` y sin `error`. Probá cada herramienta con un resultado numérico.

Errores típicos y su arreglo: tabla «Errores frecuentes» del README de plugins.

## 3. Plugin nativo (.omplugin)

Es un ZIP con `manifest.json` y archivos con su SHA-256. Formatos: 1 geometría, 2 puertos con nombre, 3 datos JSON/CSV,
4 STEP/STL/3MF/BREP/G-code/VTK/VTU, 5 autopruebas, 6 firma del publicador (obligatoria desde aquí), 7 GPU, 8 Python
incluido, 9 dependencias científicas. Elegí el más bajo que alcance. Plataformas: `win-amd64` y `linux-x64`.

1. Compilá el motor y armá el paquete con el `empaquetar.py` del ejemplo (formato 6 en adelante lleva `--clave` y
   `--publicador`; la clave privada nunca va dentro del paquete).
2. `check_plugin_package(path="mi.omplugin")`: ID, tareas, avisos y `sha256`, sin ejecutar nada.
3. `install_native_plugin(path="mi.omplugin", sha256="<el del paso 2>")`: si el archivo cambió no instala. Queda **inactivo**. Pedile a la persona Archivo › Administrar plugins › Autorizar
   (muestra permisos, licencias y la huella de la firma; `get_plugin_permissions(plugin="mi")` los lista). Si está en una release de GitHub, `download_plugin(url="https://github.com/dueño/repo/releases/download/v1/mi.omplugin")`
   lo baja a una carpeta temporal y lo revisa como el paso 2; no lo instala (solo https y solo github.com).
4. `get_native_isolation_status()` dice si este equipo puede aislar motores y `get_plugin_isolation_status()`, plugins .whl. `diagnose_native_plugin(plugin="mi")`
   revisa los archivos y, ya autorizado, corre sus autopruebas.
5. `list_plugin_tasks(plugin="mi")` lista tareas, puertos y límites.
6. `start_plugin_task(plugin="mi", task="escalar", args={"escala": 2.0}, bodies=["c1"])` devuelve un `job`;
   `get_plugin_task(job="...")` dice el estado y el avance (`en_cola`, `corriendo`, `listo`, `fallido`...).
7. Con el trabajo `listo`: `get_plugin_task_result(job="...")` describe las salidas; `read_plugin_task_output(job="...",
   output="informe")` lee JSON o CSV; `get_plugin_task_result(job="...", apply=true)` agrega UN paso al timeline
   (Ctrl+Z lo deshace; pide el permiso `aplicar_resultados`).
8. `cancel_plugin_task(job="...")` corta el motor; `retry_plugin_task(job="...")` repite con las mismas entradas.
9. Actualizar: `update_native_plugin(plugin="mi", path="nuevo.omplugin", sha256="...")` (la versión nueva vuelve a pedir
   autorización). Quitar: `uninstall_native_plugin(plugin="mi")`.

En la terminal, el mismo flujo: `omnicad plugin-task mi escalar escala=2 --apply`, `omnicad plugin-jobs`,
`omnicad plugin-retry <job>`, `omnicad plugin-isolation`, `omnicad plugin-python mi`, `omnicad plugin-dependencies mi`.
`start_plugin_task` no sirve dentro de `omnicad call` ni `batch` (el motor muere con el proceso): usá `plugin-task`.
Todo lo demás: `omnicad call <herramienta> clave=valor --json`.

## 4. Más allá de una tarea

- Encadenar tareas: `start_plugin_task(plugin="mi", task="siguiente", inputs={"tabla": ["@job:<id>:informe"]})`.
- Optimizar argumentos: `start_plugin_optimization(...)`, `get_plugin_optimization()` y `cancel_plugin_optimization(optimization="...")`;
  la CLI usa `omnicad plugin-optimize`.
- Ver datos: `visualize_plugin_data(job="...", output="campo")` o `omnicad plugin-plot`.
- Firma del publicador: `get_native_publisher_status(plugin="mi")`. Una firma válida no certifica quién es: eso lo
  decide la persona.
- Python o bibliotecas incluidas en el paquete, sin ejecutar nada: `get_plugin_python_runtimes(plugin="mi")` y
  `get_plugin_dependencies(plugin="mi")`.
- Preferencias del plugin: `get_plugin_settings(plugin="mi")` y `set_plugin_settings(plugin="mi", values={...})`. SDK 1.54: `plugin.preferencia(..., tipo="secreto"|"lista"|"carpeta", opciones=[...])` (ejemplo `preferencias_avanzadas`); un secreto vuelve como `********` y mandarlo así lo deja igual.

## Reglas

- El motor nunca ve el documento vivo: recibe una copia y devuelve archivos que OmniCAD valida antes de aplicar.
- Sin red ni descargas al instalar ni al correr; todo va dentro del paquete, con sus licencias.
- Probá con un resultado numérico (volumen, caja, conteo), no con «no falló». Cuando falla, leé `error_kind` y `pistas`.
- Antes de dar el plugin por listo: lista de control y «Trampas» de `docs/plugins/README.md`, `check_plugin_package` limpio y
  una corrida real de cada tarea.
- Sobre Windows: el motor corre en un AppContainer de privilegios reducidos (sin red, sin Documentos ni Escritorio;
  solo lee su versión instalada y escribe en su trabajo), dentro del Job Object. Un EXE que lee el registro
  (p. ej. `hostname.exe`) no corre ahí; un CPython incluido sí (recibe `registryRead`). Si la PC no puede aislar, cae
  al Job Object con el aviso «Sin aislamiento de red ni de archivos en Windows»: avisalo a la persona.
