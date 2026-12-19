# Matriz de compatibilidad del SDK — Patrones PRO

Verificado contra el repo de OmniCAD, SDK **1.60** / API **2**
(`clon/omnicad/sdk.py:33-34`: `VERSION_API = 2`, `VERSION_SDK = "1.60"`),
con salidas reales del venv de OmniCAD (`.venv/Scripts/python.exe`) y sondas
OCP corridas el 2026-12-14. No se leyó ni se usó el patrón nativo de la app
(`OpPatron`, tipo `patron`, `*_pattern`, `multi_transform`): todas las
posiciones, transformaciones y copias las calcula este plugin.

| Requisito | ¿SDK 1.60? | Cómo (API pública) | Evidencia |
|---|---|---|---|
| Paso del timeline editable, 1 paso de deshacer | Sí | `sdk.Operacion` + `plugin.comando(...)` con tarjeta nativa | `sdk.py:1641` (`comando`), ejemplos `03_parametrica`, `pasos`; `descripcion_de` vía `describe_plugin_card` |
| Transformar formas (trasladar) | Sí | `sdk.geo.trasladar` | `sdk.py:2483` (`_GEO`); sonda: bbox se corre +vol=1000, válida |
| Transformar formas (rotar / matriz rígida) | **No en `sdk.geo`** | `sdk.geo` no expone `rotar` ni `transformar`; respaldo documentado: OCP `BRepBuilderAPI_Transform` + `gp_Trsf.SetRotation` (import dentro de la función) | `sdk.py:2483-2485`; sonda real: `dir(sdk.geo)` sin `rotar`/`transformar`/`compuesto`; rotación OCP 90° sobre caja: bbox `((-10,20,0),(0,30,10))`, vol 1000, válida |
| Componer muchas formas en una | Parcial | `sdk.geo.unir_todos` (une, incluso piezas separadas) | sonda: dos cajas separadas 5³ → vol 250. No hay `compuesto` en `sdk.geo` |
| Volumen, caja, validez, longitud, centro de masa | Sí | `geo.volumen`, `geo.caja_envolvente` (`None` si vacía), `geo.es_valida`, `geo.longitud`, `geo.centro_masa` | `sdk.py:2483-2485`; README «Qué puede importar» |
| Booleano unir/cortar/intersecar | Sí | `geo.booleano` (SDK 1.47) | sonda: intersecar sólido con prisma recorta (500 mm³ de 1000) |
| Elegir cuerpos en el visor | Sí | campo `cuerpo`/`cuerpos`; se guarda el id; `sdk.resolver_seleccion(v, estado, "cuerpos")` | `sdk.py:49-61` (`_NOMBRES_SELECCION`, `TIPOS_CAMPO`); README «Selección y referencias» |
| Elegir caras / caras planas / aristas / vértices | Sí | `cara`, `caras`, `cara_plana`, `aristas`, `arista`… | `sdk.py:50-58`; `resolver_seleccion` `sdk.py:1212` |
| Elegir perfiles y curvas de boceto | Sí | `perfil(es)`, `curva_boceto(s)`; `sdk.resolver_perfiles` | `sdk.py:1307`; entidades con `.forma`, `.plano`, `.eje` (`timeline/entidades.py:198,317-336`) |
| Elegir construcción: planos, ejes, puntos | Sí | `plano(s)`, `eje(s)`, `punto(s)`; `sdk.como_plano/como_eje/como_punto` | `sdk.py:467-502` (vía `_PUBLICOS` `sdk.py:2489-2490`) |
| Tupla de tipos en un campo (uno u otro) | Sí | p. ej. `("eje","plano","cara_plana","arista","punto","curva_boceto")` | `sdk.py:1161-1171` (`tipos_seleccion`); README:525-527 |
| Interpretar eje/arista→dirección, plano/cara→normal, punto→vector | Sí | `como_eje` da `(punto, dirección)`; `como_plano` da plano (`.normal/.u/.v/.origen/.a_uv/.a_3d`) | `timeline/entidades.py:467-524`; sonda OCP/plano ok |
| Elegir un **componente** (ensamble) | **No como campo** | No existe tipo de campo `componente` en `TIPOS_CAMPO`; la entidad interna `componente` existe (`entidades.py:275-283`) pero la tarjeta no la puede pedir. Alternativa: elegir sus cuerpos uno por uno con `cuerpos` | `sdk.py:60-61`; sonda `sdk.TIPOS_CAMPO` real |
| Elegir una **operación del historial** | **No como campo** | No hay tipo de campo para pasos; `estado.herramientas` anota la forma-herramienta de pasos que usaron `aplicar_resultado` (`operaciones.py:249-251,546`), pero no es elegible desde la tarjeta y no cubre todos los pasos. Alternativa honesta: «Operación» = elegir el/los cuerpo(s) resultantes y copiar su **resultado geométrico** (no se recalcula la operación; la ayuda lo dice) | `sdk.py:60-61`; `operaciones.py:249-251` |
| Elegir un **boceto entero** | **No como campo** | No hay tipo `boceto`; sí `perfiles`/`curvas_boceto` del boceto (eso se repite) | `sdk.py:60-61`; entidad `boceto` interna `entidades.py:346-348` |
| Patrón circular: rotar copias sobre un eje | Sí, con respaldo OCP | Igual que «rotar» arriba; el eje sale de `como_eje` | sonda de rotación OCP real |
| Trayectoria: punto y tangente a distancia real sobre una curva | Parcial | `geo.longitud` da el largo; punto/tangente no están en `sdk.geo`: respaldo OCP `BRepAdaptor_Curve.Value` muestreando por parámetro y acumulando cuerda (longitud real por suma de segmentos); cadena tangente al elegir con `ampliar="cadena"` | `sdk.py:63,1868-1882` (`ampliar`); sonda: adaptor círculo r10, `GCPnts_UniformAbscissa` y muestreo manual andan |
| Caras curvas como destino «En cara» | **Sí** (1.15.0) | La tarjeta pide una `cara` cualquiera en Referencia: en rectangular es el destino (con `en="auto"`, el de la tarjeta; `en="cara"` lo fuerza por API/MCP) y en circular una cara redonda es el eje. Se resuelve el tipo `cara` y `sdk.geo.mapa_de_cara` (SDK 1.83) da la hoja: rectangular, 2 direcciones, «Dentro» o «Libre». Esfera y forma libre estiran | `test_en_cara_cilindro_sigue_la_curva_y_gira_con_la_cara`, `test_en_cara_esfera_y_forma_libre_dejan_las_copias_en_la_cara` |
| Contorno de una cara plana (exterior + huecos) | Parcial | No hay extractor en `sdk.geo`: respaldo OCP `BRepClass_FaceClassifier` con el (u,v) del plano (exacto: respeta huecos y el borde cuenta) | sonda real: placa 40×30 con agujero en (13,12): adentro sí, hueco no, borde x=40 sí, afuera no |
| Recortar copias contra el contorno real | Sí | Prisma de la cara con `geo.extruir([cara], normal, dist, simetrica=True)` + `geo.booleano(copia, prisma, "intersecar")` (geometría real, huecos respetados). Ojo: cortar un sólido con una **cara** como herramienta **falla** en el kernel → se usa intersecar con el prisma | sonda: intersecar caja 20² con prisma 10² → 500 mm³; cara 10² corrida 5 con prisma → bbox recortada `(5,0,0)-(10,10,0)`, válida; `booleano(...,"cortar")` con cara → «La operación 'cortar' falló en el kernel» |
| Crear un **boceto real** desde una operación de plugin | **No** | El SDK público no da constructor de bocetos para `ejecutar` (solo `sdk.Trazo` para comandos de boceto sobre un boceto existente, `sdk_boceto.py:93`; y «No entran bocetos» en `Compuesta`, README:470). Las ops nativas crean bocetos con internos (`Boceto`, `BocetoResuelto`, `detectar_boceto`: `ops_modificar.py:673-677`), prohibidos acá. Alternativa: «En cara» genera **superficies/sólidos reales recortados** sobre la cara (válidos y usables), no un boceto | `sdk_boceto.py:93-184`; README:470 |
| Dibujar casillas/marcas sobre el visor | Sí | `vista=` de `plugin.comando` con `sdk.Marcas/Vector/Medida/Rotulo/Fantasma`; máx. 1000 dibujos / 20000 puntos | `sdk_vista.py:13-14`; `sdk.py:1660-1663` |
| Controles flotantes (casilla en la vista, botón «Recuperar todas») | Sí | `sdk.EnVista` (casilla), `sdk.BotonVista(ancla, texto, {campo: valor})`; máx. 16 controles | `sdk_vista.py:144-162,195-231` |
| Clic sobre una copia → activar/suprimir | Sí | evento `puntero` (SDK 1.22) + `detalle["tarjeta"].escribir(...)` (SDK 1.42); el original se excluye por id | README:1165-1227; `sdk_tarjeta.py:25-45`; test `test_sdk_entrada.py` con `send_plugin_input` |
| Selección múltiple con el mouse | Sí, por arrastre | En el gesto tomado, `arrastrar` va prendiendo cada copia nueva que se pisa (una vez por copia y gesto); `cancelar` (Esc) revierte la foto previa | README:1186-1189 (gesto del plugin); lógica propia probada con `send_plugin_input` |
| Escribir parámetros desde el visor | Sí | `tarjeta.escribir`, `BotonVista.poner`, asas (`Flecha`, `AsaPropia.mover`, SDK 1.24/1.46) | `sdk_tarjeta.py:25`; README:1203-1209,646-677 |
| Estado propio guardado en el archivo | Sí | Campo `oculto` en `PARAMS` (SDK 1.46): vive en la receta, se guarda/reabre y entra en 1 paso de deshacer. Es más fuerte que `plugin.datos` (SDK 1.16), que solo se escribe desde herramienta/acción | `sdk.py:557-562`; ejemplo `campo_oculto`; README:1334-1356 |
| Datos con `plugin.datos`/`guardar_datos` | Sí (no usado en `ejecutar`) | Solo desde `herramienta`/`accion` (README:1350); en `ejecutar` rompería el determinismo | README:1350-1351 |
| Dependencias y recálculo al cambiar el original | Sí | `dependencias()` con `sdk.dependencias_de(...)` + ids de cuerpo; `resolver_seleccion` falla claro si la referencia murió (nunca sustituye) | `sdk.py:1212-1250` |
| Previa simplificada | Sí | `PREVIA_APROXIMADA = True` + `ctx.previa_aproximada` (SDK 1.45): en previa se salta booleano de recorte y unión; al aceptar, exacto | `sdk.py:390-394` del README / `operaciones.py:368,740` |
| Aviso sin fallar (`ctx.aviso`, `sesion.avisar`) | Sí | `ctx.aviso(texto)` dentro de `ejecutar` | `operaciones.py:386-387` |
| Cadena tangente al elegir trayectoria | Sí | extra `ampliar="cadena"` en campo plural de curvas/aristas | `sdk.py:1868-1882` |
| Tarjeta sin Qt, máx. 5 visibles, pasos | Sí | `plugin.comando` con extra `paso` (SDK 1.55): hasta 4 pasos × 15 campos, 5 visibles por paso | `sdk.py:71-74,1665-1668`; ejemplo `pasos` |
| Campos condicionales (`visible_si`, `habilitado_si`+`motivo`) | Sí | `visible_si` acepta valor o lista de valores del campo anterior | `sdk.py:1838-1858`; sonda de `_validar_condicion` |
| Iconos en opciones (mosaico de 3) | Sí | campo `opciones` con extra `iconos` (SDK 1.41), máx. 12 opciones | `sdk.py:1860-1866`; ejemplo `23_mosaico` |
| Probar sin mouse | Sí | `omnicad call test_plugin …` y `send_plugin_input` (MCP/CLI) | `herramientas_plugins.py:275-308,456` |
| Empaquetar y revisar sin ejecutar | Sí | `omnicad call pack_plugin folder=…`, `omnicad call check_plugin_package path=…` | README:45-49,1415-1418 |

## Limitaciones que afectan a este plugin (resumen)

1. **`sdk.geo` no rota ni transforma.** Circular y «seguir la ruta» usan OCP
   puntual (documentado en el código). Si mañana el SDK expone `geo.rotar`,
   este respaldo se retira en una línea.
2. **No hay campo para componente, paso del historial ni boceto entero.**
   «Componente» se repite eligiendo sus cuerpos; «Operación» copia el
   resultado geométrico de los cuerpos elegidos (la tarjeta lo aclara; no se
   presenta como recálculo paramétrico de la operación).
3. **No se puede crear un boceto real desde `ejecutar` con el SDK público.**
   «En cara» produce superficies/sólidos reales recortados contra el contorno
   (con huecos), no curvas de boceto editables.
4. **Caras curvas como destino «En cara»**: desde 1.15.0 también en la tarjeta, sin un campo nuevo: la Referencia acepta cualquier cara y en rectangular toda cara es el destino (`en="auto"`). Los pasos viejos (`en="espacio"`) siguen como antes: una cara cilíndrica marca su eje.
5. **Cortar con una cara como herramienta falla** en el kernel; el recorte se
   hace intersecando con el prisma de la cara destino.
6. **Contorno y punto-en-curva no están en `sdk.geo`**: se resuelven con OCP
   (`BRepAdaptor_Curve`, `TopExp_Explorer`) importado dentro de la función.
7. **Mallas no se repiten** (sin forma B-rep que transformar); error claro.
8. **Sin ventana**, `send_plugin_input` no llama a `vista=`: el manejador de
   `puntero` recalcula las posiciones desde los valores de la tarjeta y el
   estado del documento en vez de depender de la previa dibujada.
9. **Cancelar un arrastre de supresión** revierte el texto guardado en la
   tarjeta (foto previa del gesto); si el gesto termina en `soltar`, queda.
