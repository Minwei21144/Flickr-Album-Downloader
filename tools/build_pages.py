"""Build the download site from an actual, published GitHub release."""

import argparse
import json
import os
import re
import shutil
import sys
from html import escape
from pathlib import Path
from string import Template
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app_metadata import APP_REPOSITORY, APP_REPOSITORY_URL

SITE = ROOT / "site"
OWNER, REPO_NAME = APP_REPOSITORY.split("/")
DEFAULT_URL = f"https://{OWNER.lower()}.github.io/{REPO_NAME}/"
PLATFORMS = (
    ("windows", "Windows", "monitor", ("x64", "arm64", "x86"), ("exe",)),
    ("macos", "macOS", "laptop", ("arm64", "x64"), ("dmg", "app.zip")),
    ("linux", "Linux", "terminal", ("x64", "arm64"), ("AppImage",)),
)


def release_assets(release):
    tag = release["tag_name"]
    if release["draft"] or release["prerelease"] or not re.fullmatch(r"v\d+\.\d+\.\d+", tag):
        raise ValueError("A published stable release with a vX.Y.Z tag is required")
    files = {f["name"]: f for f in release["assets"] if f["state"] == "uploaded" and f["size"] > 0}
    builds = {}
    for platform, _, _, architectures, extensions in PLATFORMS:
        for arch in architectures:
            prefix = f"FlickrAlbumDownloader-{tag[1:]}-{platform}-{arch}."
            for ext in extensions:
                name = prefix + ext
                if name not in files:
                    continue
                file = files[name]
                url = f"{APP_REPOSITORY_URL}/releases/download/{tag}/{name}"
                if file["browser_download_url"] != url:
                    raise ValueError(f"Unexpected download URL for {name}")
                builds[platform, arch] = (url, ext, file["size"])
                break
            else:
                raise ValueError(f"Missing release asset: {platform}-{arch}")
    if builds["macos", "arm64"][1] != builds["macos", "x64"][1]:
        raise ValueError("macOS installers do not match; check the release assets")
    return builds


def arch_name(platform, arch, lang):
    if platform == "macos":
        if arch == "arm64":
            return "Apple silicon" if lang == "en" else "Apple 晶片"
        return "Intel x64"
    if arch == "x86":
        return "x86 (32-bit)" if lang == "en" else "x86（32 位元）"
    return "ARM64" if arch == "arm64" else "x64"


def link(url, label, aria=None):
    name = f' aria-label="{escape(aria)}"' if aria else ""
    return f'<a href="{escape(url)}"{name}>{escape(label)}</a>'


def platform_sections(builds, lang, copy, root, template):
    sections = []
    for platform, system, icon, (first, *others), _ in PLATFORMS:
        arch = arch_name(platform, first, lang)
        url, kind, size = builds[platform, first]
        extra = []
        for alt in others:
            name = arch_name(platform, alt, lang)
            extra.append(link(builds[platform, alt][0], name, copy["download_label"].format(system=system, arch=name)))
        sections.append(template.substitute(
            root=root, platform_class=platform, platform_id=platform, icon=icon, system=system,
            kind={"exe": ".exe", "dmg": ".dmg", "app.zip": ".app.zip", "AppImage": "AppImage"}[kind],
            size=f"{size / 1_000_000:.1f}", url=escape(url),
            download_label=escape(copy["download_label"].format(system=system, arch=arch)),
            button=escape(copy["button"].format(arch=arch)), alternatives=" ".join(extra),
        ))
    return "\n".join(sections)


def build(release, output, base_url=DEFAULT_URL, verification=""):
    builds = release_assets(release)
    tag = release["tag_name"]
    base = base_url.rstrip("/") + "/"
    parsed = urlsplit(base)
    if parsed.scheme != "https" or not parsed.netloc or parsed.query or parsed.fragment:
        raise ValueError("Expected an absolute HTTPS Pages base URL")
    verification = verification.strip()
    if verification and not re.fullmatch(r"[A-Za-z0-9_-]+", verification):
        raise ValueError("GOOGLE_SITE_VERIFICATION must be the content value, not the whole HTML tag")
    meta = f'<meta name="google-site-verification" content="{verification}">' if verification else ""
    assets = output / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    for source, name in ((SITE / "site.css", "site.css"), (SITE / "icons.svg", "icons.svg"),
                         (SITE / "lucide-LICENSE.txt", "lucide-LICENSE.txt"),
                         (ROOT / "assets/icon.png", "app-icon.png"),
                         (ROOT / "docs/images/app-screenshot.png", "app-screenshot.png")):
        shutil.copyfile(source, assets / name)
    page = Template((SITE / "page.html").read_text(encoding="utf-8"))
    platform = Template((SITE / "platform.html").read_text(encoding="utf-8"))
    translations = json.loads((SITE / "copy.json").read_text(encoding="utf-8"))
    sitemap = ET.Element("urlset", xmlns="http://www.sitemaps.org/schemas/sitemap/0.9")
    for lang, suffix, root in (("en", "", "./"), ("zh-Hant", "zh-tw/", "../")):
        copy = translations[lang]
        language_links = []
        for code, label, path in (("en", "English", ""), ("zh-Hant", "繁體中文", "zh-tw/")):
            current = ' aria-current="page"' if lang == code else ""
            language_links.append(f'<a lang="{code}" hreflang="{code}" href="{root}{path}"{current}>{label}</a>')
        unsigned = builds["macos", "arm64"][1] == "app.zip"
        guide = "docs/macos-unsigned-install" + ("" if lang == "en" else ".zh_TW") + ".md"
        fields = {k: escape(v) for k, v in copy.items()}
        fields.update(lang=lang, root=root, local_home="./", repo=APP_REPOSITORY_URL, tag=tag,
                      canonical=escape(base + suffix), english_url=escape(base), chinese_url=escape(base + "zh-tw/"),
                      verification=meta, release_url=f"{APP_REPOSITORY_URL}/releases/tag/{tag}",
                      mac_install=fields["mac_zip" if unsigned else "mac_dmg"],
                      mac_guide=link(f"{APP_REPOSITORY_URL}/blob/main/{guide}", copy["mac_guide_text"]) if unsigned else "",
                      language_links=" ".join(language_links), platforms=platform_sections(builds, lang, copy, root, platform))
        folder = output / suffix
        folder.mkdir(exist_ok=True)
        (folder / "index.html").write_text(page.substitute(fields), encoding="utf-8")
        ET.SubElement(ET.SubElement(sitemap, "url"), "loc").text = base + suffix
    ET.ElementTree(sitemap).write(output / "sitemap.xml", encoding="utf-8", xml_declaration=True)
    print(f"Built English and Traditional Chinese pages for {tag} ({len(builds)} downloads)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", type=Path, required=True, help="GitHub REST release JSON")
    parser.add_argument("--output", type=Path, default=ROOT / "build/pages")
    parser.add_argument("--base-url", default=DEFAULT_URL)
    args = parser.parse_args()
    build(json.loads(args.release.read_text(encoding="utf-8-sig")), args.output, args.base_url,
          os.environ.get("GOOGLE_SITE_VERIFICATION", ""))
