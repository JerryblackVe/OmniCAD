# Patrones PRO (plugin de OmniCAD)

Un paso del timeline que repite lo elegido —cuerpos, caras o
construcción— en **rectangular** (hasta 4 direcciones), **circular** o por
**trayectoria**, en el espacio o sobre una **cara plana** (o curva, por API). Las copias se prenden
y apagan tocándolas en el modelo. Motor propio: calcula posiciones y
transformaciones sin usar el patrón nativo de la app.

- ID del plugin: `patrones_pro` · Operación: `plugin_patrones_pro__patron_v1`
- SDK mínimo real: **1.67** · API 2 · Python ≥ 3.12
- Paquete: `omnicad_plugin_patrones_pro-1.19.0-py3-none-any.whl` (solo Python, sin red)

## Versiones (CHANGELOG)

La regla está en `pyproject.toml`: cada paquete nuevo lleva número nuevo
(patch = arreglos, minor = funciones compatibles). El `TIPO`
(`plugin_patrones_pro__patron_v1`) **no cambia** con la versión del paquete;
solo se crea un `patron_v2` si un parámetro ya guardado cambia de significado.

- **1.19.0** — La Cantidad acepta parámetros y cuentas («n», «2*3»), en la tarjeta y por MCP/CLI; el paso guarda la cuenta
  y cambia con el parámetro. Pide SDK 1.92.
- **1.18.0** — Repetir un paso de varios cuerpos da un cuerpo por copia; un plano repetido queda como marco (no sale en el
  STL); «unir» junta con la pieza original; invertir en Trayectoria respeta la cantidad y «no» es no por API (todo esto en
  pasos nuevos: `version_repetir` 4). Repetir agujeros y cortes es mucho más rápido. El aviso de copias que se tocan cuenta
  el original. Herramienta `pattern` para agentes (MCP y CLI).
- **1.17.0** — Tocar una copia la apaga en la ventana. Un clic sobre la pieza repite el cuerpo (para una cara,
  mantener apretado). En Trayectoria, el campo de la curva está a la vista. Repite un chaflán o un empalme en la misma
  pieza, y alrededor de un cilindro la fila da la vuelta entera (estas dos, en pasos nuevos: `version_repetir` 3; los
  guardados antes dan lo mismo).
- **1.16.3** — «En cara» con Bordes «Dentro» ya no descarta las copias en caras laterales, inclinadas o lejos del origen.
- **1.16.2** — Las copias llevan la calcomanía del original y se ven como él (color y material). Pide SDK 1.91.
- **1.16.1** — Un paso guardado antes de la 1.16.0 vuelve a dar lo mismo que daba (la herramienta se repite solo en los
  pasos nuevos, `version_repetir`). La copia de un agujero o un corte no toca una pieza distinta, y tener otra pieza
  igual en el diseño ya no impide repetirlo en la propia.
- **1.16.0** — Repetir un paso que une o corta sin crear cuerpos (Extruir o Repujado sobre una cara curva, un agujero,
  un corte) cuando no hay otra pieza igual copia lo que ese paso hizo, sobre la misma pieza. Con piezas iguales, y en
  un chaflán o un empalme, sigue como antes. Una copia que no toca nada no se aplica («lugar sin pieza»). Pide SDK 1.90.
- **1.15.1** — En una pared curva extruida abierta ya no se ponen copias pasado el borde (quedaban en el aire).
- **1.15.0** — «En cara» sobre una cara curva ya se puede hacer desde la tarjeta: la Referencia acepta cualquier cara (cilindro, cono, esfera, forma libre o plana). En rectangular la cara elegida es donde se reparten las copias; en circular, una cara redonda es el eje de giro. «Bordes» aparece también con una cara curva («Recortar» solo sirve en caras planas). Los pasos ya guardados siguen igual (una cara cilíndrica elegida antes marca su eje). Nuevo valor `en="auto"` (el de la tarjeta; `"espacio"` es lo de antes y `"cara"` lo fuerza por API).
- **1.14.0** — «En cara» acepta también caras curvas (cilindro, cono, esfera y formas libres) por API/MCP (`en="cara"` con la cara curva en `referencia`, patrón rectangular): la grilla se mide sobre la cara y cada copia se traslada a su lugar y se gira para seguirla (con `orientacion="identica"` solo se traslada). Requiere SDK 1.83. En la esfera y la forma libre las medidas se estiran lejos del lugar de la pieza; las copias que caen fuera de la cara se cuentan en el aviso. «Recortar» y las direcciones 3ª y 4ª siguen solo en caras planas.
- **1.13.3** — Un corte hecho con Extruir › Cortar y el cuerpo automático ya se repite en las copias (necesita la app con el arreglo de esa referencia).
- **1.13.2** — Patronar un paso que modifica (agujero, corte, chaflán) ya lo aplica de verdad en las copias al dar Aceptar: antes solo se veía en la previa y las copias quedaban enteras. Límite: si el paso cambia el tamaño exterior de la pieza (un corte que la acorta), sale el aviso «lugar sin pieza».
- **1.13.1** — Las cajas de valor ya no se montan sobre las flechas. En circular, un plano o una cara plana en Referencia da un aviso claro (como Fusion, el centro es un eje, una arista o una cara redonda); antes las copias giraban en su lugar. El segundo patrón rectangular con un plano reparte sobre el plano, igual que el primero.
- **1.13.0** — Manejo directo en la vista, sin paneles flotantes ni nada encima de la pieza: **flecha doble** = distancia entre copias, **puntas verdes** = cantidad (también en la 2ª dirección); el ángulo sigue con su anillo. Arreglos: tocar en el timeline un paso que crea cuerpos ahora los copia (antes avisaba «posiciones sin objeto» y no creaba nada); con un eje o plano en Referencia las puntas de la 2ª dirección ya no caen sobre las copias; arrastrar hasta el fondo ya no deja la distancia en 0 ni baja una cantidad mayor escrita a mano; el círculo guía del circular se dibuja en el centro correcto; salieron la cota y las marcas que tapaban el original; mensajes de un renglón. Límite: si el patrón no entra en la pantalla, la caja de un valor puede caer sobre una copia (alejá la vista).
- **1.12.0** — Objetos acepta operaciones: tocar un paso en el timeline lo carga en Objetos (vale su resultado) y se repite como los demás cuerpos (SDK 1.66).
- **1.11.0** — Nombres simples en el navegador («Cuerpo1 1», «Cuerpo1 2», sin el código de índices) y Objetos acepta el id de un paso por API/MCP (se expande a los cuerpos de ese paso). Tocar el paso en el timeline todavía no lo carga en Objetos: el resultado de una operación se elige tocando sus cuerpos en la vista.
- **1.12.2** — Patronar una operación que modifica en sitio (chaflán, empalme) ya copia sólidos chaflanados con el nombre del paso (antes salían como superficies «opNN» en el proceso aislado).
- **1.12.6** — El manipulador de la Medida sale del objeto: se ve y se arrastra aunque Referencia esté vacía (dirección por defecto +X, o la de la Referencia elegida). Requiere SDK 1.67.
- **1.12.6** — La flecha del manipulador mantiene tamaño constante en pantalla (44 px): no crece con la distancia del patrón ni con el zoom de la vista (SDK 1.68, `_mm_por_pixel` para los dibujos del asa).
- **1.12.5** — La flecha guía estática salió (cruzaba los objetos); el manipulador de la Medida ahora se dibuja como flecha con la forma aportada por Gerardo, corrida a un costado del eje y en color del tema, y sigue siendo arrastrable.
- **1.12.4** — Flechas guía estilo Fusion en la previa: recta hasta la primera copia en cada dirección activa y arco con punta en circular (la medida con su valor sigue igual; el asa roja sigue siendo el arrastre).
- **1.12.3** — Patronar una operación la aplica **en sitio** sobre los objetos que ya están en cada posición (sin crear cuerpos nuevos; si en una posición no hay objeto, avisa y no aplica ahí).
- **1.12.1** — Limpieza interna sin cambio de comportamiento: la regla del paso angular (0–360°) vive en un solo helper compartido entre el patrón principal y el segundo. Y patronar una operación que modifica en sitio (chaflán, empalme…) ya funciona: el resolver cae a los cuerpos que ese paso referencia.
- **1.10.2** — La rotación va de 0° a 360° sin negativos: el Ángulo rechaza valores fuera de ese rango (también el del segundo patrón) y el asa del anillo topa en 0 y 360.
- **1.10.1** — Circular como SolidCraft/Fusion: 360° «Entre copias» reparte el círculo completo (antes daba error y no mostraba copias); en circular la Medida se oculta y el panel flotante muestra el Ángulo (deslizador 0–360°) en vez de la separación.
- **1.10.0** — Segundo patrón: la tarjeta suma el paso «Segundo patrón» (rectangular/circular/trayectoria sobre las copias del primero; p. ej. grilla rectangular repetida en círculo), con supresión por clic sobre la combinación y el tope de 1000 copias entre los dos.
- **1.9.9** — Íconos nuevos para los tres patrones (los SVG aportados por Gerardo, rasterizados a 64 px en el mosaico y en el comando); el Ángulo arranca en 360° y no pasa de ahí (menos se escribe a gusto).
- **1.9.8** — El deslizador flotante de Cantidad topa en 50 (los valores mayores se escriben en el campo Cantidad de la tarjeta, hasta 500). Requiere SDK 1.65.
- **1.9.7** — El control flotante junta Cantidad y Medida en un panel «Patrón» corrido a un costado del objeto (150 px), para que no lo tape. Requiere SDK 1.64.
- **1.9.6** — La previa ya no dibuja la flecha guía gruesa entre copias (queda la línea de medida con su valor, el círculo del circular y la ruta de trayectoria).
- **1.9.5** — Objetos como Referencia: una línea «Elegir en la vista» sin la caja de lista ni los botones +/✕/▲▼ (los varios se siguen eligiendo en la vista; ▾ revisa y quita de a uno).
- **1.9.4** — La tarjeta se acerca al mockup aprobado: Cantidad y Separación lado a lado con la etiqueta arriba, encabezado «Dirección 1»/«Repetición» según el patrón, «Dirección 2/3» con hint «Sin repetición» a la derecha. Requiere SDK 1.63.
- **1.9.3** — Prototipo de tarjeta: subtítulos «Dirección 2/3» sobre cantidad y separación de esas direcciones, y la Medida 1 se etiqueta «Separación» en rectangular («Medida» en el resto). Requiere SDK 1.62.
- **1.9.2** — Los pasos viejos con la curva en Referencia siguen calculando (compat invisible: el motor la acepta, la tarjeta ya no muestra ese campo en trayectoria); la prueba de «adentro» no remuestrea la misma forma en cada previa; el aviso de copias que se tocan dice cuando solo miró las primeras 500 posiciones.
- **1.9.1** — El campo Bordes solo aparece en «En cara» (rectangular con cara plana en Referencia); antes se mostraba siempre y no hacía nada fuera de ese modo. Requiere SDK 1.61 (`visible_si` como función).
- **1.9.0** — En trayectoria el campo Referencia ya no aparece y la curva se elige solo en Trayectoria (antes Referencia era un atajo para la misma curva). Los pasos viejos con la curva en Referencia siguen calculando por compatibilidad (desde 1.9.2).
- **1.8.2** — Sección Referencia: un plano de construcción en Referencia reparte sobre ese plano (Plano YZ → +Y/+Z; antes daba su normal +X e «no cambiaba»); la 2ª dirección derivada ya no va espejada (X→+Y como la nativa); una arista/curva curva como referencia rectangular da error claro en vez de usar el eje del círculo en silencio.
- **1.8.1** — Auditoría completa (2026-12-14): la previa dibuja guías y fantasmas también al crear el paso (antes faltaban los parámetros sin campo) y el clic de suprimir anda al crear; trayectoria acepta la cadena en cualquier orden de clic, no pierde largo en las uniones y «Seguir» usa transporte paralelo (sin salto en el punto opuesto); simétrico par totaliza la cantidad pedida; «En cara/Dentro» prueba la superficie muestreada con el clasificador de la cara (una copia que sobresale ya no pasa) y «Recortar» saltea la booleana de las copias enteras adentro; expresión inválida = error en su campo; se retiran el parámetro sin efecto `que_repetir` y código muerto. Los pasos ya creados abren igual (mismo `TIPO`).
- **1.7.0** — **Sin opción de boceto** (pedido): Objetos ya no acepta perfiles ni curvas de boceto (error claro). Las curvas quedan solo como Referencia de trayectoria.
- **1.6.1** — El intento de bocetos derivados se retiró: el codec del proceso aislado rechaza devolver bocetos nuevos desde un plugin. Patrón sobre boceto avisa y sale como superficies extruibles por sus caras.
- **1.6.0** — (retirado en 1.6.1) bocetos derivados al repetir perfiles de boceto en el espacio.
- **1.5.1** — La cara de la curva cerrada se arma desde la propia curva (en el proceso aislado los perfiles del boceto no siempre llegan).
- **1.5.0** — Curva cerrada de boceto con un solo perfil: se repite el Perfil
  que encierra (discos extruibles) y se avisa al aceptar. El clic en el borde ya
  no deja anillos sin relleno en ese caso.
- **1.4.2** — Aviso al aceptar un patrón sobre una curva cerrada («salís con anillos; para discos elegí el Perfil»).
- **1.4.1** — Solo texto de ayuda: Objetos aclara Perfil (interior) vs Curva (borde).
- **1.4.0** — Un cuerpo entero puede ser la Referencia (dirección hacia su
  centro). Prueba de ventana real en la suite (clic en el modelo → previa en
  proceso aparte → Aceptar).
- **1.3.0** — Sin pasos: una sola tarjeta (15 campos, 5 a la vista). El asa de
  la Medida es un punto rojo grande y fácil de agarrar (al arrastrarlo cambia la
  distancia entre copias); guía corta y gruesa sobre la pieza; control
  flotante de Cantidad sobre la pieza. Los parámetros profesionales sin campo
  (orientación, invertir, unir, inicio, completo, dirección 4 y referencias
  extra) siguen por API/MCP. «En cara» se activa eligiendo una cara plana como
  Referencia en rectangular.
- **1.2.0** — Se retiraron los controles flotantes «Recuperar todas» y
  «Simétrico» sobre el modelo (pedido de uso real). La supresión por clic sigue.
- **1.1.0** — Flecha arrastrable para la Medida (y anillo para el Ángulo
  circular), guías en la previa (dirección + cota, círculo con radio, línea de
  la ruta) y copias fantasma hasta 60 formas. Arreglo: el circular con paso de
  360° entre copias y la pieza centrada en el eje con copias «Iguales» ahora
  dan error claro en vez de copias invisibles apiladas; la deduplicación ya no
  apila duplicados. Ángulo por defecto: 90°.
- **1.0.0** — Primera versión: rectangular/circular/trayectoria, en espacio o
  sobre cara plana, supresión por clic, tarjeta en pasos (hasta 1.2.0).

## Instalación

**Viene de fábrica:** OmniCAD lo instala y lo activa solo en el primer arranque (P-570), sin pasos. Se actualiza desde
Archivo › Plugins como cualquier plugin; si lo desactivás o lo eliminás, queda así. Lo que sigue es para instalar una
versión nueva a mano:

1. En OmniCAD: **Archivo › Plugins › Instalar plugin…**, elegí el `.whl`, mirá
   qué va a poder tocar (cambia tu diseño, se entera de lo que hacés), instalá,
   tildalo y **Aceptar**. Reiniciá si lo pide.
2. Comprobá con `omnicad call list_plugins`: `patrones_pro` con `loaded: true`
   y sin `error`.
3. La herramienta aparece en **SÓLIDO › CREAR** («Patrones PRO», en el lugar que tenía «Patrón») y en
   UTILIDADES › COMPLEMENTOS. El submenú «Patrón» nativo (rectangular, trayectoria, en puntos y Multitransformación)
   ya no se ofrece (P-570); sus pasos viejos abren y se editan igual. En puntos y Multitransformación volverán como
   actualización de este plugin.

## Cómo se usa (camino corto)

1. Tocá la pieza que querés repetir (queda en «Objetos»). Podés elegir varias.
2. Dejá «Patrón: Rectangular», «En: Espacio». Si querés otra dirección, elegí un
   eje/arista/punto en «Referencia» (vacío = hacia +X); un plano en Referencia
   reparte sobre ese plano (Plano YZ: 1ª hacia +Y, 2ª hacia +Z).
3. Cantidad y distancia ya vienen puestas (3 cada 20 mm). Arrastrá la **flecha
   doble** para separar más las copias y las **puntas verdes** para tener más o
   menos. **Aceptar.**

Para apagar una copia: tocá la marca sobre ella en el modelo (arrastrar pinta
varias; Esc revierte el gesto; otro clic la recupera). El original nunca se apaga.
Si repetís una **cara**, sus copias son superficies: para extruirlas,
borrá primero lo que Extruir trae preseleccionado (la ✕ del campo Perfiles; si no,
el clic en la copia no cambia la selección), después clic en el **interior del disco**
(no en el borde) y distancia mayor que 0.
En «Más opciones»: Entre copias/Total, simétrico;
en circular, ángulo y círculo completo; en trayectoria, elegí la curva y el
inicio. En «En cara»: elegí la cara plana destino y el borde (Dentro/Recortar/Libre).

## Qué probar (evidencias de esta entrega)

| Prueba | Resultado real |
|---|---|
| `pytest tests/test_patrones_pro.py -q` (venv de OmniCAD) | **58 passed** (incluye ventana real con clic y flujo cilindro→patrones→extruir todo) |
| `omnicad plugin-test <whl> casos.json --strict` | **3 de 3 casos bien · modo estricto** |
| `check_plugin_package` | `valid: true`, permisos: cambia + eventos |
| Ruff (config del repo: F, B023, B905) | `All checks passed!` |
| Rendimiento medido (rectangular) | 5×4 = 0,03 s · 20×20 = 400 copias en 0,83 s |

Casos cubiertos por los tests: rectangular 5×4, 3×3×3 y 4 direcciones de 2
(16 posiciones); extensión 5 en 100 mm = paso 25 mm; circular 8 en 360° sin
duplicar el inicio (también con la pieza centrada en el eje); simétrico con 5;
suprimir 3 de 20 y recuperar; conservar supresiones al cambiar cantidad;
recálculo al cambiar el original; trayectoria circular por largo real; cara con
agujero (Dentro excluye, Recortar quita el cuarto de cilindro exacto); guardar
y reabrir; deshacer/rehacer; referencia rota = error claro; tope de 1000 copias;
supresión por clic con la tarjeta real (`send_plugin_input`); tarjeta del
framework de UI: 5 visibles sin pasos y visibilidad según patrón; regresiones
de auditoría 1.8.1/1.8.2 y 1.9.0 (sin Referencia en trayectoria): previa solo con campos de tarjeta, trayectoria en cualquier
orden y transporte paralelo, simétrico par, esfera que sobresale en «Dentro»,
expresión inválida con su campo.

Matriz completa de capacidades y límites del SDK: [`MATRIZ_SDK.md`](MATRIZ_SDK.md).

## Lista de control UX (docs/protocolo_ux.md)

1. [x] **1 tarjeta**: un solo comando (`PatronPro`), con dos pasos («Patrón» y «Segundo patrón»); ninguna otra tarjeta ni barra que repita campos. Evidencia: `describe_plugin_card` y `test_tarjeta_en_dos_pasos_5_visibles_y_describir`.
2. [x] **≤ 5 visibles**: el framework muestra 5 (patrón, objetos, referencia, cantidad, distancia) y el resto en «Más opciones». Evidencia: `test_tarjeta_real_del_framework_cinco_visibles_sin_pasos` (campos `avanzado` del framework real).
3. [x] **Orden fijo**: Patrón → Qué repetir → Objetos → En → Referencia; Aceptar/Cancelar los pone la tarjeta nativa siempre igual.
4. [x] **Aceptar sin tocar nada**: «Objetos» es obligatorio (sin `opcional`), así que Aceptar no da un patrón vacío; cantidad/distancia traen valores que sirven.
5. [x] **Previa en vivo**: `vista=` dibuja guía, fantasmas y marcas de cada copia. Probado en la ventana real (`test_ventana_clic_en_el_modelo_previa_y_aceptar`: clic → previa en proceso aparte → Aceptar → copias creadas).
6. [x] **Errores en el dibujo**: `ErrorOperacion(..., campo=...)` con mensajes en español de una línea; la tarjeta pinta el campo.
7. [x] **Deshacer en un paso**: es un paso del timeline; hay test de deshacer/rehacer y de aceptar por tarjeta en un solo paso.
8. [x] **Tooltip**: todo campo principal lleva `ayuda` en español; el mosaico del Patrón muestra el ícono con su nombre al pasar el mouse.
9. [x] **«?» de ayuda**: la ayuda del comando (1 frase) y la ayuda por campo.
10. [x] **Atajo y cinta**: declarado en SÓLIDO › CREAR y en COMPLEMENTOS; la clave es su `TIPO`, editable en Preferencias › Atajos como todo comando.
11. [x] **Modo simple y experto**: lo maneja el framework («Más opciones» plegado o abierto según la preferencia global).
12. [x] **Tema claro/oscuro y letra grande**: solo colores por token del SDK (`acento/ok/aviso/guia`), sin hex propios ni tamaños fijos; los íconos son los nativos de la app. Capturas de la app real (1.13.0): oscuro 100 % y claro 150 %, sin nada encima de la pieza; oscuro 150 % no se capturó.
13. [x] **Animaciones**: ninguna propia.
14. [ ] **Prueba del novato (< 60 s)**: el camino mínimo son 3 toques (pieza, aceptar) porque cantidad y distancia ya vienen bien; **no** fue medida con una persona (queda para la prueba E11 del protocolo).
15. [x] **Sin repetir reglas**: este archivo enlaza `docs/protocolo_ux.md`, no lo copia.

Nota UX-22/23: este plugin no diseña pantallas propias ni íconos nuevos (usa
los nativos de la app), así que esas reglas de diseño no aplican acá.

## Limitaciones (resumen; detalle en MATRIZ_SDK.md)

- `sdk.geo` no rota: circular y «seguir la ruta» usan OCP puntual.
- Sin campo para componente ni para pasos del historial: «Operación» copia el
  resultado geométrico de los cuerpos elegidos (la tarjeta lo aclara).
- La opción de boceto se retiró (pedido): Objetos no acepta perfiles/curvas de
  boceto. En «En cara» las copias salen como superficies/sólidos recortados
  contra el contorno (extruibles por sus caras).
- «En cara» con una cara curva (desde la tarjeta con `en="auto"`, o `en="cara"` por API/MCP) es rectangular, de dos direcciones, con «Dentro» o «Libre»; las mallas no se repiten.
- La aprobación del plugin va atada al hash de cada rueda: al actualizar hay
  que volver a aprobarlo en Archivo › Plugins (si no, `list_plugins` lo muestra
  `authorized: false` y la previa en proceso aparte dice «Falta plugin»).

## Archivos

- `omnicad_plugin_patrones_pro.py` — el plugin (un módulo, sin dependencias nuevas; los íconos PNG vienen rasterizados de `iconos/`).
- `iconos/` — los SVG originales de los tres patrones (fuente de los PNG embebidos en el módulo; no van en la rueda).
- `pyproject.toml` — paquete (entry point `patrones_pro`).
- `tests/test_patrones_pro.py` — 58 pruebas (motor puro + integración real + ventana con clic y flujo completo).
- `casos.json` — casos para `omnicad plugin-test`.
- `MATRIZ_SDK.md` — matriz de compatibilidad con evidencias archivo:línea.

## Licencia y cómo construir el paquete

- Licencia: **GPL-3.0 o posterior**, la misma de OmniCAD (ver `LICENSE` en la raíz del repo).
- La rueda `.whl` no se guarda en git (su hash cambia en cada armado). Se arma con
  `omnicad call pack_plugin folder=plugins_de_fabrica/patrones_pro` desde la raíz del repo.
- Pruebas: desde `clon/`, `.venv/Scripts/python.exe -m pytest ../plugins_de_fabrica/patrones_pro/tests -q`.
