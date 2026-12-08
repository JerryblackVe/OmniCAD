# P-275 · Verificación pendiente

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
