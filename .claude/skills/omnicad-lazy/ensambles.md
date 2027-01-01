# Piezas que se mueven: ensamble y animación (probado con OmniCAD 0.5.1)

## Orden (no lo cambies)
1. Modelá TODOS los cuerpos, en su lugar, con sus cortes. Un corte o unión hecho después de una unión sigue solo a la
   pieza que corta. Si alcanza a dos piezas que se mueven distinto, queda fijo (OmniCAD avisa «queda fijo en el
   espacio»): hacé uno por pieza, o `move_feature` antes del primer componente.
2. Un componente por cuerpo. `ground_component` en el que no se mueve.
3. `create_rigid_group` para lo que viaja junto. `create_as_built_joint` para giros y correderas (no mueve la pieza;
   `create_joint` sí la mueve). Poné límites.
4. `create_motion_link` entre uniones. Relación = recorrido de la segunda / recorrido de la primera.
5. Probá: `drive_joint` en los dos extremos y MEDÍ el recorrido. `motion_study` con `check_interference` y 5 pasos
   (más pasos agotan el tiempo de espera).
6. Cargá en `movimientos` del control.json cada unión que se mueve sola (no las rígidas ni las que arrastra un
   vínculo): sin eso `control.py` da FAIL.

## Guion gráfico (las acciones NO siguen las uniones)
- Antes: `drive_joint` a 0. Después: `save_document`.
- Lo que se mueve junto va con el mismo `start` y `duration`. Partí cada giro en tramos de 12° como mucho.
- Cada cuerpo gira sobre el centro de su caja, no sobre el perno. La acción de giro lleva UN solo cuerpo y además
  una `translation`. P = punto del perno, C = centro de la caja del cuerpo, d = P − C, a = ángulo:

| Eje | tx | ty | tz |
|---|---|---|---|
| X | 0 | dy·(1−cos a) + dz·sin a | dz·(1−cos a) − dy·sin a |
| Y | dx·(1−cos a) − dz·sin a | 0 | dz·(1−cos a) + dx·sin a |
| Z | dx·(1−cos a) + dy·sin a | dy·(1−cos a) − dx·sin a | 0 |

  Tramo siguiente: C nuevo = P + R·(C − P) (no midas de nuevo).
- Mirá `get_animation_frame` al final de cada tramo: la pieza sigue en su perno.
- Un cuerpo agregado después de crear el guion queda siempre visible: acción `type: "visibility", visible: false, duration: 0` en t=0.
- Resorte que se comprime: varios resortes de distinta altura alternados con `visibility`.
- `export_animation_video`: `fps: 8`, 480×360. Más de 15 cuerpos: `fps: 4`, 320×240. Comprobá que el archivo exista.

## Piezas que se empujan (leva, palanca, tope, engranaje)
- La que empuja y la empujada se tocan en reposo y durante el recorrido. Un vínculo solo no alcanza.
- El punto de contacto va lejos del eje de giro: justo sobre el eje, girar no empuja nada.
- Recorrido ≈ distancia al eje × sen(ángulo). Poné ese valor en el vínculo, medilo y declaralo en `transmisiones`.
