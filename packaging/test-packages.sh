#!/usr/bin/env bash
# Builds each distro package from a read-only COPY of the repo and installs it in a fresh
# podman container, then checks the installed files and imports the app.
# Usage: packaging/test-packages.sh SCRATCH_DIR [ubuntu fedora opensuse arch]
# Containers run one at a time (--rm). Nothing from $HOME is mounted. Never pushes or tags.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SCRATCH="${1:?usage: $0 SCRATCH_DIR [distro...]}"; shift || true
DISTROS=("$@"); [ ${#DISTROS[@]} -gt 0 ] || DISTROS=(ubuntu fedora opensuse arch)
SRC="$SCRATCH/repo-copy"
rm -rf "$SRC"; mkdir -p "$SRC"
tar -C "$ROOT" --exclude=.git --exclude=.worktrees --exclude=.superpowers \
    --exclude=__pycache__ --exclude=.pytest_cache --exclude=gamehub/locale -cf - . | tar -C "$SRC" -xf -
chmod -R a+rX "$SRC"

# Runs inside the container after the package is installed.
cat > "$SCRATCH/check-install.sh" <<'CHECK'
set -eu
fail=0
ok() { echo "ok   $1"; }
bad() { echo "FAIL $1"; fail=1; }
chk() { [ -e "$1" ] && ok "$1" || bad "$1"; }
chk /usr/share/applications/io.github.gamehub.desktop
chk /usr/share/icons/hicolor/scalable/apps/io.github.gamehub.svg
chk /usr/share/icons/hicolor/scalable/actions/gamehub-trophy-symbolic.svg
chk /usr/share/game-hub/gamehub/locale/en/LC_MESSAGES/game-hub.mo
command -v game-hub >/dev/null && ok "game-hub in PATH" || bad "game-hub in PATH"
export PYTHONPATH=/usr/share/game-hub
python3 -c "import gamehub, gamehub.config, gamehub.i18n; print('core import ok')" || bad "core import"
if python3 -c "import gi; gi.require_version('Gtk','4.0'); gi.require_version('Adw','1'); import gamehub.ui.window" 2>/tmp/ui.err
then ok "import gamehub.ui.window"
else echo "(ui import failed, stderr below)"; cat /tmp/ui.err; bad "import gamehub.ui.window"; fi
python3 -c "import gi; gi.require_version('Manette','0.2')" 2>/dev/null \
  && echo "info libmanette present" || echo "info libmanette absent (optional)"
exit $fail
CHECK

run() { # image, script
  podman run --rm --security-opt label=disable -v "$SRC:/src:ro" -v "$SCRATCH/check-install.sh:/check.sh:ro" \
    "$1" bash -euxo pipefail -c "$2"
}
VERSION="$(sed -n 's/^version = "\(.*\)"/\1/p' "$SRC/pyproject.toml")"

for d in "${DISTROS[@]}"; do
  echo "=== $d ==="
  case "$d" in
  ubuntu)
    run ubuntu:24.04 '
      export DEBIAN_FRONTEND=noninteractive
      apt-get update -qq && apt-get install -y -qq make gettext dpkg-dev >/dev/null
      cp -r /src /build && cd /build && packaging/debian/build-deb.sh
      apt-get install -y ./game-hub_*_all.deb >/dev/null
      dpkg -s gamemode >/dev/null && echo "gamemode installed via Recommends"
      bash /check.sh' ;;
  fedora)
    run registry.fedoraproject.org/fedora:42 "
      dnf install -y -q make rpm-build gettext tar gzip >/dev/null
      cp -r /src /build
      mkdir -p ~/rpmbuild/SOURCES
      mkdir /tmp/t && cp -r /build /tmp/t/game-hub-$VERSION
      tar -C /tmp/t -czf ~/rpmbuild/SOURCES/game-hub-$VERSION.tar.gz game-hub-$VERSION
      cd /build && rpmbuild --define '_topdir /root/rpmbuild' -bb packaging/rpm/game-hub.spec >/dev/null
      dnf install -y -q ~/rpmbuild/RPMS/noarch/game-hub-*.rpm >/dev/null
      rpm -q --recommends game-hub
      bash /check.sh" ;;
  opensuse)
    run registry.opensuse.org/opensuse/tumbleweed:latest "
      zypper -q --non-interactive install make rpm-build gettext-tools tar gzip >/dev/null
      cp -r /src /build
      mkdir -p ~/rpmbuild/SOURCES
      mkdir /tmp/t && cp -r /build /tmp/t/game-hub-$VERSION
      tar -C /tmp/t -czf ~/rpmbuild/SOURCES/game-hub-$VERSION.tar.gz game-hub-$VERSION
      cd /build && rpmbuild --define '_topdir /root/rpmbuild' -bb packaging/rpm/game-hub.spec >/dev/null
      zypper -q --non-interactive --no-gpg-checks install --allow-unsigned-rpm ~/rpmbuild/RPMS/noarch/game-hub-*.rpm
      rpm -q --requires game-hub | grep -i typelib
      rpm -q --recommends game-hub
      bash /check.sh" ;;
  arch)
    run archlinux:latest "
      pacman -Syu --noconfirm --needed make base-devel gettext >/dev/null
      mkdir /tmp/pkg && mkdir /tmp/t && cp -r /src /tmp/t/game-hub-$VERSION
      tar -C /tmp/t -czf /tmp/pkg/game-hub-$VERSION.tar.gz game-hub-$VERSION
      cp /src/packaging/arch/PKGBUILD /tmp/pkg/
      sed -i 's|^source=.*|source=(\"\$pkgname-\$pkgver.tar.gz\")|' /tmp/pkg/PKGBUILD
      useradd -m builder && chown -R builder /tmp/pkg
      su builder -c 'cd /tmp/pkg && makepkg --nodeps' >/dev/null
      pacman -S --noconfirm --needed python python-gobject python-yaml gtk4 libadwaita flatpak >/dev/null
      pacman -U --noconfirm /tmp/pkg/*.pkg.tar.zst >/dev/null
      pacman -Qi game-hub | grep -i 'optional' -A4
      bash /check.sh" ;;
  *) echo "unknown distro $d"; exit 2 ;;
  esac
  echo "=== $d: PASS ==="
done
