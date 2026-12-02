# OmniCAD para agentes IA: empezá acá

OmniCAD es un CAD 3D paramétrico en Python (kernel OpenCascade). Un agente IA lo puede usar para **diseñar piezas**
y para **desarrollar el programa**, sin abrir la ventana o mirándola en vivo.

- Diseño: boceto, extruir, empalmar, agujeros, patrones, medir, ver una imagen, exportar a STL o STEP.
- Todo es una receta: parámetros y pasos que se recalculan enteros con cada cambio.
- Unidades: milímetros y grados.

## Tres vías, la misma API

| Vía | Para qué | Doc |
|---|---|---|
| Servidor MCP (`omnicad-mcp`) | agentes que hablan MCP: Claude Code, Claude Desktop, OpenCode, Cline CLI, Codex, Cursor, Gemini CLI, VS Code | [conectar.md](conectar.md) |
| CLI (`omnicad`) | agentes sin MCP, scripts y pruebas a mano | [cli.md](cli.md) |
| Python (`from omnicad import api`) | scripts propios | [ejemplo](../../ejemplos/agentes/soporte_l.py) |

Las tres salen de un solo catálogo (`clon/omnicad/api/`): una herramienta se define una vez y aparece en las tres.

## Empezar en 3 pasos

1. **Conectá el agente.** Copiá el bloque de tu cliente de [conectar.md](conectar.md). Si no hay MCP, usá la CLI.
2. **Leé la guía.** Pedí `get_guide` con `topic="flujo"` (o leé [guia_diseno.md](guia_diseno.md)): el ciclo es mirar, hacer, ver la imagen, medir, guardar.
3. **Armá una pieza.** Seguí un ejemplo de [ejemplos/agentes](../../ejemplos/agentes/README.md): un soporte en L con agujeros y empalmes, en tres formas.

## Qué doc leer según lo que quieras

| Quiero… | Leé |
|---|---|
| conectar mi agente | [conectar.md](conectar.md) |
| saber cómo se diseña y qué hay que mirar | [guia_diseno.md](guia_diseno.md) |
| usar la terminal | [cli.md](cli.md) |
| ver la lista completa de herramientas y sus parámetros | [herramientas.md](herramientas.md) (generado) |
| que el agente trabaje sobre la ventana abierta | [puente.md](puente.md) |
| ver una pieza armada paso a paso | [ejemplos/agentes](../../ejemplos/agentes/README.md) |
| agregar una herramienta o una operación al programa | [AGENTS.md](../../AGENTS.md) (recetas A, B y C) |
| entender cómo está armado todo | [arquitectura.md](../arquitectura.md#7-capa-de-agentes) |
| el plan y el estado del trabajo | [plan_mcp_cli.md](../plan_mcp_cli.md) |

## Dos modos de trabajo

- **Sin ventana** (por defecto): el agente tiene su propio documento en memoria. Rápido; sirve para pruebas y no necesita la app.
- **En vivo**: la app está abierta y el agente controla ese documento; vos ves cada cambio. Hay que encenderlo a mano. Ver [puente.md](puente.md).

## Cómo responden las herramientas

```
{"ok": true, "result": {...}, "avisos": [...]}
{"ok": false, "error_kind": "OPERATION_FAILED", "mensaje": "...", "pistas": ["..."]}
```

- Decidí con `error_kind` (fijo, en inglés). El `mensaje` y las `pistas` están en español y dicen qué probar.
- Una herramienta que modifica es **un** paso de deshacer y es atómica: si falla, el documento queda igual.
- Las imágenes vuelven como imagen (MCP) o como archivo PNG (CLI): nunca como texto en base64.

## Estado de lo probado

- Probado: la CLI (tests con subproceso), el servidor MCP con un cliente en memoria, los ejemplos (corren dentro de pytest) y que el comando del servidor arranca por stdio.
- **No probado** con el cliente real: ninguna de las configuraciones de [conectar.md](conectar.md). Cada una lo dice.

## Para quien desarrolla el programa

- Las reglas y las recetas están en [AGENTS.md](../../AGENTS.md).
- Verificar un cambio: `omnicad dev check` ([cli.md](cli.md#dev)), o `run_checks` en el MCP con `--dev`.
- Este directorio se mantiene con el programa: `herramientas.md` se regenera con `omnicad tools --markdown --output docs/agentes/herramientas.md` y un test avisa si quedó viejo.

## SDK de plugins (fase 1)

El SDK experimental permite desarrollar herramientas Python sin editar OmniCAD por cada herramienta.
Un paquete separado declara el punto de entrada en su `pyproject.toml`:

```toml
[project.entry-points."omnicad.plugins"]
mediciones = "omnicad_plugin_mediciones:plugin"
```

En `omnicad_plugin_mediciones.py`:

```python
from omnicad.sdk import Plugin

plugin = Plugin(version_api=1)

@plugin.herramienta("doblar", "Duplica una longitud")
def doblar(sesion, longitud: float):
    """longitud: medida en milímetros."""
    return {"longitud": 2 * longitud}
```

Instalá únicamente paquetes de confianza en el entorno de OmniCAD. Para activar el ejemplo,
configurá `OMNICAD_PLUGINS=mediciones` antes de arrancar OmniCAD, la CLI o el servidor MCP.
Podés separar varios IDs con comas. También podés activar paquetes ya instalados desde Archivo › Plugins:
marcá los de confianza, aceptá y reiniciá OmniCAD, la CLI y el servidor MCP. La selección se guarda en
`plugins.json` de la carpeta de datos de OmniCAD; sin selección no se descubre ni carga ningún plugin.
Si `OMNICAD_PLUGINS` está definida, incluso vacía, tiene prioridad y el gestor es de solo lectura.
Reiniciá para aplicar cambios. La herramienta se identifica como `plugin_mediciones__doblar`
en el catálogo `avanzado`. El registro usa la API existente; `modifica=True` activa su transacción.
Los nombres usan minúsculas ASCII, números y guion bajo, empiezan con letra y tienen hasta 24
caracteres; no se admite el separador `__`. El ID del plugin tampoco puede terminar en `_`.
La versión de API debe coincidir. Un fallo de registro no deja herramientas parcialmente registradas.

**Límites:** los plugins son código Python de confianza con los permisos del proceso; no son una
caja de seguridad. La reversión se limita a los registros, no a efectos externos de un paquete.
En modo MCP vivo, el mismo plugin debe estar activo en el servidor y en la aplicación.
Generá los catálogos de referencia (herramientas, comandos, atajos y cinta) con `OMNICAD_PLUGINS`
definida como cadena vacía; con plugins activos la CLI puede listar su API.

### Instalación gráfica de paquetes locales (fase 3)

Archivo › Plugins › Instalar plugin: elegí una rueda local `.whl` de confianza y confirmá la copia.
Luego marcá el plugin, aceptá y reiniciá la app, la CLI y el MCP. Instalar no autoriza el plugin;
la copia permanece aunque canceles el diálogo. Instalar no sustituye un ID instalado ni autorizado.
Esta modalidad admite una rueda `py3-none-any`, con un único punto de entrada `omnicad.plugins`,
un módulo o paquete raíz `omnicad_plugin_<id>` y sus metadatos `.dist-info`; no admite distribución
de dependencias, archivos `.data` ni extensiones nativas. El paquete se conserva como ZIP en
la carpeta de datos `plugins/`, sin pip, sin extracción y sin modificar el entorno Python.
Debe poder importarse desde ZIP (usar recursos de paquete, no rutas físicas al módulo).
La instalación, actualización, eliminación y autorización son decisiones locales de confianza:
no se exponen al MCP ni a la CLI.
Las herramientas del plugin sí aparecen en ambos catálogos tras autorizar y reiniciar.
Los paquetes instalados previamente en el entorno Python siguen siendo compatibles.

**Actualizar o eliminar:** guardá tus diseños, cerrá las otras sesiones de OmniCAD, CLI y MCP,
desmarcá el plugin, aceptá y reiniciá. Elegilo en Archivo › Plugins y pulsá Actualizar plugin o
Eliminar plugin. Confirmá la acción: se aplica al archivo aunque luego canceles el diálogo.
Actualizar valida el mismo ID antes de reemplazar la rueda; si falla, conserva la anterior.
Solo se modifican ruedas locales desactivadas y no importadas; no paquetes del entorno Python.
Tras actualizar, marcá el plugin y reiniciá para usarlo. Eliminar no borra diseños, pero los que
lo necesitan no se podrán abrir hasta reinstalar una versión compatible. Las actualizaciones
son locales y explícitas; elegí únicamente código de confianza compatible con tus recetas.

### Operaciones paramétricas de plugins (fase 4)

Además de `@plugin.herramienta`, un plugin autorizado puede declarar una subclase de `Operacion`:

```python
from omnicad.sdk import Plugin
from omnicad.timeline.operaciones import Operacion
from omnicad.nucleo import geometria as geo

plugin = Plugin(1)

@plugin.operacion
class Caja(Operacion):
    """Crea una caja cúbica."""
    TIPO = "plugin_mediciones__caja_v1"  # ID del plugin y tipo estable de receta
    ETIQUETA, ICONO = "Caja", "C"
    PARAMS = {"lado": "10 mm"}
    EXPRESIONES = ("lado",)

    def ejecutar(self, estado, ctx):
        lado = ctx.evaluar(self.p["lado"])
        estado.nuevo_cuerpo(self.id, geo.caja(lado, lado, lado))
```

Usá `list_operation_types`, `describe_operation`, `run_operation` y `edit_feature` desde MCP/CLI.
La operación se guarda en la receta y usa el historial, parámetros, recálculo y deshacer existentes.
El tipo debe ser `plugin_<id>__<tipo>`; los valores por defecto deben ser JSON y las expresiones
claves de `PARAMS`. Si cambia el significado de una operación, conservá la clase anterior o agregá
un tipo nuevo (por ejemplo `caja_v2`). No sustituyas tipos nativos ni los de otros plugins.
El registro de operaciones y herramientas se revierte conjuntamente si falla un plugin.

El documento y los trabajadores sin ventana reconstruyen solo tipos de plugins ya autorizados.
Un archivo no activa ni instala plugins. Si falta uno requerido, se rechaza la apertura para no
perder pasos; activá la versión compatible y reiniciá. La caché guardada no se reutiliza desde
el primer paso activo de plugin, para no conservar geometría de otro código.
Las operaciones deben ser deterministas: no modificar `self.p` ni las formas recibidas en el lugar,
no importar Qt, usar el estado del modelo y `ctx.evaluar` para las expresiones. Las clases de estado
que se transportan al trabajador siguen siendo las nativas.

### Tarjetas y cinta de plugins (fase 5 inicial)

Una operación del plugin puede declarar su tarjeta nativa, sin importar Qt. Después de la clase
`Caja` del ejemplo anterior:

```python
plugin.comando(Caja, [("lado", "Lado", "longitud")],
               icono="caja", ayuda="Crea una caja cúbica.")
```

Los campos son ternas `(clave de PARAMS, etiqueta, tipo)`; hasta cinco por tarjeta. Tipos:
`longitud`, `angulo`, `escalar` (claves de `EXPRESIONES`); `casilla` (bool); `texto` (str);
`cuerpo` (ID de un cuerpo, con valor por defecto vacío, elegido en la vista). Ordená primero
las selecciones. Los parámetros no mostrados conservan su valor al editar. La tarjeta usa el
panel, la vista previa, los temas y el historial nativos; el plugin debe validar sus entradas.
La clave del comando es el `TIPO` de la operación. En UTILIDADES › COMPLEMENTOS aparecen todos
los comandos visuales autorizados (los primeros tres también como botones grandes de fábrica).
Los atajos y la cinta personal reutilizan los catálogos de OmniCAD. El mismo comando se usa al
editar el paso. MCP/CLI siguen usando `run_operation` y `edit_feature`.
Se admiten iconos nativos por nombre (si no existe se usa `caja`). Manipuladores y tarjetas a
medida quedan fuera de esta integración visual.
No se carga Qt desde el SDK. Se mantiene el protocolo de autorización y reinicio.

### Selección de subformas e iconos propios (fase 6)

Los tipos de campo `cara`, `arista` y `vertice` eligen una sola subforma en el visor. La clave
correspondiente de `PARAMS` debe tener `None` por defecto y no ser una expresión. Ejemplo:

```python
# En la clase de operación: PARAMS = {"referencia": None, "distancia": "2 mm"}
# EXPRESIONES = ("distancia",)
plugin.comando(MiOperacion, [("referencia", "Cara", "cara"),
                             ("distancia", "Distancia", "longitud")],
               icono="caja", ayuda="Modifica la cara elegida.")
```

El valor guardado es la referencia persistente nativa (`tipo`, `cuerpo`, `firma`), no un número
ni una forma OCC. En `ejecutar` comprobá el tipo esperado y usá `entidades.resolver(ref, estado)`;
para declarar dependencias, sumá `entidades.dependencias(ref)` al método `dependencias()`.
La tarjeta recupera la elección al editar y rechaza referencias perdidas. MCP/CLI reciben el mismo
dict persistente en `run_operation` y `edit_feature`; se conserva el formato en la receta.

Para un icono propio, pasá bytes PNG cuadrados (hasta 128 × 128 px y 64 KiB), preferentemente
con fondo transparente. Por ejemplo, durante la declaración del plugin, leé un recurso del paquete
con `importlib.resources.files(__package__).joinpath("icono.png").read_bytes()` y pasá esos bytes
como `icono`. No se admiten rutas ni URLs como iconos personalizados. La interfaz dibuja la imagen
en su grilla nativa y usa `caja` si no puede decodificarla. El SDK sigue sin depender de Qt.

### Vista previa aproximada (optativa)

Una operación costosa puede declarar `PREVIA_APROXIMADA = True` y, en `ejecutar`, consultar
`getattr(ctx, "previa_aproximada", False)`. Solo la vista visual pide esa aproximación.
La forma aproximada no se guarda ni se reutiliza al aceptar: el cálculo definitivo, MCP/CLI,
reconstrucción y deshacer conservan el resultado exacto. Si la aproximación falla, OmniCAD calcula la
previa exacta sobre el estado sin modificar. No cambiar `self.p` ni las formas recibidas.
El plugin debe avisar que se muestra una aproximación. Si la aplicación no incluye esta
ampliación, el complemento sigue calculando la forma definitiva como antes.
