# Organización del trabajo de OmniCAD: auditoría del 2026-12-22

**Estado.** Se programa rápido y se integra lento. Un ítem se hace en 24 minutos (mediana de 28 ramas) y en las últimas tandas espera unas 2 h para entrar en `main`. Al cierre de esta auditoría había 15 ramas terminadas esperando. El cupo de Claude no frena (24 % del semanal); frenan la CPU del servidor y la verificación repetida.

Las 5 mejoras que más acortan la entrega:
1. **Una sola verificación por tanda** (ORG-3): hoy las ramas de Boceto se prueban enteras dos veces.
2. **Tests de a un archivo por proceso** (ORG-2): una caída cuesta un archivo y no la corrida.
3. **Todo pytest por `turno.py`, y después 8 lugares** (ORG-4).
4. **Bajar Boceto de 3 carriles a 2 y usar el lugar libre para bugs graves sin dueño** (ORG-8). Boceto trabaja solo en Boceto (Gerardo, 22/12).
5. **Poner al día el repo del servidor** (ORG-1): las sesiones arrancan con reglas de hace 312 commits.

---

## 1. Cómo se midió

- Mediciones del 22/12 entre las 16:40 y las 16:57 de Argentina. **El servidor trabaja en UTC** (3 h más); acá todas las horas son de Argentina.
- Todo fue en solo lectura. No se corrió la suite, la humo ni ninguna prueba de carga.
- «Medido» lleva comando o archivo. Lo demás dice **hipótesis** o **estimado**.
- Límites:
  - El ciclo sale de un solo día (22/12), con mucho trabajo; no es un promedio del mes.
  - El arranque de un ítem es la creación de su rama. Cuánto esperó antes en la cola no quedó registrado en ningún lado.
  - Las listas no tienen gravedad (H-14): la clasificación de la sección 7 sale de leer cada fila.
  - No se abrió `privado/`, ni el contenido de `settings.local.json`, ni los valores de `~/.claude/settings.json`.

### Lo que cambió desde los datos de partida

| Dato de partida | Ahora |
|---|---|
| `turno.py` deja 1 comando pesado a la vez | Cierto sin la variable, pero en el servidor `~/.claude/settings.json` ya pone `OMNICAD_TURNOS=6`. El problema es otro: las corridas más largas no pasan por `turno.py` (H-5) |
| 3 procesos `aislado trabajador` colgados | Queda 1 (2 h 07 de vida, 85 % de CPU). Los otros dos ya no estaban a las 16:52. El tema ya tiene rama: `item/B-1880`, creada a las 16:41 |
| Velocidad Superficie, Reparar Boceto y Pantalla quietas | Velocidad volvió a trabajar a las 16:41 (`item/B-1057b`, `item/B-1880`). A las 16:43 se crearon las ramas I3, P4 y C4 de Boceto |
| 208 worktrees en el servidor | 213 (209 limpios, 4 con cambios) |
| 45 faltantes, 121 mejoras, 133 en `despues.md` | Con el contador del propio repo (`scripts/seguimiento_json.py`, función `pendientes`): 201 bugs, 68 faltantes, 151 mejoras, 230 en `despues.md`. La diferencia es la forma de contar los ID sin guion (F4, SC6, RH1…) |

---

## 2. Hallazgos, de más grave a menos grave

### H-1 · La integración tarda más que el trabajo → ORG-3
**Medido.** Último commit de cada rama contra el reflog de `main` en la PC:

| Tanda | Ramas | Trabajo (mediana) | Espera hasta `main` (mediana) |
|---|---|---|---|
| 6 (05:33–06:04) | 6 | 23 min | 16 min |
| 7 (07:01–09:31) | 9 | 23 min | 24 min |
| 8 (11:38–11:44) | 6 | 29 min | 95 min |
| 9 (13:56) | 6 | 26 min | 120 min |
| 10 (14:43) | 1 | 58 min | 124 min |
| 11 | 3 | — | más de 170 min y sin cerrar a las 16:55 |

En las 28 ramas de las tandas 6 a 10, el 66 % del tiempo fue espera (1.836 de 2.794 min). Detalle en la sección 5.

### H-2 · Las ramas de Boceto se verifican enteras dos veces → ORG-3
**Medido.**
- «BOCETO BUGS VPS» une las ramas y corre `~/auditoria_boceto/correr_union.sh`: 623 archivos de test por unión. Para REP-7, P1 y C1 anotó «531 en verde en Windows, 10371 en el servidor» (`~/auditoria_boceto/ESTADO_COORDINACION.md`).
- El chat maestro volvió a unir **las mismas tres ramas** en `item/TANDA-11` y corrió otros 9.266 tests en verde (`~/coordinador/tanda11/grupo1.log`, `grupo3.log`, `lote1.log` a `lote3.log`).
- P2, I1 y C2 ya pasaron por la primera (11.005 en verde) y esperan la tanda 12, que los va a probar de nuevo.

### H-3 · Un «Segmentation fault» tira corridas enteras → ORG-2; la causa, B-1057
**Medido.**
- Suite del 22/12: la parte 2 cayó a los 19 min, se repitió y volvió a caer (`suite_noche/2026-12-22.parte2.txt` y `parte2_bis.txt`). La tercera terminó con 34 fallas (`parte2_ter.txt`).
- Tanda 11: `grupo2b.sh` cayó (rc 139) y obligó a relanzar en 3 lotes, de 16:02 a 16:36.
- `main` sin la tanda también cae: 2 de 6 corridas (`~/coordinador/tanda11/main_crash.out`).
- `scripts/ci_tests.py` corre un archivo por proceso: ahí una caída cuesta un archivo. Se usó el 17/12 (`~/suite.sh`), con 2.050 s para la suite entera (`~/suite/suite.seg`). La nocturna y las tandas volvieron a los grupos grandes.

B-1057 además es un bug de la app («la app puede caerse», `bugs.md:67`). Desde las 16:41 tiene rama (`item/B-1057b`).

### H-4 · Las sesiones del servidor arrancan con reglas viejas → ORG-1
**Medido.** `~/OmniCAD` está en `item/B-1326-N3N4` (`cd5d9724`, 19/12), 312 commits detrás de `main`. Las 5 sesiones del servidor tienen esa carpeta como directorio de trabajo: leen de ahí `CLAUDE.md`, `AGENTS.md`, `docs/brief.md`, `ahora.md` y los hooks.
Caso concreto: la regla «nunca `pkill -f`» entró en `docs/brief.md` el 22/12, después de que un `pkill` cortara media suite. `grep -c pkill docs/brief.md` da **0** en esa carpeta y 1 en `main`.

### H-5 · El tope de tests a la vez no se cumple → ORG-2 y ORG-4
**Medido.** El tope vale 6, pero las tandas (`grupo*.sh`, `lotes.sh`), `correr_union.sh`, la nocturna (`suite_main.sh`) y varias corridas sueltas llaman a pytest con `timeout`, sin `turno.py`. A las 16:52 había 8 pytest vivos; solo 3 tenían `turno.py` como padre.
La carga llegó a **23,05** a las 14:20 (`sar -q`), sobre 12 hilos. La coordinación terminó pidiendo por mensaje «máximo 2 procesos de pytest en tu carril».
**Hipótesis:** se lo saltean porque el plazo por defecto es de 900 s y sus grupos duran de 75 a 102 min.

### H-6 · Dos sesiones coordinan y el acuerdo no está en el repo → ORG-5
**Medido.**
- «OmniCAD · Chat maestro» y «BOCETO BUGS VPS» abren sesiones, reparten números de fila y verifican en Windows.
- Lo acordado (5 sesiones entre las dos, archivos compartidos, quién integra) vive solo en `~/auditoria_boceto/ESTADO_COORDINACION.md` y `REGLAS_REPARACION.md`, en el servidor.
- `CLAUDE.md` nombra otra estructura: coordinador, E1 a E11 y «Coordinador principal OmniCAD». Entre las 38 sesiones sin archivar no hay ninguna con esos nombres.

El reparto de archivos sí funciona: entre las ramas de Boceto y las de Sólido y Velocidad no hay ningún archivo de código en común.

### H-7 · Bugs graves de prioridad 1 sin sesión, y sesiones en ítems menores → ORG-8
**Medido** con las filas de `docs/seguimiento/`.
- Sin sesión: B-1754 (Vaciado sigue sin terminar a los 420 s), B-947 (Exportar pisa un archivo sin preguntar, desde el 3/12), B-1204 (volumen errado en 4,7 %), B-647 («No responde» 15–20 s al cancelar Engrosar, desde el 19/11), B-678 (7 de 500 extrusiones difieren de Fusion).
- Sin sesión, marcadas «🚨 Prioridad 1 · Velocidad»: B-972, B-1045, P-232, P-233 y P-244.
- Con sesión: B-1803 y B-1804 (Voronoi, que no figura en la lista de prioridad 1 de `CLAUDE.md`) y B-986, B-989, B-978, B-1780 y B-1781, todas de dificultad Baja.
- Boceto: en `item/BOCETO-REP-REGISTRO` **no queda pendiente ningún hallazgo bloqueante ni alto** de los 132. Quedan 6 medios y 71 bajos, con tres sesiones. El carril API (I3) ya trabaja en los bajos.

### H-8 · La cola de prueba en Windows crece y no tiene sesión → ORG-9
**Medido.**
- 42 hallazgos de Boceto en «Falta ver en Windows» (`item/BOCETO-REP-REGISTRO`: 32 medios, 9 altos y 1 bajo).
- B-48 (caída nativa) espera a E11 desde el 14/11 (`bugs.md:95`, `ahora.md:57`).
- `ahora.md:18` asigna un ítem a `e11-componentes`, y esa sesión no está entre las 38.
- Probar antes de integrar sirve: en la tanda 7 la prueba en Windows obligó a sacar dos cambios que ya estaban en `main`, el tope de malla de B-1610 (09:31) y el «pegado primero» de Unir (11:33).

### H-9 · La nocturna no corre todas las noches → ORG-6
**Medido.** Hay resultados del 19/12 y del 22/12, nada del 20 ni del 21 (`ls ~/coordinador/suite_noche`). El usuario no tiene crontab. La próxima depende de un proceso suelto: `sh -c "sleep 51901; …suite_main.sh"`. Si se reinicia el servidor, no corre; y después de esta no hay otra programada.

### H-10 · La auditoría de Boceto vive solo en una máquina que vence → ORG-7
**Medido.** `REPORTE_BOCETO.md` (los 132 hallazgos), el estado de la coordinación, las entregas y las capturas están en `~/auditoria_boceto` del servidor. No están en git ni en `evidencias/` de la PC. La prueba de Oracle vence cerca del 16/01/2027 (`CLAUDE.md`, «Dónde se trabaja»).

### H-11 · 197 commits sin subir a GitHub → ORG-S1
**Medido.** `git rev-list --count origin/main..main` da 197; `origin/main` es del 19/12. Hay copia en la PC y en el servidor, ninguna fuera de esos dos. Además, `CLAUDE.md` dice que el push es solo a pedido, y la memoria «Push siempre» (8/12) dice que se suba sin preguntar.

### H-12 · `PROJECT_LOG.md`: el 68 % son entradas repetidas → ORG-10
**Medido.** 1.606.420 bytes; 6 secciones «## Registro» y 3 «## Lecciones aprendidas»; 5.285 entradas, de las que 1.690 son distintas. `AGENTS.md:199` dice que el Registro conserva 2 días. `docs/historial/` no se toca desde el 13/11. Ya tiene dos filas para lo mismo: B-1243 y B-1270.
**Hipótesis:** se duplica al resolver conflictos de merge, porque casi todas las ramas agregan arriba del mismo archivo.

### H-13 · Tres archivos que tocan todas las ramas de Sólido y Velocidad → ORG-11
**Medido.** `CHANGELOG.md`, `PROJECT_LOG.md` y `docs/seguimiento/bugs.md` cambian en 7 de 11 ramas sin integrar (VEL-2, VEL-3, SOLIDO-10, 11 y 12, SDK-1223 y TANDA-11). Las de Boceto (C3, P3, I2) no los tocan: entregan las filas aparte y las carga quien integra. Es la forma que conviene copiar.

### H-14 · Las listas no dicen la gravedad → ORG-12
**Medido.** Las columnas son ID, Qué, Estado, Dificultad, Queda, Evidencia y Verificado. «Dificultad» es cuánto cuesta, no cuánto daña: B-947 (pisa archivos) y B-948 (flechas poco visibles) figuran las dos «Abierto · Media».

### H-15 · `ahora.md` no sirve como cola → ORG-8
**Medido.**
- La línea 3 da P-422 por hecho y P-421 como siguiente; la 36, al revés. Los dos ya están fuera de las listas.
- De 141 ID que nombra, 92 ya no están en ninguna lista.
- La línea 63 dice «Hechos y esperando integrar: ninguno», con 15 ramas esperando.
- Las líneas 14 y 15 dan por en curso SOLIDO-10 y VEL-1, que ya tienen commit de cierre.
- Las líneas 24 a 42 son historia; la 59 fija una meta para el 30/11.

### H-16 · Reglas vencidas o que se contradicen → ORG-S2 y ORG-13

| Dónde | Dice | Realidad medida |
|---|---|---|
| `CLAUDE.md:22`, `:184-213` | Cupo hasta el 30/11, «del 3 al 5/12 manda esto», plan Pro, ritmo por fechas de noviembre | Plan Max, 24 % del semanal a un día y medio del reinicio |
| `CLAUDE.md:212` | «Nunca Opus» | Los dos coordinadores corren en Opus 5.6; el Registro dice «a Opus, lo pidió Gerardo» |
| `CLAUDE.md`, tabla E1–E11 | 11 carriles fijos | Ninguno existe con ese nombre |
| `CLAUDE.md:75` | «Tests de a 1» | Vale para la PC; el servidor usa 6 y la regla no lo nombra |
| `CLAUDE.md:118`, `docs/brief.md:13` | Las sesiones de ejecución no commitean | Todas commitean en su rama, y hace falta para integrar |
| `CLAUDE.md`, reglas 11 y 18 | OpenCode y CodeBuddy siempre con trabajo | `~/coordinador/opencode_cola/` de la PC está vacía; en el servidor no existe |
| `docs/coordinacion.md:244` | «Prohibidos: OpenCode Go (sin suscripción)» | La tabla de la misma sección lo usa con «suscripción de Gerardo» |
| `docs/coordinacion.md:330` | «La PC […] hoy corre TODO» | Desde el 17/12 se trabaja en el servidor |
| `docs/coordinacion.md:18-55` | VPS de Google, GitHub Actions y `vps.py` | Fuera de uso desde el 11/12, como avisa la línea 22 |
| `CLAUDE.md`, regla 3, y Protocolo, punto 1 | Un ítem por sesión y vaciar al cerrarlo | Reparar Boceto cerró I2 al 36 % y pidió «vaciame»; Pantalla cerró P1, P2 y P3 y está al 33 % |
| `.claude/hooks/inicio.sh` | Informar a «Coordinador principal OmniCAD» | Esa sesión no existe |
| `docs/seguimiento/agenda.md` | AG-12 a AG-16, para el 19, 20 y 23/11 | Vencidas hace un mes y sin hacer. AG-14 es justo «bajar las reglas de 68 KB a 20 KB» |

### H-17 · Cada sesión arranca con mucho contexto cargado → ORG-13
**Medido** con `get_usage`, sin contar mensajes:

| | En la PC | En el servidor |
|---|---|---|
| Reglas y memoria | 33.000 tokens | 20.600 |
| Skills | 29.900 | 9.900 |
| Herramientas (sistema y MCP) | 48.000 | 29.300 |
| Prompt del sistema | 12.000 | 11.200 |
| **Total aproximado** | **123.000** | **71.000** |

`CLAUDE.md` (30.758 caracteres), `AGENTS.md` (19.955) y el `CLAUDE.md` global (18.154) son la parte que se puede recortar desde el proyecto. No es lo que frena las entregas, pero se relee en cada turno.

### H-18 · Procesos huérfanos que se comen un hilo cada uno → ORG-14
**Medido.** Los tres venían de tests, con el padre muerto (PPID 1): dos de `test_b160_step_roto.py` (en SDK-1580 y BOCETOS-8) y uno de `test_caza_regresion.py` (en BOCETO-REP-C2). Lo dice `PYTEST_CURRENT_TEST` en `/proc/<pid>/environ`. Entre los tres ocupaban unos 2,8 de los 12 hilos. En `/tmp` hay además 40.208 carpetas `omnicad*` (2,2 GB).
**Hipótesis:** el hilo que vigila al padre (`aislado.py:575`, `pedidos_del_padre`) no llega a correr mientras OpenCascade calcula sin soltar el GIL.

### H-19 · Rojos por carga que se investigan a mano → ORG-2
**Medido.** La unión de P2, I1 y C2 dio «3 rojos de carga que pasan solos». VEL-2 anotó 2 iguales. En las listas hay al menos B-957, B-1096, B-1107, B-1673 y B-1860 por lo mismo. Nada los repite solos de forma automática.

### H-20 · `tests_afectados.py` trabaja sin tiempos en el servidor → ORG-2
**Medido.** `evidencias/tiempos.json` no existe en `~/OmniCAD`, así que cada archivo cuenta 30 s (`SEGUNDOS_SIN_MEDIR`). El de la PC es del 7/11.

### H-21 · Permisos: nada frena lo irreversible → ORG-15
**Medido.** Las 5 sesiones del servidor corren con `--permission-mode=bypassPermissions`. `.claude/settings.json` tiene solo hooks, ninguna regla `deny`. En la PC está `skipDangerousModePermissionPrompt` y hay 0 reglas `deny`. Lo que no se puede romper (forzar un push, `pkill` por nombre, `privado/`) está solo en prosa.

### H-22 · Dos numeraciones «H» → ORG-12
**Medido.** H1 a H132 son hallazgos de la auditoría de Boceto; H-4 a H-122 son filas de `faltantes.md` y `mejoras.md`. El propio registro lo aclara en su encabezado. Se confunden en commits y novedades («H-82» contra «H82»).

### H-23 · Filas duplicadas o ya resueltas → ORG-12
**Medido leyendo las filas:**
- Lo mismo: B-1243 y B-1270 (Registro repetido); B-928 y B-1374 (cambiar el tema congela); P-196 y CF-6 (diálogo «¿Qué desea diseñar?»).
- Contenidas: B-957 en B-1860 (`b_855` con carga); B-1333 en B-1419.
- **Hipótesis**, misma causa: B-935, B-1126 y B-1057 (caída de tests de ventana en Linux).
- Para revisar: B-1018 (el worktree queda sin el módulo Rust). Hoy `import omnicad._rs` funciona desde VEL-3 y SOLIDO-12.
- Encabezados viejos: `faltantes.md` dice 55 y son 68; `despues.md` dice 136 y son 230.
- 91 filas de faltantes y mejoras se verificaron por última vez en octubre.

### H-24 · Worktrees y ramas que sobran → ORG-S3
**Medido.** Servidor: 213 worktrees (9,3 GB) y 305 ramas `item/*` ya fusionadas. PC: 99 worktrees y 87 ramas fusionadas. El disco está al 14 %: molesta, no frena. `scripts/limpiar_worktrees.sh` existe, pero nadie lo lanza.

### H-25 · Sesiones viejas sin archivar → ORG-S4
**Medido.** De las 38 sesiones, 21 son de OmniCAD o de su carpeta; 8 están en uso (sección 3). Dos piden respuesta desde hace rato: «Mech-ams.com en OmniCAD» (17/12) y «Kernel híbrido Rust y OpenCascade» (22/12).

### H-26 · Lecturas cortadas por un plugin → sin tarea
**Medido en esta sesión.** `context-mode` recorta resultados desde unos 4–8 KB: leer `ahora.md` (8,9 KB) entero devolvió 3 líneas y hubo que leerlo en partes. Sin tarea porque es configuración personal de Gerardo; alcanza con saber que hay que leer por tramos.

---

## 3. Sesiones

| Sesión | La abrió | Modelo | Ítem | Estado a las 16:41 | Contexto |
|---|---|---|---|---|---|
| OmniCAD · Chat maestro | Gerardo (traspaso) | Opus 5.6 alto | Integra la tanda 11 y reparte Sólido y Velocidad | Trabajando | 39 % (tope 40) |
| BOCETO BUGS VPS | Gerardo | Opus 5.6 alto | Coordina los 3 carriles de Boceto y verifica en Windows | Quieta entre avisos | 35 % |
| Sólido 10 | Chat maestro | Sonnet 5.6 alto | SOLIDO-10, 11 y 12: cerrados, sin integrar | Trabajando | 22 % |
| Velocidad Superficie | Chat maestro | Sonnet 5.6 alto | VEL-1, 2 y 3: cerrados, sin integrar. Sigue con B-1057 y B-1880 | Trabajando | 24 % |
| Boceto carril Cálculo | BOCETO BUGS VPS | Sonnet 5.6 alto | C1 a C3 cerrados; C4 desde las 16:43 | Trabajando | 27 % |
| Boceto carril Pantalla | BOCETO BUGS VPS | Sonnet 5.6 alto | P1 a P3 cerrados; P4 desde las 16:43 | Con informe sin leer desde las 16:30 | 33 % |
| Reparar Boceto (API) | BOCETO BUGS VPS | Sonnet 5.6 alto | I1 e I2 cerrados; I3 desde las 16:43 | Con informe sin leer desde las 16:24 | 36 % (pasada) |
| IDEAS OMINCAD | Gerardo | Sonnet 5.6 alto | Ideas y consultas | Quieta | sin medir |

- **Quietas con trabajo pendiente:** Pantalla esperó 13 min y Reparar Boceto 19 min, desde su informe hasta la rama nueva.
- **Mismos archivos o ramas:**
  - `item/TANDA-11` contiene C1, P1 y REP-7, así que toca lo mismo que C3, P3 e I2. Mientras no entre, los carriles apilan ramas encima.
  - SOLIDO-10 y VEL-3 tocan `nucleo/geometria.py`; SOLIDO-10 y 11, `nucleo/solidos_modificar.py`; SOLIDO-11 y 12, `scripts/caza/conocidos.json`.
- **Otras de OmniCAD, quietas y sin proceso:** plugin anotacion, PLUGIN CORTADOR UNION, PLUGIN TRASADOR PRO, PLUGIN PATRONES PRO, PLUGIN FEM, PLUGIN ORGANIZADOR CAJA, SDK dibujo libre (P-573), Plugin Cortar y unir (Fase 1), dos de Patrones PRO, Skill global buenas_practicas, Kernel híbrido Rust y OpenCascade, y Mech-ams.com en OmniCAD.

## 4. Coordinación: quién hace qué hoy

| Paso | Lo hace | Problema |
|---|---|---|
| Asignar | Chat maestro (Sólido y Velocidad) y BOCETO BUGS VPS (Boceto) | Dos cabezas; el acuerdo está fuera del repo (H-6) |
| Commit en la rama | Cada sesión | La regla escrita lo prohíbe (H-16) |
| Revisar el diff | Quien asignó | Bien |
| Unir y probar en el servidor | BOCETO BUGS VPS y otra vez el chat maestro | Doble (H-2) |
| Probar en Windows | Los dos, sin mouse real | Lo que pide mouse real se acumula (H-8) |
| Pasar a `main` | Chat maestro | Una sola fila para 5 sesiones (H-1) |
| Números de fila | Chat maestro | Bien: evita ID repetidos |

**Colas a las 16:55:** integración, 15 ramas (REP-7, C1, P1 · C2, P2, I1 · C3, P3, I2 · VEL-1, 2, 3 · SOLIDO-10, 11, 12), sin contar SDK-1223, que no pasó la revisión de seguridad. Windows con mouse, 42 hallazgos de Boceto más B-48, B-1072, B-1416 y B-738. OK de Gerardo: el push y la limpieza.

## 5. Ciclo de entrega

«Trabajo» va de la creación de la rama a su último commit. «Espera», de ahí a `main` en la PC.

| Ítem | Arranca | Termina | En `main` | Trabajo | Espera |
|---|---|---|---|---|---|
| SOLIDO-6 | 06:57 | 07:18 | 07:30 | 22 min | 12 min |
| SDK-1630 | 07:16 | 07:31 | 08:05 | 15 min | 33 min |
| BOCETO-REP-1 | 07:18 | 08:30 | 09:22 | 72 min | 52 min |
| BOCETO-REP-3 | 09:16 | 10:11 | 11:38 | 55 min | 87 min |
| MODIFICAR-7 | 09:22 | 09:33 | 11:38 | 11 min | 124 min |
| SOLIDO-7 | 09:22 | 09:56 | 11:38 | 34 min | 102 min |
| RESTO-8 | 09:22 | 09:44 | 11:42 | 22 min | 118 min |
| SOLIDO-8 | 09:58 | 10:25 | 13:56 | 27 min | 211 min |
| RESTO-9 | 09:58 | 10:08 | 13:56 | 10 min | 228 min |
| MODIFICAR-8 | 09:58 | 12:05 | 13:56 | 127 min | 111 min |
| SOLIDO-9 | 11:50 | 12:15 | 13:56 | 24 min | 101 min |
| RESTO-10 | 11:51 | 12:11 | 13:56 | 20 min | 104 min |
| BOCETO-REP-6 | 11:41 | 12:39 | 14:43 | 58 min | 124 min |

**Dónde se va el tiempo de la tanda 11** (horas de los archivos de `~/coordinador/tanda11`):

| Etapa | Duración |
|---|---|
| Unir las 3 ramas y resolver (14:47–14:56) | 9 min |
| Preparar y elegir tests (hasta las 15:05) | 9 min |
| Grupo 3 | 84 min, 2 rojos |
| Grupo 1 | 102 min, 1 rojo |
| Caída del grupo 2 y relanzamiento en lotes | hasta las 16:36 |
| Buscar si la caída ya estaba en `main` | hasta después de las 16:42 |

La etapa más cara es **verificar la tanda**, por tres razones medidas: grupos largos en un solo proceso, una caída que obliga a repetir y una suite que ya se había corrido. Esperar a juntar una tanda es la segunda: SOLIDO-8 y RESTO-9 terminaron a las 10:25 y 10:08, y su tanda se empezó a unir a las 12:37.

## 6. Capacidad del servidor

| Recurso | Medido | Máximo recomendado | Cálculo |
|---|---|---|---|
| CPU | **6 núcleos físicos, 12 hilos** (`lscpu`). Uso por hora: 14 h 82 %, 15 h 96 %, 16 h 86 %. Carga máxima 23,05 | Carga de 10 a 12 | — |
| RAM | 62 GB; el máximo usado del 22/12 fue 12,8 GB | No limita | 8 pytest × 2,2 GB (el más grande visto) = 18 GB |
| Disco | 14 % de 193 GB | No limita | Worktrees 9,3 GB, `/tmp` 2,2 GB |
| Un pytest | 90–115 % de un hilo calculando, 9–45 % esperando; 0,35–0,75 GB típico | — | Con carga 9,6, un huérfano y 8 pytest: (9,6 − 1) ÷ 8 ≈ 1,1 hilos cada uno, contando su trabajador. Se usa 1,25 por margen |
| Una sesión de Claude | 0,25 GB y menos del 1 % de CPU sostenido | 5 ejecutoras y 1 integradora | Ver abajo |
| **Pytest a la vez** | Tope 6, no se cumple | **8** (`OMNICAD_TURNOS=8`) | (12 hilos − 2 de reserva) ÷ 1,25 = 8 |
| Suite completa | 4 partes: 76 min la más larga | 30–40 min | 2.734 + 2.952 + 3.463 + 4.561 = 13.710 s; ÷ 6 = 38 min, ÷ 8 = 29 min |

- **Recomendación: `OMNICAD_TURNOS=8`, recién cuando todo pytest pase por `turno.py`** (ORG-2 y ORG-3). Antes, dejar 6: con corridas por fuera, subirlo empeora la carga.
- **Sesiones: 5 ejecutoras.** 5 con un pytest cada una más 3 lugares para integrar suman 8. Una sexta ejecutora hoy solo alarga la fila de integración.
- **Hipótesis a comprobar:** entre 6 y 8 procesos comparten núcleo físico, así que la ganancia puede ser menor que la cuenta. ORG-4 lo mide y dice cuándo volver a 6.
- **Qué sobra:** los huérfanos (H-18) y la segunda verificación (H-2).

## 7. Reparto propuesto

| Sesión | Ítems en orden | Por qué |
|---|---|---|
| **Chat maestro** (integra) | Tanda 11 → tanda 12 con P2, I1, C2, VEL-1 a 3 y SOLIDO-10 a 12 → tanda 13 con C3, P3 e I2 | Vaciar la fila antes de repartir más |
| **Sólido** | B-1754 → B-1755 → B-647 → B-678 → B-1753 | Cuelgue primero; B-1755 es del mismo comando y corto; B-1753 es largo y va último. Sale Voronoi: ya está hecho y no era prioridad 1 |
| **Velocidad** | B-1057 → B-1880 → P-244 → B-1045 → B-972 → P-233 → P-232 | La caída frena a todos. Después, las cinco filas marcadas «🚨 Prioridad 1» |
| **Boceto Cálculo** | C4 (B-1674 y H56) → B-1667 → B-1668 → B-1680 → B-1690 → B-1381 → B-1530 → bajos de Cálculo y API | Geometría de boceto que sale mal, antes que los hallazgos bajos |
| **Boceto Pantalla** | P4 (últimos medios) → B-1745 → B-411 → B-1662 → B-1663 → B-1664 → bajos de Pantalla | Primero lo que traba la ventana o confunde al terminar |
| **Reparar Boceto (API)** | Cerrar I3 y terminar | Deja su lugar. No pasa a otra cosa: Boceto no se mezcla |
| **Archivos y Superficie** (nueva, la abre el chat maestro) | B-947 → B-946 → B-1204 → B-1810 → B-1451 | B-947 pierde archivos del usuario y lleva 19 días sin dueño. Superficie, tercera prioridad, no tiene carril propio |
| **Windows (E11)**, con el OK de Gerardo | 42 hallazgos de Boceto en un solo lote → B-48 → B-1416 → B-1072 → B-738 | Un lote pide la PC una sola vez |

- **No asignar todavía:** B-872 (3 vías probadas y fallidas, su fila dice «no repetir»); B-1620, B-1623 y B-1625 (falta medir en Fusion); B-594 (su último arreglo se sacó por dar mal: necesita otra idea).
- **Cruces a cuidar:** B-1204 toca `nucleo/geometria.py`, igual que VEL-3 y SOLIDO-10. Entra después de la tanda 12.

---

## 8. Plan para el agente que aplica

Las tareas van en orden. Las rutas son desde la raíz del repo. En el servidor, `~/OmniCAD` es el repo. Ninguna de esta sección necesita el «sí» de Gerardo; las que sí están en la sección 9.

**Antes de empezar:** avisá al chat maestro y a BOCETO BUGS VPS qué vas a tocar. Trabajá en un worktree nuevo (`bash scripts/worktree_item.sh crear ORG`). En la PC hay cambios ajenos sin commitear en `PROJECT_LOG.md` y `docs/seguimiento/bugs.md`: no los commitees ni los pierdas.

### ORG-1 · Poner `~/OmniCAD` del servidor en `main`
- **Depende de:** nada.
- **Cambiar:** en el servidor:
  ```
  git -C ~/OmniCAD status --short        # tiene que salir vacío
  git -C ~/OmniCAD switch main
  ```
  `receive.denyCurrentBranch` ya es `updateInstead`: cada `git push oracle main` va a actualizar también esos archivos.
- **Después:** pedir a cada sesión del servidor, al cerrar su ítem, que se vacíe para releer las reglas.
- **Riesgo:** medio. `omnicad._rs` y el `.venv` que usan todos los worktrees están en esa carpeta; no van a git y no cambian. Con archivos sueltos ahí, un push siguiente se rechaza. Hacelo sin tests corriendo desde `~/OmniCAD/clon`.
- **Volver atrás:** `git -C ~/OmniCAD switch item/B-1326-N3N4`.
- **Listo cuando:** `git -C ~/OmniCAD branch --show-current` da `main`, `grep -c pkill ~/OmniCAD/docs/brief.md` da 1 y, desde un worktree, `import omnicad._rs` funciona.

### ORG-2 · Un corredor de tests que aguante caídas y repita solo lo rojo
- **Depende de:** nada.
- **Cambiar:** crear `scripts/suite_rapida.sh` con este texto. Probado el 22/12 con comandos simulados (bien, rojo, rojo solo con carga, vacío y caída); **sin probar con pytest real**.
  ```bash
  #!/usr/bin/env bash
  # Tests de a UN archivo por proceso, en los mismos lugares de turno.py que usan las sesiones: una caída
  # («Segmentation fault») cuesta un archivo y no la corrida. Lo que falla se repite solo al final.
  # Uso, desde el clon/ del worktree: bash ../scripts/suite_rapida.sh <carpeta> [tests/test_a.py ...]   (sin lista: todos)
  set -u
  D=$1; shift; mkdir -p "$D/solo"; rm -f "$D"/*.txt "$D"/*.xml "$D"/solo/* "$D"/LISTO
  PY=${OMNICAD_PY:-$HOME/OmniCAD/clon/.venv/bin/python}
  export OMNICAD_TURNOS=${OMNICAD_TURNOS:-6}   # turno.py sin la variable deja pasar de a 1 (p. ej. desde cron)
  export PY OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 OMNICAD_VALIDACION=comparar
  if [ $# -gt 0 ]; then printf '%s\n' "$@"; else ls tests/test_*.py; fi > "$D/lista"
  uno() {  # carpeta archivo
    s=$1/$(basename "$2" .py).txt
    "$PY" ../scripts/turno.py --plazo 900 -- xvfb-run -a "$PY" -m pytest "$2" -q -p no:cacheprovider --junitxml="${s%.txt}.xml" > "$s" 2>&1
    echo "rc=$?" >> "$s"
  }
  export -f uno
  con_fallas() { while read -r a; do grep -qE '^rc=(0|5)$' "$1/$(basename "$a" .py).txt" || echo "$a"; done < "$2"; }
  xargs -a "$D/lista" -P "$OMNICAD_TURNOS" -I{} bash -c 'uno "$1" "$2"' _ "$D" {}
  con_fallas "$D" "$D/lista" > "$D/fallaron"
  while read -r a; do uno "$D/solo" "$a" < /dev/null; done < "$D/fallaron"
  con_fallas "$D/solo" "$D/fallaron" > "$D/rojos"
  echo "archivos $(wc -l < "$D/lista") · fallaron en paralelo $(wc -l < "$D/fallaron") · rojos también solos $(wc -l < "$D/rojos")" | tee "$D/LISTO"
  [ ! -s "$D/rojos" ]
  ```
  - Pasale la carpeta con ruta absoluta.
  - Tras la primera corrida completa, desde la raíz: `clon/.venv/bin/python scripts/tiempos.py <carpeta> --salida ~/OmniCAD/evidencias/tiempos.json` (resuelve H-20).
  - Sumar el script al mapa de `AGENTS.md` (fila `scripts/`).
- **Ojo:** lo que falla en paralelo y pasa solo no bloquea, pero se anota en B-1860. No es permiso para ignorarlo.
- **Riesgo:** bajo, archivo nuevo. Cada archivo paga el arranque de pytest; el 17/12 la suite de a un archivo tardó 34 min en total.
- **Volver atrás:** borrar el script.
- **Listo cuando:** con 3 archivos que pasan termina en 0; con un test de prueba que hace `os.abort()` termina en 1, lista solo ese archivo y corre los demás; y existe `tiempos.json`.

### ORG-3 · Una sola verificación por tanda
- **Depende de:** ORG-2.
- **Cambiar:** agregar en `docs/coordinacion.md`, después de «Servidor de Oracle»:
  ```
  ## Tandas de integración (una verificación por rama)
  - Integra una sola sesión: «OmniCAD · Chat maestro». Las demás entregan rama, filas y novedades.
  - Quien coordina un carril revisa el diff y prueba en Windows. No corre la unión en el servidor.
  - La tanda sale cuando el integrador queda libre, con lo que haya listo. No espera a que terminen otras.
  - Pasos: worktree `TANDA-n` desde `main` → unir → ruff → `bash ../scripts/suite_rapida.sh ~/coordinador/tanda-n`.
  - Rojos: se comparan con `~/coordinador/suite_noche/rojos.txt`. Si un rojo nuevo sale de una rama, esa rama se saca
    y va a la tanda siguiente; el resto entra. No se frena la tanda para arreglarla.
  - Windows se prueba antes de pasar a `main` si la rama toca `ui/`, el visor o la malla.
  - Con 8 ramas o más esperando, no se reparte trabajo nuevo hasta bajar de 4.
  ```
  Avisar a BOCETO BUGS VPS que deje de lanzar `correr_union.sh` desde la próxima entrega. No cortar la que esté corriendo.
- **Riesgo:** medio: una falla de Boceto se ve más tarde, en la tanda. Lo cubre sacar la rama.
- **Volver atrás:** borrar la sección y volver a usar `correr_union.sh`.
- **Listo cuando:** dos tandas seguidas entran en `main` en menos de 60 min desde que se crea su worktree, y cada rama figura en una sola corrida grande del servidor.
- **Ganancia estimada:** la espera baja de unas 2 h a 45–60 min.

### ORG-4 · Subir a 8 lugares y medir
- **Depende de:** ORG-2, ORG-3 y ORG-14.
- **Cambiar:** en `~/.claude/settings.json` del servidor, `"OMNICAD_TURNOS": "6"` → `"8"`. Vale para las sesiones que arrancan después. No cambies el «Tests de a 1» de `CLAUDE.md`: es de la PC y lo ata `tests/test_reglas_coherentes.py`.
- **Medir un día:** `sar -q` (carga) y, por tanda, «fallaron en paralelo» y duración.
- **Riesgo:** medio: más rojos por carga.
- **Volver atrás:** poner `6`. Hacelo si la carga pasa de 12 más de 30 min, o si «fallaron en paralelo» sube más del doble.
- **Listo cuando:** hay un día medido con 8 y la decisión (8 o 6) anotada en `docs/coordinacion.md` › «Servidor de Oracle».

### ORG-5 · Dejar escrito quién coordina qué
- **Depende de:** ORG-3.
- **Cambiar:**
  - En `docs/coordinacion.md`, después de la sección de ORG-3, agregar:
    ```
    ## Quién coordina (diciembre de 2026)
    | Sesión | Reparte | No hace |
    |---|---|---|
    | OmniCAD · Chat maestro | Sólido, Velocidad, Archivos y Superficie; da los números de fila; integra | — |
    | BOCETO BUGS VPS | Solo Boceto: la auditoría y las filas «Bocetos» de las listas; revisa y prueba en Windows | Otras áreas, pasar a `main`, correr la unión en el servidor |
    | IDEAS OMINCAD | Nada: revisa ideas y las manda al chat maestro | Código, abrir sesiones de ejecución |
    Tope: 5 sesiones de ejecución entre las dos. Antes de abrir otra, avisar a la otra coordinación.
    Boceto no se mezcla (Gerardo, 2026-12-22): sus carriles no toman otras áreas y ninguna otra sesión toma filas de Boceto (salvo
    B-1057, que ya está en Velocidad). Lo que aparezca de otra área se le pasa al chat maestro.
    ```
  - En `.claude/hooks/inicio.sh`, punto 2, cambiar `E1–E11: informá al coordinador por SendMessage a «Coordinador principal OmniCAD»; el coordinador informa al chat maestro (nombre en ~/omnicad_chat_maestro.txt).` por `Informá por SendMessage a la sesión que te abrió (Chat maestro o BOCETO BUGS VPS).`
- **Riesgo:** bajo.
- **Volver atrás:** revertir el commit.
- **Listo cuando:** `bash .claude/hooks/inicio.sh` imprime un JSON válido sin «Coordinador principal», y `test_reglas_coherentes.py` queda verde.

### ORG-6 · Nocturna fija, todas las noches
- **Depende de:** ORG-2.
- **Cambiar:**
  1. En `~/coordinador/suite_main.sh`, reemplazar el bloque `for i in 0 1 2 3 … wait` por:
     ```bash
     git -C ~/OmniCAD/.worktrees/SUITE checkout -q --detach main || exit 1
     bash ../scripts/suite_rapida.sh "$D/$hoy"
     ```
  2. Armar `ultima.txt` con el texto de `$D/$hoy/LISTO` y la lista `$D/$hoy/rojos`; `rojos.txt` sale de `grep -hoE '^(FAILED|ERROR) [^ ]+' "$D/$hoy"/solo/*.txt | cut -d' ' -f2 | sort -u`. Dejar igual la humo y el aviso del kernel.
  3. `lentos.txt` sale de `python scripts/tiempos.py "$D/$hoy"`, que ya imprime los 30 más lentos.
  4. Programarla a las 02:00 de Argentina, guardando antes el script viejo como `suite_main.sh.bak`:
     ```
     (crontab -l 2>/dev/null; echo '0 5 * * * bash $HOME/coordinador/suite_main.sh >> $HOME/coordinador/suite_programada.log 2>&1') | crontab -
     ```
  5. No dupliques la primera noche: ya hay un `sleep` esperando para las 02:00 del 23/12. Instalá el cron después de que corra, o cortá antes ese `sleep` por PID.
  6. Llevar el mismo cambio a `scripts/suite_noche.sh`, que es la copia del repo.
- **Riesgo:** bajo.
- **Volver atrás:** `crontab -r` (hoy está vacía) y el `.bak`.
- **Listo cuando:** dos noches seguidas dejan `ultima.txt` con su fecha y sin «Segmentation fault» en el resumen.

### ORG-7 · Traer la auditoría de Boceto a la PC
- **Depende de:** nada. Hacela hoy: es una copia.
- **Cambiar:** desde `D:\PROGRAMA`, en Git Bash:
  ```
  mkdir -p evidencias/boceto_reparacion/servidor_2026-12-22
  scp -r omnicad-oracle:auditoria_boceto/{*.md,*.patch,*.sh,*.py,capturas} evidencias/boceto_reparacion/servidor_2026-12-22/
  ```
  `evidencias/` no va a git. Agregar en el encabezado de `docs/auditorias/reparacion_boceto_2026-12.md` dónde está la copia.
- **Riesgo:** ninguno.
- **Volver atrás:** borrar la copia.
- **Listo cuando:** `REPORTE_BOCETO.md` está en la PC con el mismo `sha256sum` que en el servidor.

### ORG-8 · Rehacer `ahora.md` y aplicar el reparto
- **Depende de:** nada. La actualiza el chat maestro, que es su dueño; poné al día los estados al aplicarla.
- **Cambiar:** reemplazar todo `docs/seguimiento/ahora.md` por:
  ```
  # Ahora y Sigue

  La única cola de trabajo. Lo que no está acá no se toma. Ordena este archivo, no la columna «Dificultad» de las listas.
  Acá va solo lo que falta: lo integrado se borra y queda en el Registro de `PROJECT_LOG.md`.

  ## Ahora

  | Sesión | Ítem | Qué |
  |---|---|---|
  | Chat maestro | TANDA-11 | Integrar REP-7, C1 y P1 |
  | Sólido | B-1754 | Vaciado sigue sin terminar a los 420 s |
  | Velocidad | B-1057, B-1880 | Caída de la app en Linux; trabajadores huérfanos |
  | Boceto Cálculo | BOCETO-REP-C4 | B-1674 y H56 de la auditoría |
  | Boceto Pantalla | BOCETO-REP-P4 | Últimos medios de la auditoría |
  | Reparar Boceto (API) | BOCETO-REP-I3 | Lo cierra y termina; su lugar lo toma «Archivos y Superficie» |

  ## Esperan integrar

  Tanda 12: BOCETO-REP-P2, I1 y C2; VEL-1 a 3; SOLIDO-10 a 12. Tanda 13: BOCETO-REP-C3, P3 e I2.

  ## Sigue (en orden, por sesión)

  | Sesión | Ítems |
  |---|---|
  | Sólido | B-1755 → B-647 → B-678 → B-1753 |
  | Velocidad | P-244 → B-1045 → B-972 → P-233 → P-232 |
  | Boceto Cálculo | B-1667 → B-1668 → B-1680 → B-1690 → B-1381 → B-1530 → bajos de Cálculo y API |
  | Boceto Pantalla | B-1745 → B-411 → B-1662 → B-1663 → B-1664 → bajos de Pantalla |
  | Archivos y Superficie | B-947 → B-946 → B-1204 → B-1810 → B-1451 |

  ## Esperan algo

  | Qué espera | Ítems |
  |---|---|
  | Windows con mouse real (OK de Gerardo) | «Falta ver en Windows» de Boceto; Mover y copiar; B-48; B-1416; B-1072; B-738 |
  | Medir en Fusion | B-1620, B-1623, B-1625 |
  | Hardware de Gerardo | P-268 (VM limpia) |
  | Diseño nuevo | B-1224 y B-1223 (`item/SDK-1223` no pasó la revisión de seguridad); B-594 |

  ## Después de la prioridad 1

  B-1331, B-1333, P-571 · P-76 (interfaz del boceto en caras curvas) · B8, B7 y P-436 (Smart Gizmo) · UX-6 (Sección y análisis sin plano en gris) · P-496, P-497 y P-534 (Modo simple) · P-399 · última: Solevación (B-478, H-121, B-1077, H-122).
  ```
  Cuando «Reparar Boceto» cierre I3, el chat maestro abre «OmniCAD · Archivos y Superficie (Oracle)» en ese lugar (tope de 5). El resto de las filas «Bocetos» de `bugs.md` sigue en los dos carriles de Boceto.
- **Riesgo:** bajo. El texto viejo queda en git.
- **Volver atrás:** `git checkout <commit anterior> -- docs/seguimiento/ahora.md`.
- **Listo cuando:** ningún ID de «Ahora» y «Sigue» falta en las listas (salvo los BOCETO-REP y las tandas), cada sesión activa tiene una sola fila en «Ahora» y `test_seguimiento.py` queda verde.

### ORG-9 · Preparar el lote de Windows con mouse real
- **Depende de:** la tanda 13 en `main`.
- **Cambiar:** armar `docs/auditorias/prueba_windows_mouse.md` con una tabla: hallazgo, 3 pasos como mucho, qué tiene que verse. Incluir los «Falta ver en Windows» del registro de Boceto, Mover y copiar, B-48, B-1416, B-1072 y B-738. Agrupar por herramienta. Sumarla a `docs/README.md`.
- **Riesgo:** ninguno: es solo el guion. Correrlo pide el OK de Gerardo (ORG-S5).
- **Volver atrás:** borrar el archivo.
- **Listo cuando:** cada hallazgo «Falta ver en Windows» tiene su fila en el guion.

### ORG-10 · Podar `PROJECT_LOG.md`
- **Depende de:** ORG-11, para que no vuelva a crecer. Hacela justo después de una tanda, sin ramas a medio unir, y después de que su dueño commitee los cambios sueltos de la PC.
- **Cambiar:** crear `scripts/podar_registro.py` y correrlo desde la raíz, primero sin `--escribir`. `AAAA-MM-DD` es anteayer.
  ```python
  """Deja un solo Registro y una sola sección de Lecciones en PROJECT_LOG.md, sin entradas repetidas.
  Lo anterior a DESDE va a docs/historial/registro_AAAA-MM.md (se agrega al final, sin repetir lo que ya está ahí).
  Uso, desde la raíz del repo: python scripts/podar_registro.py AAAA-MM-DD [--escribir]"""
  import collections
  import pathlib
  import re
  import sys

  sys.stdout.reconfigure(encoding="utf-8")
  desde, escribir = sys.argv[1], "--escribir" in sys.argv
  log = pathlib.Path("PROJECT_LOG.md")
  seccion, bloques, otros = "", {"Registro": [], "Lecciones aprendidas": []}, []
  actual = None
  for linea in log.read_text(encoding="utf-8").splitlines():
      if linea.startswith("## "):
          seccion, actual = linea[3:].strip(), None
          if seccion not in bloques:
              otros.append(linea)
      elif linea.startswith("- ") and seccion in bloques:
          actual = [linea]
          bloques[seccion].append(actual)
      elif actual is not None and linea.strip():
          actual.append(linea)
      elif linea.strip():
          otros.append(linea)
  unicos = {s: list(dict.fromkeys("\n".join(b) for b in bs)) for s, bs in bloques.items()}
  quedan, viejos = [], collections.defaultdict(list)
  for b in unicos["Registro"]:
      m = re.match(r"- \*\*(\d{4}-\d{2})-(\d{2})", b)
      if m and f"{m[1]}-{m[2]}" < desde:
          viejos[m[1]].append(b)
      else:
          quedan.append(b)
  nuevo = "## Registro\n" + "\n".join(quedan) + "\n\n## Lecciones aprendidas\n" + "\n".join(unicos["Lecciones aprendidas"]) + "\n"
  print({s: (len(bloques[s]), len(unicos[s])) for s in bloques}, "quedan", len(quedan), "a historial", {k: len(v) for k, v in viejos.items()})
  print("bytes", log.stat().st_size, "->", len(nuevo.encode()), "| líneas fuera de sección:", len(otros), otros[:5])
  if escribir:
      if otros:
          sys.exit("hay líneas fuera de las dos secciones: miralas antes de escribir")
      for mes, bs in viejos.items():
          h = pathlib.Path(f"docs/historial/registro_{mes}.md")
          previo = h.read_text(encoding="utf-8") if h.exists() else f"# Registro de {mes}\n\n"
          faltan = [b for b in bs if b not in previo]
          h.write_text(previo.rstrip("\n") + "\n" + "\n".join(faltan) + "\n", encoding="utf-8", newline="\n")
      log.write_text(nuevo, encoding="utf-8", newline="\n")
  ```
  Probado el 22/12 sobre una copia, con fecha 2026-12-21: de 1.606.420 a 108.134 bytes, 107 entradas y 266 lecciones, **0 líneas perdidas** de 1.744 distintas. Al terminar, borrar las filas B-1243 y B-1270.
- **Riesgo:** medio: una rama abierta que toque el archivo va a dar conflicto. Se resuelve dejando el podado y agregando solo su entrada.
- **Volver atrás:** `git revert` del commit.
- **Listo cuando:** `grep -c '^## Registro' PROJECT_LOG.md` da 1, `grep '^- \*\*20' PROJECT_LOG.md | sort | uniq -d` no imprime nada y `test_seguimiento.py` queda verde.

### ORG-11 · Las ramas de ítem no tocan los tres archivos compartidos
- **Depende de:** ORG-3.
- **Cambiar:** en `docs/brief.md`, al final del punto 7, agregar:
  ```
  8. **Archivos compartidos**: la rama del ítem no toca `PROJECT_LOG.md`, `CHANGELOG.md` ni `docs/seguimiento/`. Lo que iría ahí
     va en el cuerpo del último commit, con estos rótulos: `Registro:`, `Novedades:`, `Filas a borrar:`, `Filas nuevas:` (sin
     número: lo pone quien integra). Quien integra lo carga una sola vez por tanda.
  ```
  En `AGENTS.md`, donde «Registrar el trabajo» dice «en el mismo commit», aclarar «en el commit de la tanda».
- **Riesgo:** bajo: si falta un rótulo, quien integra lo pide.
- **Volver atrás:** revertir el commit.
- **Listo cuando:** en una tanda completa, `git diff --name-only main...item/<ID>` no lista ninguno de los tres en ninguna rama.

### ORG-12 · Gravedad en las listas, duplicados y encabezados
- **Depende de:** ORG-8.
- **Cambiar:**
  1. En `bugs.md`, terminar el «Qué» de cada fila con una marca: `[G1]` cierra la app, se cuelga o pierde trabajo; `[G2]` resultado mal; `[G3]` lento o trabado; `[G4]` lo demás. Va al final del texto, no como columna nueva ni al principio: los scripts leen las columnas por posición y el área por el comienzo.
  2. Empezar por: G1 = B-1057, B-1754, B-947, B-48, B-647. G2 = B-1204, B-678, B-1667, B-1668, B-1674, B-946, B-594, B-872, B-1753, B-1810. G3 = B-972, B-1045, B-337, B-335, B-608, B-1374, B-1745.
  3. Explicar la marca en `docs/seguimiento/README.md` › «Columnas».
  4. Unir B-928 en B-1374, CF-6 en P-196, B-957 en B-1860 y B-1333 en B-1419, sin perder lo que diga cada «Queda». Comprobar B-1018 y borrarla si ya no pasa.
  5. Corregir los totales de los encabezados con el contador de `scripts/seguimiento_json.py`.
  6. En lo nuevo, escribir los hallazgos de Boceto como `AB-H56`, no `H56`.
- **Riesgo:** bajo.
- **Volver atrás:** revertir el commit.
- **Listo cuando:** toda fila de `bugs.md` tiene su marca, los encabezados coinciden con el contador y `test_seguimiento.py` queda verde.

### ORG-13 · Achicar `coordinacion.md`
- **Depende de:** ORG-3 y ORG-5.
- **Cambiar:**
  - Mover a `docs/historial/vps_google_2026.md` las secciones «Pruebas pesadas en GitHub Actions», «VPS: banco de pruebas pesadas» y «Tareas en la VPS» (líneas 18 a 55) y la nota de historia de la línea 14. Antes, pasar a «Servidor de Oracle» lo que sigue valiendo: un worktree por ítem, Rust instalado y dónde está OpenCode en la PC.
  - Línea 8: dejar el comando de `suite_rapida.sh`.
  - Línea 244: borrar «OpenCode Go (sin suscripción) y», que contradice la tabla de esa sección.
  - Línea 330: cambiar «hoy corre TODO (sesiones, OpenCode y pytest)» por «corre lo propio de Windows».
- **Riesgo:** bajo: `test_reglas_coherentes.py` busca textos de este archivo; correlo.
- **Volver atrás:** revertir el commit.
- **Listo cuando:** `grep -c omnicad-vps docs/coordinacion.md` da 0 y los tests de coherencia y de documentación quedan verdes.

### ORG-14 · Huérfanos: cortar y evitar
- **Depende de:** nada. Ya la trabaja Velocidad en `item/B-1880`: **no la dupliques**, comprobá su cierre.
- **Cambiar:** pasarle estos datos: vienen de `test_b160_step_roto.py` (`leer_step` y `leer_step_estructura`) y de `test_caza_regresion.py` (`b1399_desfase_lazo_chico`). Arreglo sugerido: que el proceso hijo muera con el padre desde el sistema (`prctl(PR_SET_PDEATHSIG, SIGKILL)` en Linux), porque un hilo de Python no corre mientras el kernel retiene el GIL.
  Para cortar los que queden: `ps -eo pid,ppid,etime,args | awk '$2==1 && /aislado trabajador/'` y `kill <PID>`, uno por uno.
- **Riesgo:** bajo si se corta por PID y con PPID 1.
- **Volver atrás:** no hace falta: son procesos sin dueño.
- **Listo cuando:** ese `ps` no imprime nada después de una suite completa, y hay un test que mata al padre y comprueba que el hijo murió.

### ORG-15 · Reglas `deny` para lo que no se puede deshacer
- **Depende de:** ORG-1, para que las sesiones del servidor las lean.
- **Cambiar:** en `.claude/settings.json`, al nivel de `hooks` (con la skill `update-config`):
  ```json
  "permissions": {
    "deny": [
      "Bash(git push --force*)", "Bash(git push -f *)",
      "Bash(pkill *)", "Bash(killall *)",
      "Bash(git add -f *)", "Bash(git reset --hard*)", "Bash(git clean *)",
      "Read(/privado/**)", "Edit(/.claude/hooks/**)", "Edit(/.claude/settings*.json)"
    ]
  }
  ```
- **Ojo:** una regla de `Bash` mira solo el texto del comando: no frena `sh -c '…'`. Es una red, no una garantía. `Read(/privado/**)` también frena a una sesión que Gerardo mande a leer ahí: si no lo quiere, sacala.
- **Riesgo:** bajo.
- **Volver atrás:** borrar el bloque.
- **Listo cuando:** en una sesión nueva del servidor, `pkill -f no_existe` sale rechazado y `git push oracle main` anda desde la PC. Los docs dicen que `deny` vale en todos los modos, también en `bypassPermissions` ([permission-modes](https://code.claude.com/docs/en/permission-modes)). La forma exacta de los comodines no se pudo confirmar ahí: probá cada regla con un comando inofensivo. Aplicá antes ORG-5, porque después los hooks quedan protegidos.

### ORG-16 · Secciones fijas, con control automático
- **Depende de:** ORG-5, ORG-8 y ORG-12. **Idea de Gerardo (22/12); falta su confirmación final.**
- **Cambiar:**
  1. Crear `docs/seguimiento/secciones.md`, única tabla de quién hace qué (las demás reglas la enlazan):
     ```
     | Sección | Sesión | Toma | Sesiones a la vez |
     |---|---|---|---|
     | Boceto | BOCETO BUGS VPS y sus carriles | Boceto 2D y 3D, texto, cotas, solver | 2 |
     | Sólido | OmniCAD · Sólido | Crear y Modificar de Sólido | 1 |
     | Velocidad | OmniCAD · Velocidad y pruebas | Lentitud, caídas, tests | 1 |
     | Archivos | OmniCAD · Ventana y archivos | Abrir, exportar, cinta, navegador, visor | 1 |
     | Superficie | OmniCAD · Superficie | Crear y Modificar de Superficie | espera lugar |
     | Construir | OmniCAD · Construir y ensamblar | Construir, Inspeccionar, Ensamblar | espera lugar |
     | SDK | OmniCAD · Sistema de plugins | El sistema de plugins de la app | espera lugar |
     ```
     Tope: 5 sesiones de ejecución a la vez. Cuando una sección se queda sin ítems graves, su lugar pasa a la siguiente que espera.
     La sesión «Archivos y Superficie» de ORG-8 es la primera ocupante de «Archivos»; al abrir Superficie, le pasa B-1204, B-1810 y B-1451.
  2. La marca de ORG-12 lleva también la sección: `[G1 · Sólido]`.
  3. En «Ahora» de `ahora.md`, cada fila nombra la sesión tal como figura en la tabla.
  4. Agregar a `clon/tests/test_seguimiento.py` un test que falle si una fila de `bugs.md` no tiene marca válida, si una sesión de «Ahora» no está en `secciones.md`, o si su ítem es de otra sección. Excepción escrita: `(prestado)` en la fila. Corre solo cada noche con la suite.
- **Reglas de uso:** la sección es donde el usuario ve la falla, no el archivo que se toca. Lo hallado de otra sección se anota y no se arregla. Si dos secciones necesitan el mismo archivo, el chat maestro dice cuál va primero. Las sesiones no cambian de nombre ni de tema: se vacían entre ítems.
- **Riesgo:** bajo.
- **Volver atrás:** revertir el commit.
- **Listo cuando:** el test queda verde, y rojo si a una fila se le pone una sección ajena a propósito.

### ORG-17 · Vigilar recursos y cupo sin gastar tokens
- **Depende de:** nada.
- **Cambiar:** crear `scripts/estado.py`. Probado el 22/12 en la PC contra el servidor: avisó disco C y D, carga 17,6, 1 huérfano y el repo fuera de `main`.
  ```python
  """Estado de la PC y del servidor, sin modelo: imprime solo lo que pasa un tope y sale con 1; si todo está bien, 1 línea.
  Uso, desde la raíz del repo en la PC: clon/.venv/Scripts/python.exe scripts/estado.py [--todo]
  El cupo semanal no se puede leer desde un script: lo mira el chat maestro con get_usage al cerrar cada tanda."""
  import ctypes
  import shutil
  import subprocess
  import sys

  sys.stdout.reconfigure(encoding="utf-8")
  REMOTO = r"""cd ~/OmniCAD
  echo carga $(cut -d' ' -f2 /proc/loadavg)
  echo ram $(awk '/MemAvailable/{printf "%d", $2/1048576}' /proc/meminfo)
  echo disco $(df --output=pcent / | tail -1 | tr -dc 0-9)
  echo huerfanos $(ps -eo ppid,args | awk '$1==1 && /aislado trabajador/' | wc -l)
  echo esperando $(git for-each-ref --no-merged main --format='%(refname:short)' --sort=-committerdate refs/heads/item | wc -l)
  echo rama $(git branch --show-current)
  echo nocturna $(( ($(date +%s) - $(stat -c %Y ~/coordinador/suite_noche/ultima.txt)) / 3600 ))"""


  class Memoria(ctypes.Structure):
      _fields_ = [("largo", ctypes.c_ulong), ("uso", ctypes.c_ulong)] + [
          (n, ctypes.c_ulonglong) for n in ("total", "libre", "tp", "lp", "tv", "lv", "le")]


  m = Memoria()
  m.largo = ctypes.sizeof(m)
  ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
  filas = [("PC · memoria libre (GB)", m.libre / 2**30, m.libre < 2 * 2**30, "archivar sesiones quietas")]
  for d in "CD":
      libre = shutil.disk_usage(f"{d}:/").free / 2**30
      filas.append((f"PC · disco {d}: libre (GB)", libre, libre < 15, "limpiar worktrees fusionados (pide OK)"))
  r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "omnicad-oracle", REMOTO], capture_output=True, text=True)
  v = dict(linea.split(maxsplit=1) for linea in r.stdout.splitlines() if " " in linea)
  if len(v) < 7:
      filas.append(("Servidor", "sin respuesta completa", True, r.stderr.strip()[:120]))
  else:
      filas += [("Servidor · carga (5 min)", float(v["carga"]), float(v["carga"]) > 12, "no lanzar más tests"),
                ("Servidor · memoria libre (GB)", int(v["ram"]), int(v["ram"]) < 10, "mirar qué proceso creció"),
                ("Servidor · disco usado (%)", int(v["disco"]), int(v["disco"]) > 80, "limpiar /tmp y worktrees (pide OK)"),
                ("Servidor · procesos huérfanos", int(v["huerfanos"]), int(v["huerfanos"]) > 0, "cortar por PID"),
                ("Servidor · ramas sin integrar", int(v["esperando"]), int(v["esperando"]) >= 15, "integrar antes de repartir"),
                ("Servidor · rama del repo", v["rama"], v["rama"] != "main", "ponerlo en main (ORG-1)"),
                ("Servidor · horas desde la nocturna", int(v["nocturna"]), int(v["nocturna"]) > 30, "ver el cron")]
  mal = [f for f in filas if f[2]]
  for nombre, valor, pasa, que in filas if "--todo" in sys.argv else mal:
      texto = f"{valor:.1f}" if isinstance(valor, float) else valor
      print(f"{'⚠' if pasa else ' '} {nombre}: {texto}" + (f" → {que}" if pasa else ""))
  if not mal:
      print("Todo dentro de los topes.")
  sys.exit(1 if mal else 0)
  ```
  - El chat maestro lo corre al empezar el día y al cerrar cada tanda. Sin avisos, no escribe nada.
  - El cupo no se lee desde un script: lo mira con `get_usage` en ese mismo momento. 80 %: 3 sesiones. 90 %: para y sigue el jueves.
  - Modelo y esfuerzo, uno por ítem, dichos en el brief:

    | Trabajo | Modelo | Esfuerzo |
    |---|---|---|
    | Coordinar y decidir | Opus 5.6 (las dos coordinaciones) | medio; alto solo al revisar un diff difícil |
    | Solver, geometría, velocidad, caídas | Sonnet 5.6 | alto |
    | Tarjetas, textos, hallazgos bajos, tests | Sonnet 5.6 | medio |
    | Unir ramas, cargar filas, limpiar | Haiku 5.5; Sonnet si hay conflicto | sin esfuerzo |
- **Riesgo:** ninguno: solo lee.
- **Volver atrás:** borrar el script.
- **Listo cuando:** corre en menos de 20 s y cada aviso tiene su acción al lado.

### ORG-18 · Plugins aparte
- **Depende de:** el OK de Gerardo a los nombres.
- **Cambiar:** crear en la barra lateral la sección «PLUGINS» y mover ahí las sesiones de plugins con el nombre `PLUGIN · <nombre>` (Anotación, Cortar y unir, Trazador, Patrones, FEM, Organizador). Reglas, en `docs/plugins/README.md`:
  - Una sesión por plugin. Toca solo la carpeta de ese plugin.
  - Si necesita un cambio en la app, se lo pide al chat maestro, que lo da a «Sistema de plugins».
  - No cuentan en el tope de 5 mientras no corran tests en el servidor.
- **Riesgo:** ninguno. **Volver atrás:** mover de nuevo.
- **Listo cuando:** ninguna sesión de plugin queda en la lista general.

### ORG-19 · Instrucciones cortas: lo largo, a skills
- **Depende de:** ORG-S2 y ORG-13.
- **Hoy:** `CLAUDE.md` 252 líneas con 36 fechas, `AGENTS.md` 200. Se cargan enteros en cada sesión.
- **Cambiar** (con la skill `writing-for-agents`):

  | Qué | Adónde |
  |---|---|
  | Recetas A, B y C de `AGENTS.md` | Skill `omnicad-receta` |
  | Pasos de la tanda (ORG-3) y del cierre | Skill `omnicad-integrar` |
  | Los 10 puntos de prueba como usuario | Ya están en la skill `omnicad-test`: dejar solo el enlace |
  | Mapa de carpetas de `AGENTS.md` | `docs/README.md`; en `AGENTS.md`, solo la regla «`nucleo/` no importa Qt» |
  | Historia y citas con fecha | `docs/historial/` |
  | «REGLA ESTRICTA», «OBLIGATORIO», mayúsculas | La misma regla en tono normal, con su porqué |

  OpenCode no carga skills de Claude: en `AGENTS.md` tiene que quedar la línea que dice qué archivo leer.
- **Riesgo:** medio: `test_reglas_coherentes.py` busca frases exactas; correlo después de cada cambio.
- **Volver atrás:** revertir el commit.
- **Listo cuando:** los dos archivos suman menos de 200 líneas, ninguna regla quedó sin lugar y los tests quedan verdes.

### ORG-20 · Verificación que no dependa de la memoria de nadie
- **Depende de:** ORG-2.
- **Hoy:** no hay `scripts/check.sh`, ni skill `verify`, ni tests que el agente no pueda tocar. La revisión por alguien distinto del autor sí existe: la hace quien coordina.
- **Cambiar:**
  1. `scripts/check.sh`: ruff y `tests_afectados.py --correr`, sale con error si algo falla. Es lo único que un brief tiene que nombrar.
  2. Skill `.claude/skills/verify/`: abrir la app sin pantalla con una pieza de prueba, recorrer lo que cambió, probar algo que debe fallar y mostrar la salida.
  3. Carpeta `clon/tests/aceptacion/` con 5 a 10 piezas reales de Gerardo y su volumen esperado, y `"Edit(/clon/tests/aceptacion/**)"` en `deny`. Las piezas y los valores los elige él.
  4. Rutas con segunda revisión obligatoria antes de integrar: `clon/omnicad/sdk_*.py`, `io_archivos/`, `timeline/documento.py` y `.claude/`.
- **No conviene:** el hook `Stop` que corre todos los tests al final de cada turno. Con la CPU al 82–96 % sumaría carga; alcanza con `check.sh` al cerrar el ítem. Tampoco `CODEOWNERS`: solo sirve con pull requests, y acá no se usan.
- **Riesgo:** bajo. **Volver atrás:** borrar los archivos nuevos.
- **Listo cuando:** romper a propósito un volumen hace fallar `check.sh`, y una sesión no puede editar `aceptacion/`.

## 8 bis. Buenas prácticas de Claude Code contra este plan

| Parte | Qué hay | Qué falta | Tarea |
|---|---|---|---|
| Instrucciones | Reglas completas, pero largas, con fechas vencidas y contradicciones | Acortar, pasar procedimientos a skills | ORG-S2, ORG-13, ORG-19 |
| Permisos | Solo hooks de aviso; sesiones sin pedido de permiso | `deny` para lo irreversible | ORG-15 |
| Verificación | Tests, tandas y revisión de otro | Un solo `check.sh`, skill `verify`, tests protegidos | ORG-2, ORG-20 |
| Orquestación | Un maestro que reparte e integra | Secciones fijas con control; medir sin modelo | ORG-3, ORG-5, ORG-16, ORG-17 |

El aislamiento (`sandbox`) no existe en Windows nativo; en el servidor (Linux) sí se podría usar. No se propone ahora: primero ORG-15, y después medir si traba a `omnicad` o a los tests de aislamiento de plugins.

---

## 9. Necesita el «sí» de Gerardo

| ID | Qué | Por qué pide su OK | Comando o texto | Riesgo y vuelta atrás | Listo cuando |
|---|---|---|---|---|---|
| ORG-S1 | Subir los 197 commits a GitHub | Push, repo público | ruff y gitleaks en verde y la revisión de seguridad de la pila SDK (`ahora.md:28` la pide antes del push); después, `git push origin main` | No se deshace: queda público. Revisar antes | `git rev-list --count origin/main..main` da 0 |
| ORG-S2 | Actualizar las reglas suyas de `CLAUDE.md` | Las puso él | Textos abajo | Bajo; revertir el commit | Ninguna regla con fecha vencida y `test_reglas_coherentes.py` verde |
| ORG-S3 (**primero: la PC tiene 6 GB libres en C: y 7 en D:**) | Borrar worktrees y ramas ya fusionados y las carpetas viejas de `/tmp` | Borrado | Servidor: `bash scripts/limpiar_worktrees.sh`; después, `git branch -d` de las `item/*` fusionadas; `find /tmp -maxdepth 1 -name 'omnicad*' ! -name 'omnicad_turno*' -mmin +1440 -exec rm -rf {} +` sin tests corriendo. En la PC, `worktree_item.sh borrar <ID>` uno por uno | Bajo: `-d` y `worktree remove` se niegan con trabajo sin guardar. No tocar los 4 worktrees con cambios | Menos de 25 worktrees en el servidor |
| ORG-S4 | Archivar las sesiones quietas de la sección 3 | Son de él | `archive_session`; se recuperan con `unarchive_session` | Bajo | Quedan sin archivar solo las que trabajan |
| ORG-S5 | Correr el lote de Windows con mouse real | Usa su PC | El guion de ORG-9 | Bajo | Cada hallazgo pasa a Reparado o tiene fila nueva |
| ORG-S6 | Qué hacer cuando venza Oracle (cerca del 16/01) | Plata y lugar de trabajo | Decidir antes del 05/01: seguir en otra máquina o volver a la PC con WSL. No pasar la cuenta a pago | Sin decisión, se pierde lo que esté solo ahí | Decisión anotada en `CLAUDE.md` |

**Textos para ORG-S2:**
1. **Protocolo de ahorro** (`CLAUDE.md:184-213`): sacar el párrafo «Del 3 al 5/12…» y el punto 2 con fechas. Texto nuevo del punto 2: «**Ritmo del cupo (plan Max).** El coordinador mira el semanal al cerrar cada tanda. Hasta 80 %: 5 sesiones de ejecución. De 80 a 90 %: 3, solo prioridad 1. Al 90 %: se para y se sigue tras el reinicio del jueves 05:00.» El 90 % sale de su pedido del 13/12.
2. **Nunca Opus** (`:212`): «Ejecución siempre en Sonnet. Opus solo en las dos sesiones que coordinan (Gerardo, 22/12).»
3. **Tabla E1–E11:** cambiarla por los 6 carriles de la sección 7. El contexto y los hooks se siguen midiendo por el título de la sesión.
4. **Commit** (`:118`): «Las sesiones de ejecución commitean solo en su rama `item/<ID>`; a `main` pasa el integrador.» Igual en `docs/brief.md:13`.
5. **OpenCode siempre exprimido** (reglas 11 y 18): hoy no corre. O se vuelve a armar la cola o la regla pasa a «cuando haya cola». Recomendado: lo segundo, porque el cupo de Claude sobra y lo que falta es integración.
6. **Meta 30/11** (regla 13): poner la fecha nueva que él diga.
7. **Push:** elegir una: «solo con mi pedido» (`CLAUDE.md`) o «si hace falta, sin preguntar» (memoria del 8/12).
8. **Agenda:** AG-12 la cubre ORG-S3; AG-13, AG-14, AG-15 y AG-16 necesitan fecha nueva o borrarse. AG-14 ya tiene el borrador en `docs/seguimiento/preparado/reglas_cortas.md`.

## 10. Lo que no se pudo medir

- Cuánto espera un ítem en la cola antes de empezar: no queda registrado.
- Cuánto rinden de verdad 8 procesos contra 6: pide una prueba de carga (ORG-4).
- La forma exacta de los comodines de `deny` y el largo recomendado de `CLAUDE.md`: las páginas de los docs no abrieron.
- `scripts/suite_rapida.sh` con pytest real: se probó solo con comandos simulados.
- Quién cortó los dos huérfanos entre las 16:42 y las 16:52.
