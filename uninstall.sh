#!/usr/bin/env bash
# uninstall.sh - удаление Zapret2 Control. Конфиг zapret2 не трогается.
# Запуск: bash uninstall.sh            (ярлыки текущего пользователя)
#         sudo bash uninstall.sh --root (хелпер из /usr/local/libexec)
set -uo pipefail

HERE=$(cd -- "$(dirname -- "$0")" && pwd)
HOME_DIR="${HOME:?переменная HOME не задана}"
LIBEXEC="/usr/local/libexec/zapret2-gui"
ROOT=0
[ "${1:-}" = "--root" ] && ROOT=1

if [ "$ROOT" = 1 ]; then
	[ "$(id -u)" = 0 ] || { echo "нужен root: sudo bash $0 --root" >&2; exit 1; }
	if [ -d "$LIBEXEC" ]; then
		rm -f "$LIBEXEC/zapretctl" "$LIBEXEC/enable-autotune.sh" \
			"$LIBEXEC/disable-autotune.sh"
		rmdir "$LIBEXEC" 2>/dev/null || true
		echo "хелпер удалён из $LIBEXEC"
	else
		echo "хелпер не установлен"
	fi
	# правило "без пароля" - снимаем, иначе останется висеть без хелпера
	if [ -f /etc/sudoers.d/zapret2-gui ]; then
		rm -f /etc/sudoers.d/zapret2-gui
		echo "правило sudo без пароля удалено: /etc/sudoers.d/zapret2-gui"
	else
		echo "правила sudo без пароля нет"
	fi
	# PAM: если install-root.sh правил /etc/pam.d/sudo, вернуть бэкап
	LAST_BAK=$(ls -1dt /var/backups/zapret2-gui/*/ 2>/dev/null | head -n 1 || true)
	if [ -n "$LAST_BAK" ] && [ -f "${LAST_BAK}pam.d-sudo.bak" ]; then
		cp -a "${LAST_BAK}pam.d-sudo.bak" /etc/pam.d/sudo
		echo "файл /etc/pam.d/sudo восстановлен из ${LAST_BAK}pam.d-sudo.bak"
	else
		echo "/etc/pam.d/sudo не менялся - восстанавливать нечего"
	fi
	echo "программа zapret2 не изменялась:"
	systemctl is-active zapret2 2>/dev/null | sed 's/^/  zapret2: /'
	exit 0
fi

rm -f "$HOME_DIR/.local/bin/zapret2-gui"
rm -f "$HOME_DIR/.local/share/applications/zapret2-gui.desktop"
rm -f "$HOME_DIR/.local/share/icons/hicolor/scalable/apps/zapret2-gui.svg"
for d in "$HOME_DIR/Рабочий стол" "$HOME_DIR/Desktop"; do
	rm -f "$d/zapret2-gui.desktop" 2>/dev/null || true
done
command -v update-desktop-database >/dev/null 2>&1 \
	&& update-desktop-database "$HOME_DIR/.local/share/applications" >/dev/null 2>&1 || true
echo "ярлыки удалены."
echo "Чтобы убрать хелпер: sudo bash $HERE/uninstall.sh --root"
