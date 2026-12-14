#!/usr/bin/env bash
# Запуск Zapret2 Control без установки (из папки проекта).
set -eu
HERE=$(cd -- "$(dirname -- "$0")" && pwd)
if ! python3 -c 'import PySide6' >/dev/null 2>&1; then
    echo "Нет PySide6. Установи: sudo pacman -S --needed pyside6" >&2
    exit 1
fi
exec python3 "$HERE/main.py" "$@"
