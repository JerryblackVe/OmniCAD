# P-275 · Verificación pendiente

Base: `8b48ac2e97bd29fc505b8b6a69c8d15bfaecdd5a`. Rama: `trabajo/chatgpt-P-275`.
Quinta vuelta: `e9debd2bc26f81396e938c5b4ba662a4bf1f7128`. No integrar todavía: formato 4 no habilitado.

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
