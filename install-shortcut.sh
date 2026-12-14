#!/usr/bin/env bash
# install-shortcut.sh - ярлык Zapret2 Control для текущего пользователя.
# Запуск: bash install-shortcut.sh   (root не нужен)
# Создаёт: ~/.local/bin/zapret2-gui, ~/.local/share/applications/zapret2-gui.desktop,
#          icon, и ярлык на рабочем столе.
set -uo pipefail

HERE=$(cd -- "$(dirname -- "$0")" && pwd)
HOME_DIR="${HOME:?переменная HOME не задана}"
BIN_DIR="$HOME_DIR/.local/bin"
APPS_DIR="$HOME_DIR/.local/share/applications"
ICON_DIR="$HOME_DIR/.local/share/icons/hicolor/scalable/apps"
LAUNCHER="$BIN_DIR/zapret2-gui"
DESKTOP_FILE="$APPS_DIR/zapret2-gui.desktop"

[ -f "$HERE/main.py" ] || { echo "ошибка: нет $HERE/main.py" >&2; exit 1; }

desktop_dir() {
	local d=""
	if command -v xdg-user-dir >/dev/null 2>&1; then
		d=$(xdg-user-dir DESKTOP 2>/dev/null || true)
	fi
	case "$d" in
		"$HOME_DIR"/*) : ;;
		*) d="" ;;
	esac
	if [ -z "$d" ] || [ "$d" = "$HOME_DIR" ]; then
		for cand in "$HOME_DIR/Рабочий стол" "$HOME_DIR/Desktop"; do
			[ -d "$cand" ] && { d="$cand"; break; }
		done
	fi
	[ -n "$d" ] || d="$HOME_DIR/Рабочий стол"
	printf '%s' "$d"
}

echo "== 1/4 запускалка $LAUNCHER"
mkdir -p "$BIN_DIR" || exit 1
cat >"$LAUNCHER" <<LAUNCH
#!/usr/bin/env bash
exec python3 "$HERE/main.py" "\$@"
LAUNCH
chmod 0755 "$LAUNCHER" || exit 1

echo "== 2/4 иконка"
mkdir -p "$ICON_DIR" || exit 1
if [ -f "$HERE/zapret2-gui.svg" ]; then
	install -m 0644 "$HERE/zapret2-gui.svg" "$ICON_DIR/zapret2-gui.svg" || exit 1
else
	echo "   предупреждение: нет zapret2-gui.svg, будет системная иконка" >&2
fi

echo "== 3/4 файл меню"
mkdir -p "$APPS_DIR" || exit 1
cat >"$DESKTOP_FILE" <<DESK
[Desktop Entry]
Type=Application
Version=1.0
Name=Zapret2 Control
Name[ru]=Zapret2 Control
Comment=Панель управления zapret2: сервис, конфиг, профили, списки, диагностика
Comment[en]=zapret2 control panel
Exec=$LAUNCHER
Icon=zapret2-gui
Terminal=false
Categories=Network;Settings;System;
Keywords=zapret;nfqws;dpi;vpn;discord;youtube;
StartupNotify=true
DESK
chmod 0644 "$DESKTOP_FILE" || exit 1
command -v update-desktop-database >/dev/null 2>&1 \
	&& update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true

echo "== 4/4 ярлык на рабочем столе"
DDIR=$(desktop_dir)
if mkdir -p "$DDIR" 2>/dev/null && cp "$DESKTOP_FILE" "$DDIR/zapret2-gui.desktop" 2>/dev/null; then
	chmod 0755 "$DDIR/zapret2-gui.desktop" 2>/dev/null || true
	# GNOME/Cinnamon требуют отметку "доверенный"
	gio set "$DDIR/zapret2-gui.desktop" metadata::trusted true >/dev/null 2>&1 || true
	echo "   создан: $DDIR/zapret2-gui.desktop"
else
	echo "   предупреждение: не удалось положить ярлык в $DDIR" >&2
fi

echo
echo "готово. Ярлык «Zapret2 Control» появится в меню приложений и на рабочем столе."
echo "Запуск из терминала: zapret2-gui"
