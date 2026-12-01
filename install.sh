#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APPS_DIR="$HOME/.local/share/applications"
ICON_THEME_DIR="$HOME/.local/share/icons/hicolor"
ICON_DIR="$ICON_THEME_DIR/scalable/apps"
APP_ID="io.github.gamehub"

# Escape the repo path for use as a sed replacement (\, & and | are special).
escaped_dir="$(printf '%s' "$REPO_DIR" | sed -e 's/[\\&|]/\\&/g')"

mkdir -p "$APPS_DIR" "$ICON_DIR"

sed "s|@REPO_DIR@|$escaped_dir|" "$REPO_DIR/data/$APP_ID.desktop" > "$APPS_DIR/$APP_ID.desktop"
cp "$REPO_DIR/data/$APP_ID.svg" "$ICON_DIR/$APP_ID.svg"

update-desktop-database "$APPS_DIR" || true
gtk-update-icon-cache -f -t "$ICON_THEME_DIR" || true

echo "Game Hub instalado em $APPS_DIR/$APP_ID.desktop"
