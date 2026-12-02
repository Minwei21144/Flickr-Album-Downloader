import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

import flickr_album_downloader as app
from desktop_display import Display
from tools import generate_icons as icons


class DisplayTests(unittest.TestCase):
    def test_logical_units_follow_windows_scale(self):
        for scale in (1, 1.25, 1.5, 1.75, 2, 2.5, 3):
            with self.subTest(scale=scale):
                display = Display(scale, 3840, 2100)
                self.assertEqual(display.fit(900, 760), (round(900 * scale), min(2100, round(760 * scale))))
                self.assertEqual(display.px(16), int(16 * scale))

    def test_initial_and_minimum_geometry_fit_work_area(self):
        display = Display(2, 1250, 630, (0, 40))
        self.assertEqual(display.initial_geometry(), "1250x630+0+40")
        self.assertEqual(display.fit(820, 680), (1250, 630))
        self.assertEqual(Display(1, 1900, 1000, (-1920, 0)).initial_geometry(), "900x760+-1420+120")


class IconTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.build = Path(tmp.name) / "icons"
        for platform in ("macos", "linux"):
            icons.generate(Path(tmp.name) / "assets", cls.build, platform)

    def test_shipped_windows_icon_contains_native_alpha_frames(self):
        with Image.open(app.app_asset_path("icon.ico")) as ico:
            self.assertEqual(ico.ico.sizes(), {(s, s) for s in icons.WINDOWS_SIZES})
            for size in icons.WINDOWS_SIZES:
                frame = ico.ico.getimage((size, size))
                self.assertEqual(frame.getpixel((0, 0))[3], 0)
                self.assertEqual(frame.getchannel("A").getextrema(), (0, 255))
                self.assertGreater(frame.getpixel((size // 2, size // 3))[0], 235)
            tiny = ico.ico.getimage((16, 16))
            self.assertNotEqual(tiny.tobytes(), ico.ico.getimage((256, 256)).resize(tiny.size).tobytes())

    def test_retina_iconset_has_all_ten_slots(self):
        iconset = self.build / "icon.iconset"
        for points in icons.MAC_POINTS:
            for scale, suffix in ((1, ""), (2, "@2x")):
                with Image.open(iconset / f"icon_{points}x{points}{suffix}.png") as frame:
                    self.assertEqual(frame.size, (points * scale,) * 2)
        with Image.open(iconset / "icon_16x16@2x.png") as retina, Image.open(iconset / "icon_32x32.png") as normal:
            self.assertNotEqual(retina.tobytes(), normal.tobytes())

    def test_linux_hicolor_dimensions_match_directory(self):
        for size in icons.LINUX_SIZES:
            with Image.open(self.build / "hicolor" / f"{size}x{size}" / "apps" / f"{icons.ICON_NAME}.png") as frame:
                self.assertEqual(frame.size, (size, size))
                self.assertEqual(frame.mode, "RGBA")


@unittest.skipUnless(sys.platform == "win32" and os.environ.get("FLICKR_GUI_TESTS") == "1",
                     "requires a Windows desktop and FLICKR_GUI_TESTS=1")
class NativeWindowsTests(unittest.TestCase):
    def test_real_window_dpi_geometry_and_native_icon_sizes(self):
        import ctypes
        from ctypes import wintypes

        class IconInfo(ctypes.Structure):
            _fields_ = [("icon", wintypes.BOOL), ("x", wintypes.DWORD), ("y", wintypes.DWORD),
                        ("mask", wintypes.HBITMAP), ("color", wintypes.HBITMAP)]

        class Bitmap(ctypes.Structure):
            _fields_ = [("type", wintypes.LONG), ("width", wintypes.LONG), ("height", wintypes.LONG),
                        ("stride", wintypes.LONG), ("planes", wintypes.WORD), ("bits", wintypes.WORD),
                        ("pixels", ctypes.c_void_p)]

        app.enable_windows_dpi()
        root = app.tk.Tk()
        self.addCleanup(root.destroy)
        root.withdraw()
        root.attributes("-alpha", 0)
        with patch.object(app, "load_config", return_value={}), patch.object(app.DownloaderApp, "_start_update_check"):
            gui = app.DownloaderApp(root, "en")
            root.deiconify()
            root.update()
            hwnd = wintypes.HWND(int(root.wm_frame(), 0))
            user32 = ctypes.windll.user32
            self.assertAlmostEqual(gui.display.scale, user32.GetDpiForWindow(hwnd) / 96)
            self.assertAlmostEqual(float(root.tk.call("tk", "scaling")), gui.display.scale * 96 / 72, delta=0.02)
            self.assertEqual((root.winfo_width(), root.winfo_height()), gui.display.fit(900, 760))
            for widget in (gui.confirm_button, gui.fallback_check, gui.log_text, gui.check_updates_link):
                self.assertTrue(widget.winfo_ismapped())
                self.assertLessEqual(widget.winfo_rootx() + widget.winfo_width(), root.winfo_rootx() + root.winfo_width())
                self.assertLessEqual(widget.winfo_rooty() + widget.winfo_height(), root.winfo_rooty() + root.winfo_height())
            user32.SendMessageW.restype = wintypes.LPARAM
            for kind, metric in ((0, 49), (1, 11)):
                handle = user32.SendMessageW(hwnd, 0x007F, kind, 0)  # WM_GETICON
                info = IconInfo()
                self.assertTrue(user32.GetIconInfo(wintypes.HICON(handle), ctypes.byref(info)))
                try:
                    bmp = Bitmap()
                    gdi = ctypes.windll.gdi32
                    self.assertTrue(gdi.GetObjectW(wintypes.HBITMAP(info.color), ctypes.sizeof(bmp), ctypes.byref(bmp)))
                    self.assertEqual((bmp.width, bmp.height), (user32.GetSystemMetrics(metric),) * 2)
                finally:
                    for bitmap in (info.mask, info.color):
                        ctypes.windll.gdi32.DeleteObject(wintypes.HBITMAP(bitmap))
