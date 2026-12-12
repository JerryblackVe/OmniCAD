# P-269 · Firma del publicador · verificada e integrada

Base main: `adb1cbd307064ad6874844fbc22a0f290ef256a3`.
Rama `trabajo/chatgpt-P-269`; código `886309ca4a576684f419db107835a52696468e46`.
[Encargo sección 10](SDK_2.1_plan.md#10-encargo-completo--p-269--firma-digital-del-publicador).
No iniciar P-277.

## Decisiones

Cryptography 46.0.4 ya instalado en el entorno de ChatGPT, Python 3.13.5.
No se cambió requirements.txt. Primero se probó Ed25519; la biblioteca local aceptó
una firma degenerada con clave pública identidad, por lo que se descartó esa opción.
El contrato final usa ECDSA P-256/SHA-256 y la validación de punto de la biblioteca
(from_encoded_point), sin implementar primitivas criptográficas. La huella es
SHA-256 de los 65 bytes X9.62 sin compresión. Se prueba explícitamente un punto
inválido y otra curva. No hay certificado de identidad, CA ni confianza global.
La clave y el nombre son declarados por el publicador; la huella se compara
por canal independiente. La autorización sigue siendo local y por SHA exacto.
Formato 6 requiere firma; formatos 1–5 se muestran sin firma y mantienen su
compatibilidad y autorización local. No aceptar silenciosamente una firma
inválida, degradación de firmado a no firmado o cambio de clave al actualizar.

La inspección y la copia del ZIP comprueban firma e inventario; el gestor revalida
la firma del registro y el inventario de los archivos firmados antes de conceder
y al obtener la extracción. La identidad de concesión firmada incluye clave
pública. Se rechazan archivos extra, enlaces y modificaciones con igual tamaño
y fecha. Una alteración del registro que quite la firma no hereda la concesión
anterior. El estado de firma del publicador no afirma que se haya leído el
contenido de la extracción en cada consulta. La seguridad frente a carreras
de modificaciones por una cuenta local comprometida y el aislamiento pertenecen
a P-271; este ítem no implementa protección contra un administrador o usuario
local malicioso ni revocación remota. Se rehashan archivos firmados por bloques;
medir latencia de la autorización y de paquetes grandes en PC.

El empaquetador usa una PEM privada P-256 sin cifrar existente, por ruta, en
carpeta protegida fuera del repositorio. No genera ni imprime claves privadas,
rechaza la clave como destino o miembro de inventario. Ninguna clave de prueba
se publicó: se generan en memoria y, en la prueba de empaquetado, en tmp_path.
No se añadió firma al MCP o CLI de OmniCAD: solo consulta de estado.

## Salidas reales

Python 3.13.5, pytest 9.0.2, cryptography 46.0.4. No se instaló ninguna biblioteca.
Git no puede clonar (DNS). Se copiaron los módulos a /tmp/p269 y se compararon
sus hashes Git con los del repositorio. Coinciden lector de paquetes (antes
del cambio de docstring), firmas, gestor, almacenamiento, API, CLI, empaquetador
y tests de firma, gestor, API y ejemplo. La primera corrida de ECDSA dio
49 passed, 250 warnings in 0.22s; con gestor y almacenamiento reales,
57 passed, 315 warnings in 0.26s. Corrida final:

```
$ python aislar_p269.py
...............................................................          [100%]
=============================== warnings summary ===============================
tests/test_sdk_firmas_nativas.py: 130 warnings
tests/test_sdk_gestor_firmas.py: 65 warnings
tests/test_sdk_api_firma.py: 9 warnings
clon/tests/test_sdk_ejemplo_firma.py: 9 warnings
clon/tests/test_sdk_manifiesto_puertos.py: 120 warnings
  /tmp/p269/omnicad/sdk_paquetes_nativos.py:137: DeprecationWarning: pathlib.PurePath.is_reserved() is deprecated and scheduled for removal in Python 3.15. Use os.path.isreserved() to detect reserved paths on Windows.
    and not PureWindowsPath(parte).is_reserved()

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
63 passed, 333 warnings in 0.30s

$ python -m ruff check .
/opt/pyvenv/bin/python: No module named ruff

$ git ls-remote https://github.com/JerryblackVe/OmniCAD.git HEAD
fatal: unable to access 'https://github.com/JerryblackVe/OmniCAD.git/': Could not resolve host: github.com
```

py_compile de firmas, paquetes, gestor, almacenamiento, herramientas_plugins,
cmd_diagnostico, empaquetar y los cuatro tests locales: exit 0.
El arnés ejecuta criptografía, ZIP, gestor y almacenamiento reales, con
SDK de app sustituido (ID, listado de ruedas y escritura JSON), registro
de herramientas, ejecutor, tareas, diagnóstico y utilidades CLI sustituidos.
La lógica de API/CLI y la inspección de paquetes son reales. Simula win-amd64
para la validación de paquetes de prueba, no ejecuta binarios Windows.
El ejemplo firma un ZIP con archivos sintéticos, no un motor compilado.
No se ejecutó test_sdk_ui_firma.py ni la modificación del ejecutor real.
PySide6 y Ruff no están instalados; no se probó el venv real del usuario,
ni la suite completa ni los scripts de catálogos. No se tocaron
requirements.txt ni PROJECT_LOG.md.

## Lista UX (revisión estática, sin aceptación)

[Fuente única: protocolo UX](../protocolo_ux.md).

1. [ ] Se conserva tarjeta Autorizar, sin otra ventana; verificar.
2. [ ] Aviso y un checkbox, licencias en Más opciones; comprobar distribución.
3. [ ] Aceptar y Cancelar conservados; verificar a 150 %.
4. [ ] Autorizar gris hasta confirmar aviso; firma inválida no habilita.
5. [ ] Sin previa geométrica; se muestra estado y huella; comprobar.
6. [ ] Mensajes por _decir y estado en texto plano; verificar.
7. [ ] Autorizar no cambia documento; renovación de consentimiento probada en gestor.
8. [ ] Tooltips de huella y confirmación; verificar.
9. [ ] Ayuda existente; verificar comprensión.
10. [ ] Herramienta MCP y CLI nuevas; regenerar catálogos.
11. [ ] Simple/experto sin comprobar.
12. [ ] Claro, oscuro y 150 % sin captura; sin estilos propios.
13. [x] Sin animaciones añadidas (diff).
14. [ ] Prueba novato E7/E11 pendiente.
15. [x] Enlace a protocolo.
No se pudo abrir Qt ni invocar impeccable/design:ux-copy.

## Antes de integrar

- Confirmar cryptography y soporte P-256 en el venv de OmniCAD Windows y WSL.
  Si falta, no instalar dependencias sin autorización; no habilitar firma
  sin verificación. Los formatos anteriores conservan aviso sin firma.
- Ruff, tests afectados, suite SDK y test_sdk_ui_firma.py en PC real.
  Medir paquetes firmados grandes y latencia de UI; comprobar estado,
  huella seleccionable, revocación y cambio de versión durante la tarjeta.
- Probar CLI/MCP y ejecución real (incluido rechazo de firma dañada),
  ejemplo compilado, instalador/distribución y regenerar herramientas.md/cli.md.
- Mantener la fila sin verificar hasta los siete criterios. No iniciar P-277.

## Verificación (DeepSeek) — 2026-12-08

Revisión de `git diff main...HEAD` (código de ChatGPT, `403e8c46`) contra los siete criterios, en Windows real,
con `cryptography 50.0.2` y Python 3.12.10 del venv de la PC.

- **Criptografía:** P-256/SHA-256 verifica igual con la 50 que con la 46 que usó ChatGPT. Los seis casos pedidos
  tienen test y se rechazan con un mensaje de 1 renglón, sin Traceback: paquete sin firma (formato 6 → «Firma del
  publicador inválida»; formatos 1–5 → «Sin firma del publicador», explícito y no silencioso), firma de otro
  publicador, un byte del paquete cambiado («Integridad de archivo incorrecta»), manifiesto cambiado, clave pública
  mal formada (mayúsculas o punto degenerado) y firma vacía o truncada.
- **Manifiesto 6: hacía falta.** Sin un formato nuevo no se distingue «no debería tener firma» (1–5, legado) de
  «debería y falta» (6): la ausencia de firma caería en silencio como «sin firma». El 6 exige `publisher` y deja
  1–5 idénticos byte a byte.
- **Arreglos de esta verificación:** (1) `sdk_ejecutor_nativo.iniciar_tarea` solo revalida la firma en registros
  firmados (formato 6); antes rompía `test_errores_de_las_herramientas`. (2) `ui/dialogo_plugins` conserva los
  textos de instalar/actualizar de los paquetes sin firma y deja el aviso del publicador en los firmados y en el
  tooltip; antes rompía `test_nativo_instala_autoriza_configura_y_quita`. (3) Ese test marca el nuevo checkbox de
  confirmación antes de autorizar (criterio 6). (4) Tests nuevos: firma de otro publicador y firma vacía.
- **Doc:** `docs/agentes/herramientas.md` regenerado (470 herramientas, incluye `get_native_publisher_status`) y
  `docs/agentes/cli.md` con `plugin-publisher`. `test_doc_agentes.py` en verde.
- **Salidas reales:** `ruff check .` → `All checks passed!`. `pytest tests/ -q -k sdk` → `643 passed, 12 skipped,
  1 failed`: el rojo es `test_la_tarjeta_corre_aplica_sin_trabar_la_ventana`, timing `fluida()` a 250 ms. En `-k sdk`
  corren antes las pruebas del ejecutor con subprocesos reales y el hueco de la ventana supera 250 ms; el mismo test
  pasa 3/3 aislado y en una corrida de 719 tests donde va antes del ejecutor. Es carga del entorno (fila P-291), no
  el código de P-269: su camino usa `DialogoTareaNativa` con `ejecutor.iniciar_tarea` y `gestor.concedido`
  sustituidos, y no toca los archivos cambiados.
  Doc/claves/seguimiento y los tests de firma/gestor/API/UI/ejemplo: `719 passed, 4 skipped`.
- **Rust:** `src/` del ejemplo no cambió (solo `empaquetar.py`); no se recompiló.
- **Limitaciones:** no se probó Linux/WSL, ni la UI real a 150 %, ni la suite nocturna. El grafo de
  `tests_afectados` elige 974 tests (núcleo); con más de 15 grupos se corre solo el ítem y sus importadores
  directos, según AGENTS.md.
- **Veredicto: INTEGRAR.** Los siete criterios se cumplen; el único rojo es un flake ajeno (P-291).

## Cierre — 2026-12-12

Ya estaba en `main` (merge de `item/P-269`, veredicto INTEGRAR). Se repitió la verificación con el venv real (ruff, tests de firma, gestor, API, UI, ejemplo, doc de agentes y seguimiento) y se borró la fila de `despues.md`.
