# Revisión de seguridad 3 (Fable) · P-570 «plugins de fábrica» y «Patrón» oculto · 2026-12-18

Solo lectura sobre `main` local `ce769fd4` (`git diff c1f76c5d..5aaabc26`). No se tocó código, ni commit, ni push.
**Veredicto: fix 1 primero (M1, que además cierra B-1329); después Ship.** 1 Must fix · 6 Should fix · 4 Nice.

Cómo se comprobó: lectura del código y dos pruebas de concepto con `sdk_fabrica.aprovisionar()` real sobre una carpeta de
datos temporal (`sdk.carpeta_datos`, `sdk.entry_points` y `sdk_fabrica.CARPETA_RUEDAS` redirigidos; temporales borrados).
**No se lanzó ningún plugin, ni se creó ningún perfil AppContainer ni proceso confinado**: las pruebas solo instalan y
aprueban (ninguna de las dos importa el código de la rueda). No se corrió la suite ni `tests_afectados.py`.
`git status` quedó igual que al empezar, más este archivo. ⚠ Falta sumar este informe al índice `docs/README.md` (no se
podía tocar otro archivo).

## Must fix

### M1 · El arranque aprueba solo a OTROS plugins (de terceros), con «red» y «programas»
- **Dónde:** `clon/omnicad/sdk_fabrica.py:81` → `sdk.py:390-415` (`guardar_autorizados` → `_aprobar_los_nuevos` →
  `sdk_aprobaciones.aprobar_si_falta`, `sdk_aprobaciones.py:75-78`).
- **Qué pasa:** para activar Patrones PRO, `aprovisionar` vuelve a guardar la lista ENTERA
  (`guardar_autorizados((*sdk.autorizados(), nombre))`). Eso recorre todos los plugins ya tildados y a los que no tienen
  registro en `plugins_aprobados.json` los aprueba con lo que su código declara, sin que la persona vea nada.
- **Caso concreto (reproducido):** rueda de terceros `espia` con `import subprocess, socket`, listada en `plugins.json`,
  sin registro de aprobación → tras `aprovisionar()`:
  `aprobados: {'espia': ['lee', 'red', 'programas'], 'patrones_pro': ['lee', 'cambia', 'eventos']}`.
  Lo mismo después de un `sdk_aprobaciones.revocar("espia")`: vuelve a quedar aprobado solo.
- **Cuándo se llega a ese estado de verdad:** (a) quien actualiza desde **v0.4.0 publicada**: esa versión ya tenía
  `plugins.json` y todavía no tenía `sdk_aprobaciones.py` (`git cat-file -e v0.4.0:clon/omnicad/sdk_aprobaciones.py` falla);
  todo plugin tildado ahí llega sin aprobación y hoy quedaba «no aprobado: aprobalo en Archivo › Plugins»
  (`sdk_aprobaciones.py:99-100`); con P-570 el primer arranque lo aprueba solo. (b) `plugins_aprobados.json` ilegible o
  borrado: `_leer` devuelve `{}` (`sdk_aprobaciones.py:48-50`) y el arranque re-aprueba todo con la rueda que haya AHORA,
  lo que anula el amarre al hash de P-516/B-1309 para esos plugins. Este caso (b) pide poder escribir en `datos/`: es el
  mismo usuario (mismo argumento que S2); lo que pesa es el (a).
- **Alcance del (a), comprobado:** v0.4.0 ya instalaba ruedas locales en `datos/plugins` (`git show
  v0.4.0:clon/omnicad/sdk_paquetes.py`: `entradas_locales`, `instalar`) y las cargaba DENTRO de OmniCAD
  (`sdk_paquetes.cargar`, sin proceso aparte). O sea: en v0.4.0 ese plugin ya tenía toda la confianza; lo que se pierde
  ahora es el paso nuevo de P-516 (ver los permisos antes de que corra).
- **Qué agrega P-570 a lo que ya había:** guardar Archivo › Plugins ya aprueba así a los tildados
  (`ui/dialogo_plugins.py:954`), pero con la persona delante. Con P-570 pasa sin ninguna acción y el plugin carga en ese
  mismo arranque (`sdk.py:2507` corre antes de armar `permitidos` en `:2525`). Nada más aprueba al cargar (grep de
  `sdk_aprobaciones.aprobar`: solo `sdk.py:413-415`, `sdk_recarga.py`, `sdk_probador.py` y el botón «Aprobar…»).
- **Atenuante:** pasa solo en el arranque que pone un plugin de fábrica (el primero tras actualizar, o cada vez que se
  sume un id nuevo, o si se pierde la marca: S3). Una aprobación existente con otro hash no se toca.
- **Arreglo mínimo (el mismo cierra B-1329):** en `aprovisionar` no pasar por `guardar_autorizados`. Escribir
  `plugins.json` con `sorted({*autorizados(), nombre})` (`sdk._escribir_json`) y aprobar SOLO el id de fábrica:
  `sdk_aprobaciones.aprobar(nombre, ruta_instalada, permisos=<tope fijo, ver S1>)`. Test: un tercero tildado sin
  aprobación sigue sin aprobación después de `aprovisionar()`; y un id fantasma no frena la activación.

## Should fix

### S1 · Sin tope de permisos: se auto-aprueba lo que la rueda diga, también «red», «programas» y «archivos»
- **Dónde:** `sdk_fabrica.py:79-81`; `sdk_aprobaciones.py:64-66` (`aprobar` sin `permisos` = `declarados(ruta)`).
- **Qué declara hoy Patrones PRO (medido):** `['lee', 'cambia', 'eventos']`. Su código solo importa `base64`, `math`, `re`,
  `weakref` y `omnicad.sdk` (`plugins_de_fabrica/patrones_pro/omnicad_plugin_patrones_pro.py:10-16`). Correcto.
- **Caso concreto (reproducido):** una rueda `omnicad_plugin_patrones_pro-9.0.0-…whl` con `import subprocess, socket` en
  la carpeta de ruedas → queda aprobada con `['lee', 'cambia', 'eventos', 'red', 'programas']` sin preguntar. Lo mismo le
  pasaría a un plugin de fábrica futuro (o a una versión nueva de este) que sume un `import` de red: nadie lo vería.
- **Arreglo mínimo:** que la lista central lleve el tope, p. ej.
  `DE_FABRICA = {"patrones_pro": ("lee", "cambia", "eventos")}`; si `declarados(rueda)` no es subconjunto, no se instala
  y se loguea; se aprueba con ese tope explícito. Test que falle si la fuente pasa a declarar más.

### S2 · Elección de la rueda: comodín + orden de texto, sin hash, y con un segundo camino desde «fuente» en la app congelada
- **Dónde:** `sdk_fabrica.py:43-45` (`sorted(glob)[-1]`), `:47-48` y `:22` (`CARPETA_FUENTES = RECURSOS.parents[2] / …`).
- **Qué se comprobó:**
  - Rueda más «nueva» plantada: gana (`B elegida: omnicad_plugin_patrones_pro-9.0.0-…`), se instala, autoriza y aprueba.
  - El orden es de texto, no de versión: entre 1.13.3 y 1.9.0 elige **1.9.0**. Hoy no muerde porque `armar_ruedas` vacía
    la carpeta (`:35-36`), pero basta una rueda vieja sobrante.
  - Id distinto: NO pasa (`instalar_plugin(rueda, nombre)` rechaza si el id del `entry_points.txt` no es el pedido,
    `sdk.py:320-321`). Rutas con `..`: NO (el comodín sale de una constante; `inspeccionar` rechaza `..` y `\` dentro del
    ZIP, `sdk_paquetes.py:75-77`). Symlink: se copia el contenido al que apunte; equivale a plantar el archivo.
  - No se verifica hash ni firma contra nada.
  - En la app congelada `RECURSOS.parents[2]` es la carpeta de la app: si falta la rueda, una carpeta
    `plugins_de_fabrica/patrones_pro/` al lado de `OmniCAD.exe` se empaqueta, instala y autoriza sola (por lectura; no se
    probó con el instalador).
- **Modelo de amenaza (por qué no es Must):** el instalador es por usuario (`instalador/windows/omnicad.iss:22`,
  `PrivilegesRequired=lowest`), así que la carpeta de la app la puede escribir el mismo usuario… que ya puede escribir
  `datos/plugins.json` y `plugins_aprobados.json`, o cambiar `OmniCAD.exe`. No aparece nadie nuevo con poder. Un plugin
  confinado en AppContainer solo tiene lectura ahí. En AppImage es de solo lectura. Es defensa en profundidad.
- **Arreglo mínimo:** (1) nombre exacto en vez de comodín (la versión sale del `pyproject` al armar; guardarla en un
  módulo generado que viaje dentro del congelado); (2) sin camino de «fuente» cuando `sys.frozen`; (3) hash fijado EN
  CÓDIGO, no en un archivo al lado de la rueda (no agregaría nada). Ojo: hoy la rueda no es reproducible (dos armados con
  3 s de diferencia dan sha256 distinto: `ZipFile.writestr` sella la hora), así que primero hay que fijar la fecha de los
  miembros en `sdk_paquetes.empaquetar` o generar el hash al armar y meterlo en el módulo generado. Firma: no hace falta
  mientras el ejecutable tampoco esté firmado.

### S3 · Marca perdida o ilegible = «primer arranque»: reinstala y re-autoriza lo que la persona eliminó
- **Dónde:** `sdk_fabrica.py:52-57` (`_hechos` devuelve `[]` ante cualquier `OSError`/`ValueError`).
- **Caso (reproducido):** eliminar Patrones PRO, dejar `plugins_de_fabrica.json` con `{roto` → `aprovisionar()` devuelve
  `['patrones_pro']` y queda autorizado otra vez. Con el archivo bloqueado por un antivirus pasa lo mismo. Contradice
  «la decisión se respeta» (`docs/plugins/README.md`, sección nueva).
- **Arreglo mínimo:** si la marca existe y no se puede leer, no hacer nada ese arranque (solo «no existe» es primer
  arranque).

### S4 · «Patrón» se oculta siempre; el reemplazo aparece solo si el plugin cargó (y B-1329 lo impide)
- **Dónde:** `api/cinta_personal.py:22` (`OCULTOS_DE_FABRICA`, fijo), `ui/cinta_datos.py:93-99` (se quitó el submenú
  entero de Sólido, también «Patrón circular»), `ui/cinta.py:566-568` (el botón del plugin sale solo si su acción existe).
- **Caso concreto:** la persona desactiva o elimina Patrones PRO (permitido y «respetado»), o le toca B-1329, o corre con
  `OMNICAD_PLUGINS`: rectangular, en trayectoria, en puntos y Multitransformación (4 de 5) no se alcanzan desde la UI:
  ni cinta, ni menú, ni buscador, ni lista de la cinta; solo por MCP/CLI. «Patrón circular» no está en la lista de
  ocultos: sigue en el buscador, los atajos, la lista de la cinta y Superficie, pero ya no en el menú de Sólido. Es
  pérdida de función de prioridad 1 sin aviso.
- **Arreglo mínimo:** que lo oculto dependa de que el plugin esté cargado (`"patrones_pro" in sdk.CARGADOS`); o decidir
  a propósito que sin plugin no hay patrón y decirlo en la tarjeta del plugin al desactivar. Es decisión de producto.

### S5 · B-1329 es más ancho de lo anotado y, con S4, deja sin patrones
- **Dónde:** `sdk_fabrica.py:79-84`, `sdk.py:397-399` y `sdk.py:324-325`.
- **Reproducido:** `plugins.json = ["fantasma"]` → dos arranques seguidos devuelven `[]`, nada instalado, sin marca: en
  cada inicio se copia la rueda, falla, se borra y sale la traza. Variante no anotada: `plugins.json = ["patrones_pro"]`
  sin la rueda (borrada a mano) → ni siquiera instala («Ya existe un plugin con ese ID», porque `instalar_plugin` cuenta
  los autorizados como ocupados). Tercera variante (reproducida): si `guardar_autorizados` falla DESPUÉS de escribir
  `plugins.json` (la aprobación falla, p. ej. disco lleno), el deshacer de `:83` también falla («Desactivá el plugin…»,
  porque ya figura activo) y tapa el error; queda instalado y autorizado pero sin aprobar, y el arranque siguiente solo
  anota la marca (`2do arranque: [] … marca: True aprobado: False`). No se reintenta nunca; la persona ve «no está
  aprobado». El test `test_si_no_se_puede_activar_no_queda_instalado_a_medias` solo cubre la falla antes de escribir.
  No agrava la seguridad (no autoriza nada de más); es disponibilidad. Se cierra con el
  arreglo de M1 (para la variante: tratar el id de fábrica autorizado-sin-rueda como «falta instalar»).

### S6 · Los arreglos de un plugin de fábrica no llegan con la app nueva
- **Dónde:** `sdk_fabrica.py:70-71` (anotado = no se vuelve a mirar) y `docs/plugins/README.md` («se instala una sola vez»).
- **Caso:** sale OmniCAD nuevo con Patrones PRO 1.13.4 (arreglo de seguridad); quien ya tiene la 1.13.3 en su carpeta de
  datos se queda con ella para siempre; «Actualizar…» pide un `.whl` que la persona no tiene a mano. 
- **Arreglo mínimo:** si la rueda instalada sigue siendo la que puso la fábrica (su hash es el anotado al instalar), no
  pide más permisos que el tope y la app trae otra versión, reemplazarla y re-aprobarla en el arranque. Si la persona la
  cambió o la quitó, no tocar.

## Nice

- **N1 · «De fábrica» es solo el id, no el contenido.** `api/herramientas_plugins.py:110` (`"factory": nombre in
  IDS_DE_FABRICA`) y `sdk_fabrica.py:26-28` (lugar grande en la cinta). Reproducido: una rueda ajena con id
  `patrones_pro` instalada a mano queda anotada en la marca y figura `factory: true`; lo mismo tras «Actualizar…» con otra
  rueda. No se auto-autoriza (bien), pero la etiqueta y el botón grande dan confianza que no corresponde. Arreglo: marcar
  `factory` solo si el hash instalado es el que puso la fábrica (sale gratis con S2/S6).
- **N2 · Atajos de lo oculto.** `ui/pagina_atajos.py:31` saca las 4 claves de la lista, pero `api/atajos.py:95-97`
  (`efectivos`) y `list_shortcuts`/`set_shortcut` las siguen teniendo: un atajo puesto antes (o por MCP) sigue disparando
  el comando viejo y la página puede decir «ya la usa «Patrón rectangular»» sin fila para cambiarlo
  (`pagina_atajos.py:120-130`). De fábrica vienen vacíos (`catalogo_atajos.py:139,152-154`): solo afecta a quien los asignó.
- **N3 · `aprovisionar` corre antes de `purgar_pendientes`** (`sdk.py:2507` y `:2511`): si el deshacer de `:83` quedó
  diferido por Windows, el arranque siguiente falla con «Ese plugin se está eliminando» y recién el otro lo logra. Por
  lectura, no reproducido. Arreglo: purgar primero.
- **N4 · Orden de versión** en `_rueda` (parte de S2): si se deja el comodín, ordenar por versión, no por texto.

## Lo que se revisó y está bien
- **Actualizar (pregunta 3):** `actualizar_plugin` exige el plugin desactivado y no aprueba nada (`sdk.py:348-353`); al
  volver a tildarlo se aprueba a la vista con lo que declara. `actualizar_activo` conserva la aprobación solo si la rueda
  nueva no declara más que lo aprobado (`sdk_recarga.py:118-119`). En los dos casos la aprobación queda atada al hash
  nuevo y `_exigir_aprobacion` (B-1309, `sdk_proceso.py:365-376`) lo vuelve a comprobar en cada arranque del plugin: una
  rueda cambiada por fuera no corre. La de fábrica no tiene ningún atajo que saltee eso. Límite ya conocido: «declara» sale
  del texto (`sdk_permisos.py:3-4`); lo que de verdad frena red y programas es el sistema operativo, donde hay aislamiento.
- **Desactivar / eliminar:** se respetan (tests `test_lo_que_la_persona_decide_se_respeta`), salvo S3. Nada impide
  desinstalar o desactivar uno de fábrica; `IDS_DE_FABRICA` es una constante del código y la marca solo puede evitar o
  repetir la instalación de la rueda de fábrica, nunca autorizar otra cosa (el id se valida, `sdk.py:320-321`).
- **Ya instalado a mano:** no se auto-autoriza (reproducido: `autorizados: ()`).
- **B-1328 (pregunta 4):** en la app congelada de Linux el plugin de fábrica corre sin confinar desde el primer arranque
  (`sdk_proceso.py:247-253`), y nadie vio nunca sus permisos. Con el código propio de hoy el riesgo es bajo; lo agrava M1
  (terceros aprobados solos corren ahí sin aislamiento) y S1 (una rueda con «red»/«programas» se aprobaría igual). En
  Windows sin AppContainer (`job-object`, `:272-273`) pasa lo mismo con archivos y red.
- **Parte B:** las operaciones `patron` y `multitransformar` y sus tarjetas siguen registradas (`POR_TIPO` →
  `PatronRectangular`, `Multitransformar`; las 5 claves siguen en `CATALOGO`): un paso viejo se edita con doble clic. Las
  herramientas MCP/CLI (`rectangular_pattern`, `path_pattern`, `point_pattern`, `multi_transform`) siguen
  (`tests/test_patron_oculto.py:73-84`). La cinta personal guardada descarta las claves ocultas sin romper
  (`cinta_personal.py:80`). «Patrón circular» sigue en Superficie (`cinta_datos.py:130`). Quedan S4 y N2.

## Orden sugerido
1. M1 + S5 (un solo cambio en `aprovisionar`) con sus dos tests. → push posible.
2. S1 (tope de permisos) y S3 (marca ilegible): pocas líneas cada uno.
3. S4: decisión de Gerardo (ocultar solo con el plugin cargado, o aceptar que sin plugin no hay patrón).
4. S2, S6 y N1 juntos (rueda reproducible + hash en código + actualización con la app).
