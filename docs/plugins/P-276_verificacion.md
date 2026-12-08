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
