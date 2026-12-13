#!/usr/bin/env bash
# Compatibilidad con el instalador antiguo (bash). Traduce sus opciones a ./kasaii.sh
#   ./install_maple_ai.sh [-y] [--no-services] [--no-downloads] [--dry-run] [--ia-dir RUTA]
#   ./install_maple_ai.sh --status | --uninstall [--purge]
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
GLOBAL=() ARGS=() MODE=install AUTO=--autostart
while [[ $# -gt 0 ]]; do
  case "$1" in
    --ia-dir|--install-dir) GLOBAL+=(--ia-dir "${2:?Falta la carpeta}"); shift 2 ;;
    -y|--yes)       GLOBAL+=(-y); shift ;;
    --no-services)  AUTO=--no-autostart; shift ;;
    --no-downloads) ARGS+=(--no-model); shift ;;
    -n|--dry-run)   ARGS+=(--dry-run); shift ;;
    --status)       MODE=status; shift ;;
    --uninstall)    MODE=uninstall; shift ;;
    --purge)        ARGS+=(--purge); shift ;;
    -h|--help)      exec "$HERE/kasaii.sh" --help ;;
    *) echo "Opción desconocida: $1" >&2; exit 1 ;;
  esac
done
case "$MODE" in
  install)   exec "$HERE/kasaii.sh" ${GLOBAL[@]+"${GLOBAL[@]}"} install "$AUTO" ${ARGS[@]+"${ARGS[@]}"} ;;
  status)    exec "$HERE/kasaii.sh" ${GLOBAL[@]+"${GLOBAL[@]}"} status ;;
  uninstall) exec "$HERE/kasaii.sh" ${GLOBAL[@]+"${GLOBAL[@]}"} uninstall ${ARGS[@]+"${ARGS[@]}"} ;;
esac
