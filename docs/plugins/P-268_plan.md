# P-268 · Plan de ejecución del SDK 2.0 (revisado 2026-12-07)

Fuente de los criterios: `docs/seguimiento/mejoras.md` › «### P-268». Este archivo fija **cómo** se llega, en etapas
con un commit cada una en `item/P-268`. Revisión que lo originó: chat maestro, 7/12 (potenciador + asesor).

## Decisiones fijas (no se re-discuten en las etapas)
- **Un `.omplugin` no lleva Python que corra dentro de OmniCAD.** Solo motores nativos fuera del proceso y tareas
  declaradas. Así «validar sin importar ni ejecutar código» sigue siendo cierto. El código Python sigue siendo `.whl`.
- **Herramientas genéricas, no una por plugin**: `list_plugin_tasks`, `start_plugin_task`, `get_plugin_task`,
  `cancel_plugin_task`, `get_plugin_task_result` (+ instalar/actualizar/desinstalar). La doc generada y la lista de
  claves no dependen de lo que haya instalado en cada PC.
- **CLI**: corre la tarea de forma sincrónica, con progreso en pantalla; Ctrl+C la cancela y no quedan hijos.
- **La concesión va atada al SHA-256 del paquete**: toda actualización pide autorizar de nuevo (código nuevo = permiso
  nuevo). Desinstalar borra la concesión. La configuración del usuario se conserva entre versiones.
- **Extracción una sola vez por versión** en `<datos>/plugins_nativos/<id>/<sha16>/`, verificada al instalar; al lanzar
  se compara tamaño y fecha de cada archivo con lo registrado (no se re-extrae un paquete de GB en cada corrida).
- **Límite honesto (va a la guía y al criterio 5):** `execute_code` corre Python con los permisos del usuario por
  diseño (AGENTS.md); puede escribir cualquier archivo, incluida la concesión, y también lanzar cualquier EXE. La
  autorización protege contra el paquete, el documento y las herramientas del catálogo, no contra código que ya corre
  como el usuario. Ninguna herramienta del catálogo (salvo `execute_code`) puede conceder; un test lo comprueba.
- `OMNICAD_PLUGINS` sigue autorizando solo `.whl`; **nunca** concede permisos de `.omplugin` (test).
- Solo Windows x64. En otro sistema el gestor valida e instala, pero el motor queda en gris: «No disponible: los
  motores nativos solo corren en Windows» (regla 16). El rechazo se prueba en la VPS.

## Etapa 0 — Manifiesto definitivo y arreglos (antes del gestor)
- Arreglar `test_rutas_inseguras[a\\b]` (nombre crudo en el ZIP) y traducir el `FileExistsError` de `guardar()`.
- Manifiesto `format: 1` completo (claves exactas, desconocidas = rechazo):
  `id, version, platform, compat {omnicad: ">=x.y", sdk: "2"}, permissions, files, engines,
  tasks, resources, config, licenses`.
  - `licenses`: SPDX por componente + archivo de avisos incluido en `files`; la UI lo muestra al autorizar.
  - `config`: valores por defecto tipados (como las preferencias de `.whl`), sin rutas absolutas.
  - `tasks`: id, motor, título, argumentos **tipados y validados** (nunca línea de comandos libre; plantilla con
    marcadores `{entrada}`, `{salida}`, `{arg}`), formatos de entrada (`step`, `stl`) y de salida, y límites que el
    paquete **pide** (tiempo, memoria, disco), recortados a los máximos de OmniCAD.
- Tope de **relación de expansión** (descomprimido/comprimido, total y por archivo).
- Ficha y `ahora.md`: responsable Claude (`p268-sdk`), por orden de Gerardo del 7/12.

## Etapa 1 — Gestor + concesiones (juntas: «inactivo hasta autorizar» necesita la concesión)
- Instalar, actualizar y desinstalar `.omplugin` junto a `.whl` en el gestor y en `dialogo_plugins.py`.
- Concesiones guardadas fuera de las preferencias editables, escritura atómica, revocables; solo las escribe la UI
  local tras mostrar permisos, licencias y límites.
- Actualización fallida retiene versión, extracción y configuración anteriores. Desinstalar borra solo su carpeta.
- Al arrancar: limpiar temporales huérfanos de una caída.
- Herramientas MCP/CLI de instalar/listar/desinstalar (sin conceder) + tests, incluida la regresión `.whl`.

## Etapa 2 — Ejecutor con Job Objects + ejemplo real EXE+DLL
- Ejemplo propio en `clon/tests/plugins_prueba/motor_nativo/`: Rust (`cargo`, target msvc, ya probado en la PC) con un EXE y
  una DLL propia, **CRT estático** (`+crt-static`) para que corra en una PC limpia; lee recursos y configuración del
  paquete. Fuentes, licencia e instrucciones de armado incluidas.
- Lanzamiento con `CreateProcessW` por ctypes: `CREATE_SUSPENDED` → `AssignProcessToJobObject` → reanudar (con
  `subprocess` no se puede asignar antes de que corra). Sin shell, lista de handles heredados explícita.
- Job: `KILL_ON_JOB_CLOSE` (cubre también que OmniCAD se cuelgue o se cierre), sin breakaway, límite de procesos
  activos, memoria por trabajo, tiempo de CPU y tiempo real.
- Entorno mínimo: `SystemRoot`, `PATH` solo de la carpeta del motor, `TEMP`/`TMP` = carpeta del trabajo; sin secretos.
- Disco: el Job no lo limita → vigilar el tamaño de la carpeta del trabajo y cortar al pasarse.
- Salida estándar leída en hilos con tope (sin bloqueos de tubería). Progreso por un archivo o línea de protocolo simple.
- Red: el Job no la corta. P0 = la guía lo dice. P1 = AppContainer sin capacidades (sin red, sin leer el perfil, no
  requiere admin), con ACL solo a la carpeta del motor y del trabajo; si falla, se cae al modo Job y se avisa.
- Tests en Windows: cancelar, tope de tiempo, tope de memoria, tope de disco, nieto que intenta escaparse, cierre del
  proceso padre → 0 procesos y 0 temporales.

## Etapa 3a — Geometría por copia y aplicación deshacible
- Entrada: copia STEP/STL de los cuerpos elegidos en la carpeta del trabajo; nunca el objeto vivo.
- Salida: se valida (lectura, `geo.es_valida`, tope de triángulos y caja razonable) y se aplica como **un paso**
  reutilizando el paso B-rep de `create_base_feature`, para que el documento se abra igual sin el plugin.
- Sin permiso `aplicar_resultados` → el resultado se puede ver/exportar, no aplicar (test).

## Etapa 3b — Un solo contrato de tareas para UI, Asistente IA, MCP y CLI
- Registro de trabajos en `<datos>/trabajos/<id>/estado.json` (estado, progreso, resultado, error).
- UI: tarjeta de la tarea (protocolo UX: ≤5 campos visibles), barra de progreso y Cancelar, sin pasar
  `UMBRALES["bloqueo_ui_ms"]`. Asistente y MCP: las herramientas genéricas. CLI: sincrónica con Ctrl+C.

## Etapa 3c — Cierre
- Test de instalación por bloques de un `.omplugin` > 16 MiB comprimido, hecho con `os.urandom` (no comprimible), con
  pico de memoria medido y anotado.
- Guía del SDK 2.0 (formato, compatibilidad, ciclo de vida, offline, licencias, permisos, **límites reales de
  aislamiento**, geometría, IA/MCP/CLI), `docs/agentes/herramientas.md` regenerado, `CHANGELOG.md`, `docs/README.md`.
- Lista de control UX con captura de Windows a 100 % (regla 20). Evidencia de Windows y de la VPS.

## P2 (fuera de este ítem, se anota como fila nueva)
- Firma del publicador (procedencia) además del hash.
- Caché de resultados por hash de entrada + argumentos.
