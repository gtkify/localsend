#!/usr/bin/env bash
# Builds a .deb package for localsend-gtk.
#
# The app is pure Python (no compiled extensions), so the package simply
# installs the source tree under /usr/share/localsend-gtk and a thin launcher
# script under /usr/bin. All GTK4/libadwaita/PyGObject dependencies are
# expected to come from the distro's own repositories (never bundle GTK).
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"
VERSION="$(python3 - <<'EOF'
import re
text = open("pyproject.toml", encoding="utf-8").read()
print(re.search(r'version = "([^"]+)"', text).group(1))
EOF
)"
ARCH="all"
PKG_NAME="localsend-gtk"
BUILD_DIR="$ROOT_DIR/packaging/build/deb"
DIST_DIR="$ROOT_DIR/dist"

echo "Building ${PKG_NAME} ${VERSION} (.deb)..."

rm -rf "$BUILD_DIR"
mkdir -p \
    "$BUILD_DIR/DEBIAN" \
    "$BUILD_DIR/usr/bin" \
    "$BUILD_DIR/usr/share/localsend-gtk" \
    "$BUILD_DIR/usr/share/applications" \
    "$BUILD_DIR/usr/share/icons/hicolor/scalable/apps" \
    "$BUILD_DIR/usr/share/doc/$PKG_NAME"

cp -r "$ROOT_DIR/localsend_gtk" "$BUILD_DIR/usr/share/localsend-gtk/"
find "$BUILD_DIR/usr/share/localsend-gtk" -name "__pycache__" -type d -prune -exec rm -rf {} +

install -m 755 "$ROOT_DIR/packaging/localsend-gtk.launcher" "$BUILD_DIR/usr/bin/localsend-gtk"
install -m 644 "$ROOT_DIR/localsend_gtk/data/org.localsend.gtk.desktop" \
    "$BUILD_DIR/usr/share/applications/org.localsend.gtk.desktop"
install -m 644 "$ROOT_DIR/localsend_gtk/data/icons/org.localsend.gtk.svg" \
    "$BUILD_DIR/usr/share/icons/hicolor/scalable/apps/org.localsend.gtk.svg"

INSTALLED_SIZE="$(du -sk "$BUILD_DIR/usr" | cut -f1)"

cat > "$BUILD_DIR/DEBIAN/control" <<EOF
Package: $PKG_NAME
Version: $VERSION
Section: net
Priority: optional
Architecture: $ARCH
Installed-Size: $INSTALLED_SIZE
Depends: python3 (>= 3.10), python3-gi, python3-gi-cairo, gir1.2-gtk-4.0, gir1.2-adw-1, python3-cryptography
Recommends: gir1.2-ayatanaappindicator3-0.1, gir1.2-gtk-3.0
Maintainer: LocalSend GTK contributors <noreply@localsend.org>
Homepage: https://localsend.org
Description: Native GTK4/libadwaita client for LocalSend
 LocalSend GTK is an unofficial, native Linux client for the LocalSend
 protocol (v2.1): discover nearby devices over the local network via UDP
 multicast and send or receive files and text messages with them, with no
 internet connection required. Built with GTK4 and libadwaita for a native
 GNOME look and feel.
 .
 Optionally runs in the background with a system tray icon and can start
 hidden at login (requires the Recommended packages).
EOF

cat > "$BUILD_DIR/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f -t /usr/share/icons/hicolor >/dev/null 2>&1 || true
fi
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q /usr/share/applications >/dev/null 2>&1 || true
fi
exit 0
EOF
chmod 755 "$BUILD_DIR/DEBIAN/postinst"
cp "$BUILD_DIR/DEBIAN/postinst" "$BUILD_DIR/DEBIAN/postrm"

cp "$ROOT_DIR/README.md" "$BUILD_DIR/usr/share/doc/$PKG_NAME/README.md" 2>/dev/null || true

mkdir -p "$DIST_DIR"
OUT_DEB="$DIST_DIR/${PKG_NAME}_${VERSION}_${ARCH}.deb"
fakeroot dpkg-deb --build --root-owner-group "$BUILD_DIR" "$OUT_DEB"

echo "Built: $OUT_DEB"
