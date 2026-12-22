"""临时引擎和合成图片，检查列表、封面、正文和坏图回退。"""

import argparse
from base64 import b64decode
from http.server import BaseHTTPRequestHandler, HTTPServer
import os
from pathlib import Path
import socket
import subprocess
import tempfile
from threading import Thread

import httpx

HOST = "media.example.invalid"
IMAGES = {
    "/cover.png": b64decode("iVBORw0KGgoAAAANSUhEUgAAAGAAAAAwCAIAAABhdOiYAAAAVklEQVR42u3QQQkAAAgEsCtkWVMY0wb+hcESLDXNIQoECRIkSJAgQYIQJEiQIEGCBAlCkCBBggQJEiQIQYIECRIkSJAgQQgSJEiQIEGCBCFIkCBBgn5YALc/eHkyWtkAAAAASUVORK5CYII="),
    "/chart.png": b64decode("iVBORw0KGgoAAAANSUhEUgAAAHgAAAA8CAIAAAAiz+n/AAAAaklEQVR42u3QQQ0AAAgEoGtiO9vbwRbOBxsJSPVwIApEi0a0aNEWRItGtGjRFkSLRrRo0YgWjWjRohEtGtGiRSNaNKJFi0a0aESLFo1o0YgWLRrRohEtWjSiRSNatGhEi0a0aNGIFo3oXxah1aiZPryjWAAAAABJRU5ErkJggg=="),
}


def create_app():
    from server.app import create_app as build

    # Only replace the remote image site's DNS and HTTP boundary in this test process.
    resolve = socket.getaddrinfo
    send = httpx.HTTPTransport.handle_request

    def lookup(host, *args, **kwargs):
        return resolve("93.184.216.34" if host == HOST else host, *args, **kwargs)

    def respond(transport, request):
        if request.url.host == "93.184.216.34":
            assert request.headers["host"] == HOST
            assert not {"authorization", "cookie", "referer"}.intersection(request.headers)
            if request.url.path in IMAGES:
                return httpx.Response(200, headers={"content-type": "image/png"}, stream=httpx.ByteStream(IMAGES[request.url.path]))
            return httpx.Response(403)
        assert request.url.host == "127.0.0.1"
        return send(transport, request)

    socket.getaddrinfo = lookup
    httpx.HTTPTransport.handle_request = respond
    return build()


class Feed(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/feed.atom":
            return self.send_error(404)
        atom = Path(__file__).with_name("sample.atom").read_text(encoding="utf8")
        atom = atom.replace(":PORT", f":{self.server.server_port}").replace(
            '<link href="https://example.org/inference?version=1"/>',
            f'<link href="https://example.org/inference"/><link rel="enclosure" type="image/png" href="https://{HOST}/cover.png"/>',
        ).replace('<p>Python 示例</p>', f'<p>Python 示例</p><img alt="chart" src="https://{HOST}/chart.png">'
                                       f'<img alt="broken" src="https://{HOST}/broken.png">')
        self.send_response(200)
        self.send_header("Content-Type", "application/atom+xml")
        self.end_headers()
        self.wfile.write(atom.encode())


if __name__ == "__main__":
    from native_engine import PASSWORD, ROOT, USER, client_ports, stack

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bin-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--web-only", action="store_true")
    args = parser.parse_args()
    ports = client_ports(18331, 18332, 18330)
    with (
        tempfile.TemporaryDirectory() as folder,
        HTTPServer(("127.0.0.1", 0), Feed) as feed,
        stack(args.bin_dir.resolve(), Path(folder), ports=ports, allow_private=True,
              factory="tests.native_media:create_app") as api,
        httpx.Client(base_url=f"http://127.0.0.1:{ports[1]}/v1/", auth=(USER, PASSWORD), trust_env=False) as engine,
    ):
        Thread(target=feed.serve_forever, daemon=True).start()
        try:
            engine.post("feeds", json={"feed_url": f"http://127.0.0.1:{feed.server_port}/feed.atom"}).raise_for_status()
        finally:
            feed.shutdown()
        items = api.get("items").raise_for_status().json()["items"]
        item = next(i for i in items if i["title"] == "推理代码示例")
        assert item["images"] == [f"https://{HOST}/{name}.png" for name in ("cover", "chart", "broken")], item
        assert api.post(f"items/{item['id']}/image", json=item["images"][0]).raise_for_status().json().startswith("data:image/png;")
        command = ["node", "tests/client/reader.mjs", "--media"]
        if args.web_only:
            command.append("--web-only")
        subprocess.run(command, cwd=ROOT, check=True,
                       env={**os.environ, "AI_READER_E2E_PORT": str(ports[2])})
