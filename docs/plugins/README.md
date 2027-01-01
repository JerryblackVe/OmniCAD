# Cómo hacer plugins para OmniCAD

Guía completa, de cero a un plugin complejo. Está escrita para que la siga una persona o una IA sin otra ayuda.
SDK **1.92** (API 1). El código del SDK está en `clon/omnicad/sdk.py`.

## Qué puede hacer un plugin

| Querés… | Usás | Se ve en |
|---|---|---|
| Una función que llama un agente o la terminal | `@plugin.herramienta` | MCP y CLI (`omnicad call`) |
| Un paso nuevo del timeline, con parámetros y recálculo | `@plugin.operacion` | Timeline, receta `.omnicad`, MCP y CLI |
| Una tarjeta con campos, selección en la vista y vista previa | `plugin.comando` | Cinta UTILIDADES › COMPLEMENTOS (y el grupo que declare) |
| Un botón que hace cosas con cualquier herramienta, sin paso propio en el timeline | `@plugin.accion` | Cinta UTILIDADES › COMPLEMENTOS, MCP y CLI |
| Un panel con texto, tablas, gráficos o imágenes | `@plugin.panel` | Cinta, MCP y CLI |
| Una acción o un panel en el clic derecho de una cara, arista, perfil o cuerpo | `contexto` | Clic derecho y tira de sugeridos |
| Una barra de botones sobre la vista | `plugin.barra` | Vista, UTILIDADES › COMPLEMENTOS, MCP y CLI |
| Repetir con un botón lo que ya hiciste, sin escribir código | **Grabar macro** (SDK 1.36) | Cinta UTILIDADES › COMPLEMENTOS, MCP y CLI |
| Un tema de color propio, un submenú con tus botones o un paquete de íconos | `plugin.tema`, `plugin.menu`, `plugin.iconos` (SDK 1.37 a 1.39) | Preferencias › Apariencia y Cinta, cinta, MCP y CLI |
| Usar la revisión de impresión, el render o el estudio de movimiento de la app | `sdk.llamar` | Ver «Motores de la app» |
| Reaccionar cuando se guarda, se abre o cambia el diseño | `@plugin.evento` | — |
| Abrir, insertar o exportar otro formato de archivo | `plugin.formato` | Archivo › Abrir y Exportar, MCP y CLI |
| Opciones que la persona cambia y se recuerdan | `plugin.preferencia` | Archivo › Administrar plugins › Preferencias, MCP y CLI |
| Saber desde dónde se mira y orientar la vista | `sdk.llamar` con las herramientas de cámara | La vista 3D |

**Límites honestos:** un plugin es código Python con los permisos de OmniCAD (no hay caja de seguridad), no
importa Qt ni arma widgets propios (las asas de la vista se piden por campo: «Asas en la vista»; tablas, gráficos,
imágenes y barras se piden como datos: «Clic derecho, barras y paneles con datos»). Un cambio de su
código se toma sin cerrar OmniCAD (ver «Probar mientras lo hacés»).

Importá las bibliotecas pesadas (`scipy`, `trimesh`, `torch`, `sklearn`, `pandas`, `matplotlib`) dentro de la
función que las usa, no arriba del archivo: así el plugin no demora el arranque.

```python
def suavizar(malla):
    from scipy.ndimage import gaussian_filter
    return gaussian_filter(malla, 1)
```

## Empezar en 5 minutos

1. Copiá la carpeta [`clon/tests/plugins_prueba/01_simple`](../../clon/tests/plugins_prueba/01_simple) a una carpeta tuya.
2. Elegí un **ID**: minúsculas, números y `_`, empieza con letra, hasta 24 caracteres, sin `__` y sin terminar en `_`
   (por ejemplo `mis_medidas`). Renombrá el archivo a `omnicad_plugin_<ID>.py` y cambiá el ID en `pyproject.toml`.
3. Armá el paquete (no hace falta pip ni internet):
   ```bash
   omnicad call pack_plugin folder=/ruta/a/mi_plugin
   ```
   Deja `dist/omnicad_plugin_<...>-py3-none-any.whl` dentro de la carpeta.
4. En OmniCAD: **Archivo › Administrar plugins › Instalar plugin…**, elegí el `.whl`, mirá qué va a poder tocar (leído de su código: es lo que dice, no un límite), instalá, marcá el plugin y **Aceptar**. Lo mismo sale con `check_plugin_package` (`touches`).
5. Los comandos ya están en UTILIDADES › COMPLEMENTOS, sin reiniciar. Comprobá que cargó:
   ```bash
   omnicad call list_plugins
   ```
   Si `loaded` es `false`, `error` dice por qué, en una línea.

## Los ejemplos

Viven en `clon/tests/plugins_prueba/` (son material de las pruebas, ya no hay carpeta `clon/tests/plugins_prueba/`). Se prueban solos (empaquetar, instalar, activar y usar) en `clon/tests/test_sdk_ejemplos.py`, `test_sdk_acciones.py`,
`test_sdk_formatos.py`, `test_sdk_eventos.py`, `test_sdk_campos.py`, `test_sdk_selectores.py`, `test_sdk_vista.py`,
`test_sdk_enganche.py`, `test_sdk_entrada.py`, `test_sdk_manipuladores.py`, `test_sdk_interfaz.py` y `test_camara.py`.

| Carpeta | ID | Muestra |
|---|---|---|
| [`01_simple`](../../clon/tests/plugins_prueba/01_simple) | `medidas` | Herramienta, panel, preferencia y evento |
| [`02_dialogo`](../../clon/tests/plugins_prueba/02_dialogo) | `placa` | Operación con tarjeta de 7 campos: longitudes, entero, lista y «Más opciones» |
| [`03_parametrica`](../../clon/tests/plugins_prueba/03_parametrica) | `saliente` | Operación que elige una cara, depende de ella y sigue al modelo cuando cambia |
| [`04_extrusion`](../../clon/tests/plugins_prueba/04_extrusion) | `extrusion` | Extruye perfiles de un boceto (con huecos) y sigue a sus cotas; los perfiles se eligen en la vista (o por MCP y CLI) y la distancia se mueve con una flecha |
| [`05_accion`](../../clon/tests/plugins_prueba/05_accion) | `bisagra` | Acción: dibuja dos alas, las une con una bisagra y pinta una, en un solo paso de deshacer |
| [`06_formato`](../../clon/tests/plugins_prueba/06_formato) | `off` | Formato propio: abre, inserta y exporta mallas OFF |
| [`formato_de_datos`](../../clon/tests/plugins_prueba/formato_de_datos) | `notas` | Guarda notas con número de formato y migra los archivos viejos (1→2→3) al abrirlos, en un solo paso de deshacer |
| [`formato_con_informe`](../../clon/tests/plugins_prueba/formato_con_informe) | `piezas` | Formato `.pzs`: importa con nombres, colores, árbol e informe; exporta con opciones (SDK 1.56) |
| [`07_eventos`](../../clon/tests/plugins_prueba/07_eventos) | `historial` | Un manejador corto por cada evento de SDK 1.10; un panel y una herramienta dicen qué pasó |
| [`08_compuesta`](../../clon/tests/plugins_prueba/08_compuesta) | `soporte` | Herramienta compuesta: extruye un perfil, redondea las esquinas y agujerea, en un solo paso editable |
| [`09_exportar`](../../clon/tests/plugins_prueba/09_exportar) | `ficha` | Acción que guarda medidas en un archivo elegido: campos de archivo, color, deslizador y calculado, y campos que se muestran según otro |
| [`10_visor_y_boceto`](../../clon/tests/plugins_prueba/10_visor_y_boceto) | `pilar` | Dibujos y controles flotantes en la vista, una herramienta de boceto, una capa que queda y avisos del boceto |
| [`11_motor_externo`](../../clon/tests/plugins_prueba/11_motor_externo) | `torsion` | Tarjeta y flechas en Python, cálculo en un motor externo: el mismo motor en Python y en Rust (SDK 1.15) |
| [`12_datos`](../../clon/tests/plugins_prueba/12_datos) | `fichas` | Anota una nota en una pieza y la obra en el diseño: quedan dentro del archivo; un panel las muestra |
| [`13_enganches`](../../clon/tests/plugins_prueba/13_enganches) | `enganches` | Una herramienta de boceto que engancha como las nativas y una acción que muestra los candidatos |
| [`14_camara`](../../clon/tests/plugins_prueba/14_camara) | `mirar` | Acción que pone de frente la cara elegida (cámara y navegación) |
| [`15_arrastre`](../../clon/tests/plugins_prueba/15_arrastre) | `arrastre` | Una marca que se arrastra con el mouse en la vista y en el boceto; Esc la devuelve |
| [`16_manipuladores`](../../clon/tests/plugins_prueba/16_manipuladores) | `torre` | Extrusión con flecha, anillo, un asa propia que mueve dos campos y botones flotantes en grupo; una estrella de boceto que se estira |
| [`17_selectores`](../../clon/tests/plugins_prueba/17_selectores) | `selectores` | Un clic elige la cadena tangente y la lista la muestra; selección por radio, rango y campo en gris (SDK 1.20) |
| [`18_interfaz`](../../clon/tests/plugins_prueba/18_interfaz) | `mirador` | Una acción en el clic derecho de una cara, un panel con tabla, gráfico e imagen, una barra de botones y el panel en el clic derecho del timeline, el navegador, el boceto y la vista vacía |
| [`19_motores`](../../clon/tests/plugins_prueba/19_motores) | `motores` | Una ficha de fabricación (revisión de impresión y una imagen) y un recorrido de una unión, con los motores que ya trae la app |
| [`20_personalizar`](../../clon/tests/plugins_prueba/20_personalizar) | `estilo` | Un tema de color, un submenú con dos acciones, un paquete de íconos y un estilo visual (SDK 1.37 a 1.39 y 1.60) |
| [`21_encaje_prueba`](../../clon/tests/plugins_prueba/21_encaje_prueba) | `encaje_prueba` | Cajas modulares tipo Gridfinity con lo que ya hay: una acción que dibuja una cuadrícula de celdas (cada una, un perfil) y una compuesta que levanta un pie en cada celda elegida (test: `test_p498_encaje_prueba.py`) |
| [`21_icono`](../../clon/tests/plugins_prueba/21_icono) | `conicono` | Un plugin con su ícono propio (un `icono.svg` al lado del código) en la lista de Plugins |
| [`22_celdas`](../../clon/tests/plugins_prueba/22_celdas) | `celdas` | Una rejilla de 6 × 4 donde se prenden celdas con un clic y una losa en cada una prendida (SDK 1.40; test: `test_sdk_celdas.py`) |
| [`23_mosaico`](../../clon/tests/plugins_prueba/23_mosaico) | `mosaico` | Campo `opciones` con `iconos` (SDK 1.41): la forma se elige con miniaturas (un nombre de ícono de OmniCAD o un PNG cuadrado de hasta 128 px por opción, hasta 12 opciones); para MCP y CLI el valor sigue siendo la clave (test: `test_sdk_mosaico.py`) |
| [`24_anotar`](../../clon/tests/plugins_prueba/24_anotar) | `anotar` | Anotaciones sobre la vista (SDK 1.81): pincel libre, resaltador, flecha y texto con color libre, `alfa`, rótulo con `letra` y `fondo`, capa `fija=True`, `simplificar_trazo` y `rayo_contra_cuerpos` (test: `test_p573_anotaciones.py`) |

## La vitrina: plugins oficiales y de la comunidad (P-520)
`list_plugin_showcase` (MCP, CLI y `omnicad call list_plugin_showcase`) dice qué hay y no usa la red: los plugins
oficiales de ejemplo (la lista vive solo en `clon/omnicad/sdk_vitrina.py`; un test la compara con sus carpetas de arriba), el tema de GitHub y los pasos para publicar uno propio.
- **Encontrar los de la comunidad:** https://github.com/topics/omnicad-plugin. Quien publica un plugin le pone el tema
  `omnicad-plugin` a su repositorio y sube el `.whl` (o `.omplugin`) a una Release.
- **Conseguirlo:** `download_plugin(url=…)` o pegar el enlace en Archivo › Administrar plugins; lo instala la persona, con sus permisos.
- **Plugins oficiales con release:** cada uno trae su `url` en la vitrina cuando se publica su Release (hoy es `null`:
  los ejemplos se empaquetan desde el código con `pack_plugin`). Encaje y engranajes se suman cuando existan.
## Firmar un plugin (P-516, opcional)
Un `.whl` puede llevar al lado su firma `<paquete>.whl.sig` (Ed25519 sobre el sha256 del paquete). Sirve para que quien lo
instala sepa que es el mismo que firmó una clave y que nadie lo tocó después; **no certifica quién es el publicador**.
Sin firma se instala como siempre.
1. `create_plugin_signing_key(output=…/firma.pem)` crea la clave privada (guardala **fuera** del repositorio; no se pisa un archivo) y da la pública.
2. `sign_plugin(path=<paquete>.whl, key=…/firma.pem, publisher="Tu nombre")` escribe el `.sig`. Pasalo junto al `.whl`.
3. Quien instala ve en `list_plugins` › `signature.state`: `trusted` (su clave está en `list_plugin_signers`; se suma en la pantalla de firmantes), `untrusted` (válida, firmante desconocido), `unsigned` o `invalid`. Una firma `invalid` (el `.whl`
   cambió después de firmarse, o el `.sig` está roto) **frena la instalación**. `verify_plugin_signature` lo comprueba sin instalar.
Una persona lo ve sin herramientas: la tarjeta de cada plugin dice «Firma: …» en Archivo › Administrar plugins y la lista de firmantes
(agregar con nombre y clave pública, quitar) está en Archivo › Administrar plugins › «Firmantes…» y en Preferencias › «Firmantes de confianza».
Confiar en un firmante nuevo lo decide la persona en esa pantalla: `trust_plugin_signer` y `untrust_plugin_signer` de un agente responden `USER_ACTION_REQUIRED` y no tocan la lista.
Los plugins de fábrica se firman «OmniCAD» al armar el instalador si está `OMNICAD_CLAVE_FIRMA_FABRICA` (un `.pem` que no vive en el repo).
## Plugins de fábrica (P-570)
Hay plugins que **vienen con OmniCAD**, ya instalados y activados desde el primer arranque (la lista es `DE_FABRICA`;
`patrones_pro` es además el reemplazo de la herramienta «Patrón»). Son plugins normales: la persona los actualiza, desactiva o elimina desde
Archivo › Administrar plugins y se respeta (no se reinstalan; el id queda en `plugins_de_fabrica.json`, en la carpeta de datos).
- **Fuente:** `plugins_de_fabrica/<id>/` en el repo (carpeta de plugin como cualquier otra, con su licencia). **La rueda no
  se guarda en git.**
- **Lista central:** `DE_FABRICA` en `clon/omnicad/sdk_fabrica.py`: id, versión exacta de su rueda (la de su `pyproject.toml`) y
  **tope de permisos** que se aprueba solo. Sumar un plugin de fábrica = su carpeta + esa entrada. Si la rueda declara más
  que el tope, queda instalada pero sin activar ni aprobar (decide la persona en Archivo › Administrar plugins, que al tildarlo muestra sus permisos). Al activarlo solo se
  toca a ese id: no se aprueba a otros plugins. Una marca `plugins_de_fabrica.json` ilegible no cuenta como primer arranque.
- **Desde el código:** al primer arranque se arma la rueda desde la fuente y se instala; **en el instalador y la app
  congelada:** `instalador/armar.py` arma las ruedas en `clon/omnicad/recursos/plugins_de_fabrica/` antes de congelar y no
  empaqueta sin ellas.
- **Actualizar (P-571):** una OmniCAD nueva reemplaza al arrancar la rueda que puso la fábrica (su sha256 queda en
  `plugins_de_fabrica_puestos.json`) y conserva los permisos aprobados y si estaba activado. No toca uno que la persona
  cambió o quitó. Si la versión nueva pide más permisos, sigue la anterior, se avisa al abrir y la persona la pone con
  `Actualizar…` en Archivo › Administrar plugins (ofrece la que trae la app, sin elegir archivo). Al subir la versión de un plugin de
  fábrica alcanza con cambiar `DE_FABRICA`.
- **Ver cuáles son:** `list_plugins` marca `factory: true`. `OMNICAD_PLUGINS` (lista fijada a mano) u `OMNICAD_SIN_FABRICA` los apagan.

## La carpeta de un plugin

```text
mi_plugin/
├── pyproject.toml
└── omnicad_plugin_mis_medidas.py      (o la carpeta omnicad_plugin_mis_medidas/ con __init__.py)
```

`pyproject.toml`:

```toml
[project]
name = "omnicad-plugin-mis-medidas"
version = "1.0.0"
description = "Qué hace, en una línea."
requires-python = ">=3.12"

[project.entry-points."omnicad.plugins"]
mis_medidas = "omnicad_plugin_mis_medidas:plugin"

[build-system]
requires = ["setuptools>=61"]
build-backend = "setuptools.build_meta"
```

Reglas del paquete: un solo plugin por paquete, el módulo raíz se llama `omnicad_plugin_<ID>`, Python puro
(sin extensiones nativas ni dependencias que haya que instalar) y tiene que poder importarse desde un ZIP: para leer
un archivo propio usá `importlib.resources.files(__package__).joinpath("icono.png").read_bytes()`, nunca una ruta
física.

### Ícono propio

Cada plugin puede traer su ícono para la tarjeta de **Archivo › Administrar plugins**. Si no trae uno (o no es válido), la tarjeta
usa el ícono genérico: un ícono roto nunca impide que el plugin cargue.

- **Plugin Python (`.whl`):** poné un archivo `icono.png` o `icono.svg` dentro de la carpeta `omnicad_plugin_<ID>/` (el
  plugin tiene que ser una carpeta, no un solo `.py`). `pack_plugin` lo mete solo en el paquete; no se declara en ningún
  lado. Ejemplo: [`21_icono`](../../clon/tests/plugins_prueba/21_icono).
- **Plugin nativo (`.omplugin`):** en el manifiesto, `"icon": "recursos/icono.png"`: la ruta de un `.png` o `.svg`
  que está en `files`. La ruta se revisa al instalar y la imagen al mostrarla.
- **PNG:** cuadrado, hasta 128 × 128 px y hasta 64 KB.
- **SVG:** hasta 16 KB, con `xmlns="http://www.w3.org/2000/svg"` y solo formas (`path`, `rect`, `circle`, `ellipse`,
  `line`, `polyline`, `polygon`, `g`, `defs`, degradados, `clipPath`, `mask`, `title`, `desc`). Sin `<script>`, `<style>`,
  `<image>`, `<use>`, `<foreignObject>`, enlaces, atributos `on…` ni `style`, y sin `DOCTYPE`.
- Los agentes lo ven en `list_plugins` › `icon` (`{"format", "size"}`, o `null` si es el genérico).

## El objeto `plugin`

```python
from omnicad.sdk import Plugin

plugin = Plugin(2, sdk_minimo="1.8", descripcion="Qué hace, en una línea.")
```

- `1` es la versión de la API. Si OmniCAD cambia algo de forma incompatible, sube a 2 y los plugins viejos no cargan,
  con un error que lo dice.
- `sdk_minimo` (opcional): la versión del SDK que necesitás. Las funciones de esta guía piden `"1.1"`, y la
  selección de perfiles, curvas, planos, ejes y puntos (o de varios tipos en un campo), `"1.2"`; el extra
  `opcional`, `"1.3"`; el extra `asa`, `"1.4"`; importar geometría y pasos desde `omnicad.sdk`, `"1.8"`; la vista y las herramientas de boceto, `"1.14"`; los enganches, `"1.19"`; las herramientas de cámara, `"1.21"`; puntero y teclado, `"1.22"`; clic derecho, barras y paneles con datos, `"1.23"`; asas propias y dibujos de pantalla, `"1.24"`; Unir y Cortar con un motor externo, `"1.25"`, `sdk.Triada`, `sobre_resultado` y `enganche`, `"1.28"`; miniaturas y barras de avance en la vista, `"1.29"`; la tarjeta y las asas en el manifiesto de un plugin nativo, `"1.30"`; usar herramientas de otro plugin, `"1.34"`. Si la
  OmniCAD instalada es más vieja, el plugin no carga y `list_plugins` dice «El plugin necesita el SDK 1.1». La
  excepción es un `from omnicad.sdk import …` de algo que esa versión no tiene: Python falla antes y el motivo
  que se ve es «cannot import name…».
- `descripcion`: se ve en Archivo › Administrar plugins y en `list_plugins`.
- La variable debe llamarse como dice el punto de entrada (`:plugin`).

## Qué puede importar un plugin

Todo sale de `omnicad.sdk`. El resto de OmniCAD (`omnicad.nucleo`, `omnicad.timeline`, `omnicad.api`…) es interno y
puede cambiar sin aviso.

| Para | Nombres |
|---|---|
| Declarar | `Plugin` |
| Pasos del timeline | `Operacion`, `Compuesta` (SDK 1.11), `OperacionMotor` (SDK 1.15), `ErrorOperacion`, `aplicar_resultado` |
| Geometría | `geo.caja`, `geo.cilindro`, `geo.extruir`, `geo.cortar_varias`, `geo.unir_todos`, `geo.trasladar`, `geo.rotar(forma, punto, eje, angulo_grados)` (gira alrededor del eje que pasa por `punto`, ángulo en grados) y `geo.transformar(forma, matriz)` (matriz 4×4 rígida o con escala uniforme) (SDK 1.69; capacidad `geo_rotar_transformar`), `geo.volumen`, `geo.centro_masa`, `geo.es_valida`, `geo.longitud` (SDK 1.20), `geo.caja_envolvente` (`((x0, y0, z0), (x1, y1, z1))`, o `None` si la forma está vacía), `geo.booleano` (`unir`, `cortar`, `intersecar`; SDK 1.47), `geo.desfasar_cara` (offset de una cara plana: > 0 la agranda, < 0 la achica, los agujeros al revés), `geo.solevar` (Loft entre caras o alambres: `reglada`, `cerrada`) y `geo.texto_a_caras` (las letras de un texto como caras en el plano XY, listas para extruir) (SDK 1.50), `geo.cara_plana(contorno, plano="XY", desplazamiento=0)` (cara plana desde vértices `(x, y)` o `(x, y, curvatura)`; la curvatura de DXF `tan(ángulo/4)` curva el tramo hacia el vértice siguiente, 1 = semicírculo, positiva a la derecha del sentido; el sentido horario o antihorario da igual; error claro si el contorno se cruza), `geo.largo_ruta(aristas)` y `geo.punto_en_ruta(aristas, distancia, absoluta=False)` (punto y tangente a una distancia a lo largo de una arista, un alambre o una cadena de aristas; 0 a 1 o mm; mide por largo de curva; SDK 1.70, capacidad `geo_ruta`), `geo.dividir_cuerpo(forma, herramienta, *, extender=True)` (parte un sólido con una cara —por ejemplo la de `geo.cara_plana`, extendida si `extender`—, con otro cuerpo o con una lista de caras; devuelve la lista de piezas ordenadas por su centro; error claro si la herramienta no lo atraviesa; SDK 1.71, capacidad `geo_dividir_cuerpo`), `geo.muestrear_cara(cara, punto)` (SDK 1.88, capacidad `geo_muestrear_cara`: el punto de la cara más cercano a `punto`, con su `normal` hacia afuera del material, las derivadas `du` y `dv`, `u`, `v`, la `distancia` y `dentro`, si cae en la cara recortada; una cara libre también; error claro en un polo o sobre el eje), `geo.compuesto(formas)` (SDK 1.88, capacidad `geo_compuesto`: reúne formas sin fusionarlas, para que `geo.booleano` las use como herramienta de UNA sola operación), `geo.chaflan(forma, distancia, aristas=None)` y `geo.empalme(forma, radio, aristas=None)` (`aristas` es un selector de texto como `">Z"` o `"|Z"`, o `None` para todas) (SDK 1.53; se anuncia como capacidad `geo_cara_chaflan_empalme`). Con una distancia igual o mayor que la altura de la cara el kernel rechaza el chaflán |
| Selección y referencias | `resolver_perfiles`, `resolver_seleccion`, `dependencias_de`, `como_plano`, `como_eje`, `como_punto` |
| Campos | `celdas_validas` (SDK 1.40): comprueba y ordena lo que llega a un campo «celdas» |
| Asas | `Flecha`, `AsaRadial`, `Angulo`, `AnilloAngulo`, `CajaValor`, `Triada` (SDK 1.28), `AsaPropia` (SDK 1.24), `AsaBoceto` |
| Datos dentro del archivo | `plugin.datos`, `plugin.guardar_datos` (SDK 1.16), `plugin.datos_version`, `plugin.migrar_datos` (SDK 1.59) |
| Errores de herramientas | `error` |

Un plugin que importa módulos internos sigue cargando, pero puede romperse con una versión nueva de OmniCAD.

## Recetario: lo que ya existe y suele pasar desapercibido

Antes de pedir una función nueva al SDK, mirá si ya está. Todo se importa de `omnicad.sdk`.

### Las herramientas de la app: `sdk.llamar`

Más de 500 herramientas del MCP y la CLI se pueden llamar desde una acción, un panel o una herramienta del plugin:
`sdk.llamar(sesion, "extrude", {...})` (ver «Acciones»). Las de cada grupo se listan con `omnicad tools --group <grupo>`;
los parámetros de una, con `omnicad tools --json` o `describe_operation`.

| Grupo | Para qué |
|---|---|
| `boceto` | Dibujar, acotar y restringir (`create_sketch`, `draw_line`, `draw_rectangle`, `draw_circle`…) |
| `solido` | Crear y modificar sólidos (`extrude`, `revolve`, `sweep`, `loft`, `create_box`, `fillet`, `shell`…) |
| `documento` | Escena, selección, exportar y recalcular (`get_scene_info`, `select_bodies`, `export_mesh`, `recompute_all`) |
| `parametros` | Parámetros del diseño (`get_parameters`, `create_parameter`, `set_parameter`) |
| `inspeccion` | Medir y comprobar (`check_geometry`, `section_view`, `analyze_geometry`, `check_printability`) |
| `ensamble` | Componentes y uniones (`create_component`, `create_joint`, `get_assembly`) |
| `malla` | Mallas importadas (`get_mesh_info`, `repair_mesh`, `clean_mesh`, `remesh`) |
| `chapa`, `dibujo`, `animacion`, `material`, `render`, `vectores`, `grafo` | Chapa, planos 2D, animación, materiales, imágenes, SVG y grafos |
| `avanzado` | Recetas y pasos genéricos (`run_operation`, `describe_operation`, `get_recipe`, `apply_recipe`) |

- Dentro de una acción no se pueden usar las que cambian de documento o mueven el deshacer (`undo`, `redo`,
  `new_document`, `open_document`…).
- `sdk.llamar` no va dentro de `ejecutar` de una operación (ver «Reglas de oro»).
- Un plugin aislado no puede llamar cualquiera: cada herramienta está en una lista blanca (`clon/omnicad/api/permisos_plugin.py`) como «lee»
  (mira el documento), «cambia» (cambia el documento), «archivos» (lee o escribe archivos de la persona: pide además ese permiso) o «nunca»
  (otras pestañas, otros plugins, preferencias, asistente, `execute_code`, `run_checks`, `capture_viewport`: su imagen trae los dibujos de los demás plugins, usá `get_viewport_image`…). Una herramienta nueva sin clasificar se niega.
  Pasos que traen un archivo (`run_operation`/`edit_feature`/`apply_recipe` con una derivación, `bake_graph` con una ruta, una fuente por ruta en
  `add_text`) piden también «archivos». `get_recipe` y `apply_recipe` solo traen y aplican los datos del propio plugin (los de otro son de su permiso
  «datos»), y `clear_plugin_overlays` solo borra los dibujos del propio plugin. Las herramientas de un plugin que declaraste con `plugin.requiere`
  (`plugin_<id>__<nombre>`) se abren con «lee», o «cambia» si modifican.

### Chaflán, empalme, vaciado, solevación y barrido sin programar geometría

No hace falta `geo` para esos comandos: una `Compuesta` los usa como pasos. Los tipos que sirven son `primitiva`,
`extrusion`, `revolucion`, `solevacion`, `barrido`, `empalme`, `chaflan`, `vaciado`, `agujero`, `patron` y
`combinar` (los parámetros de cada uno, con `describe_operation`). Ejemplo que corre, el pie modular de
[`21_encaje_prueba`](../../clon/tests/plugins_prueba/21_encaje_prueba): `primitiva`, `empalme` de las aristas verticales y
`chaflan` de la base, todo en un paso.

- `{"edges": "|Z", "body": "$cuerpo"}` elige sobre el último cuerpo creado por el paso; `"$cuerpos"` son todos y
  `"$cuerpo[0]"` (SDK 1.52) el primero en orden de creación, `"$cuerpo[-2]"` el penúltimo. Los que un paso unió a otro
  ya no cuentan. Sirve en cualquier campo de cuerpo, p. ej. unir dos cuerpos propios:
  `{"tipo": "combinar", "params": {"objetivo": "$cuerpo[-2]", "herramientas": ["$cuerpo"], "operacion": "unir"}}`
  (como el ejemplo). Un índice fuera de rango falla con «este paso tiene N cuerpo(s)»; un plugin que quiera correr
  también en un SDK viejo mira antes `sdk.ofrece("cuerpo_por_orden")`.
- Un chaflán que se come toda la altura de la pared no lo calcula el kernel (medido: caja de 10×10×2 mm, chaflán de
  2 mm en la base, da «distancia muy grande»; con 1,9999 mm sí sale): hacé el cuerpo del doble de alto y cortá lo que
  sobra, como el ejemplo.

### Avisar sin fallar: `sesion.avisar`

En una `@plugin.herramienta`, `sesion.avisar("texto")` suma un aviso sin cancelar nada: la llamada termina bien y el
aviso llega en `avisos` del resultado (por MCP y CLI), una sola vez aunque lo repitas. Para fallar, `error(...)`.

### Lo que existe y está escondido (P-545)

Cosas que ya hace OmniCAD y que no se ven en las tablas de arriba. Todas comprobadas en el código.

**Cuerpos con id estable.** `estado.nuevo_cuerpo(self.id, forma, k=N)` crea el cuerpo `<id del paso>.cN` (si ese número ya
está usado, sigue con el siguiente libre). Sin `k` cuenta los cuerpos del paso en cada llamada: con muchas copias seguidas
pasá `k=i + 1`: la copia `i` se llama siempre igual (`op5.c1`, `op5.c2`…) aunque cambie la cantidad, y los pasos que la
citan por id siguen apuntando a ella. Además B-425 midió que no contar cada vez ahorra tiempo (5000 copias tardaban 2 s solo en contar).

**Cantidad con cuentas y parámetros (SDK 1.92, capacidad `entero_con_expresion`).** Un campo `entero` con
`"expresion": True` se ve igual y además acepta lo tecleado como cuenta («n», «2*3»): la tarjeta comprueba que dé un
entero entre `minimo` y `maximo`, el paso guarda el texto y la vista previa, las asas y los `calculado` reciben el
número. `ejecutar` recibe lo guardado (número o texto): evaluá el texto con `ctx.evaluar(v, "escalar")` y sumá esas
claves en `expresiones()` para que renombrar un parámetro las siga. `visible_si` recibe el texto tal cual. El plugin que
lo use declara `sdk_minimo="1.92"`.

**Copias que se ven como el original (SDK 1.91, capacidad `copias_con_origen`).** Un cuerpo nuevo no sabe de cuál sale:
decíselo con `nuevo_cuerpo(..., copia_de=original.id)` y, si la copia quedó en otro lugar, con `movimiento`, la matriz
4×4 (filas, mm) que llevó al original hasta ahí. Así el color, el material, el acabado y la calcomanía del original
llegan a la copia, como en la simetría o el patrón de OmniCAD. `movimiento` se omite si el cuerpo no se movió (un
pedazo de un corte). Sin `copia_de` el cuerpo es uno nuevo cualquiera, y `apariencia`, `material`, `componente` y
`origen` se siguen aceptando. El plugin que lo use declara `sdk_minimo="1.91"`.

```python
def ejecutar(self, estado, ctx):
    original = estado.cuerpos[self.p["cuerpo"]]
    for i in range(int(self.p["cantidad"])):
        dx = 30 * (i + 1)
        estado.nuevo_cuerpo(self.id, geo.trasladar(original.forma, (dx, 0, 0)), k=i + 1, copia_de=original.id,
                            movimiento=[[1, 0, 0, dx], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]])
```

**Repetir sobre una ruta sin programarlo.** El paso `patron` de una `Compuesta` ya sabe repartir copias en una ruta
(`"forma_patron": "ruta"`), girarlas siguiendo la ruta (`"orientacion": "direccion_ruta"`) y empezar en un punto de ella
(`"inicio"`, de 0 a 1 del largo de la ruta, donde queda el original). `n1` es la cantidad y `d1` la distancia total entre
la primera y la última copia (o la separación entre copias con `"distribucion": "espaciado"`). Si alguna copia caería
pasado el extremo de la ruta no se crea y el paso avisa:

```python
def pasos(self, v, estado):
    return [{"tipo": "primitiva", "params": {"forma": "caja", "ancho": "5 mm", "largo": "5 mm", "alto": "5 mm"}},
            {"tipo": "patron", "params": {"forma_patron": "ruta", "cuerpos": ["$cuerpo"], "ruta": v["ruta"],
                                          "n1": 4, "d1": "60 mm", "orientacion": "direccion_ruta", "inicio": "0.25"}}]
```

El mismo paso, con `"objeto": "construccion"` y `"construccion": [ids]`, repite planos, ejes y puntos de construcción; con
`"objeto": "operaciones"` y `"pasos": [ids]`, repite la herramienta de pasos anteriores (un agujero, un corte).
`describe_operation` con `type="patron"` lista todos los parámetros.

**Proyectar sobre una cara curva con OCP.** `geo.cara_plana` y «En cara» solo conocen caras planas. Para una cilíndrica,
cónica o libre, el kernel ya lo resuelve: `BRepProj_Projection` proyecta un alambre sobre la cara a lo largo de una
dirección y devuelve un alambre por cada lado que el rayo atraviesa (en un cilindro, uno del lado de la persona y otro
del opuesto: quedate con el que necesitás). Es OCP directo, así que valen las advertencias de «¿Puedo usar OCP?»:

```python
from OCP.BRepProj import BRepProj_Projection
from OCP.gp import gp_Dir

def proyectar(alambre, cara, direccion):
    """Los alambres que salen de proyectar `alambre` sobre `cara` a lo largo de `direccion` (x, y, z)."""
    proyeccion, salida = BRepProj_Projection(alambre, cara, gp_Dir(*direccion)), []
    while proyeccion.More():
        salida.append(proyeccion.Current())
        proyeccion.Next()
    return salida
```

Para una cara **cilíndrica, cónica o de extrusión** hay algo más corto y que conserva las medidas: `sdk.geo.mapa_de_cara(cara, ancla)`
(SDK 1.78, capacidad `geo_mapa_de_cara`) da un mapa entre una hoja plana (x, y en mm, con su origen en `ancla`, un punto de la
cara) y la cara: `mapa.a_cara(puntos_2d)` lleva puntos de la hoja a la cara y `mapa.a_hoja(puntos_3d)` los trae de vuelta, y un
segmento de la hoja mide en la cara lo mismo. `mapa.limite_x` es el ancho (mm, a cada lado del ancla) que cabe sin pasar de
media vuelta. En un cilindro `x` corre por la circunferencia e `y` por el eje; en un cono, `y` sigue la generatriz. En la
**extrusión de una curva** (spline, elipse…; `mapa.tipo == "extrusion"`) `x` es el largo de arco de su sección e `y` la altura;
`mapa.rango_x` da los dos extremos (abierta, termina en los bordes de la cara). Antes de OmniCAD con P-609 esas caras daban el
mapa `"forma"`, que estira.

**Esfera y forma libre** (SDK 1.83, capacidad `geo_mapa_de_cara_curva`): la misma función da un mapa que **estira**, porque esas
caras no se desarrollan en un plano. `mapa.tipo` dice cuál es (`"cilindro"`, `"cono"`, `"esfera"` o `"forma"`) y `mapa.distorsion(puntos_2d)`
cuánto estira en cada punto (1 = nada; 1,1 = una medida cambia 10 %). En la **esfera** lo que se mide desde el ancla (rectas de la hoja
que pasan por el origen) conserva su largo y lo demás se acorta más cuanto más lejos del ancla; `a_cara` da `NaN` pasado el polo
opuesto (`limite_x` = π·R). En una **forma libre** (spline, toro, revolución) la hoja es el plano tangente en el ancla y cada punto sube
por la normal del ancla hasta la cara (las medidas se acortan donde la cara se inclina); `a_cara` da `NaN` donde esa recta no toca la
cara y, si la cara se dobla sobre sí misma, queda el punto más cercano a la hoja. Sin la capacidad (un SDK viejo) esas dos caras dan un error claro.
Una cara plana da error en los dos casos: ahí la hoja es la misma cara.

Un patrón de puntos sobre un cilindro (probado en `tests/test_p76_boceto_envuelto.py`, F3 del plan de caras curvas):

```python
mapa = sdk.geo.mapa_de_cara(cara_cilindro, ancla)          # `ancla`: un punto de la cara
hoja = [(x, y) for x in (-15, -5, 5, 15) for y in (-10, 0, 10)]     # una grilla de 10 mm en la hoja
puntos = mapa.a_cara(hoja)                                  # 12 puntos sobre el cilindro, a 10 mm de separación medida sobre la cara
```

Para leer una cara libre punto por punto (un relleno que sigue la superficie, por ejemplo) está `sdk.geo.muestrear_cara(cara, punto)`
(SDK 1.88): `m = sdk.geo.muestrear_cara(cara, (20, 0, 5))` da `m["punto"]` sobre la superficie, `m["normal"]` unitaria hacia afuera del
material (también en la pared de un agujero), `m["du"]` y `m["dv"]` tangentes, `m["distancia"]` y `m["dentro"]`. Con muchas copias
sobre la misma cara, juntalas con `sdk.geo.compuesto(copias)` y cortá o uní UNA vez: `sdk.geo.booleano(base, compuesto, "cortar")`.

Un boceto sobre una cara curva y su texto (`create_sketch` con la cara en `plane`, `add_text`, `extrude`) ya es un relieve o un
grabado envuelto (cilindro, cono y extrusión de una curva). «En cara» de Patrones PRO (una cara curva en `referencia` de la tarjeta, rectangular; `en="cara"` lo fuerza por API) usa este mismo
mapa: cada copia se traslada a su lugar de la hoja y se gira para seguir la cara (con `orientacion="identica"`, solo se traslada).

Para pasar de un punto a las coordenadas (u, v) de cualquier cara está `GeomAPI_ProjectPointOnSurf(gp_Pnt(*punto),
BRep_Tool.Surface_s(cara))` (`LowerDistanceParameters()` da `u, v`; `Value(i)` el punto más cercano). Un lado de la
cara que mira hacia otra parte, o una dirección paralela a la cara, devuelve cero alambres: comprobalo antes de usar el resultado.

### Asas

La tabla de «Qué puede importar un plugin» las lista todas, con `AsaPropia`, `Triada` y `AsaBoceto`; cómo se usan,
en «Asas en la vista».

### Un deslizador con asa en la vista

Un campo `entero` (o `escalar` con su parámetro en `EXPRESIONES`) con `minimo` y `maximo` lleva un asa propia que lo
escribe al arrastrar: `("ancho", "Ancho", "entero", {"minimo": 1, "maximo": 10, "asa": sdk.AsaPropia("base", guia="recta", minimo=1, maximo=10)})`,
donde `"base"` es el campo de selección de la tarjeta (o un punto `(x, y, z)`) en el que nace el asa.
El dibujo del resultado va en `visor` con `sdk.EnVista` (ver «Asas en la vista»). Un campo `deslizador` admite la misma
asa propia (`mover` escribe el número, dentro de sus topes y con sus decimales). Un `rango` también, pero pide `donde`
(la medida) y `mover`, que devuelve `{campo: [desde, hasta]}` con desde ≤ hasta; ninguno de los dos lleva caja de valor.

### Filas que la persona suma y quita (SDK 1.74)

Un campo `repetible` es una lista de filas del mismo molde, para lo que no se sabe cuántas veces se pide (varias
direcciones, varios cortes). Cuenta como **un** campo de la tarjeta. Cada subcampo es `(clave, etiqueta, tipo, extras)` con
un `defecto` obligatorio; los tipos son `longitud`, `angulo`, `escalar`, `entero`, `casilla`, `texto` y `opciones` (los
extras que entiende cada uno son los de siempre: `minimo` y `maximo` del entero, `opciones`, `ayuda`); hasta 5 subcampos
por fila y hasta 16 filas:

```python
@plugin.operacion
class Cortes(Operacion):
    TIPO = "plugin_mis_cortes__cortes_v1"
    ETIQUETA, ICONO = "Cortes", "C"
    PARAMS = {"filas": [{"cantidad": 3, "paso": "10 mm"}]}          # sin EXPRESIONES: las de cada fila las evalúa `ejecutar`

    def ejecutar(self, estado, ctx):
        for fila in sdk.repetible_valido(self.p["filas"], EXTRAS):  # una copia comprobada; lanza ValueError con el motivo
            paso = ctx.evaluar(fila["paso"])                        # milímetros, siguiendo a los parámetros
            ...

EXTRAS = {"minimo": 1, "maximo": 6, "campos": [
    ("cantidad", "Cantidad", "entero", {"minimo": 1, "maximo": 50, "defecto": 3}),
    ("paso", "Paso", "longitud", {"defecto": "10 mm"})]}
plugin.comando(Cortes, [("filas", "Direcciones", "repetible", EXTRAS)], icono="caja", ayuda="Cortes en filas.")
```

- Por MCP y CLI se manda la lista entera, `"filas": [{"cantidad": 2, "paso": "5 mm"}, …]`; si una fila no encaja el error
  dice cuál (`La fila 2: valor inválido en «Cantidad»`).
- La `vista` y los eventos del plugin reciben las filas con las longitudes, ángulos y escalares ya en mm y grados
  (`None` donde la expresión no vale); `sdk.repetible_evaluado(filas, extras, evaluar)` hace lo mismo a mano.
- Si renombrás un parámetro, las expresiones de las filas (los subcampos `longitud`, `angulo` y `escalar`) se reescriben
  solas y el parámetro cuenta como usado por el paso (SDK 1.86); el campo no entra en `EXPRESIONES`.
- **Una arista, un eje… por fila (SDK 1.86, capacidad `repetible_con_seleccion`).** Un subcampo puede ser `arista`,
  `vertice`, `cara`, `cara_plana`, `eje`, `plano`, `punto` o `curva_boceto`, con `{"defecto": None}` (más `opcional` y `ayuda`) y
  solo en la tarjeta de una operación, no en una acción. En la tarjeta el subcampo es un botón con lo elegido («Elegir
  arista» si falta): tocarlo deja esa fila esperando en la vista, lo que se toca va a esa fila, se resalta y la selección
  pasa a lo que falte; un subcampo `opcional` tiene «–» para quitarlo. Sin elegir, la tarjeta no acepta («La fila 2: elegí una
  arista»). El paso guarda la **referencia persistente** (la que muestra `get_timeline`, la misma de los campos de
  selección de siempre; por MCP y CLI se manda así, no como selector corto) y `repetible_valido` la devuelve; resolvela en
  `ejecutar` con `sdk.resolver_seleccion(fila["arista"], estado, "arista")`. Tu clase suma las referencias a `dependencias()`:
  `super().dependencias() | sdk.dependencias_de([f["arista"] for f in self.p["filas"]])`. La `vista` y los eventos reciben la
  referencia tal cual.
- Se anuncia como capacidad `campo_repetible`.

### Una grilla de celdas

Un campo `celdas` admite hasta 16 columnas × 16 filas (`{"columnas": 16, "filas": 16}`): la tarjeta dibuja un botón por
celda. Más de 16 por lado se rechaza al declarar el plugin.

### La caja envolvente de una forma OCP

`Bnd_Box.Get()` falla en OCP 8.0.1.1 («Unable to convert function return value»): usá `caja.CornerMin().Coord()` y
`caja.CornerMax().Coord()`, que devuelven la tupla `(x, y, z)`.

### ¿Puedo usar OCP (OpenCascade) directo?

Se puede, pero **no está garantizado**: un plugin `.whl` corre en su propio proceso (API 2) con el mismo Python y
las mismas bibliotecas que OmniCAD, así que `from OCP.BRepPrimAPI import …` anda y las formas que recibe son
objetos OCP con su clase exacta (`TopoDS_Solid`, `TopoDS_Face`, `TopoDS_Edge`… según su tipo, no `TopoDS_Shape` pelado). Lo único que el SDK promete mantener es
`omnicad.sdk` (incluido `geo`); si cambia la versión del kernel, un plugin que use OCP puede romperse. Orden de
preferencia: `Compuesta`, después `geo`, y OCP solo para lo que ninguno cubre. Los métodos estáticos de OCP llevan
sufijo `_s` (`BRepGProp.VolumeProperties_s`), y en `ejecutar` devolvé formas nuevas, sin tocar las que recibís. Un
plugin nativo (motor fuera de proceso) no ve OCP de la app.

## Herramientas (MCP y CLI)

```python
@plugin.herramienta("volumen_total", "Suma el volumen de los cuerpos sólidos, en mm³.")
def volumen_total(sesion, cuerpo: str = ""):
    """cuerpo: id o nombre de un cuerpo; vacío = todos los sólidos."""
    cuerpos = [sesion.cuerpo(cuerpo)] if cuerpo else list(sesion.doc.estado_final.cuerpos.values())
    return {"volume_mm3": sum(geo.volumen(c.forma) for c in cuerpos)}
```

- El nombre final es `plugin_<ID>__<nombre>` (acá `plugin_medidas__volumen_total`), en el grupo `avanzado`.
- El primer argumento es la sesión (`sesion.doc` es el documento; `sesion.cuerpo(ref)` y `sesion.paso(ref)`
  buscan por id o nombre). Los demás llevan tipo (`str`, `int`, `float`, `bool`, `list[...]`, `dict`,
  `Literal[...]`, `X | None`) y una línea `parametro: descripción` en el docstring.
- Nombres de herramienta, parámetros y claves del resultado en inglés; textos en español.
- `modifica=True` si cambia el documento: la llamada se vuelve un paso de deshacer y se revierte si falla.
- Para fallar con un error claro: `from omnicad.sdk import error` y
  `raise error("INVALID_ARGUMENTS", "El cuerpo tiene que ser sólido.")`.
- Uso: `omnicad call plugin_medidas__volumen_total --doc pieza.omnicad` o, desde un agente, la herramienta MCP del
  mismo nombre.

### Usar herramientas de otro plugin (SDK 1.34)

Un plugin puede apoyarse en las herramientas que otro plugin ya hizo, en vez de copiar su código. Lo declara y lo usa así:

```python
from omnicad.sdk import Plugin

plugin = Plugin(2, sdk_minimo="1.34", descripcion="Cuadruplica con el plugin medidas.")
plugin.requiere("medidas", ["volumen_total"], version_minima="1.2")


@plugin.herramienta("doble_volumen", "El doble del volumen total.")
def doble_volumen(sesion):
    """Sin parámetros."""
    return {"volume_mm3": 2 * plugin.llamar(sesion, "medidas", "volumen_total")["volume_mm3"]}
```

- `plugin.requiere(id, herramientas, *, version_minima=None)`: el ID del otro plugin y los nombres cortos de las
  herramientas que usa (sin `plugin_<id>__`). Hasta 8 plugins. `version_minima` («1.2») se compara con la versión del
  `pyproject.toml` del otro, número por número (1.10 es más nueva que 1.9).
- `plugin.llamar(sesion, id, herramienta, args=None)`: como `sdk.llamar` (un solo paso de deshacer con el resto de la
  acción; si falla, no queda nada), pero solo con lo declarado. Va en herramientas, acciones y paneles, no en `ejecutar`
  de una operación ni en eventos.
- **Se comprueba al cargar.** El otro plugin tiene que estar instalado y activo, ser de la versión mínima o más nueva y
  tener esas herramientas. Si no, **tu plugin no carga** y `list_plugins` (y Archivo › Administrar plugins) dice en un renglón qué
  falta: «Necesita el plugin «medidas»: instalalo y activalo en Archivo › Administrar plugins». Los plugins que se necesitan entre
  sí en círculo no cargan.
- **Orden.** OmniCAD carga primero lo que otro necesita, aunque su ID venga después en el alfabeto. Se vuelve a
  comprobar en cada llamada: si el otro plugin se recarga con una versión vieja o falla al recargar, la llamada falla
  con ese mismo mensaje y no rompe el resto; si la persona lo desactiva, al reiniciar tu plugin no carga y dice por qué.
- **Permiso.** Activar tu plugin **no** activa al otro: lo decide la persona. `list_plugins` muestra `version` y
  `requires` (`plugin`, `tools`, `min_version`) de cada uno.
- **Límite honesto.** Un plugin Python corre con los permisos de OmniCAD: «solo lo declarado» es una regla del SDK que
  protege de errores y deja a la persona ver qué usa cada plugin, no una caja de seguridad. Los plugins nativos
  (`.omplugin`) no reciben llamadas ni las hacen: su motor sigue aislado y se corre con sus tareas (`start_plugin_task`,
  que exige que la persona los haya autorizado).

### El diseño viaja con sus plugins (SDK 1.35)

Al guardar, el `.omnicad` anota en su receta (`plugins`) el ID y la **versión** de cada plugin que usan sus pasos
(la del `pyproject.toml`, o la del manifiesto en un `.omplugin`). No lleva rutas, claves ni código: solo qué plugin y
qué versión. Por eso conviene **subir la versión de tu plugin en cada cambio que altere lo que hacen sus pasos**.

- Al abrir un diseño cuyo plugin no está activo, una tarjeta («Este diseño necesita «torre» 1.2.0. No está instalado.»)
  ofrece **Instalar…** (la persona elige el `.whl` en su computadora, y OmniCAD lo revisa sin importarlo, rechaza uno de
  otro plugin, avisa si la versión es distinta y pide confirmar) o **Activar…** (si ya está instalado, abre Plugins con
  él tildado). **Nunca descarga, instala ni activa solo**: instalar y activar siguen siendo dos decisiones de la
  persona (modelo de confianza de más arriba). Un `.omplugin` se instala en Archivo › Administrar plugins.
- Al activarlo, los pasos congelados vuelven a ser los del plugin y se recalculan, sin volver a abrir el archivo.
- Para agentes: `design_plugins` lista los plugins del diseño abierto con su versión guardada y su estado (`active`,
  `error`, `off` instalado sin activar, `missing`), y `missing` los que dejaron pasos congelados. Solo informa.
- Un archivo de otra persona puede traer cualquier cosa en `plugins`: lo que no es un ID válido o una versión de texto
  corto se ignora.

## Operaciones del timeline

Una operación es un paso del timeline: se guarda en la receta, se recalcula cuando cambian los pasos anteriores o los
parámetros, y entra en deshacer.

```python
from omnicad.sdk import ErrorOperacion, Operacion, geo

@plugin.operacion
class Caja(Operacion):
    """Caja cúbica. En Fusion: Crear › Caja."""
    TIPO = "plugin_mis_medidas__caja_v1"
    ETIQUETA, ICONO = "Caja", "C"
    PARAMS = {"lado": "10 mm"}
    EXPRESIONES = ("lado",)

    def ejecutar(self, estado, ctx):
        lado = ctx.evaluar(self.p["lado"])
        if lado <= 0:
            raise ErrorOperacion("El lado tiene que ser mayor que cero.")
        estado.nuevo_cuerpo(self.id, geo.caja(lado, lado, lado))
```

| Atributo | Qué es |
|---|---|
| `TIPO` | `plugin_<ID>__<nombre>`. Es la clave en la receta: **no la cambies nunca**. Si cambia el significado, dejá la clase vieja y agregá `caja_v2` |
| `ETIQUETA`, `ICONO` | Nombre del paso en el timeline y su letra |
| `PARAMS` | Valores por defecto, que se puedan guardar en JSON |
| `EXPRESIONES` | Claves de `PARAMS` que son expresiones (`"ancho / 2"`, `"10 mm"`, `"45 deg"`) |

Dentro de `ejecutar(self, estado, ctx)`:

- `ctx.evaluar(expr)` da milímetros (o grados con `ctx.evaluar(expr, "angulo")`).
  Así la operación sigue a los parámetros del usuario.
- `estado.cuerpos` es `{id: Cuerpo}` (`.forma` es la forma de OpenCascade, `.nombre`, `.tipo`). Si `.tipo` es `"malla"`, `.forma` trae `.vertices` (N×3, mm), `.caras` (M×3) y `.grupos`,
  no una forma de OpenCascade; leelos dentro de la misma llamada, no los guardes para después. Más de unos 2 millones de
  triángulos no entran en un mensaje (64 MB) y la lectura falla.
- `estado.nuevo_cuerpo(self.id, forma)` crea un cuerpo. Para unir o cortar contra uno existente:
  `aplicar_resultado(estado, ctx, self.id, forma, "unir" | "cortar" | "intersecar" | "nuevo", objetivo=id_cuerpo)`.
- La geometría sale de `geo` (`from omnicad.sdk import geo`; ver «Qué puede importar un plugin»).
- Para fallar: `raise ErrorOperacion("mensaje claro en español")`. El paso queda en rojo con ese texto. Con `campo="clave"` (`ErrorOperacion("...", campo="largo")`) la tarjeta pinta además ese campo.

**Reglas de oro** (si no, el modelo cambia solo al abrirlo otro día):

1. Determinista: el mismo `self.p` y el mismo estado dan la misma forma. No leas preferencias, la hora ni archivos
   dentro de `ejecutar`.
2. No cambies `self.p` ni las formas que recibís: creá formas nuevas.
3. Si usás algo de otro paso (una cara, un cuerpo, un boceto), declaralo en `dependencias()` (ver la sección
   de selección).
4. No uses `sdk.llamar` dentro de `ejecutar`: recibe `estado` y `ctx`, no una sesión, y un recálculo no puede crear ni
   cambiar pasos. `sdk.llamar` es para acciones, paneles y herramientas; para encadenar operaciones en un paso usá
   `Compuesta`. (Es una regla de doc: el código no la vigila.)
5. Las operaciones pesadas pueden dar una previa aproximada: `PREVIA_APROXIMADA = True` y, en `ejecutar`,
   `getattr(ctx, "previa_aproximada", False)`. Al aceptar siempre se calcula la forma exacta. En un plugin `.whl`
   (API 2) `ctx` lee `previa_aproximada` desde el SDK 1.45; en uno más viejo esa lectura fallaba con `RuntimeError`
   (no `AttributeError`, así que el `getattr` con valor por defecto no la atrapaba): declará `sdk_minimo="1.45"`.
   Ejemplo: `clon/tests/plugins_prueba/previa_aproximada`.

Desde un agente: `run_operation` (`type`, `params`) agrega el paso, `edit_feature` lo cambia y `describe_operation`
muestra sus parámetros.

**Si el plugin no está activo**, el archivo abre igual y se ve como se guardó: cada paso del plugin queda
**congelado** (avisa, no se edita ni se pega; `get_timeline` lo marca con `frozen`) y sus parámetros se conservan al
guardar. Los demás pasos se editan como siempre, pero el congelado repite lo que calculó la última vez, aunque cambie
algo anterior. Al activar el plugin y reabrir, se recalcula. La foto guarda lo que el paso creó, cambió o quitó:
cuerpos, bocetos, planos, ejes, puntos, componentes, uniones y lienzos. Un archivo guardado con una versión anterior de
OmniCAD, o un paso que deja datos propios que no son JSON, planos, mallas, formas ni arrays de numpy, queda en rojo
«sin geometría guardada» hasta activar el plugin.

## Macros: un botón propio sin escribir código (SDK 1.36)

Para quien no programa: **UTILIDADES › COMPLEMENTOS › Grabar macro**, hacé tus pasos, tocá **Parar macro** y poné un
nombre. Queda un botón nuevo en COMPLEMENTOS (y la herramienta `plugin_macros__<nombre>` para agentes). Al tocarlo se
abre una tarjeta con las medidas de lo que grabaste (hasta 15); cambiás las que quieras y **Aceptar** repite los
pasos en un solo paso de deshacer.

- Una macro es **solo datos**: una copia de los pasos del timeline (`macros.json` en la carpeta de datos de OmniCAD).
  No ejecuta código ni hace falta activarla en Plugins; los pasos de un plugin necesitan ese plugin cargado.
- Al correrla, los pasos tienen ids nuevos y las referencias entre ellos se reapuntan. Lo que un paso tomó de **afuera**
  de la grabación (un cuerpo o una cara que ya existía) se vuelve a usar tal cual: si ya no está, falla con el motivo y no
  queda nada a medias. Por eso conviene grabar de punta a punta (boceto → sólido → empalme).
- Las medidas editables salen de las medidas de cada paso (`10 mm`, `45 deg`, un parámetro; en una caja o un cilindro,
  su ancho, largo, alto y radio; en un patrón, su cantidad y su distancia o ángulo; en una multitransformación, las de cada
  transformación; en un eje escalonado, el diámetro y el largo de cada tramo). El tipo del campo es longitud, ángulo o número según lo que se grabó. Una macro
  grabada antes de esta versión sin campos se vuelve a grabar.

Para agentes y la terminal (`omnicad call …`):

| Herramienta | Qué hace |
|---|---|
| `record_macro` | `action=start` / `stop` (con `name`, `title`, `icon`) / `cancel`; `from_steps` arma la macro de pasos que ya existen (`steps=[ids]`), útil en la CLI donde cada llamada es aparte |
| `manage_macros` | `list`, `get` (sus campos), `edit` (título, ícono, valores de fábrica), `delete` |
| `run_macro` | Corre una macro con `values={clave: valor}`; igual que su botón y que `plugin_macros__<nombre>` |

```bash
omnicad call record_macro action=from_steps name=caja title="Caja chica" steps='["op1","op2"]' --doc pieza.omnicad
omnicad call run_macro name=caja values='{"p2_distancia": "8 mm"}' --doc nueva.omnicad
```

Si lo que querés es una herramienta con tarjeta propia, selección en la vista o geometría nueva, eso es un plugin:
seguí con «Empezar en 5 minutos» (y `Compuesta` para juntar comandos en un solo paso editable).

## Herramientas compuestas (SDK 1.11)

Juntan comandos que ya existen en **un solo paso editable**, sin programar geometría (en Fusion: Custom Features).
En vez de `ejecutar`, escribí `pasos`; la tarjeta se declara como en cualquier operación. Pide `sdk_minimo="1.11"`.
Ejemplo completo: [`08_compuesta`](../../clon/tests/plugins_prueba/08_compuesta).

```python
from omnicad.sdk import Compuesta

@plugin.operacion
class Taco(Compuesta):
    TIPO = "plugin_mis_medidas__taco_v1"
    ETIQUETA, ICONO = "Taco", "T"
    PARAMS = {"perfil": None, "alto": "10 mm", "radio": "2 mm"}
    EXPRESIONES = ("alto", "radio")

    def pasos(self, v, estado):
        return [{"tipo": "extrusion", "params": {"perfiles": [v["perfil"]], "distancia": v["alto"]}},
                {"tipo": "empalme", "params": {"aristas": {"edges": "|Z"}, "radio": v["radio"]}}]
```

- Cada paso es `{"tipo": ..., "params": {...}}`, con los tipos y parámetros de `describe_operation`.
- `v` es una copia de `PARAMS` con lo que puso el usuario. Pasá las expresiones tal cual (`v["alto"]`): así el paso
  sigue a los parámetros. `estado` es el modelo antes del paso, solo para mirarlo.
- Para elegir algo que nace dentro del paso: `{"edges": "|Z"}` o `{"faces": ">Z"}` (los selectores de `find_edges` y
  `find_faces`, sobre los cuerpos que creó esta herramienta; `"body": id` elige otro), `"$cuerpo"` (el último creado),
  `"$cuerpo[N]"` (el N-ésimo en orden, `[0]` el primero, `[-2]` el penúltimo; SDK 1.52) y `"$cuerpos"` (todos).
  Se resuelven en cada recálculo.
- Si un paso falla, falla la herramienta entera y el error dice cuál: «Paso 2 (Empalme): …», y la tarjeta
  pinta en rojo el campo que ese paso usa (si es uno solo).
- No entran bocetos (se eligen en la tarjeta), otra herramienta compuesta ni los pasos que leen otro archivo.
  Planos, ejes, puntos y demás cosas que no son cuerpos: uno de cada clase como máximo.

## Tarjetas: el diálogo de la operación

```python
plugin.comando(Placa, [
    ("ancho", "Ancho", "longitud"),
    ("agujeros", "Cantidad de agujeros", "entero", {"minimo": 1, "maximo": 50}),
    ("forma", "Forma", "opciones", {"opciones": {"redondo": "Redondo", "cuadrado": "Cuadrado"}}),
    ("margen", "Margen", "longitud", {"ayuda": "Del borde al primer agujero."}),
], icono="caja", ayuda="Crea una placa con una fila de agujeros.")
```

### Dónde aparece (SDK 1.6)

```python
plugin.comando(Placa, campos, icono="caja", ayuda="…",
               pestana="SÓLIDO", grupo="CREAR", contexto=("perfil",))
```

- `pestana` + `grupo` (juntos): suman el comando al menú de ese grupo, con los nombres que lista `get_ribbon`
  (no valen BOCETO ni FAVORITAS). Siempre queda además en UTILIDADES › COMPLEMENTOS.
- `contexto`: al elegir qué se sugiere (`cara_plana`, `cara`, `arista`, `perfil`, `cuerpo`). Sin declararlo sale del
  primer campo de selección obligatorio; `()` no lo sugiere nunca. La tira muestra hasta 2 herramientas agregadas.
- La persona manda: en Preferencias › Cinta (o con `list_tool_catalog`, `set_tool_visibility`,
  `set_tool_suggestions` y `reset_ribbon`) puede ocultarlo, poner su botón en otra sección, cambiar dónde se sugiere y
  volver a fábrica. Ocultar no lo desinstala: siguen su atajo, la API y editar sus pasos. El ID es el `TIPO`.
- Lo sugerido sale en la tira de abajo y en el **clic derecho** de lo elegido. Las acciones y los paneles también
  pueden (SDK 1.23): «Clic derecho, barras y paneles con datos».

Cada campo es `(clave de PARAMS, etiqueta, tipo)` o `(clave, etiqueta, tipo, extras)`. El valor por defecto en
`PARAMS` tiene que coincidir con el tipo:

| Tipo | Control | Valor por defecto en `PARAMS` | ¿En `EXPRESIONES`? |
|---|---|---|---|
| `longitud`, `angulo`, `escalar` | Campo con unidades | `"10 mm"`, `"30 deg"`, `"2"` | Sí |
| `entero` | Número entero | `3` (extras `minimo` y `maximo`; por defecto 0 y 100000; con `expresion`, ver abajo) | No |
| `opciones` | Lista desplegable; con el extra `iconos` (SDK 1.41), un mosaico de miniaturas; `por_fila` (SDK 1.80, entero de 2 a 12, por defecto 6) son los íconos por fila: en una tarjeta de 320 px entran 3 con la etiqueta a la izquierda o 5 con `etiqueta_arriba` | Una de las claves de `opciones` (extra obligatorio: `{clave: texto}`) | No |
| `casilla` | Casilla | `True` o `False` | No |
| `texto` | Texto | `""` o un texto | No |
| `cuerpo` | Elegir un cuerpo en la vista | `""` (se guarda el id) | No |
| `cuerpos` | Elegir uno o más cuerpos | `[]` (lista de ids) | No |
| `cara`, `arista`, `vertice` | Elegir una en la vista | `None` (se guarda la referencia) | No |
| `caras`, `aristas`, `vertices` | Elegir una o más | `[]` (lista de referencias) | No |
| `cara_plana`, `perfil`, `curva_boceto`, `plano`, `eje`, `punto` (SDK 1.2) | Elegir una | `None` | No |
| `caras_planas`, `perfiles`, `curvas_boceto`, `planos`, `ejes`, `puntos` (SDK 1.2) | Elegir una o más | `[]` | No |
| `componente`, `boceto` y `componentes`, `bocetos` (SDK 1.73) | Elegir uno o más componentes (en el navegador) o bocetos enteros (en el navegador o tocando su paso en el timeline) | `None` o `[]`; `{"tipo": "componente", "componente": <id>}` y `{"tipo": "boceto", "boceto": <id>}` | No |
| Una tupla: `("perfil", "cara_plana")` (SDK 1.2) | Cualquiera de esos tipos | `None`, o `[]` si van en plural | No |
| `color` (SDK 1.12) | Muestra de color | `"#rrggbb"` | No |
| `deslizador` (SDK 1.12) | Número con deslizador | Un número entre `minimo` y `maximo` (obligatorios) | No |
| `archivo` (SDK 1.12) | Botón que abre el diálogo del sistema | `""` | No |
| `calculado` (SDK 1.12) | Un texto que se rehace solo | No va en `PARAMS` | No |
| `rango` (SDK 1.20) | Dos topes, «de … a …» | `[desde, hasta]` entre `minimo` y `maximo` (obligatorios) | No |
| `repetible` (SDK 1.74; subcampos de selección desde 1.86) | Filas que la persona suma («＋ Agregar») y quita («✕»), cada una con sus subcampos | Una lista de filas `[{subcampo: valor}, …]`, de `minimo` a `maximo` (hasta 16); extras obligatorios `campos` y, si querés, `minimo` (0 por defecto) y `maximo` (8 por defecto) | No |
| `celdas` (SDK 1.40) | Una rejilla de celdas que se prenden y apagan con un clic | `[[columna, fila], …]` ordenado y desde 0, dentro de `columnas` y `filas` (extras obligatorios, de 1 a 16) | No |

- `plano` también acepta una cara plana; `eje`, una arista o línea rectas y la cara de un cilindro o cono; `punto`,
  un vértice o un punto de boceto (lo mismo que deja elegir la vista). Desde SDK 1.66, `operacion`/`operaciones`:
  la referencia es `{"tipo": "operacion", "id": <id del paso>, "nombre": <nombre>}` y se elige **tocando el paso
  en el timeline** con el campo activo; al resolverla, la entidad trae el compuesto de los cuerpos que ese paso
  dejó en el estado (`ent.tipo == "operacion"`, con `ent.op_id`, `ent.nombre_op` y `ent.tipo_cuerpo_op`).
- Desde SDK 1.90 (capacidad `herramientas_de_paso`): `estado.herramientas.get(ent.cuerpo, ())` son las herramientas
  del paso elegido, `(forma, "unir" | "cortar" | "intersecar" | "nuevo", objetivo, tipo)`, para repetirlas; y
  `geo.se_tocan(a, b)` dice si dos formas se tocan.
  Un empalme o un chaflán no deja herramientas: `estado.retoques.get(ent.cuerpo, ())` son los pares
  `(forma de antes, forma de después)` de cada cuerpo que retocó.
- Desde SDK 1.90 (capacidad `params_al_abrir`): cuando un parámetro nuevo cambia lo que calcula una operación, ponelo en
  `PARAMS` con el valor de hoy y en `PARAMS_AL_ABRIR = {clave: valor de antes}`: los pasos ya guardados, que no traen la
  clave, lo reciben al abrir y dan el mismo resultado que antes.
- Desde SDK 1.73, `componente`/`componentes` y `boceto`/`bocetos` (capacidad `componentes_y_bocetos_en_seleccion`): al resolverlos
  con `resolver_seleccion`, un componente trae en `.forma` todos sus cuerpos y los de sus hijos (un compuesto) y un boceto entero
  trae `.plano` y `.boceto` (el boceto resuelto, con sus `perfiles`). Por MCP y CLI se manda la referencia completa; con un id de `find_*` no, porque no tiene.
- En una tupla van todos en singular o todos en plural.

- Extra `ayuda`: el texto del tooltip del campo, para todos los tipos.
- Extra `opcional` (SDK 1.3), solo en campos de selección y de archivo: `True` deja aceptar sin elegir y queda el valor vacío de
  `PARAMS`; en `ejecutar`, no le pidas `resolver_seleccion` si está vacío. Sin la marca, el campo es obligatorio.
- Hasta 15 campos. Los primeros **5** se ven y el resto va a «Más opciones» (protocolo de interfaz de OmniCAD):
  poné primero las selecciones y lo imprescindible.
- Los parámetros sin campo conservan su valor al editar el paso.
- Extra `asa` (SDK 1.4): el campo también se mueve desde la vista (ver «Asas en la vista»).
- SDK 1.80 · `por_fila` en un campo `opciones` con `iconos` (capacidad `mosaico_por_fila`): cuántos íconos van en cada fila del
  mosaico, entero de 2 a 12 (por defecto 6; si no, error claro). Los íconos miden 49 px: en la tarjeta de 320 px entran 3 por fila con la
  etiqueta a la izquierda y 5 con `etiqueta_arriba=True`; con más, la última columna queda cortada. No cambia lo que ven MCP y CLI (el valor
  sigue siendo la clave).
- SDK 1.84 · `inicial_de` en un campo `longitud`, `angulo`, `escalar`, `entero`, `casilla`, `texto` u `opciones` (capacidad
  `valor_inicial_de_preferencia`): la clave de una preferencia del plugin (`plugin.preferencia(...)`). Al **crear** con la
  tarjeta, el campo arranca con lo que la persona guardó en esa preferencia (la calibrada de su impresora, por ejemplo) en
  lugar del valor de `PARAMS`; al **editar** un paso manda lo que ese paso guardó. Si el valor guardado ya no sirve (una
  opción que no está, un entero fuera de `minimo`-`maximo`) o el plugin no está activo, queda el de `PARAMS`. Al cargar se
  comprueba que la preferencia exista, que su valor sea del tipo del campo (número en una medida, `int` en un entero, `bool`
  en una casilla, `str` en un texto u opciones) y que no sea de tipo «secreto» ni «carpeta». En un campo `opciones`, el valor por
  defecto de la preferencia (y todas las `opciones` de una preferencia «lista») tienen que ser opciones del campo; en un `entero`, el valor
  por defecto cae entre `minimo` y `maximo`. Si no, el plugin no carga y el error lo dice. Vale igual en `plugin.accion`.
  `describe_plugin_card` muestra `initial_from` en cada campo. Solo cambia con qué valor arranca la tarjeta: MCP y CLI siguen mandando los parámetros que reciben. Un
  campo de `PARAMS` no se llama `nombre` (choca con el de la operación).
- `icono`: el nombre de un ícono de OmniCAD (si no existe se usa `caja`) o los bytes de un PNG cuadrado de hasta
  128 × 128 px y 64 KiB.
- La tarjeta usa la vista previa, Aceptar/Cancelar, deshacer y la edición con doble clic del timeline de OmniCAD.
  La clave del comando es el `TIPO`: se le puede poner atajo y sumarlo a la cinta personal.

### Campos de archivo, color, deslizador y calculado (SDK 1.12)

Piden `sdk_minimo="1.12"`. Sirven igual en las tarjetas de operaciones y en las acciones.

```python
("pintar", "Pintar piezas", "casilla"),
("color", "Color", "color", {"visible_si": {"pintar": True}}),
("decimales", "Decimales", "deslizador", {"minimo": 0, "maximo": 4}),
("archivo", "Archivo", "archivo", {"modo": "guardar", "filtro": "Tabla (*.csv)"}),
("resumen", "Resumen", "calculado", {"calcular": resumen}),     # def resumen(valores, estado): -> str
```

- **`visible_si`** (en cualquier tipo): `{campo anterior: valor o varios valores}`. El campo que manda tiene que ser
  `casilla`, `opciones` o `entero` y estar antes. Si hay varias condiciones, se cumplen todas; si el que manda está
  oculto, este también. Oculto, el campo vale lo de `PARAMS` (o `valores`), y un agente que le pase otra cosa recibe
  un error. Desde SDK 1.61 también puede ser una **función** `visible_si(valores) -> bool` (con los valores de la
  tarjeta tal como llegan: las selecciones vienen como hits `{"ref": …}` y las refs guardadas como dicts), para
  condiciones que la igualdad no expresa —por ejemplo, «mostrar solo si la Referencia elegida es una cara plana»:
  `{"visible_si": lambda v: …}`. Con la función no hace falta que el campo mirado sea anterior.
- **`grupo`** (SDK 1.62): un subtítulo sobre los campos seguidos que lo comparten (p. ej. «Dirección 2» sobre
  cantidad y separación de la segunda dirección). El subtítulo se ve si algún campo del grupo se ve. Desde SDK 1.63
  también puede ser una función `grupo(valores) -> str` (el subtítulo cambia con el modo: «Dirección 1» o
  «Repetición»), y **`grupo_hint`** pone un texto chico a su derecha (`grupo_hint(valores) -> str`, p. ej.
  «Sin repetición» cuando la cantidad del grupo es 1).
- **`etiqueta_si`** (SDK 1.62): una función `etiqueta_si(valores) -> str` para que la etiqueta cambie según el
  modo (por ejemplo «Separación» en rectangular y «Medida» en el resto).
- **`etiqueta_arriba`** (SDK 1.63): la etiqueta va sobre el control en vez de a la izquierda. **`al_lado`**
  (SDK 1.63): el campo comparte la fila con el siguiente, cada uno con su etiqueta arriba (cantidad y
  separación lado a lado); si alguno de los dos está oculto al abrir la tarjeta, cada uno va en su fila.
- **`oculto`** (SDK 1.46, en un campo de `@plugin.comando` que no sea de selección, `archivo` ni `calculado`):
  `{"oculto": True}`. El campo no se dibuja nunca en la tarjeta, pero es un parámetro más: se guarda en la receta, lo ven
  `ejecutar` y `pasos`, y se escribe desde un asa propia (`mover`), un `BotonVista.poner`, `tarjeta.escribir` y MCP o CLI.
  Sirve para el estado propio del plugin (celdas, una nota, un contador) sin inventarle un valor de mentira (como
  `65535`) a un campo a la vista. No cuenta para los 5 campos visibles; no lleva `visible_si` ni `habilitado_si`.
  Ejemplo: [`campo_oculto`](../../clon/tests/plugins_prueba/campo_oculto).
- **`deslizador`:** sin `decimales` entrega un entero; con `"decimales": 1`, `2` o `3`, un número con decimales.
- **`archivo`:** entrega la ruta completa. `"modo": "abrir"` (por defecto) exige que el archivo exista;
  `"guardar"` exige que exista la carpeta y vale solo en acciones. `filtro` es el del diálogo del sistema.
  - Un agente pasa la ruta completa en `values` o en los parámetros.
  - En una operación la ruta queda guardada en el diseño y se vuelve a leer al recalcular. **OmniCAD solo deja leer
    las rutas que alguien eligió en esa PC:** con el botón de la tarjeta, en `run_operation` / `edit_feature` o en
    los `values` de una acción. Con otra (un diseño ajeno, una receta aplicada) el paso queda en error, tu
    `ejecutar` no corre y `calcular` la ve vacía; se destraba eligiendo el archivo de nuevo. Si una herramienta
    tuya crea el paso con una ruta que le pasaron, crealo con `sdk.llamar(sesion, "run_operation", ...)`.
  - ⚠ El aviso cubre los campos `archivo` de una tarjeta: no guardes rutas en campos `texto`. Igual comprobá tipo
    y tamaño de lo que leés y no escribas ahí.
- **`calculado`:** `calcular(valores, estado)` devuelve un texto corto. Corre en la ventana con cada cambio, así que
  tiene que ser rápido y no cambiar nada. Ve las medidas ya en mm y grados (`None` si no se entienden). Es la única
  parte de una tarjeta que lleva código: no es un parámetro ni se guarda.
- `color` y `archivo` no se guardan en los preajustes de la tarjeta.

### Selectores y tarjetas avanzadas (SDK 1.20)

Piden `sdk_minimo="1.20"`. El ejemplo es [`17_selectores`](../../clon/tests/plugins_prueba/17_selectores).

```python
("aristas", "Aristas", "aristas", {"ampliar": "cadena", "lista": True}),
("circulos", "Del mismo radio", "aristas", {"ampliar": "radio", "opcional": True}),
("filtrar", "Filtrar por largo", "casilla"),
("largo", "Largo en mm", "rango", {"minimo": 0, "maximo": 500,        # PARAMS: [0, 100]
                                   "habilitado_si": {"filtrar": True},
                                   "motivo": "marcá «Filtrar por largo»"}),
```

- **`ampliar`** (solo selecciones de varios): un clic toma el grupo entero y otro clic en uno del grupo lo saca.
  `"cadena"` (aristas, caras o curvas de boceto) sigue la tangencia; `"tipo"`, `"radio"` y `"tamaño"` (aristas o caras)
  toman, en el mismo cuerpo, todo lo del mismo tipo (recta, círculo, cilindro…), el mismo radio o el mismo largo o área.
  Lo elegido se guarda cosa por cosa: si después el modelo suma una arista al grupo, hay que volver a elegir.
- **`lista`** (solo selecciones de varios): muestra lo elegido en una tabla y cada fila se puede sacar.
- Un campo que admite cuerpos y caras (`("cuerpos", "caras", …)`): un clic sobre la pieza toma el cuerpo; para una
  sola cara se mantiene apretado y se la elige de la lista.
- **`rango`:** entrega `[desde, hasta]`. Sin `decimales` son enteros; con `"decimales": 1`, `2` o `3`, con decimales.
- **`celdas`** (SDK 1.40): una rejilla de `columnas` × `filas` (extras obligatorios, de 1 a 16 cada uno) donde un clic prende
  o apaga cada celda, con «Todas» y «Ninguna». Entrega `[[columna, fila], …]` contando desde 0, ordenado y sin repetir
  (la fila 0 es la de abajo, como el eje Y). El valor de `PARAMS` tiene que venir ya ordenado y dentro de la rejilla.
  Por MCP y CLI una acción acepta cualquier orden y repetidas y las ordena; fuera de la rejilla da un error. Una operación
  recibe lo que pase quien la llame: en `ejecutar` o `pasos`, pasalo por `sdk.celdas_validas(valor, columnas, filas)`
  (lanza `ValueError` con el motivo). Ejemplo: [`22_celdas`](../../clon/tests/plugins_prueba/22_celdas).
  ```python
  ("celdas", "Celdas", "celdas", {"columnas": 6, "filas": 4})      # PARAMS: [[0, 0], [1, 0]]
  ```
- **`habilitado_si` + `motivo`** (en cualquier tipo): a diferencia de `visible_si`, el campo se ve en gris con el
  aviso «No disponible: motivo» (1 línea, hasta 80 caracteres). En gris vale lo de `PARAMS`; una acción rechaza otro
  valor. ⚠ En una operación, `ejecutar` mira la casilla que manda: no des por hecho que el campo llega en su defecto.
- En las tarjetas de plugin, arrastrar una ventana en la vista toma aristas, vértices o caras planas cuando el campo
  es de varios.
- Desde MCP/CLI: `{"edges": "nearest:[0, 15, 10]", "expand": "chain"}` (también `"faces"`, o `{"sketch", "curve",
  "expand"}`); `expand` es `chain`, `type`, `radius` o `size`.

## Asas en la vista

SDK 1.4. El extra `asa` liga un campo con una flecha o un anillo de la vista: al arrastrar cambian el campo y la vista
previa, al teclear se mueve el asa y Esc no deja nada. El plugin solo la declara; la dibuja y la maneja OmniCAD.

```python
("distancia", "Distancia", "longitud", {"asa": sdk.Flecha("perfiles")}),
("radio", "Radio", "longitud", {"asa": sdk.AsaRadial("centro", eje=(0, 0, 1))}),
("giro", "Giro", "angulo", {"asa": sdk.AnilloAngulo("perfiles")}),
```

| Asa | Campo | Qué se ve | Opciones (además de `ancla`) |
|---|---|---|---|
| `sdk.Flecha` | `longitud` | Flecha recta | `direccion="normal"`, `factor=1`, `minimo`, `maximo` |
| `sdk.AsaRadial` | `longitud` | Asa que se aleja del eje | `eje="normal"`, `factor=1`, `minimo=0`, `maximo` |
| `sdk.Angulo` | `angulo` | Arco con una bolita | `eje="normal"`, `inicio`, `minimo=-360`, `maximo=360` |
| `sdk.AnilloAngulo` | `angulo` | Punto con un tramo de arco; el anillo entero y la caja salen al pasar el mouse | Como `Angulo` |
| `sdk.CajaValor` | `longitud`, `angulo` o `escalar` | Solo la caja del valor | — |

- `ancla`: la clave de un campo de selección de la tarjeta (el asa sale del centro de lo elegido) o un punto fijo
  `(x, y, z)`. Hasta que no hay algo elegido, no se ve.
- `direccion` y `eje`: `"normal"` (la de la cara o el perfil), `"eje"` (lo elegido es un eje o una línea) o un vector. Si lo elegido no
  tiene esa dirección (la normal de un eje, el eje de un perfil), el asa no aparece.
- `factor`: cuántos milímetros se aleja el asa por cada milímetro del campo (p. ej. `0.5` si el campo es un diámetro).
- Una declaración mal armada no carga y `list_plugins` dice por qué. `describe_operation` informa en `handles` qué
  campo mueve cada asa.
- `sdk.Flecha(…, sobre_resultado=True)` (SDK 1.28): la punta queda sobre la cara nueva del resultado de la vista previa
  que mira hacia la flecha, aunque el resultado no crezca igual que el campo. Sirve con una cara plana.
- `sdk.Triada("zonas", y="dy", z="dz")` (SDK 1.28), en el campo `longitud` de X: la tríada de Mover/copiar, que escribe
  los tres campos y se dibuja en el ancla corrida por ellos. `giros=("rx", "ry", "rz")` le suma los anillos.

### Asas propias (SDK 1.24)

`sdk.AsaPropia` es un asa que arma el plugin: sus dibujos, por dónde se arrastra y qué campos escribe. Un campo puede
llevar varias, una de cada tipo: `{"asa": (sdk.Flecha("perfil"), sdk.AsaPropia("perfil", …))}`. Ejemplo completo:
[`16_manipuladores`](../../clon/tests/plugins_prueba/16_manipuladores).
Con dos asas en un campo, la caja del valor va con la del programa.

```python
def esquina(valores):                    # dónde está: (x, y) mm desde el ancla
    return (valores["alto"] * math.tan(math.radians(valores["conicidad"])), valores["alto"])

def mover(xy, valores):                  # qué escribe el arrastre: un solo gesto, dos campos
    alto = max(xy[1], 1.0)
    return {"alto": alto, "conicidad": math.degrees(math.atan2(xy[0], alto))}

sdk.AsaPropia("perfil", guia="plano", direccion=(0, -1, 0), donde=esquina, mover=mover)
```

Desde SDK 1.67, `direccion_de="otra_seleccion"` separa el ancla de la dirección: el asa sale del campo `ancla`
(siempre visible si ese campo tiene algo) y draguea hacia la dirección que marca otro campo de selección;
si ese campo está vacío, manda el vector de `direccion` (p. ej. `(1, 0, 0)`).

Desde SDK 1.75, `direccion` también puede ser una función `direccion(valores) -> (x, y, z)` (capacidad
`asa_direccion_calculada`): el asa sigue una dirección que el plugin calcula con lo que hay en la tarjeta, por ejemplo la
perpendicular a la de otra fila. `valores` es lo mismo que recibe `donde` (las expresiones ya en mm y grados); la dirección
se normaliza y se vuelve a pedir cada vez que cambia la tarjeta. Si la función falla o no devuelve un vector no nulo de tres
números, el asa no se dibuja (no hay error en pantalla). No se combina con `direccion_de`.

Desde SDK 1.87, `ancla` también puede ser una función `ancla(valores) -> (x, y, z)` (capacidad `asa_ancla_calculada`): el asa
sale de un punto que el plugin calcula con la tarjeta (el hueco entre dos copias, el borde de una cara…) y lo sigue cada vez
que cambia. Vale para todas las asas (`Flecha`, `AsaPropia`…), pero entonces `direccion` es un vector (o una función en un
`AsaPropia`), nunca «normal» o «eje», que piden algo elegido; y no se combina con `sobre_resultado`. Si la función falla o no
devuelve tres números, el asa no se dibuja. `a_dict()` la muestra como `"calculada"`.

| Guía | Se arrastra | `medida` (lo que recibe `mover` y devuelve `donde`) |
|---|---|---|
| `"recta"` | Sobre una recta que sale del ancla en `direccion` | mm |
| `"plano"` | En el plano de normal `direccion`; pide `donde` y `mover` | `(x, y)` mm desde el ancla (x: el X proyectado) |
| `"giro"` | Alrededor de `direccion`, a `radio` mm | grados desde el X proyectado |

- Sin `donde`, la medida es el valor del campo; sin `mover`, el arrastre escribe ese campo. `mover` escribe campos
  numéricos, `entero`, `texto` (un `str`) y `celdas` (SDK 1.46; la lista de `[columna, fila]` se comprueba contra la
  rejilla del campo) de la misma tarjeta, también los `oculto`; `minimo` y `maximo` topean las guías `recta` y `giro`.
- `dibujos(punto, valores)`: dibujos del asa alrededor de su punto (sin rótulos); sin él, un punto. `agarre`: a cuántos
  píxeles se la toma (1 a 60).
- `enganche="caras"` (SDK 1.28, guía «plano»): al arrastrar, el asa se pega al centro, las esquinas, los medios y los
  centros de arco de las caras elegidas en ese campo, como al ubicar un agujero.
- Si el código del plugin falla, la tarjeta lo dice en un renglón y el asa no se ve.
- Para los agentes, `drag_plugin_handle` devuelve lo que escribiría el arrastre; el resultado va a `run_operation`.

## La vista y el boceto

SDK 1.14 (`sdk_minimo="1.14"`). Todo se declara con datos: el plugin no toca Qt. Ejemplo completo:
[`10_visor_y_boceto`](../../clon/tests/plugins_prueba/10_visor_y_boceto).

### Dibujos encima del modelo

Un dibujo no es geometría: no se elige, no cuenta como paso y no se guarda. Coordenadas del modelo en mm.

| Dibujo | Datos |
|---|---|
| `sdk.Polilinea(puntos)` | `cerrada`, `discontinua`, `ancho`, `alfa` (SDK 1.81) |
| `sdk.Marcas(puntos)` | Puntos sueltos; `tamano`, `alfa` (SDK 1.81) |
| `sdk.Relleno(vertices)` | Polígono convexo semitransparente; `alfa` |
| `sdk.Circunferencia(centro, radio)` | `normal`, `ancho`, `alfa` (SDK 1.81) |
| `sdk.Vector(desde, hasta)` | Flecha que solo se ve (la que se arrastra es el asa); `alfa` (SDK 1.81) |
| `sdk.Medida(desde, hasta, texto=None)` | Cota; sin `texto`, la distancia en mm |
| `sdk.Rotulo(punto, texto)` | Cartel; `letra` (tamaño en píxeles, de 8 a 96) y `fondo` (`"ninguno"` o un color), SDK 1.81. Un texto de más de 60 letras se pinta acortado con «…» |
| `sdk.MallaDeCampo(vertices, triangulos, campo)` | Malla pintada con un campo escalar (SDK 1.79, capacidad `malla_de_campo`); `minimo`, `maximo`, `titulo`, `unidad`, `alfa` |

Todos aceptan `color`: `"acento"`, `"ok"`, `"aviso"`, `"error"` o `"guia"` (los pone el tema) o, desde SDK 1.81, uno libre `"#RRGGBB"` (seis dígitos). Hasta 1000 dibujos (SDK 1.56; antes 200).

SDK 1.24:

- `pantalla=True` (en `Polilinea`, `Marcas`, `Relleno`, `Circunferencia`, `Vector`, `Medida`, `Rotulo`): las
  coordenadas son píxeles de la vista, `(x, y)` desde arriba a la izquierda; un número negativo cuenta desde la
  derecha o desde abajo. Quedan fijos aunque se mueva la cámara y el mouse los atraviesa. El texto arranca en su
  punto (con una coordenada negativa, termina ahí).
- `sdk.en_plano(plano, *dibujos)`: escribe los dibujos con puntos `(x, y)` del plano (`"XY"`, `"XZ"`, `"YZ"` o el de
  `sdk.resolver_perfiles`) y los devuelve en 3D.
- `sdk.fantasma(forma)` (la forma casi transparente, `alfa=0.2`) y `sdk.silueta(forma)` (su borde visto desde la
  cámara, `ancho=2`): para mostrar un antes o un después sin crear un cuerpo.

SDK 1.79 · `sdk.MallaDeCampo(vertices, triangulos, campo)` pinta sobre el modelo una malla de triángulos con un valor por
vértice (tensiones, temperaturas…): el color pasa continuo de azul (`minimo`) a rojo (`maximo`) dentro de cada triángulo.
`vertices` son N puntos `(x, y, z)` en mm, `triangulos` tríos de índices a `vertices` y `campo` N números; sin `minimo` y
`maximo` usa el menor y el mayor del campo (un campo constante queda en el color del medio). Con `titulo` (hasta 30
letras) y `unidad` (hasta 12) la vista muestra una leyenda de un renglón abajo a la derecha: título, mínimo, la rampa y
máximo (una por capa, la de su primera malla). Hasta 300 000 triángulos entre todas las mallas de una capa; con 100 000 el armado tarda unos 15 ms y se dibuja
con una sola llamada al visor. Se pone con `plugin.mostrar` como cualquier dibujo (no se guarda y no se elige); no
admite `pantalla=True`. Error claro en español si la malla no tiene triángulos, un índice no existe, el campo no trae un
valor por vértice o tiene NaN. Para los agentes: `show_field_mesh` (mismos datos; capa «field_mesh_<layer>») y
`get_plugin_overlays` la lista con su rango. Un plugin de tensiones (Gmsh + CalculiX, salida VTU) lee el campo y lo
pone con `MallaDeCampo`.

- **Mientras la tarjeta está abierta:** `plugin.comando(…, vista=funcion)` (y `plugin.accion(…, vista=funcion)`).
  `funcion(valores, estado)` devuelve los dibujos; las medidas llegan ya en mm y grados (`None` si lo tecleado no
  vale). Se vuelve a llamar con cada cambio, así que tiene que ser rápida y no tocar el documento.
- **Que queden:** `plugin.mostrar(sesion.doc, "nombre", dibujos)` deja una capa con nombre; con `()` la quita.
  Hasta 20 capas por plugin. Una capa es del diseño de cuando se puso (SDK 1.31): si el diseño cambia (un paso, un parámetro, deshacer), se quita sola; para que siga, ponela de nuevo desde el evento que corresponda, o ponela con `fija=True` (SDK 1.81, ver abajo). En la ventana, «✕ Quitar dibujos» (arriba de la vista) las saca, salvo las `fija=True`. Para los agentes: `get_plugin_overlays` y `clear_plugin_overlays`.

### Anotaciones sobre la vista (SDK 1.81)

Para un pincel libre, un resaltador, flechas y textos escritos a mano sobre el modelo (como el «3D Brush» de Onshape). Todo es
datos: el plugin no toca Qt. Ejemplo completo: [`24_anotar`](../../clon/tests/plugins_prueba/24_anotar) (test: `test_p573_anotaciones.py`).

| Pieza | Qué hace | Capacidad (`sdk.ofrece`) |
|---|---|---|
| `color="#RRGGBB"` | Color libre en cualquier dibujo, además de los del tema; otro texto da error claro | `color_libre_en_dibujos` |
| `alfa=0.35` | Opacidad de 0 (excluido) a 1 en `Polilinea`, `Marcas`, `Circunferencia` y `Vector` (un resaltador es una `Polilinea` ancha con `alfa`) | `dibujos_con_alfa` |
| `sdk.Rotulo(punto, texto, letra=20, fondo="ninguno")` | Tamaño de letra en píxeles (8 a 96; 0 = el del tema) y fondo: `None` el del tema, `"ninguno"` sin fondo o un color | `rotulo_con_letra_y_fondo` |
| `plugin.mostrar(doc, "notas", dibujos, fija=True)` | La capa no se quita cuando el diseño cambia (un paso, un parámetro, deshacer); la saca `plugin.mostrar(doc, "notas", ())`, `clear_plugin_overlays` o desactivar o desinstalar el plugin; «✕ Quitar dibujos» no | `capas_fijas` |
| `sdk.simplificar_trazo(puntos, tolerancia_px)` | Quita los puntos que sobran de un trazo (Douglas-Peucker): deja el primero, el último y los que se apartan más de la tolerancia (en las unidades de los puntos, 0 o más); acepta `(x, y)` y `(x, y, z)`, hasta 10 000 puntos (el peor caso, una sierra de 10 000, tarda ~1,5 s: simplificá mientras se dibuja, no al final) | `trazo_simplificado` |
| `sdk.rayo_contra_cuerpos(doc, rayo)` | `{"punto": [x, y, z], "cuerpo": id, "distancia": mm, "normal": [x, y, z]}` del primer cuerpo que toca el rayo (el `detalle["rayo"]` de un evento `puntero`) o `None`; incluye los cuerpos ocultos y no mira mallas. La `normal` (SDK 1.83) es la normal unitaria de la cara tocada en el punto, hacia afuera del material: con el punto alcanza para armar el plano de esa cara y proyectar un trazo ahí | `rayo_contra_cuerpos` (la `normal`: `rayo_con_normal`) |
- **SDK 1.85 · tarjetas** (capacidad `botones_de_texto_y_muestras`): un campo «opciones» con `por_fila` y sin `iconos` se
  ve como botones con el nombre escrito; un «color» con `muestras=["#RRGGBB", …]` suma colores a un clic; `a_la_vista=True`
  deja un campo condicional fuera de «Más opciones» sin ocupar cupo; `inicial_de` también vale en «color».
- **SDK 1.85 · preferencias** (capacidad `guardar_preferencias_propias`): `plugin.guardar_preferencias({clave: valor})`
  guarda opciones propias ya declaradas (aislado: pide el permiso `datos` y nunca toca las de otro plugin).

- **Tope de puntos:** `TOPE_PUNTOS` sube de 20 000 a 50 000 por capa, es decir por llamada a `mostrar`: suma los puntos de todos los dibujos de esa llamada, y cada capa (también cada capa `fija=True`, hasta 20) cuenta aparte (medido: con 100 000 puntos validar tarda unos 130 ms y armar el
  dibujo unos 80 ms; con 50 000 el pincel sigue fluido). Pasado el tope, error claro en español.
- **El flujo de un pincel:** `puntero` (presionar) toma `rayo_contra_cuerpos(doc, detalle["rayo"])`; si no toca nada, usa la
  última profundidad. Al arrastrar se muestra una capa «viva» (chica); al soltar se simplifica con `simplificar_trazo(puntos, 1.5 * detalle["mm_por_pixel"])`
  y se guarda en una capa `fija=True`.
- Para los agentes: `ray_hit_bodies(origin, direction)` (devuelve también `normal`, SDK 1.85, capacidad `rayo_con_normal`) y `simplify_stroke(points, tolerance)` (solo leen).
- Plugin aislado: `fija` y `rayo_contra_cuerpos` pasan por el puente del anfitrión (el segundo pide el permiso `lee`).

### Controles flotantes

El extra `visor` pone un campo de la tarjeta, o un botón, flotando al lado de su ancla:

```python
("alto", "Alto", "longitud", {"visor": (sdk.EnVista((0, 0, 0)),
                                        sdk.BotonVista((0, 0, 0), "Volver a 20", {"alto": "20 mm"}))}),
```

- `sdk.EnVista(ancla)`: el campo, con el mismo valor que en la tarjeta (casilla, lista, deslizador si tiene
  `minimo` y `maximo`, texto, o el rótulo de un `calculado`). No vale en selecciones, archivo ni color.
- `sdk.BotonVista(ancla, texto, {campo: valor})`: escribe esos valores en la tarjeta.
- `ancla`: la clave de un campo de selección (el centro de lo elegido) o un punto `(x, y, z)`. Hasta 16 controles (SDK 1.56; antes 8).
- SDK 1.24: `grupo="Título"` junta en un solo panel, uno debajo del otro, los controles con el mismo título.
- SDK 1.64: `desplazamiento=(dx, dy)` (en píxeles de pantalla, por defecto `(16, 16)`) corre la caja desde el
  ancla para que no tape lo elegido; vale en los cuatro controles flotantes.
- SDK 1.65: `maximo=` en `EnVista` topa el deslizador flotante aunque el campo admita más (los valores grandes
  se escriben en la tarjeta; arrastrar llega solo hasta ahí).
- `sdk.MiniaturaVista(ancla, imagen, lado=64)` (SDK 1.29): una imagen chica, p. ej. cómo queda lo elegido. `imagen(valores, estado)`
  da la ruta de un PNG/JPG o sus bytes (`None`: no se ve). `lado` va de 24 a 160 píxeles.
- `sdk.ProgresoVista(ancla, avance, texto="")` (SDK 1.29): una barra. `avance(valores, estado)` da la fracción 0 a 1 (`None`: barra
  «ocupada», sin porcentaje). Se relee cada medio segundo mientras la tarjeta está abierta: sirve para el avance de una tarea.
  Si la función falla, el control muestra «⚠ No disponible» y la tarjeta sigue andando. Son controles de la tarjeta: un agente
  no los necesita (no cambian ningún valor), por eso no tienen herramienta MCP ni CLI.

**Botones que crea la `vista` (SDK 1.77, capacidad `vista_con_botones_y_pantalla`).** Los controles de arriba son fijos: uno por
campo. Cuando hace falta uno por copia, por celda o por lo que haya (más de 16), la función `vista(valores, estado)` puede devolver
`sdk.BotonVista` mezclados con los dibujos: OmniCAD los pone flotando mientras la tarjeta está abierta y los rehace solo cuando
cambian. Hasta 200; cada uno con un punto `(x, y, z)` (no un campo), un texto de hasta 30 letras (uno más largo se corta con «…») y su `poner`, que escribe los campos
de la tarjeta. Como `poner` se calcula con los valores de ahora, un botón puede ser un interruptor sin guardar estado aparte:

```python
def vista(valores, estado):
    activas = set(valores["suprimidas"])                       # un campo de la tarjeta con los números de copia apagados
    return tuple(sdk.BotonVista(centro(i), "☐" if i in activas else "☑",
                                {"suprimidas": sorted(activas ^ {i})}) for i in range(valores["cantidad"]))
```

Un agente los ve en `send_plugin_input`, `card.preview.buttons` (`text`, `anchor`, `set`). Si la `vista` falla o devuelve más de 200, la
tarjeta muestra el aviso en un renglón y sigue.

**De la vista a la pantalla y selección por ventana (SDK 1.77).** Un evento de puntero de la vista trae `detalle["camara"]`
(`{"mvp": matriz 4×4, "ancho", "alto"}`). `sdk.a_pantalla(puntos, detalle["camara"])` da dónde cae cada punto 3D en píxeles
(`None` si queda detrás de la cámara) y `sdk.en_ventana(puntos, detalle["camara"], esquina_a, esquina_b)` los índices que caen dentro
de un rectángulo de pantalla: con `presionar` y `soltar` (sus `pixel`) un plugin arma su propia selección por ventana de lo que
dibujó, sin que OmniCAD sepa elegirlo. Por MCP y CLI, `send_plugin_input` acepta `camara` en cada evento.

### Herramientas de boceto

```python
@plugin.boceto("cruz", "Cruz de centro", [("radio", "Radio", "longitud", {"minimo": 0.5})],
               puntos=1, icono="circulo", ayuda="Dibuja un círculo con su cruz de centro.", valores={"radio": 5.0})
def cruz(trazo, puntos, valores):
    (x, y), r = puntos[0], valores["radio"]
    trazo.circulo(trazo.punto((x, y)), r)
    trazo.restriccion("horizontal", trazo.linea((x - r, y), (x + r, y), construccion=True))
```

- Aparece en BOCETO › CREAR, con el enganche, la vista previa y la tarjeta de las herramientas nativas.
- `puntos`: cuántos clics pide (0 a 20). `None`: los que se quieran, se termina con Enter o doble clic. `0`: actúa
  sobre lo elegido (`trazo.elegidos`).
- Campos: `longitud`, `angulo`, `escalar`, `entero`, `casilla` u `opciones`, con su número de fábrica en `valores`.
- `trazo` (`sdk.Trazo`): `punto`, `linea`, `rectangulo`, `circulo`, `arco`, `spline`, `restriccion`, `cota`, y para
  leer `coords`, `tipo` y `puntos`.
- Cada uso es un solo paso de deshacer; si la función falla, el boceto queda como estaba. Durante la vista previa
  corre sobre un boceto de descarte: no puede escribir en otro lado.
- Para los agentes es la herramienta `plugin_<ID>__cruz` con `sketch`, `points`, `values`, `selection` y `snap`.
- SDK 1.24, `asas=`: con `sdk.AsaBoceto(campo, posicion=lambda puntos, v: (x, y), valor=lambda xy, puntos, v: n)`, al
  dar el último clic la herramienta no dibuja todavía: quedan los puntos y las asas para arrastrar (los puntos
  enganchan como un clic), y se confirma con Enter o doble clic; Esc la descarta. Los agentes pasan el valor en
  `values`.

### Enganches (SDK 1.19)

Un plugin engancha a lo mismo que las herramientas nativas (puntos que ya están, origen, punto medio, intersección,
sobre la curva, alineaciones y rejilla). Pide `sdk_minimo="1.19"`; ejemplo completo:
[`13_enganches`](../../clon/tests/plugins_prueba/13_enganches).

```python
def poste(trazo, puntos, valores):
    toque = trazo.candidato(puntos[0])          # a qué engancha ahí, o None
    centro = trazo.enganchar(puntos[0])         # id de un punto atado a eso
    trazo.circulo(centro, 5)
    if toque and toque.persistente:             # se ve en la vista previa, antes del clic
        trazo.circulo(centro, 7, construccion=True)
```

- `trazo.candidatos(xy, tolerancia, rejilla)`: lista, la mejor primero; `trazo.candidato` da solo la primera. Cada una
  tiene `tipo`, `xy`, `etiqueta`, `punto` (id o None), `restriccion` y `persistente`.
- `persistente` False es un enganche **solo visual** (alineación, horizontal, rejilla): ubica el punto y no lo ata.
  True deja una unión que se mantiene al mover (punto compartido, coincidente, punto medio, origen).
- Si el usuario apagó las ayudas o las «restricciones automáticas» (o mantiene Ctrl), `persistente` es False y
  `trazo.enganchar` ubica el punto sin atarlo; compartir un punto que ya estaba y el origen siguen igual.
- Solo engancha con lo que ya había: no con lo que la propia herramienta va creando.
- En la ventana los puntos de los clics ya llegan enganchados. Los agentes mandan puntos literales; con `snap`
  (radio en mm) enganchan como un clic, y el resultado trae `snaps`: por punto, `type`, `x`, `y` y `persistent`, o
  null.
- Para ver los candidatos sin dibujar: `infer_sketch_snap` con `show: true` (desde un plugin,
  `sdk.llamar(sesion, "infer_sketch_snap", {…})`).

## Cámara y navegación (SDK 1.21)

Son herramientas de la app: se llaman con `sdk.llamar` desde una acción, un panel o una herramienta del plugin, y son
las mismas del MCP y la CLI. Con la ventana abierta, mover la vista no crea pasos ni nada que deshacer, como al
navegar a mano. Ejemplo completo: `14_camara`.

| Herramienta | Qué hace |
|---|---|
| `get_camera` | `camera` (`R`: filas derecha, arriba y hacia el ojo; `objetivo`, `distancia`, `fov`, `ortografica`), `eye` y `view_size` |
| `get_cursor_ray` | `origin` y `direction` en mm del píxel `x`, `y`; sin ellos, el del cursor sobre la vista |
| `fit_view` | Encuadra los cuerpos (`bodies` elige cuáles) sin girar la vista |
| `look_at_face` | Pone de frente una cara plana o un plano (`face`) y acerca hasta que entre |
| `set_view` | Vista estándar o dirección propia, órbita, zoom y proyección |

```python
@plugin.accion("de_frente", "Mirar de frente", [("cara", "Cara", "plano")], ayuda="Elegí una cara plana.")
def de_frente(sesion, valores):
    return sdk.llamar(sesion, "look_at_face", {"face": valores["cara"]})
```

Con la ventana abierta leen y mueven lo que se ve. Sin ventana usan la cámara guardada en el documento (o la
isométrica; `fit_view` y `look_at_face` la guardan, como `set_view`) y `get_cursor_ray` pide `x`, `y`, `width` y
`height`: no hay cursor que leer.

## Selección y referencias

Lo que se elige en la vista se guarda como una **referencia persistente** (un dict con `tipo`, `cuerpo` y `firma`),
que sigue a la cara aunque el modelo cambie. En la operación:

```python
from omnicad import sdk
from omnicad.sdk import geo

def dependencias(self):
    return super().dependencias() | sdk.dependencias_de(self.p["zonas"])    # sirve para un dict o una lista

def ejecutar(self, estado, ctx):
    caras, plano = sdk.resolver_perfiles(self.p["zonas"], estado)          # campo «perfil» o «perfiles»
    estado.nuevo_cuerpo(self.id, geo.extruir(caras, plano.normal, 5))
```

| Función | Para qué | Devuelve |
|---|---|---|
| `sdk.resolver_perfiles(valor, estado)` | Uno o varios perfiles del **mismo** boceto | `(caras, plano)` de OpenCascade |
| `sdk.resolver_seleccion(valor, estado, tipo)` | Cualquier campo de selección; `tipo` es el que declaraste | Lista de entidades: `.forma`, `.plano`, `.eje`, `.punto` |

- Si lo elegido se borró, cambió de contorno, es de otro tipo o ya no se sabe cuál es, las dos fallan con un
  `ErrorOperacion` que lo dice: nunca toman otro en su lugar.
- Con caras, aristas y vértices son más estrictas que los comandos propios: si otra se parece casi igual, o la pieza
  cambió de cantidad de caras y la elegida ya no está en su lugar, piden volver a elegir.
- Si la curva de boceto elegida se parte (Partir, o Recortar el medio), las dos piden volver a elegir. La tarjeta, el
  MCP y la CLI anotan en la referencia cuántas veces se había partido (`partida`); una referencia armada a mano sin
  esa clave no se controla.
- Para un plano, un eje o un punto, `sdk.como_plano(e)`, `sdk.como_eje(e)` y `sdk.como_punto(e)` los dan igual venga
  de donde venga (cara, arista, plano de origen, boceto).
- Un `cuerpo` es su id: `estado.cuerpos[self.p["cuerpo"]]` (en un campo con varios tipos a la vez se guarda como
  referencia, igual que los demás). `resolver_seleccion` acepta las dos formas.
- Desde MCP/CLI, `run_operation` acepta formas cortas: `{"sketch": "Boceto1", "profile": 0}`, `"faces:>Z"`,
  `"Cuerpo1/F3"`, `"XY"`, `"Z"`, `"O"`. `describe_operation` dice qué espera cada campo.

## Acciones

Una acción es un botón que **no deja paso propio en el timeline**: llama las herramientas de la app (las mismas del
MCP y la CLI) y todo lo que hace es **un solo paso de deshacer**. Sirve para bocetos, uniones, color, animación,
exportar y cualquier otra cosa que ya tenga herramienta. Pide `sdk_minimo="1.7"`. Ejemplo completo:
[`05_accion`](../../clon/tests/plugins_prueba/05_accion).

```python
@plugin.accion("tapa", "Tapa de color", [("alto", "Alto", "longitud")],
               ayuda="Dibuja una tapa, la extruye y la pinta.", valores={"alto": "5 mm"})
def tapa(sesion, valores):
    boceto = sdk.llamar(sesion, "create_sketch", {"plane": "XY"})["sketch"]["id"]
    sdk.llamar(sesion, "draw_rectangle", {"sketch": boceto, "x1": 0, "y1": 0, "x2": 40, "y2": 20})
    paso = sdk.llamar(sesion, "extrude", {"sketch": boceto, "distance": valores["alto"]})
    sdk.llamar(sesion, "set_appearance", {"bodies": [paso["bodies_created"][0]["id"]], "color": "#3b82f6"})
```

- **Campos:** los mismos de las tarjetas (tabla de arriba), con su valor por defecto en `valores` (los
  `calculado`, no). Sin asas.
- `sdk.llamar(sesion, nombre, args)` devuelve el resultado de la herramienta y, si falla, lanza el error: al
  usuario le sale en un renglón y **no queda nada hecho**. Anda también dentro de una `@plugin.herramienta`.
- Dentro de una acción no se puede deshacer, rehacer ni abrir, cambiar o cerrar documentos.
- Un boceto que crea una acción (`create_sketch` y `draw_*`) es un paso `boceto` real del timeline: lo ves y lo editás con el editor
  de bocetos, con sus cotas y restricciones, y deshacer lo saca junto con el resto (el ejemplo `05_accion` lo hace). Una operación
  (`ejecutar`) no puede sumar pasos: ahí solo hay `sdk.Trazo` sobre un boceto existente.
- Para los agentes, un campo de cara o arista también acepta el id de `find_faces` / `find_edges` (SDK 1.23):
  `values={"cara": "Cuerpo1/F6"}`.
- La función **puede correr más de una vez** (un cálculo largo pasa a segundo plano y se repite): primero los
  cambios al documento, y al final lo que escribe fuera de él (exportar, guardar archivos).
- Para los agentes es la herramienta `plugin_<ID>__tapa` con `values={"alto": "8 mm"}` (lo que falta usa el valor
  por defecto). La tarjeta no tiene vista previa: cambia el diseño recién al aceptar.

### Tarjeta viva (SDK 1.89)

Para herramientas que se usan mientras se dibuja (anotar, pintar): `viva=True` deja la tarjeta abierta y los cambios
valen al instante. Pide `sdk_minimo="1.89"` (capacidad `tarjeta_viva`).

```python
@plugin.accion("anotar", "Anotar", [("color", "Color", "color")], valores={"color": "#ff0000"}, ayuda="Dibujá sobre la pieza.",
               viva=True, botones=(("deshacer", "Deshacer"), ("borrar", "Borrar")))
def anotar(sesion, valores):
    if valores["boton"] == "borrar":
        plugin.guardar_datos(sesion, {})
```

- La función corre **al abrir la tarjeta, con cada cambio de un campo y con cada botón** (`valores["boton"]` es la clave
  tocada, o `""`). Cada llamada es su propio paso de deshacer; si no cambia nada, no deja paso; si falla, el motivo
  sale en un renglón de la tarjeta y no queda nada a medias. En lo que se teclea espera un instante; Enter lo aplica ya.
- `botones`: hasta 6 `(clave, texto)`. La clave `deshacer` la atiende la app sin llamar a la función: es un Ctrl+Z que
  solo llega hasta donde estaba el diseño al abrir la tarjeta.
- Abajo hay un solo **Cerrar** (evento `tarjeta_aceptada`, sin llamar a la función). Esc u otro comando:
  `tarjeta_cancelada`, **sin revertir nada**. Cambiar de documento o de espacio de trabajo cierra como «Cerrar».
- Con la tarjeta abierta, `puntero` y `tecla` siguen llegando y Ctrl+Z / Ctrl+Y andan (repintá en `cambio_deshecho` y
  `cambio_rehecho`). No guardes desde `tarjeta_cambiada`: ahí `guardar_datos` no puede.
- Para los agentes, `values` acepta además `boton`; una llamada vale lo mismo que un cambio en la tarjeta.

## Paneles

```python
@plugin.panel("resumen", "Resumen de cuerpos", icono="caja", ayuda="Lista los cuerpos y su volumen.")
def resumen(sesion):
    return "\n".join(c.nombre for c in sesion.doc.estado_final.cuerpos.values())
```

La función recibe la sesión y devuelve un texto (hasta 20 000 caracteres) o, desde SDK 1.23, datos (ver abajo). En
la ventana es un botón de UTILIDADES › COMPLEMENTOS que abre una tarjeta; para los agentes es la herramienta
`plugin_<ID>__resumen`, que devuelve `{"text": ...}`. Si la función falla, el panel muestra «No disponible: motivo».
La función corre en la ventana al abrir el panel: tiene que ser rápida y no cambiar el documento (para cambiarlo,
usá una herramienta con `modifica=True` o una operación).

## Clic derecho, barras y paneles con datos (SDK 1.23)

Pide `sdk_minimo="1.23"`. Ejemplo completo: [`18_interfaz`](../../clon/tests/plugins_prueba/18_interfaz).

### Clic derecho de lo elegido

`contexto` dice con qué se sugiere: `cara_plana`, `cara`, `arista`, `perfil` o `cuerpo`. Sale en el clic derecho y en
la tira de abajo, y al abrirlo la tarjeta ya trae lo elegido.

```python
@plugin.accion("pintar", "Pintar esta pieza", [("cara", "Cara", "cara")], ayuda="Pinta la pieza de la cara.")
def pintar(sesion, valores):
    sdk.llamar(sesion, "set_appearance", {"bodies": [valores["cara"]["cuerpo"]], "color": "#3b82f6"})
```

- Una **acción** sin `contexto` toma el de su primer campo de selección obligatorio; `contexto=()`, ninguno.
- Un **panel** sale en el clic derecho solo si lo pide: `@plugin.panel(..., contexto=("cuerpo",))`.
- Igual que con los comandos, la persona lo puede ocultar (Preferencias › Cinta, `set_tool_suggestions`).

### Tablas, gráficos e imágenes en un panel

```python
return ["Hay 2 piezas.",
        sdk.Tabla(["Pieza", "mm³"], [("Cuerpo1", 8000), ("Cuerpo2", 125)]),
        sdk.Grafico(["Cuerpo1", "Cuerpo2"], [8000, 125], tipo="barras", titulo="Tamaño"),
        sdk.Imagen(png_en_bytes, "Un dibujo")]
```

| Dato | Qué es | Tope |
|---|---|---|
| texto | Un renglón o varios | 20 000 caracteres |
| `sdk.Tabla(columnas, filas)` | Una fila por elemento, un valor por columna (texto o número) | 16 columnas, 1000 filas, 200 caracteres por celda (SDK 1.56; antes 8 y 200) |
| `sdk.Grafico(etiquetas, valores, tipo, titulo)` | `tipo`: `"barras"`, `"lineas"`, `"puntos"` o `"area"` (los dos últimos, desde SDK 1.56) | 500 números (antes 100) |
| `sdk.Imagen(png, texto)` | Los bytes de un PNG (no una ruta) | 1 MiB, 2048 px de lado |

Se puede devolver uno solo o una lista de hasta 20. La herramienta del agente devuelve `{"text", "blocks"}` (en
inglés: `table` con `columns` y `rows`, `chart` con `kind`, `labels` y `values`, `image` con `width` y `height`) y,
si hay imágenes, la primera como contenido de imagen.

### Paneles vivos: botones y filas que hacen cosas (SDK 1.42)

Un panel se vuelve a calcular solo cuando cambia el diseño, y puede tener botones y filas que corren una
`@plugin.accion` **del mismo plugin** (un solo paso de deshacer; si la acción falla, no queda nada a medias y el error
sale en un renglón dentro del panel).

```python
@plugin.accion("agregar", "Agregar una losa", [("lado", "Lado", "longitud")], ayuda="Suma una losa.", valores={"lado": "20 mm"})
def agregar(sesion, v): ...

@plugin.accion("quitar", "Quitar una losa", [("fila", "Fila", "entero")], ayuda="Quita esa fila.", valores={"fila": 0})
def quitar(sesion, v): ...

@plugin.panel("piezas", "Piezas", ayuda="Lista las piezas.")
def piezas(sesion):
    return [sdk.Tabla(["Pieza"], [(c,) for c in sesion.doc.estado_final.cuerpos], al_elegir="quitar"),
            sdk.Boton("Agregar una losa", "agregar", {"lado": "30 mm"})]
```

- `sdk.Boton(texto, accion, valores=None)`: al tocarlo corre la acción con `valores` (lo que falte, con su valor de fábrica).
- `sdk.Tabla(..., al_elegir="accion")`: tocar una fila corre la acción con `{"fila": número de fila, desde 0}`, que la
  acción declara como campo `entero`. Con el teclado: Tab lleva a la tabla (marca la primera fila) y Enter o Espacio
  activan la fila marcada, igual que un clic.
- Para un agente, el panel devuelve en `blocks` un `{"type": "button", "text", "tool", "values"}` y la tabla un
  `on_select`: `tool` y `on_select` son el nombre de la herramienta `plugin_<ID>__<accion>`, que se llama con
  `values`. No hay una herramienta nueva: la acción ya lo era.
- Ejemplo: `clon/tests/plugins_prueba/panel_vivo` (test: `test_sdk_panel_vivo.py`).

### Barras de botones

```python
plugin.barra("herramientas", "Mirador", ["pintar", "piezas", "extruir"], ayuda="Tus botones a mano.")
```

- De 1 a 12 botones (SDK 1.56; antes 8): nombres de acciones o paneles de este plugin, tipos de sus operaciones o claves de comandos
  nativos (las de `list_tool_catalog`). Las herramientas de boceto del plugin no van acá.
  Una clave que la ventana no tiene como botón no se dibuja, sin aviso.
- Aparece sobre la vista; se esconde mientras hay una tarjeta o un boceto abiertos. Si no entra, quedan los íconos.
- La persona la cierra con ✕ (se recuerda) y la vuelve a abrir desde UTILIDADES › COMPLEMENTOS.
- Para los agentes es la herramienta `plugin_<ID>__herramientas` con `visible=true` o `false`; devuelve
  `{"toolbar", "title", "tools", "visible"}`.

## Trabajos largos con avance y cancelar (SDK 1.43)

Una acción corre dentro de un solo paso de deshacer y trabaja sobre el diseño: no sirve para un cálculo de minutos.
`@plugin.trabajo` es para eso: la función corre **aparte, en un hilo, sin sesión ni documento** (el diseño no es seguro
entre hilos), avisa cómo va y se puede cancelar. Lo que calcula vuelve como un dict; llevarlo al diseño es otra
`@plugin.accion`.

```python
@plugin.trabajo("contar", "Contar primos", [("tope", "Contar hasta", "entero", {"minimo": 2})],
                ayuda="Cuenta los primos hasta un tope.", valores={"tope": 200})
def contar(trabajo, v):
    primos = 0
    for n in range(2, v["tope"] + 1):
        primos += all(n % d for d in range(2, int(n ** 0.5) + 1))
        trabajo.avance(n / v["tope"], f"{primos} primos hasta {n}")      # 0 a 1; corta si se canceló
    return {"primos": primos}                                            # un dict de hasta 1 MiB de JSON
```

- Se declara como una acción (botón con tarjeta, herramienta `plugin_<ID>__<nombre>`), pero sus campos **no pueden ser de
  selección** (cuerpo, cara, arista…): no corre sobre el diseño. Al aceptar, devuelve `{"job": "<ID>:<n>", "state":
  "running"}` y sigue sin trabar la ventana.
- `trabajo.avance(fraccion, texto="")`: dice cómo va (de 0 a 1, texto de hasta 200 letras) y, si la persona canceló,
  corta el trabajo ahí (lanza una excepción que **no** es `Exception`: un `except Exception` tuyo no la traga).
  `trabajo.cancelado` lo mira sin cortar, para limpiar a tu modo.
- La ventana muestra el avance y «Cancelar» en la barra del timeline y avisa al terminar (terminó, falló con el motivo o se
  canceló). Hasta 4 trabajos a la vez en toda la app; se recuerdan los últimos 20 terminados.
- Para un agente: `get_plugin_job` (sin `job`, la lista; con `job`, `state` = `running`, `done`, `cancelled` o `failed`,
  `progress`, `text` y, si terminó, `result`) y `cancel_plugin_job`. Quitar o recargar el plugin corta sus trabajos.
- Lo que aplica el resultado: una acción que llame `sdk.llamar(sesion, "get_plugin_job", {"job": ...})`.
  Un plugin aislado ve solo los trabajos que empiezan con su id («mi_id:3»): los de otro plugin no figuran en la lista y
  consultarlos da «No hay un trabajo».
- Ejemplo: `clon/tests/plugins_prueba/trabajo_largo` (test: `test_sdk_trabajos.py`).
- Límite honesto: el trabajo no ve el diseño ni usa `sdk.llamar`; lo que necesite del diseño entra por los campos de la tarjeta.

## Carpetas, varios archivos y recorrer documentos (SDK 1.44)

El campo `"archivo"` tiene dos modos más, y solo valen en una **acción** (se eligen desde un botón):

```python
@plugin.accion("contar", "Contar cuerpos", [("carpeta", "Carpeta", "archivo", {"modo": "carpeta"})], valores={"carpeta": ""})
def contar(sesion, v):
    return {"documentos": sdk.recorrer_documentos(v["carpeta"], lambda s, ruta: len(s.doc.estado_final.cuerpos))}

@plugin.accion("marcar", "Marcar", [("archivos", "Documentos", "archivo", {"modo": "varios", "filtro": "OmniCAD (*.omnicad)"})],
               valores={"archivos": []})
def marcar(sesion, v):
    return {"documentos": sdk.recorrer_documentos(v["archivos"], lambda s, ruta: sdk.llamar(s, "create_box", {...}), guardar=True)}
```

- `"modo": "carpeta"`: el valor es la ruta de una carpeta que existe (valor de fábrica `""`). El botón abre el selector
  de carpetas del sistema.
- `"modo": "varios"`: el valor es una **lista** de rutas de archivos que existen, hasta 200 (valor de fábrica `[]`). El
  botón muestra «N archivo(s)» y el tooltip, los primeros nombres. `"filtro"` y `"opcional"` valen igual que en un archivo.
- Como todo campo de archivo, una ruta que vino con el diseño y nadie eligió en esta PC no se lee (aparece con ⚠); por
  MCP y CLI se pasan en `values` (`{"carpeta": "C:/piezas"}`, `{"archivos": ["C:/a.omnicad", "C:/b.omnicad"]}`) y quedan elegidas.
- `sdk.recorrer_documentos(origen, funcion, guardar=False, patron="*.omnicad")`: `origen` es una carpeta (ruta completa;
  `patron` elige qué entra) o una lista de rutas. Abre uno por uno cada documento en **una sesión propia** y llama
  `funcion(sesion, ruta)`: el diseño abierto en la ventana no se toca. Con `guardar=True` guarda cada uno en su mismo
  archivo. Devuelve `[{"path", "ok", "result"}]`, o `{"path", "ok": False, "error"}` para el que falló: un documento roto
  no frena a los demás ni se guarda a medias. Hasta 200 documentos por llamada (si hay más, un último renglón lo avisa). Lo ya guardado no se deshace si tu acción falla después.
- Usar `recorrer_documentos` suma el permiso «archivos» (lo ve la persona al aprobar el plugin).
- Ejemplo: `clon/tests/plugins_prueba/recorrer_documentos` (test: `test_sdk_recorrer.py`).

## Preguntar y confirmar desde un plugin (SDK 1.49)

Una acción puede frenarse a mitad de camino y preguntar: confirmar un cambio grande o elegir entre opciones.

```python
@plugin.accion("caja", "Caja", [], ayuda="Agrega una caja.")
def caja(sesion, v):
    if sdk.preguntar(sesion, "Ya hay piezas. ¿Agrego otra caja?", ["Sí", "No"], defecto="Sí") != "Sí":
        return {"hecho": False}
    tamano = sdk.preguntar(sesion, "¿Qué tamaño?", ["Chica", "Mediana", "Grande"], defecto="Mediana")
    ...
```

- `sdk.preguntar(sesion, texto, opciones=("Sí", "No"), defecto=None)` devuelve la opción elegida (un `str`), o `None` si
  la persona cerró el cuadro sin elegir: trátalo como «cancelar». Texto de hasta 200 letras; de 2 a 6 opciones distintas
  de hasta 40 letras; `defecto` tiene que ser una de ellas (si no, `ValueError`).
- En la ventana aparece un cuadro con un botón por opción (`defecto` queda resaltado). Un plugin aislado (`.whl`) también
  puede preguntar: el cuadro lo muestra OmniCAD y el tiempo que la persona tarda en contestar no cuenta contra el plugin.
- **Sin persona** (MCP, CLI): contesta, en este orden, (1) lo que el agente dejó para ESA pregunta con
  `answer_plugin_questions` (`answers={"texto exacto de la pregunta": "opción"}`; vacío las borra), (2) `defecto`, que
  queda anotado en los avisos («Pregunta sin persona…»), (3) nada: falla con `NEEDS_ANSWER` y el mensaje dice qué se
  preguntó y qué opciones hay. **Siempre poné un `defecto` que sea la opción segura** (por ejemplo «No» antes de borrar),
  así el plugin sirve también para los agentes.
- Con el puente en vivo (un agente manejando la ventana abierta) el cuadro también aparece en la ventana.
- Una pregunta no cambia el diseño ni suma permisos.
- Ejemplo: `clon/tests/plugins_prueba/preguntar` (test: `test_p509_preguntar.py`).

## Personalizar OmniCAD: temas, submenús e íconos (SDK 1.37 a 1.39)

Ejemplo completo: `clon/tests/plugins_prueba/20_personalizar`. Lo que declara un plugin se ve en Preferencias y se ofrece por MCP y CLI;
la persona lo elige o lo deja, y al sacar el plugin la app vuelve a lo de fábrica.

```python
plugin = Plugin(2, sdk_minimo="1.39", descripcion="Un tema, un submenú y íconos.")
plugin.tema("papel", "Papel cálido", {"fondo": "#f1ebde", "panel": "#f7f2e8", "acento": "#9a4a00"}, base="claro_moderno")
plugin.menu("formas", "Formas de prueba", ["caja", "esfera"])
plugin.iconos("macizas", "Formas macizas", {"extruir": "cilindro", "vaciado": "esfera"})
```

| Declarás | Qué hace | La persona lo elige en | MCP y CLI |
|---|---|---|---|
| `plugin.tema(nombre, título, colores, base=…)` | Un tema de color de toda la app; lo que no nombrás sale de la base (`oscuro_moderno`, `claro_moderno`…) | Preferencias › Apariencia, con el nombre «Título (plugin)» | `list_themes`, `set_theme` |
| `plugin.estilo_visual(nombre, params, titulo=…)` | Un estilo visual con nombre: `params` lleva `style`, `environment`, `shadows`, `reflections`, `ambient_occlusion` y `ground_plane` (los de `set_visual_style`; al menos uno). Sin sombreadores propios. Se guarda con el archivo y deshacer lo saca; si quitás el plugin, el archivo conserva lo aplicado | Vista › Estilo visual (al final del menú) | `set_visual_style(plugin_style="plugin_<id>__<nombre>")`; la respuesta lista `plugin_styles` |
| `plugin.menu(nombre, título, herramientas, pestana=…, grupo=…)` | Junta botones de este plugin en un submenú con tu título, en vez de dejarlos sueltos | Cinta (por defecto UTILIDADES › COMPLEMENTOS); cada botón se puede ocultar y el submenú se achica | `list_tool_catalog` (campo `submenu`) |
| `plugin.clic_derecho(herramienta, lugares)` | Suma una herramienta de este plugin al clic derecho de `"paso"` (timeline), `"navegador"`, `"boceto"` (dibujo y organización del boceto en edición) y `"fondo"` (vista vacía); se lanza como su botón de la cinta (`sdk_minimo="1.58"`; capacidad `clic_derecho_en_la_interfaz`) | Clic derecho; se puede ocultar con `set_tool_visibility` | `list_tool_catalog` (campo `right_click`) |
| `plugin.iconos(nombre, título, {clave: ícono})` | Cambia los íconos de botones de fábrica: la clave es la de `list_tool_catalog`; el ícono es un nombre de OmniCAD o un PNG cuadrado (≤ 128 px, ≤ 64 KB) | Preferencias › Cinta › Íconos de la cinta | `list_icon_packs`, `set_icon_pack` |

- Un tema con un color que no existe, una base desconocida o un texto que se lee mal sobre su fondo (contraste menor que 4,5)
  hace que el plugin **no cargue**, con el motivo en `list_plugins`.
- Un submenú o un paquete que nombra algo que no existe (un botón que no es de tu plugin, un comando de fábrica que no está)
  también impide cargar. Un nombre de ícono que OmniCAD no conoce deja el de fábrica de ese botón.
- El plugin que solo trae un tema, un submenú o un paquete es un plugin válido.
- Cualquier persona puede guardar su tema, su cinta, su paquete de íconos y sus atajos en un archivo y llevarlo a otra PC:
  Preferencias › General › Espacio de trabajo, o `export_workspace` e `import_workspace`.

## Motores de la app: revisión de impresión, render, animación y fabricación

Un plugin no necesita traer su propio motor para esto: llama con `sdk.llamar` a herramientas que ya están en el MCP
y la CLI. Ejemplo completo: `clon/tests/plugins_prueba/19_motores` (`check_printability`, `render_image`, `motion_study`;
las tres leen el modelo y no lo cambian).

| Quiero | Herramienta |
|---|---|
| Saber si una pieza se puede imprimir (estanca, paredes finas, voladizos) | `check_printability` |
| Una imagen del modelo | `render_image` (`path`, `view`, `quality`) |
| Recorrer una unión y ver dónde queda cada componente o si chocan | `motion_study` |
| Un video o un guion de animación | `create_storyboard`, `export_animation_video` |
| Suavizar, rehacer o reducir una malla | `smooth_mesh`, `remesh`, `reduce_mesh` |
| Relleno en celosía | `create_lattice_infill` |

Deformación libre, pincel de malla y cargas de elementos finitos (FEA) todavía no tienen motor en OmniCAD: no hay
nada que exponer y el SDK no las ofrece (están en `docs/seguimiento/despues.md`).

## Eventos

```python
@plugin.evento("documento_guardado")
def al_guardar(doc, ruta):
    ...
```

| Evento | Cuándo | Segundo argumento |
|---|---|---|
| `documento_abierto` | Al abrir un `.omnicad` (también uno que se deriva) | Ruta del archivo |
| `documento_guardado` | Al guardar (el autoguardado no avisa) | Ruta final |
| `paso_agregado` | Al agregar un paso al timeline | La operación |
| `paso_editado` | Al cambiar un paso | La operación nueva |
| `paso_borrado` (SDK 1.10) | Al borrar pasos del timeline: un aviso por paso | La operación borrada |
| `paso_suprimido` (SDK 1.10) | Al suprimir o reactivar un paso (también desde una configuración) | La operación; `paso.suprimida` dice cómo quedó |
| `cambio_deshecho` (SDK 1.10) | Al deshacer en el documento | `None` |
| `cambio_rehecho` (SDK 1.10) | Al rehacer en el documento | `None` |
| `parametro_cambiado` (SDK 1.10) | Al crear, cambiar, renombrar o borrar filas de la tabla (Parámetros, `set_parameter`, CSV, configuraciones, cotas de boceto y valores de los pasos, `d1`, `d2`…, que llegan después del `paso_*`): un aviso por fila | El nombre; si ya no está en `doc.parametros`, se borró |
| `seleccion_cambiada` (SDK 1.10) | Al cambiar lo elegido en la vista sin comando abierto (solo en la ventana) | Lista de referencias, como `get_selection` |
| `documento_cerrado` (SDK 1.10) | Al cerrar su pestaña o la app, o al ponerse otro documento en su lugar; una vez por documento | Ruta del archivo, o `None` si no se guardó |
| `tarjeta_abierta` (SDK 1.14) | Al abrir la tarjeta de un comando, nativo o de plugin (solo en la ventana) | `{"comando": clave}` |
| `tarjeta_cambiada` (SDK 1.14) | Al cambiar un campo de la tarjeta | `{"comando", "campo", "valor"}` |
| `tarjeta_aceptada` / `tarjeta_cancelada` (SDK 1.14) | Al cerrar la tarjeta | `{"comando"}` |
| `boceto_abierto` (SDK 1.14) | Al entrar a un boceto en la ventana | `{"boceto": id del paso, o None si es nuevo}` |
| `boceto_cambiado` (SDK 1.14) | Al cambiar el boceto, también con su deshacer; los cambios seguidos se juntan | `{"boceto"}` |
| `boceto_cerrado` (SDK 1.14) | Al terminar o cancelar el boceto | `{"boceto", "resultado": "aceptado" o "cancelado"}` |
| `puntero` (SDK 1.22) | Con cada gesto del mouse en la vista y en el boceto | Ver «Puntero y teclado» |
| `tecla` (SDK 1.22) | Al apretar una tecla con el foco en la vista o en el boceto | Ver «Puntero y teclado» |
| `arranque` (SDK 1.48) | Cuando el plugin termina de cargarse: al abrir OmniCAD, al activarlo en Archivo › Administrar plugins o al recargarlo. Todavía puede no haber diseño | `None` (y `doc` también es `None`) |
| `antes_de_guardar` (SDK 1.48) | Justo antes de escribir el archivo (el autoguardado no avisa). Para anotar o avisar antes de que el archivo se escriba | Ruta que se va a escribir |
| `exportado` (SDK 1.48) | Después de exportar cuerpos a un archivo (Exportar, Guardar como malla y la herramienta `export`) | `{"ruta", "formato" (la extensión), "cuerpos" (ids)}` |
| `recalculo_terminado` (SDK 1.48) | Cada vez que el diseño termina de recalcularse (con cada cambio, también al abrir y al deshacer) | `{"pasos", "errores"}`: cuántos pasos hay y cuántos fallaron |

**Temporizador (SDK 1.48).** `@plugin.temporizador(segundos)` (de 1 a 86400) declara `funcion(doc, None)`, que corre
cada tanto mientras OmniCAD está abierto, con o sin diseño. La ventana lo dispara sola, cada segundo mira a quién le
toca; el primer latido arranca el reloj de cada uno, así que nada corre en el mismo instante en que carga. Corre en el
hilo de la ventana: que dure milisegundos (para algo largo, un trabajo de plugin). Sin ventana (CLI, MCP solo) no hay
reloj: un agente corre los que ya les toca con `fire_plugin_timers` (o todos con `force`). En `list_plugins` aparece
como evento `temporizador:30`. Ejemplo: `clon/tests/plugins_prueba/ciclo_de_vida`.

Los manejadores corren en el mismo hilo que la acción: tienen que ser rápidos. Si fallan, OmniCAD lo anota en el
registro y sigue; nunca corta la acción. No cambies el documento desde un evento (desde `recalculo_terminado` provocaría otro recálculo). `seleccion_cambiada` llega apenas
después del clic, una sola vez por cambio.

Qué **no** avisan:

- Deshacer y rehacer solo dicen que pasó: no repiten `paso_*` ni `parametro_cambiado`. Releé el documento.
- Sin ventana (CLI, servidor MCP solo), terminar el programa no manda `documento_cerrado`: no dejes lo importante para ese aviso.
- `apply_recipe` reemplaza la receta entera sin avisar paso por paso.
- Si una llamada de agente falla a mitad y se deshace sola, los avisos ya enviados no se retiran.
- `parametro_cambiado` nombra las filas editadas, no las que cambian de valor porque dependen de ellas.
- Dentro del boceto no hay aviso de lo que se elige.
- Los avisos de tarjeta y de boceto son de la ventana: la CLI y el MCP solos no tienen tarjetas ni boceto abierto.

### Puntero y teclado (SDK 1.22)

`puntero` y `tecla` son los dos eventos que además **se pueden quedar con lo que pasó**: si el manejador devuelve
`True`, OmniCAD no hace lo suyo (no orbita, no elige, no dibuja, no dispara el atajo). Pide `sdk_minimo="1.22"`;
ejemplo completo: [`15_arrastre`](../../clon/tests/plugins_prueba/15_arrastre).

```python
@plugin.evento("puntero")
def al_puntero(doc, detalle):
    if detalle["tipo"] == "presionar":
        return es_mi_marca(detalle)      # True: el gesto es mío hasta soltar
```

| `tipo` | Cuándo |
|---|---|
| `mover` | El mouse pasa sin botones apretados |
| `presionar` | Se aprieta un botón. Devolver `True` acá es tomar el arrastre |
| `arrastrar` | Se mueve con un botón apretado |
| `soltar` | Se suelta; `clic` es `True` si casi no se movió |
| `doble_clic` | Doble clic |
| `rueda` | `pasos` dice cuánto giró (positivo, hacia adelante) |
| `cancelar` | Esc (o perder la ventana) a mitad de **tu** arrastre: dejá todo como estaba |

Del `presionar` que tomaste hasta soltar, solo tu plugin recibe `arrastrar`, `soltar` y `cancelar`. El `arrastrar` y el
`soltar` de un gesto que no tomaste solo se miran: ya es de OmniCAD.

| Clave del `detalle` | Qué trae |
|---|---|
| `donde` | `"vista"` o `"boceto"` |
| `boton` | `"izquierdo"`, `"derecho"`, `"medio"` o `None` |
| `mods` | Lista con `"ctrl"`, `"mayus"`, `"alt"` |
| `pixel` / `mm_por_pixel` | Posición en la vista y cuántos mm entran en un píxel (para tolerancias) |
| `rayo` | `[origen, dirección]` en mm: lo que hay bajo el mouse está sobre esa recta |
| `xy` / `punto` | Solo en el boceto: el punto en mm del boceto y en el espacio |

`tecla` trae `tecla` (`"Esc"`, `"A"`, `"Left"`…), `texto`, `mods`, `repetida` y `donde`. Con un arrastre tuyo en curso,
Esc no llega como tecla: llega como `cancelar`.

SDK 1.42: si hay una tarjeta de plugin abierta (una tarjeta de `@plugin.comando`), el `detalle` trae
`detalle["tarjeta"]`, y `tarjeta.escribir(campo=valor, …)` cambia esos campos como si la persona los escribiera: se
comprueban como en MCP y CLI (un campo que no existe, de solo lectura, oculto por `visible_si` (uno con `oculto: True` sí se escribe), en gris o de otro tipo lanza
`ValueError` con el motivo y no cambia nada) y la previa se recalcula una sola vez. `tarjeta.comando` es el tipo de la
operación y `tarjeta.valores` una copia de lo que tiene cada campo ahora. Desde SDK 1.76, `tarjeta.estado_previo` es el modelo **antes** del
paso de la tarjeta (capacidad `estado_previo_en_evento`): al editar un paso que ya existe, `doc.estado_final` trae también su
resultado y lo que le sigue, y un evento que mide el modelo (centros, bordes) lo mediría corrido; con el estado previo no. Sin
tarjeta abierta vale `None`. Aceptar o
cancelar la tarjeta la cierra como siempre (un solo paso de deshacer; Esc/Cancelar no deja nada). Escribir pide el
permiso «cambia» de un plugin aislado.

```python
@plugin.evento("puntero")
def al_puntero(doc, detalle):
    tarjeta = detalle.get("tarjeta")
    if detalle["tipo"] == "presionar" and tarjeta and tarjeta.comando == Losas.TIPO:
        tarjeta.escribir(celdas=[*tarjeta.valores["celdas"], celda_bajo(detalle["rayo"])])
        return True
```

Para probarlos sin mouse, `send_plugin_input` (MCP y CLI) manda esos mismos diccionarios, en orden. Con `card` arma una
tarjeta sin ventana: `{"command": "plugin_<ID>__<operación>", "values": {…}, "accept": false}`; los eventos la escriben,
la respuesta trae `card.values`, `card.preview` (SDK 1.72: los dibujos que la `vista` del plugin pintaría con esos valores, o
el error de esa función; capacidad `previa_en_prueba_de_agente`) y, con `accept: true`, la tarjeta se acepta (un solo paso de deshacer; sin `accept` el
diseño no cambia):

```bash
omnicad call send_plugin_input events='[{"tipo": "presionar", "rayo": [[0,0,100],[0,0,-1]]}, {"tecla": "Esc"}]'
```

Los manejadores corren con cada movimiento del mouse: que sean cortos.

## Formatos de archivo

SDK 1.9. Un formato propio entra en **Archivo › Abrir** y **Archivo › Exportar**, en **Archivo › Insertar archivo
de plugin…** (aparece solo si hay uno), y en `open_document`, `insert_file` y `export` por MCP y CLI.

```python
plugin = sdk.Plugin(2, sdk_minimo="1.9")
plugin.formato(".off", "Malla OFF", importar=leer_off, exportar=escribir_off)
```

- La extensión va en minúscula y con punto, y no puede ser una que OmniCAD ya use. Pasá `importar`, `exportar`
  o las dos.
- `importar(datos: bytes)` devuelve `(vértices, triángulos)` en mm (filas de 3), o una forma de OpenCascade o una
  lista de formas.
- Con la ventana abierta, `importar` corre en un **proceso aparte** (abrir, insertar y las mismas órdenes de un
  agente sobre ella): puede tardar sin trabar la ventana y **Cancelar** lo corta. Por eso no usa Qt ni variables que
  el plugin haya cambiado en la ventana; las preferencias se leen igual. Si allá `importar` falla,
  se vuelve a leer en la ventana y ahí sale el error. En la CLI y el MCP sin ventana, y si ese
  proceso no tiene el plugin, corre donde se lo llama.
- `exportar(cuerpos)` devuelve `bytes` o texto. Cada cuerpo trae `nombre`, `color` (0 a 1), `forma` (el B-rep, o
  `None` si es de malla) y `triangulos(deflexion=0.02)` → `(vértices, índices)`. Llegan los cuerpos visibles.
- El archivo que se abre es de otra persona: OmniCAD corta lo que pase de 512 MB y rechaza índices fuera de
  rango, números no finitos y formas inválidas. Si tu función lanza un error, se muestra y nada cambia; al exportar,
  el archivo anterior queda como estaba.
- Lo importado es una malla o un cuerpo nativo: el diseño se abre después aunque no esté el plugin.

Ejemplo completo: [`06_formato`](../../clon/tests/plugins_prueba/06_formato).

### Importar con nombres, colores, árbol e informe (SDK 1.57)

`importar` puede devolver un diccionario en vez de la malla o la forma (`sdk_minimo="1.57"`; capacidad
`importar_con_informe`):

```python
return {"cuerpos": [{"forma": caja, "nombre": "Tapa", "color": (1, 0, 0), "grupo": "Carcasa/Tapas"}],
        "informe": [{"severidad": "aviso", "mensaje": "Renglón 6 ilegible", "grupo": "Renglones"}]}
```

- Cada cuerpo lleva `forma` (obligatoria: forma de OpenCascade, malla o lista), `nombre`, `color` (r, g, b de 0 a 1) y
  `grupo`. Un `grupo` con barras («Carcasa/Tapas») arma el árbol de componentes: uno por nivel, cada uno dentro del
  anterior. Sin `grupo`, el cuerpo queda suelto. Hasta 2000 cuerpos, nombres de 80 letras y 8 niveles.
- El informe es una lista de `{"severidad": "error"|"aviso"|"info", "mensaje", "grupo"}` (hasta 500 renglones, mensajes
  de 300 letras). Un cuerpo con geometría inválida no tira la importación: se omite y queda en el informe.
- Se guarda dentro del paso (`informe` de la operación base): el diseño lo conserva al guardarlo y reabrirlo.
  En la ventana se abre solo si hay avisos o errores, agrupado y con los errores primero; trae **Copiar** y
  **Guardar…**. Con MCP o CLI: `insert_file` y `open_document` cuentan los renglones por severidad (`report`) y
  `get_import_report(step, format="json"|"text", save_to=…)` devuelve o guarda el informe entero.

### Exportar con opciones (SDK 1.57)

`plugin.formato(..., opciones_exportar={...})` (`sdk_minimo="1.57"`; capacidad `exportar_con_opciones`) declara hasta 6
opciones; `exportar(cuerpos, opciones)` las recibe ya revisadas, con sus valores por defecto:

```python
plugin.formato(".pzs", "Piezas", exportar=escribir, opciones_exportar={
    "unidades": {"etiqueta": "Unidades", "tipo": "opciones", "opciones": {"mm": "Milímetros", "cm": "Centímetros"}, "defecto": "mm"},
    "colores": {"etiqueta": "Con colores", "tipo": "casilla", "defecto": True}})
```

- Tipos: `casilla`, `entero` y `numero` (con `minimo` y `maximo`), `texto` (hasta 200 letras) y `opciones` (un
  diccionario clave → texto). La clave es como «unidades»; la etiqueta, de hasta 40 letras.
- En la ventana, **Exportar** abre una tarjeta con esas opciones (5 a la vista, el resto en «Más opciones») antes de
  escribir. Un agente las pasa en `export(options={...})`; una opción inventada o un valor que no sirve da
  `INVALID_ARGUMENTS` y no escribe nada. `list_plugins › formats › export_options` las lista.

Ejemplo completo: [`formato_con_informe`](../../clon/tests/plugins_prueba/formato_con_informe).

## Preferencias

```python
plugin.preferencia("decimales", "Decimales", 2, ayuda="Cifras después de la coma.")

valor = plugin.preferencias["decimales"]     # lo guardado o el valor por defecto
```

- Tipos: `bool`, `int`, `float` o `str` (el del valor por defecto), y desde el SDK 1.54 también secreto, lista y carpeta (abajo). Se guardan en `plugins_preferencias.json` de la
  carpeta de datos de OmniCAD.
- La persona las cambia en **Archivo › Administrar plugins › (elegir el plugin) › Preferencias…**; un agente con
  `get_plugin_settings` y `set_plugin_settings`.
- Úsalas en herramientas, paneles y eventos, **no** en `ejecutar` de una operación (rompería el recálculo).

### Secreto, lista y carpeta (SDK 1.54)

```python
plugin.preferencia("token", "Token del servicio", "", tipo="secreto")
plugin.preferencia("calidad", "Calidad", "media", tipo="lista", opciones=["baja", "media", "alta"])
plugin.preferencia("salida", "Carpeta de salida", "", tipo="carpeta")
```

Con `tipo` el valor por defecto sigue siendo un texto (`str`) y la preferencia se comporta distinto:

| `tipo` | La persona ve | Qué guarda |
|---|---|---|
| `"secreto"` | Un campo tapado (`••••`) | Un texto. Para el plugin es el valor entero (`plugin.preferencias["token"]`); en la ventana, en `get_plugin_settings` y en `list_plugins` **nunca** se muestra: sale `********` si hay uno guardado y `""` si no. Mandar `********` a `set_plugin_settings` lo deja igual; vacío lo borra. |
| `"lista"` | Un desplegable | Una de `opciones` (de 1 a 50 textos distintos, hasta 1000 caracteres cada uno; el valor por defecto es una de ellas). `get_plugin_settings` las da en `choices`. |
| `"carpeta"` | Un campo con «Examinar…» | El camino completo de una carpeta que exista (no uno relativo), o vacío (ninguna). El valor por defecto es vacío. Si la carpeta se borra después, el plugin vuelve a ver el vacío. |

`get_plugin_settings` da `type` = `secret`, `list` o `folder`. Un plugin que quiera correr también en una OmniCAD anterior
consulta `sdk.ofrece("preferencias_avanzadas")` y declara la preferencia común si no la tiene.
Límite: el secreto se guarda en texto plano, junto a las demás preferencias, en la carpeta de datos del usuario (no en el
llavero del sistema); no lo mandes por herramientas del plugin ni lo escribas en archivos.
Ejemplo: [`preferencias_avanzadas`](../../clon/tests/plugins_prueba/preferencias_avanzadas) (test: `test_p512_preferencias_avanzadas.py`).

## Datos dentro del archivo (SDK 1.16)

Un plugin puede guardar lo suyo dentro del `.omnicad`: en el diseño o en cada cuerpo. Pide `sdk_minimo="1.16"`.

```python
plugin.guardar_datos(sesion, {"obra": "Casa Pérez"})                              # en el diseño
plugin.guardar_datos(sesion, {"nota": "Pintar de azul"}, cuerpo=valores["pieza"])  # en un cuerpo (id o nombre)

nota = plugin.datos(sesion, valores["pieza"]).get("nota")                         # {} si no hay nada
```

- Siguen al guardar, reabrir, deshacer y rehacer, **aunque el plugin no esté**: abrir y volver a guardar no los toca.
- `guardar_datos` reemplaza todo lo de ese destino; `{}` lo borra. Cada cambio es un paso de deshacer.
- Entra lo que entra en JSON (texto, números, listas, dicts), hasta 1 MiB por destino. `datos` devuelve una copia.
- Cada plugin tiene su propio lugar (su ID). No es una barrera de seguridad ni un lugar para secretos: el archivo se
  comparte tal cual.
- Se guarda desde herramientas y acciones, **no** en `ejecutar`. SDK 1.82: `plugin.datos` y `plugin.guardar_datos` aceptan
  también el documento que recibe un evento (`plugin.guardar_datos(doc, {...})`; ahí `cuerpo` es el id de un cuerpo que
  existe: otro texto o un id inventado falla con un error claro). **Con el documento solo se guarda al terminar un gesto:
  desde `puntero` y `tecla`** (el «soltar» de un trazo, p. ej. el plugin de fábrica Anotaciones), con un paso de deshacer
  por guardado. Desde cualquier otro evento (`paso_agregado`, `documento_abierto`, `cambio_deshecho`…) falla con
  `ValueError`: ahí el guardado sumaría un paso de deshacer de más, dejaría el archivo recién abierto como modificado o
  perdería el rehacer. Solo cuenta mientras corre ese manejador: una acción que guarda (`sesion.doc`) vale siempre. No lo
  hagas en cada `arrastrar`: sería un paso por movimiento.
- Límite conocido (plugin aislado): un «soltar» que tarda más de 0,25 s se guarda tarde y el paso puede fundirse con el de
  la herramienta o acción siguiente; si esa falla, el guardado se deshace con ella. Si justo entonces corre el manejador
  de otro evento (`cambio_deshecho`, `documento_abierto`…), el guardado tardío se rechaza (queda en el log) y el trazo no
  se guarda. Guardá rápido: lo pesado, antes.
- Los datos van con el id del cuerpo: se mantienen si el cuerpo se modifica; una copia o un patrón no los hereda y
  insertar o derivar en otro diseño no los lleva.
- Un agente los lee y escribe con `get_plugin_data` y `set_plugin_data`, también sin el plugin instalado.

Ejemplo completo: [`12_datos`](../../clon/tests/plugins_prueba/12_datos).

### Cambiar lo que guardás sin romper los archivos viejos (SDK 1.59)

Cuando tu plugin cambia la forma de sus datos (renombra una clave, suma un campo), los archivos ya guardados traen la
forma vieja. Ponele un número de formato y una migración por cada cambio. Pide `sdk_minimo="1.59"`.

```python
plugin.datos_version(3)                       # el formato con que guarda hoy (sin declararlo, es el 1)

@plugin.migrar_datos(1, 2)
def de_1_a_2(datos, cuerpo):                  # `cuerpo` es None en los datos del diseño, o el id de la pieza
    return {"texto": datos.get("nota", "")}   # devuelve el dict nuevo

@plugin.migrar_datos(2, 3)
def de_2_a_3(datos, cuerpo):
    return {**datos, "donde": "documento" if cuerpo is None else cuerpo}
```

- El número se guarda en el archivo junto a los datos; un archivo **sin número se lee como formato 1**.
- Al abrir un archivo con datos de un formato más viejo, OmniCAD corre las migraciones encadenadas (1→2→3) sobre el
  diseño y sobre cada cuerpo, **antes** del evento `documento_abierto`, y todo queda en **un solo paso de deshacer**. El
  archivo queda modificado: al guardar se escribe el número nuevo.
- Una migración recibe una copia y devuelve el dict nuevo (hasta 1 MiB). Si una falla, **no se cambia nada** y el
  plugin sigue viendo los datos viejos: `migrate_plugin_data` dice por qué.
- Hay que cubrir cada formato desde el 1 hasta `datos_version` (se admiten saltos: `migrar_datos(1, 3)`) y ninguna puede
  pasarse de él, o el plugin no carga y `list_plugins` dice cuál falta.
- Un archivo con datos de un formato **más nuevo** que el del plugin no se toca, y `guardar_datos` se niega a escribir
  encima (te avisa: actualizá el plugin).
- Al abrir, la persona ve un aviso de 1 renglón en la barra (datos pasados de formato, plugin más viejo que el archivo o
  migración que falló) y un agente lo recibe en `avisos` de `open_document`.
- `guardar_datos` anota solo el formato actual; antes pasa lo viejo que hubiera, así nunca quedan dos formatos mezclados.
- Un agente: `get_plugin_data` devuelve `version` (la del archivo) y `current_version` (la del plugin cargado);
  `migrate_plugin_data` migra a mano (sirve si activás el plugin con el archivo ya abierto). Sin el plugin cargado los
  datos viejos quedan tal cual.
- Plugins en un proceso aparte: las migraciones viajan con el plugin; no se probaron con uno aislado.
- Para saber si esta OmniCAD lo tiene: `sdk.ofrece("datos_con_formato")`.

Ejemplo: [`formato_de_datos`](../../clon/tests/plugins_prueba/formato_de_datos) (test: `test_p519_formato_datos.py`).

## Probar mientras lo hacés

No hace falta cerrar OmniCAD para ver un cambio (SDK 1.13). La recarga vuelve a leer el código del plugin, cambia sus
comandos, menús y botones y recalcula sus pasos en todas las pestañas.

- **Con el `.whl` instalado:** armalo otra vez y en Archivo › Administrar plugins elegí el plugin › **Actualizar…**. Queda
  activado y corriendo.
- **Más rápido, sin empaquetar:** instalá tu carpeta en el entorno de OmniCAD con `pip install -e /ruta/a/mi_plugin`
  (⚠ un plugin que llega por pip corre dentro de OmniCAD, sin proceso aparte, sin hash ni permisos: solo de gente de confianza; el `.whl` sí corre aislado)
  y arrancá con la variable `OMNICAD_PLUGINS=<ID>` (varios, separados por comas). Con la variable puesta, Archivo ›
  Plugins queda de solo lectura. Después de cada cambio: **Recargar plugin** en esa ventana, o la herramienta
  `reload_plugin(plugin="<ID>")` (MCP; con la ventana conectada, también la actualiza).
- **CLI:** cada `omnicad call` ya lee el código nuevo. Dentro de un `omnicad batch`, usá el paso `reload_plugin`.
- Si el código nuevo no carga, **queda andando la versión de antes** y el mensaje dice qué falló. Con
  **Actualizar…** tampoco se pierde el `.whl` anterior.
- Cerrá antes la tarjeta o el boceto que tengas abierto. No se recarga desde `execute_code` ni desde una acción.
- No se recarga: las bibliotecas que importa el plugin (solo sus módulos), ni se paran los hilos que haya abierto.
  Para **quitar o desactivar** un plugin sí hay que reiniciar. Un `.omplugin` nativo corre afuera: no lo necesita.
- `omnicad call list_plugins` dice qué cargó y, si no cargó, el motivo exacto (qué campo, qué tipo, qué versión).
- `omnicad call check_plugin_package path=dist/<archivo>.whl` revisa el paquete sin ejecutar su código. Si encuentra
  una importación pesada fuera de una función, avisa con el archivo y la línea. Al instalar, podés verlos en
  «Mostrar los detalles…» antes de confirmar.
- Un test con pytest: copiá el patrón de `clon/tests/test_sdk_ejemplos.py` (empaqueta, instala en una carpeta
  temporal, activa y llama `run_operation`). Comprobá un número (volumen, caja envolvente) y `geo.es_valida`.

### Probar un plugin sin escribir tests (SDK 1.51)

`omnicad plugin-test <plugin.whl o carpeta> <casos.json>` carga el plugin en una carpeta de datos **temporal** (no toca lo
que tenés instalado ni autorizado), corre cada caso en una sesión nueva y compara. Sale 0 si todo cumple, 1 si falló un
caso. `omnicad plugin-check <archivo.whl>` es la misma revisión de `check_plugin_package`. Para agentes: `test_plugin`.

```json
{"cases": [
  {"name": "bisagra de 5 mm",
   "setup": [{"call": "create_box", "args": {"length": 10, "width": 10, "height": 10}}],
   "tool": "armar", "args": {"espesor": "5 mm"},
   "expect": {"volume": 8000, "bbox": [82, 20, 5], "tolerance": 0.001}},
  {"name": "espesor inválido", "tool": "armar", "args": {"espesor": "mucho"}, "expect": {"error_kind": "INVALID_ARGUMENTS"}}]}
```

- `tool` es una herramienta o acción del plugin, sin el prefijo `plugin_<id>__`; en vez de `tool`, `operation` crea un paso
  de su timeline (`args` son sus parámetros). `setup` (opcional) son herramientas de OmniCAD que corren antes.
- `expect`: `ok` (por defecto true; con `error_kind`, false), `error_kind`, `result` (un subconjunto de lo que devuelve),
  `volume` (mm³) y `bbox` (tamaño en mm) del diseño al terminar, con `tolerance` relativa (por defecto 0,001).
- **Rutas relativas** (campos «archivo» del plugin y herramientas de OmniCAD como `save_document`): son contra la carpeta
  del archivo de casos, no contra la carpeta desde donde corrés el comando.
- **`--strict`** falla si una herramienta, acción u operación del plugin no tiene ningún caso: para CI, así un plugin que
  crece no queda sin probar. Sin él, lo que falta se lista como «sin caso».
- **Permisos:** se aprueba lo que el código declara; con `"permissions": ["lee"]` en el JSON se prueba con menos. «archivos»,
  «red» y «programas» **no se dan solos** (aparecen en `denied`): en la CLI se piden con `--allow`; `test_plugin` nunca los da.
- Ejemplo completo: [`05_accion/casos.json`](../../clon/tests/plugins_prueba/05_accion/casos.json).

### Capacidades opcionales: degradarse en vez de no cargar (SDK 1.51)

`sdk_minimo` es todo o nada: si falta, el plugin no carga. Si algo te sirve pero no es imprescindible, consultalo:

```python
if sdk.ofrece("paneles_vivos"):
    ...  # el panel con botones
else:
    ...  # el panel de solo lectura de siempre
```

`sdk.ofrece(nombre)` da `True` si esta OmniCAD tiene la capacidad y `False` si no la tiene o no la conoce (así un plugin nuevo
corre en una OmniCAD vieja). `sdk.capacidades()` las lista todas; `omnicad call get_plugin_capabilities` también, con la versión
del SDK. Las capacidades y la versión en la que nació cada una están en `sdk.CAPACIDADES`.

## Tarjetas con pasos y tarjetas encadenadas (SDK 1.55)

**Pasos de asistente.** Una tarjeta con más de 5 campos los reparte en pasos: ponele `"paso": "Medidas"` a cada campo
(el texto es el nombre, de 1 a 30 letras). La tarjeta muestra un selector «1. Medidas / 2. Tapa» con **5 campos a la vista
por paso** y el resto en «Más opciones»: los 5 visibles no se suben. Sin pasos el tope sigue en 15 campos; con pasos son
hasta 4 pasos y 15 campos por paso (60). Si un campo lleva paso, todos los visibles lo llevan; los `oculto` no.

```python
@plugin.comando(Cajita, [
    ("ancho", "Ancho", "longitud", {"paso": "Medidas"}),
    ("pared", "Pared", "longitud", {"paso": "Medidas"}),
    ("con_tapa", "Agregar tapa", "casilla", {"paso": "Tapa"}),
    ("holgura", "Holgura", "longitud", {"paso": "Tapa", "visible_si": {"con_tapa": True}}),
], siguiente=TapaDeCajita)
```

**Encadenar.** `siguiente=` (la clase, su `TIPO` o su nombre corto) abre otro comando del mismo plugin al aceptar el
primero, con los valores que comparten clave y tipo ya cargados (los de selección no se arrastran). Esc o Cancelar en el
segundo corta la cadena. Sin ciclos: un comando no puede llevarse a sí mismo de vuelta.

- **Manifiesto nativo:** el campo lleva `"step"` y el comando `"next"` (el nombre de otro comando del paquete).
- **MCP y CLI** no tienen pasos ni cadena: mandan todos los campos juntos, como siempre. `describe_plugin_card(command=...)`
  devuelve la tarjeta tal como la ve la persona (campos, pasos, cuántos se ven por paso y el `next`); `send_plugin_input`
  incluye `next` en `card`.
- Declará `sdk_minimo="1.55"` (`sdk.ofrece("pasos_de_tarjeta")` y `sdk.ofrece("tarjetas_encadenadas")` para degradarte).
- Ejemplo: `clon/tests/plugins_prueba/pasos` (test: `test_p510_pasos.py`).

## Cada plugin .whl corre en su propio proceso (P-516, API 2)

Un plugin `.whl` ya no corre dentro de OmniCAD: arranca en un proceso aparte (Python normal, con prioridad baja, tope de
memoria, CPU y procesos, y muere cuando se cierra OmniCAD). Si se cae o se cuelga, OmniCAD sigue y lo relanza (hasta tres veces seguidas sin que responda bien; después hay que recargarlo en Archivo › Administrar plugins).
Para el plugin todo se ve igual: `sesion`, `estado` y `ctx` son referencias, no los objetos vivos, y las herramientas,
operaciones, paneles y asas siguen siendo las mismas. Solo cambia `Plugin(2, …)` (la API pasó de 1 a 2).

**Qué puede hacer** lo decide la persona al tildar el plugin en Archivo › Administrar plugins: se aprueban los permisos que su código
declara (`lee`, `cambia`, `datos`, `eventos`, `archivos`; `sdk.llamar(...)` cuenta como `cambia`). La aprobación queda atada
al hash de la rueda: si la rueda cambia (actualizar con más permisos, reemplazarla a mano) deja de valer y el plugin no
carga hasta que la persona lo apruebe de nuevo con el botón «Aprobar…» de su tarjeta. «Actualizar…» desde la ventana mantiene la aprobación solo
si la rueda nueva no pide permisos de más. `execute_code` nunca se abre a un plugin. Un agente solo puede mirar
(`get_plugin_permissions`); no hay herramienta que apruebe.

**Lo que además cierra el sistema operativo (P-521, Windows):** el proceso del plugin nace dentro del mismo aislamiento
(AppContainer de privilegios reducidos) que los motores nativos: **sin red** (ni siquiera a servicios de tu propia PC),
**sin lanzar otros programas** y **sin leer ni escribir tus archivos**: solo ve el intérprete, el código de OmniCAD, su
propia rueda y una carpeta de trabajo suya (`plugins_trabajo/<id>` en la carpeta de datos; su `cwd`). Los permisos
«red» y «programas» que apruebes abren justo eso y nada más; «archivos» sigue siendo lo que OmniCAD le deja hacer con tus
archivos (exportar, importar), siempre a través de OmniCAD. Un plugin que lee o escribe tus archivos por su cuenta
(`open(...)`) ya no puede: usá `sesion` o `sdk.llamar`. **Una excepción (B-1220; en Linux, B-2109):** el archivo que elegís vos en un campo «archivo» de la tarjeta de una acción (abrir, varios o guardar) sí lo puede leer o escribir el plugin, ese archivo y no su carpeta; si es nuevo, OmniCAD lo crea vacío antes y lo borra si la acción falla. Ese permiso no se retira: queda abierto solo a ese plugin (en Windows, en los permisos del archivo; en Linux se anota y se le monta en su aislamiento, y pide el núcleo 5.12 o más nuevo). Una ruta que un plugin pasa a la acción de otro no le abre nada: tiene que elegirla la persona para ese. Todavía no vale para carpetas ni para un paso del timeline. `omnicad call get_plugin_permissions plugin=<id>` muestra el
`confinement` real de ese proceso (`enforced` cerrado, `allowed` aprobado, `not_enforced` esta máquina no puede cerrarlo).
Si Windows no puede crear el aislamiento, el plugin carga igual pero sin él y la tarjeta y esa herramienta lo dicen:
nunca se afirma un confinamiento que no hay. Un hijo que no arranca dentro del aislamiento no se reintenta sin él: si Windows
sí aísla y falla el arranque de un plugin (permisos, un archivo donde va su carpeta temporal), ese plugin no se lanza y el
aviso dice qué carpeta revisar. En
Linux: el plugin corre en el mismo aislamiento de los motores (sin red, sin programas, solo ve el intérprete, el
código de OmniCAD, su rueda y su carpeta de trabajo), pero el filtro es de todo o nada: si aprobás «red» o «programas»,
corre sin aislamiento y la herramienta lo dice (`backend: none`, «archivos» `not_enforced`). Si el sistema no deja crear
el aislamiento (AppArmor), corre sin él, con aviso. macOS: sin aislamiento todavía (no hay equipo para probarlo) y se dice.
**Que se vea (B-1630):** la tarjeta de cada plugin instalado como .whl dice «⚠ Sin aislamiento: <motivo>» cuando esta máquina no lo
confina (Linux sin espacios de usuario o con el intérprete que no arranca adentro, Windows con solo el Job Object, macOS), o «⚠ No
arranca: <motivo>» si la carpeta de datos no deja crear su carpeta de trabajo (sin permiso, sin disco, sin permisos de archivo); el
arreglo, si se sabe, al pasar el mouse. Al tocar Aceptar para activar uno que pide red o programas en una máquina que no aísla,
OmniCAD pregunta antes (por defecto «No»), porque aprobar o no esos permisos no cambia nada ahí. Lo mismo, para agentes:
`get_plugin_isolation_status` (`isolated`: true / false / null si no se pudo probar, `reason`, `detail`, `blocked`). Si falta disco
o memoria para PROBAR el aislamiento (no es «no puede aislar»), ni el estado ni el sondeo lo guardan ni sueltan a nadie: el estado
dice `available: false` con la causa y se vuelve a probar en la próxima.

**Costos:** cada plugin vivo ocupa ~200 MB de memoria (bastante menos si no usa `geo`: el proceso no importa OpenCascade). Desde la segunda vez que abrís OmniCAD los plugins se registran desde su manifiesto guardado (una carpeta `manifiestos/` en los datos de OmniCAD, atada al hash de la rueda y a la versión del SDK) y **su proceso arranca recién en el primer uso**: 23 plugins de prueba cargan en ~0,1 s en vez de ~3,9 s, y el primer uso de cada uno tarda ~0,3 s (~1 s si usa `geo`). Los plugins con eventos o vistas arrancan en segundo plano y una vista muestra su último dibujo mientras tanto. Si el manifiesto guardado no coincide con lo que dice el plugin al arrancar (raro: la rueda cambió por fuera), el plugin avisa una vez «cambió desde que OmniCAD lo cargó: recargalo» y el siguiente arranque ya carga sin atajo.
Una cara o arista de un cuerpo que ya viajó al plugin vuelve como esa misma cara o arista; una forma que el plugin
arma de cero llega como copia.

## Actualizar, desactivar y eliminar

**Actualizar…** (mismo ID) anda con el plugin activado: lo recarga en el momento. Las otras sesiones de CLI o
MCP abiertas siguen con el código viejo hasta que llamen `reload_plugin`. Para **Eliminar…**: guardá tus
diseños, cerrá las otras sesiones, desmarcá el plugin, Aceptar, reiniciá y elegilo. Los diseños que usan sus operaciones abren con esos pasos congelados mientras falte el plugin. Instalar, activar, actualizar y
eliminar una rueda `.whl` son decisiones de la persona: no hay herramientas MCP ni CLI para eso, a propósito.

Los plugins nativos `.omplugin` (motores de Windows o Linux que corren fuera de OmniCAD, P-268) se instalan, actualizan y
quitan en la misma ventana o con `install_native_plugin`, `update_native_plugin` y `uninstall_native_plugin`. Ninguna
herramienta los autoriza: quedan inactivos hasta que la persona revisa sus permisos, licencias y límites y los autoriza
en Archivo › Administrar plugins. Cada versión nueva pide autorizar de nuevo; la configuración se conserva. Instalar y actualizar por
herramienta exigen el `sha256` que devuelve `check_plugin_package` (o `download_plugin`) sobre ese mismo archivo: se compara
con la copia que se guarda, así que si el archivo cambió entre revisarlo e instalarlo (`PACKAGE_CHANGED`) no se instala nada.

## Motor externo (SDK 1.15)

La tarjeta, las flechas y el paso del timeline se declaran en Python, como siempre. El cálculo lo hace un motor
nativo (`.omplugin`, más abajo), escrito en cualquier lenguaje. Ejemplo completo, en Python y en Rust:
[`11_motor_externo`](../../clon/tests/plugins_prueba/11_motor_externo).

```python
from omnicad import sdk

plugin = sdk.Plugin(2, sdk_minimo="1.15")


class Torcer(sdk.OperacionMotor):
    TIPO = "plugin_torsion__extrusion_v1"
    PARAMS = {"caras": [], "giro": "90 deg"}
    EXPRESIONES = ("giro",)
    MOTOR = ("motor_torsion", "calcular")     # id del .omplugin y su tarea


plugin.comando(Torcer, [("caras", "Caras", "caras_planas"), ("giro", "Giro", "angulo")],
               icono="extruir", ayuda="Extruye las caras girándolas")
```

La clase no escribe `ejecutar` ni `dependencias`: las pone la base.

### El protocolo

La tarea del motor declara un puerto de entrada `pedido` (json, `"source": "file"`, formato 3 o mayor) y uno de salida
`resultado` (brep, step, stl o 3mf), y el paquete pide el permiso `aplicar_resultados`. El pedido:

```json
{"protocolo": 1, "operacion": "plugin_torsion__extrusion_v1",
 "valores": {"giro": 90.0, "caras": [{"tipo": "cara", "plano": {"origen": [0, 0, 5], "normal": [0, 0, 1], "x": [1, 0, 0]},
                                      "vertices": [[0, 0, 5], [20, 0, 5], [0, 20, 5]], "triangulos": [[0, 1, 2]]}]}}
```

- Un valor por campo de la tarjeta que esté a la vista. Longitudes en mm y ángulos en grados, ya evaluados; casilla,
  entero, texto, opciones, color y deslizador, tal cual.
- Cada selección es geometría simple (nunca objetos de OmniCAD): `tipo`; `plano` si es plana; `punto` si lo tiene;
  `eje` en campos `eje`; `polilineas` en aristas y curvas de boceto; `vertices` y `triangulos` en caras, perfiles y
  cuerpos (malla a 0,02 mm de la geometría exacta). Los triángulos de una cara plana van en sentido antihorario vistos
  desde su `normal`.
- Un campo en plural manda una lista; uno `opcional` sin elegir no viaja. Los campos `archivo` no se admiten: el motor
  corre aislado.
- **Caras y curvas exactas** (SDK 1.26, `sdk_minimo="1.26"`): además de los triángulos, la tarea puede declarar otro
  puerto de entrada, `brep` o `step`, con el **nombre del campo de selección**. La base escribe ahí un compuesto con la
  geometría exacta de lo elegido. El paquete pide el permiso `solidos` (`brep`, además, manifiesto formato 4 o mayor).

  ```json
  "inputs": {"pedido": {"format": "json", "label": "Pedido", "source": "file"},
             "caras": {"format": "brep", "label": "Caras", "required": false}},
  "command": ["calcular", "{pedido}", "{resultado}", "{caras}"]
  ```
  - En `brep`, el hijo número *i* del compuesto es el elegido número *i* de `valores["caras"]` (siempre un compuesto,
    aunque haya uno solo). La orientación de cada cara es la de la geometría; la normal que vale es la de `plano`.
  - En `step` llega la misma geometría, pero STEP la reagrupa (una cara suelta llega como cáscara): si necesitás saber
    cuál es cuál, pedí `brep`.
  - El archivo no llega, y su marcador se saca del comando, si el campo está oculto, es opcional y quedó vacío, o si
    algo elegido es una malla o no tiene forma (un plano o eje de construcción). Con `"required": false` el motor sigue
    con los triángulos: poné el marcador al final. Sin él (el puerto es obligatorio), el paso falla.
  - El puerto se llama igual que el campo: minúsculas, números y `_`, y no puede ser `entrada`, `salida` ni el nombre
    de un argumento.
- **Vista previa rápida** (SDK 1.27, `sdk_minimo="1.27"`): con `PREVIA_APROXIMADA = True` en la clase, la vista previa
  de la tarjeta (al arrastrar una flecha o tipear un valor) agrega `"previa": true` al pedido. El motor puede calcular
  más grueso (menos capas, malla más gruesa) y contestar antes; sigue devolviendo el mismo tipo de resultado (con
  Unir, Cortar o Intersecar, un sólido). Aceptar y reconstruir no mandan la clave y piden siempre lo exacto. Un motor
  que no la conoce la ignora. Si la previa aproximada falla, OmniCAD calcula la exacta.
- El motor escribe la geometría en `resultado`. STL y 3MF entran como cuerpo de malla; BREP y STEP, como sólido o
  superficie.
- **Nuevo / Unir / Cortar / Intersecar** (SDK 1.25, `sdk_minimo="1.25"`): declará el campo `operacion` y, si querés
  que la persona elija sobre qué, `objetivos`. La base hace la booleana con el sólido del motor (tiene que ser BREP o
  STEP): sin `objetivos` elegidos, sobre los cuerpos que toque. Esos dos campos no viajan en el pedido.

  ```python
  PARAMS = {..., "operacion": "nuevo", "objetivos": []}

  ("operacion", "Operación", "opciones",
   {"opciones": {"nuevo": "Cuerpo nuevo", "unir": "Unir", "cortar": "Cortar", "intersecar": "Intersecar"}}),
  ("objetivos", "Cuerpos", "cuerpos",
   {"opcional": True, "visible_si": {"operacion": ("unir", "cortar", "intersecar")}}),
  ```
- Para fallar: escribí `ERROR <mensaje>` en la salida y terminá con código distinto de 0 (es lo que ve la persona).
  `AVISO <mensaje>` marca el paso en amarillo.

### Un solo paquete: la tarjeta en el manifiesto (SDK 1.30)

Sin escribir Python: el `.omplugin` trae su tarjeta y sus asas como datos, en la clave `commands` del manifiesto, y
OmniCAD arma la operación. Se instala y se autoriza **una sola vez** (Archivo › Administrar plugins), sin `.whl`; la tarjeta
aparece en el acto y en cada arranque. Rige el mismo formato de manifiesto de siempre (3 o mayor, por el pedido json):
`commands` es una clave opcional más, y el paquete pide el permiso `aplicar_resultados`.

```json
"commands": {"extrusion_v1": {
  "title": "Extrusión torcida", "task": "calcular", "help": "Extruye girando: calcula un motor externo.",
  "icon": "extruir", "tab": "SÓLIDO", "group": "CREAR", "context": ["perfil"], "approximate_preview": false,
  "fields": [
    {"key": "caras", "label": "Caras", "type": ["perfiles", "caras_planas"], "help": "Perfiles o caras planas."},
    {"key": "altura", "label": "Altura", "type": "longitud", "default": "30 mm",
     "handle": {"type": "Flecha", "anchor": "caras"}},
    {"key": "giro", "label": "Giro", "type": "angulo", "default": "90 deg",
     "handle": {"type": "Angulo", "anchor": "caras", "min": -720, "max": 720}}]}}
```

- El comando lleva `title`, `task` (una tarea del paquete con `pedido` y `resultado`, como arriba), `help` y `fields`
  (de 1 a 15, o hasta 60 con `step`, SDK 1.55); son opcionales `icon`, `tab` y `group` (juntos), `context`, `next` (la tarjeta que se abre
  al aceptar, SDK 1.55) y `approximate_preview` (`PREVIA_APROXIMADA`).
  Hasta 10 comandos; su operación se llama `plugin_<id del paquete>__<nombre del comando>`.
- Cada campo lleva `key`, `label` y `type` (los mismos tipos de la tarjeta; una lista de nombres para varios a la vez;
  sin `archivo` ni `calculado`). Todo campo que no es de selección lleva `default`; los de selección empiezan vacíos.
  Opcionales: `help`, `options`, `min`, `max`, `decimals`, `optional`, `expand`, `list`, `visible_if`, `enabled_if` y
  `reason`, con el mismo sentido que los extras de la tarjeta de Python (`visible_si`, `habilitado_si`…).
- `handle` es un asa o una lista de hasta 5: `type` (`Flecha`, `AsaRadial`, `Angulo`, `AnilloAngulo` o `CajaValor`) y
  `anchor` (un campo de selección de la tarjeta o un punto `[x, y, z]`); según el tipo, `direction`, `axis`, `start`,
  `factor`, `min` y `max`. Las asas propias (`AsaPropia`) llevan código: quedan para la tarjeta en Python.
- Al instalar se valida todo lo que valida el cargador de plugins (tipos, valores por defecto, asas, ubicación en la
  cinta): un error dice qué campo corregir y el paquete no se instala. Si se cambia la tarjeta de un paquete ya
  autorizado, hay que actualizarlo y autorizar la versión nueva, como siempre.

El motor corre con el aislamiento y los topes de los plugins nativos, y hace falta instalar y autorizar el `.omplugin`
(motor, y tarjeta si la trae) y, si la tarjeta es de Python, también el `.whl`. Con la ventana abierta, la previa, Aceptar y el recálculo van a
un proceso aparte: la app no se traba. Por MCP y CLI se usa con `run_operation`, como cualquier operación. Cada cálculo
lanza el motor de nuevo: en la PC de desarrollo, unos 0,7 s con Rust y 1 s con Python. Si se actualiza el
`.omplugin`, los pasos ya calculados del documento abierto se rehacen con «Calcular todo».

## Plugins nativos: motores de Windows y Linux

Ejemplo completo, con fuentes y pasos para compilarlo sin red: [`motor_nativo`](../../clon/tests/plugins_prueba/motor_nativo)
(un motor en Rust que usa su propia biblioteca, DLL en Windows o `.so` en Linux, lee un recurso y la configuración,
y escala una malla STL).

**El paquete `.omplugin`.** Es un ZIP con `manifest.json` en la raíz y el resto de los archivos. Todo funciona sin red:
OmniCAD no descarga nada al instalar ni al correr, y el ejemplo se compila con `cargo build --release --offline`.

| Clave del manifiesto | Qué lleva |
|---|---|
| `format`, `id`, `version` | `1` (anterior), `2` (puertos con nombre), `3` (datos), `4` (formatos científicos), `5` (autopruebas), `6` (firma obligatoria) o `7` (GPU opcional, firmado), ID y `x.y.z` |
| `platform` | `win-amd64` (EXE de Windows de 64 bits) o `linux-x64` (ELF x86-64). Un paquete de otra plataforma se rechaza con un aviso; en macOS no corre ninguno |
| `compat` | `{"omnicad": ">=0.4", "sdk": "2"}`: versión mínima de OmniCAD y del SDK. Si no alcanza, no se instala |
| `permissions` | Lista de: `motores` (correr el motor), `solidos` (STEP), `mallas` (STL), `aplicar_resultados` (agregar al documento), `datos`, `parametros` y desde formato 7 `gpu` (aceleración opcional) |
| `files` | El SHA-256 de cada archivo del ZIP. Un archivo de más, de menos o cambiado: no se instala |
| `engines` | `{"nombre": "engines/x.exe"}` en Windows, `{"nombre": "engines/x"}` en Linux (se revisa que sea un ELF x86-64; el bit de ejecución lo pone OmniCAD al instalar) |
| `tasks` | Hasta 50: motor, título, plantilla `command`, `input`/`output` (1) o `inputs`/`outputs` (2), `args` tipados y `limits` |
| `resources`, `config` | Archivos de datos del paquete; configuración de tipos simples, sin rutas absolutas |
| `licenses` | Por componente: `spdx` y el archivo de avisos incluido (`LICENSES/…`); se muestran antes de autorizar |

**Límites del paquete.** Hasta 2 GiB comprimido, 4 GiB descomprimido, 8192 archivos y una expansión de 100 a 1. Se
copia, revisa y extrae de a bloques de 1 MiB (un paquete de 17 MiB o de 40 MiB usa ~4 MiB de memoria). Se rechazan rutas
con `..`, absolutas, con `\`, nombres reservados de Windows, dos nombres que solo difieren en mayúsculas, enlaces y
archivos cifrados. Los `limits` de cada tarea (`seconds`, `memory_mb`, `disk_mb`) se recortan a 3600 s, 4096 MB y
4096 MB: nunca más que eso.

**Ciclo de vida.** Instalar → inactivo → la persona revisa y **Autoriza** → se pueden correr tareas. Actualizar instala
la versión nueva al lado y recién entonces cambia: si algo falla queda la anterior, y la nueva pide autorizar otra vez.
Desinstalar borra la versión y su autorización.

**Cómo corre una tarea.** OmniCAD arma la línea de comandos con la plantilla `command` del manifiesto (sin shell; los
argumentos son tipados y se validan antes). Para ejecutar exige aislamiento real de archivos y red además de los límites (en Windows, con un modo de reserva: ver «Windows»).
En Linux usa espacios de nombres y cgroup v2 (`systemd-run --user --scope`, con prioridad baja):

| Qué ve el motor | Dónde |
|---|---|
| Su carpeta actual | `/trabajo`: carpeta propia, que se borra si falla, se cancela o pasa un tope |
| `config.json` | En la carpeta actual: la configuración del plugin |
| Sus recursos y bibliotecas | `/paquete`, versión de solo lectura (`engines/`, `resources/`…), junto al motor |
| Entorno | `PATH` = carpeta del motor, `HOME` y `TMPDIR` = `/trabajo`, `LANG=C.UTF-8`; sin variables personales |
| Progreso | Líneas `PROGRESO n` (0 a 100) en su salida; del resto se guardan los últimos 64 KB |

**Qué impone OmniCAD.** El sistema operativo corta por memoria, tiempo de CPU y cantidad de procesos, impide que un
hijo se escape del trabajo y mata todo si OmniCAD se cierra o se cae. OmniCAD corta además por tiempo real y por el
tamaño de la carpeta del trabajo, y cancela cuando la persona lo pide. Si no puede poner un control, no lanza el motor.
En Linux hace falta systemd con la sesión del usuario (`systemctl --user` andando) y un núcleo 5.14 o más nuevo;
OmniCAD lee los archivos del grupo para confirmar cada tope antes de que el motor corra una sola instrucción.
Sin esos controles la tarea no arranca y lo dice en un renglón; nunca corre sin topes.

**Aislamiento obligatorio (P-271).** Linux x86-64, usuario común: requiere util-linux del sistema
(`/usr/bin/unshare`), espacios de nombres de usuario/montaje/PID/IPC/UTS/red/cgroup, seccomp y
los controles de systemd de arriba. No se instala nada nuevo. El lanzador crea una raíz de solo
lectura y monta la versión (verificada por SHA-256, sin extras ni enlaces) y el trabajo
(escritura allí, sin ejecución desde allí). Solo ve bibliotecas de sistema en
`/lib/x86_64-linux-gnu`, `/usr/lib/x86_64-linux-gnu`, `/lib64`, y `/dev/null`;
`/proc` solo si puede montarse con PID aislado y subset=pid, si no se omite.
No monta carpetas personales, /etc, /run ni /sys. Sin capacidades, sin sockets y con
lista positiva de llamadas al núcleo; los hijos heredan el control. Los argumentos de puertos
se traducen a /trabajo. No todas las bibliotecas o programas son compatibles con esta ABI
y lista; si falla un control, no hay motor ni reserva sin aislamiento.

`get_native_isolation_status()` (MCP) y `omnicad plugin-isolation [--json]` muestran
platform, available, backend, reason y notice. La CLI sale 0 si disponible, 1 si no.
Se comprueba una vez por sesión con un programa de confianza y los mismos controles;
cada lanzamiento aplica los controles de nuevo. No se ejecuta ningún plugin al inspeccionar.
La prueba inicial puede esperar al scope de systemd. Si cambian los controles, reiniciá
OmniCAD; en Linux nunca se recurre a ejecución sin aislamiento.

**Windows (P-290).** El motor nace dentro de un AppContainer de privilegios reducidos (LPAC) con un perfil
propio de cada plugin (`OmniCAD.Nativo.<id>`): sin capacidades de red ni excepciones de loopback, sin acceso a
Documentos, Escritorio ni al resto del disco. Solo lee la versión instalada (leer y ejecutar) y escribe en su
carpeta de trabajo, donde también va su TEMP (`Packages\omnicad.nativo.<id>\AC\Temp`, que cuenta para el tope de
disco). Hereda solo la tubería de salida y una entrada vacía. El proceso nace suspendido: OmniCAD comprueba su
token (AppContainer, LPAC, SID del perfil y capacidades exactas) y lo mete en el Job Object antes de reanudarlo;
los hijos nacen con el mismo token y el Job sigue poniendo los topes de CPU, memoria y procesos; el tiempo real y el disco los vigila OmniCAD.
Un CPython incluido (P-277) recibe además la capacidad `registryRead`, sin la cual su DLL no inicia en LPAC; es la
única capacidad que se concede. Un EXE que necesite el registro u otros servicios de Windows (p. ej.
`hostname.exe`) no corre en este aislamiento: el autor lo prueba con Correr tarea. Un motor con GPU bajo
AppContainer no está verificado (P-284). Un disco lleno o sin permisos en la carpeta de datos durante la prueba de
arranque no cuenta como «no puede aislar» (B-1651): se exige igual el AppContainer (si no arranca, no se lanza), no se
guarda y se vuelve a probar. Si Windows dice en esa prueba que no puede aislar, Correr tarea sigue con el
Job Object y la tarjeta, la CLI y el MCP muestran «Sin aislamiento de red ni de archivos en Windows»: en ese caso
el motor corre con los permisos de la persona. Si el aislamiento falla al lanzar una tarea, la tarea no corre y
dice «No disponible: aislamiento Windows» (con la causa corta si la hay; el detalle queda en el estado de la CLI y el
MCP); no se lanza sin él.

**Límite entre plugins en Windows.** Cada plugin Python corre en su propio perfil AppContainer (`OmniCAD.Plugin.<id>`):
un plugin confinado no lee ni reescribe la carpeta de trabajo ni la rueda de otro. Los motores nativos (`.omplugin`)
corren igual, cada uno en su perfil (`OmniCAD.Nativo.<id>`): el motor de A no lee ni reescribe lo de B, y una rueda y un
`.omplugin` con el mismo id tampoco comparten permisos. Ojo, en una instalación que ya corrió una versión anterior, la
carpeta de trabajo y la rueda de cada plugin Python y la carpeta instalada de cada motor nativo conservan en su lista de
permisos el del perfil compartido `OmniCAD.Motor.Nativo` que se les dio antes; ningún motor corre ya con ese perfil (B-1318). No pongas secretos dentro del paquete.

El SHA-256 prueba que el paquete no se tocó, no quién lo publicó. La firma del publicador
se describe abajo (P-269); no reemplaza el aislamiento P-271. Instalá solo plugins de
autores de confianza. No es protección contra un núcleo vulnerable ni contra una cuenta
anfitriona ya comprometida. El límite de disco sigue siendo por vigilancia, no cuota dura.
La aceptación integrada en WSL y Windows está en los informes de P-271 y P-290.

**Geometría (formato 1).** Una tarea declara `input` y `output` (`step`, `stl` o nada). El motor nunca recibe el documento vivo:

| Paso | Qué pasa | Permiso |
|---|---|---|
| Entrada | OmniCAD escribe una copia de los cuerpos elegidos en `{entrada}` (STEP: sólidos y superficies; STL: también mallas) | `solidos` (STEP) o `mallas` (STL) |
| Salida | El motor escribe `{salida}`. OmniCAD la lee y la valida: STEP válido o STL de hasta 2.000.000 de triángulos, a menos de 1 km del origen, hasta 256 MiB (STEP) o ~95 MiB (STL) | el mismo del formato |
| Aplicar | Agrega UN paso nuevo (Operación base o Insertar malla) con la geometría guardada en el archivo: los cuerpos de antes quedan, se deshace con Ctrl+Z y el archivo se abre aunque el plugin no esté | `aplicar_resultados` |

Sin `aplicar_resultados` el resultado se puede ver y exportar, pero no entra al documento.

**Dónde se corre una tarea.** La misma tarea, con su estado, avance, Cancelar y resultado, desde cuatro lugares. Ninguno
puede autorizar un plugin: eso lo hace solo la persona en Archivo › Administrar plugins › Autorizar.

| Desde | Cómo |
|---|---|
| La ventana | Archivo › Administrar plugins, elegí el plugin y **Correr tarea…**: tarea, cuerpos y valores (5 a la vista, el resto en «Más opciones»), barra de avance, Cancelar, y al terminar **Aplicar** o **Exportar…** |
| MCP y Asistente | `list_plugin_tasks`, `start_plugin_task`, `get_plugin_task` (estado y avance), `cancel_plugin_task`, `get_plugin_task_result` (`apply` y/o `export_path`) |
| CLI | `omnicad plugin-task <plugin> <tarea> [clave=valor…] --doc pieza.omnicad --bodies c1 --apply` espera mostrando el avance; Ctrl+C cancela. `start_plugin_task` no sirve en `call` ni `batch`: el motor se corta cuando termina el proceso |

### Trabajos guardados y recuperación (P-279)

Los últimos diez trabajos terminados permanecen en memoria. El historial completo se guarda
en la carpeta privada de datos, `trabajos_persistentes/<job>/`, separado de los temporales del motor.
Se copian las entradas antes de arrancar y se publican las salidas verificadas con sus hashes
antes de borrar la carpeta temporal. No se borra el historial al cerrar, aplicar, exportar ni por
antigüedad. Puede ocupar espacio importante en disco; no es una copia de seguridad contra la
pérdida del disco. Las entradas pueden contener información de tu diseño.

Si OmniCAD se cae, una tarea que no llegó a publicar resultados queda como interrumpida.
No se reanuda automáticamente ni se leen salidas parciales. Un trabajo de otra sesión
sigue activo: no se cancela desde esta. Si no se pudo recuperar, se ofrece volver a correr.
Los restos de un trabajo archivado no se borran por antigüedad. Las salidas guardadas se
vuelven a comprobar por SHA-256 y lectores al abrirlas; el listado muestra metadatos,
sin cargar en memoria todas las geometrías y tablas.

```
omnicad plugin-jobs --json
omnicad call get_plugin_task job=<job>
omnicad call get_plugin_task_result job=<job> export_path=resultado.csv output=tabla
omnicad plugin-retry <job> --json
```

El MCP `retry_plugin_task(job)` y plugin-retry crean un ID nuevo, usando las copias originales
si el paquete tiene el mismo SHA, declaración y configuración, y sigue autorizado.
Si no es posible, elegí entradas nuevas y corré la tarea normal. No se hereda autorización.
Aplicar exige versión y permisos vigentes; exportar un resultado guardado no necesita
tener instalado el motor. No se aplica nada automáticamente. En Más opciones de la
tarjeta Correr tarea, elegí el trabajo guardado, Ver o Volver a correr. Los trabajos
de un plugin desinstalado se consultan y exportan por MCP/CLI.


### Caché de resultados idénticos (P-270)

Para tareas deterministas y sin efectos externos, activá «Reusar resultado idéntico»
en Más opciones, o enviá `use_cache: true` a `start_plugin_task`:

```bash
omnicad plugin-task motor analizar --input tabla=@medicion.csv --use-cache
```

La opción está desactivada por defecto. Solo se reutilizan resultados listos de
ejecuciones con esa opción activada, de la misma tarea, paquete, argumentos efectivos,
configuración, plataforma y bytes de entrada. Un cambio de cualquiera de esos datos
produce otra clave. Se valida y copia la salida al nuevo trabajo; el origen queda
intacto. Si no hay coincidencia válida, corre el motor normalmente. No se comparte
entre usuarios ni se borra el historial. «Volver a correr» siempre ejecuta el motor.
No usar esta opción si el motor depende del azar, de archivos externos o tiene
efectos secundarios. No aplica resultados automáticamente.
Las autopruebas y tareas sin salida siempre ejecutan el motor. Se comprueban
los hashes actuales del paquete, las entradas históricas y las copias nuevas.
La clave incluye versiones de OmniCAD y del SDK; los argumentos float se
normalizan al valor que recibe el motor. Por seguridad, los formatos posteriores
al 6 no reutilizan hasta incorporar sus recursos al contrato de clave.
La revisión de la clave (v2) no reutiliza registros con clave v1, pero conserva
esos trabajos para consulta y repetición.

### Encadenar salidas de tareas (P-280)

En cualquier tarea, un puerto de entrada geométrico o de archivo de datos puede
recibir un resultado listo de otro trabajo, aunque el plugin productor ya no
esté instalado. No se necesita exportar a disco ni aplicar al documento. Por
MCP, en `start_plugin_task`:

```json
{"plugin":"motor","task":"analizar","inputs":{"tabla":{"job":"abcdef012345","output":"informe"}}}
```

El formato de ambos puertos tiene que coincidir exactamente (p. ej. CSV → CSV,
STEP → STEP). No hay conversión implícita ni enlace a `source: parameters`.
Un puerto recibe un archivo guardado; en otros puertos se pueden elegir cuerpos,
archivos o parámetros normales. Para tareas antiguas, los nombres son
`entrada` y `salida`. Se puede usar la misma salida en varios puertos.

```bash
omnicad plugin-jobs --json
omnicad plugin-task motor analizar --input tabla=@job:abcdef012345:informe
```

En «Correr tarea», abrí «Más opciones» y elegí una salida guardada del mismo
formato para el puerto. Volvé a «Usar entrada normal» para quitar el enlace.
`get_plugin_task_result` enumera los puertos de un trabajo listo. OmniCAD
comprueba la integridad y el formato, copia los bytes al trabajo consumidor
y no entrega al motor rutas del historial. Un trabajo que todavía corre,
falló o tiene una salida ausente o alterada no puede ser origen.

El consumidor debe estar autorizado igual que antes. Guarda sus propias
entradas y, en el estado del trabajo, `links` muestra de dónde vinieron.
Repetir conserva esas copias aunque el origen ya no esté disponible.
La cadena se construye lanzando cada tarea explícitamente cuando la anterior
está lista; no es todavía una cola ni un flujo de ejecución automática (P-281).

### Cola de ejecución (P-281)

OmniCAD admite dos motores simultáneos por almacén de datos local. Los demás
esperan por orden de llegada después de preparar sus entradas (hasta 32).
La cola se comparte entre ventana, MCP, CLI y autopruebas de la misma instalación
de datos. En «Más opciones», «Correr en exclusiva» espera hasta que terminen
los otros motores. En MCP es `sequential: true`; por CLI:

```bash
omnicad plugin-task motor analizar --input tabla=@medicion.csv --sequential
omnicad plugin-jobs --json
```

`get_plugin_task` muestra `en_cola` sin porcentaje inventado. Cancelar en espera
no inicia el motor. Las entradas ya preparadas quedan guardadas; al llegar el
turno se comprueban otra vez identidad, autorización, archivos y configuración.
El tiempo de ejecución empieza al lanzar el motor. Si OmniCAD cae, la cola no
reanuda automáticamente: el trabajo queda interrumpido y puede repetirse con
sus copias guardadas. El orden es FIFO, no hay prioridades ni dependencias
automáticas. El tope limita motores, no suma sus límites individuales de memoria/CPU.
Un fallo conocido de admisión o arranque conserva un estado de fallo o cancelación
con sus entradas originales. Se comprueban los SHA de las copias y del inventario
instalado al llegar el turno; la configuración se guarda bajo el cerrojo de instalación.
Si no se confirma la terminación del motor y sus hijos, se retiene el cupo aunque
el dueño haya caído. Un custodio independiente arma el ticket antes de lanzar y
vigila una tubería del dueño. Al cerrarse cancela por Job Object (Windows, con
KILL_ON_JOB_CLOSE como protección del custodio) o por cgroup v2 (Linux). Solo
certifica el fin tras confirmar que no quedan procesos: ActiveProcesses=0 o
cgroup.events populated=0, respectivamente. La siguiente admisión exige además
que se haya soltado el cerrojo del dueño. No mata por PID ni reanuda tareas.

Si el custodio también cae sin certificar el fin, o queda un ticket activo de
la versión anterior sin esa evidencia, el cupo queda retenido por seguridad.
No mezclar sesiones de versiones anteriores y nuevas sobre el mismo almacén;
cerrar todas antes de actualizar. La aceptación del backend real Windows/WSL
y del ejecutable congelado sigue pendiente (ver informe P-281).

Decisión sobre el arranque (P-440, 2026-12-11): el custodio NO se precalienta. Medido en Windows, en caliente: ~370 ms
por cálculo (intérprete ~60 ms, imports del custodio ~100, revalidaciones de seguridad ~130, motor ~50); un custodio
vivo ahorraría como mucho ~190 ms y cambiaría el modelo de confianza (hoy la orden nace con el ticket y el custodio
muere con su dueño).

### Optimizar argumentos de tareas (P-282)

Primero corré una tarea autorizada que reciba los datos y cuerpos que querés
mantener fijos y devuelva un JSON con una medida numérica (por ejemplo, `error`).
El trabajo base tiene que ser repetible. Después elegí combinaciones de sus
argumentos. Por ejemplo, para un motor cuyo resultado es
`{"error": (pasos-3)**2}`, estos cinco casos tienen el mínimo en pasos=3:

```bash
omnicad plugin-optimize abcdef012345 --grid '{"pasos":[1,2,3,4,5]}' --output informe --metric error --max-runs 5 --max-seconds 300 --use-cache
omnicad plugin-optimization --json
```

En MCP, `start_plugin_optimization` recibe job, grid, output, metric, direction
(min/max), max_runs, max_seconds y use_cache; devuelve un ID. Consultalo con
`get_plugin_optimization`; `cancel_plugin_optimization` solicita corte. En la
ventana, Más opciones › Trabajos guardados › Optimizar… abre el mismo flujo.
El informe muestra los IDs de cada corrida y el mejor candidato, sin aplicar
automáticamente. Consultá el resultado de una corrida con get_plugin_task_result
o desde el historial. Tras reiniciar, podés consultar el informe por su ID.

Máximo 50 corridas (20 por defecto), 3600 segundos (300 por defecto). El tiempo
incluye la cola. Al cancelar o alcanzar el tiempo no se inicia otra corrida;
las operaciones de copia, revisión y corte pueden demorar la confirmación.
Se conservan los resultados ya hechos, incluidos los de una optimización
interrumpida. No se reanuda automáticamente. El mejor valor se elige solo
entre las combinaciones terminadas con medida válida, no entre todos los
valores posibles. Los empates favorecen el primer resultado válido.

La opción de caché está apagada por defecto. Activala solo si el motor es
determinista y no tiene efectos externos. Se usa la caché de P-270 por SHA de
entradas, argumentos efectivos, paquete, configuración y plataforma. Una
corrida reutilizada tiene su propio ID y copias verificadas. La cola P-281
se respeta también al consultar la caché. `plugin-task --use-cache` permite
activar esa misma caché fuera de una optimización; Volver a correr no la usa.

### Entradas y salidas (formato 2)

Cada tarea declara hasta ocho puertos de entrada y ocho de salida, con nombre único (1–32 caracteres, letras
minúsculas, dígitos y guion bajo; empieza con letra). No pueden coincidir con argumentos, otros puertos,
dispositivos de Windows ni con entrada o salida. Un puerto de entrada admite un cuerpo por defecto;
multiple: true permite varios cuerpos en un archivo. required vale true por defecto en ambas direcciones.
Los grupos pueden estar vacíos. Cada puerto necesita el permiso del formato. En el formato 2 solo STEP y STL están disponibles.

Ejemplo de manifiesto completo (el hash de abajo es ilustrativo: al empaquetar, calculalo sobre el EXE real):

```json
{
  "format": 2,
  "id": "unir_mallas",
  "version": "1.0.0",
  "platform": "win-amd64",
  "compat": {"omnicad": ">=0.4", "sdk": "2"},
  "permissions": ["motores", "mallas", "aplicar_resultados"],
  "files": {"engines/motor.exe": "0000000000000000000000000000000000000000000000000000000000000000"},
  "engines": {"motor": "engines/motor.exe"},
  "tasks": {
    "unir": {
      "engine": "motor",
      "title": "Unir mallas",
      "inputs": {
        "a": {"format": "stl", "label": "Malla A", "required": true, "multiple": false},
        "b": {"format": "stl", "label": "Malla B"}
      },
      "outputs": {
        "union": {"format": "stl", "label": "Unión"},
        "solo_a": {"format": "stl", "label": "Copia A", "required": false}
      },
      "command": ["unir_mallas", "{a}", "{b}", "{union}", "{solo_a}"],
      "limits": {"seconds": 120, "memory_mb": 512, "disk_mb": 512}
    }
  }
}
```

OmniCAD escribe entrada/<puerto>.<ext> y espera salida/<puerto>.<ext> en la carpeta de trabajo. Cada marcador
es un token completo; si falta una entrada opcional se quita ese token. Si falta una salida obligatoria o
alguna salida es inválida, no se publica ninguna; si falta una opcional se omite. Se ignoran archivos no declarados.
No se aceptan enlaces, carpetas ni salidas demasiado grandes. Es un control adicional al aislamiento obligatorio.
El formato 1 conserva sus rutas y marcadores anteriores.

- list_plugin_tasks muestra inputs y outputs.
- start_plugin_task acepta inputs: {"a": ["c1"], "b": ["c2"]}. bodies sigue como atajo de un solo puerto;
  no se pueden combinar.
- get_plugin_task_result devuelve outputs por nombre con format, label y summary (bytes y datos geométricos).
  apply: true y outputs: ["union"] seleccionan qué aplicar; sin outputs aplica todos los aplicables en un
  paso de deshacer. export_path y output permiten exportar un puerto; si solo hay uno, output se puede omitir.
- CLI: omnicad plugin-task unir_mallas unir --doc pieza.omnicad --input a=c1 --input b=c2 --apply union.
  --apply sin valor aplica todo; --export-port elige qué salida exportar.
- La tarjeta muestra un selector por entrada y una fila por resultado con Aplicar y Exportar.
  Aplicar todo reúne las salidas pendientes en una operación de deshacer.

El ejemplo motor_nativo incluye la tarea unir_mallas: concatena triángulos, no calcula una unión booleana.


### Datos JSON y CSV (formato 3)

El manifiesto 3 conserva los puertos geométricos. Agrega JSON (64 MiB) y CSV (256 MiB), ambos con permiso
`datos`. Las entradas científicas requieren source: "file" o, solo para JSON, source: "parameters".
No admiten multiple. La salida JSON puede declarar apply: "parameters"; el permiso separado parametros habilita
la actualización de parámetros existentes. Ejemplo de tareas dentro del manifiesto 3 (el resto de las claves
es igual al ejemplo anterior; permisos: motores, datos y parametros):

```json
{
  "estadisticas": {
    "engine": "motor", "title": "Estadísticas",
    "inputs": {"tabla": {"format": "csv", "label": "Tabla", "source": "file"}},
    "outputs": {
      "resumen": {"format": "json", "label": "Resumen"},
      "normalizada": {"format": "csv", "label": "Normalizada"}
    },
    "command": ["estadisticas", "{tabla}", "{resumen}", "{normalizada}"]
  },
  "escalar_parametros": {
    "engine": "motor", "title": "Escalar parámetros",
    "inputs": {"caso": {"format": "json", "label": "Caso", "source": "parameters"}},
    "outputs": {"nuevos": {"format": "json", "label": "Nuevos valores", "apply": "parameters"}},
    "args": {"factor": {"type": "float", "label": "Factor", "default": 2, "min": -100, "max": 100}},
    "command": ["escalar_parametros", "{caso}", "{nuevos}", "{factor}"]
  }
}
```

JSON debe ser UTF-8, sin claves repetidas, con números finitos y profundidad hasta 64. CSV es UTF-8 con o sin BOM,
separado por coma, encabezado obligatorio, hasta 1000 columnas y 5 millones de filas de datos de igual ancho.
El archivo elegido se valida y copia, nunca se pasa su ruta original al motor.

La entrada de parámetros contiene un objeto como {"largo": {"value": 10.0, "unit": "mm", "expression": "10 mm"}}.
Incluye valores numéricos en su unidad declarada, no parámetros de texto. Para aplicarlos, devolver {"largo": 20.0}:
no se crean nombres nuevos, se rechazan valores no numéricos y cotas de referencia; toda la actualización es
deshacible en un paso. Sin permiso parametros, solo se puede leer o exportar.

start_plugin_task acepta inputs: {"tabla": {"file": "medicion.csv"}} o {"caso": {"parameters": true}}.
get_plugin_task_result resume JSON con bytes y keys (hasta 50) y CSV con bytes, rows, columns y header.
read_plugin_task_output(job, output, offset=0, limit=100) devuelve value en JSON (hasta 1 MiB; si excede,
OUTPUT_TOO_LARGE, exportalo) o rows, total, header y offset en CSV. Los trabajos conservan los bytes validados
en memoria; no se pueden leer rutas arbitrarias del motor.

```
omnicad plugin-task motor_nativo estadisticas --input tabla=@t.csv --export resumen=r.json
omnicad plugin-task motor_nativo estadisticas --input tabla=@t.csv --read normalizada --offset 0 --limit 20
omnicad plugin-task motor_nativo escalar_parametros factor=2 --doc pieza.omnicad --input caso=@parametros --apply nuevos
```

La tarjeta permite elegir archivos, muestra el número de parámetros y presenta vistas de texto en Más opciones:
hasta 20 filas CSV o 200 líneas JSON (máximo 32.000 caracteres, con recortes); JSON mayor de 1 MiB se exporta.
No interpreta HTML ni fórmulas. La exportación conserva los bytes originales: al abrir CSV en una planilla,
tratá el contenido como texto si no confiás en su origen.


### Formatos 3MF, BREP, G-code, VTK y VTU (formato 4)

El manifiesto 4 agrega estos puertos, sin nuevos permisos. Los formatos 1, 2 y 3
conservan su contrato; un puerto de los cinco formatos nuevos en formato 3 se rechaza.

| Formato | Permiso | Entrada | Salida |
|---|---|---|---|
| 3MF (.3mf) | mallas | Cuerpos | Malla, grupos por objeto |
| BREP (.brep) | solidos | Cuerpos | Sólido o superficie OCC |
| G-code (.gcode) | datos | Archivo | Datos, resumen y renglones |
| VTK (.vtk) | datos | Archivo | Datos, rejilla y campos |
| VTU (.vtu) | datos | Archivo | Datos, rejilla y campos |

Todos tienen tope de 256 MiB. Los archivos elegidos requieren `source: "file"`.
3MF y BREP no llevan source y se aplican con `aplicar_resultados`; conservan
el paso deshacible de los formatos anteriores. G-code, VTK y VTU solo se
describen y exportan; los campos escalares VTK/VTU también tienen vista de color (P-283). Nunca se envían a una máquina.

G-code: UTF-8 con BOM opcional, hasta 20 millones de renglones de 64 KiB.
Resume movimientos, arcos (extremos), extrusión positiva, capas, caja de
extrusión en mm y unidad. No es un simulador de firmware. Lee un comando por
renglón, movimientos modales y reinicios G92; ignora otros comandos.

VTK legacy 2.0–5.1, ASCII o binario big-endian: UNSTRUCTURED_GRID o POLYDATA.
VTU: UnstructuredGrid, ASCII, binario base64 y appended raw/base64, UInt32/UInt64,
LittleEndian/BigEndian y zlib. Las piezas se concatenan con índices desplazados;
requieren campos compatibles. Los topes son 20 millones de puntos y celdas,
64 campos por asociación, 9 componentes y 1 GiB de datos descomprimidos.
DTD y entidades no se admiten. En VTK los tipos long se leen como 64 bits.
No se admiten otros tipos de dataset o compresores.

El resumen de 3MF incluye triangles y objects; BREP se describe como STEP.
G-code devuelve lines, moves, arcs, extrude_mm, layers, bbox y units.
VTK/VTU devuelven points, cells, cell_types, bbox, point_fields y cell_fields
(nombre, componentes, mínimo, máximo). read_plugin_task_output acepta field
para leer filas de un campo; si falta, devuelve puntos. En G-code devuelve
lines paginados. La tarjeta muestra resumen, texto o tabla en Más opciones.
Los bytes y las rejillas validadas se conservan en memoria.

```
omnicad plugin-task motor_nativo espiral radio=20 altura=10 capa=0.2 --export trayectoria=t.gcode
omnicad plugin-task motor_nativo campo_altura --doc pieza.omnicad --input pieza=c1 --read campo --field altura --offset 30 --limit 100
```

El motor de ejemplo genera 72 segmentos por capa y 0,05 mm de extrusión por mm
de cuerda; campo_altura lee STL binario y conserva tres puntos por triángulo,
con altura por punto y área por celda. Estos ejemplos requieren compilar Rust.


### Diagnóstico y autopruebas (formato 5)

El manifiesto 5 permite declarar `"self_tests": {"motor": "autoprueba"}` sin
cambiar el contrato estricto de los formatos 1–4.
Es opcional: un motor sin prueba propia sigue siendo válido. Hasta ocho
motores pueden declarar una prueba, usando una tarea del mismo motor sin entradas
ni argumentos y una salida JSON obligatoria report (sin apply). No hay permisos
nuevos; pide motores y datos. Los límites explícitos son hasta 10 s, 256 MiB de
memoria y 16 MiB de disco por prueba.

```json
{
  "engine": "motor", "title": "Autoprueba", "inputs": {},
  "outputs": {"report": {"format": "json", "label": "Informe"}},
  "command": ["autoprueba", "{report}"],
  "limits": {"seconds": 10, "memory_mb": 256, "disk_mb": 16}
}
```

La salida es UTF-8, hasta 64 KiB, con objeto exacto (1 a 32 comprobaciones,
nombres únicos, mensajes de un renglón, booleanos reales):

```json
{"ok":true,"checks":[{"name":"calculo","ok":true,"message":"Punto [2,4,6]"}]}
```

Instalar o actualizar verifica inventario y hashes, pero nunca ejecuta código.
Al autorizar el plugin en Archivo › Administrar plugins, se ejecutan las autopruebas
declaradas. Diagnosticar permite repetirlas o revisar solo los archivos
si no se autorizó. Una prueba fallida no revoca ni concede permisos, no
modifica el documento y no demuestra que el motor sea seguro o correcto en
todos los casos. Las pruebas no se guardan entre sesiones. La revisión manual
comprueba los SHA-256 actuales, incluso si se conservaron tamaños y fechas,
y rechaza archivos ajenos al inventario. Es una comprobación puntual:
no impide que otro proceso del mismo usuario altere los archivos después.

MCP: `diagnose_native_plugin(plugin, engine=None, run=True)`, con
`run=false` solo inventario. Devuelve integrity, granted, available,
sha256 y motors (estado, mensaje, checks y último texto del motor).
El ejemplo Rust carga su biblioteca, comprueba la versión y escala un punto.

```
omnicad plugin-diagnose motor_nativo --static
omnicad plugin-diagnose motor_nativo --engine motor --json
```

El comando espera y Ctrl+C cancela. Sale 0 si la revisión de archivos pasó
y las pruebas elegidas aprobadas, no declaradas o solo estáticas; 1 si falla
o no se puede ejecutar una prueba solicitada, 130 si se cancela. La misma
protección de tiempo, memoria y disco de las tareas controla las pruebas;
no es aislamiento de red o archivos ajenos.

### Firma del publicador (formato 6)

Los paquetes anteriores (1–5) siguen instalables, pero se muestran como «Sin firma
del publicador». El formato 6 exige firma ECDSA P-256 (secp256r1) con SHA-256, usando
cryptography ya instalado; no se agrega una dependencia a requirements.txt. Si no se
dispone de la biblioteca, la firma no se puede verificar y el paquete firmado se rechaza.
No se confunde una firma válida con identidad certificada.

El manifiesto conserva las tareas de formato 5 y agrega un objeto obligatorio:

```json
{"publisher":{"name":"Nombre declarado","public_key":"...","signature":"..."}}
```

public_key: 65 bytes X9.62 sin compresión (04 seguido por 64 bytes), en 130
caracteres hexadecimales minúsculos. signature: ECDSA codificada en DER (8–72
bytes), hexadecimal minúsculo. El objeto no admite otras claves. Para firmar
se omite únicamente publisher.signature; los bytes son la serialización del
objeto completo por json.dumps(sort_keys=True, separators=(",", ":"), ensure_ascii=True,
allow_nan=False), codificada en UTF-8 sin BOM ni salto final. La firma cubre
permisos, tareas, identidad declarada, clave pública y los hashes SHA-256 de
los archivos; el lector ZIP verifica cada archivo del inventario por separado.
No se admite modificar ninguno de esos valores sin volver a firmar.

Al instalar, actualizar, listar y autorizar se informa el estado del publicador.
Compará los 64 caracteres de la huella SHA-256 de los 65 bytes de la clave pública
con una fuente independiente del paquete. En Autorizar, marcá que leíste el aviso.
No hay autoridad certificadora ni búsqueda de claves por Internet. La autorización
es local y para esa versión exacta. Una actualización de un paquete firmado debe
mantener la misma clave y una firma válida; si no, se conserva la versión anterior.
Para cambiar de clave hay que decidir localmente desinstalar y reinstalar; no es
una rotación automática. Desde un paquete sin firma se puede actualizar a firmado,
sin heredar autorización.

El gestor vuelve a verificar la firma del manifiesto y los bytes de los archivos
firmados antes de conceder y al obtener la extracción para una tarea; rechaza
archivos extra y enlaces. El estado del publicador consultado describe la firma
del manifiesto, no una nueva lectura de todos los archivos. No protege frente
a una cuenta local ya comprometida ni revoca remotamente claves.

### GPU opcional (formato 7)

El paquete firmado conserva el contrato de firma del formato 6. Agrega el permiso
`gpu` y, únicamente en las tareas que lo usan, `"gpu": "cuda"`. Por ejemplo, una tarea
con dos rutas de cálculo en el mismo motor:

```json
{"engine":"motor","title":"Calcular","inputs":{},"outputs":{},
 "gpu":"cuda","command":["calcular","--device","{device}"]}
```

El marcador completo `{device}` lo decide OmniCAD, no el usuario ni un argumento
MCP. El motor debe implementar `--device cuda` y `--device cpu` con los mismos
puertos y resultados equivalentes. Si no se detecta una GPU NVIDIA con modo de
cálculo utilizable mediante `nvidia-smi`, se elige CPU y se informa
«Sin GPU CUDA: usando CPU.» La detección no instala nada y no garantiza que el
runtime CUDA incluido por el motor funcione. No se repite automáticamente un
cálculo que ya arrancó y falló. No se soportan otros backends en esta etapa.

Autorizar muestra el permiso. El estado y el resultado de `plugin-task`,
`get_plugin_task` y el diagnóstico indican `device` y `device_message` cuando
corresponde; las tareas antiguas no cambian. La CLI muestra el aviso en stderr
salvo con `--json`, que devuelve los campos estructurados. La ventana reutiliza
la línea de estado. La declaración no restringe por sí sola el acceso de un
motor a la GPU; tampoco sustituye los controles de ejecución ni la firma.

```
omnicad plugin-publisher motor_nativo --json
omnicad call get_native_publisher_status plugin=motor_nativo
```

El MCP `get_native_publisher_status(plugin)` devuelve state (valid, unsigned,
invalid, unavailable), name, fingerprint y message. También se devuelve
publisher en check_plugin_package, install_native_plugin, update_native_plugin
y list_plugins. El comando plugin-publisher sale 0 si la firma es válida;
1 si falta, no se verifica o falla la consulta. No hay herramienta de agente
para firmar ni autorizar. Las claves privadas quedan exclusivamente con quien publica;
ver [ejemplo de firma local](../../clon/tests/plugins_prueba/motor_nativo/README.md).

### Visualización científica (P-283)

En Más opciones de los resultados CSV, VTK y VTU, elegí las columnas o el campo escalar y pulsá Ver gráfico.
La vista VTK/VTU muestra puntos o centros aritméticos de celdas con color según el campo; no representa una superficie
interpolada ni permite aplicar el gráfico al diseño. La proyección puede ser isométrica, XY, XZ o YZ. El color usa el
rango completo del campo, incluso si se muestra una muestra de los datos. El CSV muestra dispersión, por fila o por
columna X y por columna Y; omite pares vacíos, no numéricos o no finitos y declara cuántos omitió.
El límite predeterminado es 2000 muestras y el máximo 5000. El gráfico no reemplaza la exportación de datos completos.

MCP: `visualize_plugin_data(job, output, field, projection, x_column, y_column, limit, svg_path)`, o con
`path` en lugar de `job` y `output`. Devuelve un modelo JSON; `svg_path` es opcional y no sobrescribe.
Los índices de columna empiezan en cero; sin X se usa el número de fila (desde uno), sin Y se usa la primera columna.
En la CLI, para archivos exportados:

```sh
omnicad plugin-plot altura.vtk --field altura --projection iso --svg altura.svg
omnicad plugin-plot normalizada.csv --x-column 0 --y-column 1 --svg grafico.svg
```

No hay dependencias nuevas. La vista no modifica el documento ni concede permisos.

## Trampas que valen para cualquier plugin

Del SDK y del anfitrión (si el plugin tiene tarjeta, panel, evento o archivo de instalación):
- **Máximo 15 campos por tarjeta** (por paso si hay pasos). Con 16 el plugin no carga. Un parámetro sin campo conserva su valor por defecto. Un test puede contar los campos leyendo el `plugin.comando(...)` con `ast`.
- **Un `deslizador` sin `decimales` solo acepta `int`.** Escribir `120.0` en la tarjeta falla («Valor inválido»): convertí los `float` enteros a `int` antes de escribir.
- **Los `deslizador` no van en `EXPRESIONES`**; las medidas con unidad van en `longitud`.
- **`detalle["tarjeta"]` solo llega en los eventos `puntero` y `tecla`**, no en `tarjeta_cambiada`. Si escribir en la tarjeta falla, el error queda guardado y no se reintenta.
- **Cambiar el archivo de un plugin aprobado lo desactiva** hasta aprobarlo de nuevo en Archivo › Administrar plugins › Aprobar…; cada versión nueva pide aprobación. No pises el archivo instalado con la app abierta.
- **`sdk_minimo` no se ve si el import falla antes**: un anfitrión viejo rompe al importar un nombre que todavía no existe. Envolvé esos imports en `try/except` con un mensaje claro que diga qué versión hace falta.

De diseño (para cualquier tipo de plugin):
- **No escondas valores de fábrica que la persona no pueda ver ni cambiar.** Si no hay lugar en la tarjeta, convertí una casilla en una lista de opciones o hacé que el valor siga a otro campo ya visible.
- **Probá con el objeto real del anfitrión, no con un doble**: un doble acepta lo que el real rechaza y el fallo recién aparece en la ventana.
- **Un mensaje de error dice el límite que se superó** y qué hacer («no entra: máximo 250 mm»), no solo «no entra».

## Errores frecuentes

| Mensaje en `list_plugins` | Qué corregir |
|---|---|
| `El punto de entrada debe ser un objeto Plugin` | `pyproject.toml` apunta a otra variable: `<ID> = "omnicad_plugin_<ID>:plugin"` |
| `TIPO '…' inválido o repetido` | El `TIPO` debe empezar con `plugin_<ID>__` y no repetirse |
| `campo «x»: no está en PARAMS` | La clave del campo no existe en `PARAMS` |
| `campo «x»: el tipo «…» no coincide…` | Mirá la tabla de tipos: valor por defecto y `EXPRESIONES` |
| `declará antes la clase con @plugin.operacion` | `plugin.comando` va después de `@plugin.operacion` |
| `El plugin necesita el SDK 1.1` | Actualizá OmniCAD o bajá `sdk_minimo` |
| `Plugin vacío` | Declará al menos una herramienta, operación, panel o evento |
| `Congelado: falta el plugin «ID»` (al abrir) | Activá ese plugin y volvé a abrir el archivo para editar el paso |
| `No se recargó <ID>, sigue como antes: …` | Arreglá lo que dice y recargá de nuevo |

## Lista de control antes de compartirlo

- [ ] `pack_plugin` arma el `.whl` y `check_plugin_package` lo da por válido.
- [ ] `list_plugins` muestra `loaded: true` y ningún `error`.
- [ ] Cada operación da el mismo resultado al reabrir el archivo y al cambiar un parámetro.
- [ ] Cada error dice qué hacer, en español y en un renglón de hasta 60 caracteres.
- [ ] La tarjeta tiene como mucho 5 campos a la vista y una `ayuda` corta.
- [ ] Un test con un resultado numérico.

## Para una IA que hace un plugin

Seguí esta guía en orden: copiá el ejemplo más parecido de `clon/tests/plugins_prueba/`, cambiá el ID en los tres lugares
(`pyproject.toml`, nombre del módulo y prefijo de `TIPO`), escribí el código, armá el paquete con `pack_plugin` y
pedile a la persona que lo instale y lo active en Archivo › Administrar plugins (vos no podés). Después verificá con
`reload_plugin` y `list_plugins` y probá cada herramienta u operación con un resultado numérico. No pongas `__` en los nombres, no
importes Qt y no cambies un `TIPO` ya publicado.

### Python externo autosuficiente (formato 8, P-277)

Un .omplugin puede incluir su propio CPython fuera de proceso. No es una rueda
.whl y no se añade a sys.path de OmniCAD. No se instala pip, no se descarga un
runtime ni se usa el Python de la PC. El paquete debe contener el intérprete,
su biblioteca estándar, script, módulos propios y licencias. Por ejemplo:

```json
{
  "format": 8,
  "engines": {"calculo": "engines/python/python.exe"},
  "python_engines": {
    "calculo": {
      "version": "3.13.5",
      "runtime": "engines/python",
      "script": "engines/app/calculo.py"
    }
  },
  "self_tests": {"calculo": "autoprueba"}
}
```

Es un fragmento: también se requieren ID, compatibilidad, permisos, hashes,
tareas y licencias como en los formatos anteriores. En Linux, el intérprete es
engines/python/bin/python3 y la biblioteca estándar está en lib/python3.13
dentro del runtime. En Windows, usar CPython embebible x64, python313.dll,
python313.zip y python313._pth con solo el ZIP y punto (sin import site).
Se rechaza pyvenv.cfg y cualquier ruta ajena al paquete. No se admiten enlaces.

El SDK inicia el intérprete declarado con -I -S -B y un bootstrap fijo que
comprueba la versión exacta, prefijos y rutas del runtime antes de llamar al
script. Los módulos propios se ubican junto al script. El autor prepara
bibliotecas nativas compatibles con P-271; no se añaden rutas de bibliotecas
arbitrarias (P-278). Los límites del ZIP y del motor se mantienen. En Linux se
exige el aislamiento de P-271; en Windows corre en el AppContainer de P-290, con la capacidad
`registryRead` (o con el Job Object y el aviso si la máquina no puede aislar). No implica que todo CPython o toda biblioteca de terceros funcione.

La inspección e instalación no ejecutan código. Se exige declarar una
autoprueba por motor Python (formato 5 de autopruebas). La tarjeta Autorizar
muestra Python incluido y se aplica la autorización de motores por versión.
La versión declarada no es una verificación de funcionamiento: el diagnóstico
autorizado es la comprobación dinámica.

- MCP: get_plugin_python_runtimes(plugin), consulta estática sin ejecutar;
  check_plugin_package, list_plugins, list_plugin_tasks y diagnose_native_plugin
  muestran los metadatos cuando corresponde.
- CLI: omnicad plugin-python ID --json; ejecutar con plugin-task como siempre.
- UI: Archivo › Administrar plugins › Autorizar y Correr tarea muestran el Python incluido.

[Ejemplo offline](../../clon/tests/plugins_prueba/python_externo/README.md): empaquetar
un CPython preparado, calcular 7² = 49, y leer el JSON con plugin-task.

### Dependencias científicas incorporadas (formato 9, P-278)

Un motor nativo o Python puede declarar sus bibliotecas y módulos propios.
En formato 9 se admite el campo dependencies; ejemplo de fragmento:

```json
{
  "format": 9,
  "dependencies": {
    "calculo": {
      "libraries": ["engines/site/numpy.libs"],
      "python_paths": ["engines/site"],
      "components": ["NumPy"]
    }
  }
}
```

El motor y todos los archivos deben estar inventariados con SHA-256. Se
requiere permiso motores, una autoprueba por motor con dependencias, y licencias
para cada componente. Un formato 9 puede no incluir Python; python_paths
requiere un motor Python del contrato P-277. Las rutas son relativas al paquete,
bajo engines/ o libraries/, hasta 16 por lista, sin enlaces, rutas externas,
separadores de entorno ni expansión de variables. No se interpreta .pth
ni se ejecuta pip. La inspección comprueba encabezados x64 de DLL/SO declaradas
en esas carpetas, no su compatibilidad completa.

Linux: LD_LIBRARY_PATH del motor contiene solo directorios declarados bajo
/paquete, después de aplicar P-271. Nunca se pasa al lanzador de confianza.
Windows: PATH del hijo incluye el directorio del ejecutable y las bibliotecas;
Python registra las carpetas con add_dll_directory antes de importar módulos.
Las DLL requeridas para iniciar el intérprete deben estar junto a python.exe;
evitar DLL de igual nombre en varias carpetas. No se modifica el entorno de
OmniCAD ni se amplía lo que ve el AppContainer de Windows (P-290).
La ruta de bibliotecas es una ayuda de resolución, no un nuevo límite de acceso.

Formato 9: ZIP hasta 8 GiB, contenido hasta 16 GiB, 32768 miembros,
manifiesto hasta 8 MiB y directorio central hasta 32 MiB. ZIP64 de un solo
disco con directorio acotado y sin comentario global. Se conservan los límites
previos en formatos anteriores y la relación de expansión 100. Se verifica
espacio libre para copia y extracción, sin aumentar los límites por tarea.
La instalación y la verificación de SHA-256 trabajan por bloques.
El diagnóstico autorizado es la prueba dinámica de compatibilidad real.

MCP get_plugin_dependencies(plugin) y CLI omnicad plugin-dependencies ID --json
muestran declaración por motor, sin ejecutar. También check_plugin_package,
list_plugins, list_plugin_tasks y diagnose_native_plugin exponen metadatos.
En Autorizar/Correr tarea se ven los componentes, las rutas en tooltips y
licencias en Más opciones. El comando plugin-task no necesita flags nuevos.

[Ejemplo NumPy offline](../../clon/tests/plugins_prueba/python_externo/README.md):
calcular la suma de cuadrados de [1,2,3] y leer 14 como JSON.
