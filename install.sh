#!/usr/bin/env bash
# Instala o Game Hub para o usuário atual (sem root) em qualquer distro Linux.
# Pode rodar de novo quando quiser: o que já estiver pronto é mantido.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APPS_DIR="$HOME/.local/share/applications"
ICON_THEME_DIR="$HOME/.local/share/icons/hicolor"
ICON_DIR="$ICON_THEME_DIR/scalable/apps"
APP_ID="io.github.gamehub"
BOTTLES_ID="com.usebottles.bottles"
BOTTLE="${GAMEHUB_BOTTLE:-Jogos}"
INSTALLERS_DIR="$HOME/Games/Instaladores"
BOTTLES_ROOT="$HOME/.var/app/$BOTTLES_ID/data/bottles/bottles"

say()  { printf '\033[1m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[33m[aviso]\033[0m %s\n' "$*"; }
die()  { printf '\033[31m[erro]\033[0m %s\n' "$*" >&2; exit 1; }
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
        debian) echo "sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 flatpak libnotify-bin x11-xserver-utils" ;;
        fedora) echo "sudo dnf install python3-gobject gtk4 libadwaita flatpak libnotify xrandr" ;;
        arch)   echo "sudo pacman -S --needed python-gobject gtk4 libadwaita flatpak libnotify xorg-xrandr" ;;
        suse)   echo "sudo zypper install python3-gobject typelib-1_0-Gtk-4_0 typelib-1_0-Adw-1 flatpak libnotify-tools xrandr" ;;
        *)      echo "instale pelo gerenciador da sua distro: PyGObject, GTK 4, libadwaita (1.5+), flatpak, notify-send e xrandr" ;;
    esac
}

# 1. Dependências do sistema -------------------------------------------------
say "Conferindo dependências"
command -v python3 >/dev/null || die "python3 não encontrado. Instale com: $(deps_hint)"

if ! python3 - <<'EOF' 2>/dev/null
import sys
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk
ok = sys.version_info >= (3, 10) and (Adw.MAJOR_VERSION, Adw.MINOR_VERSION) >= (1, 5) \
    and (Gtk.MAJOR_VERSION, Gtk.MINOR_VERSION) >= (4, 10)
sys.exit(0 if ok else 1)
EOF
then
    die "Faltam o GTK 4 (4.10+) e/ou a libadwaita (1.5+) para Python, ou o Python é anterior ao 3.10.
       Instale com: $(deps_hint)
       Distros antigas demais (ex.: Ubuntu 22.04, Debian 12) não têm a libadwaita 1.5; use Ubuntu 24.04+, Debian 13+, Mint 22+, Fedora 40+, Arch ou openSUSE Tumbleweed."
fi

command -v flatpak >/dev/null || die "flatpak não encontrado. Instale com: $(deps_hint)"
command -v notify-send >/dev/null || warn "notify-send não encontrado: os avisos fora do hub (ex.: \"Forçar abrir\") não vão aparecer."
command -v xrandr >/dev/null || warn "xrandr não encontrado: a escolha de monitor por jogo fica desativada."

# 2. Bottles (Flatpak) ---------------------------------------------------------
if ! flatpak info --user "$BOTTLES_ID" >/dev/null 2>&1 && ! flatpak info --system "$BOTTLES_ID" >/dev/null 2>&1; then
    say "O Bottles (Flatpak) não está instalado."
    read -r -p "Instalar agora a partir do Flathub? [S/n] " ans
    case "${ans:-s}" in
        [sSyY]*)
            flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
            flatpak install --user -y flathub "$BOTTLES_ID" ;;
        *) die "O Game Hub precisa do Bottles. Instale com: flatpak install flathub $BOTTLES_ID" ;;
    esac
fi

# The Bottles sandbox can only read installers from this one folder.
mkdir -p "$INSTALLERS_DIR"
flatpak override --user --filesystem="$INSTALLERS_DIR:ro" "$BOTTLES_ID"

# 3. Garrafa dos jogos -----------------------------------------------------------
if [ -f "$BOTTLES_ROOT/$BOTTLE/bottle.yml" ]; then
    say "Garrafa \"$BOTTLE\" já existe; não mexi nela."
else
    say "Criando a garrafa \"$BOTTLE\" (pode levar alguns minutos)"
    if ! bottles_cli new --bottle-name "$BOTTLE" --environment gaming \
        || [ ! -f "$BOTTLES_ROOT/$BOTTLE/bottle.yml" ]; then
        die "Não consegui criar a garrafa. Abra o Bottles uma vez pelo menu de aplicativos,
       termine a configuração inicial (ele baixa os componentes do Wine) e rode ./install.sh de novo."
    fi
    # Installers and games must never open websites (some repacks do after installing).
    bottles_cli reg add -b "$BOTTLE" -k 'HKEY_CURRENT_USER\Software\Wine\DllOverrides' \
        -v winebrowser.exe -d '' -t REG_SZ || warn "Não consegui bloquear a abertura de sites."
    # PS4/PS5 pads show up as a standard (Xbox-style) controller, which old games understand.
    bottles_cli reg add -b "$BOTTLE" -k 'HKEY_LOCAL_MACHINE\System\CurrentControlSet\Services\winebus' \
        -v DisableHidraw -d 1 -t REG_DWORD || warn "Não consegui ajustar o suporte a controles."
fi

# 4. Atalho no menu ------------------------------------------------------------
# Escape the repo path for use as a sed replacement (\, & and | are special).
escaped_dir="$(printf '%s' "$REPO_DIR" | sed -e 's/[\\&|]/\\&/g')"

mkdir -p "$APPS_DIR" "$ICON_DIR"
sed "s|@REPO_DIR@|$escaped_dir|" "$REPO_DIR/data/$APP_ID.desktop" > "$APPS_DIR/$APP_ID.desktop"
cp "$REPO_DIR/data/$APP_ID.svg" "$ICON_DIR/$APP_ID.svg"

update-desktop-database "$APPS_DIR" 2>/dev/null || true
gtk-update-icon-cache -f -t "$ICON_THEME_DIR" 2>/dev/null || true

say "Pronto! Procure \"Game Hub\" no menu de aplicativos."
