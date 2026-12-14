#!/usr/bin/env bash
# install-root.sh - установка привилегированного хелпера Zapret2 Control.
# Запуск: sudo bash install-root.sh
#
# Что делает:
#   1) снимает блокировку входа, если пользователь набрал пароль неверно 3 раза (faillock);
#   2) ставит хелпер zapretctl и скрипты автоподбора в /usr/local/libexec/zapret2-gui;
#   3) разрешает этому пользователю запускать ТОЛЬКО этот хелпер без пароля
#      (/etc/sudoers.d/zapret2-gui) - панель больше вообще не спрашивает пароль;
#   4) отключает в /etc/pam.d/sudo строку сканера отпечатков от chwd, если сканера нет
#      (иначе запрос пароля может "зависнуть" на поиске отпечатка);
#   5) проверяет установку.
#
# Чего НЕ делает: не создаёт и не меняет юниты zapret2, не трогает /opt/zapret2/config.
# Всё изменённое сохраняется в /var/backups/zapret2-gui/<дата>/ и откатывается вручную.
set -uo pipefail

HERE=$(cd -- "$(dirname -- "$0")" && pwd)
LIBEXEC="/usr/local/libexec/zapret2-gui"
AUTOPILOT_DIR="$HERE/../zapret-autopilot"
SUDOERS_FILE="/etc/sudoers.d/zapret2-gui"
PAM_SUDO="/etc/pam.d/sudo"
STAMP=$(date +%Y%m%d-%H%M%S)
BACKUP="/var/backups/zapret2-gui/$STAMP"

die() { echo "ошибка: $*" >&2; exit 1; }

[ "$(id -u)" = 0 ] || die "нужен root: sudo bash $0"
[ -f "$HERE/zapretctl" ] || die "нет файла $HERE/zapretctl"

# кто запустил sudo (при прямом запуске от root такой переменной нет)
TARGET_USER=""
set +u
TARGET_USER="$SUDO_USER"
set -u
if [ -z "$TARGET_USER" ] || [ "$TARGET_USER" = "root" ]; then
	die "запускай из-под обычного пользователя: sudo bash $0 (не из root-сессии)"
fi
TARGET_UID=$(id -u "$TARGET_USER" 2>/dev/null) || die "нет пользователя $TARGET_USER"
echo "пользователь панели: $TARGET_USER (uid $TARGET_UID)"
echo "резервные копии:     $BACKUP"
mkdir -p "$BACKUP" || die "не удалось создать $BACKUP"

echo "== 1/6 снимаю блокировку входа (если была)"
if command -v faillock >/dev/null 2>&1; then
	if faillock --user "$TARGET_USER" --reset >/dev/null 2>&1; then
		echo "   faillock: счётчик неудачных паролей сброшен"
	else
		echo "   faillock: сбросить не удалось (не критично, продолжаю)" >&2
	fi
else
	echo "   faillock не найден, шаг пропущен"
fi

echo "== 2/6 каталог $LIBEXEC"
mkdir -p "$LIBEXEC" || die "не удалось создать $LIBEXEC"

echo "== 3/6 хелпер zapretctl"
install -m 0755 -o root -g root "$HERE/zapretctl" "$LIBEXEC/zapretctl" \
	|| die "не удалось установить хелпер"
python3 -m py_compile "$LIBEXEC/zapretctl" || die "хелпер не компилируется"
echo "   установлен: $LIBEXEC/zapretctl"

echo "== 4/6 скрипты автоподбора"
for name in enable-autotune.sh disable-autotune.sh; do
	src="$AUTOPILOT_DIR/$name"
	if [ -f "$src" ]; then
		install -m 0755 -o root -g root "$src" "$LIBEXEC/$name" \
			&& echo "   установлен: $name"
	else
		echo "   пропущено: нет $src" >&2
	fi
done

echo "== 5/6 правило sudo без пароля для панели"
if [ "${SKIP_SUDOERS:-0}" = "1" ]; then
	echo "   пропущено (SKIP_SUDOERS=1): панель будет спрашивать пароль"
else
	[ -f "$SUDOERS_FILE" ] && cp -a "$SUDOERS_FILE" "$BACKUP/sudoers-zapret2-gui.bak"
	tmp=$(mktemp) || die "не удалось создать временный файл"
	{
		echo "# Zapret2 Control: панель запускает только этот хелпер, без пароля."
		echo "# Хелпер не умеет выполнять произвольные команды."
		echo "# Удалить правило: sudo rm -f $SUDOERS_FILE"
		echo "$TARGET_USER ALL=(root) NOPASSWD: $LIBEXEC/zapretctl"
	} > "$tmp"
	if visudo -cf "$tmp" >/dev/null 2>&1; then
		install -m 0440 -o root -g root "$tmp" "$SUDOERS_FILE" \
			|| { rm -f "$tmp"; die "не удалось записать $SUDOERS_FILE"; }
		rm -f "$tmp"
		echo "   установлено: $SUDOERS_FILE"
		if sudo -u "$TARGET_USER" -n "$LIBEXEC/zapretctl" env >/dev/null 2>&1; then
			echo "   проверка: панель получает root без пароля"
		fi
	else
		rm -f "$tmp"
		echo "   ОШИБКА: visudo забраковал правило, файл не установлен" >&2
	fi
fi

echo "== 6/6 сканер отпечатков в запросе пароля sudo"
if [ "${SKIP_PAM_FIX:-0}" = "1" ]; then
	echo "   пропущено (SKIP_PAM_FIX=1)"
elif [ ! -r "$PAM_SUDO" ]; then
	echo "   нет доступа к $PAM_SUDO, шаг пропущен"
elif ! grep -q 'pam_fprintd' "$PAM_SUDO" 2>/dev/null; then
	echo "   не требуется: в $PAM_SUDO нет pam_fprintd"
elif lsusb 2>/dev/null | grep -qiE 'fingerprint|biometric|goodix|validity'; then
	echo "   найден сканер отпечатков - строку не трогаю (чтобы не сломать вход по пальцу)"
else
	cp -a "$PAM_SUDO" "$BACKUP/pam.d-sudo.bak" || die "не удалось сохранить копию $PAM_SUDO"
	python3 - "$PAM_SUDO" <<'PY'
import sys
p = sys.argv[1]
src = open(p, encoding='utf-8').read().splitlines(True)
out = []
changed = 0
for line in src:
    s = line.strip()
    if s.startswith('auth') and 'pam_fprintd' in s:
        out.append('#' + line)
        changed += 1
    else:
        out.append(line)
if changed:
    open(p, 'w', encoding='utf-8').writelines(out)
print('   отключено строк сканера: %d' % changed)
PY
	if grep -q 'system-auth' "$PAM_SUDO" 2>/dev/null; then
		echo "   откат: sudo cp $BACKUP/pam.d-sudo.bak $PAM_SUDO"
	else
		cp -a "$BACKUP/pam.d-sudo.bak" "$PAM_SUDO" \
			|| die "испортил $PAM_SUDO и не смог вернуть копию: cp $BACKUP/pam.d-sudo.bak $PAM_SUDO"
		echo "   ОШИБКА: файл вышел подозрительным, вернул копию" >&2
	fi
fi

echo
echo "== проверка"
"$LIBEXEC/zapretctl" env || echo "   предупреждение: проверка env не прошла" >&2
echo
echo "готово. Дальше от обычного пользователя:"
echo "  bash install-shortcut.sh     - ярлык в меню и на рабочем столе"
echo "  bash run-gui.sh              - запуск без установки ярлыка"
echo
echo "юниты zapret2 не изменялись:"
systemctl is-active zapret2 2>/dev/null | sed 's/^/  zapret2: /'
echo
echo "если нужно всё вернуть: sudo bash uninstall.sh --root  (правило sudo и хелпер)"
