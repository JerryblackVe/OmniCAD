# P-276 · Verificación pendiente

Base excepcional: `e95103aaa5f4df9eaf6e65fa49bd978e364fd659` (P-275), por indicación de Gerardo.
Rama `trabajo/chatgpt-P-276`. OpenCode verifica P-275 en item/P-275.
Contrato escrito primero en [sección 8 del plan](SDK_2.1_plan.md#8-encargo-completo--p-276--diagnóstico-y-autoverificación-de-motores).
No iniciar P-271.

## Pruebas reales

Python 3.13.5, Linux. No hay clon completo: git ls-remote no resuelve github.com.
Se usaron copias locales /tmp/p276 y hashes de blobs comparados con GitHub.
El arnés aislar_final.py sustituye motor, gestor, núcleo, timeline, catálogo y utilidades CLI;
ejecuta lectores, validación ZIP, contrato, comprobación SHA-256 de archivos, diagnóstico, lógica
de Trabajo y API/CLI. No representa la suite completa del repositorio.
Nueva sección publicada antes del código (bff04f8b93cc6f151f7542150c8d5992cfeb36fe).
Primera ejecución 222 passed, 96 warnings in 0.97s; segunda 234 passed, 120 warnings in 0.92s.
Última ejecución:

```
........................................................................ [ 30%]
........................................................................ [ 60%]
........................................................................ [ 90%]
.......................                                                  [100%]
=============================== warnings summary ===============================
clon/tests/test_sdk_manifiesto_puertos.py: 120 warnings
tests/test_sdk_diagnostico_nativo.py: 18 warnings
  /tmp/p276/omnicad/sdk_paquetes_nativos.py:136: DeprecationWarning: pathlib.PurePath.is_reserved() is deprecated and scheduled for removal in Python 3.15. Use os.path.isreserved() to detect reserved paths on Windows.
    and not PureWindowsPath(parte).is_reserved()

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
239 passed, 138 warnings in 1.05s
```

`python -m ruff check .`: `/opt/pyvenv/bin/python: No module named ruff`.
py_compile de sdk_paquetes_nativos.py, sdk_diagnostico_nativo.py, herramientas_plugins.py,
cmd_diagnostico.py, empaquetar.py y los tests de contrato/diagnóstico/API: exit 0.
Cargo no está instalado; PySide6 tampoco. systemctl --user is-system-running: offline;
el entorno corre como uid 0. No se ejecutó Rust, gestor real, ejecutor real, UI,
catálogo real ni tests de integración. No se regeneraron herramientas.md y cli.md.
No se modificó PROJECT_LOG.md.

## Decisiones y riesgos

No ejecutar al instalar sin autorización: la inspección ZIP comprueba integridad; prueba
automática después de autorizar en la ventana. Prueba informativa, no concede ni revoca
y no bloquea tareas normales. No persistir informes. Reutiliza el ejecutor, limita el
reporte a 64 KiB, valida JSON y enlaces, vuelve a comprobar identidad. El log de motor
se acota y quita controles. El SHA-256 de los archivos se revisa por bloques, no es
una garantía frente a una modificación concurrente de la extracción ni detección de
archivos extra añadidos; revisar esa carrera antes de integrar. La prueba de biblioteca
Rust no demuestra que todas las tareas funcionen. Sin red/archivos aislados: P-271.

## Lista UX (inspección estática; falta aceptación)

Referencia [protocolo UX](../protocolo_ux.md).

1. [ ] Se reutiliza DialogoPlugins, sin diálogo de diagnóstico encima; verificar.
2. [ ] Botón Diagnosticar y detalle oculto inicialmente; revisar distribución y campos.
3. [ ] Pie fijo y cancelación conservados; revisar letra 150 % y scroll.
4. [ ] Botón gris sin plugin nativo, estático si no autorizado; test Qt pendiente.
5. [ ] No hay previa geométrica; informe de texto al finalizar; verificar.
6. [ ] _decir existente, errores propios cortos y texto plano; comprobar.
7. [ ] No modifica documento ni concesión; falta test real.
8. [ ] Tooltips para diagnóstico y cancelación; verificar.
9. [ ] Ayuda y aviso al autorizar; verificar.
10. [ ] Herramienta MCP y CLI nueva; catálogos sin regenerar.
11. [ ] Simple y experto: sin comprobar.
12. [ ] Claro, oscuro, sistema y 150 %: sin comprobar; sin estilos propios.
13. [x] Sin animaciones añadidas.
14. [ ] Novato pendiente E11.
15. [x] Enlace a fuente única.
No se pudo invocar impeccable/design:ux-copy ni abrir la ventana.

## Antes de integrar

- Ejecutar Rust (cargo test --offline y cargo build --release --offline) y
  test_sdk_ejemplo_diagnostico.py con motor real Windows/WSL usuario común.
- Probar test_sdk_gestor_nativo.py, test_sdk_ejecutor_nativo.py, test_sdk_ui_diagnostico.py,
  todos los tests afectados, Ruff y catálogos generados. Revisar que el test de formato 5
  y la prueba automática no cambien la autorización previa.
- Verificar cancelación durante un proceso real, fallos de límites, arranque sin controles,
  actualización concurrente, UI sin congelarse y comportamiento CLI/MCP real.
- No cerrar el ítem hasta los siete criterios del plan. No iniciar P-271.

Código de entrega: `2d552bd491294c3937d2bb85769c032652796fce`. Se añadió además prueba de límites de un proceso Python real
(sin compilar Rust), con gestor sustituido; no se ejecutó aquí.

## Revisión de los siete criterios

1. **Contrato:** se conserva el manifiesto 5. `self_tests` es una clave raíz nueva que habilita una ejecución automática tras autorizar; la sección 4 exige subir el formato y mantener el rechazo en 1–4. La fila 4 del plan ahora distingue inspección al instalar de ejecución tras autorizar y declara la dependencia de JSON de P-274 (que ya depende de P-273).
2. **Autorización:** `test_sdk_gestor_nativo.py` verifica instalar, actualizar y revisar sin lanzar; `test_sdk_ui_diagnostico.py` verifica una ejecución automática tras autorizar. Se ata la aprobación al SHA mostrado, con prueba de actualización entre revisión y autorización.
3. **Integridad:** `test_sdk_diagnostico_nativo.py` cubre cambio con fecha y tamaño conservados, archivo ausente, archivo extra y cambio de versión durante la prueba. El arranque del diagnóstico vuelve a comprobar versión y concesión con el mismo cerrojo que usa el gestor. Una escritura externa del mismo usuario todavía puede cambiar archivos entre la comprobación y el uso; el aislamiento queda en P-271.
4. **Informe:** se comprueban reporte ausente, basura, exceso, enlaces, coherencia, código de salida no cero y comprobación negativa. `test_autoprueba_rust` usa el ejecutable y su biblioteca reales y exige el resultado `[2,4,6]`.
5. **Límites:** `test_diagnostico_motor_python_real` comprueba proceso cortado, tiempo, disco y salida 77, con limpieza. El tope de disco ahora se mide desde antes de iniciar y se revisa también al terminar. El caso Linux sin `systemd-run` devuelve `unavailable` sin lanzar el motor.
6. **Superficies:** MCP por stdio y CLI real en Windows devolvieron informes JSON idénticos: `not_granted` (1), `not_run` con `--static` (0) y `passed` (0). La prueba del diálogo comprueba que procesa eventos mientras el motor espera, muestra éxito y fallo como texto plano y conserva la autorización. El código 130 de la CLI se comprueba inyectando `KeyboardInterrupt`; la cancelación del proceso se prueba por separado.
7. **Entrega:** catálogo regenerado (469 herramientas), guía, CLI y CHANGELOG actualizados. El selector eligió 971 archivos en 57 grupos desde `main`: se aplicó el recorte acordado a `test_sdk_*` con turno en Windows. No se corrieron la suite completa ni la prueba de humo. La aceptación UX con novato sigue pendiente.

### Lista de control UX · verificación

`impeccable` invocada para la revisión visual de Qt. `design:ux-copy` no está disponible en la sesión.
Se revisaron capturas Qt nativas en `clon/.pytest_cache/p276-ux/` (locales, fuera de Git).

| Punto | Evidencia |
|---|---|
| 1. Una tarjeta | El diagnóstico vive en `DialogoPlugins`; la autorización termina antes de lanzar la prueba. |
| 2. Hasta cinco campos | No se agregaron campos; el informe está oculto hasta que termina la revisión y tiene su propio desplazamiento. |
| 3. Pie fijo | Capturas a 760×660: Aceptar a la derecha, Cancelar al lado y ambos visibles con ayuda abierta y detalle largo. |
| 4. Acción habilitada | Sin selección nativa, Diagnosticar queda gris; sin autorización, solo revisa archivos. |
| 5. Previa | No aplica: la acción no cambia geometría. |
| 6. Errores | `test_sdk_ui_diagnostico.py` exige «⚠ Diagnóstico con fallas»; rol de color `error`, texto plano y detalle en el informe. |
| 7. Deshacer | No aplica al diagnóstico: `test_autoprueba_rust` comprueba que la receta y la autorización no cambian. |
| 8. Tooltips | Diagnosticar y Cancelar prueba muestran su función; el pie conserva Enter/Esc. |
| 9. Ayuda | `?` describe la diferencia entre comprobar archivos y correr autopruebas; la tarjeta Autorizar anticipa la ejecución. |
| 10. Atajo, cinta y agentes | Acción interna del diálogo Plugins; no incorpora un comando de cinta. MCP y CLI documentados. |
| 11. Modos | El diagnóstico usa la misma tarjeta en ambos modos por código; sin recorrido separado en modo experto. |
| 12. Tema y tamaño | Capturas Qt Windows en claro, oscuro y del sistema al 150 %; pie visible y detalle desplazable. |
| 13. Animación | Sin animaciones nuevas. |
| 14. Novato | Pendiente E7/E11: instalar, revisar sin permiso, autorizar y leer el resultado en menos de 60 s, sin ayuda. |
| 15. Fuente | El informe enlaza el protocolo UX del repo. |

## Verificación (Sol 6.2)

**DEVOLVER a aceptación UX:** pasó la verificación técnica; falta la prueba con novato (E7/E11).
- SHA probado: `50afebc44d95d3c8bde09e9a27c7cda762f79d3b`; merge de `main`: `824084e7`, con P-286 a P-289 conservados.
- Ruff: `All checks passed!`. Windows, `test_sdk_*` con turno (57 grupos en el selector): `583 passed, 4 skipped in 54.91s`.
- WSL Ubuntu 24.04, usuario `prueba`, `xvfb-run -a`, mismo SHA en copia separada: `585 passed, 2 skipped in 49.85s`.
- Cargo offline: release `Finished` en Windows (`1.97s`) y WSL (`1.79s`); `5 passed; 0 failed` en cada uno. Autoprueba Rust real aprobada en ambos.
- Arreglé el pico de memoria al instalar, la autorización de la versión revisada, el inventario, el límite de disco y los estados de fallo. Probé cancelación real, salida 77 y Linux sin systemd.
- MCP stdio y CLI dieron el mismo JSON; catálogo de 469 herramientas regenerado. Se conserva manifiesto 5 para mantener estricto el contrato 1–4.
- **Ponytail-review:** se corrigió la carrera con el gestor; queda la posible modificación externa tras comprobar hashes (P-271). Qt revisado en claro, oscuro y al 150 %; sin sesión separada en modo experto ni Ctrl+C físico (130 comprobado por inyección).
