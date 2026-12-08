#!/usr/bin/env bash
# Build an Ubuntu/Debian package (.deb) from the PyInstaller output in dist/TRACON2026.
# Run from anywhere:
#   python3 -m PyInstaller packaging/tracon.spec --noconfirm && bash packaging/linux/build_deb.sh
# Result: dist/deb/tracon2026_<version>-1_<arch>.deb
# Installs the game to /opt/tracon2026, a "tracon2026" command, and a TRACON 2026 app-menu entry.
# Settings, scores and downloads stay in ~/.tracon2026 (untouched by upgrades and removal).
set -euo pipefail
cd "$(dirname "$0")/../.."
[ -x dist/TRACON2026/TRACON2026 ] || { echo "Run PyInstaller first: dist/TRACON2026/TRACON2026 is missing"; exit 1; }
VERSION=$(python3 -c "import sys; sys.path.insert(0,'.'); import tracon; print(tracon.__version__)")
ARCH=$(dpkg --print-architecture)
DEBVER=${VERSION}-${DEB_REVISION:-1}
PKG=dist/deb/tracon2026_${DEBVER}_${ARCH}
rm -rf "$PKG"
mkdir -p "$PKG/DEBIAN" "$PKG/opt/tracon2026" "$PKG/usr/bin" "$PKG/usr/share/applications" \
         "$PKG/usr/share/icons/hicolor/256x256/apps" "$PKG/usr/share/doc/tracon2026"
cp -a dist/TRACON2026/. "$PKG/opt/tracon2026/"
ln -s /opt/tracon2026/TRACON2026 "$PKG/usr/bin/tracon2026"
cp packaging/linux/tracon2026.desktop "$PKG/usr/share/applications/"
cp packaging/linux/tracon2026.png "$PKG/usr/share/icons/hicolor/256x256/apps/tracon2026.png"
cp README.md "$PKG/usr/share/doc/tracon2026/"
cp tracon/fonts/*LICENSE.txt "$PKG/usr/share/doc/tracon2026/"
# directories 755, files 644, the program and bundled libraries executable
find "$PKG" -type d -exec chmod 755 {} +
find "$PKG" -type f -exec chmod 644 {} +
chmod 755 "$PKG/opt/tracon2026/TRACON2026"
find "$PKG/opt/tracon2026" -type f \( -name "*.so" -o -name "*.so.*" \) -exec chmod 755 {} +
SIZE=$(du -sk "$PKG" | cut -f1)
cat > "$PKG/DEBIAN/control" <<CTL
Package: tracon2026
Version: ${DEBVER}
Section: games
Priority: optional
Architecture: ${ARCH}
Installed-Size: ${SIZE}
Recommends: espeak-ng, libportaudio2
Suggests: dump1090-mutability
Maintainer: TRACON 2026 <noreply@github.com>
Homepage: https://github.com/ImmortalVenm/Tracon
Description: approach control radar game (TRACON 2026)
 An approach-control radar game in the spirit of TRACON (Wesson
 International, 1988): accept handoffs, line arrivals up for the tower,
 release departures and keep everyone 3 NM / 1,000 ft apart.
 .
 Pick any US airport, play Classic rules from the 1990 manual, take the
 lessons, or watch real aircraft from your own SDR (dump1090) or free
 online ADS-B feeds. espeak-ng is only needed for spoken readbacks.
CTL
cat > "$PKG/DEBIAN/postinst" <<'POST'
#!/bin/sh
set -e
if command -v update-desktop-database >/dev/null 2>&1; then update-desktop-database -q || true; fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then gtk-update-icon-cache -q /usr/share/icons/hicolor || true; fi
exit 0
POST
cp "$PKG/DEBIAN/postinst" "$PKG/DEBIAN/postrm"
chmod 755 "$PKG/DEBIAN/postinst" "$PKG/DEBIAN/postrm"
dpkg-deb --build --root-owner-group "$PKG"
echo "Built $PKG.deb"
