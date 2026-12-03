"""Screenshots of the KOMPAS document window ONLY (never the whole screen)."""
from __future__ import annotations
import ctypes
import os
import time

import win32con
import win32gui
import win32ui
from PIL import Image, ImageChops, ImageGrab

from . import core
from .reg import tool, no_com

SHOT_DIR = os.environ.get("KOMPAS_SHOT_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "shots"))


def _frame_hwnd():
    d = core.active_doc()
    return int(d.DocumentFrames.Item(0).GetHWND())


def _print_window(hwnd):
    l, t, r, b = win32gui.GetClientRect(hwnd)
    w, h = r - l, b - t
    if w <= 0 or h <= 0:
        raise RuntimeError("window has zero size (minimized?)")
    hdc = win32gui.GetWindowDC(hwnd)
    src = win32ui.CreateDCFromHandle(hdc)
    mem = src.CreateCompatibleDC()
    bmp = win32ui.CreateBitmap()
    bmp.CreateCompatibleBitmap(src, w, h)
    mem.SelectObject(bmp)
    ok = ctypes.windll.user32.PrintWindow(hwnd, mem.GetSafeHdc(), 3)  # PW_CLIENTONLY | PW_RENDERFULLCONTENT
    info = bmp.GetInfo()
    bits = bmp.GetBitmapBits(True)
    img = Image.frombuffer("RGB", (info["bmWidth"], info["bmHeight"]), bits, "raw", "BGRX", 0, 1)
    mem.DeleteDC(); src.DeleteDC(); win32gui.ReleaseDC(hwnd, hdc); win32gui.DeleteObject(bmp.GetHandle())
    return bool(ok), img


def _blank(img: Image.Image) -> bool:
    ex = img.convert("L").getextrema()
    return ex[0] == ex[1]


def _grab_screen_rect(hwnd):
    root = win32gui.GetAncestor(hwnd, win32con.GA_ROOT)
    if win32gui.IsIconic(root):
        win32gui.ShowWindow(root, win32con.SW_RESTORE)
    win32gui.SetForegroundWindow(root)
    time.sleep(0.6)
    l, t = win32gui.ClientToScreen(hwnd, (0, 0))
    r, b = win32gui.ClientToScreen(hwnd, win32gui.GetClientRect(hwnd)[2:])
    return ImageGrab.grab(bbox=(l, t, r, b))  # only the rectangle of the KOMPAS document window


@tool
def screenshot(name: str = "shot", zoom_all: bool = True, foreground: bool = False, crop: list | None = None) -> dict:
    """Capture ONLY the KOMPAS document window (drawing/model area) to a PNG so the result can be inspected visually.
    Returns {path}; open it with the Read tool. zoom_all fits everything first. foreground=True brings KOMPAS to the
    front and grabs that screen rectangle (use if the default PrintWindow capture is blank). crop=[x1,y1,x2,y2] in
    pixels of the captured image to cut a region (to zoom into details)."""
    hwnd = _frame_hwnd()
    if zoom_all:
        try:
            core.active_doc().DocumentFrames.Item(0).ZoomPrevNextOrAll(2)
            time.sleep(0.4)
        except Exception:
            pass
    method = "PrintWindow"
    img = None
    if not foreground:
        ok, img = _print_window(hwnd)
        if not ok or _blank(img):
            img = None
    if img is None:
        img = _grab_screen_rect(hwnd)
        method = "screen-rect of the KOMPAS window"
    if crop:
        img = img.crop(tuple(int(v) for v in crop))
    os.makedirs(SHOT_DIR, exist_ok=True)
    path = os.path.join(SHOT_DIR, f"{name}.png")
    img.save(path)
    return {"path": path, "size": list(img.size), "method": method}


def _kompas_pid():
    """PID of KOMPAS.exe found without COM (so it works while a COM call is blocked)."""
    import win32api, win32process
    for pid in win32process.EnumProcesses():
        try:
            h = win32api.OpenProcess(0x1000 | 0x0010, False, pid)  # QUERY_LIMITED_INFORMATION | VM_READ
            try:
                name = win32process.GetModuleFileNameEx(h, 0)
            finally:
                win32api.CloseHandle(h)
            if name.lower().endswith("kompas.exe"):
                return pid
        except Exception:
            continue
    raise RuntimeError("KOMPAS.exe process not found")


@tool
@no_com
def dialogs() -> list:
    """List visible top-level windows/dialogs of the KOMPAS process (title, class, buttons/static texts). Use when a
    call hangs: KOMPAS may be waiting for an answer in a modal dialog. Does not touch other applications."""
    import win32process
    pid = _kompas_pid()
    res = []

    def children(h):
        out = []
        def cb(ch, _):
            try:
                out.append({"class": win32gui.GetClassName(ch), "text": win32gui.GetWindowText(ch)[:120], "hwnd": ch})
            except Exception:
                pass
            return True
        try:
            win32gui.EnumChildWindows(h, cb, None)
        except Exception:
            pass
        return [c for c in out if c["text"]]

    def top(h, _):
        try:
            if win32gui.IsWindowVisible(h) and win32process.GetWindowThreadProcessId(h)[1] == pid:
                title = win32gui.GetWindowText(h)
                cls = win32gui.GetClassName(h)
                if title or cls == "#32770":
                    res.append({"hwnd": h, "title": title, "class": cls, "controls": children(h)[:25]})
        except Exception:
            pass
        return True
    win32gui.EnumWindows(top, None)
    return res


@tool
@no_com
def dialog_click(title_contains: str, button_text: str) -> str:
    """Click a button (by its caption, e.g. 'OK', 'Да', 'Нет', 'Отмена') in a KOMPAS dialog whose title contains the
    given text. Only windows of the KOMPAS process are considered."""
    for dlg in dialogs():
        if title_contains.lower() in dlg["title"].lower():
            for c in dlg["controls"]:
                if c["class"] == "Button" and button_text.lower() in c["text"].lower().replace("&", ""):
                    win32gui.PostMessage(c["hwnd"], win32con.BM_CLICK, 0, 0)
                    return f"clicked '{c['text']}' in '{dlg['title']}'"
    raise RuntimeError("dialog or button not found")
