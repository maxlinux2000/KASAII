#!/usr/bin/env bash
# Construye KASAII-<versión>-x86_64.AppImage con su propio Python (python-build-standalone).
#
#   tools/build-appimage.sh [carpeta_de_salida]        (por defecto: dist/)
#
# Necesita: bash, curl, tar, python3 (solo para leer la versión y elegir la descarga). Funciona en
# Debian 12/13, Ubuntu 22.04+ y derivadas, en x86_64. No necesita root ni FUSE.
#
# Qué hace el AppImage al abrirse:
#   · la primera vez (o si es una versión más nueva) instala su Python y el programa en ~/IA/app/runtime
#     y deja un lanzador estable en ~/IA/app/kasaii-launcher; después arranca KASAII, que crea el resto de
#     ~/IA, los iconos del menú/escritorio (apuntan a ~/IA/app/kasaii-launcher) y abre el navegador;
#   · las veces siguientes solo lanza lo instalado. El fichero .AppImage se puede borrar o mover:
#     los iconos ya no lo usan. Un AppImage más viejo que lo instalado no lo sustituye.
# Por qué se instala: un AppImage se monta en /tmp/.mount_… y desaparece al terminar el lanzador, pero
# KASAII deja en marcha la WebUI, el motor y los servidores MCP, que necesitan su Python después.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$(mkdir -p "${1:-$ROOT/dist}" && cd "${1:-$ROOT/dist}" && pwd)"
PY_SERIES="${PY_SERIES:-3.12}"
CACHE="${XDG_CACHE_HOME:-$HOME/.cache}/kasaii-build"
mkdir -p "$CACHE"

VER="$(sed -n 's/^__version__ *= *"\(.*\)"/\1/p' "$ROOT/kasaii/__init__.py")"
[ -n "$VER" ] || { echo "No encuentro la versión en kasaii/__init__.py" >&2; exit 1; }
[ "$(uname -m)" = x86_64 ] || { echo "Este script construye el AppImage x86_64 (estás en $(uname -m))." >&2; exit 1; }
for c in curl tar python3; do command -v "$c" >/dev/null || { echo "Falta «$c»: sudo apt install $c" >&2; exit 1; }; done

WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
APPDIR="$WORK/AppDir"

echo "▶ KASAII $VER"

# 1. Python incluido ------------------------------------------------------------------------------
echo "▶ Buscando Python $PY_SERIES (python-build-standalone)…"
AUTH=(); [ -n "${GH_TOKEN:-}" ] && AUTH=(-H "Authorization: Bearer $GH_TOKEN")
PY_URL="$(curl -fsSL "${AUTH[@]}" https://api.github.com/repos/astral-sh/python-build-standalone/releases/latest | python3 -c '
import json, re, sys
series = sys.argv[1]
for a in json.load(sys.stdin)["assets"]:
    if re.fullmatch(r"cpython-" + re.escape(series) + r"\.\d+\+\d+-x86_64-unknown-linux-gnu-install_only\.tar\.gz", a["name"]):
        print(a["browser_download_url"]); break
' "$PY_SERIES")"
[ -n "$PY_URL" ] || { echo "No encuentro la descarga de Python $PY_SERIES." >&2; exit 1; }
PY_TGZ="$CACHE/$(basename "$PY_URL")"
[ -s "$PY_TGZ" ] || { echo "  $PY_URL"; curl -fL --retry 3 -o "$PY_TGZ.part" "$PY_URL"; mv "$PY_TGZ.part" "$PY_TGZ"; }
mkdir -p "$APPDIR/usr"
tar -xzf "$PY_TGZ" -C "$APPDIR/usr"                       # → usr/python
rm -rf "$APPDIR/usr/python/lib/python$PY_SERIES/test" "$APPDIR/usr/python/lib/python$PY_SERIES/idlelib" \
       "$APPDIR/usr/python/lib/python$PY_SERIES/tkinter" "$APPDIR/usr/python/lib/python$PY_SERIES/turtledemo"

# 2. Programa -------------------------------------------------------------------------------------
echo "▶ Copiando el programa…"
mkdir -p "$APPDIR/usr/app"
cp -r "$ROOT/kasaii" "$ROOT/webui" "$APPDIR/usr/app/"
find "$APPDIR/usr/app" -name __pycache__ -type d -prune -exec rm -rf {} +
rm -rf "$APPDIR/usr/app/webui/chats" "$APPDIR/usr/app/webui/webui.env"   # datos de usuario, no del programa
echo "$VER" > "$APPDIR/usr/VERSION"
echo "$(date -u +%Y%m%d%H%M%S)-$(git -C "$ROOT" rev-parse --short HEAD 2>/dev/null || echo local)" > "$APPDIR/usr/BUILD"
cp "$ROOT/brand/icon-512.png" "$APPDIR/kasaii.png"
ln -s kasaii.png "$APPDIR/.DirIcon"
mkdir -p "$APPDIR/usr/share/icons/hicolor/512x512/apps"          # donde lo buscan AppImageLauncher, Gear Lever…
cp "$ROOT/brand/icon-512.png" "$APPDIR/usr/share/icons/hicolor/512x512/apps/kasaii.png"

cat > "$APPDIR/kasaii.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=KASAII
GenericName=Asistente de IA local
Comment=Tu IA en casa, en tu ordenador
Exec=AppRun
Icon=kasaii
Categories=Utility;Office;Education;
Terminal=false
EOF

# 3. AppRun: instala (o actualiza) en ~/IA/app y lanza -------------------------------------------
cat > "$APPDIR/AppRun" <<'EOF'
#!/bin/sh
# KASAII AppImage: instala su Python y su código en IA_DIR/app/runtime y lanza desde ahí.
HERE="$(dirname "$(readlink -f "$0")")"
IA="${IA_DIR:-$HOME/IA}"
APP="$IA/app"
RT="$APP/runtime"
NEW="$(cat "$HERE/usr/VERSION")"
OLD="$(cat "$RT/VERSION" 2>/dev/null || true)"
NEWB="$(cat "$HERE/usr/BUILD" 2>/dev/null || true)"
OLDB="$(cat "$RT/BUILD" 2>/dev/null || true)"
newer() { [ "$1" != "$2" ] && [ "$(printf '%s\n%s\n' "$1" "$2" | sort -V | tail -n1)" = "$1" ]; }
# se instala si falta, si es una versión más nueva o si es la misma versión de otra compilación
if [ ! -x "$RT/python/bin/python3" ] || [ -z "$OLD" ] || newer "$NEW" "$OLD" || { [ "$NEW" = "$OLD" ] && [ "$NEWB" != "$OLDB" ]; }; then
    # antes de instalar o actualizar: que no quede nada de KASAII en marcha (WebUI, motor, servidores MCP)
    IA_DIR="$IA" PYTHONPATH="$HERE/usr/app" PYTHONNOUSERSITE=1 "$HERE/usr/python/bin/python3" -m kasaii shutdown >/dev/null 2>&1 || true
    pkill -f "$IA/webui/app.py" 2>/dev/null; pkill -f "$IA/.*llama-server" 2>/dev/null
    mkdir -p "$APP" || exit 1
    rm -rf "$RT.tmp"
    mkdir -p "$RT.tmp" && cp -a "$HERE/usr/python" "$HERE/usr/app" "$HERE/usr/VERSION" "$HERE/usr/BUILD" "$RT.tmp/" || {
        echo "KASAII: no se pudo instalar en $RT" >&2; rm -rf "$RT.tmp"; exit 1; }
    rm -rf "$RT.old"; [ -d "$RT" ] && mv "$RT" "$RT.old"
    mv "$RT.tmp" "$RT" && rm -rf "$RT.old"
    [ -n "$OLD" ] && echo "KASAII: actualizado de $OLD a $NEW ($NEWB)" >&2 || echo "KASAII $NEW instalado en $APP" >&2
elif [ "$OLD" != "$NEW" ]; then
    echo "KASAII: ya tienes $OLD instalado (más nuevo que este AppImage $NEW); se usa $OLD." >&2
fi
cat > "$APP/kasaii-launcher.tmp" <<LAUNCH
#!/bin/sh
# Lanzador de KASAII (lo crea el AppImage; lo usan los iconos del menú y del escritorio)
RT="$RT"
export IA_DIR="$IA" PYTHONPATH="\$RT/app" KASAII_HOME="\$RT/app" PYTHONNOUSERSITE=1 KASAII_PACKAGED=1 KASAII_LAUNCHER="$APP/kasaii-launcher"
exec "\$RT/python/bin/python3" -m kasaii "\$@"
LAUNCH
chmod 755 "$APP/kasaii-launcher.tmp" && mv "$APP/kasaii-launcher.tmp" "$APP/kasaii-launcher"
[ -f "$APP/kasaii" ] && rm -f "$APP/kasaii"      # lanzador de 2.7.0 (ahora ~/IA/app/kasaii es la carpeta del programa)
# icono de KASAII en el propio fichero .AppImage (Nautilus, Nemo, Caja, Thunar: GNOME/Cinnamon/MATE/XFCE no leen el
# icono interno de un AppImage sin un programa aparte, pero sí este ajuste del fichero)
if [ -n "$APPIMAGE" ] && command -v gio >/dev/null 2>&1; then
    cp -f "$HERE/kasaii.png" "$APP/kasaii.png" 2>/dev/null &&
        gio set "$APPIMAGE" metadata::custom-icon "file://$APP/kasaii.png" >/dev/null 2>&1 || true
fi
unset APPIMAGE APPDIR ARGV0 OWD
exec "$APP/kasaii-launcher" "$@"
EOF
chmod 755 "$APPDIR/AppRun"

# 4. appimagetool ---------------------------------------------------------------------------------
TOOL="$CACHE/appimagetool-x86_64.AppImage"
if [ ! -x "$TOOL" ]; then
    echo "▶ Descargando appimagetool…"
    curl -fL --retry 3 -o "$TOOL.part" \
        https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage
    chmod +x "$TOOL.part"; mv "$TOOL.part" "$TOOL"
fi

echo "▶ Comprobando que el programa arranca…"
PYTHONPATH="$APPDIR/usr/app" PYTHONNOUSERSITE=1 "$APPDIR/usr/python/bin/python3" -m kasaii --help >/dev/null

echo "▶ Creando el AppImage…"
TARGET="$OUT/KASAII-$VER-x86_64.AppImage"
rm -f "$TARGET"
ARCH=x86_64 "$TOOL" --appimage-extract-and-run --no-appstream "$APPDIR" "$TARGET" >"$WORK/tool.log" 2>&1 || {
    cat "$WORK/tool.log" >&2; exit 1; }
chmod +x "$TARGET"
echo "✅ $TARGET ($(du -h "$TARGET" | cut -f1))"
