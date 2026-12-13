# SDK 2.1 · Prueba del novato (E7)

Ítem P-293. Filas probadas: P-273, P-274, P-275, P-276, P-279, P-283 ([mejoras](../seguimiento/mejoras.md)).
Base `main` e871c92a + rama `item/P-293`. Guion: [scripts/prueba_ui/sdk21_novato.py](../../scripts/prueba_ui/sdk21_novato.py).
Capturas y resultados (fuera de git): `evidencias/sdk21_novato_2026-12-09/final/` (un `resultados_<tema>_<escala>.json` por corrida).

## Cómo se probó

- Motor Rust real de [motor_nativo](../../clon/tests/plugins_prueba/motor_nativo) compilado (`cargo build --release --offline`) e instalado y autorizado
  en una carpeta de datos temporal (nunca la del usuario). Aislamiento Linux real (`linux-namespaces`).
- Eventos simulados al widget con QTest (nunca el cursor real): foco, `keyClicks` en cada campo, Enter, Esc, Tab, clics en botones,
  ventana chica (420×260), dos corridas seguidas, cerrar con la tarea en curso, caída del proceso a propósito (`os._exit`).
- 4 corridas completas: tema oscuro y claro × 100 % y 150 % (`QT_SCALE_FACTOR=1.5`), con la hoja de estilos real de la app
  (`temas.aplicar_a_app`), pantalla virtual de 1920×1080 (Xvfb). Cada corrida son ~68 casos y tarda ~40 s.
- ⚠ Linux: letra DejaVu (la app pide Segoe UI), más ancha que la de Windows. Los recortes por ancho se miraron con eso en cuenta.
- ⚠ Para que el aislamiento ande hubo que poner `kernel.apparmor_restrict_unprivileged_userns=0` en la VPS (con el OK de Gerardo, temporal); se devolvió a 1 al terminar.

## Resultado por ítem

| Fila | Qué se hizo | Resultado |
|---|---|---|
| P-273 puertos con nombre | «Unir mallas» (A y B → unión y copia de A), «Estadísticas» (archivo CSV → resumen y tabla), «Campo de altura» (una pieza → VTK y VTU) | Gris con motivo hasta elegir A y B; sale con las dos salidas; «Aplicar todo» suma las dos mallas y un solo Deshacer las quita juntas |
| P-274 JSON y CSV | 9 CSV: normal, vacío, solo título, columna constante, `;`, 1e308, `nan`/`inf`, 6000 filas, binario | Vacío y binario: error de 1 renglón en la tarjeta («CSV sin encabezado, fila 1», «CSV no es UTF-8, fila 1»); el resto corre; sin pares numéricos el gráfico queda en gris con motivo |
| P-275 VTK/VTU/G-code | Campo de altura (tabla de campos, mínimo y máximo) y «Vaso por capas» (resumen de capas y caja) | Bien tras la corrección de ancho (abajo) |
| P-276 diagnóstico | Panel de plugins: elegir motor, Diagnosticar, Esc | Termina y muestra «Prueba aprobada»; Esc cierra |
| P-279 trabajos guardados | Historial, «Volver a correr», optimización, caída a propósito | Un trabajo interrumpido aparece con «⚠ Trabajo interrumpido: volvé a correrlo», «Ver» en gris y «Volver a correr» activo |
| P-283 gráfico | VTK y VTU: 4 vistas × 2 campos; CSV; exportar SVG por API | Mapa de color y leyenda bien; SVG nuevo escrito y no se sobrescribe (`FILE_EXISTS`) |

Valores raros en «Escala» (vacío, `0`, `-5`, `abc`, `99999999999`, `1e9`, `2,5`, `2.5`): el campo no deja escribir lo inválido y al salir vuelve al último valor bueno. ⚠ `2,5` dio 25 con la configuración regional de Linux (C); con coma decimal de Windows hay que mirarlo en E11.

## Fallas y su destino

| Hallazgo | Destino |
|---|---|
| Con «Más opciones» abierto (gráfico, historial, tablas) la tarjeta quedaba de 411 px y «Ver gráfico», «Ver / Volver a correr / Optimizar…» y las columnas Mínimo y Máximo quedaban tras una barra horizontal | **Corregido** aquí: `_crecer` también ensancha, la tabla de campos pide su ancho y el gráfico avisa (`graficado`) para que la tarjeta crezca. Test `tests/test_p293_tarjeta_crece.py` |
| La tarjeta de optimización salía de ~265 px: «Estado» y «Valor» fuera de vista, y el resultado en 3 renglones tapado | **Corregido**: ancho mínimo de 70 letras y alto de 3 renglones para el estado |
| 6 tareas a la vez: 2 fallan con «No se pudo controlar la cola de motores» y una espera más de 40 s | Fila B-1078 (núcleo: no se tocó) |
| `test_p270_mcp_cli_reuso_y_repeticion` rojo en la VPS Linux, también en `main` limpio | Fila B-1080 |
| Un resultado que rompe la pieza se rechaza bien, pero el aviso corta a 60 letras y esconde el motivo | Fila B-1079 |
| En Ubuntu 24.04 el aislamiento queda gris con «No disponible: aislamiento Linux», sin decir que es AppArmor | Fila P-389 |
| La tarjeta muestra el gráfico pero no se puede guardar el SVG desde ella (solo MCP/CLI) | Fila P-390 |

Observaciones sin fila: con la tarjeta al 150 % en una pantalla de 1080 p el tope de altura (80 %) deja el gráfico a medias y hay que bajar el scroll; los datos de «Vaso por capas» con radio y altura 1000 tardan ~40 s en «Revisando el resultado…».

## Pendiente (no se pudo hacer acá)

- ⚠ Windows real con Segoe UI y coma decimal, y el tiempo de una persona nueva (UX-19, la «tarea de 1 minuto»): E11. Aquí solo se midió la máquina: abrir, teclear, Enter y Aplicar tardan menos de 1 s.
- ⚠ Cursor real, arrastre de asas y foco real de Windows: no se movió el cursor.
- ⚠ Modo simple y experto de la cinta, atajos y «?»: las tarjetas de plugins no los cambian; no se probaron.

## Lista de control (docs/protocolo_ux.md)

1. [x] 1 tarjeta: «Correr tarea» abre una sola; las vistas de datos van dentro de «Más opciones» (`final/*_40_campo_listo.png`).
2. [x] ≤ 5 campos visibles: Tarea, cuerpos o archivo y argumentos; lo demás en «Más opciones» con resumen (`*_10_escalar_inicial.png`).
3. [x] Aceptar abajo a la derecha, también al 150 % (`*_1.5x_13_escalar_listo.png`, `*_1.5x_74_optimizar_valida.png`).
4. [x] Sin tocar nada corre con los valores por defecto; sin A y B queda gris con motivo (`*_65_unir_inicial.png`).
5. [x] «Previa no disponible: el motor corre fuera de OmniCAD» a la vista.
6. [~] Errores de 1 renglón con ícono y ≤ 60 letras, pero B-1079: el recorte esconde la causa; en rojo en el dibujo no aplica (no hay dibujo).
7. [x] Aplicar es un paso y se deshace (`unir`, `parámetros`); un valor que rompe la pieza se rechaza sin cambiar nada.
8. [x] Tooltips en los botones de la tarjeta (Ver, Volver a correr, Optimizar…, Exportar…); gris con «No disponible: …» (`dialogo_tarea_nativa.py`).
9. [ ] «?» de ayuda: está en el pie de cada tarjeta; el texto no se revisó.
10. [ ] Atajo y cinta: no tocados; MCP/CLI ya existen (`visualize_plugin_data`, `start_plugin_task`).
11. [ ] Modo simple y experto: no aplica a estas tarjetas.
12. [x] Tema claro y oscuro y letra 150 %, plataforma Qt `xcb` (no `offscreen`), sin `#rrggbb` nuevos (`final/claro_1.5x_*`, `final/oscur_1.5x_*`).
13. [x] Sin animaciones nuevas.
14. [~] Prueba del novato: hecha por script en Linux; falta la persona real (E11), ver Pendiente.
15. [x] Nada del protocolo copiado: solo enlaces.
