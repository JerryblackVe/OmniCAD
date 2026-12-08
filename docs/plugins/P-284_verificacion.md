# P-284 · Aceleración GPU opcional: verificación

Commit de código `13920645` (ChatGPT), mezcla de `main` en `fa197479`. Encargo en la sección 13 del
[plan](SDK_2.1_plan.md). Rama `item/P-284`.

## Verificación (DeepSeek) — 2026-12-08

Revisión de `git diff main...HEAD` y de los cambios sin commitear del verificador anterior, contra los criterios de la
§13 y sus casos límite, en Windows real con Python 3.12.10 del venv de la PC. No se instaló nada ni se agregaron
dependencias. Los cambios pendientes del verificador anterior (`sdk_historial_nativo._contrato`, el test de la tarjeta
Autorizar y `docs/agentes/cli.md`) eran correctos y quedan; agregué las pruebas que faltaban.

- **Criterio 1.** Formatos 1–6 intactos: una tarea sin `gpu` no detecta ni cambia el comando
  (`test_tarea_anterior_no_detecta`, `test_formato_6_sin_gpu_no_detecta_ni_cambia`). El formato 7 firmado acepta la
  declaración y la firma cubre permiso y clave (`test_manifiesto_firmado_y_permiso`). Se rechazan la clave `gpu` en
  formatos 1–6 (`test_formatos_anteriores_rechazan_la_clave_gpu`), el permiso en 1–5
  (`test_formatos_anteriores_rechazan_el_permiso_gpu`), el permiso ausente, el backend desconocido, el marcador
  ausente y la colisión con argumento o puerto (`test_recurso_invalido`).
- **Criterio 2.** Con detección positiva se sustituye `{device}` por `cuda` y con negativa por `cpu`, una sola vez y
  sin tocar los demás argumentos (`test_ejecutor_sustituye_dispositivo`). Ausencia de herramienta, salida vacía o
  inválida, modo prohibido, error y timeout vuelven a CPU con «Sin GPU CUDA: usando CPU.» en un renglón
  (`test_deteccion`, `test_error_de_deteccion`, `test_sin_herramienta`, `test_eleccion_y_resultado`).
- **Criterio 3.** Sin concesión no se detecta ni se lanza; cancelar durante la detección y cambiar la identidad
  tampoco lanzan el motor (`test_ejecutor_no_detecta_sin_autorizacion`, `test_ejecutor_cancelado_durante_deteccion`,
  `test_ejecutor_cambio_identidad_durante_deteccion`). Los límites y controles del ejecutor no cambian y no hay
  relanzamiento automático de un cálculo fallido.
- **Criterio 4.** `list_plugin_tasks` y `list_plugins` muestran `gpu` (`test_lista_de_tareas_muestra_gpu`,
  `test_resumen_del_plugin_muestra_gpu`). `start_plugin_task`/`get_plugin_task` devuelven `device` y
  `device_message` (`test_trabajo_datos_informa_dispositivo`), igual que `get_plugin_task_result`
  (`test_resultado_informa_dispositivo`) y el diagnóstico (`test_informa_dispositivo`). La CLI muestra el aviso en
  stderr en un renglón y lo omite con `--json` (`test_cli_avisa_cpu_en_un_renglon`,
  `test_cli_json_no_escribe_el_aviso`). La tarjeta Autorizar explica el permiso y la tarea lo anuncia
  (`test_autorizar_muestra_el_permiso_gpu`). No se afirma que se midió aceleración.
- **Criterio 5.** Ruff limpio, suite SDK corrida, catálogos regenerados (`herramientas.md`, 472 herramientas, sin
  cambios; `cli.md` con el aviso de GPU), guía de plugins, CHANGELOG y Registro al día. Sin dependencias nuevas ni
  Qt en el SDK. Lo no verificado se declara abajo.
- **Criterio 6 (convivencia con P-279).** Un trabajo guardado de un paquete formato 6 se recupera, muestra
  `recovered`/`can_retry` y se repite con las mismas entradas
  (`test_trabajo_guardado_formato_6_se_lee_y_repite`). La declaración GPU de un trabajo formato 7 sobrevive intacta
  al historial y puede repetirse (`test_declaracion_gpu_sobrevive_al_historial`); para eso se ajustó
  `_contrato` a formato 7 con el permiso `gpu`.
- **Criterio 7 (CPU sin GPU real).** El equipo no tiene `nvidia-smi` en ninguna de las rutas conocidas:
  `cuda_disponible()` devuelve `False` y `elegir_dispositivo({"gpu": "cuda"})` devuelve
  `('cpu', 'Sin GPU CUDA: usando CPU.')`. La vía CPU y el aviso quedan probados; la vía CUDA real no se pudo medir.

### Salidas reales

```
$ .venv/Scripts/python.exe -m ruff check .
All checks passed!

$ .venv/Scripts/python.exe -m pytest tests/ -q -k sdk -p no:cacheprovider
1 failed, 737 passed, 13 skipped, 14854 deselected in 79.77s (0:01:19)

$ .venv/Scripts/python.exe -m pytest tests/test_sdk_tareas_nativas.py::test_la_tarjeta_corre_aplica_sin_trabar_la_ventana -q
1 passed in 2.46s

$ .venv/Scripts/python.exe -m pytest tests/test_sdk_gpu_integracion.py tests/test_sdk_gpu_reporte.py \
    tests/test_sdk_diagnostico_nativo.py tests/test_sdk_gpu_nativa.py -q
82 passed, 1 skipped in 3.03s
```

El único rojo es `test_la_tarjeta_corre_aplica_sin_trabar_la_ventana` (`fluida()`), el flake P-291 ya registrado:
pasa aislado.

### Limitaciones

- No hay GPU NVIDIA en el equipo: no se probó un motor CUDA real ni la equivalencia de resultados entre `cuda` y
  `cpu` (criterio 4 del encargo). Tampoco Linux/WSL.
- El trabajo recuperado del historial no informa `device` porque P-279 no lo persiste; queda como mejora P-292.
- No se corrieron la suite completa, la prueba de humo ni la UI al 150 %; la ventana reutiliza la línea de estado y su
  aviso está cubierto por el cálculo, no por una captura.

### Lista UX (docs/protocolo_ux.md)

1. Sin tarjeta nueva: el aviso va en la línea de estado existente (implementado; cubierto por cálculo).
2. Autorizar muestra «Usar GPU CUDA si está disponible; si no, CPU» (`test_autorizar_muestra_el_permiso_gpu`).
3. La tarea declara «GPU CUDA opcional (CPU si no está disponible)» en el detalle (`_detalle_tarea`).
4. Un renglón por mensaje; sin trazas (`AVISO_CPU` sin `\n`).
5. El diagnóstico agrega el aviso del motor sin abrir otra tarjeta (`test_informa_dispositivo`).
6. Sin GPU, la tarea corre igual: nunca se exige GPU para instalar ni ejecutar.
7. Escalado 150 %, temas y teclado: pendiente de revisión visual, igual que en los ítems anteriores.

**Veredicto: INTEGRAR.** Los criterios del encargo se cumplen con la salvedad declarada de la GPU real; el único rojo
es el flake ajeno P-291.
