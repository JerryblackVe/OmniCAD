# Plan: el Navegador distingue sólidos, superficies y mallas (como Fusion)

Pedido de Gerardo (5/12, con captura): en el Navegador todos los cuerpos tienen el mismo ícono y no se sabe cuál es
sólido y cuál superficie. Fusion sí los distingue. Para OpenCode. Este archivo es la especificación: no lleva estados.

## 0. Antes de empezar (obligatorio)

1. Invocá con la herramienta Skill las skills de [docs/brief.md](brief.md), punto 1: al empezar `plan-then-do`,
   `tool-calling-guard`, `fable-method` y `ponytail`; antes de cerrar, `ponytail-review`.
2. Leé `AGENTS.md` (receta C) y [docs/protocolo_ux.md](protocolo_ux.md).
3. **Copiá Fusion (regla 6):** buscá en su ayuda cómo muestra cada tipo de cuerpo en el Navegador.
   - Buscá con `scripts/fusion_docs.py`: `"Bodies folder"`, `"surface body"`, `"mesh body"`, `"browser icon"` y
     `"T-Spline body"`.
   - Mirá las imágenes de los artículos que encuentres. Si la ayuda no alcanza para saber los íconos, pedile a
     Gerardo **una captura del Navegador de Fusion** con un sólido, una superficie y una malla, antes de dibujarlos.
4. **Dónde se trabaja:** el código y los tests, en la VPS, en la copia de la tarea ([coordinacion.md › Tareas en la VPS](coordinacion.md#tareas-en-la-vps)), con `xvfb-run -a`. Las capturas, en la PC
   con Windows al 100 %.
5. Agregá una fila nueva en `docs/seguimiento/mejoras.md` con el siguiente ID libre (mirá todos los worktrees), antes
   de tocar el código.

## 1. Cómo está hoy

- Cada cuerpo ya sabe qué es: `Cuerpo.tipo` vale `"solido"`, `"superficie"` o `"malla"`
  (`clon/omnicad/timeline/operaciones.py:103`).
- El Navegador **no recibe ese dato**: `clon/omnicad/ui/ventana.py:1696` y `:1721` le pasan solo `(id, nombre)`.
  Entonces `clon/omnicad/ui/navegador.py:455` y `:478` les ponen a todos el ícono `"cuerpo"`.
- El ícono actual es `_cuerpo` en `clon/omnicad/ui/iconos.py:466`.

## 2. Lo que tiene que ver el usuario

1. **Un ícono por tipo**, parecido al de Fusion y distinto a simple vista, también a 16 px y en todos los temas:
   - sólido: un cubo lleno;
   - superficie: una hoja curva, abierta;
   - malla: triángulos.
   Si OmniCAD tiene otros tipos de cuerpo (por ejemplo, forma o T-spline), cada uno con el suyo.
2. **Tooltip** al pasar el cursor por la fila: «Cuerpo sólido», «Superficie» o «Malla».
   - Superficie: además «abierta» o «cerrada (se puede convertir en sólido)».
   - Malla: la cantidad de triángulos.
3. Igual en todos los lugares donde aparece un cuerpo:
   - la carpeta «Cuerpos» de la raíz y la de cada componente;
   - los grupos del Navegador;
   - las listas de cuerpos de las tarjetas que eligen cuerpos.
4. Al cambiar el tipo, el ícono cambia solo: por ejemplo, Coser superficies hasta cerrarlas en un sólido, o
   Convertir malla.
5. Lo que haga Fusion con la carpeta: si separa por tipo o junta todo en «Cuerpos», se copia eso. No inventes carpetas
   que Fusion no tiene.

## 3. Código, un paso por vez

1. `ventana.py`: pasarle al Navegador `(id, nombre, tipo)` en vez de `(id, nombre)`, en los dos lugares, y lo mismo
   en los cuerpos de cada componente.
2. `navegador.py`: el ícono sale del tipo con un diccionario chico (`{"solido": "cuerpo", "superficie":
   "cuerpo_superficie", "malla": "cuerpo_malla"}`), con `"cuerpo"` si llega un tipo desconocido. `ROL_TIPO` sigue
   siendo `"cuerpo"` para todos, así el menú contextual, renombrar y mostrar u ocultar no cambian.
3. `iconos.py` o `iconos_extra.py`: los dos íconos nuevos, con el estilo de los demás y los colores desde
   `ui/temas.py` (nada de `#rrggbb` suelto).
4. Tooltip con el tipo y el detalle del punto 2.2.
5. **MCP y CLI (regla 10):** `get_browser_state` y `get_scene_info` devuelven el tipo de cada cuerpo (`"type":
   "solid" | "surface" | "mesh"`), si todavía no lo hacen. Regenerá la doc de herramientas.

## 4. Tests

- Un documento con un sólido (caja), una superficie (extrusión de superficie) y una malla (insertar STL chico). Cada
  fila tiene su ícono y su tooltip.
- Coser dos superficies hasta cerrar un sólido: el ícono pasa de superficie a sólido.
- Un componente con un cuerpo de cada tipo: lo mismo dentro del componente.
- Los íconos nuevos se ven distintos: comparar los píxeles de los tres a 16 px, en el tema claro y en el oscuro
  (patrón de `tests/test_iconos_extra.py`).
- Renombrar, ocultar y el menú contextual siguen andando en los tres tipos.
- API: `get_browser_state` trae `type` por cuerpo.

## 5. Verificar y cerrar

1. Desde `clon/`: `ruff check .` y `../scripts/tests_afectados.py --correr` en verde, con la salida real. Si elige
   más de 15 grupos, los tests del ítem y los de los archivos que importan directo lo que tocaste (regla 4).
2. Lista de control de `docs/protocolo_ux.md` con evidencia. Una captura del Navegador en Windows a 100 %, en tema
   claro y oscuro, con los tres tipos. Comparala con la captura de Gerardo (todos iguales) y con la de Fusion, y decí
   en 1 línea qué se parece y qué no (regla 20).
3. La fila se borra si quedó todo. Una entrada en el Registro de `PROJECT_LOG.md` (300 caracteres como mucho) y una
   línea en `CHANGELOG.md` › «No publicada».
4. Sin commit y sin push: entregá `git diff > evidencias/navegador_tipos.patch` y un informe de 10 líneas con los
   hallazgos de `ponytail-review`.
5. Tope: 6 iteraciones. Nada queda en Parcial: si algo no sale, la fila sigue abierta y dice qué falta.
