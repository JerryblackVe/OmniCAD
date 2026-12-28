#!/usr/bin/env bash
# Tests de a UN archivo por proceso, en los mismos lugares de turno.py que usan las sesiones: una caída
# («Segmentation fault») cuesta un archivo y no la corrida. Lo que falla se repite solo al final.
# <carpeta>/avance.txt dice «archivo X de N» con la hora: 20 minutos sin cambiar es que se trabó.
# Uso, desde el clon/ del worktree: bash ../scripts/suite_rapida.sh <carpeta> [tests/test_a.py ...]   (sin lista: todos)
set -u
D=$1; shift; mkdir -p "$D/solo"; rm -f "$D"/*.txt "$D"/*.xml "$D"/solo/* "$D"/LISTO "$D"/hechos
PY=${OMNICAD_PY:-$HOME/OmniCAD/clon/.venv/bin/python}
export OMNICAD_TURNOS=${OMNICAD_TURNOS:-4}   # turno.py sin la variable deja pasar de a 1 (p. ej. desde cron)
export PY OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 OMNICAD_VALIDACION=comparar
if [ $# -gt 0 ]; then printf '%s\n' "$@"; else ls tests/test_*.py; fi > "$D/lista"
uno() {  # carpeta archivo
  s=$1/$(basename "$2" .py).txt
  "$PY" ../scripts/turno.py --plazo 900 -- xvfb-run -a "$PY" -m pytest "$2" -q -p no:cacheprovider --junitxml="${s%.txt}.xml" > "$s" 2>&1
  echo "rc=$?" >> "$s"
  echo "$2" >> "$1/hechos"
  echo "$(date +%H:%M) · archivo $(wc -l < "$1/hechos") de $(wc -l < "$1/lista")" | tee "$1/avance.txt"
}
export -f uno
con_fallas() { while read -r a; do grep -qE '^rc=(0|5)$' "$1/$(basename "$a" .py).txt" || echo "$a"; done < "$2"; }
xargs -a "$D/lista" -P "$OMNICAD_TURNOS" -I{} bash -c 'uno "$1" "$2"' _ "$D" {}
con_fallas "$D" "$D/lista" > "$D/fallaron"
cp "$D/fallaron" "$D/solo/lista"
while read -r a; do uno "$D/solo" "$a" < /dev/null; done < "$D/fallaron"
con_fallas "$D/solo" "$D/fallaron" > "$D/rojos"
echo "archivos $(wc -l < "$D/lista") · fallaron en paralelo $(wc -l < "$D/fallaron") · rojos también solos $(wc -l < "$D/rojos")" | tee "$D/LISTO"
[ ! -s "$D/rojos" ]
