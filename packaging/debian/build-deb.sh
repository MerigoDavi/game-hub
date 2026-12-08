#!/usr/bin/env bash
# Builds game-hub_<version>_all.deb in the current directory (needs dpkg-deb).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
VERSION="$(sed -n 's/^version = "\(.*\)"/\1/p' "$ROOT/pyproject.toml")"
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
chmod 755 "$STAGE"

make -C "$ROOT" install DESTDIR="$STAGE" PREFIX=/usr
mkdir -p "$STAGE/DEBIAN" "$STAGE/usr/share/doc/game-hub"
mv "$STAGE/usr/share/licenses/game-hub/LICENSE" "$STAGE/usr/share/doc/game-hub/copyright"
rm -rf "$STAGE/usr/share/licenses"
cat > "$STAGE/DEBIAN/control" <<CTRL
Package: game-hub
Version: $VERSION
Architecture: all
Maintainer: MerigoDavi <https://github.com/MerigoDavi/game-hub>
Depends: python3 (>= 3.10), python3-gi, python3-yaml, gir1.2-gtk-4.0, gir1.2-adw-1 (>= 1.5), flatpak
Recommends: libnotify-bin, x11-xserver-utils, gir1.2-manette-0.2, gamemode
Section: games
Priority: optional
Homepage: https://github.com/MerigoDavi/game-hub
Description: Instale e jogue jogos de Windows com poucos cliques
 Aplicativo GTK4/libadwaita que instala, abre e desinstala jogos de Windows
 usando o Bottles (Wine) por baixo.
CTRL
dpkg-deb --root-owner-group --build "$STAGE" "game-hub_${VERSION}_all.deb"
