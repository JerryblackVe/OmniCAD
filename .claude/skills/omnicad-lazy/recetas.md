# Recetas probadas (OmniCAD 0.5.0)

## Texto y números
- `add_text` NO acepta expresiones en `x`, `y`. Con `frame: true` el texto puede quedar AL REVÉS al cambiar un parámetro: no lo uses.
- `align: "center"` sin marco no centra.
- Hacé un boceto por texto, en XZ: `add_text` con `x: 0, y: 0, anchor: "baseline", align: "center", height: "numero_alto"`.
- `extrude` con `profile: "text"` y `distance: "relieve"` (parámetro; en XZ, distancia positiva sale hacia el frente, -Y).
- Ubicalo con `move_body` y `translate` en expresiones: `["X - k*numero_alto", "Y", "Z - kz*numero_alto"]`.
- `k` y `kz` = centro de la caja del texto dividido por el alto (medilo una vez con `get_scene_info`) y guardalo como parámetro.
  Medidos con Bahnschrift bold: k de "12" 0.591, "3" 0.355, "6" 0.361, "9" 0.361; kz 0.5.
- En el control: `medidas` con el alto de un dígito y `angosto_y_ancho` con ["cuerpo del 1", "cuerpo del 2"].

## Redondear los bordes de un cuerpo
- UN solo `fillet`, antes de cualquier corte: `faces_a: [">Z", "<Z"], radius: "r", tangent_chain: true`.
- Nunca arista por arista en los tramos rectos: queda un escalón donde empieza la curva.
- No redondees en planta una esquina que se cruza con un semicírculo: hace un bulto.

## Encastres y piezas compradas
- Holgura por lado, cada una como parámetro: 0.15 encastre fijo, 0.2 deslizante, 0.5 pieza que gira o se mueve.
- Muescas, tetones y agujeros tienen que quedar TAPADOS en la pieza armada.
- Una tapa o perilla sobre un eje es hueca: el eje comprado necesita lugar. Un solo perfil con `revolve`, no 4 extrusiones encimadas.
- Poné la maqueta del eje (no se imprime): así `check_interference` ve el choque.

## Colores y muestra 3D
- `set_appearance` por cuerpo, color `#rrggbb`.
- `export_viewer` hace la muestra 3D en un `.html`. Cómo se usa: skill `omnicad`, «Visor 3D».
- Abrila vos. Windows: `powershell -NoProfile -c "Start-Process vista.html"`. Linux: `xdg-open vista.html`.

## Impresión (FDM)
- Pared mínima: 1.2 PLA, 1.6 PETG y TPU (`check_printability` usa 0.8 si no le pasás `min_thickness`).
- `printable: true` NO mira voladizos: leé `overhang_area` e informalo.
- Techos escondidos: 45° o puente de 20 mm como mucho. Agujeros horizontales en gota.
- Un adorno en relieve sobre una cara: imprimilo acostado, con cambio de filamento por altura.

## Parámetros sin unidad
Un factor va con `kind: "scalar"`: `create_parameter(name="k", expression="0.5", kind="scalar")`.
Sin eso queda en mm y `k*alto` falla (da mm²).

## Pieza fundida o carcasa (bastidor, soporte, cuerpo de herramienta)
1. Un boceto con la silueta lateral completa (líneas y arcos) → `extrude` `symmetric` con el ancho.
2. Rebajes: `offset_sketch_curves` del mismo contorno → `extrude` `cut` poco profundo de cada lado.
3. Salientes (orejas, bocas): cilindros que se meten 0,2 mm o más en el cuerpo. Apenas tocando = "cuerpo partido".
4. Empalme, y al final los agujeros.

## Trampas de herramientas
- Arco: dalo por 3 puntos `{start, mid, end}`; con centro + barrido suele quedar el perfil abierto.
- `create_coil`: el paso (alto / vueltas) tiene que ser mayor que el alambre. Menos alto = menos vueltas.
- `edit_feature` en una bobina: `centro_xyz` solo acepta números.
- `execute_code`: sin `return` al final; usá `print`.
- Roscas en pulgadas: `thread_info` da las medidas; el tornillo se modela a mano.
