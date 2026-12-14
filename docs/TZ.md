# ТЗ (промпт) для ИИ: графическое приложение для zapret2 на Python

Скопируй весь текст ниже в свою модель целиком, не сокращая. Это задание на разработку,
а не вопрос. Модель должна работать по нему пошагово и проверять результат на живой системе.

---

## РОЛЬ И ЗАДАЧА

Ты — senior Python/Qt разработчик и одновременно системный инженер Linux. Нужно спроектировать
и написать настольное приложение **«Zapret2 Control»** на Python, которое управляет
zapret2 (nfqws2 + nftables) на конкретном ПК и полностью покрывает его возможности,
включая автоматизацию (автопилот и автоподбор стратегий).

Приложение не должно ломать уже настроенный рабочий доступ к YouTube/Discord. Сломанный
доступ = провал задания. Любое изменение конфигурации обязано быть обратимым одной кнопкой.

## ЦЕЛЕВАЯ СИСТЕМА (факты, проверяй, но не выдумывай новые пути)

- ОС: CachyOS (Arch Linux), ядро 7.x, Wayland, оконный менеджер niri.
- Python 3.14, уже установлены PySide6, PyQt6, tkinter, gi. Основной стек — **PySide6 (Qt6)**.
- Пользователь: обычный (не root). Все привилегированные действия — только через pkexec
  или sudo-askpass. GUI никогда не запускается от root.
- zapret2 установлен в **/opt/zapret2**:
  - `config` — главный конфиг (shell-переменные, ~150 строк, с комментариями и порядком, которые НЕЛЬЗЯ терять);
  - `nfq2/nfqws2` — бинарник демона (НЕ /opt/zapret2/nfqws2);
  - `init.d/sysv/zapret2` — sysv-скрипт: start|stop|restart|status; `init.d/sysv/functions` — там собираются LUAOPT и NFQWS2_OPT_BASE;
  - `lua/zapret-lib.lua`, `lua/zapret-antidpi.lua`, `lua/zapret-auto.lua` — движок десинка и автоматики;
  - `common/nft.sh` — генерация правил nftables;
  - `hostlists/*.txt`, `ipset/*` — списки доменов и IP;
  - `blockcheck2.sh` и `blockcheck2.d/` — штатный подбор стратегий;
  - `autopilot/{autopilot.sh,targets.conf}` — мой watchdog-скрипт (смотреть, читать, не переписывать формат);
  - `config.bak-*` — история бэкапов, `config.working`, `config.noautotune` — снимки.
- systemd:
  - `zapret2.service` (sysv-бэкенд, Type=forking);
  - `zapret-autopilot.timer` (OnBootSec=3min, OnUnitActiveSec=10min) + `zapret-autopilot.service`.
- Состояние и логи автоматики: `/var/lib/zapret-autopilot/status.txt`, `/var/log/zapret-autopilot.log`.
- Ключевые параметры конфига, которые нужно показывать в UI: `FWTYPE`, `NFQWS2_ENABLE`,
  `NFQWS2_PORTS_TCP` (80,443,2083,2087,2096,8443), `NFQWS2_PORTS_UDP` (443,50000-50100,19294-19344),
  `MODE_FILTER=autohostlist`, `TCP_PKT_OUT/IN`, `UDP_PKT_OUT/IN`, `DESYNC_MARK`, `QNUM`, `DISABLE_IPV6`,
  и главное — `NFQWS2_OPT` со списком профилей `--new`.
- nftables: таблица `inet zapret2`, цепочки postrouting/postnat/prerouting/prenat,
  очередь `num 300` + connmark. Проверка живости: наличие цепочки postnat.

## ЧТО ПРИЛОЖЕНИЕ ОБЯЗАНО УМЕТЬ (полный паритет с CLI)

1. **Сервис**: start / stop / restart / status / enable / disable, uptime, PID, версия nfqws2,
   число профилей и правил, текущее состояние таймера автопилота.
2. **Конфиг**: просмотр с подсветкой и номерами строк; правка с **сохранением комментариев,
   пустых строк и порядка**; поиск по параметрам; diff-предпросмотр; атомарная запись
   (tmp + `os.replace`); бэкап `config.bak-<timestamp>` перед каждой записью; список бэкапов и откат.
3. **Профили десинка (`--new`)**: визуальный редактор. Для каждого профиля: имя, фильтры
   (`--filter-tcp`, `--filter-udp`, `--filter-l7`), `--hostlist`/`--hostlist-exclude`,
   `--payload`, набор `--lua-desync` (функция + аргументы). Справочник функций
   (fake, multisplit, multidisorder, hostfakesplit, fakedsplit, fakeddisorder, tcpseg, oob,
   syndata, rst, synack_split, wsize, udplen, http_*, tls_client_hello_clone, drop, send, pktmod)
   и fooling-параметров (ip_ttl, ip_autottl, tcp_seq, tcp_ack, tcp_ts, tcp_md5, badsum, repeats,
   fool, ip_id, ipfrag*). Для профилей с `--lua-desync=circular` — обязательные поля
   `strategy=1..N` без пропусков и предупреждение, что `circular` требует connmark/conntrack.
4. **Hostlists / ipset**: CRUD доменов, импорт/экспорт, включение списка целиком, поиск,
   счётчики; отдельная вкладка autohostlist (`ipset/zapret-hosts-auto.txt`): показать добавленные
   автоматически, «закрепить» (перенести в user-список) и «забыть» (удалить), плюс исключения.
5. **Автоподбор стратегий**: кнопка включить/выключить (вызывает `enable-autotune.sh` /
   `disable-autotune.sh`), показ LADDER_AUTO (нумерованный список стратегий с человекочитаемым
   описанием), текущая стратегия на каждый хост из `journalctl -u zapret2 | grep circular`,
   ручной выбор стартовой стратегии, статус «есть ли снимок config.noautotune».
6. **Автопилот (watchdog)**: статус таймера (next/last run), разбор `status.txt` по целям
   (host|ip|port|класс baseline/required/info), редактор `targets.conf`, кнопка «проверить
   сейчас» (dry-run + реальный прогон), счётчик перезапусков (не более 4/час), последний вердикт
   (ok / offline / broken), лог-вьюер `/var/log/zapret-autopilot.log`.
7. **Диагностика**: проверка nftables-таблицы и conntrack, счётчики из `/proc/net/snmp`
   (UdpInErrors, IpInDiscards), HTTPS-пробы по списку целей с таймаутом, ping, TLS-handshake,
   трактовка кодов (`000` = нет соединения, любой реальный HTTP-код = доступ есть),
   экспорт отчёта в файл.
8. **Безопасное применение изменений (ядро приложения)**: бэкап → **dry-run** →
   запись → restart → `sleep 6` → health-probe обязательных целей → при провале автоматический
   откат + повторный restart + запись в лог. Dry-run выполняется строго так:
   `/opt/zapret2/nfq2/nfqws2 --dry-run --qnum=300 --in-range=-s34228 <итоговые опции>`,
   успех — только если в выводе есть строка `command line parameters verified`
   (и желательно `we have N user defined desync profile(s)`). Иначе приложение **отказывается**
   применять конфиг и показывает хвост вывода.
9. **Логи**: `journalctl -u zapret2 -f`, фильтр по `circular`/`error`, лог автопилота,
   экспорт, открытие в текстовом редакторе.
10. **Настройки приложения**: путь к конфигу, таймауты проб, тема, «опасная зона»
    (правка DESYNC_MARK/QNUM/FWTYPE — только с явным предупреждением, что это ломает nftables).
11. **Опционально**: иконка в трее (StatusNotifier/AppIndicator под Wayland) со статусом
    и быстрым вкл/выкл; уведомления при broken/offline.

## АРХИТЕКТУРНЫЕ ТРЕБОВАНИЯ

- Два слоя: **GUI без привилегий** + узкий **root-хелпер** `zapretctl`
  (в `/usr/local/libexec/zapret-gui/`), который принимает только фиксированные подкоманды и
  обменивается JSON через stdout. Никакого `shell=True`, никаких «выполнить произвольную строку».
  Подкоманды минимум: `status`, `svc <start|stop|restart|enable|disable>`, `backup`,
  `list-backups`, `dry-run <file>`, `apply <file>`, `rollback <bakfile>`, `probe <host:port>`,
  `autopilot-check`, `autotune <on|off>`, `logs <n>`.
- Парсер конфига — **round-trip**: чтение → запись без изменений даёт пустой diff.
  Правки — точечные, по строкам, а не «пересборка файла из dict».
- Атомарность и блокировки: `fcntl` lock на конфиг, запись во временный файл в том же каталоге.
- Приложение пишет свой лог в `~/.local/state/zapret2-gui/app.log` с ротацией.
- Интерфейс на русском, код и идентификаторы — на английском.

## ПЛАН РАБОТЫ (выполняй по шагам, после каждого — проверка)

1. **Разведка**: прочитай `/opt/zapret2/config`, `init.d/sysv/functions`,
   `common/nft.sh`, `lua/zapret-auto.lua`, `autopilot/autopilot.sh`, `blockcheck2.sh`.
   Выпиши реальные имена переменных и путей, используй только их.
2. Скелет проекта + парсер конфига с тестом round-trip на копии живого конфига.
3. Root-хелпер с подкомандами и жёсткой валидацией аргументов.
4. UI: вкладки «Сервис», «Профили», «Hostlists», «Автопилот», «Автоподбор», «Диагностика», «Логи».
5. Проверка на живой системе: dry-run, применение, health-probe, откат, повторный запуск автопилота.
6. Упаковка: `install.sh` (копирует хелпер, ставит polkit-политику, `.desktop`, иконку),
   `README.md` с командами проверки, PKGBUILD по желанию.

## КРИТЕРИИ ПРИЁМКИ (проверяемые, не декларативные)

- config → сохранить без правок → `diff` пустой.
- Конфиг с заведомо неверным `--lua-desync` (например, несуществующая функция) **не применяется**:
  dry-run не выдал `command line parameters verified`, приложение показало причину.
- Применение конфига с рабочей стратегией: сервис `active`, `www.youtube.com` и `discord.com`
  отвечают HTTP-кодом, откат не потребовался.
- Применение заведомо ломающей опции: автоматический откат за ≤ 30 секунд, сервис снова active,
  в логе запись об откате.
- Статус автопилота в UI совпадает с `systemctl is-active zapret-autopilot.timer` и с `status.txt`.
- Включение автоподбора создаёт `/opt/zapret2/config.noautotune`, выключение возвращает прежний конфиг.
- Все разрушительные действия — только после диалога с показом diff.

## ЗАПРЕТЫ

- Не менять `FWTYPE`, `QNUM`, `DESYNC_MARK`, `DESYNC_MARK_POSTNAT` по умолчанию: это ломает
  связку с nftables и ломает уже работающий доступ.
- Не «улучшать» рабочие профили YouTube и Discord, не менять их без прямого запроса пользователя.
- Не трогать niri, DSH-интерфейс и другие сервисы.
- Не добавлять телеметрию и любые исходящие соединения, кроме явных проб доступности.
- Не хранить пароли и ключи. Не открывать порты.
- Не запускать GUI от root и не требовать root постоянно: только по нажатию конкретной кнопки.

## ЧТО ДОЛЖНО БЫТЬ В ОТВЕТЕ МОДЕЛИ

Дерево файлов проекта, полный код ключевых модулей (парсер конфига, хелпер, apply-сценарий),
`install.sh`, пример `.desktop`, README с командами проверки и разделом «что делать, если
что-то пошло не так». Если чего-то не хватает для решения — задай вопросы, но сначала
прочитай перечисленные файлы на диске.
