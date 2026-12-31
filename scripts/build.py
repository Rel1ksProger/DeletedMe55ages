# -*- coding: utf-8 -*-
"""Сборка DeletedMessages.plugin из src/deletedmessages.py.

Плагин написан на Python и распространяется одним файлом с расширением
.plugin (внутри — обычный Python-скрипт с метаданными __id__/__name__/...).
Скрипт проверяет синтаксис, метаданные и отсутствие BOM в результате.
"""

import hashlib
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src", "deletedmessages.py")
OUT = os.path.join(ROOT, "dist", "DeletedMessages.plugin")

REQUIRED_META = {
    "__id__": "deletedmessages",
    "__name__": "DeletedMessages",
    "__author__": "Rel1ksProger, DeepSeek V4.1 Flash",
    "__version__": "1.1.0",
    "__app_version__": ">=13.5.0",
    "__sdk_version__": ">=1.4.7.2",
}


def _strip_bom(data: bytes) -> bytes:
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:]
    return data


def _check_metadata(source: str) -> None:
    for key, expected in REQUIRED_META.items():
        match = re.search(rf'^{re.escape(key)}\s*=\s*["\']([^"\']+)["\']', source, re.MULTILINE)
        if not match:
            raise SystemExit(f"Не найдено обязательное поле метаданных: {key}")
        actual = match.group(1)
        if actual != expected:
            raise SystemExit(f"Неожиданное значение {key}: {actual!r}, ожидалось {expected!r}")
    if "class DeletedMessagesPlugin(BasePlugin)" not in source:
        raise SystemExit("Не найден класс DeletedMessagesPlugin(BasePlugin)")
    if "__pycache__" in source:
        raise SystemExit("В исходнике найдено подозрительное __pycache__")


def main() -> int:
    if not os.path.isfile(SRC):
        print(f"Не найден исходник: {SRC}", file=sys.stderr)
        return 1
    with open(SRC, "rb") as f:
        raw = f.read()
    source = _strip_bom(raw).decode("utf-8")
    # Проверка синтаксиса без исполнения кода (SDK-модули на ПК недоступны).
    try:
        compile(source, SRC, "exec")
    except SyntaxError as e:
        print(f"Синтаксическая ошибка: {e}", file=sys.stderr)
        return 1
    _check_metadata(source)
    out_bytes = source.encode("utf-8")
    if out_bytes.startswith(b"\xef\xbb\xbf"):
        print("BOM в собранном файле недопустим", file=sys.stderr)
        return 1
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "wb") as f:
        f.write(out_bytes)
    digest = hashlib.sha256(out_bytes).hexdigest()
    print(f"Собрано: {OUT}")
    print(f"Размер: {len(out_bytes)} байт")
    print(f"SHA-256: {digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
