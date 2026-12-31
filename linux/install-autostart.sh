#!/bin/sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
START="$ROOT/start.sh"
ICON="$ROOT/assets/icon.png"
CONFIG_HOME=${XDG_CONFIG_HOME:-"$HOME/.config"}
AUTOSTART_DIR="$CONFIG_HOME/autostart"
DESKTOP_FILE="$AUTOSTART_DIR/xiaomao-pet.desktop"

if [ ! -x "$START" ]; then
    printf '%s\n' "找不到可执行的启动脚本：$START" >&2
    exit 1
fi
if [ ! -f "$ICON" ]; then
    printf '%s\n' "找不到桌宠图标：$ICON" >&2
    exit 1
fi

escape_exec_argument() {
    printf '%s' "$1" | sed 's/\\/\\\\/g; s/"/\\"/g'
}

mkdir -p "$AUTOSTART_DIR"
escaped_start=$(escape_exec_argument "$START")
escaped_icon=$(escape_exec_argument "$ICON")
{
    printf '%s\n' '[Desktop Entry]'
    printf '%s\n' 'Type=Application'
    printf '%s\n' 'Version=1.0'
    printf '%s\n' 'Name=小铆'
    printf '%s\n' 'Comment=启动像素桌宠小铆'
    printf 'Exec="%s"\n' "$escaped_start"
    printf 'Icon="%s"\n' "$escaped_icon"
    printf '%s\n' 'Terminal=false'
    printf '%s\n' 'X-GNOME-Autostart-enabled=true'
} >"$DESKTOP_FILE"
chmod 600 "$DESKTOP_FILE"
printf '%s\n' "已启用小铆开机自启动：$DESKTOP_FILE"
