"""Measure the real album download path without network variability or account cookies."""
from __future__ import annotations

import hashlib
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import flickr_album_downloader as app


CHUNK = bytes(range(256)) * 512
CHUNKS = 16
FILES = 6


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "image/jpeg")
        self.send_header("Content-Length", str(len(CHUNK) * CHUNKS))
        self.end_headers()
        for index in range(CHUNKS):
            if index:
                time.sleep(0.04)
            self.wfile.write(CHUNK)


def main():
    digest = hashlib.sha256(CHUNK * CHUNKS).digest()
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            url = f"http://127.0.0.1:{server.server_port}"
            photos = tuple(app.PhotoItem(str(i), f"file-{i}", sizes=(
                app.SizeItem("Original", 1, 1, f"{url}/{i}.jpg"),
            )) for i in range(FILES))
            album = app.AlbumData("benchmark", url, photos, ())
            for workers in (1, 4):
                with tempfile.TemporaryDirectory() as temp, patch.object(
                    app, "HOST_THROTTLE", app.HostThrottle()
                ), patch.object(app, "configured_cookie_file", return_value=None), patch.dict(
                    "os.environ", {"no_proxy": "127.0.0.1"}
                ):
                    start = time.perf_counter()
                    folder = app.download_prepared_album_to_folder(album, Path(temp), "original", workers=workers)
                    elapsed = time.perf_counter() - start
                    files = list(folder.iterdir())
                    if len(files) != FILES or any(hashlib.sha256(p.read_bytes()).digest() != digest for p in files):
                        raise RuntimeError("Incomplete or incorrect benchmark download")
                    mib = FILES * len(CHUNK) * CHUNKS / 2**20
                    print(f"{workers} worker(s): {FILES} files, {mib:g} MiB, {elapsed:.2f} s, "
                          f"{mib / elapsed:.2f} MiB/s; SHA-256 OK", flush=True)
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    main()
