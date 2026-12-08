# P-283 · Visualización científica: entrega para verificar

Base `adb1cbd307064ad6874844fbc22a0f290ef256a3`. Rama `trabajo/chatgpt-P-283`.
Commit de código `750f1147963455c9ec0997f1a7f883e139a31db7`. Encargo en sección 12 del [plan](SDK_2.1_plan.md), publicado antes de programar.
No incorpora P-279 ni modifica el lector científico de P-275.

## Contrato y alcance

- Mapa de puntos con campo escalar por nombre y asociación; celdas por promedio de vértices, no una superficie interpolada. Proyecciones ortográficas; mismo factor de escala en ambos ejes; leyenda del rango completo. No dibuja vectores ni G-code.
- CSV: dispersión, índices de columna desde cero, fila desde uno, pares inválidos omitidos con conteo; muestra determinista, rango completo. Valores originales intactos. Los números CSV se interpretan como float de Python (no precisión decimal arbitraria).
- SVG propio con XML escapado, sin scripts ni recursos externos, destino nuevo exclusivamente; es vista acotada, no geometría ni exportación completa. UI usa QtSvgWidgets si está disponible; si falta, controles deshabilitados. No hay dependencias nuevas.
- MCP y CLI de archivo, modelo JSON y SVG. La UI prepara el modelo y el SVG en hilo de trabajo al pulsar Ver gráfico. No aplica nada al documento. Los trabajos siguen siendo de sesión según la base.
- Límite de 5000 puntos dibujados, no límite de tiempo de lectura; CSV recorre todas las filas válidas para hallar rango y muestra. Se mide por separado de los lectores. No se promete fluidez de archivos máximos ni del render Qt.

## Pruebas realizadas

En copia aislada de módulos de la base (sin motor ni Qt); los blobs del lector coinciden con main y los hashes de los tres archivos nuevos/modificados probados de API/CLI y pruebas coinciden con el commit. Python 3.13.5. NumPy disponible, sin instalación adicional.

```
$ PYTHONPATH=. python -m pytest tests/test_sdk_visualizacion_nativa.py -q -p no:cacheprovider
................                                                         [100%]
16 passed in 0.14s

$ python aislar.py
......................                                                   [100%]
22 passed in 0.15s

$ python -m ruff check omnicad/sdk_visualizacion_nativa.py tests/test_sdk_visualizacion_nativa.py
/opt/pyvenv/bin/python: No module named ruff

$ python -c 'import PySide6'
ModuleNotFoundError: No module named 'PySide6'
```

Las 22 pruebas incluyen las 16 primeras. El arnés reemplaza registro de herramientas, errores, SDK, gestor/ejecutor, núcleo geométrico, operaciones y utilidades de CLI; ejecuta los lectores de datos, modelo, SVG, funciones API y parser CLI reales. No equivale a un arranque de OmniCAD ni una sesión MCP real. Incluye VTK/VTU equivalentes, centro de celda, constantes, extremos, proyecciones, campos inválidos, CSV con filas inválidas, determinismo, límites, XML escapado, destino existente y fuentes API excluyentes. py_compile de cálculo, API, CLI y los dos tests aislados sin errores.

Medición de una tabla sintética constante de 100000 filas, con datos ya leídos, incluyendo modelo y SVG:
```
100000 filas: 5000 muestras, 295812 bytes SVG; 0.653s; pico tracemalloc 3.56 MiB (datos ya leídos)
```
No es una medida de RSS ni de lectura de archivos, ni del renderizado en ventana.

## Pendientes de aceptación

- Ejecutar tests SDK afectados en Windows y WSL, incluido el test de tarjeta ampliado; comprobar regresiones de las salidas G-code, VTK/VTU y CSV. Ruff no disponible aquí.
- Verificar registro MCP y ejecución CLI sin sustituciones, reconstruir catálogos generados de API/CLI conforme al procedimiento del repositorio (no se editaron a mano).
- Probar ejemplo Rust campo_altura y estadisticas reales, rango y asociación, archivos exportados, cambios de campo y proyección, SVG y geometría no modificada.
- Pruebas reales de UI/QtSvg: escalado, etiquetas largas, temas, navegación, cierre durante el cálculo, control deshabilitado si falta QtSvg y datos grandes. El SVG usa los colores del tema al pulsar el botón; para actualizar tras cambiar tema, recalcular. Los puntos superpuestos no tienen selección individual ni tooltip; no se presenta como una malla continua.
- Medir archivos máximos y rejillas grandes de celdas; posible tiempo de cálculo prolongado para celdas grandes. Revisar precisión espacial en coordenadas con desplazamiento extremo y diferencias minúsculas, y saturación visual con muestras densas. No se probó lectura de formatos nuevos porque no se modifica.
- No se pudo ejecutar la suite completa ni regenerar catálogos sin el entorno del proyecto. No se cierra el ítem.

## Lista UX (docs/protocolo_ux.md)

1. Acceso en tarjeta de resultado existente: implementado; pendiente verificación visual.
2. Selección campo/columnas: implementada; pendiente uso real.
3. Proyección: implementada; cuatro proyecciones probadas en cálculo.
4. Estado durante cálculo: implementado; pendiente Qt.
5. Errores comprensibles: implementado; verificar textos en UI.
6. No disponible en gris y motivo: implementado; verificar.
7. Sin cambios al documento: por diseño; falta prueba integrada.
8. Sin trabajo pesado en repintado: cálculo bajo demanda; verificar.
9. No bloquea UI: hilo de trabajo; medir en Qt.
10. Escalado 150%: pendiente.
11. Temas claro/oscuro: pendiente; tokens al generar SVG.
12. Navegación y controles: pendiente revisión visual y teclado.
13. Sin dependencias nuevas: no cambia manifiestos ni dependencias.
14. MCP/CLI: pruebas aisladas; pendientes registro real y catálogos.
15. Ejemplo y guía: documentados; pendiente ejecución motor real.

Entrega parcial de aceptación, no marcada como terminada.

## Verificación (DeepSeek) — 2026-12-08

Revisión de `git diff main...HEAD` (ChatGPT, commits `750f1147` y `2689c1fa`) contra los siete criterios y los casos
límite, en Windows real, con Python 3.12.10 del venv de la PC. La mezcla de `main` (P-269) quedó resuelta conservando
las dos partes; el encargo de P-269 es la §10 y el de P-283 la §12, sin colisión de números.

- **Criterio 1.** VTK y VTU del mismo triángulo dan el mismo modelo; rango y colores de mínimo, medio y máximo; la
  celda se dibuja en el promedio de sus vértices; las cuatro proyecciones quedan acotadas con la misma escala
  (`test_rejillas_equivalentes`, `test_extremos`).
- **Criterio 2.** Faltaban casos: agregué campo constante (color medio), un solo punto (centrado), puntos
  coincidentes, rejilla vacía y campo vectorial (rechazo), extremos ±1e308 serializables sin NaN/infinito, y leyenda
  con el rango completo aunque la muestra sea 1 de 3 (`test_campo_constante_un_punto_y_coincidentes`,
  `test_leyenda_y_textos_seguros`).
- **Criterio 3.** CSV de 1000 filas con encabezados repetidos, X por fila y por columna, Y elegible, `nan`/`inf`/vacío
  omitidos y contados, rangos exactos (`test_csv`, `test_csv_grande_y_constante`, `test_csv_sin_filas`).
- **Criterio 4.** 9000 filas con tope 5000 y SVG de menos de 600 kB, determinismo (misma llamada, mismo modelo) y
  rango completo con muestra recortada; el CSV se recorre en streaming, sin copiar los arreglos completos. La
  medición de la entrega (100000 filas: 0,65 s y 3,56 MiB de pico, con los datos ya leídos) no se repitió.
- **Criterio 5.** El mismo archivo por MCP y por un trabajo listo dan el mismo modelo; SVG válido sin HTML ni scripts,
  con `<b>&ñ` escapado; no modifica el archivo original. **Arreglo:** un destino existente devolvía
  `OPERATION_FAILED` con el texto inglés de `FileExistsError`; ahora es `FILE_EXISTS` con «Ya existe el archivo: …» y
  pistas propias (`test_no_sobrescribe_svg`).
- **Criterio 6.** **Arreglo de regresión:** la tarjeta leía `salida["resultado"]` para todo CSV y rompía
  `test_p274_tarjeta_datos`, `test_p274_previas_a_la_vista` y `test_la_tarjeta_corre_aplica_sin_trabar_la_ventana`
  (KeyError); ahora el gráfico solo se agrega si la salida trae un `Datos`. Tests nuevos en
  `test_sdk_ui_visualizacion.py`: controles grises con motivo (sin campos escalares, CSV sin filas) y «Ver gráfico»
  deja el SVG cargado y válido y vuelve a habilitar los controles. Cambiar campo, proyección y columnas se cubre en
  el modelo; el 150 % y el render en la ventana real quedan como limitación de entorno (igual que en P-269).
- **Criterio 7.** `ruff check .` limpio; `pytest -k sdk` con 674 pasan; catálogos regenerados (`herramientas.md`, 471
  herramientas, incluye `visualize_plugin_data`) y `cli.md` con `plugin-plot`; guía, CHANGELOG y ejemplo al día; sin
  dependencias nuevas; P-279 intacto. El `src/` del ejemplo Rust no cambió: no se recompiló.

- **Salidas reales:** `ruff check .` → `All checks passed!`. `pytest tests/ -q -k sdk` → `1 failed, 674 passed,
  12 skipped, 14854 deselected in 79.79s`; el rojo es `test_la_tarjeta_corre_aplica_sin_trabar_la_ventana`
  (`fluida()`), el flake P-291 ya registrado: pasa aislado. Los tests propios de P-283: `31 passed`.
- **Limitaciones:** no se probó Linux/WSL, ni la UI al 150 %, ni el ejemplo `campo_altura`/`estadisticas` de punta a
  punta hasta el gráfico, ni la suite nocturna.
- **Veredicto: INTEGRAR.** Los siete criterios se cumplen; el único rojo es el flake ajeno P-291.

