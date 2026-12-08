#!/usr/bin/env bash
# Prepares Bottles for Game Hub: checks dependencies, installs Bottles (Flathub) if
# missing and creates the games bottle. Safe to run again.
# Usage: setup.sh [--yes]   (--yes: don't ask before installing Bottles)
set -euo pipefail

ASSUME_YES=0
[ "${1:-}" = "--yes" ] && ASSUME_YES=1
BOTTLES_ID="com.usebottles.bottles"
BOTTLE="${GAMEHUB_BOTTLE:-Jogos}"
INSTALLERS_DIR="$HOME/Games/Instaladores"
BOTTLES_ROOT="$HOME/.var/app/$BOTTLES_ID/data/bottles/bottles"

say()  { printf '==> %s\n' "$*"; }
warn() { printf '[warning] %s\n' "$*"; }
die()  { printf '[error] %s\n' "$*" >&2; exit 1; }
bottles_cli() { flatpak run --command=bottles-cli "$BOTTLES_ID" "$@"; }

distro_family() {
    local ids=""
    if [ -r /etc/os-release ]; then
        ids="$(. /etc/os-release; echo "${ID:-} ${ID_LIKE:-}")"
    fi
    case " $ids " in
        *" arch "*|*" manjaro "*|*" endeavouros "*) echo arch ;;
        *" fedora "*|*" rhel "*|*" nobara "*)        echo fedora ;;
        *" opensuse"*|*" suse "*)                    echo suse ;;
        *" debian "*|*" ubuntu "*)                   echo debian ;;
        *) echo other ;;
    esac
}

deps_hint() {
    case "$(distro_family)" in
        debian) echo "sudo apt install python3-gi python3-yaml gir1.2-gtk-4.0 gir1.2-adw-1 flatpak libnotify-bin x11-xserver-utils gir1.2-manette-0.2" ;;
        fedora) echo "sudo dnf install python3-gobject python3-pyyaml gtk4 libadwaita flatpak libnotify xrandr libmanette" ;;
        arch)   echo "sudo pacman -S --needed python-gobject python-yaml gtk4 libadwaita flatpak libnotify xorg-xrandr libmanette" ;;
        suse)   echo "sudo zypper install python3-gobject python3-PyYAML typelib-1_0-Gtk-4_0 typelib-1_0-Adw-1 flatpak libnotify-tools xrandr typelib-1_0-Manette-0_2" ;;
        *)      echo "install with your distro's package manager: PyGObject, PyYAML, GTK 4, libadwaita (1.5+), flatpak, notify-send, xrandr and libmanette (optional)" ;;
    esac
}

# 1. System dependencies ------------------------------------------------------
say "Checking dependencies"
command -v python3 >/dev/null || die "python3 not found. Install it with: $(deps_hint)"

if ! python3 - <<'EOF' 2>/dev/null
import sys
import gi
import yaml
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk
ok = sys.version_info >= (3, 10) and (Adw.MAJOR_VERSION, Adw.MINOR_VERSION) >= (1, 5) \
    and (Gtk.MAJOR_VERSION, Gtk.MINOR_VERSION) >= (4, 10)
sys.exit(0 if ok else 1)
EOF
then
    die "PyYAML, GTK 4 (4.10+) and/or libadwaita (1.5+) for Python are missing, or Python is older than 3.10.
       Install with: $(deps_hint)
       Distros that are too old (e.g. Ubuntu 22.04, Debian 12) lack libadwaita 1.5; use Ubuntu 24.04+, Debian 13+, Mint 22+, Fedora 40+, Arch or openSUSE Tumbleweed."
fi

command -v flatpak >/dev/null || die "flatpak not found. Install it with: $(deps_hint)"
command -v notify-send >/dev/null || warn "notify-send not found: notices outside the hub (achievements, \"Force open\") will not show."
command -v xrandr >/dev/null || warn "xrandr not found: choosing a monitor per game is disabled."

# 2. Bottles (Flatpak) ---------------------------------------------------------
if ! flatpak info --user "$BOTTLES_ID" >/dev/null 2>&1 && ! flatpak info --system "$BOTTLES_ID" >/dev/null 2>&1; then
    say "Bottles (Flatpak) is not installed."
    ans=y
    [ "$ASSUME_YES" = 1 ] || read -r -p "Install it now from Flathub? [Y/n] " ans
    case "${ans:-y}" in
        [sSyY]*)
            flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
            flatpak install --user -y flathub "$BOTTLES_ID" ;;
        *) die "Game Hub needs Bottles. Install it with: flatpak install flathub $BOTTLES_ID" ;;
    esac
fi

# The Bottles sandbox can only read installers from this one folder.
mkdir -p "$INSTALLERS_DIR"
flatpak override --user --filesystem="$INSTALLERS_DIR:ro" "$BOTTLES_ID"

# 3. Games bottle ----------------------------------------------------------------
if [ -f "$BOTTLES_ROOT/$BOTTLE/bottle.yml" ]; then
    say "Bottle \"$BOTTLE\" already exists; left it untouched."
else
    say "Creating the \"$BOTTLE\" bottle (this can take a few minutes)"
    if ! bottles_cli new --bottle-name "$BOTTLE" --environment gaming \
        || [ ! -f "$BOTTLES_ROOT/$BOTTLE/bottle.yml" ]; then
        die "Could not create the bottle. Open Bottles once from the app menu, finish its
       first-run setup (it downloads the Wine components) and try again."
    fi
    # Installers and games must never open websites (some repacks do after installing).
    bottles_cli reg add -b "$BOTTLE" -k 'HKEY_CURRENT_USER\Software\Wine\DllOverrides' \
        -v winebrowser.exe -d '' -t REG_SZ || warn "Could not block games from opening websites."
    # PS4/PS5 pads show up as a standard (Xbox-style) controller, which old games understand.
    bottles_cli reg add -b "$BOTTLE" -k 'HKEY_LOCAL_MACHINE\System\CurrentControlSet\Services\winebus' \
        -v DisableHidraw -d 1 -t REG_DWORD || warn "Could not adjust controller support."
fi

# 4. Maximum performance (only turns on what is missing; never turns anything off) --
PYTHONPATH="$(dirname "$0")/.." python3 -m gamehub.core.perf \
    || warn "Could not tune the bottle for maximum performance."
