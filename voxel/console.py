"""Внутриигровая консоль: буфер логов, команды, подключение к logging."""
import logging
import os
import re
import sys
import time
import threading
from collections import deque

from .config import LOG_PATH

LOG = logging.getLogger("pyvoxel")
CHAT = 25                                         # сообщения чата (между INFO и WARNING)
logging.addLevelName(CHAT, "CHAT")


class Console:
    def __init__(self, maxlines=400):
        self.lines = deque(maxlen=maxlines)          # (время, уровень, текст)
        self.commands = {}                            # имя -> (функция(args), справка)
        self.history, self.hist_i = [], 0
        self.input = ""
        self.scroll = 0
        self._lock = threading.Lock()

    def add(self, level, text, t=None):
        with self._lock:
            for part in str(text).splitlines() or [""]:
                self.lines.append((t or time.time(), level, part))
        self.scroll = 0 if self.scroll == 0 else self.scroll + 1

    def recent(self, max_age=6.0, limit=6):
        now = time.time()
        with self._lock:
            items = [l for l in self.lines if now - l[0] < max_age and l[1] != "DEBUG"]
        return items[-limit:]

    def register(self, name, fn, help_text=""):
        self.commands[name] = (fn, help_text)

    def execute(self, line):
        line = line.strip().lstrip("/")
        if not line:
            return
        LOG.info("> %s", line)
        if not self.history or self.history[-1] != line:
            self.history.append(line)
        self.hist_i = len(self.history)
        if len(line) > 200:
            LOG.warning("Команда слишком длинная (лимит 200 символов)")
            return
        # Поддерживаем кавычки в путях Windows: shlex в POSIX-режиме съедает \\ из C:\Users.
        parts = re.findall(r'"[^"]*"|\S+', line)
        parts = [part[1:-1] if len(part) >= 2 and part[0] == part[-1] == '"' else part
                 for part in parts]
        if not parts:
            return
        if len(parts) > 33:
            LOG.warning("Слишком много аргументов команды")
            return
        cmd = self.commands.get(parts[0].lower())
        if cmd is None:
            LOG.warning("Неизвестная команда «%s». Введите help.", parts[0])
            return
        started = time.perf_counter()
        try:
            cmd[0](parts[1:])
        except Exception as e:                        # неверная команда не должна ронять игру
            LOG.error("Ошибка команды: %s: %s", type(e).__name__, e)
        finally:
            elapsed = time.perf_counter() - started
            if elapsed > 0.35:
                LOG.warning("Команда %s заняла %.0f мс", parts[0], elapsed * 1000)

    def history_move(self, d):
        if not self.history:
            return
        self.hist_i = max(0, min(len(self.history), self.hist_i + d))
        self.input = self.history[self.hist_i] if self.hist_i < len(self.history) else ""


class _Handler(logging.Handler):
    def __init__(self, console):
        super().__init__()
        self.console = console

    def emit(self, record):
        try:
            self.console.add(record.levelname, record.getMessage(), record.created)
        except Exception:
            pass


def setup_logging(console: Console):
    LOG.setLevel(logging.DEBUG)
    LOG.handlers.clear()
    LOG.propagate = False
    h = _Handler(console)
    h.setLevel(logging.INFO)
    LOG.addHandler(h)
    LOG.console_handler = h
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%H:%M:%S")
    try:
        os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
        fh = logging.FileHandler(LOG_PATH, "w", encoding="utf-8")
        fh.setFormatter(fmt)
        LOG.addHandler(fh)
    except OSError:
        pass
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    LOG.addHandler(sh)

    def hook(et, ev, tb):                              # любые необработанные ошибки — в консоль и файл
        LOG.error("Необработанная ошибка", exc_info=(et, ev, tb))
    sys.excepthook = hook
    threading.excepthook = lambda a: LOG.error("Ошибка в потоке %s", a.thread.name if a.thread else "?",
                                               exc_info=(a.exc_type, a.exc_value, a.exc_traceback))
