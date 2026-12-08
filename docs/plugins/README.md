# Cómo hacer plugins para OmniCAD

Guía completa, de cero a un plugin complejo. Está escrita para que la siga una persona o una IA sin otra ayuda.
SDK **1.1** (API 1). El código del SDK está en `clon/omnicad/sdk.py`.

## Qué puede hacer un plugin

| Querés… | Usás | Se ve en |
|---|---|---|
| Una función que llama un agente o la terminal | `@plugin.herramienta` | MCP y CLI (`omnicad call`) |
| Un paso nuevo del timeline, con parámetros y recálculo | `@plugin.operacion` | Timeline, receta `.omnicad`, MCP y CLI |
| Una tarjeta con campos, selección en la vista y vista previa | `plugin.comando` | Cinta UTILIDADES › COMPLEMENTOS |
| Un panel que muestra un texto calculado | `@plugin.panel` | Cinta, MCP y CLI |
| Reaccionar cuando se guarda, se abre o cambia el diseño | `@plugin.evento` | — |
| Opciones que la persona cambia y se recuerdan | `plugin.preferencia` | Archivo › Plugins › Preferencias, MCP y CLI |

**Límites honestos:** un plugin es código Python con los permisos de OmniCAD (no hay caja de seguridad), no
importa Qt, no dibuja asas en la vista ni arma widgets propios, y los paneles muestran texto. Los cambios se ven
al reiniciar OmniCAD, la CLI y el servidor MCP.

Importá las bibliotecas pesadas (`scipy`, `trimesh`, `torch`, `sklearn`, `pandas`, `matplotlib`) dentro de la
función que las usa, no arriba del archivo: así el plugin no demora el arranque.

```python
def suavizar(malla):
    from scipy.ndimage import gaussian_filter
    return gaussian_filter(malla, 1)
```

## Empezar en 5 minutos

1. Copiá la carpeta [`ejemplos/plugins/01_simple`](../../ejemplos/plugins/01_simple) a una carpeta tuya.
2. Elegí un **ID**: minúsculas, números y `_`, empieza con letra, hasta 24 caracteres, sin `__` y sin terminar en `_`
   (por ejemplo `mis_medidas`). Renombrá el archivo a `omnicad_plugin_<ID>.py` y cambiá el ID en `pyproject.toml`.
3. Armá el paquete (no hace falta pip ni internet):
   ```bash
   omnicad call pack_plugin folder=/ruta/a/mi_plugin
   ```
   Deja `dist/omnicad_plugin_<...>-py3-none-any.whl` dentro de la carpeta.
4. En OmniCAD: **Archivo › Plugins › Instalar plugin…**, elegí el `.whl`, confirmá, marcá el plugin y **Aceptar**.
5. Reiniciá OmniCAD. Comprobá que cargó:
   ```bash
   omnicad call list_plugins
   ```
   Si `loaded` es `false`, `error` dice por qué, en una línea.

## Los tres ejemplos

Los tres se prueban solos en `clon/tests/test_sdk_ejemplos.py` (empaquetar, instalar, activar y usar).

| Carpeta | ID | Muestra |
|---|---|---|
| [`01_simple`](../../ejemplos/plugins/01_simple) | `medidas` | Herramienta, panel, preferencia y evento |
| [`02_dialogo`](../../ejemplos/plugins/02_dialogo) | `placa` | Operación con tarjeta de 7 campos: longitudes, entero, lista y «Más opciones» |
| [`03_parametrica`](../../ejemplos/plugins/03_parametrica) | `saliente` | Operación que elige una cara, depende de ella y sigue al modelo cuando cambia |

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

## El objeto `plugin`

```python
from omnicad.sdk import Plugin

plugin = Plugin(1, sdk_minimo="1.1", descripcion="Qué hace, en una línea.")
```

- `1` es la versión de la API. Si OmniCAD cambia algo de forma incompatible, sube a 2 y los plugins viejos no cargan,
  con un error que lo dice.
- `sdk_minimo` (opcional): la versión del SDK que necesitás. Las funciones de esta guía piden `"1.1"`. Si la
  OmniCAD instalada es más vieja, el plugin no carga y `list_plugins` dice «El plugin necesita el SDK 1.1».
- `descripcion`: se ve en Archivo › Plugins y en `list_plugins`.
- La variable debe llamarse como dice el punto de entrada (`:plugin`).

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
- Para fallar con un error claro: `from omnicad.api.errores import error` y
  `raise error("INVALID_ARGUMENTS", "El cuerpo tiene que ser sólido.")`.
- Uso: `omnicad call plugin_medidas__volumen_total --doc pieza.omnicad` o, desde un agente, la herramienta MCP del
  mismo nombre.

## Operaciones del timeline

Una operación es un paso del timeline: se guarda en la receta, se recalcula cuando cambian los pasos anteriores o los
parámetros, y entra en deshacer.

```python
from omnicad.nucleo import geometria as geo
from omnicad.timeline.operaciones import ErrorOperacion, Operacion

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

- `ctx.evaluar(expr)` da milímetros (o grados con `ctx.evaluar(expr, ANGULO)`, de `omnicad.timeline.parametros`).
  Así la operación sigue a los parámetros del usuario.
- `estado.cuerpos` es `{id: Cuerpo}` (`.forma` es la forma de OpenCascade, `.nombre`, `.tipo`).
- `estado.nuevo_cuerpo(self.id, forma)` crea un cuerpo. Para unir o cortar contra uno existente:
  `aplicar_resultado(estado, ctx, self.id, forma, "unir" | "cortar" | "intersecar" | "nuevo", objetivo=id_cuerpo)`.
- La geometría sale de `omnicad.nucleo.geometria` (`caja`, `cilindro`, `trasladar`, `cortar_varias`, `unir_todos`,
  `volumen`, `centro_masa`, `es_valida`…).
- Para fallar: `raise ErrorOperacion("mensaje claro en español")`. El paso queda en rojo con ese texto.

**Reglas de oro** (si no, el modelo cambia solo al abrirlo otro día):

1. Determinista: el mismo `self.p` y el mismo estado dan la misma forma. No leas preferencias, la hora ni archivos
   dentro de `ejecutar`.
2. No cambies `self.p` ni las formas que recibís: creá formas nuevas.
3. Si usás algo de otro paso (una cara, un cuerpo, un boceto), declaralo en `dependencias()` (ver la sección
   de selección).
4. Las operaciones pesadas pueden dar una previa aproximada: `PREVIA_APROXIMADA = True` y, en `ejecutar`,
   `getattr(ctx, "previa_aproximada", False)`. Al aceptar siempre se calcula la forma exacta.

Desde un agente: `run_operation` (`type`, `params`) agrega el paso, `edit_feature` lo cambia y `describe_operation`
muestra sus parámetros. Un archivo que usa un plugin que no está activo no se abre (para no perder pasos): avisa
«Falta activar el plugin <ID>: Archivo › Plugins…, marcalo y reiniciá OmniCAD».

## Tarjetas: el diálogo de la operación

```python
plugin.comando(Placa, [
    ("ancho", "Ancho", "longitud"),
    ("agujeros", "Cantidad de agujeros", "entero", {"minimo": 1, "maximo": 50}),
    ("forma", "Forma", "opciones", {"opciones": {"redondo": "Redondo", "cuadrado": "Cuadrado"}}),
    ("margen", "Margen", "longitud", {"ayuda": "Del borde al primer agujero."}),
], icono="caja", ayuda="Crea una placa con una fila de agujeros.")
```

Cada campo es `(clave de PARAMS, etiqueta, tipo)` o `(clave, etiqueta, tipo, extras)`. El valor por defecto en
`PARAMS` tiene que coincidir con el tipo:

| Tipo | Control | Valor por defecto en `PARAMS` | ¿En `EXPRESIONES`? |
|---|---|---|---|
| `longitud`, `angulo`, `escalar` | Campo con unidades | `"10 mm"`, `"30 deg"`, `"2"` | Sí |
| `entero` | Número entero | `3` (extras `minimo` y `maximo`; por defecto 0 y 100000) | No |
| `opciones` | Lista desplegable | Una de las claves de `opciones` (extra obligatorio: `{clave: texto}`) | No |
| `casilla` | Casilla | `True` o `False` | No |
| `texto` | Texto | `""` o un texto | No |
| `cuerpo` | Elegir un cuerpo en la vista | `""` (se guarda el id) | No |
| `cuerpos` | Elegir uno o más cuerpos | `[]` (lista de ids) | No |
| `cara`, `arista`, `vertice` | Elegir una en la vista | `None` (se guarda la referencia) | No |
| `caras`, `aristas`, `vertices` | Elegir una o más | `[]` (lista de referencias) | No |

- Extra `ayuda`: el texto del tooltip del campo, para todos los tipos.
- Hasta 15 campos. Los primeros **5** se ven y el resto va a «Más opciones» (protocolo de interfaz de OmniCAD):
  poné primero las selecciones y lo imprescindible.
- Los parámetros sin campo conservan su valor al editar el paso.
- `icono`: el nombre de un ícono de OmniCAD (si no existe se usa `caja`) o los bytes de un PNG cuadrado de hasta
  128 × 128 px y 64 KiB.
- La tarjeta usa la vista previa, Aceptar/Cancelar, deshacer y la edición con doble clic del timeline de OmniCAD.
  La clave del comando es el `TIPO`: se le puede poner atajo y sumarlo a la cinta personal.

## Selección y referencias

Lo que se elige en la vista se guarda como una **referencia persistente** (un dict con `tipo`, `cuerpo` y `firma`),
que sigue a la cara aunque el modelo cambie. En la operación:

```python
from omnicad.timeline import entidades as ent

def dependencias(self):
    return super().dependencias() | ent.dependencias(self.p["cara"])

def ejecutar(self, estado, ctx):
    cara = ent.resolver(self.p["cara"], estado)   # .forma, .cuerpo, .plano (None si no es plana)
```

Con `caras`/`aristas`/`vertices` recorré la lista y sumá `ent.dependencias(ref)` de cada una. Un `cuerpo` es su id:
`estado.cuerpos[self.p["cuerpo"]]`. Desde MCP/CLI se pasa el mismo dict en `run_operation`; una manera de obtenerlo
es `refs.referencia(id_cuerpo, subforma, forma)` de `omnicad.nucleo.referencias` (lo usa el ejemplo 3 en su test).

## Paneles

```python
@plugin.panel("resumen", "Resumen de cuerpos", icono="caja", ayuda="Lista los cuerpos y su volumen.")
def resumen(sesion):
    return "\n".join(c.nombre for c in sesion.doc.estado_final.cuerpos.values())
```

La función recibe la sesión y devuelve un texto (hasta 20 000 caracteres). En la ventana es un botón de
UTILIDADES › COMPLEMENTOS que abre una tarjeta con ese texto; para los agentes es la herramienta
`plugin_<ID>__resumen`, que devuelve `{"text": ...}`. Si la función falla, el panel muestra «No disponible: motivo».
La función corre en la ventana al abrir el panel: tiene que ser rápida y no cambiar el documento (para cambiarlo,
usá una herramienta con `modifica=True` o una operación).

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

Los manejadores corren en el mismo hilo que la acción: tienen que ser rápidos. Si fallan, OmniCAD lo anota en el
registro y sigue; nunca corta la acción. No cambies el documento desde un evento.

## Preferencias

```python
plugin.preferencia("decimales", "Decimales", 2, ayuda="Cifras después de la coma.")

valor = plugin.preferencias["decimales"]     # lo guardado o el valor por defecto
```

- Tipos: `bool`, `int`, `float` o `str` (el del valor por defecto). Se guardan en `plugins_preferencias.json` de la
  carpeta de datos de OmniCAD.
- La persona las cambia en **Archivo › Plugins › (elegir el plugin) › Preferencias…**; un agente con
  `get_plugin_settings` y `set_plugin_settings`.
- Úsalas en herramientas, paneles y eventos, **no** en `ejecutar` de una operación (rompería el recálculo).

## Probar mientras lo hacés

- Más rápido que reinstalar: instalá tu carpeta en el entorno de OmniCAD con `pip install -e /ruta/a/mi_plugin`
  y arrancá con la variable `OMNICAD_PLUGINS=<ID>` (varios, separados por comas). Con la variable puesta,
  Archivo › Plugins queda de solo lectura.
- `omnicad call list_plugins` dice qué cargó y, si no cargó, el motivo exacto (qué campo, qué tipo, qué versión).
- `omnicad call check_plugin_package path=dist/<archivo>.whl` revisa el paquete sin ejecutar su código. Si encuentra
  una importación pesada fuera de una función, avisa con el archivo y la línea. Al instalar, podés verlos en
  «Mostrar los detalles…» antes de confirmar.
- Un test con pytest: copiá el patrón de `clon/tests/test_sdk_ejemplos.py` (empaqueta, instala en una carpeta
  temporal, activa y llama `run_operation`). Comprobá un número (volumen, caja envolvente) y `geo.es_valida`.

## Actualizar, desactivar y eliminar

Guardá tus diseños y cerrá las otras sesiones de OmniCAD, CLI y MCP. En Archivo › Plugins: desmarcá el plugin,
Aceptar y reiniciá. Después elegilo y usá **Actualizar plugin…** (mismo ID) o **Eliminar plugin…**. Marcalo de nuevo
y reiniciá. Los diseños que usan sus operaciones no se abren mientras falte el plugin. Instalar, activar, actualizar y
eliminar una rueda `.whl` son decisiones de la persona: no hay herramientas MCP ni CLI para eso, a propósito.

Los plugins nativos `.omplugin` (motores de Windows o Linux que corren fuera de OmniCAD, P-268) se instalan, actualizan y
quitan en la misma ventana o con `install_native_plugin`, `update_native_plugin` y `uninstall_native_plugin`. Ninguna
herramienta los autoriza: quedan inactivos hasta que la persona revisa sus permisos, licencias y límites y los autoriza
en Archivo › Plugins. Cada versión nueva pide autorizar de nuevo; la configuración se conserva.

## Plugins nativos: motores de Windows y Linux

Ejemplo completo, con fuentes y pasos para compilarlo sin red: [`motor_nativo`](../../ejemplos/plugins/motor_nativo)
(un motor en Rust que usa su propia biblioteca, DLL en Windows o `.so` en Linux, lee un recurso y la configuración,
y escala una malla STL).

**El paquete `.omplugin`.** Es un ZIP con `manifest.json` en la raíz y el resto de los archivos. Todo funciona sin red:
OmniCAD no descarga nada al instalar ni al correr, y el ejemplo se compila con `cargo build --release --offline`.

| Clave del manifiesto | Qué lleva |
|---|---|
| `format`, `id`, `version` | `1` (anterior), `2` (puertos con nombre), `3` (datos), `4` (formatos científicos) o `5` (autopruebas), ID y `x.y.z` |
| `platform` | `win-amd64` (EXE de Windows de 64 bits) o `linux-x64` (ELF x86-64). Un paquete de otra plataforma se rechaza con un aviso; en macOS no corre ninguno |
| `compat` | `{"omnicad": ">=0.4", "sdk": "2"}`: versión mínima de OmniCAD y del SDK. Si no alcanza, no se instala |
| `permissions` | Lista de: `motores` (correr el motor), `solidos` (STEP), `mallas` (STL), `aplicar_resultados` (agregar al documento) |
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
argumentos son tipados y se validan antes). Para ejecutar exige aislamiento real de archivos y red además de los límites.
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
OmniCAD; en Linux nunca se recurre a ejecución sin aislamiento. En Windows, mientras
AppContainer/LPAC no esté verificado (P-290), Correr tarea sigue disponible con el Job
Object, que impone los topes, y la tarjeta, la CLI y el MCP muestran el aviso «Sin
aislamiento de red ni de archivos en Windows».

El SHA-256 no prueba quién publicó el paquete (P-269). Instalá solo plugins de
autores de confianza. No es protección contra un núcleo vulnerable ni contra una cuenta
anfitriona ya comprometida. El límite de disco sigue siendo por vigilancia, no cuota dura.
La aceptación integrada en WSL y Windows permanece pendiente (ver informe P-271).

**Geometría (formato 1).** Una tarea declara `input` y `output` (`step`, `stl` o nada). El motor nunca recibe el documento vivo:

| Paso | Qué pasa | Permiso |
|---|---|---|
| Entrada | OmniCAD escribe una copia de los cuerpos elegidos en `{entrada}` (STEP: sólidos y superficies; STL: también mallas) | `solidos` (STEP) o `mallas` (STL) |
| Salida | El motor escribe `{salida}`. OmniCAD la lee y la valida: STEP válido o STL de hasta 2.000.000 de triángulos, a menos de 1 km del origen, hasta 256 MiB (STEP) o ~95 MiB (STL) | el mismo del formato |
| Aplicar | Agrega UN paso nuevo (Operación base o Insertar malla) con la geometría guardada en el archivo: los cuerpos de antes quedan, se deshace con Ctrl+Z y el archivo se abre aunque el plugin no esté | `aplicar_resultados` |

Sin `aplicar_resultados` el resultado se puede ver y exportar, pero no entra al documento.

**Dónde se corre una tarea.** La misma tarea, con su estado, avance, Cancelar y resultado, desde cuatro lugares. Ninguno
puede autorizar un plugin: eso lo hace solo la persona en Archivo › Plugins › Autorizar.

| Desde | Cómo |
|---|---|
| La ventana | Archivo › Plugins, elegí el plugin y **Correr tarea…**: tarea, cuerpos y valores (5 a la vista, el resto en «Más opciones»), barra de avance, Cancelar, y al terminar **Aplicar** o **Exportar…** |
| MCP y Asistente | `list_plugin_tasks`, `start_plugin_task`, `get_plugin_task` (estado y avance), `cancel_plugin_task`, `get_plugin_task_result` (`apply` y/o `export_path`) |
| CLI | `omnicad plugin-task <plugin> <tarea> [clave=valor…] --doc pieza.omnicad --bodies c1 --apply` espera mostrando el avance; Ctrl+C cancela. `start_plugin_task` no sirve en `call` ni `batch`: el motor se corta cuando termina el proceso |

Los trabajos viven en memoria mientras OmniCAD (o la CLI) está abierto: se guardan los últimos 10 terminados.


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
describen y exportan (visualización en el visor: P-283); nunca se envían a una máquina.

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
Al autorizar el plugin en Archivo › Plugins, se ejecutan las autopruebas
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
| `Falta activar el plugin <ID>` (al abrir) | Activá ese plugin y reiniciá |

## Lista de control antes de compartirlo

- [ ] `pack_plugin` arma el `.whl` y `check_plugin_package` lo da por válido.
- [ ] `list_plugins` muestra `loaded: true` y ningún `error`.
- [ ] Cada operación da el mismo resultado al reabrir el archivo y al cambiar un parámetro.
- [ ] Cada error dice qué hacer, en español y en un renglón de hasta 60 caracteres.
- [ ] La tarjeta tiene como mucho 5 campos a la vista y una `ayuda` corta.
- [ ] Un test con un resultado numérico.

## Para una IA que hace un plugin

Seguí esta guía en orden: copiá el ejemplo más parecido de `ejemplos/plugins/`, cambiá el ID en los tres lugares
(`pyproject.toml`, nombre del módulo y prefijo de `TIPO`), escribí el código, armá el paquete con `pack_plugin` y
pedile a la persona que lo instale y lo active en Archivo › Plugins (vos no podés). Después de reiniciar, verificá con
`list_plugins` y probá cada herramienta u operación con un resultado numérico. No pongas `__` en los nombres, no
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
exige el aislamiento de P-271, en Windows se conserva el Job Object y el aviso
de P-290. No implica que todo CPython o toda biblioteca de terceros funcione.

La inspección e instalación no ejecutan código. Se exige declarar una
autoprueba por motor Python (formato 5 de autopruebas). La tarjeta Autorizar
muestra Python incluido y se aplica la autorización de motores por versión.
La versión declarada no es una verificación de funcionamiento: el diagnóstico
autorizado es la comprobación dinámica.

- MCP: get_plugin_python_runtimes(plugin), consulta estática sin ejecutar;
  check_plugin_package, list_plugins, list_plugin_tasks y diagnose_native_plugin
  muestran los metadatos cuando corresponde.
- CLI: omnicad plugin-python ID --json; ejecutar con plugin-task como siempre.
- UI: Archivo › Plugins › Autorizar y Correr tarea muestran el Python incluido.

[Ejemplo offline](../../ejemplos/plugins/python_externo/README.md): empaquetar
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
OmniCAD ni se promete aislamiento de archivos/red de Windows (P-290).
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

[Ejemplo NumPy offline](../../ejemplos/plugins/python_externo/README.md):
calcular la suma de cuadrados de [1,2,3] y leer 14 como JSON.
