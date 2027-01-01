# Cortar y unir (plugin de OmniCAD)

Parte una pieza con un plano (o una línea recta de boceto) y le pone conectores que se imprimen **sin soportes**.

> «Sin soportes» vale con la cara de corte hacia arriba y la parte B dada vuelta (así se mide). Con el corte apoyado en la cama, los huecos quedan con techo plano y sí piden soporte. Con dos cortes, la parte que queda con dos caras de corte pide soporte en una.

- **Tarjeta única** (Sólido › Modificar): Pieza, Corte, Tipo de unión, Ancho, Profundidad (y Cuerpo conector, solo con «Un cuerpo tuyo»). «Más opciones»: Holgura, Cantidad, Separación entre centros, Puntos, Saliente en la otra parte y Posición del corte.
- **10 uniones:**

  | Clave | Qué es | Sale como |
  |---|---|---|
  | `clavija_suelta` | Tarugo con chaflán y estrías | pieza aparte («Tarugo 1»…) |
  | `clavija_integral` | Perno fijo | sale de la pieza |
  | `iman` | Bolsillos para imanes (ancho = diámetro, profundidad = espesor del imán) | sin piezas sueltas |
  | `cruz` | Llave en cruz (no gira) | pieza aparte |
  | `lengueta` | Lengüeta y ranura trapezoidal (larga: 2 veces su ancho) | sale de la pieza |
  | `llave_suelta` | Mariposa de cola de milano | pieza aparte |
  | `riel` | Riel de cola de milano | sale de la pieza |
  | `bayoneta` | Se arma con la pieza girada 30° y se traba al alinearla; va de a una | sale de la pieza |
  | `encastre` | Dedos que encajan a presión (mejor PETG o ABS que PLA) | sale de la pieza |
  | `propio` | Un cuerpo tuyo, escalado al ancho y la profundidad | tu cuerpo |

- **Colocación** (los conectores puntuales; riel y mariposa corren a lo largo del corte):
  - **Cantidad**: de 1 a 12. Con 3 o más se ponen en fila pareja a lo largo de la sección; si no entran así se reparten lo más lejos posible.
  - **Separación entre centros**: 0 = solos. Con un valor quedan en fila a esa distancia, centrados en el corte (mínimo: un diámetro más 1,2 mm).
  - **Puntos**: vértices o puntos de boceto elegidos a mano; con ellos manda la persona y cada punto lleva un conector, a la distancia que quiera.
  - **Pared mínima de 1,2 mm**: un conector que se saldría de la pared o caería en un hueco se omite con aviso; nunca perfora la cáscara.
- **Previa:** el contorno naranja de cada conector se ve a través de la pieza (dónde quedan), más los puntos de centro. El imán muestra solo los puntos de centro.
- **Holgura por lado** (default 0,10 mm). El MCP/CLI usa la holgura calibrada de la impresora si existe.
- Cada cara de cada conector se mide: si pide soporte (más de 45° desde la vertical) se rechaza. Tarugo, bayoneta y encastre usan chaflanes redondos de unos 40°.
- Todo en **un solo paso** del timeline (Ctrl+Z lo deshace).

## Unir dos piezas
Sólido › Modificar › Unir dos piezas: pone las mismas uniones entre dos cuerpos que **ya se tocan en una cara plana**, sin cortar nada (si se apoyan en más de un plano, usa el de más superficie). Elegís Pieza A (lleva el saliente) y Pieza B (lleva el hueco). Si se superponen o no se tocan, avisa. Para agentes: `plugin_cortar_unir__connect_bodies`.

## MCP / CLI
- `plugin_cortar_unir__split_and_connect(cut, piece, joint_type, width, depth, clearance, position, count, spacing, points, connector, swap)`
- `plugin_cortar_unir__check_joint_printability(joint_type, width, depth, clearance)`

## Instalar
Viene de fábrica con OmniCAD. Si no está: Archivo › Plugins › Instalar plugin…, marcarlo, Aceptar y reiniciar.

## Probar
Desde esta carpeta, con el Python del venv de OmniCAD:

    pytest tests -q
    omnicad plugin-test . casos.json --strict
    python tests/prueba_ventana.py        # ventana real con eventos simulados; deja capturas

## Límites conocidos
- La holgura de 0,10 mm está medida en el modelo, no en una impresora: calibrala con «Crear prueba de holgura» antes de imprimir.
- Bayoneta, encastre y el conector propio dependen del material y de la impresora: imprimí una prueba chica primero (el plugin lo avisa).
- Tope total de 12 conectores. El ancho mínimo es 1 mm. Con un conector propio de superficies curvas y 12 copias la previa tarda unos 2 s.
- El default de la holgura en la tarjeta es 0,10 fijo (el SDK no deja leer la preferencia al abrir).
- El asa de «Posición» existe solo con plano; con línea de boceto la línea fija el corte (y por MCP «position» la corre a lo largo de su normal).
- La fila con separación va a lo largo del lado más largo de la sección y centrada: en una sección con hueco en el medio los que caen fuera se omiten con aviso (para otros lugares, elegí Puntos).
- No hay holgura por material, tornillo/rosca, articulaciones ni corte por tamaño de cama.
