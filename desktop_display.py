"""Tk layout units and Windows display integration. No OS settings are changed."""
from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Display:
    scale: float
    available_width: int
    available_height: int
    work_origin: tuple[int, int] | None = None

    def px(self, logical: int) -> int:
        return round(logical * self.scale)

    def fit(self, width: int, height: int) -> tuple[int, int]:
        return min(self.px(width), self.available_width), min(self.px(height), self.available_height)

    def initial_geometry(self) -> str:
        width, height = self.fit(900, 760)
        geometry = f"{width}x{height}"
        if self.work_origin is not None:
            left, top = self.work_origin
            x = left + (self.available_width - width) // 2
            y = top + (self.available_height - height) // 2
            geometry += f"+{x}+{y}"
        return geometry


def enable_windows_dpi() -> None:
    # The EXE declares system awareness in its manifest. Do the same for python.exe
    # before creating any HWND. Windows handles moves to a differently scaled screen.
    if sys.platform == "win32":
        ctypes.windll.user32.SetProcessDPIAware()


def configure_display(root) -> Display:
    width, height = root.winfo_screenwidth(), root.winfo_screenheight()
    if sys.platform != "win32":
        return Display(1.0, width, height)

    user32 = ctypes.windll.user32
    hwnd = wintypes.HWND(root.winfo_id())
    get_dpi = getattr(user32, "GetDpiForWindow", None)
    dpi = (get_dpi(hwnd) if get_dpi else 0) or round(root.winfo_fpixels("1i"))
    root.tk.call("tk", "scaling", dpi / 72.0)

    class MonitorInfo(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("monitor", wintypes.RECT),
                    ("work", wintypes.RECT), ("flags", wintypes.DWORD)]

    user32.MonitorFromWindow.restype = wintypes.HANDLE
    monitor = user32.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
    info = MonitorInfo()
    info.size = ctypes.sizeof(info)
    origin = (0, 0)
    if monitor and user32.GetMonitorInfoW(wintypes.HANDLE(monitor), ctypes.byref(info)):
        origin = (info.work.left, info.work.top)
        width = info.work.right - info.work.left
        height = info.work.bottom - info.work.top
    frame = wintypes.RECT()
    if user32.AdjustWindowRectEx(ctypes.byref(frame), 0x00CF0000, False, 0):  # WS_OVERLAPPEDWINDOW
        width -= frame.right - frame.left
        height -= frame.bottom - frame.top
    return Display(dpi / 96.0, max(1, width), max(1, height), origin)


def install_windows_icons(root, path: Path) -> None:
    # Tk 8.6 selects fixed 16/32 px icons. Install the device-size frames on
    # the outer HWND; keep Tk's default icon for dialogs and as a fallback.
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    load = user32.LoadImageW
    load.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
                     ctypes.c_int, ctypes.c_int, wintypes.UINT]
    load.restype = wintypes.HICON
    send = user32.SendMessageW
    send.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    send.restype = wintypes.LPARAM
    icons = {}

    def apply(event):
        if event.widget is not root:
            return
        hwnd = int(root.wm_frame(), 0)
        for kind, metric in ((0, 49), (1, 11)):  # ICON_SMALL/SM_CXSMICON, ICON_BIG/SM_CXICON
            if kind not in icons:
                size = user32.GetSystemMetrics(metric)
                icons[kind] = load(None, str(path), 1, size, size, 0x10)  # IMAGE_ICON, LR_LOADFROMFILE
            if icons[kind]:
                send(hwnd, 0x0080, kind, icons[kind])  # WM_SETICON

    def release(event):
        if event.widget is root:
            for handle in icons.values():
                if handle:
                    user32.DestroyIcon(wintypes.HICON(handle))
            icons.clear()

    root.bind("<Map>", apply, add="+")
    root.bind("<Destroy>", release, add="+")
