#!/usr/bin/env bash
# Prepara o Bottles para o Game Hub: confere dependências, instala o Bottles (Flathub)
# se faltar e cria a garrafa dos jogos. Seguro para rodar de novo.
# Uso: setup.sh [--yes]   (--yes: não pergunta antes de instalar o Bottles)
set -euo pipefail

ASSUME_YES=0
[ "${1:-}" = "--yes" ] && ASSUME_YES=1
BOTTLES_ID="com.usebottles.bottles"
BOTTLE="${GAMEHUB_BOTTLE:-Jogos}"
INSTALLERS_DIR="$HOME/Games/Instaladores"
BOTTLES_ROOT="$HOME/.var/app/$BOTTLES_ID/data/bottles/bottles"

say()  { printf '==> %s\n' "$*"; }
warn() { printf '[aviso] %s\n' "$*"; }
die()  { printf '[erro] %s\n' "$*" >&2; exit 1; }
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
        *)      echo "instale pelo gerenciador da sua distro: PyGObject, PyYAML, GTK 4, libadwaita (1.5+), flatpak, notify-send, xrandr e libmanette (opcional)" ;;
    esac
}

# 1. Dependências do sistema -------------------------------------------------
say "Conferindo dependências"
command -v python3 >/dev/null || die "python3 não encontrado. Instale com: $(deps_hint)"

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
    die "Faltam o PyYAML, o GTK 4 (4.10+) e/ou a libadwaita (1.5+) para Python, ou o Python é anterior ao 3.10.
       Instale com: $(deps_hint)
       Distros antigas demais (ex.: Ubuntu 22.04, Debian 12) não têm a libadwaita 1.5; use Ubuntu 24.04+, Debian 13+, Mint 22+, Fedora 40+, Arch ou openSUSE Tumbleweed."
fi

command -v flatpak >/dev/null || die "flatpak não encontrado. Instale com: $(deps_hint)"
command -v notify-send >/dev/null || warn "notify-send não encontrado: os avisos fora do hub (ex.: \"Forçar abrir\") não vão aparecer."
command -v xrandr >/dev/null || warn "xrandr não encontrado: a escolha de monitor por jogo fica desativada."

# 2. Bottles (Flatpak) ---------------------------------------------------------
if ! flatpak info --user "$BOTTLES_ID" >/dev/null 2>&1 && ! flatpak info --system "$BOTTLES_ID" >/dev/null 2>&1; then
    say "O Bottles (Flatpak) não está instalado."
    ans=s
    [ "$ASSUME_YES" = 1 ] || read -r -p "Instalar agora a partir do Flathub? [S/n] " ans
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
       termine a configuração inicial (ele baixa os componentes do Wine) e tente de novo."
    fi
    # Installers and games must never open websites (some repacks do after installing).
    bottles_cli reg add -b "$BOTTLE" -k 'HKEY_CURRENT_USER\Software\Wine\DllOverrides' \
        -v winebrowser.exe -d '' -t REG_SZ || warn "Não consegui bloquear a abertura de sites."
    # PS4/PS5 pads show up as a standard (Xbox-style) controller, which old games understand.
    bottles_cli reg add -b "$BOTTLE" -k 'HKEY_LOCAL_MACHINE\System\CurrentControlSet\Services\winebus' \
        -v DisableHidraw -d 1 -t REG_DWORD || warn "Não consegui ajustar o suporte a controles."
fi

# 4. Desempenho máximo (só liga o que falta; nunca desliga nada) --------------------
PYTHONPATH="$(dirname "$0")/.." python3 -m gamehub.core.perf \
    || warn "Não consegui ajustar a garrafa para desempenho máximo."
