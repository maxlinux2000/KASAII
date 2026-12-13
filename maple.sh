#!/usr/bin/env bash
# Compatibilidad: el lanzador se llama ahora kasaii.sh
exec "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/kasaii.sh" "$@"
