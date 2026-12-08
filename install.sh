#!/usr/bin/env bash
# Instala o Game Hub a partir do código-fonte, para o usuário atual (sem root).
# Pode rodar de novo quando quiser: o que já estiver pronto é mantido.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APPS_DIR="$HOME/.local/share/applications"
ICON_THEME_DIR="$HOME/.local/share/icons/hicolor"
ICON_DIR="$ICON_THEME_DIR/scalable/apps"
APP_ID="io.github.gamehub"

bash "$REPO_DIR/gamehub/setup.sh" "$@"

# Atalho no menu --------------------------------------------------------------- ------------------------------------------------------------
# Escape the repo path for use as a sed replacement (\, & and | are special).
escaped_dir="$(printf '%s' "$REPO_DIR" | sed -e 's/[\\&|]/\\&/g')"

mkdir -p "$APPS_DIR" "$ICON_DIR"
sed "s|@REPO_DIR@|$escaped_dir|" "$REPO_DIR/data/$APP_ID.desktop" > "$APPS_DIR/$APP_ID.desktop"
cp "$REPO_DIR/data/$APP_ID.svg" "$ICON_DIR/$APP_ID.svg"
mkdir -p "$ICON_THEME_DIR/scalable/actions"
cp "$REPO_DIR/data/icons/hicolor/scalable/actions/gamehub-trophy-symbolic.svg" "$ICON_THEME_DIR/scalable/actions/"

update-desktop-database "$APPS_DIR" 2>/dev/null || true
gtk-update-icon-cache -f -t "$ICON_THEME_DIR" 2>/dev/null || true

echo "==> Pronto! Procure \"Game Hub\" no menu de aplicativos."
