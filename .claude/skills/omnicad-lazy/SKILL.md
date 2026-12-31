---
name: omnicad-lazy
description: Puertas y control automático para modelar en OmniCAD sin errores, pensada para modelos chicos o gratis (DeepSeek, GLM, Kimi, Nemotron, MiniMax). Cargala SIEMPRE junto con la skill omnicad cuando vayas a crear, cambiar o revisar una pieza o un modelo 3D (boceto, extruir, empalme, texto, parámetros, STL, muestra en color), y antes de decir "listo". No sirve para probar OmniCAD a la tortura (omnicad-test), hacer plugins (omnicad-plugins) ni arreglar el código del programa.
---

# omnicad-lazy: no digas "listo" sin prueba

Va junto con `omnicad` (herramientas y errores). Acá están las trampas y cómo no caer.
**"Sin errores" no es "bien".** OmniCAD responde `ok: true` aunque la pieza haya quedado partida, con un texto al revés o sin cambiar nada.

## Windows: comandos en PowerShell
- Un programa con ruta entre comillas se ejecuta con `&`: `& "D:\carpeta\omnicad.exe" --help`.
- No existen `head`, `if exist`, `&&` ni `export`. Para recortar: `| Select-Object -First 50`.

## 0. Antes de la primera herramienta
1. Decí en una línea: ¿podés ver imágenes? Si no, escribí `visual: NO VERIFICADO` y no afirmes nada sobre el aspecto.
2. Escribí la lista de cuerpos (nombre y color) y la tabla de parámetros (nombre = valor).
3. ¿Hay foto de referencia? Anotá qué tiene: silueta, bordes, qué está a la vista y qué no.
4. ¿Hay una pieza comprada (eje, motor, portalámparas, imán)? Va como cuerpo maqueta con sus medidas. Si no las tenés, decí "SIN VERIFICAR".

## 1. Reglas que frenan
1. `create_parameter` primero. Toda medida es el nombre de un parámetro o una expresión.
2. Los números de `draw_*` NO quedan como medida: después de dibujar, `add_dimension` con `value: "param"`. `get_sketch` tiene que dar `dof: 0` (los bocetos con texto quedan en 2).
3. Leé `avisos` en CADA respuesta. Hay un aviso: frená y arreglalo.
4. Después de cada `join`, `cut` o `intersect`: pasá `target` y comprobá que `volume` cambió (join sube, cut baja). Si no cambió, no tocó nada.
5. Nunca `undo` después de un `ok: false`: no quedó nada que deshacer y borrás el paso bueno anterior.
6. No elijas `profile: 0` a ciegas. Mirá `get_sketch` → `profiles[].area` (en dos círculos concéntricos, 0 es el disco y 1 el anillo).
7. Si algo falla, cambiá el orden o la forma de hacerlo. No lo esquives haciendo "la mitad".
8. Ponele nombre a cada cuerpo (`rename`).
9. No pises versiones: `pieza_v1.omnicad`, `pieza_v2.omnicad`.
10. Recetas obligatorias (leé `recetas.md` ANTES si tu pieza lleva: texto o números, bordes redondeados, colores, muestra 3D, pieza comprada o encastres).

## 2. Después de cada cuerpo
`check_geometry` (`solids: 1`, `closed: true`) y `get_timeline` (todos los pasos `ok`). Mirá una vista con `get_viewport_image`.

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
  "angosto_y_ancho": [["Numero1", "Numero2"]]
}
```
`prueba`: TODAS las medidas que el usuario podría cambiar. `pared_exceptuada` acepta `*`: solo para relieves a propósito, y decilo.

3. Corré `scripts/control.py`, que está en la carpeta de esta skill (trabaja sobre una copia, no toca tu archivo):

```
python "<carpeta de esta skill>/scripts/control.py" pieza.omnicad
```
En Windows, `py` en lugar de `python`. Si dice que no encuentra la CLI, poné su ruta en la variable `OMNICAD_CLI`.

4. Hay un `FAIL`: arreglá la pieza y volvé a correr. **No cambies el control.json para que pase** (no saques parámetros de `prueba`, no agregues excepciones sin decirlo).
5. Abrí los 4 PNG que imprime `C10` y compará con la referencia. El control NO ve: un 6 dado vuelta, un escalón, un bulto, un agujero a la vista, una muesca que se asoma. Eso lo mirás vos.

## 4. Reporte (formato fijo, corto)
```
control.py: <línea RESULTADO pegada tal cual>
visual: <igual / distinto: qué> (o NO VERIFICADO)
voladizos: <cuerpo y mm², o 0>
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
| "puede haber tomado otra arista" | Rehacé el empalme con un selector de caras, antes de los cortes |
| "El radio no entra" | Empalmá ANTES de cortar; una esquina del perfil igual al radio no entra: agrandala |
| "Restricciones en conflicto" al cambiar un parámetro | Esa cota depende de otra: calculala como expresión, no dos cotas peleadas |
| Un bug del programa | Anotalo en `BUGS_OMNICAD.md` (herramienta, argumentos, mensaje, cómo repetirlo). No lo arregles |
