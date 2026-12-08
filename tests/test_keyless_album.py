import io
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import flickr_album_downloader as app
from flickr_web import next_album_url, public_download_link, public_slides


ALBUM = "https://www.flickr.com/photos/owner/albums/123/"
PLAYER = "https://embedr.flickr.com/photosets/123"


def album_page(total=2, public=True, allowed=True, videos=0):
    model = {"id": "123", "publicPhotosCount": total if public else 0, "canDownload": allowed,
             "photoCount": total - videos, "videoCount": videos, "photoPageList": {"data": {"totalItems": total}}}
    export = {"main": {"set-models": [{"data": model}]}}
    return '<title>Album | Flickr</title><script>var modelExport = ' + json.dumps(export) + ";</script>"


def slide_size(photo_id, key="o", width=12, height=8):
    return {"key": key, "width": width, "height": height,
            "source": f"https://live.staticflickr.com/1/{photo_id}_{key}.jpg"}


def player(ids=("11", "22"), *, sizes=None, anchor_ids=None):
    slides = "".join(f'<a class="slide" data-slideshow-position="{i}" title="Photo &amp; {n}" '
                     f'href="/photos/owner/{n}/in/album-123"></a>' for i, n in enumerate(anchor_ids or ids))
    arrays = sizes if sizes is not None else [[slide_size(n)] for n in ids]
    return f"{slides}<script>var photoIds = {json.dumps(ids)}; var photoSizes = {json.dumps(arrays)};</script>"


def card(n):
    return (f'<div class="view photo-card-view required" data-view-signature="test__id_{n}__model_1">'
            f'<img src="//live.staticflickr.com/1/{n}_s.jpg" width="10" height="10">'
            f'<a class="title">Photo {n}</a></div>')


class KeylessAlbumTests(unittest.TestCase):
    def test_no_key_or_legacy_cache_needed(self):
        with patch.object(app, "load_config", side_effect=AssertionError("must not load a key")), \
             patch.object(app, "api_request", side_effect=AssertionError("must not use REST")), \
             patch.object(app, "read_url", side_effect=[(ALBUM, album_page(), ""), (PLAYER, player(), "")]) as read:
            album = app.prepare_album("https://flic.kr/s/test")
        self.assertEqual([c.args[0] for c in read.call_args_list], ["https://flic.kr/s/test", PLAYER])
        self.assertFalse(read.call_args.kwargs["send_cookies"])
        self.assertEqual((album.title, album.expected_count, album.api_key), ("Album", 2, None))
        self.assertEqual([p.title for p in album.photos], ["Photo & 11", "Photo & 22"])
        self.assertEqual(album.photos[0].sizes[0].download_page, "https://www.flickr.com/photos/owner/11/sizes/o/")

    def test_error_100_at_any_api_stage_restarts_once_not_by_message(self):
        for fail_at in ("lookupUser", "getInfo", "getPhotos"):
            with self.subTest(fail_at=fail_at):
                def response(req, **_):
                    method = app.urllib.parse.parse_qs(app.urllib.parse.urlsplit(req.full_url).query)["method"][0]
                    if method.endswith(fail_at):
                        payload = {"stat": "fail", "code": "100", "message": "unrelated wording"}
                    else:
                        payload = {"stat": "ok", "user": {"id": "11@N00"}, "photoset": {"photos": 2}}
                    return io.BytesIO(json.dumps(payload).encode())
                log = Mock()
                with patch.object(app, "open_with_retries", side_effect=response) as api, \
                     patch.object(app, "read_url", side_effect=[(ALBUM, album_page(), ""), (PLAYER, player(), "")]) as read:
                    result = app.prepare_album(ALBUM, api_key="invalid", log=log)
                self.assertEqual(api.call_count, ("lookupUser", "getInfo", "getPhotos").index(fail_at) + 1)
                self.assertEqual(read.call_count, 2)
                self.assertEqual(len(result.photos), 2)
                self.assertEqual(sum(c.args == (app.tr("web_retry_key"),) for c in log.call_args_list), 1)

    def test_other_failures_do_not_trigger_web_retry(self):
        for err in (app.FlickrAPIError("HTTP 429"), app.FlickrAPIError("HTTP 403"), app.DownloadCancelled()):
            with self.subTest(err=err), patch.object(app, "api_request", side_effect=err), patch.object(app, "read_url") as read:
                with self.assertRaises(type(err)):
                    app.prepare_album(ALBUM, api_key="provided")
                read.assert_not_called()

    def test_valid_explicit_key_stays_on_api(self):
        with patch.object(app, "resolve_user_id", return_value="1@N00"), \
             patch.object(app, "fetch_album_info", return_value=("Album", 1, None)), \
             patch.object(app, "fetch_album_photos", return_value=[app.PhotoItem("11", "photo")]), \
             patch.object(app, "read_url") as read:
            self.assertFalse(app.prepare_album(ALBUM, api_key="provided").html_only)
            read.assert_not_called()

    def test_rejected_or_cancelled_web_read_stops(self):
        with patch.object(app, "read_url", return_value=(ALBUM, album_page(allowed=False), "")) as read:
            with self.assertRaisesRegex(app.FlickrAPIError, app.tr("web_download_disabled")):
                app.prepare_album(ALBUM)
            self.assertEqual(read.call_count, 1)
        cancel = threading.Event()
        cancel.set()
        with patch.object(app, "read_url") as read, self.assertRaises(app.DownloadCancelled):
            app.prepare_album(ALBUM, cancel_event=cancel)
        read.assert_not_called()

    def test_truncated_duplicate_or_misaligned_player_never_confirms(self):
        for data in (player(("11",)), player(("11", "11")), player(anchor_ids=("22", "11")),
                     player(sizes=[[slide_size("11")], [{"source": "undefined"}]])):
            with self.subTest(data=data[:100]), patch.object(app, "read_url", return_value=(PLAYER, data, "")):
                with self.assertRaises(app.FlickrAPIError):
                    app.fetch_html_album(ALBUM, album_page(), "123", album_id="123")

    def test_guest_pages_follow_next_not_short_page_length(self):
        guest = "https://www.flickr.com/gp/owner/example"
        next2, next3 = guest + "/page2/", guest + "/page3/"
        first = album_page(3, public=False) + card("11") + f'<link rel="next" href="{next2}">'
        second = card("11") + card("22") + f'<link rel="next" href="{next3}">'
        for last, complete in ((card("33"), True), (card("22"), False)):
            with self.subTest(complete=complete), patch.object(app, "read_url", side_effect=[(next2, second, ""), (next3, last, "")]) as read:
                if complete:
                    result = app.fetch_html_album(guest, first, "123", album_id="123")
                    self.assertEqual([p.photo_id for p in result.photos], ["11", "22", "33"])
                else:
                    with self.assertRaisesRegex(app.FlickrAPIError, app.tr("web_album_incomplete", actual=2, expected=3)):
                        app.fetch_html_album(guest, first, "123", album_id="123")
                self.assertEqual([c.args[0] for c in read.call_args_list], [next2, next3])
        self.assertIsNone(next_album_url(guest, "https://example.test/page2/", "123"))

    def test_does_not_offer_an_image_poster_as_a_video(self):
        with patch.object(app, "read_url", return_value=(PLAYER, player(), "")):
            with self.assertRaisesRegex(app.FlickrAPIError, app.tr("web_video_missing", count=1)):
                app.fetch_html_album(ALBUM, album_page(videos=1), "123", album_id="123")

    def test_download_link_is_for_this_id_and_this_size(self):
        size_url = "https://www.flickr.com/photos/owner/11/sizes/o/"
        def anchor(host, n, size):
            return f'<a href="{host}/photo_download.gne?id={n}&amp;size={size}&amp;secret=test">Download</a>'
        wrong = anchor("https://elsewhere.test", "11", "o") + anchor("", "22", "o") + anchor("", "11", "l")
        self.assertIsNone(public_download_link(wrong, size_url, "11", "o"))
        result = public_download_link(wrong + anchor("", "11", "o"), size_url, "11", "o")
        self.assertEqual(result, "https://www.flickr.com/photo_download.gne?id=11&size=o&secret=test")

    @unittest.skipIf(app.Image is None, "Pillow required")
    def test_only_verified_downloads_are_committed(self):
        photo, = public_slides(player(("11",)), "123")
        album = app.AlbumData("album", ALBUM, (photo,), ())
        link = '<a href="/photo_download.gne?id=11&amp;size=o">Download</a>'
        for dimensions in ((6, 4), (12, 8)):
            with self.subTest(dimensions=dimensions), tempfile.TemporaryDirectory() as tmp:
                def transfer(url, path, **_):
                    self.assertEqual(url, "https://www.flickr.com/photo_download.gne?id=11&size=o")
                    app.Image.new("RGB", dimensions).save(path, format="JPEG")
                    return "image/jpeg"
                with patch.object(app, "read_url", return_value=(photo.sizes[0].download_page, link, "")) as read, \
                     patch.object(app, "download_to_file", side_effect=transfer):
                    if dimensions != (12, 8):
                        with self.assertRaises(app.FlickrAPIError):
                            app.download_prepared_album_to_folder(album, Path(tmp), "original")
                        self.assertEqual(list((Path(tmp) / "album").iterdir()), [])
                    else:
                        folder = app.download_prepared_album_to_folder(album, Path(tmp), "original")
                        self.assertTrue((folder / "Photo & 11.jpg").is_file())
                        app.download_prepared_album_to_folder(album, Path(tmp), "original")
                    self.assertEqual(read.call_count, 1)
