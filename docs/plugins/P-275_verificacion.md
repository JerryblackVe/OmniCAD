# P-275 · Verificación

Base: `8b48ac2e97bd29fc505b8b6a69c8d15bfaecdd5a`. Rama: `trabajo/chatgpt-P-275`.
Quinta vuelta: `e9debd2bc26f81396e938c5b4ba662a4bf1f7128`. Sexta vuelta: formato 4 habilitado en la rama, no integrar hasta verificar los pendientes.

## Pruebas ejecutadas en la quinta vuelta

Python 3.13.5 en Linux. Copias locales en /tmp/p275; no hay clon completo. El arnés
aislar_api.py sustituye motor, núcleo, timeline, catálogo y utilidades CLI, pero ejecuta
lectores, registro, puertos, Trabajo y lógica API/CLI reales. Los tres blobs API/CLI/test
coinciden con los hashes del candidato remoto.

```
$ python aislar_api.py
........................................................................ [ 42%]
........................................................................ [ 84%]
..........................                                               [100%]
170 passed in 0.97s
$ python -m ruff check .
/opt/pyvenv/bin/python: No module named ruff
```

`python -m py_compile omnicad/api/herramientas_plugins.py omnicad/cli/cmd_plugin.py tests/test_sdk_api_ciencia.py`:
exit 0. No se ejecutaron pruebas de interfaz, OCC/documento, motor real ni catálogo.
PySide6 no está instalado. Cargo tampoco. Las nueve pruebas de 3MF de la cuarta vuelta
se probaron en un extracto del lector con NumPy; no se incluyeron en esta ejecución.

## Decisiones de la quinta vuelta

MCP devuelve lines para G-code y rows/association para VTK/VTU; field opcional indica
un campo existente. CLI solo envía field si se pide; no cambia la llamada anterior.
can_apply considera el formato real de las salidas y el permiso correspondiente.
3MF suma objects al resumen. La tarjeta conserva el selector de archivos de P-274;
muestra dimensiones de caja G-code con coordenadas en tooltip, y tabla de campos
de solo lectura con nombre, asociación, componentes y extremos. La tabla usa
metadatos ya calculados en Trabajo; no parsea el archivo. Se admite exportar mallas
como STL/3MF y formas como STEP/BREP. No se promete visualización en el visor.

## Lista UX · inspección estática, sin aceptación

Referencia: [protocolo UX](../protocolo_ux.md).

1. [ ] Una tarjeta: se conserva DialogoTareaNativa; verificar.
2. [ ] Cinco campos: VISIBLES y Más opciones conservados; verificar.
3. [ ] Pie fijo: se conserva; revisar letra 150 % y scroll.
4. [ ] Valores iniciales: selector obligatorio de P-274; probar vacíos.
5. [ ] Previa: SIN_PREVIA para el motor, resumen después de correr; verificar.
6. [ ] Errores: _decir existente; verificar longitud, icono y color.
7. [ ] Deshacer: se conserva transaccion; falta prueba real de geometría.
8. [ ] Tooltips: permiso, exportación, caja, tabla; verificar.
9. [ ] Ayuda: pie de la tarjeta existente; verificar.
10. [ ] Cinta y atajos: sin comando de ventana nuevo. Catálogo API/CLI por regenerar.
11. [ ] Modo simple/experto: sin comprobar.
12. [ ] Claro, oscuro, sistema y 150 %: sin comprobar. Sin estilos propios nuevos.
13. [x] Animaciones: ninguna añadida (diff).
14. [ ] Novato: pendiente E11.
15. [x] Fuente de reglas: enlace al protocolo, sin copiar reglas.

No se pudo invocar impeccable/design:ux-copy ni abrir la ventana en este entorno.

## Pendiente antes de integrar

Ejemplos Rust, manifiesto 4, guía, CHANGELOG, regeneración de catálogos.
Pruebas completas SDK afectadas en Windows/Linux, geometría real y deshacer, UX y seguridad/memoria.
Revisar límites de memoria pico de rejillas y páginas grandes, expansión de componentes 3MF,
exportación con muchos grupos, long binario de VTK en Windows y variantes de escritores.


## Sexta vuelta · traspaso a Claude

Código y pruebas: `9cfcf6a0e9196ec0cb7f6457282e2687d072ca75`. Manifiesto 4 habilitado; ejemplos Rust campo_altura
y espiral, guía y CHANGELOG actualizados. Se agregaron tres pruebas de archivo borrado
entre selección y preparación. El ejemplo usa STL binario, tres puntos por triángulo,
72 segmentos por capa, 0,05 mm de extrusión por mm de cuerda, altura de la última capa
recortada y tope de 20.000 capas. El empaquetador conserva explícitamente formatos 1–3.

### Salidas reales

En /tmp/p275, Python 3.13.5. `git ls-remote` falla por DNS (Could not resolve host: github.com);
se trabajó con la conexión GitHub, copiando módulos al entorno local y comprobando hashes.
La primera repetición del arnés previo dio 170 passed in 0.90s. Las pruebas ZIP de los
cuatro formatos (dos plataformas) y del mismo 3MF en v3/v4 dieron 17 passed, 96 warnings
in 0.10s. El arnés final incorpora esas pruebas, sin sustituir el lector ZIP ni los lectores
científicos; sigue sustituyendo motor, núcleo, timeline, catálogo y utilidades CLI.
No incluye los nueve tests 3MF de extracto de la cuarta vuelta ni las pruebas reales del documento.
Se ajustó VERSION del arnés al valor 0.4.0 del repositorio. Los hashes de los cuatro archivos
Python modificados y probados en esta vuelta coinciden con el commit.

```
$ python aislar_final.py
........................................................................ [ 37%]
........................................................................ [ 75%]
..............................................                           [100%]
=============================== warnings summary ===============================
clon/tests/test_sdk_manifiesto_puertos.py: 96 warnings
  /tmp/p275/omnicad/sdk_paquetes_nativos.py:136: DeprecationWarning: pathlib.PurePath.is_reserved() is deprecated and scheduled for removal in Python 3.15. Use os.path.isreserved() to detect reserved paths on Windows.
    and not PureWindowsPath(parte).is_reserved()

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
190 passed, 96 warnings in 0.92s
```

```
$ python -m ruff check .
/opt/pyvenv/bin/python: No module named ruff
$ cargo test --offline
bash: line 1: cargo: command not found
```

py_compile de sdk_paquetes_nativos.py, empaquetar.py, test_sdk_manifiesto_puertos.py y
test_sdk_datos_ciencia.py: exit 0. No se compiló Rust ni se ejecutaron los tests de motor real.
No se ejecutó Ruff, PySide6, la suite completa ni el núcleo OCC completo (OCP instalado,
pero no hay clon completo); no se regeneraron herramientas.md y cli.md.
No se tocó PROJECT_LOG.md.

### Antes de integrar

- Compilar cargo test --offline y cargo build --release --offline. Correr
  test_sdk_ejemplo_ciencia.py, con los límites del ejecutor real en Windows y WSL.
- Correr todos los test_sdk_*.py y tests afectados, Ruff, test_doc_agentes.py,
  test_seguimiento.py, test_claves_comandos.py y test_b951_plugin_apagado.py.
  Regenerar herramientas.md y cli.md con sus scripts.
- Ejecutar test_sdk_geometria_formatos.py, test_sdk_3mf_seguridad.py y test_malla.py.
  Falta prueba con motor eco real de 3MF y BREP; las pruebas geométricas añadidas son
  de adaptadores y documento sin proceso externo. Verificar caja, volumen, objetos,
  superficie abierta, permisos y deshacer en un paso.
- Verificar lista UX anterior y prueba de novato. No se midió fluidez ni se tomó captura.
- Auditar seguridad y medir memoria/tiempo de archivos máximos. Rejillas retienen
  arrays y bytes, los concatenados y buffers temporales pueden elevar el pico.
  Revisar expansión de componentes 3MF sin triángulos, coste de exportar muchos grupos,
  páginas G-code grandes, conteo de Z distintas, variantes long binarias de Windows,
  límites reales de asignación/descompresión y campos repetidos entre asociaciones.
- Los lectores se compararon con VTK 9.6.2 en archivos chicos, no con todas las variantes
  posibles. No hay prueba de extremo a extremo para todos los rechazos vía motor/CLI.
- Se alcanzó el tope de seis vueltas. Mantener la fila abierta hasta verificar
  todos los criterios de la sección 7; no empezar P-276.

## Revisión anterior de los siete criterios

| Criterio | Evidencia |
| --- | --- |
| 1. Compatibilidad | `test_sdk_manifiesto_puertos.py`: los paquetes anteriores conservan sus formatos; 3MF se rechaza en v3 y se acepta en v4. Se conserva v4: lo exigen las secciones 4 y 7 del plan y evita ampliar el contrato de un paquete v3. |
| 2. 3MF | `test_sdk_geometria_formatos.py` comprueba la caja 10 × 20 × 30, el paso por un proceso eco con límites reales, los 12 triángulos, los dos grupos, la caja y el volumen del cubo, exportación, permiso y deshacer del documento. `test_sdk_3mf_seguridad.py` cubre pulgadas, transformaciones anidadas, XML prohibido e índices inválidos. |
| 3. BREP | El mismo archivo de pruebas comprueba el eco del cilindro con volumen `250π`, ida y vuelta, aplicación de sólido y superficie, rechazo sin permiso y deshacer. El atajo físico Ctrl+Z no se probó para estos dos formatos. |
| 4. G-code | `test_sdk_ejemplo_ciencia.py` ejecuta `espiral` por CLI y comprueba las 50 capas, 3650 movimientos, caja, unidades y extrusión. `test_sdk_formatos_ciencia.py` cubre vacío válido, pulgadas, absolutos/relativos, archivo sin extrusión y límites de texto. |
| 5. VTK/VTU | El motor Rust devuelve 36 puntos, 12 celdas, altura 0–10, área 600 y seis filas paginadas. `test_sdk_vtk_legacy.py` y `test_sdk_vtu.py` comparan con VTK real, incluido binario zlib, appended base64/raw, varias piezas, BigEndian y UInt64. Falta interoperabilidad con `long` binario de 32 bits (hallazgo 1). |
| 6. Rechazos | Los tests SDK cubren los 13 casos de la lista, más archivos vacíos o mal formados y el tope por salida. G-code vacío es válido. OCC imprime `File was not written with this version of the topology` al rechazar BREP mal formado; falta aislar esa salida nativa para una salida CLI exclusivamente JSON. |
| 7. Entornos y docs | SDK ejecutado con motor compilado en Windows y WSL (pytest como `prueba` mediante `xvfb-run`). Catálogo regenerado (468 herramientas), `cli.md` actualizado; guía y CHANGELOG presentes. Sin suite completa ni humo. |

### Hallazgos de ponytail-review

1. **Bloqueante · VTK `long` interoperable.** VTK 9.6.2 en Windows, en formato legacy 4.2 binario, escribió dos
   valores de un `vtkLongArray` como ocho bytes en total. `sdk_formatos_ciencia.py:177-180,215-233` espera dieciséis
   y devolvió `ValueError: VTK: bloque binario truncado`. Hace falta resolver el ancho por el archivo y probar
   ambos anchos; usar el ancho del equipo que importa rompería el intercambio Windows ↔ Linux.
2. **Alto · Memoria fuera del ejecutor.** `sdk_formatos_ciencia.py:529-548,618-640` limita los datos lógicos,
   pero conserva bytes, búferes y arreglos de varias piezas mientras crea los arreglos concatenados. El pico
   supera el presupuesto lógico; falta un presupuesto de memoria del lector y una medición al límite.
3. **Medio · Exportar 3MF con muchos grupos.** `sdk_tareas_nativas.py:290-294` recorre todas las caras por cada grupo
   en el hilo de la interfaz. Con un grupo por cara, el costo crece cuadráticamente; agrupar las caras una sola vez.
4. **Medio · Campos homónimos.** `sdk_formatos_ciencia.py:326-330,595-605` rechaza un nombre compartido entre datos de
   puntos y de celdas. Para soportarlo hay que representar la asociación en la identidad del campo y acordar cómo
   se elige con `--field`.

### Control UX complementario

- **1, 2, 4, 5, 8, 9:** inspección de la tarjeta existente y sus pruebas SDK; los resultados científicos agregan
  una tabla de solo lectura y una vista previa de texto en «Más opciones». Los formatos de datos bloquean Aplicar.
- **6, 7:** pruebas de errores y de un paso de deshacer del documento; sin verificación visual del error ni
  del atajo físico para 3MF/BREP. **10, 13, 15:** sin comando nuevo de cinta, ni animación nueva; CLI/MCP actualizados,
  protocolo enlazado. **3, 11, 12, 14:** pendientes de verificación visual (pie a 150 %, modos, temas, novato).

El selector `tests_afectados.py --correr` sobre el árbol limpio inicial devolvió `Tests elegidos: 0`.
Desde la base común con `main` eligió 970 archivos (77 grupos estimados sin tiempos históricos); se usó el
recorte pedido de `test_sdk_*.py` con `turno.py`. En WSL se probó el candidato y los mismos cambios de código
y tests en un checkout separado para conservar los cambios locales de `/home/prueba/OmniCAD`.

## Verificación (Sol 6.2)

- **INTEGRAR P-275.** Reparación verificada en `item/P-275`, sobre `417d5f2a`.
- **Ruff:** `All checks passed!`
- **SDK, Windows (`turno.py`, `-W error`):** `526 passed, 3 skipped in 57.57s`. Se omitieron el caso de systemd y dos casos de enlaces simbólicos. Malla, catálogos, seguimiento y plugin apagado: `666 passed in 25.15s`.
- **SDK, WSL Ubuntu 24.04 (`prueba`, `xvfb-run -a`, Qt offscreen, `-W error`):** `527 passed, 2 skipped in 46.43s`, en copia separada de la rama. Los dos casos omitidos son específicos de Windows.
- **Cargo, motor nativo:** `cargo test --offline` dio `5 passed; 0 failed` y `cargo build --release --offline` terminó en Windows (`0.01s`) y WSL (`0.60s`).
- **Criterio 5:** `long` y `unsigned_long` usan el ancho que corresponde a la frontera del bloque binario (4 u 8 bytes); `vtktypeint64` sigue fijo en 8. Se prueba con archivos `struct` y contra VTK 9.6.2 en los dos sistemas. Antes del arreglo: `6 failed, 20 passed`; después: todo verde en la suite SDK.
- **Criterio 2:** el test de los dos grupos ahora envía Ctrl+Z a la ventana OmniCAD con Qt y comprueba que se quita el cuerpo aplicado en un solo paso. Sin prueba manual de novato ni validación visual de temas, modos o escala de texto.
- El selector general dio `969` archivos en `57` grupos; se aplicó el recorte del protocolo. La primera pasada Windows falló en el ejemplo Placa (`Falta plugin`); pasó aislado y en la nueva corrida SDK con `PYTHONPATH` apuntando al worktree. En WSL, `xcb` abortó al crear `QApplication`; la corrida con Qt offscreen pasó. La comparación directa con VTK evita la deprecación de `vtk_to_numpy` con NumPy 2.5 que el selector marcaba como error.

| Pendiente | ¿Rompe uno de los siete criterios? | Seguimiento |
|---|---|---|
| Pico de memoria de rejillas | **No.** El 6 mide el rechazo de VTU con más de 1 GiB de datos zlib antes de descomprimir (`test_tope_descompresion`); el pico total al retener y concatenar arreglos queda fuera de esa medida. | P-286 |
| 3MF con muchos grupos | **No.** El 2 comprueba el cubo de dos grupos, incluyendo exportar y releer; no fija rendimiento con muchos grupos. | P-287 |
| Campos homónimos | **No.** El 5 compara un campo de puntos y uno de celdas y pagina `altura`. El contrato identifica por nombre; no define un selector para dos asociaciones con el mismo nombre. | P-288 |
| Diagnóstico nativo de BREP | **No.** El 6 exige rechazar un BREP a más de 1 km, cubierto por `test_brep_copia_aplicacion_y_exportacion`. El texto extra de OCC aparece en el caso distinto de BREP mal formado. | P-289 |

Los IDs se cotejaron en las listas de seguimiento de todos los worktrees registrados. **Ponytail-review:** revisados el presupuesto previo a leer el bloque, la separación de VTK binario y los lectores ASCII/VTU que comparten tipos. El formato no guarda el ancho; ante dos fronteras plausibles se conserva el de 64 bits por compatibilidad. No se detectó otro uso del ancho fijo para `long` fuera de la tabla del lector.
