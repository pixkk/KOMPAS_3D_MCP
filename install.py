"""Installer for the KOMPAS-3D MCP server.

    python install.py                 interactive
    python install.py --kompas "D:\\Program Files\\ASCON\\KOMPAS-3D"     give the KOMPAS folder up front
    python install.py --register claude-code|claude-desktop|none --yes   non-interactive

Steps: check Windows/Python -> locate KOMPAS (asks you when it cannot find it) -> install Python dependencies ->
self-check -> register the server in Claude Code / Claude Desktop.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from kompas_mcp import locate  # noqa: E402  (stdlib only)

NAME = "kompas3d"
LAUNCHER = os.path.join(HERE, "run_server.py")


def say(msg=""):
    print(msg, flush=True)


def ask(prompt: str, default: str = "") -> str:
    if not sys.stdin:
        return default
    try:
        v = input(prompt).strip()
    except EOFError:
        return default
    return v or default


def yes(prompt: str, default: bool, assume_yes: bool) -> bool:
    if assume_yes:
        return default
    d = "Д/н" if default else "д/Н"
    a = ask(f"{prompt} [{d}]: ").lower()
    if not a:
        return default
    return a[0] in ("д", "y")


# ---------------------------------------------------------------- 1. system
def check_system():
    say("[1/5] Проверка системы")
    if platform.system() != "Windows":
        sys.exit("  ОШИБКА: КОМПАС-3D и его COM-интерфейс есть только в Windows.")
    if sys.version_info < (3, 10):
        sys.exit(f"  ОШИБКА: нужен Python 3.10 или новее (сейчас {platform.python_version()}). "
                 "Скачайте с https://www.python.org/downloads/ и поставьте галочку «Add python.exe to PATH».")
    if platform.architecture()[0] != "64bit":
        say("  Внимание: Python 32-битный; КОМПАС-3D 64-битный, с ним лучше 64-битный Python.")
    say(f"  Python {platform.python_version()} ({sys.executable}) - ок")


# ---------------------------------------------------------------- 2. KOMPAS
def describe(bin_dir: str) -> str:
    root = os.path.dirname(bin_dir)
    return f"{root}  (Bin: {bin_dir})"


def choose_kompas(args) -> str:
    say("\n[2/5] Поиск КОМПАС-3D")
    if args.kompas:
        b = locate.normalize(args.kompas)
        if not b:
            sys.exit(f"  ОШИБКА: в «{args.kompas}» не найден КОМПАС (нужна папка Bin с файлом kAPI7.tlb).")
        return b
    found = [] if args.no_detect else locate.find_all()
    if len(found) == 1:
        say(f"  Найден: {describe(found[0])}")
        if yes("  Использовать эту установку?", True, args.yes):
            return found[0]
        found = []
    elif len(found) > 1:
        say("  Найдено несколько установок КОМПАС:")
        for i, f in enumerate(found, 1):
            say(f"    {i}. {describe(f)}")
        n = ask(f"  Номер установки (1-{len(found)}) или Enter для первой: ", "1")
        if n.isdigit() and 1 <= int(n) <= len(found):
            return found[int(n) - 1]
        return found[0]
    else:
        say("  Автоматически КОМПАС-3D найти не удалось (реестр и стандартные папки проверены).")
    if args.yes:
        sys.exit("  Укажите путь параметром: python install.py --kompas \"<папка КОМПАС>\"")
    say("  Укажите папку, куда установлен КОМПАС-3D. Подойдёт корневая папка (например")
    say("  C:\\Program Files\\ASCON\\KOMPAS-3D v22) или её подпапка Bin; в Bin лежит файл KOMPAS.exe.")
    say("  (Пустой ввод - отмена. Подсказка: ярлык КОМПАС -> ПКМ -> «Расположение файла».)")
    while True:
        p = ask("  Путь к КОМПАС: ")
        if not p:
            sys.exit("  Установка отменена: без пути к КОМПАС сервер работать не будет.")
        b = locate.normalize(p)
        if b:
            say(f"  Принято: {describe(b)}")
            return b
        say("  В этой папке КОМПАС не найден (нет Bin\\kAPI7.tlb). Проверьте путь и повторите.")


# ---------------------------------------------------------------- 3. deps
def install_deps(args):
    say("\n[3/5] Python-зависимости")
    if args.no_pip:
        say("  пропущено (--no-pip)")
        return
    req = os.path.join(HERE, "requirements.txt")
    r = subprocess.run([sys.executable, "-m", "pip", "install", "-r", req])
    if r.returncode != 0:
        sys.exit("  ОШИБКА: pip не смог установить зависимости (см. сообщения выше).")


# ---------------------------------------------------------------- 4. self-check
def self_check(bin_dir: str):
    say("\n[4/5] Самопроверка")
    os.environ["KOMPAS_BIN"] = bin_dir
    code = (
        "import sys, pythoncom, os\n"
        "sys.path.insert(0, %r)\n"
        "from kompas_mcp import server\n"
        "tl = pythoncom.LoadTypeLib(os.path.join(%r, 'kAPI7.tlb'))\n"
        "print('tools', len(server.TOOLS), 'typelib types', tl.GetTypeInfoCount())\n"
    ) % (HERE, bin_dir)
    r = subprocess.run([sys.executable, "-W", "ignore", "-c", code], capture_output=True, text=True,
                       env={**os.environ, "KOMPAS_BIN": bin_dir})
    if r.returncode != 0:
        say("  ОШИБКА самопроверки:")
        say("  " + (r.stderr or r.stdout).strip().replace("\n", "\n  ")[-1500:])
        sys.exit(1)
    say("  " + r.stdout.strip() + " - ок")


# ---------------------------------------------------------------- 5. register
def server_entry() -> dict:
    return {"command": sys.executable, "args": [LAUNCHER]}


def register_claude_code(assume_yes: bool):
    claude = shutil.which("claude")
    if not claude:
        say("  Команда `claude` не найдена в PATH (Claude Code не установлен?).")
        say("  Когда установите, выполните:")
        say(f'    claude mcp add --scope user {NAME} -- "{sys.executable}" "{LAUNCHER}"')
        return
    subprocess.run([claude, "mcp", "remove", "--scope", "user", NAME], capture_output=True)
    r = subprocess.run([claude, "mcp", "add", "--scope", "user", NAME, "--", sys.executable, LAUNCHER],
                       capture_output=True, text=True)
    say("  " + ((r.stdout + r.stderr).strip() or "готово") + ("" if r.returncode == 0 else "  <- ОШИБКА"))


def register_claude_desktop():
    base = os.environ.get("APPDATA")
    if not base:
        say("  Не найден %APPDATA%.")
        return
    path = os.path.join(base, "Claude", "claude_desktop_config.json")
    cfg = {}
    if os.path.exists(path):
        shutil.copy2(path, path + ".bak")
        try:
            with open(path, encoding="utf-8") as f:
                cfg = json.load(f)
        except ValueError:
            sys.exit(f"  Файл {path} повреждён (не JSON). Копия сохранена как .bak, исправьте вручную.")
    cfg.setdefault("mcpServers", {})[NAME] = server_entry()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    say(f"  Записано в {path} (прежняя копия: .bak). Перезапустите Claude Desktop.")


def register(args):
    say("\n[5/5] Подключение к Claude")
    mode = args.register
    if mode == "ask":
        if args.yes:
            mode = "none"
        else:
            say("  Куда подключить сервер?")
            say("    1. Claude Code (для всех проектов пользователя)")
            say("    2. Claude Desktop")
            say("    3. Никуда, только показать настройку")
            mode = {"1": "claude-code", "2": "claude-desktop"}.get(ask("  Выбор [1/2/3]: ", "3"), "none")
    if mode == "claude-code":
        register_claude_code(args.yes)
    elif mode == "claude-desktop":
        register_claude_desktop()
    else:
        say("  Ручная настройка: добавьте в конфиг MCP-клиента:")
        say(json.dumps({"mcpServers": {NAME: server_entry()}}, ensure_ascii=False, indent=2))


def main():
    ap = argparse.ArgumentParser(description="Установка KOMPAS-3D MCP")
    ap.add_argument("--kompas", help="папка установки КОМПАС (корень или Bin)")
    ap.add_argument("--register", choices=["ask", "claude-code", "claude-desktop", "none"], default="ask")
    ap.add_argument("--no-pip", action="store_true", help="не ставить Python-зависимости")
    ap.add_argument("--no-detect", action="store_true", help="не искать КОМПАС автоматически (спросить путь)")
    ap.add_argument("--yes", action="store_true", help="без вопросов (значения по умолчанию)")
    args = ap.parse_args()

    say("=== Установка KOMPAS-3D MCP ===")
    check_system()
    bin_dir = choose_kompas(args)
    cfg = locate.save_config(bin_dir)
    say(f"  Путь сохранён: {cfg}")
    install_deps(args)
    self_check(bin_dir)
    register(args)
    say("\nГотово. Запустите КОМПАС-3D не обязательно: сервер сам запустит или подключится к нему при первом вызове.")
    say("Проверка в Claude: попросите «подключись к КОМПАС и покажи состояние» (инструмент kompas_connect).")


if __name__ == "__main__":
    main()
