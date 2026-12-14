#!/usr/bin/env python3
"""Точка входа Zapret2 Control."""
import sys

try:
    from zapretgui.app import main
except ImportError as e:
    sys.stderr.write(
        "Не удалось загрузить графический интерфейс: %s\n"
        "Проверь, что установлен PySide6: python3 -c 'import PySide6'\n" % e)
    raise SystemExit(1)

if __name__ == "__main__":
    sys.exit(main())
