#!/bin/sh
set -eu

CONFIG_HOME=${XDG_CONFIG_HOME:-"$HOME/.config"}
DESKTOP_FILE="$CONFIG_HOME/autostart/xiaomao-pet.desktop"
if [ -e "$DESKTOP_FILE" ]; then
    rm -f "$DESKTOP_FILE"
    printf '%s\n' '已关闭小铆开机自启动。'
else
    printf '%s\n' '小铆开机自启动本来就是关闭的。'
fi
