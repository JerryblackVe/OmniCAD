# Anotaciones (plugin de fábrica de OmniCAD)

Pinta sobre la vista 3D, como el «3D Brush» de Onshape: **pincel** (a mano
alzada), **resaltador** (ancho y semitransparente), **flecha** (de un punto a
otro) y **texto** (se escribe en la tarjeta y se pone donde se hace clic).
Color y grosor a elección, y tres modos de dibujo (P-580): **Libre** (sobre el
cuerpo bajo el mouse o a la última profundidad), **En un plano** (XY/XZ/YZ
desplazado en mm; el plano se ve en la vista y el rayo se cruza con él) y
**En una cara** (al presionar se toma la cara que toca el rayo y todo el trazo
se proyecta en el plano de esa cara; si no toca ninguna, avisa «Apuntá a una
cara»). En la vista queda un rótulo de 1 renglón con el modo activo (ej.:
«Anotando: Pincel · En el plano XY»). Un solo botón, **Anotar**: desde su
tarjeta también se quita el último trazo, se borran todos («Quitar trazos») y
se deja de anotar (Herramienta › «Salir»). Los trazos **se guardan
dentro del archivo** (`plugin.datos`): al reabrir, vuelven tal cual, aunque el
diseño haya cambiado.

- ID del plugin: `anotaciones` · Acción: `plugin_anotaciones__anotar`
- SDK mínimo: **1.85** · API 2 · Python ≥ 3.12 · Permisos: lee, cambia, datos, eventos
- Paquete: `omnicad_plugin_anotaciones-1.0.3-py3-none-any.whl` (solo Python, sin red)

No crea pasos del timeline ni geometría: cada trazo es un paso de deshacer por
el guardado de sus datos, y Ctrl+Z lo quita también de la vista. Base: el
ejemplo `clon/tests/plugins_prueba/24_anotar` (SDK 1.81, `test_p573_anotaciones.py`).

## Instalación

**Viene de fábrica:** OmniCAD lo instala y lo activa solo en el primer
arranque (P-570). Versiones nuevas: Archivo › Plugins › Actualizar….

## Cómo se usa

1. **Anotar** (UTILIDADES › COMPLEMENTOS): elegí herramienta, dónde dibujar
   (Libre / Cara / XY / XZ / YZ), color y grosor; **Aceptar**. La tarjeta vuelve a
   abrir como la dejaste.
   El desplazamiento (mm enteros) sale con un plano; el campo Texto, con la
   herramienta Texto. En «Quitar trazos»: Deshacer o Borrar y Aceptar.
2. Dibujá con el mouse sobre la vista (el texto va con un clic en su lugar).
   En una cara, el primer clic tiene que tocar una cara de la pieza.
3. Esc cancela el trazo en curso. Para cambiar de herramienta, modo o color, o
   para dejar de anotar, volvé a **Anotar**.

El grosor (1–40) es el ancho del pincel y la flecha; el resaltador usa 6 veces
ese ancho con opacidad 0,35, y el texto usa el grosor × 7 como tamaño de letra
(8–96 px).

## Límites

- «Quitar dibujos» de OmniCAD solo oculta: los trazos están guardados y
  vuelven al dibujar. Para sacarlos, «Quitar trazos › Borrar».
- Hasta 1000 trazos y unos 45 000 puntos entre todos (la capa admite 50 000);
  pasado el tope, el trazo nuevo no se guarda. Los datos en el archivo topan en
  1 MiB: con trazos muy largos el guardado puede fallar y avisa la ventana. Si
  el guardado falla, el trazo no entra al archivo ni a la memoria y sale el
  aviso «No se pudo guardar el trazo» (la primera vez tarda cerca de 1 s).
- El rectángulo que marca el plano es fijo (±150 mm desde el origen): en una
  pieza mucho mayor o lejos del origen el trazo sigue saliendo en el plano,
  pero el rectángulo no la abraza. En una cara curva queda en el plano que la roza donde apretaste. El trazo se proyecta en el
  plano de la cara tocada (infinito, no recortado a la silueta de la cara) y
  el rótulo solo dice «En una cara» (el rayo no devuelve el nombre de la cara).
- Las notas viejas de un archivo roto o de otra versión se descartan en silencio.
- Sin herramienta elegida, el mouse es de OmniCAD (no se come el órbitar).

## Pruebas

- `test_p_anotaciones_fabrica.py` (en `clon/tests/`): instalación de fábrica,
  las 4 herramientas por el mouse simulado (`send_plugin_input`), color y
  grosor, guardar y reabrir el `.omnicad`, deshacer trazo y borrar todo, los
  modos de dibujo de P-580 (plano y cara, con el plano y el rótulo de modo en
  la vista, y rayos que no alcanzan el plano), «Quitar trazos» y el aviso de
  guardado fallido.
- `test_p580_rayo_normal.py`: la `normal` del SDK 1.85 (cara de arriba y
  lateral, `ray_hit_bodies` y la capacidad `rayo_con_normal`).
- `test_plugins_fabrica.py`: la rueda es reproducible y su sha256 está fijado
  en `clon/omnicad/sdk_fabrica.py`.

## Licencia

GPL-3.0 o posterior, la misma de OmniCAD. La rueda no va a git: se arma con
`omnicad call pack_plugin folder=plugins_de_fabrica/anotaciones` o con
`sdk_fabrica.armar_ruedas` (instalador).
