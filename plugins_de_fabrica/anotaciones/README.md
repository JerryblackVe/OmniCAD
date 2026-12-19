# Anotaciones (plugin de fábrica de OmniCAD)

Pinta sobre la vista 3D, como el «3D Brush» de Onshape: **pincel** (a mano
alzada), **resaltador** (ancho y semitransparente), **flecha** (de un punto a
otro) y **texto** (se escribe en la tarjeta y se pone donde se hace clic).
Color y grosor a elección; «Deshacer trazo» quita el último y «Borrar
anotaciones» quita todos. Los trazos se apoyan en el cuerpo bajo el mouse (o a
la última profundidad si no hay ninguno) y **se guardan dentro del archivo**
(`plugin.datos`): al reabrir, vuelven tal cual, aunque el diseño haya cambiado.

- ID del plugin: `anotaciones` · Acciones: `plugin_anotaciones__anotar`,
  `plugin_anotaciones__deshacer`, `plugin_anotaciones__borrar`
- SDK mínimo: **1.82** · API 2 · Python ≥ 3.12 · Permisos: lee, cambia, datos, eventos
- Paquete: `omnicad_plugin_anotaciones-1.0.0-py3-none-any.whl` (solo Python, sin red)

No crea pasos del timeline ni geometría: cada trazo es un paso de deshacer por
el guardado de sus datos, y Ctrl+Z lo quita también de la vista. Base: el
ejemplo `clon/tests/plugins_prueba/24_anotar` (SDK 1.81, `test_p573_anotaciones.py`).

## Instalación

**Viene de fábrica:** OmniCAD lo instala y lo activa solo en el primer
arranque (P-570). Versiones nuevas: Archivo › Plugins › Actualizar….

## Cómo se usa

1. **Anotar** (UTILIDADES › COMPLEMENTOS): elegí herramienta, texto, color y
   grosor; **Aceptar**.
2. Dibujá con el mouse sobre la vista (el texto va con un clic en su lugar).
3. Esc cancela el trazo en curso. Para cambiar de herramienta o color, volvé a
   **Anotar**; para quitar el último trazo, **Deshacer trazo**.

El grosor (1–40) es el ancho del pincel y la flecha; el resaltador usa 6 veces
ese ancho con opacidad 0,35, y el texto usa el grosor × 7 como tamaño de letra
(8–96 px).

## Límites

- Hasta 1000 trazos y unos 45 000 puntos entre todos (la capa admite 50 000);
  pasado el tope, el trazo nuevo no se guarda. Los datos en el archivo topan en
  1 MiB: con trazos muy largos el guardado puede fallar y avisa la ventana.
- Las notas viejas de un archivo roto o de otra versión se descartan en silencio.
- Sin herramienta elegida, el mouse es de OmniCAD (no se come el órbitar).

## Pruebas

- `test_p_anotaciones_fabrica.py` (en `clon/tests/`): instalación de fábrica,
  las 4 herramientas por el mouse simulado (`send_plugin_input`), color y
  grosor, guardar y reabrir el `.omnicad`, deshacer trazo y borrar todo.
- `test_plugins_fabrica.py`: la rueda es reproducible y su sha256 está fijado
  en `clon/omnicad/sdk_fabrica.py`.

## Licencia

GPL-3.0 o posterior, la misma de OmniCAD. La rueda no va a git: se arma con
`omnicad call pack_plugin folder=plugins_de_fabrica/anotaciones` o con
`sdk_fabrica.armar_ruedas` (instalador).
