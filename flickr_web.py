"""Read the album information and slide lists published by Flickr's web pages."""

import json
import re
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import parse_qs, urljoin, urlsplit


@dataclass(frozen=True)
class SizeItem:
    label: str
    width: int
    height: int
    source: str
    preferred_extension: str | None = None
    download_page: str | None = None

    @property
    def longest_edge(self) -> int:
        return max(self.width, self.height)

    @property
    def pixel_count(self) -> int:
        return self.width * self.height

    @property
    def is_original(self) -> bool:
        return self.label.lower() == "original"


@dataclass(frozen=True)
class PhotoItem:
    photo_id: str
    title: str
    sizes: tuple[SizeItem, ...] = ()
    thumbnail_url: str | None = None
    media: str = "photo"


def nonnegative_int(value):
    if isinstance(value, (int, str)) and str(value).isascii() and str(value).isdigit():
        return int(value)
    return None


class AlbumPage(HTMLParser):
    def __init__(self, page: str, album_id: str | None):
        super().__init__()
        self.next_href = None
        self.album_id = album_id
        self.total = None
        self.videos = None
        self.can_download = None
        self.public = False
        self.feed(page)
        self.close()

    def handle_starttag(self, tag, attrs):
        if tag == "link":
            a = dict(attrs)
            if "next" in (a.get("rel") or "").lower().split():
                self.next_href = a.get("href")

    def handle_data(self, data):
        m = re.search(r"\bmodelExport\s*[:=]\s*(?=\{)", data)
        if not m:
            return
        try:
            export, _ = json.JSONDecoder().raw_decode(data, m.end())
        except ValueError:
            return
        main = export.get("main")
        if not isinstance(main, dict) or not isinstance(main.get("set-models"), list):
            return
        for entry in main["set-models"]:
            if not isinstance(entry, dict):
                continue
            album = entry.get("data")
            if not isinstance(album, dict):
                continue
            album_id = str(album.get("id", ""))
            if not re.fullmatch(r"[0-9]+", album_id) or self.album_id not in (None, album_id):
                continue
            self.album_id = album_id
            listing = album.get("photoPageList")
            listing = listing.get("data") if isinstance(listing, dict) else None
            self.total = nonnegative_int(listing.get("totalItems")) if isinstance(listing, dict) else None
            self.videos = nonnegative_int(album.get("videoCount"))
            photos = nonnegative_int(album.get("photoCount"))
            if self.total is None and photos is not None and self.videos is not None:
                self.total = photos + self.videos
            self.public = self.total is not None and nonnegative_int(album.get("publicPhotosCount")) == self.total
            self.can_download = album.get("canDownload")
            return


class _Slides(HTMLParser):
    def __init__(self, album_id):
        super().__init__()
        self.album_id = album_id
        self.titles = {}
        self.arrays = {}

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        a = dict(attrs)
        if "slide" not in (a.get("class") or "").split():
            return
        path = urlsplit(a.get("href") or "").path
        match = re.fullmatch(r"(/photos/[^/]+/([0-9]+))/in/(?:album|set)-([0-9]+)/?", path)
        index = nonnegative_int(a.get("data-slideshow-position"))
        if match and match[3] == self.album_id and index is not None:
            self.titles[index] = (match[2], a.get("title") or match[2], "https://www.flickr.com" + match[1])

    def handle_data(self, data):
        # Only decode the player's two JSON arrays. Never run its JavaScript.
        for match in re.finditer(r"\b(?:var\s+|window\.)(photoIds|photoSizes)\s*=\s*(?=\[)", data):
            try:
                items, _ = json.JSONDecoder().raw_decode(data, match.end())
            except ValueError:
                continue
            self.arrays[match[1]] = items


def _slide_size(item, photo_url):
    if not isinstance(item, dict):
        return None
    source = item.get("source")
    if not isinstance(source, str):
        return None
    url = urlsplit("https:" + source if source.startswith("//") else source)
    host = url.hostname or ""
    static = host.endswith((".staticflickr.com", ".static.flickr.com"))
    video = url.path.lower().endswith((".mp4", ".m4v", ".mov")) or "/play/" in url.path
    if url.scheme != "https" or not (static or (video and host.endswith(".flickr.com"))):
        return None
    width, height = nonnegative_int(item.get("width")), nonnegative_int(item.get("height"))
    if not width or not height:
        return None
    key = item.get("key")
    if not isinstance(key, str) or not re.fullmatch(r"[a-z0-9]+", key):
        return None
    original = key == "o" or str(item.get("label")).lower() == "original"
    label = "Original" if original else f"{max(width, height)}px"
    # A CDN display URL can return a 1024px preview even when labeled Original.
    download_page = None if video else f"{photo_url}/sizes/{key}/"
    return SizeItem(label, width, height, url.geturl(), ".mp4" if video else None, download_page)


def public_slides(page: str, album_id: str) -> list[PhotoItem]:
    parser = _Slides(album_id)
    parser.feed(page)
    parser.close()
    photos = []
    seen = set()
    for i, (value, entries) in enumerate(zip(parser.arrays.get("photoIds", []), parser.arrays.get("photoSizes", []))):
        photo_id = str(value)
        slide = parser.titles.get(i)
        if not slide or slide[0] != photo_id or photo_id in seen or not isinstance(entries, list):
            continue
        sizes = tuple(s for entry in entries if (s := _slide_size(entry, slide[2])) is not None)
        if not sizes:
            continue
        videos = tuple(s for s in sizes if s.preferred_extension)
        thumb = next((s.source for s in sizes if not s.preferred_extension), None)
        photos.append(PhotoItem(photo_id, slide[1], videos or sizes, thumb, "video" if videos else "photo"))
        seen.add(photo_id)
    return photos


class _DownloadLink(HTMLParser):
    def __init__(self, page_url, photo_id, size_key):
        super().__init__()
        self.page_url = page_url
        self.photo_id = photo_id
        self.size_key = size_key
        self.url = None

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        url = urlsplit(urljoin(self.page_url, dict(attrs).get("href") or ""))
        if (url.scheme != "https" or url.netloc.lower() not in {"www.flickr.com", "flickr.com"}
                or url.path != "/photo_download.gne"):
            return
        query = parse_qs(url.query)
        if query.get("id") == [self.photo_id] and query.get("size") == [self.size_key]:
            self.url = url.geturl()


def public_download_link(page: str, page_url: str, photo_id: str, size_key: str) -> str | None:
    parser = _DownloadLink(page_url, photo_id, size_key)
    parser.feed(page)
    parser.close()
    return parser.url


def next_album_url(current: str, href: str | None, album_id: str | None) -> str | None:
    if not href:
        return None
    target = urlsplit(urljoin(current, href))
    if target.scheme != "https" or target.netloc.lower() not in {"www.flickr.com", "flickr.com"}:
        return None
    # Flickr also emits an empty 'next' pointing at the site root on the last page.
    base = re.sub(r"/page[0-9]+/?$", "", urlsplit(current).path).rstrip("/")
    path = re.sub(r"/page[0-9]+/?$", "", target.path).rstrip("/")
    if path and (path == base or (album_id and re.fullmatch(rf"/photos/[^/]+/(?:albums|sets)/{re.escape(album_id)}", path))):
        return target._replace(fragment="").geturl()
    return None
