# AGENTS.md — manual para agentes IA que programan en OmniCAD

## Qué es OmniCAD
CAD 3D paramétrico en Python (PySide6 + OpenGL, kernel OpenCascade vía `cadquery-ocp`), **orientado a la
impresión 3D**. Está inspirado en Fusion 360 (se copia su flujo y sus comandos cuando sirve) pero con sus
características propias, no es una copia. **Lo más importante de la app (Gerardo, 2026-12-12): el usuario crea sus
propias herramientas con plugins** (SDK de plugins; MCP y CLI incluidos): la app trae la base y cada uno arma el resto.
Re-implementación limpia: timeline de operaciones con parámetros, bocetos con solver de
restricciones, archivos `.omnicad` (ZIP con receta JSON). Python 3.12. Repo público:
https://github.com/JerryblackVe/OmniCAD (GPL-3.0 o posterior).
Nota: se llamaba FusionClone hasta el 2026-10-09; los `.fclone` viejos se siguen abriendo.

## Reglas absolutas
- Se puede usar el análisis de programas de referencia (Fusion 360, Rhino, Grasshopper…) guardado en
  `analisis auto/` (fuera de git) para mejorar OmniCAD (Gerardo, 2026-11-19): lo que sale de la ingeniería inversa de esos
  programas (informes, métodos, fórmulas, constantes, datos medidos y prototipos escritos a partir del método) se usa directo, citando el origen en el
  docstring. El código descompilado también se puede copiar solo si es útil, ahorra tiempo, trabajo o tokens y beneficia al proyecto, citando el origen; si no, se reescribe como código nuevo de OmniCAD. Código GPL
  (p. ej. Blender) también, citando el origen.
- TODO en español: código, docstrings, comentarios, mensajes de error, nombres.
- No gastar en APIs pagas sin pedido explícito del usuario. No instalar paquetes sin permiso.
- Git: no commitear ni hacer `push` si no te lo piden (el coordinador commitea al verificar: ver CLAUDE.md). Nunca subir `privado/`, `analisis/` ni `evidencias/`
  (están en `.gitignore`: no los fuerces con `git add -f`).
- Todo dentro de la carpeta del repo. Unidades: milímetros y grados.
- Otros agentes trabajan EN PARALELO: tocá solo los archivos que te asignaron; si necesitás un cambio
  en otro, anotalo en el informe, no lo hagas.
- No digas "listo" sin correr la verificación y pegar su salida real.
- Skills obligatorias (invocadas, no solo nombradas): la lista vive en `docs/brief.md` › punto 1 (`ponytail` al
  empezar: el cambio más chico que resuelve la tarea completa; `ponytail-review` antes de dar por terminado).
- **Reglas de nivel 1 para quien programa** (resumen; texto completo en CLAUDE.md, que OpenCode no lee): un ítem por
  sesión, y lo hallado fuera del ítem va como fila nueva en `docs/seguimiento/` (3); modelo justo, solo
  `tests_afectados.py --correr`, mensajes cortos, leer solo la sección necesaria (4); nada es «listo» sin ruff y tests
  verdes con salida real (5); inspirarse en Fusion sin copiarlo, leyendo `docs/fusion_docs/` antes de arreglar; gana lo simple (6); toda herramienta nueva
  con su versión MCP/CLI, test y doc (10).
- **UI (regla 14)**: toda tarjeta, panel, diálogo, cinta o ayuda nueva o cambiada cumple [docs/protocolo_ux.md](docs/protocolo_ux.md): una tarjeta por tarea, máximo 5 campos visibles, el resto en «Más opciones», Aceptar abajo a la derecha, errores en el dibujo y en 1 renglón, tooltip con nombre en todo ícono, atajo y cinta editables. Al terminar, pegá su «Lista de control» con evidencia. Estilos solo desde `ui/temas.py` (nada de `#rrggbb` ni `border-radius` sueltos).
- Errores del núcleo: `raise geo.ErrorGeometria("mensaje claro en español")`
  (`from . import geometria as geo` dentro de `nucleo`).
- Funciones PURAS del núcleo: reciben formas OCC, arrays numpy, `geo.Plano` o números; devuelven formas
  OCC (o dicts). Sin Qt y sin timeline. Docstring: a qué comando de Fusion equivale.
- OCP: los métodos estáticos llevan sufijo `_s` (p. ej. `BRepGProp.VolumeProperties_s`).
- Para replicar un comando de otro programa, mirá su documentación pública y el análisis de
  `analisis auto/`, y replicá sus opciones y su comportamiento. **Para Fusion 360, la fuente principal es
  `docs/fusion_docs/` (cómo buscar: `docs/coordinacion.md` › ayuda de Fusion)**: leé el artículo antes de
  corregir un bug o agregar un faltante.

## Seguridad
- Nunca commitear secretos (tokens, claves, contraseñas): van en variables de entorno; `.env*` ya está
  en `.gitignore`. Si un secreto se subió por accidente, avisalo: hay que revocarlo (borrarlo del
  historial no alcanza).
- Validar toda entrada de archivo: un `.omnicad` (o un STEP/SVG/DXF importado) es un archivo de OTRO:
  tope de tamaño por miembro del ZIP (`io_archivos/proyecto.py` › `TOPE_MIEMBRO_ZIP`) y nunca
  `extractall` con rutas sin sanear.
- Lo que manda un agente o un archivo no llega a `eval`/`exec` fuera de los lugares designados.
  `execute_code` es una excepción BY DESIGN: corre con transacción atómica, timeout y en UN hilo —
  no le armes caminos que salteen eso.
- El servidor MCP con `--http` y el puente en vivo escuchan SOLO en 127.0.0.1 y exigen token
  (`mcp_http.json` / `puente.json`): no los expongas a la red, no los reenvíes ni los loguees.
- Al tocar el arranque del servidor o el protocolo de red, dejá el test que pruebe el rechazo sin
  token (patrón: `tests/test_servidor_mcp.py`).
- Subir solo con los chequeos locales en verde (ruff, la suite nocturna y el escaneo de secretos): un push a main
  no dispara la CI. Nada se empuja «para ver si anda».

## Mapa de carpetas
| Ruta | Qué hay |
|---|---|
| `clon/OmniCAD.py` | Entrada de la app |
| `clon/omnicad/nucleo/` | Geometría OCC pura: `geometria.py` (estilo de referencia), sólidos, malla, superficies, análisis, fijaciones |
| `clon/omnicad/timeline/` | Parámetros, `documento.py`, `operaciones.py` (base) y `ops_*.py` (una familia de operaciones por archivo) |
| `clon/omnicad/restricciones/` | Boceto 2D y solver (scipy) |
| `clon/omnicad/io_archivos/` | `.omnicad`, STL/OBJ/STEP, DXF, SVG, autoguardado |
| `clon/omnicad/grafo/` | Programación visual sin ventana (árboles de datos, nodos, motor); doc en `docs/grafo.md` |
| `clon/omnicad/ui/` | PySide6: `ventana.py`, `cinta.py`, `visor3d.py`, paneles, boceto en 3D |
| `clon/omnicad/ui/comandos/` | Un módulo por familia de comandos con diálogo (`CATALOGO`) |
| `clon/tests/` | pytest (un `test_*.py` por área) |
| `docs/` | Índice de todo en `docs/README.md`. Estado (bugs, faltantes, mejoras) en `docs/seguimiento/`; especificación de faltantes en `brechas_*.md`; planes `plan_*.md`; `agentes/` (MCP y CLI) |
| `plugins_de_fabrica/` | Fuente de los plugins que vienen con la app, instalados y activos al primer arranque (`<id>/` = carpeta de plugin; lista en `omnicad/sdk_fabrica.py`; la rueda se arma en el instalador, no va a git; `docs/plugins/README.md`) |
| `ejemplos/agentes/` | Ejemplos ejecutables para agentes (batch, script, receta) |
| `.claude/skills/omnicad/` | Skill `omnicad` para agentes (la instala `omnicad setup`, igual que `omnicad-plugins/`: cómo hacer un plugin, y `omnicad-lazy/`: control PASS/FAIL para modelos flojos). Al lado, `omnicad-test/`: probar el programa y anotar los hallazgos (no la instala `setup`) |
| `scripts/` | Utilidades: capturas de pantalla de OmniCAD; `turno.py` (comandos pesados de a uno); `vps.py` (`ejecutar`: tarea de OpenCode en la VPS, sola de punta a punta; `abrir`/`cerrar` a mano); `fusion_docs.py` (buscar en la ayuda de Fusion); `prueba_ui/` (prueba de la ventana como usuario, ver CLAUDE.md); `bench_booleana.py` (tiempo de Nuevo / Unir / Cortar / Intersecar por etapa); `bench_empalme.py` (Empalme o Chaflán de una caja por etapa: kernel, ventana, proceso aparte); `bench_vaciado.py` (previa de un Vaciado de 2 cuerpos reglados por etapa); `bench_engrosar.py` (Engrosar y Desfasar «agudo» de superficies en solevaciones, cada caso en un proceso aparte con tope); `vigia_opencode.sh` (vigía de la cola de OpenCode: destraba y encadena las corridas; hoy a mano / en la PC, ver [docs/coordinacion.md](docs/coordinacion.md)); `bench_nativo.py` (Zstandard del `.f3d` y BVH de rayos, con y sin Rust: `OMNICAD_SIN_RUST=1`); `generar_tablas_rosca.py` (rehace `nucleo/tablas_rosca.py` desde los XML de Fusion instalados); `chequeo_kernel.py` (aviso nocturno si hay cadquery-ocp u OpenCascade nuevo; solo lee metadatos, no actualiza solo); `auditoria_tarjetas.py` (arma cada comando offscreen y lista las tarjetas que rompen UX-1, 5, 7 y 9; informe, no falla), `caza/` (cazador automático de errores: `cazar.py rapida|noche|tema|repetir`); `suite_pc.py` (suite completa en la PC por lotes de archivos, de a uno y sin ventana: poca memoria; deja los rojos en `evidencias/suite_pc_<fecha>/resumen.txt`); `probar_todo.py` (todas las pruebas automáticas de a una y un informe en `evidencias/probar_todo_<fecha>/`: `--rapido`, `--noche [--horas N]`, `--seguir`); `verificar_sdk_empaquetado.py` (SDK en la app congelada de `instalador/dist` como en una PC limpia y sin red: instala, autoriza, corre el motor de `clon/tests/plugins_prueba/motor_nativo`, actualiza y desinstala); `registrar_uso_video.py` (PC con Windows: anota en un JSONL local clics, arrastres, rueda y teclas hechos sobre OmniCAD mientras graba OBS, para el montaje del video); `miniatura_windows.ps1` (pide a Windows la miniatura de un `.omnicad`); `winvm/winvm.sh` (Windows 11 de prueba dentro del servidor de Oracle) y `winvm/vm_mouse.py` (mouse, teclado y foto de esa VM por VNC en 127.0.0.1; ver [docs/coordinacion.md](docs/coordinacion.md)); `diagnostico_b418.py` (dónde se traba el trabajador de previas en Windows, con informe); `diag_trabajador.py` (qué tenía el proceso aparte al llegar cada pedido, sin y con caché de apertura; envuelve a `medir_unir.py`); `suite_rapida.sh` (suite o lista de tests, un archivo por proceso: una caída no corta la corrida); `estado.py` (discos, memoria, carga y ramas sin integrar; avisa solo lo que pasa un tope); `podar_registro.py` (saca repetidos de `PROJECT_LOG.md` y archiva lo viejo); `winvm/` (Windows de prueba dentro del servidor de Oracle: instalar, copiar un commit, preparar y correr; ver [docs/coordinacion.md](docs/coordinacion.md)); `piezas_reales.py` (prueba fija con piezas reales de Gerardo, en la PC: recalcula una copia y compara cuerpos y volumen con lo medido; los datos quedan en `evidencias/`) |
| `PROJECT_LOG.md` | Bitácora (Registro) y "Lecciones aprendidas" |

**`nucleo/`, `timeline/`, `restricciones/` e `io_archivos/` NO importan Qt** (comprobado: cero
`PySide`/`QtCore`/`QtGui` ahí). Mantenelo: solo `ui/` conoce Qt.

## Cómo correr la app
Desde `clon/`, con el Python del venv: `.venv/Scripts/python.exe` en Windows, `.venv/bin/python` en Linux y macOS
(en Linux, las librerías del sistema que pide Qt están en el README › «Correrlo desde el código»):
- `OmniCAD.py` abre la app; `OmniCAD.py proyecto.omnicad` abre un proyecto.
- `OmniCAD.py --ejemplo` abre con el modelo de ejemplo.
- `OmniCAD.py --prueba-humo` prueba automática de la interfaz (sale con 0 si pasa).

## Cómo verificar
Tests rápidos (tope, lista de lentos y orden de `tests_afectados.py`): [docs/coordinacion.md › Protocolo de tests rápidos](docs/coordinacion.md#protocolo-de-tests-rapidos).
Desde `clon/` (shell Bash; en Linux, `.venv/bin/python` en lugar de `.venv/Scripts/python.exe`):
```
.venv/Scripts/python.exe -m ruff check .
../scripts/tests_afectados.py --correr
```
La suite completa (`pytest -q`) y la humo (`OmniCAD.py --prueba-humo`) no las corre la sesión: corren cada
noche (CLAUDE.md › «Pruebas pesadas de noche»).
El criterio de ruff (F, B023, B905) vive en `clon/pyproject.toml` › `[tool.ruff.lint]`: `ruff check .` lo
toma solo de ahí, sin `--select`.
**Memoria:** la suite completa y la prueba de humo (abren ventanas OpenGL) usan mucha memoria: se corren de a
UNA a la vez. Para verificar tu cambio, desde `clon/` corré `../scripts/tests_afectados.py --correr`: elige por el
grafo de imports los tests que tu cambio afecta y los corre con turno (no se eligen tests a ojo). Si elige más de 15 grupos (cambios en el núcleo), corré solo los tests de tu ítem y los de los archivos que importan directo lo que tocaste (`grep -rl "import <módulo>\|from .* import <módulo>" tests/`), con turno; la suite completa va al cierre nocturno (CLAUDE.md › regla 4). Con varios agentes, cada
comando pesado va con turno (cuántos a la vez: CLAUDE.md › «Dónde se trabaja»; corta a los 900 s; en Windows, tope de 3 GB de memoria):
`.venv/Scripts/python.exe ../scripts/turno.py -- .venv/Scripts/python.exe -m pytest tests/test_x.py -q`
(cada pytest reserva ~1 GB aunque use 350 MB de RAM).
**Prueba de humo:** no mueve el cursor real ni pide el foco (P-60): con `OMNICAD_PRUEBA_VENTANA=minimizada` corre transparente mientras se usa la PC. Todo paso nuevo usa `_mover` (movimiento simulado), nunca `QTest.mouseMove` ni `QCursor.setPos`.
Una prueba suelta: `pytest tests/<archivo>.py -q`. Cada función del núcleo lleva al menos una prueba con
un resultado numérico (volumen, área, caja envolvente) y `geo.es_valida(forma)`; rápidas (< 3 s).

**Definición de terminado** (de la sesión; la suite completa y la humo corren cada noche, aunque se toque la UI):
ruff limpio y `tests_afectados.py --correr` verde,
entrada nueva en `PROJECT_LOG.md`, `docs/seguimiento/` al día (lo resuelto, borrado; lo nuevo, agregado) y lección
anotada si hubo un error verificable. Sin archivos sueltos: nada de informes, capturas o temporales en la raíz. Si tocaste UI: lista de control de `docs/protocolo_ux.md` pegada con evidencia. Ningún comando deja la ventana sin responder más que `UMBRALES["bloqueo_ui_ms"]` de `registro_uso/detector.py`, y `tests/test_fluidez.py` queda verde (F11).

## Receta A: agregar una operación al timeline
Modelo: `OpFijacion` en `clon/omnicad/timeline/ops_fijacion.py`; base `Operacion` en `timeline/operaciones.py`.
1. En un `ops_*.py` (nuevo o existente), subclase de `Operacion` con: `TIPO` (clave única de la receta),
   `ETIQUETA`, `ICONO` (símbolo de una letra), `PARAMS` (dict de valores por defecto, serializable a JSON),
   `EXPRESIONES` (claves de `p` que son expresiones y pueden usar parámetros).
2. `ejecutar(self, estado, ctx)`: lee `self.p`, evalúa con `ctx.evaluar(expr)`, resuelve referencias con
   `_resolver(ref, estado)`, crea cuerpos con `estado.nuevo_cuerpo(...)` o `aplicar_resultado(...)`.
   Errores: `raise ErrorOperacion("mensaje en español")`. NUNCA modificar `self.p` al ejecutar (ver lecciones).
3. Si depende de otros pasos, sobrescribir `dependencias()` (ver `OpPlano`).
4. Al final del módulo: `registrar_operacion(MiOp)`.
5. Archivo `ops_*.py` nuevo: agregarlo al `from . import (ops_calibracion, ...)` al pie de `operaciones.py`
   (cerca del final del archivo), o la receta no lo carga.
6. Prueba en `clon/tests/` (patrón de `tests/test_fijaciones.py`) y, si tiene diálogo, receta B.

## Receta B: agregar un comando a la interfaz
Modelo: `InsertarFijacion` en `clon/omnicad/ui/comandos/fijacion.py`; base `Comando` en `ui/comando.py`.
1. Clase `Comando` con `CLAVE`, `TITULO`, `ICONO`, `CLASE_OP` (la operación que crea/edita), `AYUDA`.
2. `campos(ctx)` devuelve campos de `ui/comando.py`: `Seleccion`, `Expresion`, `Opciones`, `Casilla`,
   `Entero`, `Texto`, `Info` (`visible_si=` para mostrar según otros valores).
3. `construir(v, ctx)` valida (`exigir(...)`) y devuelve `self.crear_op(MiOp, v, ctx, **params)`;
   `desde_op` carga los valores al editar (doble clic en el timeline vía `POR_TIPO`).
4. Registrar: `registrar(MiComando)` al final; módulo nuevo → agregarlo al import de
   `ui/comandos/__init__.py`. La ventana crea una `QAction` por cada clave de `CATALOGO`. Comando nuevo: regenerar la lista de claves de la API con `clon/.venv/Scripts/python.exe scripts/claves_comandos.py` (`tests/test_claves_comandos.py` lo exige).
5. Botón en la cinta: `_i("Texto", "clave")` en el grupo/pestaña de `ui/cinta.py` (p. ej. `INSERTAR`).
   Sin clave el ítem queda GRISADO: regla de honestidad, nunca un botón activo que no hace nada.
6. Ícono: función en `ui/iconos_extra.py` y su entrada en el dict de íconos (ver `_fijacion`).
7. Prueba en `tests/test_comandos*.py` y `tests_afectados.py --correr` (la humo corre de noche).

## Herramientas para agentes (MCP y CLI)
Documentación completa: [docs/agentes/README.md](docs/agentes/README.md) (conectar un agente, CLI, guía de diseño,
modo en vivo y la lista de herramientas). Plan y estado: [docs/plan_mcp_cli.md](docs/plan_mcp_cli.md).
`clon/omnicad/api/`, sin Qt y sin `mcp`, es el catálogo ÚNICO del que salen el MCP (`omnicad-mcp`), la CLI (`omnicad`) y la doc.

**Receta C: agregar una herramienta** (detalle en el docstring de `api/registro.py`):
1. Escribí una función en `api/herramientas_<grupo>.py` con `@herramienta("nombre_snake", "grupo", "descripción", modifica=...)`. Los módulos `herramientas_*` se registran solos.
2. El primer argumento es la `Sesion`. Los demás llevan anotación de tipo (`str`, `int`, `float`, `bool`, `list[...]`, `dict`, `Literal[...]`, `X | None`, `Expr`) y son opcionales si tienen valor por defecto.
3. Docstring: una línea `parametro: descripción` por cada parámetro. Los tests exigen todas.
4. Idiomas:
   - nombres de herramientas, parámetros y claves del resultado en inglés;
   - textos en español.
5. Para fallar: `error("KIND", "mensaje", *pistas)`. Un kind nuevo se agrega en `errores.PISTAS`. Para avisar sin fallar: `sesion.avisar(texto)`.
6. Para buscar pasos o cuerpos: `sesion.paso(ref)` y `sesion.cuerpo(ref)`, que aceptan id o nombre.
7. `modifica=True` hace la llamada atómica y la convierte en UN paso de deshacer (`Sesion.transaccion`).
8. Para llamar una herramienta: `api.llamar(sesion, "nombre", {...})`. Siempre devuelve `{"ok": ...}` y nunca lanza.
9. Regenerar la doc: `omnicad tools --markdown --output docs/agentes/herramientas.md` (desde la raíz del repo).
   El archivo es generado: no se edita a mano, y `tests/test_doc_agentes.py` falla si quedó viejo.

## Registrar el trabajo
**Pendientes: una sola fuente de verdad.** Todo lo que falta resolver vive en `docs/seguimiento/` (`bugs.md`,
`faltantes.md`, `mejoras.md`, `despues.md`; método en su `README.md`). Las listas tienen SOLO lo pendiente. Reglas:
- Antes de decir qué está hecho o qué falta, se comprueba en el código y los tests: el log y la memoria envejecen.
- Bug, faltante o mejora nueva: fila nueva en su lista con el siguiente ID libre y su nivel de prioridad (`docs/seguimiento/README.md`, «Columnas»).
- **Al resolverse, la fila se borra** al integrar el arreglo (la rama del ítem no toca estos archivos: `docs/brief.md`, punto 8) (también su ficha de «Detalle» y su ID en
  las tablas del `README.md` de seguimiento), y el Registro de `PROJECT_LOG.md` anota el ID y la prueba que lo cubre.
  `tests/test_seguimiento.py` falla si queda una fila con estado de cerrado o si una evidencia nombra un test que
  no existe.
- Los `docs/brechas_*.md` y `docs/plan_*.md` son especificación: no llevan estados que contradigan el seguimiento.
- Documento nuevo, movido o borrado: se actualiza `docs/README.md` (índice) en el mismo commit.

**Novedades (`CHANGELOG.md`, única fuente; Gerardo, 2026-12-05):** la Release de GitHub copia la sección de su
versión (`scripts/notas_version.py`) y el README solo enlaza. Nada de eso se escribe a mano por separado.
- **Qué entra:** lo que el usuario note: función nueva, cambio que se ve, bug que se veía y ya no, velocidad medida.
  No entran tests, docs internas, seguimiento ni cambios por dentro.
- **Cuándo:** en el mismo commit que el cambio, en «No publicada», bajo `### Agregado`, `### Cambiado` o
  `### Corregido`. Si el tema ya tiene línea, se amplía esa línea en vez de sumar otra.
- **Cómo:** una línea `- **Tema:** qué puede hacer ahora el usuario.` En sus palabras, sin IDs, sin nombres de
  funciones ni de archivos. No se nombran otros programas de CAD ni sus empresas
  (tampoco en el README, la página ni las Releases). Cifras solo medidas, antes → después, con «(Windows)» si se midió ahí.
- **Al publicar:** la lista de `instalador/README.md` › «Publicar una versión».

**Hoja de ruta pública:** el README (sección «Contribuir y hoja de ruta», y su par en `README.en.md`) resume por tema lo que
falta para que cualquiera pueda tomar algo. Cuando un tema entero se termina o aparece uno nuevo en el
seguimiento, se actualizan los dos README en el mismo turno (una línea por tema, sin detalle técnico).

En `PROJECT_LOG.md`, al terminar:
- **Registro** (sección `## Registro`, una viñeta por tarea):
  `- **AAAA-MM-DD · Fase/tema.** Qué se hizo, archivos clave, verificación (pytest N OK, ruff limpio), bugs hallados y corregidos.`
- **Lección** (sección `## Lecciones aprendidas`, solo con señal verificable: corrección del usuario,
  test que falló, hallazgo con archivo y línea):
  `- [AAAA-MM-DD] Regla accionable en una línea. · Evidencia: test/archivo/comando que lo prueba.`
- Antes de aplicar una lección que nombra un archivo, función o flag, comprobá que siga existiendo.
- Informe final al orquestador: 10 líneas como mucho (CLAUDE.md › Protocolo de ahorro, punto 5): qué se hizo, firmas
  públicas nuevas, limitaciones honestas, salida real de pytest y ruff y los hallazgos de `ponytail-review`.
- **Tamaño del Registro:** entrada de 300 caracteres como mucho. El Registro conserva 2 días; en el cierre diario el
  coordinador mueve lo viejo a `docs/historial/registro_AAAA-MM.md`. Una lección por tema, sin repetir.
