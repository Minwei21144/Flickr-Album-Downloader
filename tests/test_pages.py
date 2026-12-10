import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin
from xml.etree import ElementTree as ET

from tools.build_pages import APP_REPOSITORY_URL, DEFAULT_URL, ROOT, build, release_assets


def asset(suffix):
    name = f"FlickrAlbumDownloader-8.0.1-{suffix}"
    return {"name": name, "size": 12345678, "state": "uploaded",
            "browser_download_url": f"{APP_REPOSITORY_URL}/releases/download/v8.0.1/{name}"}


def release():
    suffixes = ("windows-x64.exe", "windows-arm64.exe", "windows-x86.exe",
                "macos-arm64.app.zip", "macos-x64.app.zip", "linux-x64.AppImage", "linux-arm64.AppImage")
    return {"tag_name": "v8.0.1", "draft": False, "prerelease": False, "assets": list(map(asset, suffixes))}


class Page(HTMLParser):
    def __init__(self, folder):
        super().__init__()
        self.elements = []
        self.feed((folder / "index.html").read_text(encoding="utf-8"))
        self.close()

    def handle_starttag(self, tag, attrs):
        self.elements.append((tag, dict(attrs)))

    def find(self, element, **attrs):
        return [e for tag, e in self.elements if tag == element and all(e.get(k) == v for k, v in attrs.items())]


class DownloadPagesTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.output = Path(temp.name) / "public"

    def test_languages_downloads_and_discovery(self):
        data = release()
        build(data, self.output)
        expected = {f["browser_download_url"] for f in data["assets"]}
        urls = {"en": DEFAULT_URL, "zh-Hant": DEFAULT_URL + "zh-tw/"}
        alternates = dict(urls, **{"x-default": DEFAULT_URL})
        for lang, suffix, guide in (("en", "", ".md"), ("zh-Hant", "zh-tw", ".zh_TW.md")):
            with self.subTest(lang=lang):
                p = Page(self.output / suffix)
                self.assertTrue(p.find("html", lang=lang))
                self.assertTrue(p.find("link", rel="canonical", href=urls[lang]))
                self.assertEqual({a["hreflang"]: a["href"] for a in p.find("link", rel="alternate")}, alternates)
                switch = {a["hreflang"]: urljoin(urls[lang], a["href"]) for a in p.find("a") if "hreflang" in a}
                self.assertEqual(switch, urls)
                self.assertEqual([a["lang"] for a in p.find("a", **{"aria-current": "page"})], [lang])
                downloads = [a for a in p.find("a") if "/releases/download/" in a["href"]]
                self.assertCountEqual([a["href"] for a in downloads], expected)
                self.assertEqual(len({a["aria-label"] for a in downloads}), 7)
                self.assertTrue(p.find("a", href=f"{APP_REPOSITORY_URL}/blob/main/docs/macos-unsigned-install{guide}"))
                self.assertFalse(p.find("meta", name="google-site-verification"))
                screenshot = p.find("img", **{"class": "screenshot"})[0]
                self.assertTrue(screenshot["alt"])
                self.assertTrue(p.find("a", href=screenshot["src"]))
                self.assertEqual(urljoin(urls[lang], screenshot["src"]), DEFAULT_URL + "assets/app-screenshot.png")
        self.assertEqual((self.output / "assets/app-screenshot.png").read_bytes(),
                         (ROOT / "docs/images/app-screenshot.png").read_bytes())
        self.assertTrue((self.output / "assets/lucide-LICENSE.txt").is_file())
        locs = ET.parse(self.output / "sitemap.xml").findall(".//{http://www.sitemaps.org/schemas/sitemap/0.9}loc")
        self.assertCountEqual([loc.text for loc in locs], urls.values())

    def test_google_verification(self):
        with self.assertRaisesRegex(ValueError, "content value"):
            build(release(), self.output, verification='<meta content="wrong">')
        self.assertFalse(self.output.exists())
        for_token = "Example-token_123"
        build(release(), self.output, verification=for_token)
        for sub in ("", "zh-tw"):
            self.assertEqual(len(Page(self.output / sub).find("meta", name="google-site-verification", content=for_token)), 1)

    def test_release_must_be_complete_and_public(self):
        for field in ("draft", "prerelease"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                release_assets(dict(release(), **{field: True}))
        for change in ({"state": "open"}, {"size": 0}, {"name": "another-version.exe"},
                       {"browser_download_url": "https://example.org/untrusted.exe"}):
            data = release()
            data["assets"][0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                build(data, self.output)
            self.assertFalse(self.output.exists())

    def test_matching_mac_disk_images_are_preferred(self):
        data = release()
        data["assets"].append(asset("macos-x64.dmg"))
        with self.assertRaisesRegex(ValueError, "do not match"):
            release_assets(data)
        data["assets"].append(asset("macos-arm64.dmg"))
        build(data, self.output)
        for sub in ("", "zh-tw"):
            urls = [a["href"] for a in Page(self.output / sub).find("a")]
            self.assertEqual(sum(url.endswith(".dmg") for url in urls), 2)
            self.assertFalse(any(url.endswith(".app.zip") or "unsigned-install" in url for url in urls))
