# P-273 · Verificación pendiente de la interfaz

Rama: trabajo/chatgpt-P-273. Base: 2f7b52df.
La tabla de formatos está en sdk_paquetes_nativos.py; no importa OCC hasta leer/escribir. El lector acepta el formato 2 en esta rama; no integrar hasta que Claude verifique los criterios completos.

Pruebas ejecutadas en Linux, Python 3.13.5: `63 passed in 0.10s` con arnés local (no clonado, módulos geométricos y catálogo sustituidos; solo se ejecutó el bloque de la tabla de formatos, no el lector ZIP completo). `py_compile` de sdk_tareas_nativas.py, herramientas_plugins.py y test_sdk_registro_formatos.py sin errores.
Ruff: `No module named ruff`. PySide6: `ModuleNotFoundError: No module named 'PySide6'`. Git directo: `Could not resolve host: github.com`.
Los tests nuevos de Qt no se ejecutaron. No se midió latencia, no se probó Windows ni Linux con systemd y OCC.

## Lista de control UX

Referencia: [protocolo UX](../protocolo_ux.md). Inspección estática no equivale a aceptación visual.

1. Una tarjeta: se reutiliza DialogoTareaNativa; falta evidencia visual.
2. Hasta 5 campos: VISIBLES, sección Más opciones; test_p273_tarjeta_puertos pendiente.
3. Pie fijo: _pie fuera del área desplazable; falta captura a 150 %.
4. Valores iniciales: _selector y _validar_campos; test Qt pendiente.
5. Previa: se conserva SIN_PREVIA; falta comprobar.
6. Mensajes: se reutiliza _decir; verificar largo y estilo.
7. Deshacer: Sesion.transaccion en _aplicar_puertos; falta prueba real de varias salidas y Ctrl+Z.
8. Tooltips: controles y botones con texto; revisar en ventana.
9. Ayuda: _pie existente; revisar texto y visibilidad.
10. Atajos/cinta: sin comando nuevo; API y CLI modificadas, falta regeneración y regresión.
11. Modos simple/experto: sin comprobar.
12. Temas y letra 150 %: sin comprobar; no se añadieron estilos explícitos.
13. Animación: ninguna nueva.
14. Novato: pendiente E11.
15. Fuente de reglas: enlace al protocolo, no se cambió la fuente.

Riesgos para revisar: en la sexta etapa se añadió un evento de cancelación durante la preparación de los puertos v2. Se comprueba antes de cada copia, después de la última y antes de lanzar el proceso; una cancelación que coincida con el propio lanzamiento solicita cortar el motor. No se verificó esa carrera con procesos reales. No hay evidencia de que el cuadro de autorización con muchas tareas entre en la pantalla. El diseño mantiene la API de una sola salida para formato 1.

Revisión estática: se corrigió el cambio de una tarea con campos incompletos a una antigua (botón Correr) y el orden de publicación/cancelación del trabajo recién lanzado. Prueba Qt añadida para el cambio de tarea; pendiente de ejecución.

## Sexta vuelta · entrega a Claude

El manifiesto acepta format 1 y 2, el ejemplo Rust declara unir_mallas (2 entradas y 2 salidas), se actualizó la guía
y se mantuvieron los tests anteriores de ejecución del ejemplo con un paquete explícitamente format 1.
No se cambiaron sus aserciones. Se agregó un caso de ejecución real, API, CLI y deshacer del ejemplo format 2,
y un caso de cancelación con dos copias que comprueba la limpieza del ejecutor. Ambos quedan pendientes.

Salida real de pytest en el entorno Linux con Python 3.13.5 (arnés local, sin repositorio clonado):

```
........................................................................ [ 97%]
..                                                                       [100%]
=============================== warnings summary ===============================
clon/tests/test_sdk_manifiesto_puertos.py: 54 warnings
  /tmp/p273/omnicad/sdk_paquetes_nativos.py:74: DeprecationWarning: pathlib.PurePath.is_reserved() is deprecated and scheduled for removal in Python 3.15. Use os.path.isreserved() to detect reserved paths on Windows.
    and not PureWindowsPath(parte).is_reserved()

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
74 passed, 54 warnings in 0.13s
```

De los 74: 41 del contrato de puertos, 5 de Trabajo con motor/lector sustituidos, 11 de API/CLI con catálogo
sustituido, 6 del registro con geometría sustituida y 11 de manifiestos/cancelación (lector ZIP completo y
empaquetador reales, archivos de prueba inertes; no se ejecutó un motor). El arnés no está publicado.
Se verificaron hashes de blobs de los archivos copiados: sdk_paquetes_nativos.py 72649998fc15851d7647751bcb1e0d229b763aea,
sdk_puertos_nativos.py 882dde3ae4afee9eaa617f1cb0e9d0d6eee5af66, sdk_tareas_nativas.py 651244cebad3e6365ce1e994952ba0e9a7fa2633,
empaquetar.py 705618ebd81ba5824de57e40133936c48319704f, test_sdk_manifiesto_puertos.py 884105ed1089364ccf406a33ec353cff1908a001.

`python -m ruff check omnicad tests clon/tests`: `/opt/pyvenv/bin/python: No module named ruff` (exit 1).
`py_compile` del lector, helper, Trabajo, API, CLI, empaquetador y test nuevo: exit 0.
No se ejecutaron Rust (sin cargo ni rustc), PySide6, OCC, el ejecutor real ni tests_afectados.py. No se regeneraron
docs/agentes/herramientas.md ni cli.md: falta el entorno del repositorio. Falta comprobar compatibilidad de
todos los llamadores y test_doc_agentes.py, test_seguimiento.py, test_claves_comandos.py y test_b951_plugin_apagado.py.

### Revisión y entrega

- La cancelación de preparación v2 corta antes de lanzar si se solicitó mientras se escribían las entradas.
  El caso que comprueba la limpieza por el ejecutor está añadido pero no ejecutado.
- Los resultados múltiples pueden aumentar la memoria del proceso CAD; medir casos grandes con ocho salidas.
- El control de rutas no es aislamiento de procesos; P-271 sigue pendiente. No autorizar paquetes desconocidos.
- Verificar las tarjetas con muchos puertos/tareas, tema claro/oscuro, letra 150 %, una aplicación y Aplicar todo,
  exportación, revocación, cancelación y E11.
- Regenerar catálogo con las herramientas del repositorio, correr Ruff, tests afectados, el caso Rust en Windows
  y Ubuntu 24.04 con systemd. Comprobar los siete criterios del plan, incluido CLI, MCP y deshacer.
- Se alcanzó el tope de seis vueltas. No se cerró P-273, no se empezó P-274 ni se tocó main.
  Veredicto: no integrar hasta completar la verificación y resolver los fallos que aparezcan.

### Verificación de Claude (2026-12-08): integrar

- Revisado el diff contra los 7 criterios y los casos límite: todos cubiertos por tests.
- Ruff limpio. Tests SDK y doc en Windows: 388 OK, 3 saltados (solo Linux). En WSL Ubuntu 24.04 como usuario común,
  con `cargo build` del ejemplo: 208 OK, 2 saltados (solo Windows).
- Doc regenerada (`herramientas.md`) y `cli.md` con `--input`, `--apply [puerto,…]` y `--export-port`.
- Arreglo: las filas Aplicar/Exportar quedaban tapadas por el scroll de los campos; ahora van fuera del scroll y la
  tarjeta crece (`test_p273_filas_de_resultados_a_la_vista`).

Lista de control UX (`docs/protocolo_ux.md`). Capturas en `evidencias/p273_tarjeta/` (claro 100 y 150 %, oscuro; estilo Fusion):

1. 1 tarjeta: entradas, resultados y botones en la misma tarjeta (capturas). ✓
2. ≤ 5 campos visibles: 6 puertos muestran 5 y «Más opciones» (`test_p273_tarjeta_puertos`). ✓
3. Correr / Aplicar todo abajo a la derecha, Cancelar al lado, a la vista también al 150 % (captura `claro_moderno_150_*`). ✓
4. Sin tocar nada: con los cuerpos ya elegidos, Correr queda habilitado y da resultado. ✓
5. Previa: «Previa no disponible: el motor corre fuera de OmniCAD». ✓
6. Error de 1 renglón: «La tarea no devolvió «Unión»» (tests); no hay dibujo que marcar. ✓
7. Deshacer: Aplicar todo corre en una sola transacción; e2e +1 paso y deshacer. ✓
8. Tooltips en Aplicar, Exportar y Aplicar todo. ✓
9. «?» de ayuda presente (sin cambios). ✓
10. CLI y MCP al día (`--input`, `--apply`, `--export-port`; doc regenerada). ✓
11. Modo simple y experto: la tarjeta es la misma en los dos. ✓
12. Tema claro, oscuro y letra 150 %: capturas de los tres; el diff no trae `#rrggbb` ni `border-radius`. ✓
13. Sin animaciones. ✓
14. Prueba del novato: pendiente para E7/E11. ⚠
15. Sin reglas copiadas: solo se enlaza el protocolo. ✓
