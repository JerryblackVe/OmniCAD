# P-274 · Verificación pendiente

Rama trabajo/chatgpt-P-274, base d550a3bb. Quinta vuelta. No integrar todavía: manifiesto 3 deshabilitado.

Pruebas aisladas (Python 3.13.5, Linux): `111 passed in 0.27s`. Se ejecutó el mismo arnés de la cuarta vuelta
con tres pruebas nuevas de vista previa y una aserción de caché de Trabajo. Motor, OCC, catálogo y utilidades de CLI
sustituidos; lector, puertos, Trabajo y lógica API/CLI reales. No se ejecutaron los tests Qt ni de documento real.
`python -m ruff check .`: `/opt/pyvenv/bin/python: No module named ruff`.
`py_compile` de sdk_datos_nativos.py, sdk_tareas_nativas.py y sus dos tests modificados: exit 0.
No se compiló ni se ejecutó la UI. PySide6: ModuleNotFoundError.

Decisiones: vistas de texto, máximo 20 filas CSV, 128 caracteres por celda (con marca si se recorta), 32.000 caracteres totales;
JSON con sangría, hasta 200 líneas y 32.000 caracteres. Para JSON de más de 1 MiB, se indica exportar.
Se calculan en el hilo de Trabajo, no en cada actualización de ventana. Los archivos originales se eligen con
un diálogo, se recuerda la última carpeta de datos. Los parámetros numéricos se envían en su unidad declarada.
Falta medir memoria y latencia con entradas y salidas en sus topes. No hay evidencia de transacciones reales.

## Lista de control UX

Referencia [protocolo UX](../protocolo_ux.md). Inspección estática, no aceptación visual.

1. Una tarjeta: se reutiliza DialogoTareaNativa; no hay nueva tarjeta de resultados. Pendiente comprobar.
2. Cinco campos: VISIBLES y Seccion existente; pruebas de Qt pendientes.
3. Pie fijo: se conserva fuera del scroll; verificar letra 150 %.
4. Valores iniciales: archivo obligatorio vacío deshabilita Correr; parámetros fijos; test Qt pendiente.
5. Previa: motor externo, aviso SIN_PREVIA; vistas de datos tras finalizar; probar en Qt.
6. Mensajes: _decir existente y texto plano; comprobar largo, color y estilo.
7. Deshacer: Sesion.transaccion y aplicar_parametros existentes; falta prueba real con Ctrl+Z.
8. Tooltips: elegir, quitar, aplicar, exportar y vista previa; revisar en ventana.
9. Ayuda: _pie actualizado para datos; falta comprobar en ventana.
10. Atajos/cinta: sin comando nuevo de ventana; API y CLI modificadas, catálogo sin regenerar.
11. Modos simple y experto: sin comprobar.
12. Tema claro, oscuro y 150 %: sin comprobar; sin estilos propios.
13. Animaciones: ninguna añadida.
14. Novato: pendiente E11 con OK de Gerardo.
15. Fuente de reglas: enlace al protocolo; no se modifica.

Falta ejemplo Rust, manifiesto 3, guía, CHANGELOG, catálogo generado, pruebas afectadas y ejecución real.
