# P-273 · Verificación pendiente de la interfaz

Rama: trabajo/chatgpt-P-273. Base: 2f7b52df.
La tabla de formatos está en sdk_paquetes_nativos.py; no importa OCC hasta leer/escribir. El formato 2 todavía se rechaza al instalar. No integrar este avance aislado.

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

Riesgos para revisar: la cancelación mientras se copian entradas solicita cancelar apenas el lanzador devuelve el trabajo (el motor podría arrancar brevemente); no se ha verificado con procesos reales. No hay evidencia de que el cuadro de autorización con muchas tareas entre en la pantalla. El diseño mantiene la API de una sola salida para formato 1.

Revisión estática: se corrigió el cambio de una tarea con campos incompletos a una antigua (botón Correr) y el orden de publicación/cancelación del trabajo recién lanzado. Prueba Qt añadida para el cambio de tarea; pendiente de ejecución.
