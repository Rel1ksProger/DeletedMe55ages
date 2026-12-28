# -*- coding: utf-8 -*-
"""Поиск и удаление UTF-8 BOM в текстовых файлах репозитория.

Использование:
    python scripts/strip_bom.py --check   # только проверить (код возврата 1, если BOM есть)
    python scripts/strip_bom.py --fix     # удалить BOM из найденных файлов
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEXT_EXTENSIONS = {
    ".py", ".md", ".txt", ".json", ".yml", ".yaml", ".toml", ".ini", ".cfg",
    ".plugin", ".gitignore", ".gitattributes", ".editorconfig",
}
SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules", ".idea"}


def iter_text_files(root):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            path = os.path.join(dirpath, name)
            ext = os.path.splitext(name)[1].lower()
            if ext in TEXT_EXTENSIONS or name in {".gitignore", ".gitattributes", "LICENSE", "README"}:
                yield path


def has_bom(path):
    try:
        with open(path, "rb") as f:
            return f.read(3) == b"\xef\xbb\xbf"
    except OSError:
        return False


def strip_bom(path):
    with open(path, "rb") as f:
        data = f.read()
    if data.startswith(b"\xef\xbb\xbf"):
        with open(path, "wb") as f:
            f.write(data[3:])
        return True
    return False


def main(argv):
    mode = "--fix" if "--fix" in argv else "--check"
    found = []
    for path in sorted(iter_text_files(ROOT)):
        if has_bom(path):
            found.append(path)
            if mode == "--fix":
                strip_bom(path)
                print(f"BOM удалён: {os.path.relpath(path, ROOT)}")
    if mode == "--check":
        if found:
            print("Найден UTF-8 BOM в файлах:")
            for path in found:
                print(" -", os.path.relpath(path, ROOT))
            print("Запустите: python scripts/strip_bom.py --fix")
            return 1
        print("BOM не найден — все текстовые файлы в UTF-8 без BOM.")
        return 0
    if not found:
        print("BOM не найден — чистить нечего.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
