# P-280 · Encadenamiento de tareas: entrega para verificar

Base de la rama: commit `9588574c` (mezcla de `main`, P-283, conservando las dos partes). Rama `item/P-280`.
Commits de código de ChatGPT: `6e531529`, `962099f8`, `0b9ee281`, `3e7623c7` y `9588574c`.
Encargo en la sección 14 del [plan](SDK_2.1_plan.md). No cambia el manifiesto, los permisos ni P-279.

## Contrato y alcance

- Un puerto de entrada (geometría o archivo de datos) acepta además `{"job": "abcdef012345", "output": "puerto"}`:
  objeto exacto, ID hexadecimal minúsculo de 12 caracteres y puerto declarado por el productor. No acepta rutas,
  claves de más ni `source: parameters`. Un enlace aporta un archivo; no convierte formatos ni se mezcla en el
  mismo puerto con otra fuente. Distintos puertos pueden enlazar el mismo origen o trabajos distintos.
- Solo trabajos persistentes en estado `listo` con salidas publicadas. No depende de que el plugin productor siga
  instalado. Las tareas de formato 1 usan `entrada`/`salida`.
- Antes de arrancar: se recuperan los metadatos del origen, se exige el mismo formato, se comprueban tipo de archivo,
  enlaces y tamaño con las reglas de P-279, se copia por bloques a la ruta de entrada del consumidor y se compara
  tamaño y SHA-256. La geometría se valida con `leer_resultado`; los datos, por la lectura normal del motor.
  Al motor nunca le llega una ruta del historial y el origen no se modifica.
- El consumidor guarda sus propias copias y, si hubo enlaces, el mapa `links` puerto → `{job, output}` como
  procedencia informativa. `get_plugin_task` lo muestra. `repetir` usa las copias propias.
- MCP: `start_plugin_task` amplía `inputs`; `get_plugin_task`/`get_plugin_task_result` permiten descubrir salidas.
  CLI: `omnicad plugin-task … --input tabla=@job:abcdef012345:informe`. Ventana: en «Más opciones», un selector por
  puerto filtrado por formato, reversible; no hay ventanas nuevas.

## Pruebas realizadas

Windows real, Python 3.12.10 del venv de la PC (`D:/PROGRAMA/clon/.venv`), desde `clon/`. Los comandos pesados con
`../scripts/turno.py`.

## Verificación (DeepSeek) — 2026-12-08

Revisión de `git diff main...HEAD` (ChatGPT) contra los cinco criterios del encargo y sus casos límite, más el
trabajo sin commitear que dejó el verificador anterior. No hubo conflictos con `main`: el encargo de P-280 es la §14
y no colisiona con §10 (P-269) ni §12 (P-283). Unidades y mensajes en español; sin Qt en `sdk_*`.

- **Criterio 1.** `test_encadenar_dos_puertos_y_guardar_procedencia` arma A (JSON publicado), B que recibe los mismos
  bytes por dos puertos, C que copia la salida de B, y comprueba que el registro guarda `links`, que `datos()` lo
  muestra, que el origen no se modifica y que `repetir` usa las copias propias marcadas como `origenes` aunque A se
  dañe. `test_dos_puertos_con_trabajos_distintos` cubre A y otro trabajo en el mismo B.
- **Criterio 2.** STL/STEP y datos enlazan solo con formato idéntico: `test_geometria_formato_uno_copia_exacta`
  (bytes idénticos y volumen 6000 por `leer_resultado`), `test_formato_uno_consume_enlace` (formato 1 → 2+),
  `test_formato_puerto_y_cancelacion` (formato distinto → «Los formatos de entrada y salida no coinciden», puerto
  opcional no publicado → «no está disponible», trabajo inexistente), `test_no_enlaza_parametros` (parámetros),
  `test_combina_manual_y_enlace` (manual y enlace en puertos distintos) y `test_rechaza_puerto_desconocido_con_enlace`.
- **Criterio 3.** `test_motores_encadenados_mcp_cli` corre dos motores reales por MCP y CLI, borra el productor
  instalado y encadena desde el trabajo guardado; `test_referencia_invalida` (14 casos: ID con mayúsculas,
  largo distinto, ruta `../`, booleanos, claves de más, lista) y `test_cli_invalida` rechazan con «Enlace inválido» o
  «Usá @job:ID:salida», en un renglón; `test_rechaza_origen_no_listo` cubre preparando, corriendo, fallido,
  interrumpido y cancelado; `test_rechaza_archivo_de_origen_danado` cubre contenido alterado del mismo tamaño,
  archivo ausente, enlace simbólico y enlace duro; `test_rechaza_cambio_durante_copia` cubre el cambio de SHA entre
  copia y comprobación; `test_rechaza_procedencia_adulterada` un registro con `links` a un puerto inexistente, que
  `TrabajoGuardado` convierte en «No se recuperó: volvé a correrlo». Sin autorización del consumidor,
  `test_no_autorizado_no_copia` falla si se copia y exige `PermissionError`. La cancelación durante la copia no deja
  destino ni arranca el motor (`test_formato_puerto_y_cancelacion`, `test_cancelar_despues_de_dos_copias` y
  `test_cancelacion_a_mitad_de_copia_no_lanza`). `test_entrada_enlazada_invalida_no_lanza` cubre JSON vacío, mal
  formado y sobre el tope: un renglón, sin `Traceback`, sin lanzar el motor y sin trabajo temporal; el archivo enorme
  se rechaza antes de copiar.
- **Criterio 4.** MCP, CLI y ventana comparten `validar_seleccion` → `fuentes_entrada` → `copiar_salida`:
  `test_api_no_resuelve_enlace_como_cuerpo`, `test_cli_entrada_enlazada` y `test_p280_tarjeta_enlaza_salida_guardada`
  (el selector solo lista salidas del mismo formato, desactiva el control manual del puerto y lo vuelve a habilitar al
  elegir «Usar entrada normal»). El aplicar explícito y Ctrl+Z siguen cubiertos por P-279
  (`test_aplicar_step_es_un_paso_que_se_deshace_y_se_abre_sin_plugin`).
- **Criterio 5.** `ruff check .` limpio; `herramientas.md` regenerado desde el código en el propio worktree
  (`472 herramientas`, idéntico al guardado; no se editó a mano) y `cli.md` corregido a mano porque no tiene
  generador, con `--input … @job:ID:salida`;
  `test_doc_agentes.py`, `test_claves_comandos.py` y `test_seguimiento.py` verdes; guía en `docs/plugins/README.md`,
  CHANGELOG y Registro al día; sin dependencias nuevas; el ejemplo Rust no cambió, no se recompiló.
- **Arreglo adoptado.** El verificador anterior dejó sin commitear el orden de los mensajes en `copiar_salida`: la
  comparación de tamaño y SHA estaba dentro del `try`, así que un archivo alterado del mismo tamaño decía «No se pudo
  copiar» y no «La salida de origen fue modificada». Quedó la comprobación fuera del `try` y la prueba parametrizada
  exige el mensaje de cada caso (`test_rechaza_archivo_de_origen_danado` con `("contenido", "modificada")`). También
  se conservan las cinco pruebas nuevas del mismo verificador (dos trabajos, manual + enlace, puerto desconocido,
  formato 1 con enlace y cambio durante la copia).
- **Salidas reales:** `ruff check .` → `All checks passed!`.
  `pytest tests/ -q -k sdk -p no:cacheprovider` → `1 failed, 738 passed, 14 skipped, 14854 deselected in 81.00s
  (0:01:20)`. El único rojo es `test_la_tarjeta_corre_aplica_sin_trabar_la_ventana` (`assert fluida()`), el flake
  P-291 ya registrado, que en esta misma sesión pasó aislado (`1 passed in 2.64s`) y que falla solo en la corrida
  completa bajo carga. Los archivos tocados más sus vecinos de contrato dieron `683 passed, 3 skipped in 21.96s`.
- **Limitaciones:** no se probó Linux/WSL ni la ventana al 150 % ni la suite completa nocturna; la prueba de UI se
  hizo con el arnés de la tarjeta, no con un usuario real. La selección de enlaces en la ventana no se probó con un
  motor real, solo con salidas simuladas; el camino real MCP/CLI sí corrió con dos motores.
- **Veredicto: INTEGRAR.** Los cinco criterios del encargo se cumplen; el único rojo es el flake ajeno P-291,
  anotado en `docs/seguimiento/mejoras.md`.
# P-280 — Verificación parcial
Base revisada: `3e7623c73964a87ca0e5c3aa81249e48da64f961`.
Rama: `trabajo/chatgpt-P-280-verif`. Veredicto: **DEVOLVER** (no hay prueba completa de integración).

El §14 de SDK_2.1_plan.md contiene cinco criterios numerados, no siete.
Se desglosan a continuación sin modificar el encargo.

| Comprobación | Criterio original | Evidencia |
|---|---|---|
| Dos orígenes, cadena y bytes | 1 | Historial y preparación JSON/CSV comprobados; salida B sintética, motores reales pendientes. |
| Repetir con copias propias | 1 | Copia del consumidor sin origen y rechazo de modificación posterior a verificar(), comprobados; repetir() completo pendiente. |
| Formato y entradas mixtas | 2 | Copia exacta para los nueve formatos, rechazo de formato distinto y de parámetros; lectores de geometría/ciencia y formato 1 en integración pendientes. |
| Recuperación y autorización | 3 | Recuperación y caída de proceso del historial comprobadas; autorización del consumidor y reinicio completo pendientes. |
| Rechazos y cancelación | 3 | IDs, referencias, activo, cambios de SHA, cancelación previa y pruebas de historial aprobados; cancelación durante copia y limpieza por ejecutor pendientes. |
| MCP, CLI, UI y aplicación | 4 | Contrato CLI de referencia aprobado; revisión estática y corrección UI; integración MCP/CLI, Qt y Ctrl+Z pendientes. |
| Regresiones y herramientas | 5 | 42 tests en copia parcial con blobs verificados. Suite completa, Ruff, catálogos y Windows/WSL pendientes. |

## Hallazgos corregidos
- El refresco del historial reconstruía controles y perdía entradas/argumentos.
  Ahora actualiza los selectores sin reconstruir el formulario; una salida
  desaparecida conserva la referencia y bloquea Correr hasta elegir otra.
  No se borra el error anterior al refrescar sin cambios. Regresión Qt añadida,
  no ejecutada aquí.
- Repetir un trabajo con enlaces verificaba las copias antes de copiarlas, no
  los bytes efectivamente copiados. Se verifica tamaño/SHA también en la copia,
  con cancelación y lectores normales, conservando procedencia. Regresión del
  helper comprobada.

## Ejecución local (Linux, copia parcial)
```
$ PYTHONPATH=. python -m pytest -k sdk -q
..........................................                               [100%]
42 passed in 1.63s
```
24 pruebas de test_sdk_enlaces_nativos, 9 de test_sdk_historial_nativo,
9 de test_sdk_enlaces_verif. Se reconstruyeron archivos exactos de GitHub
y se cotejaron sus hashes. No se ejecutó la suite completa: git no pudo resolver
github.com. No hay PySide6 ni Ruff instalados.

```
$ ruff check .
bash: line 1: ruff: command not found
```
La instalación de Ruff también falló: No matching distribution found for ruff.
No se interpreta esto como Ruff limpio. No se modificó main.
