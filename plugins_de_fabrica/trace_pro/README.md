# OmniCAD Trace PRO

Convertí imágenes en **bocetos editables** y **archivos SVG** de alta calidad.
Todo local: sin internet, sin cuentas y sin IA. Sirve igual para un chico de 10 años
que para un ingeniero: una sola tarjeta, cinco campos.

## Instalación (3 pasos)

1. En OmniCAD: **Archivo › Plugins › Instalar plugin…** y elegir la rueda
   `omnicad_plugin_trace_pro-1.4.6-py3-none-any.whl`. Marcarlo y aceptar.
2. Abrir la única herramienta **Trace PRO** y elegir una imagen.
3. Elegir «¿Qué querés crear?» (Boceto, SVG o Ambos), comprobar «Ancho final» y Aceptar.

## Uso

Una sola tarjeta, todo en un lugar:

- **Imagen**: PNG, JPG, BMP, GIF, WEBP o TIFF (se abre solo ese archivo; un «.png» que por dentro es otro formato, como EPS,
  se rechaza con un aviso). Una foto de celular se endereza sola con su orientación EXIF.
- **¿Qué querés crear?**: Boceto editable (un solo paso de deshacer), Archivo SVG, o Ambos.
- **Archivo SVG**: dónde guardarlo; aparece solo con SVG o Ambos.
- **Ancho final** (1.4.1): el ancho del **dibujo** (lo trazado), no el de la imagen entera: pedir 60 mm da un dibujo de 60 mm
  de ancho, con o sin márgenes en la imagen. Vale igual para la vista previa, el boceto y el SVG: la hoja del SVG es la caja del
  dibujo (1.4.2), así un corte láser la abre del tamaño pedido, sin el margen blanco de la imagen. Sin unidad es en mm; también acepta cm, m, in y ft (por ejemplo «6 cm»). Máximo 100 m. Un
  dibujo sin ancho (por ejemplo, una sola línea vertical con «Solo trazo») da un aviso en vez de un resultado.
- **Reemplazar si existe** (1.4.1; en «Más opciones», solo con SVG o Ambos): apagada por defecto. Si el archivo SVG ya existe y
  la casilla está apagada, la herramienta avisa «Ese SVG ya existe» y no toca nada (tampoco crea el boceto); con la casilla
  prendida lo reemplaza. Un archivo de 0 bytes cuenta como nuevo (1.4.4): la app crea vacío el archivo que elegís
  en «Guardar como» antes de llamar al plugin, así que un SVG nuevo se crea sin tocar la casilla. Por MCP y CLI el
  parámetro es `reemplazar`.
- **Mensajes de error** (1.4.2): en la tarjeta son de 45 letras como mucho; el detalle largo (qué se recibió, qué formatos
  vale usar) viaja en las `pistas` del resultado de MCP y CLI.
- **Plano o cara** (justo debajo de Ancho final; solo con Boceto o Ambos): tocá en el visor un
  plano de origen, uno de construcción o una cara plana del modelo; vacío = XY (por MCP/CLI, un plano del origen se pasa como `{"tipo": "plano", "id": "XY"}`). La previa se
  dibuja sobre ese mismo plano o cara. **El dibujo queda centrado** (1.4.3): en el origen del plano o en el
  centro de la cara (no por la esquina de la imagen). Si es más grande que la cara avisa «El dibujo es más grande
  que la cara.» y no cambia la escala. Sin elegir nada (XY) queda como siempre, con la esquina de la imagen en el origen.

En «Más opciones»:

- **Calidad**: Rápida · Alta (tolerancia 0,10 mm) · Ultra (0,045 mm).
- **Tipo**: Automático · Logotipo (limpia más) · Dibujo técnico (conserva detalles finos).
- **Detalle**: deslizador 0–100.
- **Sombras** (1.3.13; solo con SVG o Ambos): deslizador 0–100. Separa matices dentro de cada color (sombras, franjas del
  pelo, el arco de una nariz). 0 = como antes, byte por byte. Más sombras tarda más (hasta ~2×). **La vista previa no las
  muestra** (tiene que contestar en menos de 0,1 s): se ven en el SVG guardado. Los matices no pasan del doble de las
  regiones de Sombras = 0: pasado ese tope, subir el deslizador no suma nada.
- **Solo trazo** (1.4.0; casilla en «Más opciones»): para planos y dibujos de línea gruesa. En vez de dos contornos por cada
  trazo (el borde de afuera y el de adentro) saca **una sola línea por trazo**, sobre su centro, con geometría limpia
  (rectas, arcos y círculos). Usa solo la tinta negra sobre blanco: ignora los colores y las Sombras. **La vista previa no lo
  muestra** (sigue contestando en menos de 0,1 s); se ve al aceptar.

Mientras la tarjeta está abierta, el vector se ve en vivo sobre el plano elegido (previa
chica y cacheada por archivo —ruta, fecha y tamaño—: la miniatura de 400 px se hace una sola vez y mover «Detalle»
no vuelve a leerla ni a decodificarla; si la imagen no se puede leer, la previa dice «No disponible: motivo»). Una imagen
grande que no es JPEG se decodifica en segundo plano: la primera vista dice «imagen grande; tocá Aceptar» y la siguiente
ya dibuja).

El trazado detecta **rectas, círculos y arcos** dentro de la tolerancia de la calidad
elegida; el resto va en splines. Los agujeros se conservan como agujeros.
Si la imagen tiene **tres o más colores** (una bandera, un personaje, un dibujo plano), se detecta sola:
cada zona de color es una región cerrada, con su propio perfil en el boceto y su color medio en el SVG
(hasta 16 colores; los parecidos se juntan y el grano o las zonas muy chicas se funden con lo de al lado).
Un borde que comparten dos regiones se traza **una sola vez**, así no quedan astillas entre ellas; el
borde contra el fondo claro también entra. Con un solo color de tinta el resultado es el de siempre.
Lo más fino que la tolerancia no puede representar (un hilo de menos de ~2 tolerancias) se funde con lo
de al lado.
Las **puntas muy agudas** y el grano de JPEG ya no dejan astillas (perfiles de menos de 0,5 mm²): el trazado
revisa que las curvas vecinas no se crucen, ni siquiera cerca de la punta, y las vuelve a ajustar; una región
que tras ajustarla queda por debajo de 0,5 mm² se funde con la vecina antes de trazar (por eso un dibujo con
muchos retazos puede dar algunas regiones menos que antes). Con tinta de un solo color los contornos chicos
que de verdad existen en la imagen se conservan: en una punta aguda con una spline puede quedar una astilla
muy chica (límite conocido; el trazado de color es más lento que antes, 1,5 a 2 veces).
Si algo no se puede hacer, el botón queda en gris o el mensaje lo dice en una línea.
Una imagen de un color de tinta se traza aunque no se vea oscura: un logo blanco sobre transparente (la tinta es la
opacidad) o rojo sobre verde de igual luminancia (la tinta es la distancia al color del borde). Una gota o cualquier
contorno con una sola punta la conserva filosa.

Partes finas (1.3.7): un trazo de pluma, un tallo o un punto que el filtro de grano borraría se conserva si su tinta es
pura, mide al menos el área mínima (0,5 mm²) una vez engrosado y no es papel con textura. Un solo contorno largo (50 px o
más) se acepta aunque el fondo no esté limpio. Hay un presupuesto de píxeles finos (8000): en una imagen muy cargada se
quedan las piezas más grandes y se pierde la fina antes que ensuciar el boceto (puntos y letras de menos de 0,5 mm² a
escala chica se pierden por diseño). Garantía: un perfil por región y nada peor que 1.3.6 en el banco de 21 imágenes.

Trazos finos y texto chico (1.3.9): la apertura que borra el grano ya no deja un píxel de margen sobre las 2 tolerancias
(antes las letras de 5 px con huecos de 3 px se fundían en un bloque y su relleno salía gris-marrón); el relleno de una zona
se promedia solo con los píxeles que de verdad eran de su color (no con lo que la apertura le fundió); un contorno largo
se mide por su recorrido (no por su caja) para aceptarlo sobre fondo sucio, y una pieza fina pegada a una zona de su
color no se descarta por el área mínima (es parte del contorno de esa zona: así vuelve el borde negro de una estrella).

Puntas, rendijas y tiempo (1.3.10): una unión entre dos segmentos no se corre más que la mitad del más corto (se acabó la espina que alargaba la punta de un trazo fino); la rendija de 2 px entre dos letras (6 px de largo o más) vuelve como trazo, así las letras chicas no se funden; y el ajuste de arcos descarta antes lo caro: el trazado tarda alrededor de 0,75 veces lo que tardaba la 1.3.8 en las imágenes grandes con curvas. Texto de menos de 0,5 mm² (p. ej. «Happy» de `ef10`) se sigue perdiendo por diseño.

Arreglos de la revisión (1.3.11): un contorno ya no queda con copias del mismo punto (una región de `a0e9` se quedaba sin perfil en el boceto); el arco se descarta si dos puntos seguidos están a más de 50° (antes la comparación mezclaba radianes con grados y nunca descartaba); `suavizar=False` del motor llega también al trazado de color; la vista previa ya no se corta en el primer contorno que no entra en su presupuesto; `guardar_svg` exige la extensión `.svg`; el diagnóstico de color cuenta las regiones que quedaron bajo el área mínima (`regiones_bajo_minimo`, 0 en el banco chico); y las partes finas que la apertura quita se engrosan hasta las 2 tolerancias exactas (antes, una unidad menos cuando ese ancho era impar: vuelven rayas finas reales, p. ej. el brillo crema de `c98e`).
Contornos finos y puntos chicos (1.3.12): el contorno negro de 2 px de una estrella chica ya no se parte en pedazos (un píxel de cruce que quedaba del color del fondo, y el tramo diagonal que la apertura cortaba, se conservan); y un punto de menos de 0,5 mm² encerrado en una mancha más oscura (los puntos rosa de un aro negro, el centro de una «a», un bigote claro sobre negro) queda como agujero en vez de salir una mancha negra llena. Límite: ese agujero deja ver el fondo de la hoja (no el color de abajo) y el boceto lo cuenta como un perfil más que las regiones.
Costo: el trazado de color tarda más en imágenes con mucho detalle fino (hasta ~1,4×). Límite conocido: trazos de 1–2 px (la palabra «Happy» de `ef10`), líneas claras finas y puntos negros chicos siguen
perdiéndose o saliendo como manchas; es el costo de la regla de 0,5 mm².

Sombras (1.3.13): con Sombras > 0 los bordes entre los colores de hoy quedan **congelados** (no se mueven ni se parten); los
matices se trazan ADENTRO de cada zona de color, a ~0,5 mm de su borde, con el piso de color que baja al subir el deslizador
(100 ≈ 12, 50 ≈ 21, 1 = 30 de distancia RGB; 30 es el piso de siempre, así que 1 casi no cambia nada). Un matiz entra solo
si su zona conexa mide al menos 2 mm², no es un hilo (ancho medio mayor que el de las partes finas) y se distingue del color
dominante; el grano y los degradados suaves no entran. Tope: las regiones no pasan del doble de las de Sombras = 0 (se
descartan primero los matices más chicos). Con «Boceto y SVG» el boceto también trae los perfiles de los matices. Límites: un
matiz no llega al borde de su color (queda ~0,5 mm adentro), no se ataca el color de fondo que el plugin no dibuja, un color
grande y liso con un degradado muy suave puede quedar con pocas franjas, y en algunos visores se ve una línea blanca finita
entre regiones vecinas (el mismo antialias que ya había entre cualquier par de regiones).

Fidelidad (1.3.13): `tests/bench.py` suma la columna «Difiere >32 %»: el porcentaje de píxeles que el plugin dibuja cuyo color
trazado (región pintada con su relleno) difiere del original en más de 32 de distancia RGB; el fondo que no dibuja no cuenta.

Solo trazo (1.4.0): módulo `lineas.py` (numpy/scipy/PIL, nada nuevo que instalar). Pasos: tinta por Otsu (sin colores) →
adelgazado de Zhang-Suen → cruces y puntas por número de cruces → poda de rebabas (menos de ~2 anchos de trazo) → grafo de
trazos entre nodos → varios trazos sobre una misma circunferencia dan **un círculo** (cobertura ≥ 330°); si la cruzan otros
trazos (la perilla con sus patas) sale **un arco por tramo, todos con el mismo centro y radio** (la tolerancia de «es una
circunferencia» es relativa al grosor del trazo, no fija en mm: no depende de la resolución) → el resto se ajusta con
`ajuste.py`; un tramo que son pocas rectas y curvas redondeadas se rehace por su **curvatura** (`_ajuste_tangente`:
tramos rectos por PCA, redondeados por círculo, uniones por tangente o cruce; las esquinas vivas quedan vivas) y solo lo
que no es recta ni circunferencia queda como spline de pocos puntos (las curvas libres: el jarrón, el pie, la pantalla) →
las rectas casi horizontales o verticales quedan exactas → los trazos que se cruzan comparten **exactamente** el mismo
punto. Sin entidades de menos de 0,3 mm (de 1,2 grosores para los tramos), sin trazos repetidos y sin lazos más chicos
que el grosor del trazo. Un trazo fino (el de una boca de
gato) sale como UNA línea, no como un lazo. Con la casilla apagada el resultado es idéntico byte por byte al de la 1.3.13
(`tests/test_trace_pro.py::test_sin_solo_trazo_el_resultado_es_identico_a_1_3_13`). La lámpara de `tests/fixtures/lampara.png`
(400×600 px): 24 trazos, 36 entidades, 0,3 s; a 1024×1536 px (tamaño real, 414 mm: `tests/fixtures/lampara_grande.png`),
~1 s: 24 trazos, 35 entidades (19 rectas, 10 arcos, 6 splines de 8 a 14 puntos), la perilla en 2 arcos de r = 17,3 mm con el
mismo centro, 0 puntas sueltas y ningún par de puntos distintos a menos de 3 mm. El modelo trae `modo: "trazo"`, `grosor_mm` y, en
cada contorno, `abierto`; el SVG trae un `<path>` sin relleno por trazo (`stroke-width` = el grosor medido).
Límites: es para dibujo de línea, no para áreas rellenas (un ojo negro relleno no es un trazo y se pierde, y avisa
«N zona(s) rellena(s) de tinta sin trazar»; una imagen sin trazos da «No se encontró nada para trazar»); desde 150 trazos
avisa que va a tardar y con más de 600 dice «Hay N trazos…» y no corre; donde dos trazos gruesos se pisan casi tangentes (las
orejas de un gato sobre su cabeza) el cruce sale con restos y la curva puede ondular; una esquina muy redondeada que se
junta con una curva libre en el mismo tramo sale como spline y no como arco + recta; una cota o un texto dentro del dibujo
se traza como un trazo más (la lámpara con medidas dibujadas no sale limpia).

## Calidad medida (banco sintético, verdad conocida)

`tests/bench.py` genera 33 imágenes (formas, 3 resoluciones, antialiasing, ruido y JPEG),
compara contra `trace_image` del núcleo con la misma imagen y escribe `tests/bench_resultado.md`.
Resumen de la última corrida (calidad Alta): error de contorno P95 ≤ 0,10 mm en 31/31 casos,
agujeros conservados 17/17, círculos detectados como círculos 25/25; Ultra: P95 ≤ 0,05 mm en 2/2.

Bordes de varios colores (1.3.6): antes de suavizar se les quita la escalera de los lados de píxel (cada tramo recto se
reemplaza por su punto medio; las esquinas reales y los vértices donde se juntan 3 zonas quedan exactos). Sobre una elipse de dos
colores los cambios de signo de la curvatura (ondas) pasan de 237 a 0, y en arcos casi rectos de 26 a 0.

## Desarrollo y pruebas

```
<python de OmniCAD> -m pytest tests/test_trace_pro.py -q      # motor puro + SVG
<python de OmniCAD> -m ruff check omnicad_plugin_trace_pro tests
python -m omnicad.cli plugin-test <whl> casos.json --strict --allow archivos   # desde D:\PROGRAMA\clon
python tests/bench.py --salida tests/bench_resultado.md
```

Estructura: el motor puro (numpy/PIL/scipy, sin SDK) vive en `omnicad_plugin_trace_pro/` dividido
por trabajo (`base.py`, `contornos.py`, `ajuste.py`, `colores.py` y `red.py` para varios colores, `lineas.py` para Solo trazo, `salida.py`, `motor.py` orquesta) y
`__init__.py` es la única tarjeta del plugin. El núcleo de OmniCAD no se toca.

## Licencia

GPL-3.0-or-later (`LICENSE`, que también va dentro de la rueda). El código es propio, en numpy/scipy/Pillow; las ideas de
colores y bordes compartidos vienen de vtracer (MIT) e imagetracerjs (Unlicense), reescritas, y sus avisos siguen en
`colores.py` y `red.py`.

## Pendiente (P1, otra entrega)

Recorte y rotación, candidatos Simplificado/Equilibrado/Máximo,
restricciones sugeridas, calibración por dos puntos y caché por hash.
