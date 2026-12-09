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
