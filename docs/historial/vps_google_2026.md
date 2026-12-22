# VPS de Google (fuera de uso desde el 2026-12-11)

Copia de lo que decía `docs/coordinacion.md`. No se usa: se trabaja en el servidor de Oracle.

## VPS: banco de pruebas pesadas (Gerardo, 2026-11-27: «TRABAJAMOS CON EL VPS»)
> **⚠ Fuera de uso desde 2026-12-11 (sin saldo).** No correr nada de esta sección: ver CLAUDE.md › «Dónde se trabaja».
- `omnicad-vps` corre suite completa, archivos relacionados, mutaciones y tests con ventana (`xvfb-run -a`), varios a la vez. Solo en `~/OmniCAD` y sus copias de tarea.
- Se pone al día con `git bundle` → `scp` → `git fetch`. Sin push a GitHub.
- Comparte CPU con SolidCraft: mirar `uptime` antes de lanzar y usar `nice`. Nunca tocar `~/SolidCraft`.
- No usar la VPS para mediciones en ms ni para lo propio de Windows (REN-04, REN-05): eso se mide en la PC.
- Ojo: en la VPS `~/chat_maestro.txt` y `~/coordinador/opencode_cola/` son de SolidCraft o viejos: no pisarlos.
  Diferencias de fuentes en Linux: B-326.
- Cambio de máquina que suba el costo: pide a Gerardo (tope USD 290/mes).
- Un worktree por ítem: `bash scripts/worktree_item.sh crear <ID>` (rama `item/<ID>`, carpeta `<repo>/.worktrees/<ID>`, dentro del
  repo). Rust ya está instalado (`omnicad._rs`).
- La regla de memoria de la PC (13 GB, `main.log`) aplica siempre (abajo, «Memoria de la PC»).
- OpenCode 1.19.5 instalado en la PC (`~/.opencode/bin/opencode`, pedido de Gerardo 2026-11-11): cuentas y modelos en
  `~/.config/opencode/opencode.json` y `auth.json`; MCP: remotos + `omnicad`.
- Ver videos: skill `watch`, modo local (plugin `watch:watch` de la PC).
- Tests con `scripts/turno.py` (cuántos a la vez: `CLAUDE.md` › «Dónde se trabaja»). Ese tope vale
  para las sesiones: la suite nocturna corre en 4 partes por su cuenta y la verificación de la cola (`scripts/verif_tarea.sh`)
  corre sin turno. El cupo lo maneja Gerardo. La tabla de sesiones vive solo en `CLAUDE.md`.
- El `push` a GitHub sigue siendo solo con su pedido (remoto `origin`; acceso con `gh` de la cuenta JerryblackVe desde el 2026-11-11, token en `~/.config/gh/hosts.yml`, nunca en el repo).

### Tareas en la VPS
Toda tarea de OpenCode en la VPS pasa por `scripts/vps.py`, que corre en la PC y trabaja en la VPS. Nunca se
trabaja en `~/OmniCAD` a secas: ahí se mezclan tareas y queda una copia vieja. **Gerardo no escribe nada:** la sesión
de Claude que tiene el pedido corre el comando (en segundo plano) y le avisa el resultado.
- `clon/.venv/Scripts/python.exe scripts/vps.py ejecutar <ID> <pedido.md>`: todo solo. Copia limpia de `main` de la PC
  (con commit), OpenCode sin pantalla en la VPS con ese pedido (modelo `openai/gpt-6.2-sol`; `--modelo`, `--variante`),
  espera, y si terminó bien trae a `evidencias/vps/<ID>_<fecha>/` el parche (con los archivos nuevos) y los informes;
  si falló, la tarea queda abierta y lo dice. `--sin-esperar` lo deja corriendo (sigue aunque se apague la PC) y
  `esperar <ID>` retoma. Quien integra aplica el parche en su worktree.
- `abrir <ID>` / `cerrar <ID>`: lo mismo a mano (OpenCode con pantalla en una terminal; ahí sí escribe una persona).
- La misma tarea sin cerrar se sigue en su carpeta; con otra abierta se niega (`--ademas` para dos a propósito).
  Se cierra con la tarea entera terminada: si se vuelve a abrir el mismo ID, la copia sale de `main`, sin lo que
  todavía no se integró.
- El ID de seguimiento se pide antes de abrir: dos tareas a la vez pueden elegir el mismo número nuevo.
- Las carpetas cerradas quedan en la VPS; borrarlas pide el OK de Gerardo.
