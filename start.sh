#!/bin/sh
set -eu
cd "$(dirname "$0")"
# GNOME Wayland does not expose absolute positions to regular top-level windows.
if [ -n "${DISPLAY:-}" ] && [ -z "${QT_QPA_PLATFORM:-}" ]; then
    export QT_QPA_PLATFORM=xcb
fi
exec python3 -B main.py "$@"
