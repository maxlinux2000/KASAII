#!/bin/bash
# macOS: doble clic para abrir KASAII (la primera vez: clic derecho → Abrir).
cd "$(dirname "$0")" || exit 1
exec ./kasaii.sh "$@"
