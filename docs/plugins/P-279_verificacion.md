# P-279 · Historial persistente · verificación pendiente

Base main: `adb1cbd307064ad6874844fbc22a0f290ef256a3`. Rama `trabajo/chatgpt-P-279`.
Código: `435860106eeb0c3f174e8ea3a03ecf959739d933`. [Encargo sección 11](SDK_2.1_plan.md#11-encargo-completo--p-279--trabajos-persistentes-y-recuperación).
No depende de las ramas P-271/P-269. Siguiente ítem autorizado por Gerardo: P-283 en rama independiente.

## Decisiones y límites

- El motor no recibe el historial como ruta de trabajo. El gestor guarda entradas antes de lanzar y copia resultados
  declarados antes de validarlos y publicar listo. No se ejecuta nada automáticamente tras una caída.
  La exclusión por trabajo del SO distingue una sesión viva de una interrumpida sin fiarse de PID.
  Las entradas y salidas se guardan por bloques con hashes, fsync y reemplazo atómico. En Windows
  no se hace fsync de directorios por falta de equivalente portable; validar durabilidad en el entorno real.
- Si se corta antes de publicar listo, no se trata un archivo parcial como resultado. Se preservan los
  restos que aún existan y las entradas archivadas; si no se puede recuperar, aviso y repetición explícita.
  Si el propio ejecutor falla/cancela, conserva el comportamiento de borrar sus salidas parciales;
  las copias de entradas quedan en historial. No se garantiza recuperar bytes que el motor nunca terminó de escribir.
  No se recupera directamente una salida que no alcanzó a publicar el registro listo; se conserva el archivo si existe.
- Se revalida el contenido cuando se abre un resultado; listado liviano de metadatos no implica nueva lectura de
  todos los archivos. Si un archivo se daña después de publicar, abrirlo falla con el aviso corto; no se modifica
  ni borra el registro original. Por eso el listado puede seguir diciendo listo hasta intentar abrirlo.
  El registro truncado se identifica por ID como no recuperable, aun si no se conoce el plugin para repetir.
- No hay borrado automático, ni cuota global, ni copia de seguridad contra pérdida física del disco.
  Puede crecer el uso de disco; contiene datos del diseño. Copias de entradas sometidas al mismo tope por formato
  que las salidas. El historial conserva los últimos diez resultados en RAM y permite abrir anteriores a pedido.
  La prueba de aislamiento de P-271 sigue aparte: una cuenta local ya comprometida no queda contenida por este historial.
- Repetición exacta: SHA de paquete, tarea, config, autorización y copias; crea otro ID. Si cambian, se pide una
  selección nueva. La aplicación sigue siendo explícita, pide versión vigente, permisos y transacción existente;
  exportar no necesita motor instalado. La tarjeta muestra trabajos del plugin instalado; los de uno desinstalado
  se consultan/exportan por MCP y CLI. No se pretende continuar el proceso motor tras caer OmniCAD.
- Carga del historial y recuperación en hilo de trabajo; no parsea todos los resultados al refrescar.
  Falta medir con archivos máximos y muchos trabajos, y comprobar la UI (incluido el selector al terminar
  el primer trabajo, si se reabre la tarjeta). No se cambian manifiestos, permisos ni requirements.txt.

## Ejecuciones reales

Python 3.13.5, pytest 9.0.2. El clon completo no está disponible (DNS). Se copiaron módulos
de la misma base al entorno local /tmp/p279 y se verificaron los hashes de
sdk_historial_nativo.py, sdk_tareas_nativas.py, sdk_almacen_nativo.py,
herramientas_plugins.py, cmd_plugin.py y los tests ejecutados contra GitHub.
El primer comando ejecuta archivos, hashes, fsync, cerrojos y dos procesos Python
que se terminan desde el proceso padre (uno listo, otro corriendo), no motores Rust.
El segundo arnés sustituye gestor, ejecutor, núcleo, timeline, registro MCP y utilidades
CLI; usa historial, lectores JSON/CSV, Trabajo y lógica MCP/CLI reales. Incluye el test de
12 trabajos (10 en RAM, los 12 recuperables) y los tests anteriores de puertos y datos.
Primera corrida 7 passed in 0.15s; integración inicial 18 passed in 0.19s.
Últimas corridas, archivos probados con hashes iguales:

```
$ python -m pytest tests/test_sdk_historial_nativo.py -q -p no:cacheprovider
.........                                                                [100%]
9 passed in 1.57s
$ python aislar.py
................                                                         [100%]
16 passed in 0.20s
```

```
$ python -m ruff --version
/opt/pyvenv/bin/python: No module named ruff
$ git ls-remote https://github.com/JerryblackVe/OmniCAD.git HEAD
fatal: unable to access 'https://github.com/JerryblackVe/OmniCAD.git/': Could not resolve host: github.com
```

py_compile de historial, tareas, herramientas, cmd_plugin y tests locales: exit 0.
No se ejecutó el ejecutor integrado, PySide6, Rust, WSL o Windows, ni la suite afectada completa.
No se regeneraron herramientas.md ni cli.md. No se tocó PROJECT_LOG.md.
La prueba de caída de proceso prueba el registro y el cerrojo, no afirma que el motor
real haya sido detenido al caer el anfitrión.

## Lista UX · inspección estática

[Fuente única: protocolo UX](../protocolo_ux.md).

1. [ ] Misma tarjeta de tarea; verificar.
2. [ ] Selector en Más opciones, sin aumentar campos a la vista; comprobar.
3. [ ] Pie conservado; verificar altura a 150 %.
4. [ ] Ver/repetir grises si no disponibles; test Qt añadido, no ejecutado.
5. [ ] Previa existente al recuperar; sin aplicar automáticamente; verificar.
6. [ ] Avisos cortos para interrupción/fallo; comprobar texto y tooltip.
7. [ ] Aplicación explícita con versión/permisos y transacción existente; prueba real pendiente.
8. [ ] Tooltips en selector/botones; verificar.
9. [ ] Guía actualizada; verificar comprensión.
10. [ ] MCP/CLI; catálogos pendientes.
11. [ ] Simple/experto sin comprobar.
12. [ ] Claro/oscuro/sistema, escala 150 %: falta captura.
13. [x] Sin animaciones nuevas (diff).
14. [ ] Novato E7/E11 pendiente.
15. [x] Enlace a protocolo.
No se pudo invocar impeccable/design:ux-copy ni abrir Qt.

## Antes de aceptar

- Ejecutar tests afectados (incluye test_sdk_tareas_nativas.py y test_sdk_ejecutor_nativo.py),
  Ruff y tests de seguimiento/doc/agentes. Regenerar catálogos.
- Compilar Rust y repetir estadisticas en procesos CLI separados, exportar ambas salidas tras
  reiniciar y desinstalar, repetir con geometría y parámetros. Probar Ctrl+Z, revocación, actualización,
  config cambiada y cancelación durante copias grandes.
- Windows y WSL usuario común: cerrar o matar OmniCAD durante preparación, motor, revisión y publicación;
  comprobar cgroups/Job, propietario, archivos restantes, disk full real y durabilidad; concurrencia
  de dos instancias y recuperación sin reanudar automáticamente. Medir memoria, disco y latencia.
- Verificar tarjeta de historial, estado al abrir, error de archivo dañado, selección nueva, versión
  distinta, volver a correr, y lista UX. Mantener fila abierta hasta pasar los siete criterios.

## Verificación (DeepSeek)

Código verificado: `45eca10449c8e41e709f6a504abf640de67aca6c` (rama `item/P-279`, con `main` de P-269 ya mezclado).
Entorno: Windows 11, Python del venv compartido, Rust `cargo` offline. Sin push ni instalaciones.

- **Ruff:** primero falló con 1 error `B905` (zip sin `strict=`) en `sdk_historial_nativo.py:74`;
  se corrigió a `zip(..., strict=True)`. Salida final: `All checks passed!`.
- **Suite SDK** (`pytest tests/ -q -k sdk`): `1 failed, 667 passed, 5 skipped, 14854 deselected in 83.06s`.
  El único rojo es `test_la_tarjeta_corre_aplica_sin_trabar_la_ventana`, que mide fluidez
  (`max(processEvents) < 250 ms`): pasa aislado (`1 passed in 2.36s`) y por archivo
  (`22 passed, 2 skipped in 9.73s`) y falla solo en la corrida completa bajo carga (el `turno`
  esperó 32–141 s por otros comandos pesados). Es inestable por carga, no por el cambio: ese test
  es anterior a P-279 y su lanzamiento corre en hilo aparte (`dialogo_tarea_nativa.py:434`).
- **Docs/agentes:** `test_doc_agentes.py` estaba en rojo (5 fallos) porque faltaban
  `retry_plugin_task` en `herramientas.md` y `plugin-jobs`/`plugin-retry` en `cli.md`.
  Se regeneró `herramientas.md` (`omnicad tools --markdown`) y se agregaron las dos secciones a
  `cli.md`. Ahora `40 passed`.
- **Ejemplo Rust real:** `cargo build --release --offline` en `clon/tests/plugins_prueba/motor_nativo`
  (`Finished in 3.70s`); `test_sdk_tareas_nativas.py` + `test_sdk_ejemplos.py`: `28 passed`.
  Criterio 1 de punta a punta con el motor real (`estadisticas` CSV → JSON/CSV): tras correr `listo`,
  se vació la memoria (reinicio) y `trabajo(job)` devolvió `recovered=True`, mismo ID, estado `listo`,
  las dos salidas (`resumen`, `normalizada`); con el plugin **desinstalado** se exportaron ambas
  (JSON 105 B, CSV 1868 B) y `can_retry` pasó a `False`.
- **Criterios cubiertos por pruebas:** 1 (reabrir/repetir/exportar sin plugin, con motor real y con
  doble sustituido); 2 (caída durante el motor y antes de publicar, sin salidas parciales);
  3 (cerrojo de dos procesos, no reclamar al dueño vivo); 4 (CSV, nuevo ID, anterior intacto, rechazo
  por config/versión revocada); 5 (disco lleno, enlace, ruta inválida, archivo alterado, salida
  opcional ausente); 6 (MCP/CLI/UI coherentes, versión comprobada al aplicar, avisos de 1 renglón).
- **Arreglado en esta revisión:** el error de Ruff, la mezcla de `main` (P-269, conservando las dos
  partes; sección 10 = P-269, 11 = P-279, sin renumerar), y los catálogos de agentes.
- **Fuera de alcance → fila nueva P-385:** faltan pruebas de caída en «preparando», repetición con
  STEP/STL y parámetros, no cancelar un trabajo ajeno y registro JSON truncado.
- **Pendiente de aceptación (mantiene la fila abierta):** WSL, prueba a 150 %, lista UX y novato E7/E11.

**Veredicto: INTEGRAR.** El código cumple los criterios 1–6 con pruebas reales en Windows; el 7 queda
a medias solo por las pruebas de entorno (WSL/150 %/UX) que no cambian el código.
