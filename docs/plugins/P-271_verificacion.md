# P-271 · Aislamiento: entrega parcial y verificación pendiente

> **Actualización 9/12:** lo de Windows quedó cerrado por P-290 (sección final «P-290 · LPAC en Windows real»).

Base main: `60ed9b84ed4c99c0be2e4bf78f7948a662ef5ecf`.
Rama `trabajo/chatgpt-P-271`. Código: `b19dda1bfbf9787bf57766afc4ee15d479e8c539`.
[Contrato](SDK_2.1_plan.md#9-encargo-completo--p-271--aislamiento-de-motores).
Solo P-271. No iniciar P-269.

## Resultado y decisiones de seguridad

Linux x86-64: lanzador de confianza con util-linux del sistema, namespaces de usuario,
montaje privado, red, PID, IPC, UTS y cgroup; tmpfs de raíz solo lectura, montajes no recursivos
de paquete (solo lectura, inventario exacto SHA-256), trabajo (escritura, noexec),
bibliotecas del sistema y /dev/null. Capabilities y bounding set a cero; no_new_privs y
seccomp x86-64 por lista positiva; clone no permite nuevos namespaces, clone3 ENOSYS para
fallback de libc, no sockets ni io_uring. Descriptores ajenos cerrados. El motor no recibe
la vista del anfitrión ni sus variables. En este núcleo se rechazó montar proc con subset=pid
(EPERM); se omite proc, no se monta el proc del anfitrión. El ejemplo Rust usa argv[0]
absoluto si current_exe no está disponible.

No se instala dependencia ni se cambia el contrato del manifiesto. Se conserva el ejecutor
existente y su control cgroup. La disponibilidad se calcula mediante una prueba de confianza
dentro de ese mismo ejecutor (no con mocks ni con un plugin), se guarda en sesión, y
cada lanzamiento vuelve a aplicar namespaces y seccomp. El lanzador no admite root.
No hay reserva por ejecución directa ni por Job/cgroup solo. Se revisa nuevamente la concesión
y el inventario antes de lanzar; la vigilancia de disco no sigue enlaces y la salida antigua
se comprueba sin seguir enlaces.

Windows: **AppContainer/LPAC no implementado** (P-290). No hay entorno Windows real para comprobar
token, capacidades, ACL, red/loopback y Job. Mientras tanto, los motores nativos corren en Windows
con el Job Object como antes de P-271, y la tarjeta, la CLI y el MCP muestran «Sin aislamiento de
red ni de archivos en Windows». No se pretende cumplir la seguridad con un Job Object: el aviso
dice qué falta y P-290 sigue abierto. Instalar/autorizar sigue permitido. Los tests de ejecución en
Windows vuelven a correr y queda una prueba nueva del contrato (corre con aviso; Linux sin
aislamiento sigue cerrado).

Referencias: [Microsoft: AppContainer](https://learn.microsoft.com/en-us/windows/win32/secauthz/appcontainer-isolation),
[LPAC](https://learn.microsoft.com/en-us/windows/win32/secauthz/implementing-an-appcontainer),
[unshare](https://man7.org/linux/man-pages/man1/unshare.1.html),
[user namespaces](https://man7.org/linux/man-pages/man7/user_namespaces.7.html),
[mount namespaces](https://man7.org/linux/man-pages/man7/mount_namespaces.7.html),
[chroot](https://man7.org/linux/man-pages/man2/chroot.2.html). La lista de syscalls
se contrastó con asm/unistd_64.h del entorno x86-64.

## Salidas reales

Entorno Linux, Python 3.13.5, pytest 9.0.2. Clon completo no disponible:
git ls-remote falló por DNS. Copias locales en /tmp/p271; hashes verificados
contra los blobs remotos de lanzador, contrato, tests de kernel, API/CLI y empaquetado.
Sin sustituir el núcleo Linux: ejecución directa de unshare y lanzador como nobody;
un ejecutable C compilado con cc y un proceso hijo probaron archivo sintético ajeno,
ruta absoluta/relativa/enlace, entrada, lectura y escritura de paquete, raíz de solo
lectura, sockets IPv4/IPv6/Unix, unshare/mount, no_new_privs, entorno y salida.
No es todavía prueba de integración con cgroup. Primera ejecución del lanzador abortó
con código 125 al intentar montar proc; tras la alternativa restrictiva pasó.
Primera tanda: 10 passed in 0.25s; siguiente: 12 passed in 0.20s.
Última tanda (13 incluye pruebas unitarias de inventario, estado y rutas, además de las dos de kernel):

```
$ runuser -u nobody -- env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/tmp/p271 /opt/pyvenv/bin/python -m pytest tests/test_sdk_aislamiento_linux.py -q -p no:cacheprovider
.............                                                            [100%]
13 passed in 0.19s

$ python aislar_api.py
...                                                                      [100%]
3 passed in 0.04s

$ PYTHONPATH=/tmp/p271 python -m pytest clon/tests/test_sdk_manifiesto_puertos.py -q -p no:cacheprovider
.................                                                        [100%]
=============================== warnings summary ===============================
clon/tests/test_sdk_manifiesto_puertos.py: 96 warnings
  /tmp/p271/omnicad/sdk_paquetes_nativos.py:136: DeprecationWarning: pathlib.PurePath.is_reserved() is deprecated and scheduled for removal in Python 3.15. Use os.path.isreserved() to detect reserved paths on Windows.
    and not PureWindowsPath(parte).is_reserved()

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
17 passed, 96 warnings in 0.08s
```

La segunda corrida usa el arnés aislado de API (sustituye gestor, ejecutor,
núcleo, timeline, catálogo y utilidades CLI), no certifica seguridad.
La tercera usa lector ZIP, empaquetador y puertos reales. Total 33 aprobadas
en tres corridas diferentes, no una suite completa.
py_compile de lanzador, contrato, API/CLI, empaquetador y sus tests locales: exit 0.

```
$ runuser -u nobody -- systemd-run --user --scope --quiet --collect true
Failed to connect to user scope bus via local transport: No such file or directory
systemd-run exit=1
$ python -m ruff check .
/opt/pyvenv/bin/python: No module named ruff
ruff exit=1
$ cargo test --offline
bash: line 1: cargo: command not found
cargo exit=127
$ git ls-remote https://github.com/JerryblackVe/OmniCAD.git HEAD
fatal: unable to access 'https://github.com/JerryblackVe/OmniCAD.git/': Could not resolve host: github.com
git exit=128
```

No se ejecutaron el SDK integrado, executor/gestor completos, el ejemplo Rust,
los tests nuevos test_sdk_aislamiento_ejecutor.py y test_sdk_ejemplo_aislamiento.py,
la suite afectada ni los tests de UI (PySide6 ausente). No se regeneraron
docs/agentes/herramientas.md y docs/agentes/cli.md. No se tocó PROJECT_LOG.md.
El código de Windows previo permanece como mecanismo de límites, no como vía de producción.

## Lista UX · revisión estática, aceptación pendiente

[Fuente única: protocolo UX](../protocolo_ux.md).

1. [ ] Sin nuevas tarjetas; verificar.
2. [ ] Sin campos adicionales; revisar texto de Autorizar.
3. [ ] Pie conservado; falta prueba a 150 %.
4. [ ] Correr/Aceptar quedan grises si falta aislamiento; falta prueba Qt.
5. [ ] Previa existente; motivo de indisponibilidad en tarjeta; verificar.
6. [ ] _decir y tooltips existentes; falta comprobar visibilidad.
7. [ ] No cambia geometría ni transacción; pruebas de deshacer pendientes.
8. [ ] Tooltips de ejecución conservados, con motivo; verificar.
9. [ ] Ayuda existente; comprobar comprensión del aviso.
10. [ ] Nueva herramienta MCP/CLI; catálogos por regenerar.
11. [ ] Simple/experto: sin comprobar.
12. [ ] Temas y 150 %: sin captura. Sin estilos propios nuevos.
13. [x] Sin animaciones (diff).
14. [ ] Prueba novato E7/E11 pendiente.
15. [x] Enlace a protocolo, sin duplicar reglas.

## Antes de aceptar

- Implementar y auditar LPAC en Windows real como usuario común: token, SID propio,
  sin capacidades, sin excepciones de red, ACL mínimas, handles, Job suspendido y limpieza.
  No reactivar motores hasta pasar pruebas reales de red, archivos y descendientes.
- En WSL comprobar el flujo integrado unshare + centinela + cgroup; correr los tests de
  ejecutor, gestor, tareas, ejemplo Rust y tests nuevos de P-271. Probar límite/cancelación,
  cierre del anfitrión, revocación, cambios de versión, dos trabajos y rutas WSL no ext4.
  Probar fallos de mount, unshare, seccomp y permisos sin ejecutar motor.
- Auditar syscall allowlist y montajes en cada plataforma admitida, especialmente runtime
  fuera de la ABI Debian/Ubuntu, syscalls nuevas, fd heredados, procesos hijos y señales.
  No exponer bibliotecas en rutas de la persona. Sin garantía contra kernel vulnerable
  o anfitrión ya comprometido; el control de disco sigue siendo por vigilancia, no cuota dura.
- Medir espera inicial de disponibilidad (puede bloquear por el tiempo de creación del scope)
  y rehash de paquetes grandes; revisar UX de autorización, tarea en gris y errores.
- Compilar Rust y ejecutar pruebas reales; correr Ruff, tests afectados, test_seguimiento.py,
  test_doc_agentes.py, test_claves_comandos.py, test_b951_plugin_apagado.py; regenerar catálogos.
- Estado parcial: no integrar como terminado hasta los siete criterios; no empezar P-269.

## Evidencia adicional de la verificación

| Criterio | Resultado observado |
|---|---|
| 1. Compatibilidad y denegación | P-276 conserva `format: 5` para `self_tests`; P-271 aplica el mismo aislamiento a todos los formatos sin agregar otro. En WSL se instaló y autorizó un paquete Rust real con el bus de systemd del usuario inaccesible y, en otra corrida, con `user.max_user_namespaces=0` dentro de un namespace privado. En ambos: `NATIVE_UNAVAILABLE`, CLI 1 y carpeta de trabajos inexistente. El límite del anfitrión seguía en 15615. |
| 2–3. Archivos y red | En WSL Ubuntu 24.04 como `prueba`, el motor C de `test_kernel_motor_e_hijo` ejecutó las llamadas reales: archivo ajeno absoluto, relativo y enlace, HOME, `/home/prueba` y `/proc/<pid de pytest>/status` bloqueados. `socket` IPv4/IPv6/Unix, cambios de namespace y montajes rechazados; el hijo hereda el aislamiento. La sonda Rust instalada también comprobó IPv4/IPv6/Unix. |
| 4. Windows | Sonda de factibilidad con `ctypes`: `CreateAppContainerProfile` devolvió `0x0`; se prepararon `SECURITY_CAPABILITIES` sin capacidades y la política LPAC. `CreateProcessW` devolvió WinError 203 antes de poder verificar token, Job, red, Documents o entrada/salida en LPAC. El backend de producción sigue deshabilitado. El perfil de prueba `OmniCAD.P271.Verificacion` quedó en Windows. |
| 5. Entrada, salida y límites | Pruebas reales: escritura fuera de trabajo y en el paquete rechazada, lectura de la entrada y del recurso del paquete permitida. `test_ejemplo_rust_motor_biblioteca_recursos_y_config` y `test_autoprueba_rust` pasaron en WSL junto con los tests de límites, cancelación y limpieza. |
| 6. Estado y UX | CLI 0 con backend Linux disponible, 1 sin controles y en Windows; estado MCP concordante. Consulta WSL medida una vez: 203,63 ms en frío, 0,01 ms con caché. Capturas Qt nativas de Windows a 150 %. |
| 7. Portón | Catálogo generado con 470 herramientas, `cli.md` actualizado. `tests_afectados.py --correr` seleccionó 57 grupos; su primera corrida cortó por un test de plataforma corregido después. Según AGENTS se usaron los tests del ítem y los de documentación/seguimiento, sin suite nocturna. |

### Lista UX de la verificación

Capturas locales en `clon/.pytest_cache/p271-ux-ct17pezt/` (Qt `windows`, escala 1,5):

1. [x] Una tarjeta de tarea; `sistema-tarea.png`.
2. [x] Tres campos en la tarea de ejemplo; `test_la_tarjeta_arma_los_campos_y_avisa_sin_aislamiento` cubre «Más opciones».
3. [x] Pie visible con Cancelar y Correr/Autorizar a 150 %; `sistema-tarea.png`, `oscuro_moderno-autorizar.png`.
4. [x] Correr en gris con motivo; `sistema-tarea.png` y verificación del tooltip de Plugins.
5. [x] El estado de indisponibilidad se ve en la tarjeta; `sistema-tarea.png`.
6. [x] Aviso de un renglón en rojo con ícono; `sistema-tarea.png` (sin geometría cuando no arranca).
7. [x] Deshacer/importar se cubre en `test_sdk_tareas_nativas.py`; autorización y revocación en `test_sdk_dialogo_plugins.py`.
8. [x] Tooltips de Correr y Autorizar, con tecla en las tarjetas; `dialogo_tarea_nativa.py` y `dialogo_plugins.py`.
9. [x] «?» presente en las capturas; texto de autorización en `_pie`.
10. [x] No se agrega comando de cinta; CLI y MCP documentados.
11. [ ] Modo simple y experto no recorridos visualmente.
12. [x] Claro, oscuro y sistema probados a 150 %; los tres diálogos entran en 1024×700 lógicos.
13. [x] Sin animaciones nuevas.
14. [ ] Falta prueba con novato E7/E11.
15. [x] Lista con evidencia; [reglas en su fuente única](../protocolo_ux.md).

## Reverificación desde base/P-271 (25b45f44)

Rama `trabajo/chatgpt-P-271-verif`. Se aplica el contrato del §9 del plan sin modificarlo.
Esta sección sustituye el estado de disponibilidad Windows de la entrega anterior:
el commit base habilitaba Job Object con aviso, incompatible con el criterio 4.
Se restauró **available=false**, backend null y «No disponible: AppContainer sin verificar».
No se implementó ni se certificó LPAC; P-290 sigue pendiente. No se borra el Job Object
como mecanismo de límites ni se deshabilitan instalación y autorización.

### Cambios de verificación
- Se elimina la vía de reserva de producción por Job Object. Los tests de límites
  directos conservan su marcador independiente de los tests de tareas nativas.
- Linux: verificar descendientes de directorios de bibliotecas de sistema, además
  de ancestros; rechazo de enlaces/reparse del inventario; ejecutables systemd-run
  y nice resueltos en /usr/bin y comprobados como rutas de confianza.
- Verificar acceso de escritura a cgroup.kill; exigir el cerrojo de instalación
  y comparar SHA/autorización de nuevo antes de lanzar, incluso sin sha_esperado.
- Confirmación del lanzador tras chroot, pérdida de capacidades y seccomp; si falta
  la confirmación, se aborta y se limpia. MCP clasifica el fallo de controles como
  NATIVE_UNAVAILABLE. La espera integrada del centinela y la confirmación aún
  requieren prueba con systemd del usuario.
- Pasar cancelación a la preparación también en tareas antiguas.
- Se actualizan pruebas, guía y CHANGELOG. No se modifica PROJECT_LOG.md ni el plan.

| Criterio §9 | Evidencia de esta reverificación |
|---|---|
| 1. Compatibilidad y denegación | 21 pruebas del lector y puertos, formatos 1–5, aprobadas; instalación y autorización integradas pendientes. |
| 2. Archivos Linux | Motor C y sonda de confianza reales como nobody: lectura ajena absoluta/relativa/enlace, HOME y proc anfitrión bloqueados. Entrada y paquete legibles. |
| 3. Red y privilegios | Kernel real deniega sockets IPv4/IPv6/Unix, unshare y montaje; hijo aislado, no_new_privs. |
| 4. Windows | Cierre restaurado y estado probado por contrato; Windows real y LPAC pendientes. |
| 5. Versión, trabajo y límites | Lectura/escritura comprobadas en kernel real, SHA/inventario y cancelación de preparación; cgroup integrado, límites y limpieza de producción pendientes. |
| 6. MCP, CLI y UI | Código y pruebas de contrato actualizados, no ejecutados en integración; UX al 150 % pendiente. |
| 7. Portón | 39 tests en copia parcial exacta; Ruff, Rust, catálogo, suite completa y Windows/WSL pendientes. |

### Salida real de esta corrida

```
$ runuser -u nobody -- env HOME=/tmp PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/tmp/p271-verif/clon python -m pytest -k sdk -q -p no:cacheprovider
.......................................                                  [100%]
=============================== warnings summary ===============================
tests/test_sdk_manifiesto_puertos.py: 120 warnings
  /tmp/p271-verif/clon/omnicad/sdk_paquetes_nativos.py:136: DeprecationWarning: pathlib.PurePath.is_reserved() is deprecated and scheduled for removal in Python 3.15. Use os.path.isreserved() to detect reserved paths on Windows.
    and not PureWindowsPath(parte).is_reserved()

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
39 passed, 120 warnings in 0.52s
pytest_exit=0
```

18 pruebas de aislamiento (incluidas cuatro de núcleo real), 21 de manifiestos/puertos.
Se cotejaron los 10 blobs de fuentes y tests de la copia. No hay sustitutos del kernel;
sí hay pruebas de contrato con mocks que no certifican un backend. El fallo negativo
de preparación sale 125, no emite confirmación ni escribe el resultado.

```
$ runuser -u nobody -- systemd-run --user --scope --quiet --collect true
Failed to connect to user scope bus via local transport: No such file or directory
$ python -m ruff check .
/opt/pyvenv/bin/python: No module named ruff
ruff_exit=1
$ cargo test --offline
bash: line 1: cargo: command not found
cargo_exit=127
$ git ls-remote https://github.com/JerryblackVe/OmniCAD.git HEAD
fatal: unable to access 'https://github.com/JerryblackVe/OmniCAD.git/': Could not resolve host: github.com
```

**DEVOLVER**. Las pruebas de núcleo real de Linux no certifican la ruta de producción
completa con cgroup/systemd. La corrección de cierre de Windows cumple la condición
preventiva del §9 pero no implementa LPAC. Falta ejecutar las pruebas de despacho,
cgroup, API/CLI, Qt, ejemplo Rust, suites afectadas, Ruff, catálogos y UX en un checkout
completo. No iniciar P-290 ni integrar como completado.

## P-290 · LPAC en Windows real (9/12)

Windows 11 26200, usuario común, `main` sin rama aparte. Código: `clon/omnicad/sdk_contenedor_windows.py`, cableado en
`sdk_aislamiento_nativo.py` y `sdk_ejecutor_nativo.py`. Pruebas: `clon/tests/test_sdk_contenedor_windows.py` (11,
sin simulaciones: un CPython mínimo copiado del Python base corre como motor de verdad).

**Causa del WinError 203.** `CreateProcessW` con SECURITY_CAPABILITIES exige `LOCALAPPDATA` en el bloque de entorno;
sin ella falla con 203 (se halló quitando variables de a una). El sistema además fuerza TEMP/TMP del AppContainer a
`%LOCALAPPDATA%\Packages\<perfil>\AC\Temp` y no la crea: `LOCALAPPDATA` apunta a la carpeta del trabajo y se crea
esa carpeta después de dar el permiso.

**Qué se aplica.** Perfil propio (SID propio; desde B-1306 uno por plugin, `OmniCAD.Nativo.<id>` para un motor `.omplugin`; `OmniCAD.Motor.Nativo` solo queda para la prueba de arranque), atributo LPAC (`ALL_APPLICATION_PACKAGES_POLICY`
= opt-out), sin capacidades de red ni loopback, handles heredados solo la salida y NUL, proceso suspendido; se comprueba
el token (IsAppContainer, atributo `WIN://NOALLAPPPKG`, SID del perfil, capacidades exactas) y recién entonces entra al
Job Object y se reanuda. Permisos: versión instalada, leer y ejecutar; trabajo, leer y escribir.

| Criterio | Evidencia (pytest, Windows real) |
|---|---|
| Entrada y salida por carpetas autorizadas | `test_entrada_y_salida_van_solo_por_la_carpeta_del_trabajo`: lee `entrada.txt`, escribe en su carpeta y en su TEMP, no escribe en su paquete |
| No abre archivos personales | `test_no_abre_archivos_personales`: archivo ajeno, `Desktop` y `Documents` dan acceso denegado |
| Sin red | `test_no_tiene_red`: conectar a un servidor local falla y el servidor no recibe ninguna conexión |
| Hijos heredan el aislamiento | `test_los_procesos_hijos_heredan_el_aislamiento`: el hijo informa el mismo token, sin archivos ni red |
| Token AppContainer y LPAC | `test_el_token_del_motor_es_appcontainer_de_privilegios_reducidos` y `test_es_lpac_y_no_hereda_el_permiso_de_todos_los_paquetes` (un archivo concedido a «todos los paquetes» no se abre, otro concedido al SID del motor sí) |
| Job Object sigue limitando | `test_el_job_object_sigue_limitando_la_memoria` (estado «memoria») y `test_cancelar_mata_al_motor_y_a_sus_nietos` |
| Extremo a extremo | `test_lanza_el_motor_desde_su_carpeta_instalada` (`iniciar_tarea` con la cola y el custodio, motor `cmd.exe`) |
| Sin aislamiento, nunca en silencio | `test_sin_appcontainer_cae_al_job_object_con_aviso`, `test_windows_con_appcontainer_o_job_object`; si `lanzar` falla, `iniciar_tarea` dice «No disponible: aislamiento Windows» |

**Límites honestos.**
- Un solo perfil y SID para todos los motores del usuario (el aislamiento es contra la persona y la red, no entre plugins).
  El permiso de lectura sobre la carpeta instalada de cada plugin queda tras la corrida: un motor puede leer los archivos
  instalados de otro plugin, pero nada del usuario. Con dos tareas a la vez, también su carpeta de trabajo si conociera
  la ruta (no puede listar la carpeta que las contiene).
- Un EXE que necesite el registro o servicios de Windows (p. ej. `hostname.exe`, WSAStartup) no corre en LPAC; solo se
  concede `registryRead`, y solo a un CPython incluido (`python.exe -I -S -B -c`), cuya DLL no inicia sin ella.
- Motores con GPU bajo AppContainer: sin verificar (P-284 no tiene hardware).
- El ejemplo Rust del §9 sigue siendo de Linux; la prueba de Windows usa un CPython incluido.
- El LPAC se reconoce por el atributo de seguridad `WIN://NOALLAPPPKG` del token: la clase `TokenIsLessPrivilegedAppContainer`
  (46) devuelve STATUS_INVALID_INFO_CLASS en esta compilación.
