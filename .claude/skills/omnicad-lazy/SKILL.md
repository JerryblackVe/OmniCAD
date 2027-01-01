---
name: omnicad-lazy
description: Puertas y control automático para modelar en OmniCAD sin errores y parecido a lo pedido (piezas sueltas, máquinas y ensambles que se mueven), pensada para modelos chicos o gratis (DeepSeek, GLM, Kimi, Nemotron, MiniMax). Cargala SIEMPRE junto con la skill omnicad cuando vayas a crear, cambiar o revisar una pieza o un modelo 3D (boceto, extruir, empalme, texto, parámetros, STL, muestra en color), y antes de decir "listo". No sirve para probar OmniCAD a la tortura (omnicad-test), hacer plugins (omnicad-plugins) ni arreglar el código del programa.
---

# omnicad-lazy: no digas "listo" sin prueba

Va junto con `omnicad` (herramientas y errores). Acá están las trampas y cómo no caer.
**"Sin errores" no es "bien".** OmniCAD responde `ok: true` aunque la pieza haya quedado partida, con un texto al revés o sin cambiar nada.
**"Válido" no es "parecido".** Cajas y cilindros apilados pasan todos los controles y no se parecen a nada.
¿Algo se mueve, gira o se anima? Leé `ensambles.md` ANTES de modelar.

## Windows: comandos en PowerShell
- Un programa con ruta entre comillas se ejecuta con `&`: `& "D:\carpeta\omnicad.exe" --help`.
- No existen `head`, `if exist`, `&&` ni `export`. Para recortar: `| Select-Object -First 50`.

## 0. Antes de la primera herramienta
1. Decí en una línea: ¿podés ver imágenes? Si no, escribí `visual: NO VERIFICADO` y no afirmes nada sobre el aspecto.
2. Escribí la lista de cuerpos (nombre y color) y la tabla de parámetros (nombre = valor).
3. **Ficha de forma**, una fila por cuerpo, ANTES de modelar (haya foto o solo un texto):

| Cuerpo | Rasgos que se tienen que ver | Cómo se construye |
|---|---|---|
| bastidor | forma de C, esquinas redondas, 4 agujeros en aletas | perfil lateral dibujado + extruir + vaciar el centro + empalme |

   Los rasgos van a `rasgos` del control.json, uno por uno (también las cantidades). Copialos de lo pedido, no de lo
   que te salió.
   Con foto y sin medidas: elegí UNA medida ancla (una rosca, un eje) y leé de la foto 3 o más proporciones
   (alto/ancho, diámetro/alto) → `proporciones`. Las medidas salen de ahí, no de memoria.
4. ¿Hay una pieza comprada (eje, motor, portalámparas, imán)? Va como cuerpo maqueta con sus medidas. Si no las tenés, decí "SIN VERIFICAR".

## 1. Reglas que frenan
0. **La forma se dibuja, no se apila.** `create_box`/`create_cylinder` solo si la pieza ES una caja o un cilindro.
   | Si la pieza es | Usá |
   |---|---|
   | contorno curvo, forma de C o de L, escalones | un boceto del perfil (líneas + arcos) y `extrude` |
   | torneada (eje, rueda, perilla, resorte-guía) | medio perfil y `revolve` |
   | barra o tubo que dobla | `sweep` por la curva |
   | cambia de sección | `loft` |
   Fundición o plástico inyectado: empalme en todo lo que se toca. Primero la pieza más grande, sola: comparala
   con lo pedido antes de seguir con las otras.
1. `create_parameter` primero. Toda medida es el nombre de un parámetro o una expresión.
2. Los números de `draw_*` NO quedan como medida: después de dibujar, `add_dimension` con `value: "param"`. `get_sketch` tiene que dar `dof: 0` (los bocetos con texto quedan en 2).
3. Leé `avisos` en CADA respuesta. Hay un aviso: frená y arreglalo.
4. Después de cada `join`, `cut` o `intersect`: pasá `target` y comprobá que `volume` cambió (join sube, cut baja). Si no cambió, no tocó nada.
5. Nunca `undo` después de un `ok: false`: no quedó nada que deshacer y borrás el paso bueno anterior.
6. No elijas `profile: 0` a ciegas. Mirá `get_sketch` → `profiles[].area` (en dos círculos concéntricos, 0 es el disco y 1 el anillo).
7. Si algo falla, cambiá el orden o la forma de hacerlo. No lo esquives haciendo "la mitad".
8. Ponele nombre a cada cuerpo (`rename`).
9. No pises versiones: `pieza_v1.omnicad`, `pieza_v2.omnicad`.
10. Recetas obligatorias (leé `recetas.md` ANTES si tu pieza lleva: texto o números, bordes redondeados, colores, muestra 3D, pieza comprada o encastres, carcasa o fundición, arcos, resortes o `execute_code`).

## 2. Después de cada cuerpo
`check_geometry` (`solids: 1`, `closed: true`) y `get_timeline` (todos los pasos `ok`). Mirá una vista con `get_viewport_image`.

## 2b. Puerta de parecido (obligatoria)
1. `set_view` hasta copiar el ángulo de la foto y `manage_named_views` `save` con nombre `referencia`
   (si ya existe: `delete` primero). Sin foto: saltá este paso y compará contra la ficha de forma.
2. Escribí las **5 diferencias más grandes** entre lo pedido y tu render, de mayor a menor. Prohibido "se parece".
3. Si tenés herramienta de subagente (`task`): pasale SOLO las dos imágenes y pedile las 5 diferencias. No le cuentes
   qué hiciste.
4. Arreglá las más grandes y repetí, hasta 3 vueltas. Las que queden van en el reporte.

## 3. Puerta final (obligatoria)
1. `save_document`.
2. Escribí `<pieza>.control.json` al lado de la pieza:

```json
{
  "prueba": {"alto": 125, "pared": 5, "holgura": 0.3},
  "min_pared": 1.2,
  "pared_exceptuada": [],
  "choques_permitidos": [],
  "medidas": [{"cuerpo": "Numero1", "eje": "z", "parametro": "numero_alto"}],
  "angosto_y_ancho": [["Numero1", "Numero2"]],
  "rasgos": [{"cuerpo": "Base", "rasgo": "4 esquinas redondas", "medir": {"buscar": "empalme", "medida": 3, "cantidad": 4}},
             {"cuerpo": "Base", "rasgo": "2 agujeros de 5", "medir": {"buscar": "agujero", "medida": 5, "cantidad": 2}},
             {"cuerpo": "Numero1", "rasgo": "el 1, del lado izquierdo", "visto": true},
             {"cuerpo": "Numero2", "rasgo": "el 2, del lado derecho", "visto": true},
             {"cuerpo": "Eje", "rasgo": "punta redondeada", "visto": true}],
  "referencia": "foto.png",
  "vista_referencia": "referencia",
  "proporciones": [{"a": ["*", "z"], "b": ["*", "x"], "esperado": 1.4},
                   {"a": ["Base", "z"], "b": ["*", "z"], "esperado": 0.1},
                   {"a": ["Eje", "x"], "b": ["Base", "x"], "esperado": 0.25}],
  "movimientos": [{"union": "Corredera", "slide": -20, "cuerpo": "Eje", "eje": "z", "recorrido": -20}],
  "transmisiones": [["Palanca", "Eje"]],
  "imprimible": true
}
```
`rasgos`: al menos uno por cuerpo. **Todo lo que se pueda contar lleva `medir`** (el control lo cuenta en el
documento, no le alcanza tu palabra): `buscar` = `agujero` (`medida` = diámetro), `empalme` (radio; uno por cara
redondeada), `chaflan` (ancho), `cuerpo` (cuántos cuerpos) o un selector de caras (`%CYLINDER`: saliente redondo,
`medida` = radio; `%PLANE`). `cantidad`: la que PIDIERON, no la que te salió. `medida` acepta un parámetro. Solo lo que
no se puede contar ("forma de C") va con `visto: true`, y solo si lo VISTE: sale `SIN COMPROBAR` y no es PASS.
Sin foto: `"referencia": null` y borrá `vista_referencia` y `proporciones`. No es para imprimir (máquina de metal, maqueta): `imprimible: false`.
`medidas` (opcional): un cuerpo mide en ese eje lo que vale el parámetro. `angosto_y_ancho`: solo si hay texto
(`recetas.md`); sin texto, borralo. La impresora no es de 256 mm: `"cama": [x, y, z]`.
`movimientos`: obligatorio si algo se mueve. Uno por unión que se mueve sola (las rígidas y las que arrastra un
vínculo no), en su extremo, nunca 0: `rotation` o `slide`, qué cuerpo se corre, en qué eje y cuánto (0 si gira
sobre su centro). Sin uniones, borralo. `cuerpo` de un rasgo: un nombre; un patrón solo para copias iguales.
`transmisiones`: obligatorio si hay vínculos de movimiento. Pares [el que empuja, el empujado] (correa: cada polea
con la correa). Tienen que tocarse (0,5 mm) en reposo y en cada movimiento: un vínculo mueve piezas aunque haya
aire entre ellas, y eso no es un mecanismo (C14). Sin vínculos, borralo. Si de verdad no se tocan (cable o
correa que no modelaste), poné el motivo como texto: queda AVISO y va en el reporte.
`prueba`: TODAS las medidas que el usuario podría cambiar, cada una con un valor DISTINTO al que tiene.
`pared_exceptuada` acepta `*`: solo relieves a propósito y maquetas de piezas compradas (no se imprimen), y decilo.

3. Corré `scripts/control.py`, que está en la carpeta de esta skill (trabaja sobre una copia, no toca tu archivo):

```
python "<carpeta de esta skill>/scripts/control.py" pieza.omnicad
```
En Windows, `py` en lugar de `python`. Si dice que no encuentra la CLI, poné su ruta en la variable `OMNICAD_CLI`.

4. `SIN COMPROBAR`: agregale `medir` si se puede contar; si no, miralo en una vista y nombralo en el reporte. No es PASS.
   No inventes un `medir` que no mida ese rasgo. Hay un `FAIL`: arreglá la pieza y volvé a correr. Un FAIL no se explica: se arregla. **No cambies el control.json para que pase** (no saques parámetros de `prueba`, ni rasgos, ni proporciones; no agregues excepciones sin decirlo).
5. Abrí los PNG que imprime `C10` (y `comparacion.png`) y compará con la referencia. El control NO ve: un 6 dado vuelta, un escalón, un bulto, un agujero a la vista, una muesca que se asoma. Eso lo mirás vos.

6. **Mostrala en el visor 3D. Siempre, aunque no lo pidan**, con el control ya sin `FAIL`:
   `export_viewer` con `path` = `<carpeta de la pieza>/<pieza>_visor.html` (ruta absoluta) y `overwrite: true`,
   y abrilo vos (Windows: `Start-Process "<ruta del html>"`). Si cambiás algo después, volvé a generarlo.
   Con uniones de giro o corredera, las piezas se mueven ahí arrastrándolas: decíselo a la persona.

## 4. Reporte (formato fijo, corto)
```
control.py: <línea RESULTADO pegada tal cual>
sin comprobar: <las líneas SIN COMPROBAR, o 0>
diferencias: <las que quedan contra lo pedido> (o visual: NO VERIFICADO)
voladizos: <cuerpo y mm², o 0>
visor: <ruta del _visor.html, abierto sí/no>
sin verificar: <medidas de piezas compradas, impresión real...>
NO HECHO: <lo pedido que no hiciste y por qué, o nada>
```
Prohibido escribir "OK" sin número, o dar por hecho algo que no corriste.
Si el usuario pidió VER algo ("abrime", "mostrame"), ejecutá vos el comando que lo abre.

## Si ves esto, hacé esto
| Aviso o síntoma | Qué hacer |
|---|---|
| "dejó el cuerpo partido / abierto" | Las partes se tocan apenas: superponelas 0,2 mm o hacé un solo perfil y revolvelo |
| "no tocó ningún cuerpo" o el volumen no cambió | Posición o sentido de la extrusión mal: revisá `target` y el signo |
| "puede haber tomado otra arista" en un empalme | Rehacé el empalme con un selector de caras, antes de los cortes |
| Lo mismo en una unión | Borrá el vínculo y la unión y creala de nuevo sobre un vértice o una cara |
| "El radio no entra" | Empalmá ANTES de cortar; una esquina del perfil igual al radio no entra: agrandala |
| "Restricciones en conflicto" al cambiar un parámetro | Esa cota depende de otra: calculala como expresión, no dos cotas peleadas |
| Un bug del programa | Anotalo en `BUGS_OMNICAD.md` (herramienta, argumentos, mensaje, cómo repetirlo). No lo arregles |
