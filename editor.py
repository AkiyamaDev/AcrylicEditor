#!/usr/bin/env python3
"""Acrylic Editor — редактор интерфейса и 3D-моделей в стиле Unity (Tkinter + Pillow).

Панели: Hierarchy · Scene/Game/Models · Inspector · Project (файлы папки движка) · Console.
Правит layouts/ui.json и layouts/models.json; запущенная игра подхватывает изменения сама (~0.4 с).
Кнопка ▶ (Ctrl+P) запускает игру в режиме предпросмотра: плоский мир, выбранная сцена показывается в игре,
а снимок мира служит фоном в окне Scene. Горячие клавиши — F1."""
import copy
import json
import math
import os
import queue
import shutil
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox, ttk

from PIL import Image, ImageTk

import editor_core as C
from editor_core import ROOT, DW, DH, D

# ---------------------------------------------------------------- тема
BG0, BG1, BG2, BG3, HOVER = "#1b1b1b", "#282828", "#383838", "#464646", "#585858"
FG, FG2, ACCENT, LINE = "#d2d2d2", "#8c8c8c", "#2c5d87", "#111111"

HELP = """ИНСТРУМЕНТЫ     Q — рука (панорама)   W — перемещение   R / T — Rect (размер)
ВИД             колесо — зум   СКМ / ПКМ / Alt+ЛКМ / Space+ЛКМ — панорама   F — показать выбранное
                Ctrl+0 — весь экран   G — сетка и привязка   Ctrl при перетаскивании — инвертирует привязку
ПРАВКА          Ctrl+Z — отмена   Ctrl+Y / Ctrl+Shift+Z — повтор   Ctrl+D — дубликат
                Ctrl+C / Ctrl+X / Ctrl+V — копировать / вырезать / вставить   Delete — удалить   Ctrl+A — выделить всё
ОБЪЕКТЫ         Ctrl+Shift+N — новая кнопка   F2 — переименовать   H — показать/скрыть
                Ctrl+↑ / Ctrl+↓ — порядок отрисовки   стрелки — сдвиг на 1 px (Shift — 10 px)   Esc — снять выделение
                Shift/Ctrl + клик — добавить в выделение   рамка мышью по пустому месту — выделить несколько
СЦЕНЫ           Ctrl+PgUp / Ctrl+PgDn — предыдущая / следующая сцена
ПАНЕЛИ          Ctrl+1 Scene · Ctrl+2 Game · Ctrl+3 Models · Ctrl+4 Inspector · Ctrl+5 Hierarchy · Ctrl+6 Project · Ctrl+7 Console
ФАЙЛ / ИГРА     Ctrl+S — сохранить   Ctrl+P или F5 — запустить/остановить игру   F8 (в игре) — захватить/отпустить мышь
                F1 — эта справка   F11 — полный экран
Раскладка клавиатуры (RU/EN) не важна."""

RU = {}
for _ru, _en in (("йцукенгшщз", "qwertyuiop"), ("фывапролд", "asdfghjkl"), ("ячсмить", "zxcvbnm")):
    RU.update(zip(_ru, _en))

# key: (подпись, тип, варианты)
PROPS = {
    "id": ("ID", "id", None), "type": ("Тип", "combo", D.TYPES), "anchor": ("Якорь", "combo", ("tl", "t", "tr", "l", "c", "r", "bl", "b", "br")),
    "x": ("X", "int", None), "y": ("Y", "int", None), "w": ("Ширина", "int", None), "h": ("Высота", "int", None),
    "text": ("Текст", "str", None), "size": ("Размер шрифта", "int", None), "align": ("Выравнивание", "combo", ("left", "center", "right")),
    "bold": ("Жирный", "bool", None), "action": ("Действие", "combo_edit", D.ACTIONS),
    "skin": ("Текстура кнопки", "combo", ("auto", "normal", "large", "small", "square", "none")),
    "active": ("Подсветка если", "str", None), "accent": ("Акцент", "bool", None),
    "bind": ("Привязка", "combo_edit", D.BINDS + D.PROGRESS_BINDS), "hint": ("Подсказка в поле", "str", None),
    "source": ("Источник", "combo", D.LIST_SOURCES + D.GRID_SOURCES + D.LOG_SOURCES),
    "row_h": ("Высота строки", "int", None), "gap": ("Промежуток", "int", None), "cell": ("Размер ячейки", "int", None),
    "cell_h": ("Высота ячейки", "int", None), "cols": ("Столбцов", "int", None), "rows": ("Строк", "int", None),
    "empty_text": ("Текст «пусто»", "str", None), "empty_hint": ("Подсказка «пусто»", "str", None), "box": ("Фон списка", "bool", None),
    "alpha": ("Alpha 0-255", "alpha", None),
    "visible": ("Видим", "bool", None), "stretch": ("На весь экран", "bool", None),
    "mode": ("Режим игры", "combo", D.MODES), "states": ("Состояния (через запятую)", "list", None),
    "show_if": ("Показать если", "str", None),
    "parent": ("Родитель (Parent)", "combo_edit", ()), "src": ("Картинка (файл)", "combo_edit", ()),
    "fit": ("Масштабирование", "combo", D.FIT_MODES), "border_w": ("Толщина рамки", "int", None),
    "row_skin": ("Строки списка", "combo", ("tex", "none")),
}
COMMON = ("id", "parent", "type", "anchor", "x", "y", "w", "h")
TYPE_PROPS = {
    "button": ("text", "size", "action", "skin", "border_w", "active", "accent"), "label": ("text", "size", "align", "bold"),
    "panel": ("border_w",), "rect": ("alpha",), "field": ("bind", "hint"), "input": ("bind", "size"),
    "image": ("src", "fit", "alpha"),
    "list": ("source", "row_h", "gap", "size", "row_skin", "empty_text", "empty_hint", "box"),
    "grid": ("source", "cell", "cell_h", "gap", "cols"), "hotbar": (), "health": (), "crosshair": ("alpha",),
    "progress": ("bind",), "log": ("source", "rows"), "itemname": (), "hudlines": ("size", "alpha"), "skinpreview": (),
}
TAIL = ("visible", "stretch", "mode", "states", "show_if")
# какие цвета можно менять у каждого типа: (ключ в ui.json, подпись)
COLORS = {
    "label": (("color", "Цвет текста"),),
    "rect": (("color", "Цвет"), ("color2", "Цвет 2 (градиент)")),
    "image": (("color", "Оттенок (tint)"),),
    "panel": (("bg", "Фон"), ("border", "Рамка")),
    "button": (("color", "Цвет текста"), ("bg", "Фон (skin = none)"), ("border", "Рамка (skin = none)")),
    "field": (("color", "Цвет текста"), ("bg", "Фон"), ("border", "Рамка")),
    "input": (("color", "Цвет текста"), ("bg", "Фон"), ("border", "Рамка")),
    "list": (("color", "Цвет текста"), ("bg", "Фон списка"), ("border", "Рамка списка"),
             ("row_bg", "Фон строки"), ("row_border", "Рамка строки")),
    "progress": (("color", "Цвет заполнения"), ("bg", "Фон"), ("border", "Рамка")),
    "health": (("color", "Цвет сердец"), ("bg", "Фон")),
    "crosshair": (("color", "Цвет"),), "hudlines": (("color", "Цвет текста"),), "log": (("color", "Цвет текста"),),
}
ICON_DIRS = [os.path.join(ROOT, "resource", "editor"), os.path.join(ROOT, "resources", "editor")]     # иконки и курсоры редактора
COLOR_KEYS = ("color", "color2", "bg", "border", "row_bg", "row_border")
COLOR_DEFAULT = {"color": [255, 245, 232, 255], "color2": [0, 0, 0, 0], "bg": [42, 27, 19, 245], "border": [139, 96, 64, 255],
                 "row_bg": [56, 37, 26, 255], "row_border": [139, 96, 64, 255]}
ALWAYS = ("text", "action")           # пустое значение сохраняется как ""


def setup_theme(root):
    st = ttk.Style(root)
    try:
        st.theme_use("clam")
    except tk.TclError:
        pass
    root.configure(bg=BG1)
    st.configure(".", background=BG1, foreground=FG, fieldbackground=BG2, bordercolor=LINE, darkcolor=BG1, lightcolor=BG1,
                 troughcolor=BG0, focuscolor=BG1, selectbackground=ACCENT, selectforeground="#fff", insertcolor=FG)
    st.configure("TButton", background=BG3, padding=(8, 3), borderwidth=1)
    st.map("TButton", background=[("pressed", ACCENT), ("active", HOVER)])
    st.configure("On.TButton", background=ACCENT)
    st.map("On.TButton", background=[("active", "#3a73a8")])
    st.configure("Play.TButton", background="#2f6b3a")
    st.map("Play.TButton", background=[("active", "#3c8a49")])
    st.configure("Stop.TButton", background="#7a2e2e")
    st.map("Stop.TButton", background=[("active", "#9a3a3a")])
    st.configure("TEntry", fieldbackground=BG2, padding=2)
    st.configure("TSpinbox", fieldbackground=BG2, arrowcolor=FG, background=BG3)
    st.configure("TCombobox", fieldbackground=BG2, background=BG3, arrowcolor=FG, padding=2)
    st.map("TCombobox", fieldbackground=[("readonly", BG2)], foreground=[("readonly", FG)], background=[("active", HOVER)])
    st.configure("TNotebook", background=BG0, borderwidth=0, tabmargins=(2, 2, 0, 0))
    st.configure("TNotebook.Tab", background=BG1, foreground=FG2, padding=(12, 4), borderwidth=0)
    st.map("TNotebook.Tab", background=[("selected", BG2)], foreground=[("selected", "#ffffff")])
    st.configure("Treeview", background=BG0, fieldbackground=BG0, foreground=FG, rowheight=20, borderwidth=0)
    st.map("Treeview", background=[("selected", ACCENT)], foreground=[("selected", "#ffffff")])
    st.configure("Treeview.Heading", background=BG1, foreground=FG2)
    st.configure("TScrollbar", background=BG3, troughcolor=BG0, arrowcolor=FG, bordercolor=BG0)
    st.configure("TPanedwindow", background=LINE)
    st.configure("TCheckbutton", background=BG1, foreground=FG, indicatorbackground=BG2, indicatorforeground="#fff")
    st.map("TCheckbutton", background=[("active", BG1)], indicatorbackground=[("selected", ACCENT)])
    st.configure("TLabel", background=BG1, foreground=FG)
    st.configure("Dim.TLabel", foreground=FG2)
    st.configure("Head.TLabel", background=BG2, foreground="#fff", padding=(6, 2))
    st.configure("TSeparator", background=LINE)
    st.configure("TScale", background=BG1, troughcolor=BG0)
    st.configure("TMenubutton", background=BG3, padding=(8, 3))
    root.option_add("*TCombobox*Listbox.background", BG2)
    root.option_add("*TCombobox*Listbox.foreground", FG)
    root.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
    root.option_add("*TCombobox*Listbox.selectForeground", "#fff")


def dark_titlebar(win):
    if sys.platform != "win32":
        return
    try:
        import ctypes
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
        for attr in (20, 19):
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(ctypes.c_int(1)), 4)
    except Exception:
        pass


def set_icon(win):
    """Иконка окна из resources/icon.ico (Windows — iconbitmap, иначе — через Pillow)."""
    path = os.path.join(ROOT, "resources", "icon.ico")
    try:
        if sys.platform == "win32":
            win.iconbitmap(path)
            return
    except tk.TclError:
        pass
    try:
        with Image.open(path) as im:
            im.load()
            win._icon_ref = ImageTk.PhotoImage(im.convert("RGBA").resize((64, 64)))
        win.iconphoto(True, win._icon_ref)
    except Exception:
        pass


def key_letter(e):
    if sys.platform == "win32" and 65 <= e.keycode <= 90:
        return chr(e.keycode)
    ks = e.keysym
    ch = ks if len(ks) == 1 else (e.char if e.char and e.char.isprintable() else ks)
    ch = RU.get(ch.lower(), ch)
    return ch.upper() if len(ch) == 1 else ch


def set_anchor(wd, a):
    """Меняет якорь, не сдвигая виджет визуально."""
    l, t, w, h = C.resolve(wd)
    k, v = C.anchor_k(a)
    wd["anchor"] = a
    wd["x"], wd["y"] = int(round(l + w * k - DW * k)), int(round(t + h * v - DH * v))


def default_color(w, key="color"):
    if key == "color" and w.get("type") == "image":
        return [255, 255, 255, 255]
    return list(COLOR_DEFAULT.get(key, [255, 245, 232, 255]))


class Editor(tk.Tk):
    def __init__(self):
        super().__init__()
        setup_theme(self)
        self.title("Acrylic Editor")
        self.geometry("1600x900")
        set_icon(self)
        dark_titlebar(self)
        self.doc = C.Doc()
        self.rend = C.Renderer()
        self.scene = "menu"
        self.sel = []
        self.clip = []
        self.tool, self.z, self.ox, self.oy = "W", 1.0, 40, 40
        self.drag, self.space, self.snap = None, False, True
        self.live = tk.BooleanVar(value=True)
        self.mode = tk.StringVar(value="Креатив")
        self.errors = tk.BooleanVar(value=False)
        self.proc, self.logq, self._save_job, self._redraw_job = None, queue.Queue(), None, None
        self._loading = False
        self._photo = self._gphoto = None
        self._icons, self._cur_imgs, self._mpos, self._tdrag = {}, {}, None, None
        self._mi = 0                                   # выбранный элемент во вкладке «Модели»
        self._mdrag = None
        self._bg_mt = {}
        self.yaw, self.pitch, self.mz = 0.6, 0.25, 1.0
        self.build_ui()
        self.bind_all("<Key>", self.on_key)
        self.bind_all("<KeyRelease-space>", lambda e: setattr(self, "space", False))
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.after(200, lambda: self.frame_view(True))
        self.after(300, self.pump)
        self.refresh_all()
        self.log("Acrylic Editor запущен. Папка движка: " + ROOT)

    # ------------------------------------------------------------ данные / сохранение
    def widgets(self):
        return self.doc.widgets(self.scene)

    def primary(self):
        w = self.widgets()
        return w[self.sel[-1]] if self.sel and 0 <= self.sel[-1] < len(w) else None

    def touch(self):
        self.doc.dirty = True
        self.update_title()
        if self.live.get():
            if self._save_job:
                self.after_cancel(self._save_job)
            self._save_job = self.after(150, self.save)

    def save(self):
        try:
            self.doc.save()
        except OSError as exc:
            self.log("Ошибка сохранения: %s" % exc, "err")
            return
        self.update_title()
        self.status("Сохранено: layouts/ui.json, layouts/models.json")

    def update_title(self):
        self.title("Acrylic Editor — %s%s" % (D.SCENES[self.scene], "  ●" if self.doc.dirty else ""))

    def push(self):
        self.doc.push()

    def undo(self):
        if self.doc.undo():
            self.after_history()

    def redo(self):
        if self.doc.redo():
            self.after_history()

    def after_history(self):
        n = len(self.widgets())
        self.sel = [i for i in self.sel if i < n]
        self.refresh_all()
        self.refresh_models()
        self.touch()

    # ------------------------------------------------------------ построение интерфейса
    def build_ui(self):
        self.build_menu()
        tb = ttk.Frame(self)
        tb.pack(side="top", fill="x")
        self.tool_btns = {}
        for k, name in (("Q", "Рука"), ("W", "Move"), ("R", "Rect")):
            b = ttk.Button(tb, text="%s (%s)" % (name, k), command=lambda k=k: self.set_tool(k),
                           **self.ik({"Q": "Mouse", "W": "Cursor-0", "R": "Cursor-3"}[k]))
            b.pack(side="left", padx=2, pady=3)
            self.tool_btns[k] = b
        ttk.Separator(tb, orient="vertical").pack(side="left", fill="y", padx=6)
        self.play_btn = ttk.Button(tb, text="Играть (Ctrl+P)", style="Play.TButton", command=self.play, **self.ik("Play"))
        self.play_btn.pack(side="left", padx=2)
        ttk.Button(tb, text="Фон из игры", command=self.capture_bg, **self.ik("Redo")).pack(side="left", padx=2)
        ttk.Separator(tb, orient="vertical").pack(side="left", fill="y", padx=6)
        self.scene_cb = ttk.Combobox(tb, state="readonly", width=30, values=list(D.SCENES.values()))
        self.scene_cb.pack(side="left", padx=2)
        self.scene_cb.bind("<<ComboboxSelected>>", lambda e: self.set_scene(list(D.SCENES)[self.scene_cb.current()]))
        self.replace_var = tk.BooleanVar()
        ttk.Checkbutton(tb, text="Заменить встроенный экран", variable=self.replace_var, command=self.toggle_replace).pack(side="left", padx=6)
        mb = ttk.Menubutton(tb, text="Добавить", **self.ik("Plus"))
        m = tk.Menu(mb, tearoff=0, **self.menu_kw())
        for t in D.TYPES:
            m.add_command(label=t, command=lambda t=t: self.add(t), **self.ik(self.TYPE_ICON.get(t, "File")))
        m.add_separator()
        m.add_command(label="Своя картинка…", command=self.add_image_dialog, **self.ik("File-Image"))
        m.add_command(label="Картинка на весь экран (фон)…", command=lambda: self.add_image_dialog(True), **self.ik("Folder-Image"))
        mb["menu"] = m
        mb.pack(side="left", padx=4)
        ttk.Button(tb, text="Сбросить сцену", command=self.reset_scene, **self.ik("Backward")).pack(side="left", padx=2)
        ttk.Label(tb, text="Режим игры:", style="Dim.TLabel").pack(side="left", padx=(10, 2))
        mc = ttk.Combobox(tb, state="readonly", width=11, textvariable=self.mode, values=("Креатив", "Выживание"))
        mc.pack(side="left")
        mc.bind("<<ComboboxSelected>>", lambda e: self.redraw())
        ttk.Checkbutton(tb, text="Показать ошибки", variable=self.errors, command=self.redraw).pack(side="left", padx=6)
        ttk.Button(tb, text="Справка (F1)", command=self.show_help, **self.ik("Question-Mark")).pack(side="right", padx=2)
        ttk.Button(tb, text="Сохранить (Ctrl+S)", command=self.save, **self.ik("Floppy-Drive")).pack(side="right", padx=2)
        ttk.Checkbutton(tb, text="Live", variable=self.live).pack(side="right", padx=6)

        self.status_lbl = ttk.Label(self, anchor="w", style="Dim.TLabel")
        self.status_lbl.pack(side="bottom", fill="x")
        vp = ttk.PanedWindow(self, orient="vertical")
        vp.pack(fill="both", expand=True)
        top = ttk.PanedWindow(vp, orient="horizontal")
        vp.add(top, weight=4)

        # --- Hierarchy
        hf = ttk.Frame(top)
        ttk.Label(hf, text=" Hierarchy", style="Head.TLabel", **self.ik("List")).pack(fill="x")
        self.tree = ttk.Treeview(hf, show="tree", selectmode="extended")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.on_tree)
        self.tree.bind("<Double-Button-1>", lambda e: self.rename())
        self.tree.bind("<Button-3>", self.tree_menu)
        self.tree.bind("<ButtonPress-1>", self.tree_press, add="+")
        self.tree.bind("<ButtonRelease-1>", self.tree_release, add="+")
        top.add(hf, weight=1)

        # --- центр: Scene / Game / Models
        self.nb = ttk.Notebook(top)
        self.cv = tk.Canvas(self.nb, bg=BG0, highlightthickness=0)
        self.gcv = tk.Canvas(self.nb, bg=BG0, highlightthickness=0)
        self.models_tab = ttk.Frame(self.nb)
        self.blocks_tab = ttk.Frame(self.nb)
        self.nb.add(self.cv, text=" Scene ", **self.ik("Grid"))
        self.nb.add(self.gcv, text=" Game ", **self.ik("Game-Controller"))
        self.nb.add(self.models_tab, text=" Models (3D) ", **self.ik("Person"))
        self.nb.add(self.blocks_tab, text=" Blocks (текстуры) ", **self.ik("Stack"))
        self.nb.bind("<<NotebookTabChanged>>", lambda e: self.redraw())
        top.add(self.nb, weight=6)
        self.cv.bind("<Configure>", lambda e: self.redraw())
        self.gcv.bind("<Configure>", lambda e: self.redraw())
        self.cv.bind("<ButtonPress-1>", self.on_down)
        self.cv.bind("<B1-Motion>", self.on_move)
        self.cv.bind("<ButtonRelease-1>", self.on_up)
        for b in ("2", "3"):
            self.cv.bind("<ButtonPress-" + b + ">", self.pan_start)
            self.cv.bind("<B" + b + "-Motion>", self.pan_move)
        self.cv.bind("<MouseWheel>", lambda e: self.zoom(e.x, e.y, 1 if e.delta > 0 else -1))
        self.cv.bind("<Button-4>", lambda e: self.zoom(e.x, e.y, 1))
        self.cv.bind("<Button-5>", lambda e: self.zoom(e.x, e.y, -1))
        self.cv.bind("<Motion>", self.on_hover)
        self.cv.bind("<Leave>", lambda e: (self.cv.delete("cur"), setattr(self, "_mpos", None)))
        self.build_models(self.models_tab)
        try:
            self.build_blocks(self.blocks_tab)
        except Exception as exc:                                       # редактор блоков не должен мешать остальному
            ttk.Label(self.blocks_tab, text="Редактор блоков недоступен: %s" % exc, style="Dim.TLabel").pack(padx=10, pady=10)

        # --- Inspector
        right = ttk.Notebook(top)
        self.insp = ttk.Frame(right)
        self.build_inspector(self.insp)
        gf = ttk.Frame(right)
        self.gvars = {}
        game_keys = {"fov": 75, "sensitivity": 0.12, "volume": 0.7, "view_bob": True, "particles": True}
        for r, (k, dv) in enumerate(game_keys.items()):
            ttk.Label(gf, text=k).grid(row=r, column=0, sticky="w", padx=6, pady=3)
            v = tk.StringVar(value=str(self.doc.ui["settings"].get(k, dv)))
            e = ttk.Entry(gf, textvariable=v, width=12)
            e.grid(row=r, column=1, padx=6)
            e.bind("<Return>", lambda ev, k=k, dv=dv: self.apply_game(k, dv))
            e.bind("<FocusOut>", lambda ev, k=k, dv=dv: self.apply_game(k, dv))
            self.gvars[k] = v
        ttk.Label(gf, text="Параметры игры применяются в реальном\nвремени (без сохранения в settings.json).",
                  style="Dim.TLabel").grid(row=len(game_keys), column=0, columnspan=2, pady=10, padx=6)
        right.add(self.insp, text=" Inspector ", **self.ik("Gear"))
        right.add(gf, text=" Игра ", **self.ik("Game-Controller"))
        top.add(right, weight=2)
        self.right = right

        # --- нижняя панель: Project / Console
        self.bnb = ttk.Notebook(vp)
        self.build_project()
        self.build_console()
        vp.add(self.bnb, weight=2)
        self.set_tool("W")

    def menu_kw(self):
        return dict(bg=BG1, fg=FG, activebackground=ACCENT, activeforeground="#fff", relief="flat", borderwidth=0)

    def build_menu(self):
        mb = tk.Menu(self, **self.menu_kw())
        f = tk.Menu(mb, tearoff=0, **self.menu_kw())
        f.add_command(label="Сохранить   Ctrl+S", command=self.save)
        f.add_command(label="Запустить / остановить игру   Ctrl+P", command=self.play)
        f.add_separator()
        f.add_command(label="Выход", command=self.on_close)
        e = tk.Menu(mb, tearoff=0, **self.menu_kw())
        for lab, cmd in (("Отменить   Ctrl+Z", self.undo), ("Повторить   Ctrl+Y", self.redo), (None, None),
                         ("Вырезать   Ctrl+X", self.cut), ("Копировать   Ctrl+C", self.copy), ("Вставить   Ctrl+V", self.paste),
                         ("Дублировать   Ctrl+D", self.duplicate), ("Удалить   Del", self.delete), ("Выделить всё   Ctrl+A", self.select_all)):
            if lab is None:
                e.add_separator()
            else:
                e.add_command(label=lab, command=cmd)
        g = tk.Menu(mb, tearoff=0, **self.menu_kw())
        for t in D.TYPES:
            g.add_command(label="Создать: " + t, command=lambda t=t: self.add(t))
        g.add_separator()
        g.add_command(label="Добавить свою картинку…", command=self.add_image_dialog)
        g.add_command(label="Картинка на весь экран (фон)…", command=lambda: self.add_image_dialog(True))
        g.add_command(label="Вынести из родителя", command=self.unparent)
        g.add_command(label="Авто-иерархия по панелям", command=self.auto_hierarchy)
        g.add_separator()
        g.add_command(label="Порядок: вверх   Ctrl+↑", command=lambda: self.move_order(1))
        g.add_command(label="Порядок: вниз   Ctrl+↓", command=lambda: self.move_order(-1))
        g.add_command(label="Показать/скрыть   H", command=self.toggle_visible)
        g.add_command(label="Сбросить сцену к стандартной", command=self.reset_scene)
        w = tk.Menu(mb, tearoff=0, **self.menu_kw())
        for lab, fn in (("Scene   Ctrl+1", lambda: self.nb.select(0)), ("Game   Ctrl+2", lambda: self.nb.select(1)),
                        ("Models   Ctrl+3", lambda: self.nb.select(2)), ("Project   Ctrl+6", lambda: self.bnb.select(0)),
                        ("Console   Ctrl+7", lambda: self.bnb.select(1))):
            w.add_command(label=lab, command=fn)
        h = tk.Menu(mb, tearoff=0, **self.menu_kw())
        h.add_command(label="Горячие клавиши   F1", command=self.show_help)
        for lab, m in (("Файл", f), ("Правка", e), ("Объект", g), ("Окно", w), ("Справка", h)):
            mb.add_cascade(label=lab, menu=m)
        self.config(menu=mb)

    # ---- инспектор
    def build_inspector(self, f):
        canvas = tk.Canvas(f, bg=BG1, highlightthickness=0)
        sb = ttk.Scrollbar(f, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        inner = ttk.Frame(canvas)
        canvas.create_window((0, 0), window=inner, anchor="nw", tags="inner")
        inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure("inner", width=e.width))
        inner.columnconfigure(1, weight=1)
        self.inner = inner
        self.vars, self.prow = {}, {}
        for k, (lab, kind, choices) in PROPS.items():
            lbl = ttk.Label(inner, text=lab)
            if kind == "bool":
                v = tk.BooleanVar()
                w = ttk.Checkbutton(inner, variable=v, command=self.apply)
            elif kind in ("combo", "combo_edit"):
                v = tk.StringVar()
                w = ttk.Combobox(inner, textvariable=v, values=list(choices), width=18, state="readonly" if kind == "combo" else "normal")
                w.bind("<<ComboboxSelected>>", lambda e: self.apply())
            else:
                v = tk.StringVar()
                w = ttk.Entry(inner, textvariable=v, width=20)
            if kind != "bool":
                w.bind("<Return>", lambda e: self.apply())
                w.bind("<FocusOut>", lambda e: self.apply())
            self.vars[k], self.prow[k] = v, (lbl, w)
            if k == "id":
                self.id_entry = w
        self.anchor_frame = ttk.Frame(inner)
        self.anchor_btns = {}
        for i, a in enumerate(("tl", "t", "tr", "l", "c", "r", "bl", "b", "br")):
            b = ttk.Button(self.anchor_frame, text="●", width=2, command=lambda a=a: self.pick_anchor(a))
            b.grid(row=i // 3, column=i % 3, padx=1, pady=1)
            self.anchor_btns[a] = b
        self.anchor_lbl = ttk.Label(inner, text="Привязка к углу")
        self.color_rows = {}                         # key -> (подпись, рамка, кнопка цвета, переменная alpha)
        for key in COLOR_KEYS:
            lbl = ttk.Label(inner, text=key)
            fr = ttk.Frame(inner)
            btn = tk.Button(fr, text="Цвет…", command=lambda k=key: self.pick_color(k), relief="flat", fg="#fff", bg=BG3)
            btn.pack(side="left", fill="x", expand=True)
            av = tk.StringVar()
            sp = ttk.Spinbox(fr, textvariable=av, from_=0, to=255, increment=5, width=4, command=lambda k=key: self.set_color_alpha(k))
            sp.pack(side="left", padx=2)
            sp.bind("<Return>", lambda e, k=key: self.set_color_alpha(k))
            sp.bind("<FocusOut>", lambda e, k=key: self.set_color_alpha(k))
            ttk.Button(fr, text="×", width=2, command=lambda k=key: self.clear_color(k)).pack(side="left")
            self.color_rows[key] = (lbl, fr, btn, av)
        self.src_btn = ttk.Button(inner, text="Выбрать файл картинки…", command=self.pick_image)
        self.del_btn = ttk.Button(inner, text="Удалить (Del)", command=self.delete)
        self.info_lbl = ttk.Label(inner, style="Dim.TLabel", wraplength=260, justify="left")

    def layout_inspector(self):
        w = self.primary()
        for lbl, e in self.prow.values():
            lbl.grid_remove()
            e.grid_remove()
        for wd in (self.anchor_frame, self.anchor_lbl, self.src_btn, self.del_btn, self.info_lbl):
            wd.grid_remove()
        for lbl, fr, _b, _v in self.color_rows.values():
            lbl.grid_remove()
            fr.grid_remove()
        if not w:
            self.info_lbl.config(text="Выберите объект в Hierarchy или на холсте Scene.")
            self.info_lbl.grid(row=0, column=0, columnspan=2, padx=8, pady=12)
            return
        keys = list(COMMON) + list(TYPE_PROPS.get(w.get("type"), ())) + list(TAIL)
        r = 0
        for k in keys:
            lbl, e = self.prow[k]
            lbl.grid(row=r, column=0, sticky="w", padx=6, pady=2)
            e.grid(row=r, column=1, sticky="ew", padx=6, pady=2)
            r += 1
            if k == "anchor":
                self.anchor_lbl.grid(row=r, column=0, sticky="w", padx=6)
                self.anchor_frame.grid(row=r, column=1, sticky="w", padx=6, pady=2)
                r += 1
            if k == "src":
                self.src_btn.grid(row=r, column=0, columnspan=2, sticky="ew", padx=6, pady=2)
                r += 1
        for key, lab in COLORS.get(w.get("type"), ()):
            lbl, fr, _b, _v = self.color_rows[key]
            lbl.config(text=lab)
            lbl.grid(row=r, column=0, sticky="w", padx=6, pady=2)
            fr.grid(row=r, column=1, sticky="ew", padx=6, pady=2)
            r += 1
        self.del_btn.grid(row=r, column=0, columnspan=2, sticky="ew", padx=6, pady=4)
        self.info_lbl.config(text=self.type_hint(w.get("type")))
        self.info_lbl.grid(row=r + 1, column=0, columnspan=2, sticky="w", padx=6, pady=6)

    @staticmethod
    def type_hint(t):
        return {"button": "Текст может содержать {значения}: {nick} {rd} {fov} {volume} {particles} {skin}…\nДействие — что делает кнопка.",
                "label": "Текст может содержать {значения}: {mp_error} {conn_text} {item_name} {fps}…",
                "list": "Список серверов или миров. Видимых строк столько, сколько влезает по высоте.",
                "grid": "Сетка ячеек (инвентарь, сумка, хотбар, рецепты).",
                "log": "Строки консоли/чата. Количество строк зависит от высоты.",
                "field": "Поле ввода, связанное с данными игры через «Привязка».",
                "hotbar": "Ширина и высота задают панель быстрого доступа (высота = размер слота).",
                "health": "Полоска здоровья (только в режиме выживания).",
                "skinpreview": "Здесь игра рисует вращающуюся 3D-модель персонажа."}.get(t, "")

    # ------------------------------------------------------------ обновление панелей
    def refresh_all(self):
        self.scene_cb.current(list(D.SCENES).index(self.scene))
        self.replace_var.set(bool(self.doc.ui["scenes"][self.scene].get("replace")))
        self.refresh_tree()
        self.refresh_inspector()
        self.update_title()
        self.redraw()

    def refresh_tree(self):
        self._loading = True
        self.tree.delete(*self.tree.get_children())
        ws = self.widgets()
        ids = {w["id"]: i for i, w in enumerate(ws)}

        def cyclic(i):
            j, n = i, 0
            while n <= len(ws):
                p = ws[j].get("parent")
                if not p or p not in ids:
                    return False
                j, n = ids[p], n + 1
                if j == i:
                    return True
            return True

        kids, roots = {}, []
        for i, w in enumerate(ws):
            p = w.get("parent")
            if p and p in ids and ids[p] != i and not cyclic(i):
                kids.setdefault(ids[p], []).append(i)
            else:
                roots.append(i)

        def add(i, parent):
            w = ws[i]
            self.tree.insert(parent, "end", iid=str(i), open=True, image=self.type_icon(w["type"]) or "",
                             text=" %s %s   [%s]" % ("●" if w.get("visible", True) else "○", w["id"], w["type"]))
            for j in kids.get(i, ()):
                add(j, str(i))

        for i in roots:
            add(i, "")
        for i in self.sel:
            if self.tree.exists(str(i)):
                self.tree.selection_add(str(i))
        self._loading = False

    TYPE_ICON = {"button": "Mouse-Left", "label": "File-Text", "image": "File-Image", "panel": "Folder", "rect": "Stack", "field": "Bulleted-List",
                 "input": "Message-Three-Dots", "list": "List", "grid": "Grid", "hotbar": "Three-Dots-Horizontal", "health": "Heart",
                 "crosshair": "Location", "progress": "Percentage", "log": "Message", "itemname": "Star", "hudlines": "Info",
                 "skinpreview": "Person"}

    def type_icon(self, t):
        return self.icon(self.TYPE_ICON.get(t, "File"))

    # ---- иерархия: родитель / потомки
    def with_kids(self, idxs):
        ws, out = self.widgets(), set()
        for i in idxs:
            if 0 <= i < len(ws):
                out.add(i)
                out.update(C.children_of(ws, i))
        return sorted(out)

    def tree_press(self, e):
        self._tdrag = self.tree.identify_row(e.y) or None

    def tree_release(self, e):
        src, self._tdrag = self._tdrag, None
        if not src:
            return
        dst = self.tree.identify_row(e.y)
        if dst == src:
            return
        moving = [int(i) for i in self.tree.selection()] or [int(src)]
        if int(src) not in moving:
            moving = [int(src)]
        self.set_parent(moving, int(dst) if dst else None)

    def set_parent(self, idxs, pidx):
        """Делает виджеты потомками pidx (None — вынести на верхний уровень). Позиции на экране не меняются."""
        ws = self.widgets()
        pid = ws[pidx]["id"] if pidx is not None else None
        ok = [i for i in idxs if 0 <= i < len(ws) and (pidx is None or (i != pidx and pidx not in C.children_of(ws, i)))]
        ok = [i for i in ok if (ws[i].get("parent") or None) != pid]
        if not ok:
            return
        self.push()
        for i in ok:
            if pid:
                ws[i]["parent"] = pid
            else:
                ws[i].pop("parent", None)
        self.touch()
        self.refresh_all()
        self.status("Родитель: %s" % (pid or "—"))

    def unparent(self):
        self.set_parent(list(self.sel), None)

    def add_child(self, t):
        ws = self.widgets()
        par = self.primary()
        if par is None:
            return self.add(t)
        l, tp, pw, ph = C.resolve(par)
        pid = par["id"]
        self.add(t)
        w = self.primary()
        w.update(parent=pid, anchor="c", x=int(l + pw / 2 - DW / 2), y=int(tp + ph / 2 - DH / 2))
        w["w"], w["h"] = min(w.get("w", 100), max(8, int(pw))), min(w.get("h", 40), max(8, int(ph)))
        self.touch()
        self.refresh_all()

    def auto_hierarchy(self):
        """Привязывает виджеты к панелям, внутри которых они лежат (как если бы их положили в Panel в Unity)."""
        ws = self.widgets()
        boxes = [C.resolve(w) for w in ws]
        todo = {}
        for i, w in enumerate(ws):
            if w.get("parent") or w.get("stretch"):
                continue
            l, t, ww, hh = boxes[i]
            best, area = None, None
            for pi, p in enumerate(ws):
                if pi >= i or p.get("type") != "panel" or p.get("stretch"):
                    continue
                pl, pt, pw, ph = boxes[pi]
                if l >= pl - 1 and t >= pt - 1 and l + ww <= pl + pw + 1 and t + hh <= pt + ph + 1 and (area is None or pw * ph < area):
                    best, area = pi, pw * ph
            if best is not None:
                todo[i] = ws[best]["id"]
        if not todo:
            messagebox.showinfo("Иерархия", "Нечего привязывать: внутри панелей нет свободных элементов.", parent=self)
            return
        self.push()
        for i, pid in todo.items():
            ws[i]["parent"] = pid
        self.touch()
        self.refresh_all()
        self.status("Привязано к панелям: %d элементов" % len(todo))

    def refresh_inspector(self):
        self.layout_inspector()
        w = self.primary()
        self._loading = True
        if w:
            for k, v in self.vars.items():
                if k == "alpha":
                    v.set(str((w.get("color") or [0, 0, 0, 255])[3]) if w.get("color") else "255")
                elif k == "states":
                    s = w.get("states")
                    v.set(",".join(s) if isinstance(s, list) else (s or ""))
                elif isinstance(v, tk.BooleanVar):
                    v.set(bool(w.get(k, k == "visible")))
                else:
                    v.set(str(w.get(k, "")))
            for key, (_l, _f, btn, av) in self.color_rows.items():
                c = w.get(key)
                if c:
                    btn.config(bg=self.hex(c), fg="#000" if sum(c[:3]) > 380 else "#fff", text="Цвет…")
                    av.set(str(c[3] if len(c) > 3 else 255))
                else:
                    btn.config(bg=BG3, fg="#fff", text="по умолчанию")
                    av.set("")
            ids = [x["id"] for x in self.widgets()]
            me = self.sel[-1] if self.sel else -1
            bad = {ids[me]} | {ids[i] for i in C.children_of(self.widgets(), me)} if 0 <= me < len(ids) else set()
            self.prow["parent"][1]["values"] = [""] + [i for i in ids if i not in bad]
            self.prow["src"][1]["values"] = self.image_files()
            for a, b in self.anchor_btns.items():
                b.configure(style="On.TButton" if a == w.get("anchor", "c") else "TButton")
        self._loading = False

    @staticmethod
    def hex(c):
        r, g, b = (list(c) + [255] * 3)[:3]
        return "#%02x%02x%02x" % (max(0, min(255, int(r))), max(0, min(255, int(g))), max(0, min(255, int(b))))

    def on_tree(self, e):
        if self._loading:
            return
        self.sel = sorted(int(i) for i in self.tree.selection())
        self.refresh_inspector()
        self.redraw()

    def tree_menu(self, e):
        iid = self.tree.identify_row(e.y)
        if iid and iid not in self.tree.selection():
            self.tree.selection_set(iid)
        m = tk.Menu(self, tearoff=0, **self.menu_kw())
        for lab, fn in (("Дублировать", self.duplicate), ("Переименовать   F2", self.rename), ("Показать/скрыть   H", self.toggle_visible),
                        ("Выше (порядок)", lambda: self.move_order(1)), ("Ниже (порядок)", lambda: self.move_order(-1)),
                        ("Вынести из родителя", self.unparent), ("Авто-иерархия по панелям", self.auto_hierarchy),
                        ("Удалить (вместе с потомками)", self.delete)):
            m.add_command(label=lab, command=fn)
        sub = tk.Menu(m, tearoff=0, **self.menu_kw())
        for t in D.TYPES:
            sub.add_command(label=t, command=lambda t=t: self.add_child(t))
        m.add_cascade(label="Создать дочерний…", menu=sub)
        m.add_command(label="Добавить свою картинку…", command=self.add_image_dialog)
        m.add_command(label="Картинка на весь экран (фон)…", command=lambda: self.add_image_dialog(True))
        m.tk_popup(e.x_root, e.y_root)

    def status(self, s):
        self.status_lbl.config(text="  " + s)

    # ------------------------------------------------------------ правка свойств
    def apply(self, *_):
        w = self.primary()
        if self._loading or not w:
            return
        old = json.dumps(w, sort_keys=True)
        nw = dict(w)
        keys = list(COMMON) + list(TYPE_PROPS.get(w.get("type"), ())) + list(TAIL)
        for k in keys:
            kind = PROPS[k][1]
            v = self.vars[k]
            if kind == "bool":
                nw[k] = bool(v.get())
                continue
            s = v.get() if kind == "str" else v.get().strip()
            if kind == "int":
                try:
                    nw[k] = int(float(s))
                except ValueError:
                    pass
            elif kind == "alpha":
                try:
                    c = list(nw.get("color", default_color(nw)))
                    c[3] = max(0, min(255, int(float(s))))
                    nw["color"] = c
                except ValueError:
                    pass
            elif kind == "id":
                if s and s != w["id"]:
                    taken = any(x is not w and x["id"] == s for x in self.widgets())
                    nw["id"] = self.doc.uid(self.scene, s) if taken else s
            elif kind == "list":
                items = [x.strip() for x in s.split(",") if x.strip()]
                if items:
                    nw[k] = items
                else:
                    nw.pop(k, None)
            elif s or k in ALWAYS or k in ("type", "anchor"):
                nw[k] = s
            else:
                nw.pop(k, None)
        for k in ("accent", "bold", "box", "stretch"):
            if not nw.get(k):
                nw.pop(k, None)
        if nw.get("type") != w.get("type"):
            for k, val in C.NEW.get(nw["type"], {}).items():
                nw.setdefault(k, copy.deepcopy(val))
        if nw.get("anchor") != w.get("anchor"):
            tmp = dict(w)
            set_anchor(tmp, nw["anchor"])
            nw["x"], nw["y"] = tmp["x"], tmp["y"]
        nw["w"], nw["h"] = max(1, nw.get("w", 100)), max(1, nw.get("h", 40))
        ws, me = self.widgets(), self.sel[-1]
        par = nw.get("parent")
        if par:                                                      # нельзя быть родителем самому себе / своему потомку
            by_id = {x["id"]: j for j, x in enumerate(ws)}
            if par not in by_id or by_id[par] == me or by_id[par] in C.children_of(ws, me):
                nw.pop("parent", None)
        if json.dumps(nw, sort_keys=True) != old:
            self.push()
            kids = C.children_of(ws, me)
            dx, dy = nw.get("x", 0) - w.get("x", 0), nw.get("y", 0) - w.get("y", 0)
            if nw.get("anchor") != w.get("anchor"):
                dx = dy = 0
            old_id, old_vis = w["id"], w.get("visible", True)
            w.clear()
            w.update(nw)
            if nw["id"] != old_id:
                for x in ws:
                    if x.get("parent") == old_id:
                        x["parent"] = nw["id"]
            for i in kids:                                           # потомки двигаются и скрываются вместе с родителем
                k = ws[i]
                if (dx or dy) and not k.get("stretch"):
                    k["x"], k["y"] = k.get("x", 0) + dx, k.get("y", 0) + dy
                if nw.get("visible", True) != old_vis:
                    k["visible"] = nw.get("visible", True)
            self.touch()
            self.refresh_tree()
            self.refresh_inspector()
            self.redraw()

    def pick_anchor(self, a):
        w = self.primary()
        if w and not w.get("stretch"):
            self.push()
            set_anchor(w, a)
            self.touch()
            self.refresh_inspector()
            self.redraw()

    def pick_color(self, key):
        w = self.primary()
        if not w:
            return
        c = list(w.get(key) or default_color(w, key))
        rgb, _ = colorchooser.askcolor(color=self.hex(c), parent=self)
        if rgb:
            self.push()
            w[key] = [int(rgb[0]), int(rgb[1]), int(rgb[2]), c[3] if len(c) > 3 else 255]
            self.touch()
            self.refresh_inspector()
            self.redraw()

    def clear_color(self, key):
        w = self.primary()
        if w and key in w:
            self.push()
            del w[key]
            self.touch()
            self.refresh_inspector()
            self.redraw()

    def set_color_alpha(self, key):
        w = self.primary()
        if self._loading or not w:
            return
        try:
            a = max(0, min(255, int(float(self.color_rows[key][3].get()))))
        except ValueError:
            return
        c = list(w.get(key) or default_color(w, key))
        c = (c + [255] * 4)[:4]
        if c[3] != a or key not in w:
            self.push()
            c[3] = a
            w[key] = c
            self.touch()
            self.refresh_inspector()
            self.redraw()

    # ---- картинки для интерфейса (виджет image)
    def image_files(self):
        out = []
        for sub in ("textures/ui", "textures"):
            d = os.path.join(ROOT, *sub.split("/"))
            try:
                for n in sorted(os.listdir(d)):
                    if n.lower().endswith((".png", ".jpg", ".jpeg")) and os.path.isfile(os.path.join(d, n)):
                        out.append(sub + "/" + n)
            except OSError:
                pass
        return out

    def import_image(self, src):
        """Копирует выбранную картинку в textures/ui и возвращает путь относительно папки движка."""
        dst_dir = os.path.join(ROOT, "textures", "ui")
        os.makedirs(dst_dir, exist_ok=True)
        base = os.path.basename(src)
        name, ext = os.path.splitext(base)
        dst, i = os.path.join(dst_dir, base), 2
        while os.path.exists(dst) and not os.path.samefile(dst, src) and open(dst, "rb").read() != open(src, "rb").read():
            dst = os.path.join(dst_dir, "%s_%d%s" % (name, i, ext))
            i += 1
        if not os.path.exists(dst):
            shutil.copyfile(src, dst)
        self.log("Картинка для интерфейса: " + os.path.relpath(dst, ROOT))
        return "textures/ui/" + os.path.basename(dst)

    def pick_image(self):
        w = self.primary()
        if not w or w.get("type") != "image":
            return
        src = filedialog.askopenfilename(filetypes=[("Картинки", "*.png *.jpg *.jpeg"), ("Все файлы", "*.*")], parent=self)
        if not src:
            return
        self.push()
        first = not w.get("src")
        w["src"] = self.import_image(src)
        if first and not w.get("stretch"):                        # подогнать размер под картинку (не больше 600×400)
            try:
                with Image.open(src) as im:
                    k = min(1.0, 600 / im.width, 400 / im.height)
                    w["w"], w["h"] = max(8, int(im.width * k)), max(8, int(im.height * k))
            except Exception:
                pass
        self.rend._user.clear()
        self.touch()
        self.refresh_inspector()
        self.redraw()

    def add_image_dialog(self, as_background=False):
        src = filedialog.askopenfilename(filetypes=[("Картинки", "*.png *.jpg *.jpeg"), ("Все файлы", "*.*")], parent=self)
        if not src:
            return
        self.add("image")
        w = self.primary()
        w["src"] = self.import_image(src)
        if as_background:
            w.update(stretch=True, fit="cover", id=self.doc.uid(self.scene, "background"))
            ws = self.widgets()                                       # фон — на самый низ списка отрисовки
            ws.insert(0, ws.pop(self.sel[-1]))
            self.sel = [0]
        else:
            try:
                with Image.open(src) as im:
                    k = min(1.0, 600 / im.width, 400 / im.height)
                    w["w"], w["h"] = max(8, int(im.width * k)), max(8, int(im.height * k))
            except Exception:
                pass
        self.rend._user.clear()
        self.touch()
        self.refresh_all()

    def apply_game(self, k, dv):
        raw = self.gvars[k].get().strip()
        try:
            val = raw.lower() in ("1", "true", "yes", "да") if isinstance(dv, bool) else type(dv)(float(raw))
        except ValueError:
            return
        if self.doc.ui["settings"].get(k) != val:
            self.push()
            self.doc.ui["settings"][k] = val
            self.touch()

    def toggle_replace(self):
        self.push()
        self.doc.ui["scenes"][self.scene]["replace"] = self.replace_var.get()
        self.touch()

    def reset_scene(self):
        if messagebox.askyesno("Сброс", "Вернуть сцену «%s» к стандартной раскладке?\nТекущие правки сцены будут потеряны (Ctrl+Z вернёт)." % D.SCENES[self.scene], parent=self):
            self.push()
            self.doc.reset_scene(self.scene)
            self.sel = []
            self.touch()
            self.refresh_all()

    # ------------------------------------------------------------ операции над объектами
    def add(self, t="button"):
        self.push()
        w = {"id": self.doc.uid(self.scene, t), "type": t, "x": 0, "y": 0, "anchor": "c", "visible": True}
        w.update(copy.deepcopy(C.NEW[t]))
        self.widgets().append(w)
        self.sel = [len(self.widgets()) - 1]
        self.touch()
        self.refresh_all()

    def delete(self):
        if self.sel:
            self.push()
            ws = self.widgets()
            for i in sorted(self.with_kids(self.sel), reverse=True):
                if 0 <= i < len(ws):
                    del ws[i]
            self.sel = [min(len(ws) - 1, min(self.sel))] if ws else []
            self.touch()
            self.refresh_all()

    def copy(self):
        ws = self.widgets()
        self.clip = [copy.deepcopy(ws[i]) for i in self.with_kids(self.sel) if i < len(ws)]

    def cut(self):
        self.copy()
        self.delete()

    def paste(self, offset=0):
        if not self.clip:
            return
        self.push()
        ws, new, mapping = self.widgets(), [], {}
        for c in self.clip:
            n = copy.deepcopy(c)
            n["id"] = self.doc.uid(self.scene, n["id"])
            mapping[c["id"]] = n["id"]
            n["x"], n["y"] = n.get("x", 0) + offset, n.get("y", 0) + offset
            ws.append(n)
            new.append(len(ws) - 1)
        have = {x["id"] for x in ws}
        for i in new:                                                # связи внутри вставленной группы сохраняем
            p = ws[i].get("parent")
            if p in mapping:
                ws[i]["parent"] = mapping[p]
            elif p and p not in have:
                ws[i].pop("parent", None)
        self.sel = [i for i in new if not ws[i].get("parent") or ws[i]["parent"] not in mapping.values()] or new
        self.touch()
        self.refresh_all()

    def duplicate(self):
        self.copy()
        self.paste(16)

    def select_all(self):
        self.sel = list(range(len(self.widgets())))
        self.refresh_tree()
        self.refresh_inspector()
        self.redraw()

    def move_order(self, d):
        ws = self.widgets()
        if not self.sel:
            return
        idx = sorted(self.sel, reverse=d > 0)
        if any(not 0 <= i + d < len(ws) for i in idx):
            return
        self.push()
        for i in idx:
            ws[i], ws[i + d] = ws[i + d], ws[i]
        self.sel = sorted(i + d for i in self.sel)
        self.touch()
        self.refresh_all()

    def toggle_visible(self):
        if self.sel:
            self.push()
            ws = self.widgets()
            for i in list(self.sel):
                w = ws[i]
                w["visible"] = not w.get("visible", True)
                for k in C.children_of(ws, i):
                    ws[k]["visible"] = w["visible"]
            self.touch()
            self.refresh_all()

    def nudge(self, dx, dy):
        ws = self.widgets()
        moved = False
        for i in self.with_kids(self.sel):
            if i < len(ws) and not ws[i].get("stretch"):
                if not moved:
                    self.push()
                    moved = True
                ws[i]["x"] += dx
                ws[i]["y"] += dy
        if moved:
            self.touch()
            self.refresh_inspector()
            self.redraw()

    def rename(self):
        if self.primary():
            self.right.select(0)
            self.id_entry.focus_set()
            self.id_entry.select_range(0, "end")

    def set_scene(self, s):
        self.scene, self.sel = s, []
        self.refresh_all()
        if self.running():
            C.send_command(s)

    def next_scene(self, d):
        names = list(D.SCENES)
        self.set_scene(names[(names.index(self.scene) + d) % len(names)])

    def set_tool(self, k):
        self.tool = k
        for kk, b in self.tool_btns.items():
            b.configure(style="On.TButton" if kk == k else "TButton")
        if hasattr(self, "cv"):
            self.cv.config(cursor={"Q": "fleur", "W": "arrow", "R": "sizing"}[k])
            self.redraw()

    # ------------------------------------------------------------ холст Scene / Game
    def S(self, x, y):
        return self.ox + x * self.z, self.oy + y * self.z

    def D(self, px, py):
        return (px - self.ox) / self.z, (py - self.oy) / self.z

    def bg_image(self):
        return self.rend.background("menu" if self.scene in D.MENU_BG else "world")

    def opts(self, dim=False):
        return {"mode": "survival" if self.mode.get() == "Выживание" else "creative", "errors": self.errors.get(), "dim": dim}

    def redraw(self):
        if self._redraw_job is None:
            self._redraw_job = self.after_idle(self._redraw)

    def _redraw(self):
        self._redraw_job = None
        try:
            sel = self.nb.index(self.nb.select())
        except tk.TclError:
            return
        if sel == 0:
            self.draw_scene_view()
        elif sel == 1:
            self.draw_game_view()
        elif sel == 2:
            self.draw_model()
        self.status("Зум %d%% · Инструмент %s · Привязка %s · Сцена: %s · Игра: %s" % (
            self.z * 100, self.tool, "вкл" if self.snap else "выкл", D.SCENES[self.scene], "запущена" if self.running() else "остановлена"))

    def draw_scene_view(self):
        c = self.cv
        cw, ch = max(50, c.winfo_width()), max(50, c.winfo_height())
        img = self.rend.render(self.widgets(), (cw, ch), self.z, self.ox, self.oy, self.bg_image(), self.opts(True), grid=self.snap)
        self._photo = ImageTk.PhotoImage(img)
        c.delete("all")
        c.create_image(0, 0, image=self._photo, anchor="nw")
        ws = self.widgets()
        for i in self.sel:
            if i >= len(ws):
                continue
            wd = ws[i]
            l, t, w, h = C.resolve(wd)
            a, b = self.S(l, t)
            e, f = self.S(l + w, t + h)
            c.create_rectangle(a, b, e, f, outline="#4aa3ff", width=2, dash=None if wd.get("visible", True) else (4, 3))
            if self.tool == "R" and len(self.sel) == 1 and not wd.get("stretch"):
                for hx, hy in self.handles(a, b, e, f).values():
                    c.create_rectangle(hx - 4, hy - 4, hx + 4, hy + 4, fill="#fff", outline="#4aa3ff")
        if self.drag and self.drag[0] == "band":
            _, x0, y0, x1, y1 = self.drag
            c.create_rectangle(x0, y0, x1, y1, outline="#4aa3ff", dash=(3, 3))
        self.draw_cursor()

    def draw_game_view(self):
        c = self.gcv
        cw, ch = max(50, c.winfo_width()), max(50, c.winfo_height())
        z = min((cw - 20) / DW, (ch - 20) / DH)
        img = self.rend.render(self.widgets(), (cw, ch), z, (cw - DW * z) / 2, (ch - DH * z) / 2, self.bg_image(), self.opts(False))
        self._gphoto = ImageTk.PhotoImage(img)
        c.delete("all")
        c.create_image(0, 0, image=self._gphoto, anchor="nw")

    @staticmethod
    def handles(a, b, e, f):
        mx, my = (a + e) / 2, (b + f) / 2
        return {"nw": (a, b), "n": (mx, b), "ne": (e, b), "e": (e, my), "se": (e, f), "s": (mx, f), "sw": (a, f), "w": (a, my)}

    def hit(self, px, py):
        dx, dy = self.D(px, py)
        ws = self.widgets()
        vals, o = dict(C.SAMPLES), self.opts()
        for stretch in (False, True):
            for i in range(len(ws) - 1, -1, -1):
                w = ws[i]
                if bool(w.get("stretch")) != stretch or not w.get("visible", True) or not C.Renderer.cond(w, vals, o):
                    continue
                l, t, ww, hh = C.resolve(w)
                if l <= dx <= l + ww and t <= dy <= t + hh:
                    return i
        return None

    def cursor_name(self):
        d = self.drag[0] if self.drag else None
        if d == "pan" or self.tool == "Q" or self.space:
            return "Cursor-5"
        if d == "size" or self.tool == "R":
            return "Cursor-3"
        if d == "band":
            return "Cursor-2"
        if d == "move":
            return "Cursor-0"
        if self._mpos and self.hit(*self._mpos) is not None:
            return "Cursor-4"
        return "Cursor-1"

    def draw_cursor(self):
        c = self.cv
        c.delete("cur")
        if not self._mpos:
            return
        ph = self.cursor_img(self.cursor_name())
        if ph is None:                                                 # нет спрайтов — обычные курсоры системы
            c.config(cursor={"Q": "fleur", "W": "arrow", "R": "sizing"}[self.tool])
            return
        c.config(cursor="none")
        c.create_image(self._mpos[0], self._mpos[1], image=ph, tags="cur")

    def on_hover(self, e):
        self._mpos = (e.x, e.y)
        self.draw_cursor()
        x, y = self.D(e.x, e.y)
        self.status("Курсор (%d, %d) · Зум %d%% · Инструмент %s" % (x, y, self.z * 100, self.tool))

    def on_down(self, e):
        self.cv.focus_set()
        self._mpos = (e.x, e.y)
        self.drag = None
        if self.space or self.tool == "Q" or (e.state & 0x20000):          # Alt = панорама
            return self.pan_start(e)
        ws = self.widgets()
        if self.tool == "R" and len(self.sel) == 1 and self.sel[0] < len(ws) and not ws[self.sel[0]].get("stretch"):
            w = ws[self.sel[0]]
            l, t, ww, hh = C.resolve(w)
            a, b = self.S(l, t)
            for k, (hx, hy) in self.handles(a, b, *self.S(l + ww, t + hh)).items():
                if abs(e.x - hx) <= 6 and abs(e.y - hy) <= 6:
                    self.push()
                    self.drag = ("size", k, self.D(e.x, e.y), (l, t, ww, hh))
                    return
        i = self.hit(e.x, e.y)
        additive = bool(e.state & 0x5)                                     # Shift или Ctrl
        if i is None:
            if not additive:
                self.sel = []
            self.drag = ("band", e.x, e.y, e.x, e.y)
        else:
            if additive:
                self.sel = [s for s in self.sel if s != i] if i in self.sel else self.sel + [i]
            elif i not in self.sel:
                self.sel = [i]
            else:
                self.sel = [s for s in self.sel if s != i] + [i]            # главный объект — под курсором
            movable = {s: (ws[s].get("x", 0), ws[s].get("y", 0)) for s in self.with_kids(self.sel) if s < len(ws) and not ws[s].get("stretch")}
            if movable:
                self.push()
                self.drag = ("move", self.D(e.x, e.y), movable)
        self.refresh_tree()
        self.refresh_inspector()
        self.redraw()

    def snapv(self, v, ctrl):
        return round(v / 8) * 8 if (self.snap != bool(ctrl)) else round(v)

    def on_move(self, e):
        self._mpos = (e.x, e.y)
        if not self.drag:
            return
        if self.drag[0] == "pan":
            return self.pan_move(e)
        ctrl = e.state & 4
        ws = self.widgets()
        if self.drag[0] == "band":
            self.drag = ("band", self.drag[1], self.drag[2], e.x, e.y)
        elif self.drag[0] == "move":
            _, (sx, sy), starts = self.drag
            dx, dy = self.D(e.x, e.y)
            for i, (ox, oy) in starts.items():
                if i < len(ws):
                    ws[i]["x"], ws[i]["y"] = self.snapv(ox + dx - sx, ctrl), self.snapv(oy + dy - sy, ctrl)
            self.touch()
            self.refresh_inspector()
        elif self.drag[0] == "size" and self.primary():
            w = self.primary()
            _, k, (sx, sy), (l, t, ww, hh) = self.drag
            dx, dy = self.D(e.x, e.y)
            ddx, ddy = dx - sx, dy - sy
            r, b = l + ww, t + hh
            if "w" in k:
                l += ddx
            if "e" in k:
                r += ddx
            if "n" in k:
                t += ddy
            if "s" in k:
                b += ddy
            l, r, t, b = (self.snapv(v, ctrl) for v in (l, r, t, b))
            nw, nh = max(8, r - l), max(8, b - t)
            kk, vv = C.anchor_k(w.get("anchor", "c"))
            w["w"], w["h"] = int(nw), int(nh)
            w["x"], w["y"] = int(l + nw * kk - DW * kk), int(t + nh * vv - DH * vv)
            self.touch()
            self.refresh_inspector()
        self.redraw()

    def on_up(self, e):
        d = self.drag
        self.drag = None
        if d and d[0] == "band":
            x0, y0, x1, y1 = d[1], d[2], e.x, e.y
            if abs(x1 - x0) > 4 or abs(y1 - y0) > 4:
                ax, ay = self.D(min(x0, x1), min(y0, y1))
                bx, by = self.D(max(x0, x1), max(y0, y1))
                found = []
                for i, w in enumerate(self.widgets()):
                    if w.get("stretch") or not w.get("visible", True):
                        continue
                    l, t, ww, hh = C.resolve(w)
                    if l < bx and l + ww > ax and t < by and t + hh > ay:
                        found.append(i)
                self.sel = sorted(set(self.sel) | set(found))
            self.refresh_tree()
            self.refresh_inspector()
        self.redraw()

    def pan_start(self, e):
        self.drag = ("pan", e.x, e.y, self.ox, self.oy)

    def pan_move(self, e):
        if not self.drag or self.drag[0] != "pan":
            self.pan_start(e)
        _, sx, sy, ox, oy = self.drag
        self.ox, self.oy = ox + e.x - sx, oy + e.y - sy
        self.redraw()

    def zoom(self, mx, my, d):
        nz = max(.15, min(4.0, self.z * (1.12 if d > 0 else 1 / 1.12)))
        self.ox = mx - (mx - self.ox) * nz / self.z
        self.oy = my - (my - self.oy) * nz / self.z
        self.z = nz
        self.redraw()

    def frame_view(self, reset=False):
        cw, ch = max(200, self.cv.winfo_width()), max(200, self.cv.winfo_height())
        w = None if reset else self.primary()
        if w and not w.get("stretch"):
            l, t, ww, hh = C.resolve(w)
            self.ox, self.oy = cw / 2 - (l + ww / 2) * self.z, ch / 2 - (t + hh / 2) * self.z
        else:
            self.z = min((cw - 40) / DW, (ch - 40) / DH)
            self.ox, self.oy = (cw - DW * self.z) / 2, (ch - DH * self.z) / 2
        self.redraw()

    # ------------------------------------------------------------ игра (предпросмотр)
    def set_play_btn(self, on):
        if on:
            self.play_btn.configure(text="Стоп (Ctrl+P)", style="Stop.TButton", **self.ik("Pause"))
        else:
            self.play_btn.configure(text="Играть (Ctrl+P)", style="Play.TButton", **self.ik("Play"))

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def _send_scene(self, capture=False):
        if self.running():
            C.send_command(self.scene, capture=capture)

    def play(self):
        if self.running():
            return self.stop()
        if self.doc.dirty:
            self.save()
        env = dict(os.environ, ACRYLIC_EDITOR="1", PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
        try:
            self.proc = subprocess.Popen([sys.executable, os.path.join(ROOT, "main.py"), "--editor"], cwd=ROOT, env=env,
                                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
        except OSError as exc:
            self.log("Не удалось запустить игру: %s" % exc, "err")
            return
        threading.Thread(target=self._reader, args=(self.proc,), daemon=True).start()
        self.set_play_btn(True)
        self.log("Игра запущена в режиме предпросмотра (плоский мир «Editor Preview»).")
        for ms in (3000, 7000, 14000):                  # игра может начать читать команды позже — повторяем
            self.after(ms, self._send_scene)
        self.after(10000, lambda: self._send_scene(True))
        self.after(500, self.watch)

    def _reader(self, proc):
        for line in proc.stdout:
            self.logq.put(line.rstrip())
        self.logq.put("\x00exit")

    def stop(self):
        if self.running():
            self.proc.terminate()
            self.log("Игра остановлена.")
        self.set_play_btn(False)

    def watch(self):
        if self.running():
            self.after(500, self.watch)
        else:
            self.set_play_btn(False)

    def capture_bg(self):
        if not self.running():
            messagebox.showinfo("Фон", "Сначала запустите игру (▶). Она сделает снимок мира для фона окна Scene.", parent=self)
            return
        C.send_command(self.scene, capture=True)
        self.status("Запрошен снимок фона — появится через пару секунд")

    def pump(self):
        """Раз в 300 мс: вывод игры в консоль и обновление фона, если игра его перезаписала."""
        try:
            while True:
                line = self.logq.get_nowait()
                if line == "\x00exit":
                    self.log("Игра завершилась.")
                    self.set_play_btn(False)
                else:
                    tag = "err" if ("Error" in line or "ERROR" in line or "Traceback" in line) else "warn" if "WARNING" in line else "game"
                    self.log(line, tag)
        except queue.Empty:
            pass
        for kind, path in C.BG_PATHS.items():
            try:
                mt = os.stat(path).st_mtime_ns
            except OSError:
                continue
            if self._bg_mt.get(kind) != mt:
                self._bg_mt[kind] = mt
                self.redraw()
        self.after(300, self.pump)

    # ------------------------------------------------------------ нижние панели
    def build_console(self):
        f = ttk.Frame(self.bnb)
        bar = ttk.Frame(f)
        bar.pack(fill="x")
        ttk.Button(bar, text="Очистить", command=self.clear_console).pack(side="left", padx=2, pady=2)
        self.con = tk.Text(f, bg=BG0, fg=FG, insertbackground=FG, relief="flat", state="disabled", height=8, font=("Consolas", 9), wrap="none")
        sb = ttk.Scrollbar(f, command=self.con.yview)
        self.con.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.con.pack(fill="both", expand=True)
        for tag, col in (("err", "#ff7b6b"), ("warn", "#ffd27a"), ("game", "#9ad0ff"), ("info", FG)):
            self.con.tag_configure(tag, foreground=col)
        self.bnb.add(f, text=" Console ", **self.ik("Message"))

    def clear_console(self):
        self.con.config(state="normal")
        self.con.delete("1.0", "end")
        self.con.config(state="disabled")

    def log(self, s, tag="info"):
        if not hasattr(self, "con"):
            return
        self.con.config(state="normal")
        self.con.insert("end", s + "\n", tag)
        self.con.see("end")
        self.con.config(state="disabled")

    def build_project(self):
        f = ttk.Frame(self.bnb)
        pw = ttk.PanedWindow(f, orient="horizontal")
        pw.pack(fill="both", expand=True)
        left = ttk.Frame(pw)
        bar = ttk.Frame(left)
        bar.pack(fill="x")
        ttk.Button(bar, text="⟳ Обновить", command=self.refresh_project).pack(side="left", padx=2, pady=2)
        ttk.Button(bar, text="Открыть папку", command=lambda: self.open_path(ROOT)).pack(side="left", padx=2)
        ttk.Label(bar, text=ROOT, style="Dim.TLabel").pack(side="left", padx=8)
        self.ptree = ttk.Treeview(left, columns=("size",), selectmode="browse")
        self.ptree.heading("#0", text="Файлы папки движка")
        self.ptree.heading("size", text="Размер")
        self.ptree.column("size", width=90, anchor="e", stretch=False)
        sb = ttk.Scrollbar(left, command=self.ptree.yview)
        self.ptree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.ptree.pack(fill="both", expand=True)
        self.ptree.bind("<<TreeviewOpen>>", self.ptree_open)
        self.ptree.bind("<<TreeviewSelect>>", self.ptree_select)
        self.ptree.bind("<Double-Button-1>", lambda e: self.popen_sel())
        pw.add(left, weight=3)
        right = ttk.Frame(pw)
        self.pinfo = ttk.Label(right, text="Выберите файл", style="Dim.TLabel", wraplength=300, justify="left")
        self.pinfo.pack(anchor="w", padx=8, pady=6)
        self.pprev = ttk.Label(right)
        self.pprev.pack(padx=8, pady=4)
        bf = ttk.Frame(right)
        bf.pack(fill="x", padx=8)
        ttk.Button(bf, text="Открыть", command=self.popen_sel).pack(side="left", padx=2)
        ttk.Button(bf, text="Заменить PNG…", command=self.replace_tex).pack(side="left", padx=2)
        ttk.Button(bf, text="Импорт PNG в textures…", command=self.import_tex).pack(side="left", padx=2)
        pw.add(right, weight=1)
        self.bnb.add(f, text=" Project ", **self.ik("Folder"))
        self.refresh_project()

    SKIP = {"__pycache__", ".git", ".idea", ".vscode"}

    def refresh_project(self):
        self.ptree.delete(*self.ptree.get_children())
        self._fill(self.ptree, "", ROOT)

    def _fill(self, tree, parent, path):
        try:
            names = sorted(os.listdir(path), key=lambda n: (not os.path.isdir(os.path.join(path, n)), n.lower()))
        except OSError:
            return
        for n in names:
            if n in self.SKIP or n.endswith((".pyc", ".tmp")):
                continue
            p = os.path.join(path, n)
            if os.path.isdir(p):
                iid = tree.insert(parent, "end", iid=p, text=" " + n, values=("",), image=self.icon("Folder") or "")
                tree.insert(iid, "end", iid=p + "/\x00", text="…")             # заглушка, раскроется при открытии
            else:
                ext = os.path.splitext(n)[1].lower()
                ic = self.icon("File-Image" if ext in (".png", ".ico", ".jpg", ".jpeg") else "File-Script" if ext in (".py", ".bat")
                               else "File-Music" if ext in (".wav", ".ogg") else "File-Compressed" if ext in (".zip", ".gz")
                               else "File-Text" if ext in (".txt", ".md", ".json", ".glsl", ".frag", ".vert", ".spec", ".log") else "File")
                try:
                    sz = os.path.getsize(p)
                except OSError:
                    sz = 0
                tree.insert(parent, "end", iid=p, text=" " + n, image=ic or "",
                            values=("%.1f КБ" % (sz / 1024) if sz >= 1024 else "%d Б" % sz,))

    def ptree_open(self, e):
        iid = self.ptree.focus()
        kids = self.ptree.get_children(iid)
        if len(kids) == 1 and kids[0].endswith("/\x00"):
            self.ptree.delete(kids[0])
            self._fill(self.ptree, iid, iid)

    def ptree_select(self, e):
        p = self.ptree.focus()
        if not p or p.endswith("\x00"):
            return
        self.pprev.config(image="")
        if os.path.isdir(p):
            self.pinfo.config(text=os.path.relpath(p, ROOT) + "\nпапка")
            return
        info = os.path.relpath(p, ROOT)
        if p.lower().endswith((".png", ".ico", ".jpg")):
            try:
                with Image.open(p) as im:
                    info += "\n%d×%d px" % im.size
                    th = im.convert("RGBA")
                    th.thumbnail((260, 160))
                    self._pp = ImageTk.PhotoImage(th)
                self.pprev.config(image=self._pp)
            except Exception:
                pass
        self.pinfo.config(text=info)

    def popen_sel(self):
        p = self.ptree.focus()
        if p and not p.endswith("\x00"):
            self.open_path(p)

    @staticmethod
    def open_path(p):
        try:
            if sys.platform == "win32":
                os.startfile(p)                                                  # noqa
            elif sys.platform == "darwin":
                subprocess.Popen(["open", p])
            else:
                subprocess.Popen(["xdg-open", p])
        except Exception:
            pass

    def replace_tex(self):
        p = self.ptree.focus()
        if not p or not p.lower().endswith(".png") or os.path.isdir(p):
            messagebox.showinfo("Заменить", "Выберите PNG-файл в дереве Project.", parent=self)
            return
        src = filedialog.askopenfilename(filetypes=[("PNG", "*.png")], parent=self)
        if src:
            shutil.copyfile(src, p)
            self.rend._tex.clear()
            self.ptree_select(None)
            self.redraw()
            self.log("Заменён файл: " + os.path.relpath(p, ROOT))

    def import_tex(self):
        src = filedialog.askopenfilename(filetypes=[("PNG", "*.png")], parent=self)
        if src:
            os.makedirs(C.TEX, exist_ok=True)
            shutil.copyfile(src, os.path.join(C.TEX, os.path.basename(src)))
            self.refresh_project()
            self.log("Импортирована текстура: textures/" + os.path.basename(src))

    # ------------------------------------------------------------ иконки и курсоры из resources/editor
    def _load_png(self, name, px, resample):
        for d in ICON_DIRS:
            p = os.path.join(d, name + ".png")
            if os.path.isfile(p):
                try:
                    with Image.open(p) as im:
                        return ImageTk.PhotoImage(im.convert("RGBA").resize((px, px), resample))
                except Exception:
                    return None
        return None

    def icon(self, name, px=16):
        key = (name, px)
        if key not in self._icons:
            self._icons[key] = self._load_png(name, px, Image.LANCZOS)
        return self._icons[key]

    def ik(self, name, px=16):
        ph = self.icon(name, px)
        return dict(image=ph, compound="left") if ph is not None else {}

    def cursor_img(self, name, px=28):
        key = (name, px)
        if key not in self._cur_imgs:
            self._cur_imgs[key] = self._load_png(name, px, Image.BOX)
        return self._cur_imgs[key]

    # ------------------------------------------------------------ Blocks (текстуры блоков)
    BTILE, BZOOM = 16, 22

    def build_blocks(self, f):
        from voxel import atlas as A, blocks as B                      # только numpy, без pyglet
        self.A, self.B = A, B
        self._base_tiles, self._tiles, self._bundo = {}, {}, []
        base = A._make_atlas_base()
        for i in range(64):
            r, c = divmod(i, 8)
            self._base_tiles[i] = Image.fromarray(base[r * 16:(r + 1) * 16, c * 16:(c + 1) * 16].copy(), "RGBA")
            im = None
            path = A.tile_override_path(i)
            if os.path.isfile(path):
                try:
                    im = Image.open(path).convert("RGBA")
                    im.load()
                    if im.size != (16, 16):
                        im = im.resize((16, 16), Image.NEAREST)
                except Exception:
                    im = None
            self._tiles[i] = im or self._base_tiles[i].copy()
        self._users = {}
        for b in range(1, B.NB):
            for t in set(int(x) for x in B.TILE_LUT[b]):
                self._users.setdefault(t, []).append(B.NAMES[b])
        self._bt, self._bblock, self._bcolor = 0, None, (255, 255, 255, 255)
        self._btool, self._balpha = tk.StringVar(value="paint"), tk.StringVar(value="255")
        self._bsave_job = None

        left = ttk.Frame(f)
        left.pack(side="left", fill="y", padx=4, pady=4)
        ttk.Label(left, text="Тайлы атласа (8×8, 16×16 px)", style="Head.TLabel").pack(fill="x")
        self.bgrid = tk.Canvas(left, width=8 * 40, height=8 * 40, bg=BG0, highlightthickness=0)
        self.bgrid.pack(pady=4)
        self.bgrid.bind("<ButtonPress-1>", self.blocks_pick_tile)
        ttk.Label(left, text="Блок:", style="Dim.TLabel").pack(anchor="w")
        self.bblock_cb = ttk.Combobox(left, state="readonly", width=34,
                                      values=["%d: %s" % (b, B.NAMES[b]) for b in range(1, B.NB)])
        self.bblock_cb.pack(fill="x")
        self.bblock_cb.bind("<<ComboboxSelected>>", self.blocks_pick_block)
        faces = ttk.Frame(left)
        faces.pack(fill="x", pady=4)
        for lab, k in (("Верх", 2), ("Бок", 0), ("Низ", 3)):
            ttk.Button(faces, text=lab, command=lambda k=k: self.blocks_face(k)).pack(side="left", expand=True, fill="x", padx=1)

        mid = ttk.Frame(f)
        mid.pack(side="left", fill="both", expand=True, padx=4, pady=4)
        self.binfo = ttk.Label(mid, style="Head.TLabel")
        self.binfo.pack(fill="x")
        S = self.BTILE * self.BZOOM
        self.bcv = tk.Canvas(mid, width=S, height=S, bg=BG0, highlightthickness=0)
        self.bcv.pack(pady=4)
        self.bcv.bind("<ButtonPress-1>", self.blocks_down)
        self.bcv.bind("<B1-Motion>", self.blocks_move)
        self.bcv.bind("<ButtonRelease-1>", self.blocks_up)
        self.bcv.bind("<ButtonPress-3>", lambda e: self.blocks_paint(e, "pick"))

        right = ttk.Frame(f)
        right.pack(side="left", fill="y", padx=4, pady=4)
        ttk.Label(right, text="Инструменты", style="Head.TLabel").pack(fill="x")
        for lab, v in (("Кисть", "paint"), ("Ластик", "erase"), ("Пипетка (ПКМ)", "pick"), ("Заливка", "fill")):
            ttk.Radiobutton(right, text=lab, value=v, variable=self._btool).pack(anchor="w", padx=4)
        cf = ttk.Frame(right)
        cf.pack(fill="x", pady=4)
        self.bcol_btn = tk.Button(cf, text="Цвет…", relief="flat", command=self.blocks_color, width=10)
        self.bcol_btn.pack(side="left", padx=2)
        ttk.Label(cf, text="α").pack(side="left")
        sp = ttk.Spinbox(cf, textvariable=self._balpha, from_=0, to=255, increment=5, width=4, command=self.blocks_alpha)
        sp.pack(side="left", padx=2)
        sp.bind("<Return>", lambda e: self.blocks_alpha())
        sp.bind("<FocusOut>", lambda e: self.blocks_alpha())
        for lab, fn in (("↶ Отмена", self.blocks_undo), ("Отразить ↔", lambda: self.blocks_xform("h")), ("Отразить ↕", lambda: self.blocks_xform("v")),
                        ("Повернуть ⟳", lambda: self.blocks_xform("r")), ("Импорт PNG…", self.blocks_import), ("Экспорт PNG…", self.blocks_export),
                        ("Сбросить тайл", self.blocks_reset), ("Сбросить все тайлы", self.blocks_reset_all)):
            ttk.Button(right, text=lab, command=fn).pack(fill="x", padx=2, pady=1)
        ttk.Label(right, text="Предпросмотр блока", style="Head.TLabel").pack(fill="x", pady=(8, 0))
        self.bprev = tk.Canvas(right, width=180, height=180, bg=BG0, highlightthickness=0)
        self.bprev.pack(pady=4)
        ttk.Label(right, text="Правки сохраняются сразу в\ntextures/blocks/tile_NN.png —\nзапущенная игра обновляет блоки на лету.",
                  style="Dim.TLabel").pack(padx=4)
        self.blocks_refresh()

    def _tile_view(self, i, zoom):
        im = self._tiles[i]
        chk = Image.new("RGBA", im.size, (70, 70, 70, 255))
        px = chk.load()
        for y in range(im.height):
            for x in range(im.width):
                if (x + y) % 2:
                    px[x, y] = (96, 96, 96, 255)
        chk.alpha_composite(im)
        return chk.resize((im.width * zoom, im.height * zoom), Image.NEAREST)

    def blocks_refresh(self):
        # сетка тайлов
        sheet = Image.new("RGBA", (8 * 40, 8 * 40), (0, 0, 0, 255))
        for i in range(64):
            sheet.paste(self._tile_view(i, 2).resize((38, 38), Image.NEAREST), ((i % 8) * 40 + 1, (i // 8) * 40 + 1))
        self._bgrid_ph = ImageTk.PhotoImage(sheet)
        self.bgrid.delete("all")
        self.bgrid.create_image(0, 0, image=self._bgrid_ph, anchor="nw")
        r, c = divmod(self._bt, 8)
        self.bgrid.create_rectangle(c * 40, r * 40, c * 40 + 39, r * 40 + 39, outline="#4aa3ff", width=2)
        for i in range(64):
            if os.path.isfile(self.A.tile_override_path(i)):               # точка — тайл изменён
                self.bgrid.create_rectangle((i % 8) * 40 + 3, (i // 8) * 40 + 3, (i % 8) * 40 + 8, (i // 8) * 40 + 8, fill="#ffb347", outline="")
        # большой редактор
        S = self.BTILE * self.BZOOM
        self._bpix_ph = ImageTk.PhotoImage(self._tile_view(self._bt, self.BZOOM))
        self.bcv.delete("all")
        self.bcv.create_image(0, 0, image=self._bpix_ph, anchor="nw")
        for k in range(0, self.BTILE + 1):
            self.bcv.create_line(k * self.BZOOM, 0, k * self.BZOOM, S, fill="#00000055" if k % 4 else "#000000")
            self.bcv.create_line(0, k * self.BZOOM, S, k * self.BZOOM, fill="#00000055" if k % 4 else "#000000")
        used = ", ".join(self._users.get(self._bt, [])[:6]) or "не используется блоками"
        changed = "  ·  изменён" if os.path.isfile(self.A.tile_override_path(self._bt)) else ""
        self.binfo.config(text=" Тайл %d%s  ·  %s" % (self._bt, changed, used))
        c = self._bcolor
        self.bcol_btn.config(bg=self.hex(c), fg="#000" if sum(c[:3]) > 380 else "#fff")
        self.blocks_preview()

    def blocks_preview(self):
        B = self.B
        if self._bblock:
            row = B.TILE_LUT[self._bblock]
            top, side = int(row[2]), int(row[0])
        else:
            top = side = self._bt
        k = 180 / 160.0
        pt = lambda x, y: (x * k, y * k)
        A_, B_, C_, D_ = pt(80, 16), pt(128, 44), pt(80, 72), pt(32, 44)
        Dp, Cp, Bp = pt(32, 100), pt(80, 128), pt(128, 100)
        canvas = Image.new("RGBA", (180, 180), (0, 0, 0, 0))
        Z = 8

        def face(tile, p0, p1, p2, shade):
            t = self._tiles[tile].resize((16 * Z, 16 * Z), Image.NEAREST)
            ax, ay, bx, by = p1[0] - p0[0], p1[1] - p0[1], p2[0] - p0[0], p2[1] - p0[1]
            det = ax * by - ay * bx
            a, b = by / det * 16 * Z, -bx / det * 16 * Z
            c = -(by * p0[0] - bx * p0[1]) / det * 16 * Z
            d, e = -ay / det * 16 * Z, ax / det * 16 * Z
            f = -(-ay * p0[0] + ax * p0[1]) / det * 16 * Z
            out = t.transform((180, 180), Image.AFFINE, (a, b, c, d, e, f), Image.NEAREST)
            if shade < 1:
                r, g, bl, al = out.split()
                sh = lambda ch: ch.point(lambda v: int(v * shade))
                out = Image.merge("RGBA", (sh(r), sh(g), sh(bl), al))
            canvas.alpha_composite(out)

        face(side, D_, C_, Dp, .86)
        face(side, C_, B_, Cp, .70)
        face(top, D_, A_, C_, 1.0)
        self._bprev_ph = ImageTk.PhotoImage(canvas)
        self.bprev.delete("all")
        self.bprev.create_image(0, 0, image=self._bprev_ph, anchor="nw")

    def blocks_pick_tile(self, e):
        i = max(0, min(63, (e.y // 40) * 8 + e.x // 40))
        self._bt = i
        self.blocks_refresh()

    def blocks_pick_block(self, e=None):
        b = self.bblock_cb.current() + 1
        if b >= 1:
            self._bblock = b
            self._bt = int(self.B.TILE_LUT[b][0])
            self.blocks_refresh()

    def blocks_face(self, k):
        if self._bblock:
            self._bt = int(self.B.TILE_LUT[self._bblock][k])
            self.blocks_refresh()

    def blocks_color(self):
        rgb, _ = colorchooser.askcolor(color=self.hex(self._bcolor), parent=self)
        if rgb:
            self._bcolor = (int(rgb[0]), int(rgb[1]), int(rgb[2]), self._bcolor[3])
            self.blocks_refresh()

    def blocks_alpha(self):
        try:
            a = max(0, min(255, int(float(self._balpha.get()))))
        except ValueError:
            return
        self._bcolor = self._bcolor[:3] + (a,)

    def blocks_push(self):
        self._bundo.append((self._bt, self._tiles[self._bt].copy()))
        del self._bundo[:-60]

    def blocks_down(self, e):
        self._bstroke = False
        self.blocks_paint(e, None)

    def blocks_move(self, e):
        self.blocks_paint(e, None)

    def blocks_up(self, e):
        if getattr(self, "_bstroke", False):
            self.blocks_save(self._bt)
        self._bstroke = False

    def blocks_paint(self, e, tool):
        tool = tool or self._btool.get()
        x, y = e.x // self.BZOOM, e.y // self.BZOOM
        if not (0 <= x < 16 and 0 <= y < 16):
            return
        im = self._tiles[self._bt]
        if tool == "pick":
            c = im.getpixel((x, y))
            self._bcolor = tuple(c)
            self._balpha.set(str(c[3]))
            return self.blocks_refresh()
        new = (0, 0, 0, 0) if tool == "erase" else tuple(self._bcolor)
        if im.getpixel((x, y)) == new:
            return
        if not getattr(self, "_bstroke", False):
            self.blocks_push()
            self._bstroke = True
        if tool == "fill":
            old, stack = im.getpixel((x, y)), [(x, y)]
            while stack:
                px, py = stack.pop()
                if 0 <= px < 16 and 0 <= py < 16 and im.getpixel((px, py)) == old:
                    im.putpixel((px, py), new)
                    stack += [(px + 1, py), (px - 1, py), (px, py + 1), (px, py - 1)]
        else:
            im.putpixel((x, y), new)
        self.blocks_refresh()

    def blocks_save(self, i):
        """Пишет tile_NN.png (или удаляет файл, если тайл вернули к стандартному)."""
        path = self.A.tile_override_path(i)
        try:
            if self._tiles[i].tobytes() == self._base_tiles[i].tobytes():
                if os.path.isfile(path):
                    os.remove(path)
            else:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                self._tiles[i].save(path + ".tmp.png")
                os.replace(path + ".tmp.png", path)
        except OSError as exc:
            self.log("Ошибка сохранения тайла %d: %s" % (i, exc), "err")
            return
        self.blocks_refresh()
        self.status("Тайл %d сохранён: textures/blocks/tile_%02d.png" % (i, i))

    def blocks_undo(self):
        if self._bundo:
            i, im = self._bundo.pop()
            self._tiles[i] = im
            self._bt = i
            self.blocks_save(i)

    def blocks_xform(self, kind):
        self.blocks_push()
        im = self._tiles[self._bt]
        self._tiles[self._bt] = im.transpose({"h": Image.FLIP_LEFT_RIGHT, "v": Image.FLIP_TOP_BOTTOM, "r": Image.ROTATE_270}[kind])
        self.blocks_save(self._bt)

    def blocks_import(self):
        src = filedialog.askopenfilename(filetypes=[("PNG", "*.png"), ("Картинки", "*.png *.jpg *.jpeg")], parent=self)
        if not src:
            return
        try:
            im = Image.open(src).convert("RGBA")
        except Exception as exc:
            return messagebox.showerror("Импорт", "Не удалось открыть файл: %s" % exc, parent=self)
        if im.size != (16, 16):
            im = im.resize((16, 16), Image.NEAREST if max(im.size) <= 64 else Image.LANCZOS)
        self.blocks_push()
        self._tiles[self._bt] = im
        self.blocks_save(self._bt)

    def blocks_export(self):
        dst = filedialog.asksaveasfilename(defaultextension=".png", initialfile="tile_%02d.png" % self._bt, filetypes=[("PNG", "*.png")], parent=self)
        if dst:
            self._tiles[self._bt].resize((128, 128), Image.NEAREST).save(dst)
            self.status("Тайл экспортирован (128×128): " + dst)

    def blocks_reset(self):
        self.blocks_push()
        self._tiles[self._bt] = self._base_tiles[self._bt].copy()
        self.blocks_save(self._bt)

    def blocks_reset_all(self):
        if messagebox.askyesno("Блоки", "Вернуть все тайлы к стандартным текстурам? Файлы textures/blocks будут удалены.", parent=self):
            for i in range(64):
                self._tiles[i] = self._base_tiles[i].copy()
                try:
                    os.remove(self.A.tile_override_path(i))
                except OSError:
                    pass
            self._bundo.clear()
            self.blocks_refresh()

    # ------------------------------------------------------------ Models (3D)
    def build_models(self, f):
        left = ttk.Frame(f)
        left.pack(side="left", fill="y")
        ttk.Label(left, text="Части модели игрока", style="Head.TLabel").pack(fill="x")
        self.mlist = tk.Listbox(left, exportselection=False, bg=BG0, fg=FG, selectbackground=ACCENT, relief="flat", highlightthickness=0, width=26, height=9)
        self.mlist.pack(fill="x")
        self.mlist.bind("<<ListboxSelect>>", self.on_mlist)
        self.mform = ttk.Frame(left)
        self.mform.pack(fill="x", pady=6)
        self.mv, self.mrows = {}, {}
        for k, lab, n, inc, lo, hi in (("pivot", "Сустав (pivot)", 3, .0125, -5, 5), ("center", "Центр", 3, .0125, -5, 5),
                                       ("half", "Полуразмер", 3, .0125, -5, 5), ("overlay_half", "Внешний слой", 3, .0125, -5, 5),
                                       ("swing", "Качание", 1, .0125, -5, 5), ("squash", "Сжатие (присед)", 1, .0125, -5, 5),
                                       ("pos", "Смещение руки в кадре (x, y, z)", 3, .01, -3, 3), ("rot", "Поворот руки ° (x, y, z)", 3, 5, -360, 360),
                                       ("scale", "Масштаб руки", 1, .05, .05, 5)):
            lbl = ttk.Label(self.mform, text=lab)
            fr = ttk.Frame(self.mform)
            vs = []
            for i in range(n):
                v = tk.StringVar()
                sp = ttk.Spinbox(fr, textvariable=v, from_=lo, to=hi, increment=inc, width=7, command=self.apply_model)
                sp.pack(side="left", padx=1)
                sp.bind("<Return>", lambda e: self.apply_model())
                sp.bind("<FocusOut>", lambda e: self.apply_model())
                vs.append(v)
            self.mv[k], self.mrows[k] = vs, (lbl, fr)
        self.m_en = tk.BooleanVar()
        self.m_en_cb = ttk.Checkbutton(self.mform, text="Часть включена", variable=self.m_en, command=self.apply_model)
        gl = ttk.Frame(left)
        gl.pack(fill="x", pady=4)
        self.gsc, self.gdrop = tk.StringVar(), tk.StringVar()
        for r, (lab, v) in enumerate((("Общий масштаб", self.gsc), ("Опускание при приседании", self.gdrop))):
            ttk.Label(gl, text=lab).grid(row=r, column=0, sticky="w", padx=4)
            sp = ttk.Spinbox(gl, textvariable=v, from_=-1, to=5, increment=0.05, width=7, command=self.apply_model)
            sp.grid(row=r, column=1, padx=4)
            sp.bind("<Return>", lambda e: self.apply_model())
            sp.bind("<FocusOut>", lambda e: self.apply_model())
        ttk.Button(left, text="Сбросить модели к стандартным", command=self.reset_models).pack(fill="x", padx=4, pady=6)
        ttk.Label(left, text="Игрок и рука от первого лица меняются\nв запущенной игре на лету. Руку можно\nсмещать, поворачивать, масштабировать\nи скрывать (пункт «hand» в списке).", style="Dim.TLabel").pack(padx=4)
        right = ttk.Frame(f)
        right.pack(side="left", fill="both", expand=True)
        bar = ttk.Frame(right)
        bar.pack(fill="x")
        ttk.Label(bar, text="Качание:").pack(side="left", padx=4)
        self.m_swing = tk.DoubleVar(value=0.0)
        ttk.Scale(bar, from_=-1.0, to=1.0, variable=self.m_swing, command=lambda v: self.redraw()).pack(side="left", padx=2)
        self.m_crouch = tk.BooleanVar()
        ttk.Checkbutton(bar, text="Присед", variable=self.m_crouch, command=self.redraw).pack(side="left", padx=8)
        ttk.Label(bar, text="ЛКМ — вращать · колесо — зум", style="Dim.TLabel").pack(side="right", padx=6)
        self.mcv = tk.Canvas(right, bg=BG0, highlightthickness=0)
        self.mcv.pack(fill="both", expand=True)
        self.mcv.bind("<Configure>", lambda e: self.redraw())
        self.mcv.bind("<ButtonPress-1>", lambda e: setattr(self, "_mdrag", (e.x, e.y, self.yaw, self.pitch)))
        self.mcv.bind("<B1-Motion>", self.mrotate)
        self.mcv.bind("<MouseWheel>", lambda e: self.mzoom(1 if e.delta > 0 else -1))
        self.mcv.bind("<Button-4>", lambda e: self.mzoom(1))
        self.mcv.bind("<Button-5>", lambda e: self.mzoom(-1))
        self.refresh_models()

    def model_items(self):
        return [p["id"] for p in self.doc.models["player"]["parts"]] + ["hand (рука от 1-го лица)"]

    def refresh_models(self):
        if not hasattr(self, "mlist"):
            return
        self.mlist.delete(0, "end")
        for n in self.model_items():
            self.mlist.insert("end", n)
        self._mi = min(self._mi, len(self.model_items()) - 1)
        self.mlist.selection_set(self._mi)
        pl = self.doc.models["player"]
        self._loading = True
        self.gsc.set("%g" % pl["scale"])
        self.gdrop.set("%g" % pl["crouch_drop"])
        self._loading = False
        self.fill_mform()
        self.redraw()

    def on_mlist(self, e):
        s = self.mlist.curselection()
        if s:
            self._mi = s[0]
            self.fill_mform()
            self.redraw()

    def cur_part(self):
        parts = self.doc.models["player"]["parts"]
        if self._mi < len(parts):
            return parts[self._mi]
        return dict(self.doc.models["hand"], id="hand", kind="hand")

    def fill_mform(self):
        p = self.cur_part()
        for lbl, fr in self.mrows.values():
            lbl.grid_remove()
            fr.grid_remove()
        self.m_en_cb.grid_remove()
        r = 0
        self._loading = True
        for k, vs in self.mv.items():
            if k in p:
                val = p[k] if isinstance(p[k], (list, tuple)) else [p[k]]
                for v, x in zip(vs, val):
                    v.set("%.4g" % x)
                lbl, fr = self.mrows[k]
                lbl.grid(row=r, column=0, sticky="w", padx=4, pady=2)
                fr.grid(row=r, column=1, pady=2)
                r += 1
        if p.get("kind") == "hand":
            self.m_en.set(bool(p.get("visible", True)))
            self.m_en_cb.config(text="Показывать руку")
        else:
            self.m_en.set(bool(p.get("enabled", True)))
            self.m_en_cb.config(text="Часть включена")
        self.m_en_cb.grid(row=r, column=0, columnspan=2, sticky="w", padx=4)
        self._loading = False

    def apply_model(self):
        if self._loading:
            return
        p = self.cur_part()
        pl = self.doc.models["player"]
        before = copy.deepcopy(self.doc.models)
        try:
            tgt = self.doc.models["hand"] if p.get("kind") == "hand" else p
            for k, vs in self.mv.items():
                if k in p:
                    vals = [float(v.get().replace(",", ".")) for v in vs]
                    tgt[k] = vals if len(vals) > 1 else vals[0]
            if p.get("kind") != "hand":
                p["enabled"] = bool(self.m_en.get())
            else:
                self.doc.models["hand"]["visible"] = bool(self.m_en.get())
            pl["scale"] = max(0.05, float(self.gsc.get().replace(",", ".")))
            pl["crouch_drop"] = float(self.gdrop.get().replace(",", "."))
        except ValueError:
            self.doc.models = before
            return
        if self.doc.models != before:
            self.doc.undo_st.append(json.dumps({"ui": self.doc.ui, "models": before}, ensure_ascii=False))
            del self.doc.undo_st[:-100]
            self.doc.redo_st.clear()
            self.touch()
            self.redraw()

    def reset_models(self):
        if messagebox.askyesno("Модели", "Вернуть стандартную геометрию игрока и руки?", parent=self):
            self.push()
            self.doc.models = C.M.default_models()
            self.touch()
            self.refresh_models()

    def mrotate(self, e):
        if self._mdrag:
            x, y, yaw, pitch = self._mdrag
            self.yaw = yaw + (e.x - x) * 0.01
            self.pitch = max(-1.4, min(1.4, pitch + (e.y - y) * 0.01))
            self.redraw()

    def mzoom(self, d):
        self.mz = max(.3, min(4.0, self.mz * (1.1 if d > 0 else 1 / 1.1)))
        self.redraw()

    def draw_model(self):
        c = self.mcv
        cw, ch = max(100, c.winfo_width()), max(100, c.winfo_height())
        c.delete("all")
        pl = self.doc.models["player"]
        boxes = C.model_boxes(pl, float(self.m_swing.get()), 1.0 if self.m_crouch.get() else 0.0)
        parts = pl["parts"]
        cur_id = parts[self._mi]["id"] if self._mi < len(parts) else "hand"
        if self._mi >= len(parts):                                         # рука: один кубоид
            hd = self.doc.models["hand"]
            h, sc_h = hd["half"], float(hd.get("scale", 1.0))
            rx, ry, rz = (math.radians(v) for v in hd.get("rot", (0, 0, 0)))
            px, py, pz = hd.get("pos", (0, 0, 0))

            def tr(v):                                                    # тот же порядок поворотов, что в игре: Ry · Rz · Rx
                x, y, z_ = v
                y, z_ = y * math.cos(rx) - z_ * math.sin(rx), y * math.sin(rx) + z_ * math.cos(rx)
                x, y = x * math.cos(rz) - y * math.sin(rz), x * math.sin(rz) + y * math.cos(rz)
                x, z_ = x * math.cos(ry) + z_ * math.sin(ry), -x * math.sin(ry) + z_ * math.cos(ry)
                return (x * sc_h + px, y * sc_h + py + 1.0, z_ * sc_h + pz)

            d0 = C.M.DEFAULT_HAND["half"]
            boxes = [("ref", [(sx * d0[0], sy * d0[1] + 1.0, sz * d0[2]) for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)]),
                     ("hand", [tr((sx * h[0], sy * h[1], sz * h[2])) for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)])]
        cy_, sy_ = math.cos(self.yaw), math.sin(self.yaw)
        cp, sp = math.cos(self.pitch), math.sin(self.pitch)
        sc = min(cw, ch) / 2.4 * self.mz

        def proj(p):
            x, y, z = p[0], p[1] - 0.9, p[2]
            x, z = x * cy_ + z * sy_, -x * sy_ + z * cy_
            y, z = y * cp - z * sp, y * sp + z * cp
            k = 1 / (1 + z * 0.15)
            return cw / 2 + x * sc * k, ch / 2 - y * sc * k

        for g in range(-3, 4):                                             # пол
            c.create_line(*proj((g * .3, 0, -.9)), *proj((g * .3, 0, .9)), fill="#2a2a2a")
            c.create_line(*proj((-.9, 0, g * .3)), *proj((.9, 0, g * .3)), fill="#2a2a2a")
        for pid, pts in boxes:
            col = "#ff6b4a" if pid == cur_id else "#4a4d52" if pid == "ref" else "#9aa0a6"
            for a, b in C.BOX_EDGES:
                c.create_line(*proj(pts[a]), *proj(pts[b]), fill=col, width=2 if pid == cur_id else 1)
        c.create_text(8, 8, anchor="nw", fill=FG2, text="Wireframe-превью. Красным — выбранная часть; тёмно-серым — стандартная рука для сравнения.")

    # ------------------------------------------------------------ клавиши (как в Unity)
    def on_key(self, e):
        L = key_letter(e)
        ctrl, shift = bool(e.state & 4), bool(e.state & 1)
        f = self.focus_get()
        typing = isinstance(f, (tk.Entry, ttk.Entry, ttk.Combobox, ttk.Spinbox, tk.Text))
        if e.keysym == "space":
            self.space = True
            if not typing:
                return "break"
        if e.keysym == "F1":
            return self.show_help()
        if e.keysym == "F5":
            self.play()
            return "break"
        if e.keysym == "F11":
            self.attributes("-fullscreen", not self.attributes("-fullscreen"))
            return "break"
        if ctrl and L == "S":
            self.save()
            return "break"
        if ctrl and L == "P":
            self.play()
            return "break"
        if ctrl and len(e.keysym) == 1 and e.keysym in "1234567":
            n = int(e.keysym)
            if n <= 3:
                self.nb.select(n - 1)
            elif n == 4:
                self.right.select(0)
            elif n == 5:
                self.tree.focus_set()
            elif n == 6:
                self.bnb.select(0)
            elif n == 7:
                self.bnb.select(1)
            return "break"
        if typing:
            if e.keysym == "Escape":
                self.cv.focus_set()
            return
        if (f is self.mlist or f is self.ptree) and not ctrl:
            return
        if ctrl:
            if (L == "Z" and shift) or L == "Y":
                self.redo()
            elif L == "Z":
                self.undo()
            elif L == "D":
                self.duplicate()
            elif L == "C":
                self.copy()
            elif L == "X":
                self.cut()
            elif L == "V":
                self.paste()
            elif L == "A":
                self.select_all()
            elif L == "N" and shift:
                self.add("button")
            elif e.keysym == "Up":
                self.move_order(1)
            elif e.keysym == "Down":
                self.move_order(-1)
            elif e.keysym in ("Prior", "Next"):
                self.next_scene(-1 if e.keysym == "Prior" else 1)
            elif L == "0" or e.keysym == "0":
                self.frame_view(True)
            return "break"
        step = 10 if shift else 1
        if L in ("Q", "W", "R"):
            self.set_tool(L)
        elif L == "T":
            self.set_tool("R")
        elif L == "F":
            self.frame_view()
        elif L == "G":
            self.snap = not self.snap
            self.redraw()
        elif L == "H":
            self.toggle_visible()
        elif e.keysym in ("Delete", "BackSpace"):
            self.delete()
        elif e.keysym == "F2":
            self.rename()
        elif e.keysym == "Escape":
            self.sel = []
            self.refresh_all()
        elif e.keysym == "Left":
            self.nudge(-step, 0)
        elif e.keysym == "Right":
            self.nudge(step, 0)
        elif e.keysym == "Up":
            self.nudge(0, -step)
        elif e.keysym == "Down":
            self.nudge(0, step)
        elif e.keysym in ("plus", "equal", "KP_Add"):
            self.zoom(self.cv.winfo_width() / 2, self.cv.winfo_height() / 2, 1)
        elif e.keysym in ("minus", "KP_Subtract"):
            self.zoom(self.cv.winfo_width() / 2, self.cv.winfo_height() / 2, -1)

    def show_help(self):
        top = tk.Toplevel(self)
        top.title("Горячие клавиши")
        top.configure(bg=BG1)
        set_icon(top)
        t = tk.Text(top, bg=BG0, fg=FG, relief="flat", font=("Consolas", 10), width=122, height=20, wrap="none")
        t.insert("1.0", HELP)
        t.config(state="disabled")
        t.pack(padx=8, pady=8)
        ttk.Button(top, text="Закрыть", command=top.destroy).pack(pady=(0, 8))
        dark_titlebar(top)
        return "break"

    def on_close(self):
        if self.doc.dirty:
            ans = messagebox.askyesnocancel("Выход", "Есть несохранённые изменения. Сохранить?", parent=self)
            if ans is None:
                return
            if ans:
                self.save()
        if self.running():
            self.proc.terminate()
        self.destroy()


if __name__ == "__main__":
    Editor().mainloop()
