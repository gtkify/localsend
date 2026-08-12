#!/usr/bin/env bash
# Builds an AppImage for localsend-gtk.
#
# Note: this bundles the app's own Python source only, not GTK4/libadwaita/
# PyGObject themselves -- see packaging/appimage-AppRun for why. Running the
# AppImage still requires those to be installed on the host, same as the
# .deb build.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"
VERSION="$(python3 - <<'EOF'
import re
text = open("pyproject.toml", encoding="utf-8").read()
print(re.search(r'version = "([^"]+)"', text).group(1))
EOF
)"

APPDIR="$ROOT_DIR/packaging/build/AppDir"
TOOLS_DIR="$ROOT_DIR/packaging/tools"
DIST_DIR="$ROOT_DIR/dist"
APPIMAGETOOL="$TOOLS_DIR/appimagetool-x86_64.AppImage"

echo "Building LocalSend-GTK ${VERSION} (.AppImage)..."

rm -rf "$APPDIR"
mkdir -p \
    "$APPDIR/usr/share/localsend-gtk" \
    "$APPDIR/usr/share/applications" \
    "$APPDIR/usr/share/icons/hicolor/scalable/apps"

cp -r "$ROOT_DIR/localsend_gtk" "$APPDIR/usr/share/localsend-gtk/"
find "$APPDIR/usr/share/localsend-gtk" -name "__pycache__" -type d -prune -exec rm -rf {} +

install -m 755 "$ROOT_DIR/packaging/appimage-AppRun" "$APPDIR/AppRun"
install -m 644 "$ROOT_DIR/localsend_gtk/data/org.localsend.gtk.desktop" "$APPDIR/org.localsend.gtk.desktop"
install -m 644 "$ROOT_DIR/localsend_gtk/data/icons/org.localsend.gtk.svg" "$APPDIR/org.localsend.gtk.svg"
install -m 644 "$ROOT_DIR/localsend_gtk/data/org.localsend.gtk.desktop" "$APPDIR/usr/share/applications/org.localsend.gtk.desktop"
install -m 644 "$ROOT_DIR/localsend_gtk/data/icons/org.localsend.gtk.svg" \
    "$APPDIR/usr/share/icons/hicolor/scalable/apps/org.localsend.gtk.svg"

mkdir -p "$TOOLS_DIR"
if [ ! -x "$APPIMAGETOOL" ]; then
    echo "Downloading appimagetool..."
    curl -fL -o "$APPIMAGETOOL" \
        "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage"
    chmod +x "$APPIMAGETOOL"
fi

mkdir -p "$DIST_DIR"
OUT_APPIMAGE="$DIST_DIR/LocalSend-GTK-${VERSION}-x86_64.AppImage"
rm -f "$OUT_APPIMAGE"

ARCH=x86_64 "$APPIMAGETOOL" --appimage-extract-and-run "$APPDIR" "$OUT_APPIMAGE"

chmod +x "$OUT_APPIMAGE"
echo "Built: $OUT_APPIMAGE"
