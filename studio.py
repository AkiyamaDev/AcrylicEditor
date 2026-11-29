"""Acrylic Studio — визуальный редактор интерфейса и текстур (прототип).

Запуск:  py studio.py        (нужны только Python+tkinter и Pillow)
Каждое изменение сразу сохраняется в layout.json / textures/*.png, а запущенная
игра подхватывает их на лету (~0,5 с) — перезапускать ничего не нужно.
"""
import os
import shutil
import sys
import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox, ttk
import tkinter.font as tkfont

from PIL import Image, ImageTk

ROOT = os.path.dirname(os.path.abspath(sys.argv[0] if getattr(sys, "frozen", False) else __file__))
sys.path.insert(0, ROOT)
from voxel import layout as L                                  # noqa: E402  (чистый Python, без pyglet)

LAYOUT_PATH = os.path.join(ROOT, "layout.json")
TEX_DIR = os.path.join(ROOT, "textures")
RESOLUTIONS = ("1280x720", "1920x1080", "1024x768", "854x480", "800x600", "640x360")
BG = "#1e1713"


def hexcol(c, default="#ffffff"):
    c = L.clean_color(c)
    return "#%02x%02x%02x" % c[:3] if c else default


class PixelEditor(tk.Toplevel):
    """Простой пиксельный редактор PNG: карандаш, ластик, заливка, пипетка, отмена."""

    def __init__(self, master, path, on_saved):
        super().__init__(master)
        self.title(f"Пиксель-редактор — {os.path.basename(path)}")
        self.path, self.on_saved = path, on_saved
        self.img = Image.open(path).convert("RGBA")
        self.undo = []
        self.tool = tk.StringVar(value="pencil")
        self.color = (255, 255, 255, 255)
        self.auto = tk.BooleanVar(value=True)
        w, h = self.img.size
        self.zoom = max(2, min(32, 900 // w, 560 // h))
        bar = ttk.Frame(self)
        bar.pack(fill="x", padx=6, pady=4)
        for val, text in (("pencil", "Карандаш"), ("eraser", "Ластик"), ("fill", "Заливка"),
                          ("pick", "Пипетка")):
            ttk.Radiobutton(bar, text=text, value=val, variable=self.tool).pack(side="left", padx=3)
        self.swatch = tk.Label(bar, width=4, bg=hexcol(self.color), relief="sunken")
        self.swatch.pack(side="left", padx=6)
        ttk.Button(bar, text="Цвет…", command=self.pick_color).pack(side="left")
        ttk.Button(bar, text="Отменить (Ctrl+Z)", command=self.undo_last).pack(side="left", padx=6)
        ttk.Checkbutton(bar, text="сохранять сразу (в игре видно на лету)", variable=self.auto
                        ).pack(side="left", padx=6)
        ttk.Button(bar, text="Сохранить", command=self.save).pack(side="right")
        self.canvas = tk.Canvas(self, width=w * self.zoom, height=h * self.zoom, bg="#808080",
                                highlightthickness=0, cursor="crosshair")
        self.canvas.pack(padx=6, pady=6)
        self.canvas.bind("<Button-1>", self.paint)
        self.canvas.bind("<B1-Motion>", self.paint)
        self.canvas.bind("<ButtonRelease-1>", self.released)
        self.bind("<Control-z>", lambda e: self.undo_last())
        self.bind("<Control-s>", lambda e: self.save())
        self._stroke = False
        self.redraw()

    def pick_color(self):
        c = colorchooser.askcolor(color=hexcol(self.color), parent=self)[0]
        if c:
            self.color = (int(c[0]), int(c[1]), int(c[2]), 255)
            self.swatch.config(bg=hexcol(self.color))

    def redraw(self):
        w, h = self.img.size
        if getattr(self, "_checker", None) is None or self._checker.size != (w, h):   # шахматка под прозрачностью
            chk = Image.new("RGBA", (w, h))
            px = chk.load()
            for y in range(h):
                for x in range(w):
                    v = 150 if ((x // 4 + y // 4) % 2) else 110
                    px[x, y] = (v, v, v, 255)
            self._checker = chk
        bg = self._checker.copy()
        bg.alpha_composite(self.img)
        big = bg.resize((w * self.zoom, h * self.zoom), Image.NEAREST)
        self.photo = ImageTk.PhotoImage(big)
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, image=self.photo, anchor="nw")

    def _xy(self, e):
        x, y = e.x // self.zoom, e.y // self.zoom
        return (x, y) if 0 <= x < self.img.width and 0 <= y < self.img.height else None

    def paint(self, e):
        pos = self._xy(e)
        if pos is None:
            return
        if not self._stroke:
            self.undo.append(self.img.copy())
            self.undo = self.undo[-40:]
            self._stroke = True
        t = self.tool.get()
        if t == "pick":
            c = self.img.getpixel(pos)
            if c[3]:
                self.color = c
                self.swatch.config(bg=hexcol(c))
            return
        if t == "fill":
            self.flood(pos)
        else:
            self.img.putpixel(pos, (0, 0, 0, 0) if t == "eraser" else self.color)
        self.redraw()

    def flood(self, pos):
        target, new = self.img.getpixel(pos), self.color
        if target == new:
            return
        stack, px = [pos], self.img.load()
        while stack:
            x, y = stack.pop()
            if 0 <= x < self.img.width and 0 <= y < self.img.height and px[x, y] == target:
                px[x, y] = new
                stack += [(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)]

    def released(self, _):
        if self._stroke and self.auto.get():
            self.save()
        self._stroke = False

    def undo_last(self):
        if self.undo:
            self.img = self.undo.pop()
            self.redraw()
            if self.auto.get():
                self.save()

    def save(self):
        self.img.save(self.path)
        self.on_saved()


class Studio(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Acrylic Studio — редактор интерфейса (прототип)")
        self.geometry("1360x800")
        self.configure(bg=BG)
        self.status = tk.StringVar(value="Готово")
        self.view = (0, 0, 1.0)
        self.data, err = L.load_file(LAYOUT_PATH) if os.path.isfile(LAYOUT_PATH) else (None, "")
        if self.data is None:
            if err:
                messagebox.showwarning("layout.json", f"Не удалось прочитать файл:\n{err}\n\n"
                                       "Открыта стандартная раскладка.")
            self.data = L.default_layout()
            self.save()
        self.screen_name = tk.StringVar(value="menu")
        self.res = tk.StringVar(value=RESOLUTIONS[0])
        self.sel = None                      # выбранный элемент (dict)
        self._img_cache, self._drag = {}, None
        self.vars = {}
        self._build()
        self.refresh_all()
        self.bind("<Delete>", lambda e: self.delete_selected())
        for k, d in (("Left", (-1, 0)), ("Right", (1, 0)), ("Up", (0, -1)), ("Down", (0, 1))):
            self.bind(f"<{k}>", lambda e, d=d: self.nudge(*d))
        self.bind("<Control-d>", lambda e: self.duplicate())

    # ------------------------------------------------------------ данные
    @property
    def screen(self):
        return self.data["screens"].setdefault(self.screen_name.get(),
                                               {"enabled": True, "elements": []})

    @property
    def elements(self):
        return self.screen["elements"]

    def save(self):
        try:
            L.save_file(LAYOUT_PATH, self.data)
            self.status.set("Сохранено → игра обновится сама")
        except OSError as e:
            self.status.set(f"Ошибка сохранения: {e}")

    def changed(self):
        self.save()
        self.redraw()

    # ------------------------------------------------------------ интерфейс
    def _build(self):
        top = ttk.Frame(self)
        top.pack(fill="x", padx=6, pady=4)
        ttk.Label(top, text="Экран:").pack(side="left")
        cb = ttk.Combobox(top, state="readonly", width=24, textvariable=self.screen_name,
                          values=list(L.SCREENS))
        cb.pack(side="left", padx=4)
        cb.bind("<<ComboboxSelected>>", lambda e: (setattr(self, "sel", None), self.refresh_all()))
        self.replace_var = tk.BooleanVar()
        self.replace_chk = ttk.Checkbutton(top, text="Использовать мою раскладку", variable=self.replace_var,
                                           command=self.toggle_enabled)
        self.replace_chk.pack(side="left", padx=10)
        ttk.Label(top, text="Окно предпросмотра:").pack(side="left", padx=(16, 2))
        rc = ttk.Combobox(top, width=10, textvariable=self.res, values=RESOLUTIONS)
        rc.pack(side="left")
        rc.bind("<<ComboboxSelected>>", lambda e: self.redraw())
        rc.bind("<Return>", lambda e: self.redraw())
        for kind, text in (("button", "+ Кнопка"), ("text", "+ Текст"), ("rect", "+ Прямоугольник"),
                           ("panel", "+ Панель"), ("image", "+ Картинка")):
            ttk.Button(top, text=text, command=lambda k=kind: self.add(k)).pack(side="left", padx=2)
        ttk.Label(self, textvariable=self.status, anchor="w").pack(side="bottom", fill="x", padx=8)

        body = ttk.Frame(self)
        body.pack(fill="both", expand=True)
        left = ttk.Notebook(body, width=250)
        left.pack(side="left", fill="y", padx=4)
        # --- вкладка «Элементы»
        f1 = ttk.Frame(left)
        left.add(f1, text="Элементы")
        self.listbox = tk.Listbox(f1, exportselection=False, activestyle="none")
        self.listbox.pack(fill="both", expand=True, padx=2, pady=2)
        self.listbox.bind("<<ListboxSelect>>", self.on_list_select)
        row = ttk.Frame(f1)
        row.pack(fill="x")
        for text, cmd in (("Дубль", self.duplicate), ("Выше", lambda: self.move_z(1)),
                          ("Ниже", lambda: self.move_z(-1)), ("Удалить", self.delete_selected)):
            ttk.Button(row, text=text, width=7, command=cmd).pack(side="left", padx=1, pady=2)
        # --- вкладка «Текстуры»
        f2 = ttk.Frame(left)
        left.add(f2, text="Текстуры")
        self.texlist = tk.Listbox(f2, exportselection=False, activestyle="none")
        self.texlist.pack(fill="both", expand=True, padx=2, pady=2)
        self.texlist.bind("<Double-Button-1>", lambda e: self.draw_texture())
        for text, cmd in (("Рисовать выбранную (2×клик)", self.draw_texture),
                          ("Заменить файлом PNG…", self.replace_texture),
                          ("Добавить свою PNG…", self.add_texture),
                          ("Обновить список", self.refresh_textures)):
            ttk.Button(f2, text=text, command=cmd).pack(fill="x", padx=2, pady=1)

        # --- холст
        mid = ttk.Frame(body)
        mid.pack(side="left", fill="both", expand=True)
        self.canvas = tk.Canvas(mid, bg="#0d0a08", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True, padx=4, pady=4)
        self.canvas.bind("<Configure>", lambda e: self.redraw())
        self.canvas.bind("<Button-1>", self.canvas_down)
        self.canvas.bind("<B1-Motion>", self.canvas_move)
        self.canvas.bind("<ButtonRelease-1>", self.canvas_up)

        # --- свойства
        right = ttk.LabelFrame(body, text="Свойства", width=290)
        right.pack(side="right", fill="y", padx=4, pady=4)
        right.pack_propagate(False)
        self.prop_frame = right
        spec = (("id", "Имя", "entry"), ("type", "Тип", L.TYPES), ("anchor", "Якорь", list(L.ANCHORS)),
                ("x", "X (от якоря)", "num"), ("y", "Y (вниз)", "num"), ("w", "Ширина", "num"),
                ("h", "Высота", "num"), ("fill", "На весь экран", "check"), ("text", "Текст", "entry"),
                ("size", "Размер шрифта", "num"), ("align", "Выравнивание", ("left", "center", "right")),
                ("bold", "Жирный", "check"), ("shadow", "Тень", "check"),
                ("action", "Действие кнопки", L.ACTIONS), ("texture", "Текстура", None))
        for key, label, kind in spec:
            r = ttk.Frame(right)
            r.pack(fill="x", padx=4, pady=1)
            ttk.Label(r, text=label, width=15).pack(side="left")
            if kind == "check":
                v = tk.BooleanVar()
                w = ttk.Checkbutton(r, variable=v, command=lambda k=key: self.apply_prop(k))
            elif kind in ("entry", "num"):
                v = tk.StringVar()
                w = ttk.Entry(r, textvariable=v)
                w.bind("<Return>", lambda e, k=key: self.apply_prop(k))
                w.bind("<FocusOut>", lambda e, k=key: self.apply_prop(k))
            else:
                v = tk.StringVar()
                vals = list(kind) if kind else list(L.TEXTURE_KEYS)
                w = ttk.Combobox(r, textvariable=v, values=vals, state="normal" if key == "texture" else "readonly")
                w.bind("<<ComboboxSelected>>", lambda e, k=key: self.apply_prop(k))
                w.bind("<Return>", lambda e, k=key: self.apply_prop(k))
                if key == "texture":
                    self.tex_combo = w
            w.pack(side="left", fill="x", expand=True)
            self.vars[key] = v
        for key, label in (("color", "Цвет"), ("color2", "Цвет 2 (градиент)")):
            r = ttk.Frame(right)
            r.pack(fill="x", padx=4, pady=1)
            ttk.Label(r, text=label, width=15).pack(side="left")
            b = tk.Button(r, text="  выбрать…", relief="groove", command=lambda k=key: self.pick_color(k))
            b.pack(side="left", fill="x", expand=True)
            setattr(self, f"btn_{key}", b)
        ttk.Button(right, text="Убрать цвет 2", command=lambda: self.set_color("color2", None)).pack(
            fill="x", padx=4, pady=2)
        ttk.Button(right, text="Картинка для текстуры…", command=self.pick_element_image).pack(
            fill="x", padx=4, pady=2)
        ttk.Label(right, foreground="#a08060", wraplength=270, justify="left",
                  text="Мышь: тяните элемент, угловая точка меняет размер. Стрелки — сдвиг на 1 px, "
                       "Ctrl+D — дубль, Delete — удалить.").pack(padx=4, pady=8)

    # ------------------------------------------------------------ обновление
    def refresh_all(self):
        name = self.screen_name.get()
        self.replace_var.set(bool(self.screen.get("enabled", True)))
        self.replace_chk.config(text="Заменять стандартный экран" if name in L.REPLACE_SCREENS
                                else "Показывать мои элементы")
        self.refresh_list()
        self.refresh_textures()
        self.load_props()
        self.redraw()

    def refresh_list(self):
        self.listbox.delete(0, "end")
        for el in self.elements:
            self.listbox.insert("end", f"[{el['type']}] {el.get('id', '')}  {el.get('text', '')[:18]}")
        if self.sel in self.elements:
            i = self.elements.index(self.sel)
            self.listbox.selection_set(i)
            self.listbox.see(i)

    def refresh_textures(self):
        self.texlist.delete(0, "end")
        self.tex_files = []
        for dp, _, names in os.walk(TEX_DIR):
            for n in sorted(names):
                if n.lower().endswith(".png"):
                    self.tex_files.append(os.path.join(dp, n))
                    self.texlist.insert("end", os.path.relpath(os.path.join(dp, n), TEX_DIR))
        custom = [os.path.relpath(p, TEX_DIR).replace("\\", "/") for p in self.tex_files]
        self.tex_combo.config(values=list(L.TEXTURE_KEYS) + custom)

    def toggle_enabled(self):
        self.screen["enabled"] = bool(self.replace_var.get())
        self.save()

    def on_list_select(self, _):
        s = self.listbox.curselection()
        if s:
            self.sel = self.elements[s[0]]
            self.load_props()
            self.redraw()

    def load_props(self):
        el = self.sel
        for key, v in self.vars.items():
            if el is None:
                v.set(False if isinstance(v, tk.BooleanVar) else "")
            else:
                val = el.get(key, "" if not isinstance(v, tk.BooleanVar) else False)
                v.set(bool(val) if isinstance(v, tk.BooleanVar) else str(val))
        for key in ("color", "color2"):
            c = el.get(key) if el else None
            getattr(self, f"btn_{key}").config(bg=hexcol(c, "#2a2019") if c else "#2a2019",
                                               text="  выбрать…" if c else "  (нет)")

    def apply_prop(self, key):
        el = self.sel
        if el is None:
            return
        v = self.vars[key].get()
        if key in ("x", "y", "w", "h", "size"):
            try:
                v = float(v) if "." in str(v) else int(v)
            except ValueError:
                return
        if el.get(key) == v:
            return
        el[key] = v
        if key in ("id", "text", "type"):
            self.refresh_list()
        self.changed()

    def pick_color(self, key):
        cur = self.sel.get(key) if self.sel else None
        c = colorchooser.askcolor(color=hexcol(cur), parent=self)[0]
        if c:
            alpha = (cur[3] if cur and len(cur) > 3 else 255)
            a = simple_ask_alpha(self, alpha)
            self.set_color(key, [int(c[0]), int(c[1]), int(c[2]), a])

    def set_color(self, key, value):
        if self.sel is None:
            return
        self.sel[key] = value
        self.load_props()
        self.changed()

    def pick_element_image(self):
        if self.sel is None:
            return
        path = filedialog.askopenfilename(parent=self, filetypes=[("PNG", "*.png")])
        if path:
            rel = self.import_png(path)
            self.sel["texture"] = rel
            if self.sel["type"] not in ("button", "image"):
                self.sel["type"] = "image"
            self.refresh_textures()
            self.load_props()
            self.changed()

    # ------------------------------------------------------------ элементы
    def add(self, kind):
        el = L.new_element(kind)
        self.elements.append(el)
        self.sel = el
        self.refresh_list()
        self.load_props()
        self.changed()

    def duplicate(self):
        if self.sel:
            import copy
            el = copy.deepcopy(self.sel)
            el["id"] += "_copy"
            el["x"] += 12
            el["y"] += 12
            self.elements.append(el)
            self.sel = el
            self.refresh_list()
            self.changed()

    def delete_selected(self):
        if self.sel in self.elements and self.focus_get() in (self.canvas, self.listbox, self):
            self.elements.remove(self.sel)
            self.sel = None
            self.refresh_list()
            self.load_props()
            self.changed()

    def move_z(self, d):
        if self.sel in self.elements:
            i = self.elements.index(self.sel)
            j = max(0, min(len(self.elements) - 1, i + d))
            self.elements.insert(j, self.elements.pop(i))
            self.refresh_list()
            self.changed()

    def nudge(self, dx, dy):
        if self.sel and self.focus_get() in (self.canvas, self.listbox, self):
            self.sel["x"] += dx
            self.sel["y"] += dy
            self.load_props()
            self.changed()

    # ------------------------------------------------------------ текстуры
    def import_png(self, src):
        os.makedirs(TEX_DIR, exist_ok=True)
        name = os.path.basename(src)
        dst = os.path.join(TEX_DIR, name)
        if os.path.abspath(src) != os.path.abspath(dst):
            shutil.copyfile(src, dst)
        return name

    def selected_texture(self):
        s = self.texlist.curselection()
        return self.tex_files[s[0]] if s else None

    def draw_texture(self):
        p = self.selected_texture()
        if p:
            PixelEditor(self, p, self.after_texture_saved)

    def after_texture_saved(self):
        self._img_cache.clear()
        self.redraw()
        self.status.set("Текстура сохранена → игра перезагрузит её сама")

    def replace_texture(self):
        p = self.selected_texture()
        src = filedialog.askopenfilename(parent=self, filetypes=[("PNG", "*.png")]) if p else None
        if p and src:
            shutil.copyfile(src, p)
            self.after_texture_saved()

    def add_texture(self):
        src = filedialog.askopenfilename(parent=self, filetypes=[("PNG", "*.png")])
        if src:
            self.import_png(src)
            self.refresh_textures()

    # ------------------------------------------------------------ предпросмотр
    def preview_size(self):
        try:
            w, h = (int(v) for v in self.res.get().lower().split("x"))
            return max(320, w), max(240, h)
        except ValueError:
            return 1280, 720

    def geometry_of(self, el):
        W, H = self.preview_size()
        return L.resolve(el, W, H, L.ui_scale(W, H))

    def _tex_image(self, key, w, h):
        """Текстура кнопки/картинки в нужном размере (кэш по mtime)."""
        name = {"normal": "button.png", "large": "button_large.png", "small": "button_small.png",
                "square": "button_square.png"}.get(key, key)
        path = name if os.path.isabs(name) else os.path.join(TEX_DIR, name)
        if not os.path.isfile(path):
            return None
        ck = (path, os.path.getmtime(path), int(w), int(h))
        if ck not in self._img_cache:
            try:
                img = Image.open(path).convert("RGBA").resize((max(1, int(w)), max(1, int(h))), Image.NEAREST)
                self._img_cache[ck] = ImageTk.PhotoImage(img)
            except Exception:
                return None
        return self._img_cache[ck]

    def redraw(self):
        c = self.canvas
        c.delete("all")
        W, H = self.preview_size()
        u = L.ui_scale(W, H)
        cw, ch = max(50, c.winfo_width() - 20), max(50, c.winfo_height() - 20)
        s = min(cw / W, ch / H)
        ox, oy = (c.winfo_width() - W * s) / 2, (c.winfo_height() - H * s) / 2
        self.view = (ox, oy, s)
        c.create_rectangle(ox, oy, ox + W * s, oy + H * s, fill="#4a6b86", outline="#8a6a40", width=2)
        c.create_text(ox + 8, oy + H * s - 8, anchor="sw", fill="#9db7cc",
                      text="(фон — условный; в игре тут мир)", font=("Segoe UI", 8))
        self.handles = {}
        for el in self.elements:
            self.draw_el(c, el, W, H, u, ox, oy, s)
        if self.sel in self.elements:
            l, t, w, h = self.geometry_of(self.sel)
            if self.sel["type"] == "text":
                cx, cy = L.text_pos(self.sel, W, H, u)
                l, t, w, h = cx - 40 * u, cy - 12 * u, 80 * u, 24 * u
            x0, y0, x1, y1 = ox + l * s, oy + t * s, ox + (l + w) * s, oy + (t + h) * s
            c.create_rectangle(x0, y0, x1, y1, outline="#ffd24a", dash=(4, 3), width=2)
            c.create_rectangle(x1 - 6, y1 - 6, x1 + 6, y1 + 6, fill="#ffd24a", outline="")
            self.handle = (x1, y1)

    def draw_el(self, c, el, W, H, u, ox, oy, s):
        kind = el.get("type")
        col = hexcol(el.get("color"))
        if kind == "text":
            cx, cy = L.text_pos(el, W, H, u)
            ax = {"left": "w", "center": "center", "right": "e"}.get(el.get("align", "center"), "center")
            px = -max(6, L.font_px(el.get("size", 12), u) * 1.33) * s
            font = tkfont.Font(family="Segoe UI", size=int(min(-4, px)),
                               weight="bold" if el.get("bold") else "normal")
            txt = str(el.get("text", "")).replace("{version}", "0.0")
            if el.get("shadow"):
                c.create_text(ox + cx * s + 1, oy + cy * s + 1, text=txt, anchor=ax, font=font, fill="#000000")
            c.create_text(ox + cx * s, oy + cy * s, text=txt, anchor=ax, font=font, fill=col)
            return
        l, t, w, h = L.resolve(el, W, H, u)
        x0, y0, x1, y1 = ox + l * s, oy + t * s, ox + (l + w) * s, oy + (t + h) * s
        if kind == "rect":
            a = L.clean_color(el.get("color"), (0, 0, 0, 120))
            b = L.clean_color(el.get("color2"))
            self.draw_alpha_rect(c, x0, y0, x1, y1, a, b)
        elif kind == "panel":
            c.create_rectangle(x0 - 4 * s, y0 - 4 * s, x1 + 4 * s, y1 + 4 * s, fill="#0a0604", outline="")
            c.create_rectangle(x0, y0, x1, y1, fill="#38251a", outline="#8b6040", width=max(1, 2 * s))
        elif kind in ("button", "image"):
            tex = el.get("texture", "auto")
            key = tex if tex in ("normal", "large", "small", "square") else (
                L.button_texture_key(w, h, u) if tex == "auto" else tex)
            if kind == "image" and tex in L.TEXTURE_KEYS:
                key = None
            photo = self._tex_image(key, x1 - x0, y1 - y0) if key else None
            if photo:
                c.create_image(x0, y0, image=photo, anchor="nw")
            else:
                c.create_rectangle(x0, y0, x1, y1, fill="#38251a" if kind == "button" else "#555",
                                   outline="#8b6040", width=2)
                if kind == "image":
                    c.create_text((x0 + x1) / 2, (y0 + y1) / 2, text="нет картинки", fill="#bbb")
            if kind == "button":
                px = -max(6, L.font_px(el.get("size", 12), u) * 1.33) * s
                c.create_text((x0 + x1) / 2, (y0 + y1) / 2, text=el.get("text", ""), fill=col,
                              font=tkfont.Font(family="Segoe UI", size=int(min(-4, px))))

    def draw_alpha_rect(self, c, x0, y0, x1, y1, a, b):
        """Прямоугольник с прозрачностью/градиентом (a — низ, b — верх) через PIL."""
        w, h = max(1, int(x1 - x0)), max(1, int(y1 - y0))
        img = Image.new("RGBA", (1, h))
        for i in range(h):
            k = 1 - i / max(1, h - 1)                    # 1 вверху
            cc = a if b is None else tuple(int(a[j] + (b[j] - a[j]) * k) for j in range(4))
            img.putpixel((0, i), cc)
        photo = ImageTk.PhotoImage(img.resize((w, h)))
        self._keep = getattr(self, "_keep", [])[-60:] + [photo]
        c.create_image(x0, y0, image=photo, anchor="nw")

    # ------------------------------------------------------------ мышь на холсте
    def hit_test(self, mx, my):
        ox, oy, s = self.view
        W, H = self.preview_size()
        u = L.ui_scale(W, H)
        for el in reversed(self.elements):
            if el["type"] == "text":
                cx, cy = L.text_pos(el, W, H, u)
                l, t, w, h = cx - 60 * u, cy - 14 * u, 120 * u, 28 * u
            else:
                l, t, w, h = L.resolve(el, W, H, u)
            if ox + l * s <= mx <= ox + (l + w) * s and oy + t * s <= my <= oy + (t + h) * s:
                return el
        return None

    def canvas_down(self, e):
        self.canvas.focus_set()
        ox, oy, s = self.view
        if self.sel and hasattr(self, "handle") and abs(e.x - self.handle[0]) < 9 and abs(e.y - self.handle[1]) < 9 \
                and self.sel["type"] != "text" and not self.sel.get("fill"):
            self._drag = ("size", e.x, e.y, self.sel["w"], self.sel["h"])
            return
        el = self.hit_test(e.x, e.y)
        self.sel = el
        self.refresh_list()
        self.load_props()
        if el:
            self._drag = ("move", e.x, e.y, el["x"], el["y"])
        self.redraw()

    def canvas_move(self, e):
        if not self._drag or not self.sel:
            return
        ox, oy, s = self.view
        W, H = self.preview_size()
        u = L.ui_scale(W, H)
        kind, x0, y0, a, b = self._drag
        dx, dy = (e.x - x0) / (s * u), (e.y - y0) / (s * u)
        if kind == "move":
            self.sel["x"], self.sel["y"] = round(a + dx), round(b + dy)
        else:
            self.sel["w"], self.sel["h"] = max(2, round(a + dx * 2)), max(2, round(b + dy * 2))
        self.load_props()
        self.redraw()

    def canvas_up(self, _):
        if self._drag:
            self._drag = None
            self.save()


def simple_ask_alpha(master, current):
    from tkinter import simpledialog
    v = simpledialog.askinteger("Прозрачность", "Непрозрачность 0–255 (255 = полностью видно):",
                                parent=master, initialvalue=current, minvalue=0, maxvalue=255)
    return current if v is None else v


if __name__ == "__main__":
    Studio().mainloop()
