# P-274 · Verificación pendiente

Rama trabajo/chatgpt-P-274, base d550a3bb. Sexta vuelta. Manifiesto 3 habilitado en esta rama. No integrar hasta verificar los criterios pendientes.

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


## Sexta vuelta: entrega para Claude

Candidato de código: `e3ccce582a0bb99fa162dc35cad7daac6fcaf2f6`. Base original: `d550a3bb45024790af7a62db28671d0d7eaa83f4`.
Manifiesto 3 y empaquetador, tareas Rust estadisticas y escalar_parametros, guía y CHANGELOG.
Se añadió un test de integración de cada tarea; no se ejecutaron. El ejemplo queda sin dependencias externas
y conserva los formatos 1 y 2 mediante el argumento formato del empaquetador.
Decisiones: columnas numéricas si todos sus campos son números finitos; columnas constantes normalizadas a cero,
columnas no numéricas se conservan; resumen rows/columns (lista con name/min/max/mean). El lector JSON del ejemplo
Rust es específico de la instantánea que escribe OmniCAD y no evalúa expresiones.

### Salida real de verificación

Entorno: Python 3.13.5, Linux, archivos copiados a /tmp/p274; sin clon completo. Los hashes de los ocho
archivos de código comprobados coinciden con el candidato. Se ejecutó el arnés local de API con dependencias
sustituidas (motor, geometría, catálogo, utilidades CLI), más el lector ZIP completo y el empaquetador con la
constante VERSION real (0.4.0). No equivale a ejecutar toda la batería del repositorio.
Primera ejecución de test_sdk_manifiesto_puertos.py: 12 failed, 1 passed, 72 warnings in 0.26s, por
ImportError de VERSION ausente en el arnés. Tras poner la constante real, sin modificar las aserciones:
13 passed, 72 warnings in 0.06s.
Última ejecución conjunta:

```
........................................................................ [ 58%]
....................................................                     [100%]
=============================== warnings summary ===============================
clon/tests/test_sdk_manifiesto_puertos.py: 72 warnings
  /tmp/p274/omnicad/sdk_paquetes_nativos.py:97: DeprecationWarning: pathlib.PurePath.is_reserved() is deprecated and scheduled for removal in Python 3.15. Use os.path.isreserved() to detect reserved paths on Windows.
    and not PureWindowsPath(parte).is_reserved()

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
124 passed, 72 warnings in 0.24s
```

`python -m ruff check .`:
```
/opt/pyvenv/bin/python: No module named ruff
```

`python -m py_compile` de los cuatro módulos SDK modificados, herramientas_plugins.py, cmd_plugin.py,
empaquetar.py y test_sdk_manifiesto_puertos.py: exit 0 (se repitió tras un error de ruta del primer comando).
`cargo test --offline`: `bash: line 8: cargo: command not found`.
No se ejecutó Rust, UI, integración OCC/documento, ejecución real del motor, pruebas afectadas o suite completa
de Windows/Linux. No se regeneraron docs/agentes/herramientas.md ni docs/agentes/cli.md. No se tocó PROJECT_LOG.md.

### Qué debe verificar Claude antes de integrar

- Compilar y correr cargo test --offline y cargo build --release --offline; verificar los dos ejemplos con
  test_sdk_ejemplo_datos.py. Revisar la precisión numérica, comillas, BOM, extremos, filas vacías y rutas.
- Ejecutar toda la batería SDK, test_doc_agentes.py, test_seguimiento.py, test_claves_comandos.py,
  test_b951_plugin_apagado.py, Ruff con pyproject.toml y tests afectados. Regenerar ambos catálogos.
- Verificar Ctrl+Z y atomicidad con parámetros reales, permisos revocados y salida no numérica o nombre desconocido.
- Verificar UI en ambos temas, letra al 150 %, permisos, última carpeta, vistas de texto y exportación; lista UX arriba.
- Medir memoria y latencia. Los bytes de datos se conservan en memoria en el registro de trabajos; el JSON se
  analiza entero durante validación, y CSV se recorre desde el inicio por página. No hay evidencia de carga
  máxima (64/256 MiB, hasta ocho salidas) ni de tiempo de respuesta; el límite de campo de csv.reader sigue
  siendo el de la biblioteca estándar. Las páginas de CSV limitan filas, no bytes. Revisar estos riesgos.
- Revisar la compatibilidad de permisos y rutas ambiguas de CLI: para nombres relativos con = usar ./ o --export-port.
  No hay nuevo aislamiento de procesos; P-271 sigue pendiente.
- No cerrar el ítem hasta los siete criterios del plan. Tope de seis vueltas alcanzado. No empezar P-275.
