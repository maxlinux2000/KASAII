#!/usr/bin/env bash
# KASAII — lanzador para Linux y macOS.
#   ./kasaii.sh              arranca la WebUI y la abre en el navegador (ahí se gestiona todo)
#   ./kasaii.sh install      instalación por terminal   (./kasaii.sh --help para ver todo)
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

say() {  # mensaje visible tanto en terminal como con doble clic
  if [[ -t 1 ]]; then echo -e "$*" >&2
  elif [[ "$(uname)" == Darwin ]]; then osascript -e "display alert \"KASAII\" message \"$*\"" >/dev/null 2>&1 || true
  elif command -v zenity >/dev/null; then zenity --error --title="KASAII" --text="$*" 2>/dev/null || true
  elif command -v kdialog >/dev/null; then kdialog --error "$*" 2>/dev/null || true
  else echo -e "$*" >&2; fi
}

# 3.10+: lo exige la WebUI
py_ok()  { "$1" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1; }

CANDIDATES=()
if [[ "$(uname)" == Darwin ]]; then
  # Preferir python.org o Homebrew al python3 de Apple (3.9)
  CANDIDATES+=(/Library/Frameworks/Python.framework/Versions/Current/bin/python3
               /opt/homebrew/bin/python3 /usr/local/bin/python3)
fi
CANDIDATES+=(python3 python3.13 python3.12 python3.11 python3.10 /usr/bin/python3)

PY=""
for c in "${CANDIDATES[@]}"; do
  command -v "$c" >/dev/null 2>&1 || [[ -x "$c" ]] || continue
  # en macOS /usr/bin/python3 es un «stub» que abre el instalador de Xcode si no hay Command Line Tools
  if [[ "$(uname)" == Darwin && "$(command -v "$c" 2>/dev/null)" == /usr/bin/python3 ]] && ! xcode-select -p >/dev/null 2>&1; then continue; fi
  if py_ok "$c"; then PY="$c"; break; fi
done

if [[ -z "$PY" ]]; then
  if [[ "$(uname)" == Darwin ]]; then
    say "Hace falta Python 3.10 o superior.\nDescárgalo de https://www.python.org/downloads/macos/ (o: brew install python) y vuelve a abrir KASAII."
  else
    say "Hace falta Python 3.10 o superior.\nDebian/Ubuntu:  sudo apt install python3"
  fi
  exit 1
fi

export PYTHONPATH="$HERE${PYTHONPATH:+:$PYTHONPATH}"
exec "$PY" -m maple_ai "$@"
