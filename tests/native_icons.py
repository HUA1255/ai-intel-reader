"""用独立回环订阅验证 Miniflux 与 Web、Electron 的图标。"""
import argparse
import base64
import os
import subprocess
import tempfile
import time
from http.server import HTTPServer
from pathlib import Path
from threading import Thread

import httpx

from native_engine import AtomHandler, PASSWORD, ROOT, USER, client_ports, stack

PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="


class IconFeed(AtomHandler):
    def do_GET(self):
        if self.path == "/sample.atom":
            return super().do_GET()
        self.send_response(200)
        self.send_header("Content-Type", "text/html" if self.path == "/" else "image/png")
        self.end_headers()
        self.wfile.write(b'<html><head><link rel="icon" href="/favicon.ico"></head></html>'
                         if self.path == "/" else base64.b64decode(PNG))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--bin-dir", type=Path, default=ROOT / "data")
    args = parser.parse_args()
    ports = client_ports(18202, 18201, 18200)
    with (
        tempfile.TemporaryDirectory() as folder,
        stack(args.bin_dir.resolve(), Path(folder), ports=ports, allow_private=True) as api,
        HTTPServer(("127.0.0.1", 18203), IconFeed) as server,
        httpx.Client(base_url="http://127.0.0.1:18201/v1/", auth=(USER, PASSWORD), trust_env=False) as engine,
    ):
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            engine.post("feeds", json={"feed_url": "http://127.0.0.1:18203/sample.atom"}).raise_for_status()
            for _ in range(30):
                response = engine.get("feeds/1/icon")
                if response.is_success:
                    break
                time.sleep(0.1)
            assert response.raise_for_status().json()["data"] == "image/png;base64," + PNG
            assert api.get("sources/1/icon").json()["icon"] == "data:image/png;base64," + PNG
            subprocess.run(
                ["node", "tests/client/reader.mjs", "--icons"], cwd=ROOT, check=True,
                env={**os.environ, "AI_READER_E2E_PORT": str(ports[2])},
            )
        finally:
            server.shutdown()
