"""Клавиши и курсор. На Windows состояние клавиш опрашивается напрямую (GetAsyncKeyState),
поэтому «залипнуть» от потерянного события отпускания клавиши теперь невозможно."""
import sys

VK = {"forward": 0x57, "back": 0x53, "left": 0x41, "right": 0x44,
      "jump": 0x20, "sprint": 0x11, "sneak": 0x10}

_u32 = None
if sys.platform == "win32":
    try:
        import ctypes
        from ctypes import wintypes
        _u32 = ctypes.windll.user32
        _u32.GetForegroundWindow.restype = wintypes.HWND
        _u32.GetAsyncKeyState.argtypes = [ctypes.c_int]
        _u32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        _u32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    except Exception:
        _u32 = None


def _hwnd(win):
    h = getattr(win, "_hwnd", None)
    return getattr(h, "value", h)


class KeyState:
    def __init__(self, window):
        self.win = window
        self.ks = None
        if _u32 is None:
            from pyglet.window import key
            self.key = key
            self.ks = key.KeyStateHandler()
            window.push_handlers(self.ks)

    def focused(self):
        if _u32 is None:
            return True
        h = _hwnd(self.win)
        return h is None or _u32.GetForegroundWindow() == h

    def get(self, name):
        if _u32 is not None:
            return bool(_u32.GetAsyncKeyState(VK[name]) & 0x8000) and self.focused()
        k, ks = self.key, self.ks
        if name == "sprint":
            return bool(ks[k.LCTRL] or ks[k.RCTRL])
        if name == "sneak":
            return bool(ks[k.LSHIFT] or ks[k.RSHIFT])
        return bool(ks[{"forward": k.W, "back": k.S, "left": k.A, "right": k.D, "jump": k.SPACE}[name]])

    def movement(self):
        g = self.get
        return dict(fwd=int(g("forward")) - int(g("back")), strafe=int(g("right")) - int(g("left")),
                    jump=g("jump"), sprint=g("sprint"), sneak=g("sneak"))


NO_INPUT = dict(fwd=0, strafe=0, jump=False, sprint=False, sneak=False)


def center_cursor(win):
    """Ставит системный курсор в центр окна (туда, где прицел)."""
    try:
        if _u32 is not None:
            h = _hwnd(win)
            if h:
                rc = wintypes.RECT()
                _u32.GetClientRect(h, ctypes.byref(rc))
                pt = wintypes.POINT(rc.right // 2, rc.bottom // 2)
                _u32.ClientToScreen(h, ctypes.byref(pt))
                _u32.SetCursorPos(pt.x, pt.y)
                return
        win.set_mouse_position(win.width // 2, win.height // 2)
    except Exception:
        pass
