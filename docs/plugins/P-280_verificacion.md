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
