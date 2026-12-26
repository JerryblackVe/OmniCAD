# Plan: arreglos del sistema de plugins (B-954, B-956, B-938, B-968 y B-1012)

Pedido de Gerardo (5/12): dejar el sistema de plugins sin pendientes. Para OpenCode, con un modelo gratis. Las filas
están en `docs/seguimiento/bugs.md`. Este archivo es la especificación: no lleva estados.

## 0. Antes de empezar (obligatorio)

1. Invocá con la herramienta Skill las skills de [docs/brief.md](brief.md), punto 1: al empezar `plan-then-do`,
   `tool-calling-guard`, `fable-method` y `ponytail`; antes de cerrar, `ponytail-review`.
2. Leé `AGENTS.md` (recetas B y C), [docs/protocolo_ux.md](protocolo_ux.md) y [docs/plugins/README.md](plugins/README.md).
3. Un bug a la vez, en este orden, y cada uno cerrado con su test antes de pasar al siguiente: B-1012 → B-968 →
   B-938 → B-956 → B-954.
4. No instales paquetes. No toques los plugins instalados de la PC (`%LOCALAPPDATA%/OmniCAD/plugins/*.whl`).

## 1. B-1012: el script de claves mezcla los plugins de la PC

- **Dónde:** `scripts/claves_comandos.py`. Regenera `clon/omnicad/api/claves_comandos.py` y mete los `plugin_*`
  instalados en la PC, y entonces `tests/test_claves_comandos.py` da rojo.
- **Arreglo:** que el script ignore los plugins del usuario. Hacelo igual que `clon/tests/conftest.py:25`:
  `os.environ["OMNICAD_PLUGINS"] = ","` **antes** de importar `omnicad`, con el mismo comentario sobre Windows.
- **Test:** con un plugin falso autorizado en el entorno, el script no escribe ninguna clave `plugin_`.

## 2. B-968: un test de arranque carga los plugins de la PC

- **Dónde:** `clon/tests/test_graficos_rendimiento.py::test_arrancar_no_importa_scipy`. Da rojo en la PC porque
  carga los plugins instalados, aunque `conftest.py` pone `OMNICAD_PLUGINS=","`.
- **Primero:** averiguá por qué no alcanza. Lo más probable es que el test lance un proceso hijo con un entorno
  propio. Mostralo con la línea exacta.
- **Arreglo:** que el proceso hijo herede `OMNICAD_PLUGINS=","`. **No** se afloja el test ni se saltea.

## 3. B-938: un plugin pesado hace más lento el arranque

- **Qué pasa:** el plugin «Orgánico» importa scipy al cargarse (`omnicad_plugin_organico/campos.py:9`), y el
  arranque tarda ~0,4 s y ~47 MB más.
- **Su código no está en este repo**, así que no se toca. El arreglo va en OmniCAD, para todos los plugins:
  1. `docs/plugins/README.md`: una regla en «Límites honestos»: lo pesado (scipy, trimesh…) se importa **dentro**
     de la función que lo usa, no arriba del archivo. Con un ejemplo de 3 líneas.
  2. `check_plugin_package` (`clon/omnicad/api/herramientas_plugins.py`) avisa, sin importar el código del plugin,
     si un `.py` del paquete importa arriba de todo uno de estos módulos: `scipy`, `trimesh`, `torch`, `sklearn`,
     `pandas`, `matplotlib`. El aviso dice qué archivo y qué línea. Leé el código con `ast`, no con regex.
  3. El diálogo de instalar (`clon/omnicad/ui/dialogo_plugins.py`) muestra ese aviso en 1 renglón antes de
     confirmar.
- **Tests:** un `.whl` armado en el test con `import scipy` arriba de todo da el aviso con su archivo y su línea; con el
  import dentro de una función, no da aviso.

## 4. B-956: el selector de archivo y la confirmación de Instalar

- **Dónde:** `clon/omnicad/ui/dialogo_plugins.py:160` y `:193` (`getOpenFileName` con carpeta `""`), y el mensaje de
  `:196`, «La copia se guarda aunque canceles», que no se entiende.
- **Arreglo:**
  - El selector abre en la última carpeta usada, guardada en una preferencia. La primera vez abre en Descargas, y
    si no existe, en la carpeta personal.
  - El mensaje queda en 1 renglón claro, por ejemplo: «¿Instalar este plugin? Solo instalá plugins de confianza:
    corren con los mismos permisos que OmniCAD.» Antes, buscá en el código qué hace de verdad «la copia» y no
    prometas algo distinto.
- **Test:** el diálogo pasa por `getOpenFileName` la carpeta esperada (con monkeypatch) y el texto entra en 1
  renglón (UX).

## 5. B-954: quien no lo conoce no encuentra dónde están los plugins

- **Dónde:**
  - la ventana «Secuencias de comandos y complementos» (`clon/omnicad/ui/administrar.py:262`);
  - el grupo COMPLEMENTOS de la cinta (`clon/omnicad/ui/cinta.py:203`);
  - la acción «plugins» (`clon/omnicad/ui/ventana.py:710`).
  Captura de cómo se ve hoy: `evidencias/reportes_pc/2026-12-03_p240c/` (01, 02, 09 y 10).
- **Arreglo:**
  1. En el grupo COMPLEMENTOS de la cinta, un botón «Administrar plugins…» con la clave `plugins` (ícono en `ui/iconos_extra.py`
     y tooltip con su nombre).
  2. En la ventana «Secuencias de comandos y complementos», un botón «Administrar plugins…» que abre el gestor.
  3. El comando de un plugin recién instalado queda arriba de su menú, no último en una lista de ~19.
- **Tests:** el botón de la cinta existe, está habilitado y abre el gestor; el botón de la ventana también. Si sumás
  una clave, regenerá `scripts/claves_comandos.py`.

## 6. Verificar y cerrar

1. Desde `clon/`: `ruff check .` y `../scripts/tests_afectados.py --correr` en verde. Pegá la salida real.
2. B-956 y B-954 tocan la interfaz: pegá la lista de control de `docs/protocolo_ux.md` con evidencia, y una
   captura de cada cambio en Windows a 100 % (regla 20), comparada con las de `evidencias/reportes_pc/2026-12-03_p240c/`.
3. Cada fila resuelta se borra de `docs/seguimiento/bugs.md`. El Registro de `PROJECT_LOG.md` anota el ID y su test
   (300 caracteres como mucho). Cada cambio que el usuario note suma una línea en `CHANGELOG.md` › «No publicada»
   (AGENTS.md › «Novedades»).
4. Sin commit y sin push: entregá `git diff > evidencias/plugins.patch` y un informe de 10 líneas con los hallazgos
   de `ponytail-review`.
5. Tope: 6 iteraciones por bug. Si uno no sale, su fila sigue abierta y dice qué falta; seguí con el siguiente.
