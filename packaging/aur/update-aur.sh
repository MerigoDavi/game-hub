#!/usr/bin/env bash
# Usage: update-aur.sh <version>   (run from anywhere, after the vX.Y.Z tag is published)
# Sets pkgver/sha256sums in packaging/aur/PKGBUILD and regenerates .SRCINFO.
set -euo pipefail
[ $# -eq 1 ] || { echo "uso: $0 <versão>" >&2; exit 2; }
VERSION="${1#v}"
DIR="$(cd "$(dirname "$0")" && pwd)"
URL="https://github.com/MerigoDavi/game-hub/archive/refs/tags/v${VERSION}.tar.gz"
TMP="$(mktemp)"
trap 'rm -f "$TMP"' EXIT
curl -fsSL "$URL" -o "$TMP"
SUM="$(sha256sum "$TMP" | cut -d' ' -f1)"
sed -i -e "s/^pkgver=.*/pkgver=${VERSION}/" -e "s/^pkgrel=.*/pkgrel=1/" \
       -e "s/^sha256sums=.*/sha256sums=('${SUM}')/" "$DIR/PKGBUILD"
(cd "$DIR" && makepkg --printsrcinfo > .SRCINFO)
echo "PKGBUILD e .SRCINFO atualizados para ${VERSION} (${SUM})"
