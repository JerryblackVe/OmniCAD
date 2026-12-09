# P-281 — Verificación parcial

Base: `82b978b88b60b90c5f4b9875b847ae059af1b1c2`, trabajo/chatgpt-P-281.
Rama: `trabajo/chatgpt-P-281-verif`. Contrato: [§16 del plan](SDK_2.1_plan.md).
Veredicto: **DEVOLVER**.

| Criterio | Evidencia |
|---|---|
| 1. Dos motores, FIFO entre sesiones, exclusivo | 4 sesiones independientes con hijos Python reales, FIFO/exclusión y no adelantamiento comprobados. Adaptador con 3 motores simulados. Pendiente recorrido de motores nativos con límites reales del SO. |
| 2. Cancelación, fallo, tope de espera | 2 activos + 32 en espera, rechazo explícito del siguiente, cancelación al conceder turno, fallo de consulta/terminación sin liberar cupo y recuperación; aprobados localmente. Pendiente integración del ejecutor. |
| 3. Revalidación, copias, recuperación | Caída de dueño en espera y recuperación del historial, fallo/cancelación persistentes, verificación de bytes al repetir, aprobados. SHA real de paquete, configuración y copias verificadas en código; tests de integración añadidos, no ejecutados. Caída de dueño activo con motor real pendiente. |
| 4. MCP, CLI, ventana, diagnóstico y pruebas | Validación booleana, mensaje de estado y progreso nulo, selector exclusivo conservado y cancelación antigua corregidos. Pruebas de integración, Qt, aplicación/exportación, catálogos y UX Windows/WSL pendientes. |

## Hallazgos corregidos

- Rechazar cerrojos enlazados y marcadores de actividad inseguros; no admitir si el estado resulta incoherente.
- Comprobar cancelación al adquirir y conceder turno, no solo antes de esperar.
- No soltar un ticket de dueño vivo si esperar() o cancelar() fallan. El ejecutor vuelve a consultar el Job/cgroup si hay un error de vigilancia, sin confundir un error de consulta con ausencia de procesos. Si no puede confirmar el fin, conserva el cupo (decisión deliberada de cierre seguro).
- El rechazo de una cola llena o el error inmediato de arranque ya no se registra como caída del proceso cuando hay entradas archivadas. Se guarda fallo/cancelación y su motivo.
- SHA-256 del inventario instalado incluso en paquetes sin firma, comprobación cancelable de las copias y configuración guardada con exclusión de instalación. No se mantiene ese cerrojo mientras espera turno.
- Repetir comprueba los bytes efectivamente copiados contra el historial.
- El refresco de historial no reconstruye los controles ni borra el modo exclusivo; la selección enlazada desaparecida no se sustituye por una entrada normal. Cancelación propagada en tareas antiguas.
- MCP exige booleano real para sequential, estado en_cola con progreso nulo. Diagnóstico conserva el motivo de fallos y cambios de autorización/versión.

## Salida real de pruebas

Linux, copia parcial de fuentes y pruebas, hashes cotejados. No se ejecutó el SDK completo.

```
$ PYTHONPATH=. python -m pytest -k sdk -q
...................................................                      [100%]
51 passed in 8.68s
pytest_exit=0
```

6 tests originales de cola, 12 nuevos, 9 de historial P-279 y 24 de contrato de enlaces P-280.
Las cuatro sesiones lanzan procesos Python sintéticos bajo tickets reales, no bajo el ejecutor nativo de producción. Hay también pruebas de errores simulados del adaptador y de recuperación con procesos que salen sin soltar explícitamente el cerrojo.

```
$ python -m ruff check .
/opt/pyvenv/bin/python: No module named ruff
ruff_exit=1
$ git ls-remote https://github.com/JerryblackVe/OmniCAD.git HEAD
fatal: unable to access 'https://github.com/JerryblackVe/OmniCAD.git/': Could not resolve host: github.com
```

## Antes de integrar

- Ejecutar test_sdk_cola_integracion.py y el recorrido de producción, incluyendo diagnóstico, MCP/CLI y Qt, en Windows y WSL.
- Comprobar que al caer abruptamente el dueño activo el Job Object/cgroup termine todos sus procesos antes de reutilizar su cupo. El SO libera el cerrojo al caer el dueño; la prueba de caída de dueño en cola no demuestra que un motor activo y sus hijos hayan terminado antes de la nueva admisión. No se certifica este límite con las pruebas actuales; queda como bloqueo de integración.
- Comprobar los cambios de configuración, paquete y entradas durante espera con el gestor y ejecutor reales, repetición, exportación y Ctrl+Z. La revalidación de integridad es adicional y puede costar tiempo con paquetes grandes.
- Suite afectada completa, Ruff, catálogos y lista UX. Sin PySide6 disponible aquí; no se midió la fluidez.

No se modificó el contrato del plan, main ni la rama original. No se integró P-270.

## 2026-12-09 — Corrección del bloqueo de recuperación activa

Base de esta corrección: `241a8fa8b81b0648691037c7cd1dce7626d6d1b6`.
Misma rama: `trabajo/chatgpt-P-281-verif`.

El cerrojo de dueño ya no basta para recuperar un ticket activo. El protocolo 2
publica una marca de custodia bajo el cerrojo global antes de poder lanzar el
motor. El custodio, proceso independiente, detecta la muerte del dueño por EOF
de su tubería no heredada por el motor; conserva los controles del SO hasta
confirmar el fin y publica `fin_custodia`. Solo entonces se retira el ticket
huérfano. Una admisión anterior al armado no puede arrancar tardíamente tras
perder el ticket. El padre conserva el cerrojo de instalación hasta conocer el
arranque real o la salida del custodio.

- Windows: el custodio conserva el Job Object no heredable con
  KILL_ON_JOB_CLOSE, cancela el Job y consulta ActiveProcesses hasta cero.
- Linux: scope cgroup v2 con nombre único, comprobación de controles antes
  de habilitar el motor, cgroup.kill y cgroup.events populated=0 (recursivo),
  o desaparición del grupo; no se interpreta un error de consulta como vacío.
- Fallo seguro de arranque permite retirar el ticket. Fin incierto, caída
  también del custodio o ticket activo legado sin prueba: retención del
  cupo y sus temporales. No se mata por PID. No se mezclan versiones de cola.
- No se integra P-271 ni se cambia el aislamiento de archivos/red existente;
  el grupo de procesos de prueba no reemplaza el cgroup de producción.

### Prueba real de la carrera

`test_sdk_custodia_nativa.py::test_caida_dueno_grupo_real_barrera` lanza un
dueño, custodio, motor Python, hijo y nieto reales. Mata al dueño con SIGKILL,
comprueba que la cancelación llegó mientras los tres siguen vivos, comprueba
que el siguiente turno se deniega, permite terminar el grupo de prueba y
verifica inmediatamente al conceder el turno que ninguno sigue vivo. También
se prueba la retención sin certificado, el armado tardío, tickets legados,
errores de arranque con/sin prueba de cierre y la interpretación recursiva
de cgroup.events. El motor de grupo de esta prueba es un adaptador de test,
no el ejecutor nativo de producción.

`test_caida_dueno_backend_produccion` usa el mismo protocolo y el ejecutor
real (Job Object o cgroup), con TerminateProcess o SIGKILL. Se ejecuta en
Windows o Linux/WSL con systemd del usuario; no se pudo ejecutar aquí.

### Salida real de pytest (Linux, usuario nobody)

```
$ runuser -u nobody -- env HOME=/tmp PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/tmp/p281-caida python -m pytest -k sdk -q -rs -p no:cacheprovider -W error::ResourceWarning -W error::pytest.PytestUnraisableExceptionWarning
.......s......                                                           [100%]
=========================== short test summary info ============================
SKIPPED [1] tests/test_sdk_custodia_nativa.py:191: Hace falta Job Object o systemd de usuario con cgroup v2
13 passed, 1 skipped in 4.63s
pytest_exit=0
```

Seis tests originales de cola más siete nuevos aprobados y uno omitido.
Copia parcial reconstruida de seis archivos, con hashes de Git cotejados.
El cgroup de este entorno es de solo lectura y no hay bus de systemd de
usuario. No hay checkout completo por DNS, ni Windows, ni Ruff.

**DEVOLVER.** Barrera de recuperación corregida y demostrada con el grupo de
procesos real de prueba, pero no se certifica la ruta de producción hasta
ejecutar el test con Job Object y cgroup/WSL, la suite afectada completa y
el instalador congelado. El resto de pendientes de la verificación anterior
se mantiene. La retención indefinida ante falta de prueba es deliberada:
no equivale a una recuperación automática del custodio también caído.

