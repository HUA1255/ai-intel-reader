"""在回环地址启动临时 Windows 原生采集链路，退出时删除本次测试数据。"""

import argparse
import os
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread

import httpx

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:18000"
ENGINE = "http://127.0.0.1:18080"
TOKEN = "sample-reader-only"
USER = "sample"
PASSWORD = "sample-engine-only"
ENV = {k: os.environ[k] for k in ("SystemRoot", "PATH", "TEMP", "TMP", "ComSpec")}


def client_ports(pg, engine, api):
    """仅串行 UI 套件复用常规 Electron 构建的 API 端口。"""
    return pg, engine, int(os.environ.get("AI_READER_E2E_PORT", api))


@contextmanager
def service(command, health, environment):
    with subprocess.Popen(command, cwd=ROOT, env=ENV | environment) as proc:
        try:
            deadline = time.monotonic() + 40
            with httpx.Client(trust_env=False, timeout=1) as client:
                while time.monotonic() < deadline and proc.poll() is None:
                    try:
                        if client.get(health).is_success:
                            break
                    except httpx.RequestError:
                        pass
                    time.sleep(0.2)
                else:
                    raise RuntimeError(f"启动失败 {health}")
            yield
        finally:
            proc.terminate()


@contextmanager
def stack(binaries, folder, *, ports=(15432, 18080, 18000), allow_private=False,
          factory="server.app:create_app", readonly_token=""):
    pg_port, engine_port, api_port = ports
    for port in ports:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", port))
    engine_url = f"http://127.0.0.1:{engine_port}"
    api_url = f"http://127.0.0.1:{api_port}"
    pg = binaries / "pgsql" / "bin"
    cluster = folder / "cluster"
    if not cluster.exists():
        fixture = folder / "sample.txt"
        fixture.write_text("sample-database-only", encoding="ascii")
        subprocess.run(
            [
                pg / "initdb.exe",
                "-D",
                cluster,
                "-U",
                USER,
                "-A",
                "scram-sha-256",
                "--pwfile",
                fixture,
                "-E",
                "UTF8",
                "--locale=C",
            ],
            env=ENV,
            check=True,
            stdout=subprocess.DEVNULL,
        )
    ctl = [pg / "pg_ctl.exe", "-D", cluster, "-w"]
    subprocess.run(
        [*ctl, "start", "-l", folder / "pg.log", "-o", f"-h 127.0.0.1 -p {pg_port}"],
        env=ENV,
        check=True,
    )
    try:
        with (
            service(
                [binaries / "miniflux.exe"],
                engine_url + "/healthcheck",
                {
                    "LISTEN_ADDR": f"127.0.0.1:{engine_port}",
                    "DATABASE_URL": f"postgres://{USER}:sample-database-only@127.0.0.1:{pg_port}/postgres?sslmode=disable",
                    "RUN_MIGRATIONS": "1",
                    "LOG_LEVEL": "error",
                    "CREATE_ADMIN": "1",
                    "ADMIN_USERNAME": USER,
                    "ADMIN_PASSWORD": PASSWORD,
                    "FETCHER_ALLOW_PRIVATE_NETWORKS": "1" if allow_private else "0",
                },
            ),
            service(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    factory,
                    "--factory",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(api_port),
                    "--log-level",
                    "warning",
                ],
                api_url + "/health",
                {
                    "AI_READER_TOKEN": TOKEN,
                    "AI_READER_READONLY_TOKEN": readonly_token,
                    "AI_READER_DB": str(folder / "reader.sqlite"),
                    "MINIFLUX_URL": engine_url,
                    "MINIFLUX_USERNAME": USER,
                    "MINIFLUX_PASSWORD": PASSWORD,
                },
            ),
            httpx.Client(
                base_url=api_url + "/api/v1/",
                trust_env=False,
                headers={"Authorization": f"Bearer {TOKEN}"},
            ) as api,
        ):
            yield api
    finally:
        subprocess.run([*ctl, "stop", "-m", "fast"], env=ENV, check=True)


class AtomHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path != "/sample.atom":
            self.send_error(404)
            return
        atom = Path(__file__).with_name("sample.atom").read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "application/atom+xml")
        self.end_headers()
        self.wfile.write(atom.replace(b":PORT", f":{self.server.server_port}".encode()))


@contextmanager
def fixture_feed():
    with HTTPServer(("127.0.0.1", 0), AtomHandler) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/sample.atom"
        finally:
            server.shutdown()


def collect(api, url):
    with httpx.Client(base_url=ENGINE + "/v1/", auth=(USER, PASSWORD), trust_env=False) as engine:
        feed = engine.post("feeds", json={"feed_url": url}).raise_for_status().json()
        initial = api.get("items").raise_for_status().json()["items"]
        assert len(initial) == 2
        engine.put(f"feeds/{feed['feed_id']}/refresh").raise_for_status()
        assert api.get("items").raise_for_status().json()["items"] == initial
        return initial


def verify_restart(api, initial):
    with httpx.Client(base_url=BASE + "/api/v1/", trust_env=False) as anonymous:
        assert anonymous.get("items").status_code == 401
        assert anonymous.get("items/" + initial[0]["id"]).status_code == 401
    result = api.get("items").raise_for_status().json()
    assert result == {"items": initial, "next_cursor": None}
    assert api.get("items/99999").status_code == 404
    details = {}
    for entry in initial:
        item = api.get(f"items/{entry['id']}").raise_for_status().json()
        assert item["id"] == entry["id"] and item["content_status"] == "ready"
        assert item["discovered_at"] and item["source"] and "feed" not in item
        details[item["url"]] = item
    code = details["https://example.org/inference?version=1"]
    assert code["published_at"] == "2026-12-20T09:00:00Z", code
    assert "<pre><code>print(" in code["content"]
    table = details["https://example.org/hbm"]
    assert table["published_at"] == "2026-12-21T10:30:00Z"
    assert "<table>" in table["content"] and "<td>HBM</td>" in table["content"]


def verify_subscription(api, initial, url):
    sources = api.get("sources").raise_for_status().json()["sources"]
    assert len(sources) == 1
    source = sources[0]
    assert {"id", "title", "url", "site_url", "category", "unread"} <= set(source)
    assert source["url"] == url and source["title"] == "计算实验室"
    assert source["unread"] == 2 and source["id"] == initial[0]["source"]
    params = {"source": source["id"], "limit": 1}
    page = api.get("items", params=params).raise_for_status().json()
    assert page["items"] == initial[:1]
    params["cursor"] = page["next_cursor"]
    assert api.get("items", params=params).json() == {"items": initial[1:], "next_cursor": None}
    assert api.get("items", params={"cursor": params["cursor"]}).status_code == 422


def verify_read_state(api, entry):
    path = "me/items/" + entry["id"]
    for invalid in ({}, {"read": "false"}, {"read": True, "user_id": 2}):
        assert api.patch(path, json=invalid).status_code == 422
    for _ in range(2):
        changed = api.patch(path, json={"read": True, "starred": True}).raise_for_status().json()
        assert changed["read"] and changed["starred"]
    assert api.get("sources").json()["sources"][0]["unread"] == 1
    with httpx.Client(base_url=ENGINE + "/v1/", auth=(USER, PASSWORD), trust_env=False) as engine:
        original = engine.get("entries/" + entry["id"]).raise_for_status().json()
        assert original["status"] == "read" and original["starred"]
    unstarred = api.patch(path, json={"starred": False}).raise_for_status().json()
    assert unstarred["read"] and not unstarred["starred"]
    api.patch(path, json={"read": False}).raise_for_status()
    assert api.get("sources").json()["sources"][0]["unread"] == 2


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bin-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--serve", action="store_true")
    parser.add_argument("--stop-file", type=Path)
    args = parser.parse_args()
    binaries = args.bin_dir.resolve()
    for port in (15432, 18080, 18000):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", port))
    with tempfile.TemporaryDirectory() as directory, fixture_feed() as url:
        folder = Path(directory)
        with stack(binaries, folder, allow_private=True) as api:
            assert api.get("items").raise_for_status().json() == {"items": [], "next_cursor": None}
            initial = collect(api, url)
        with stack(binaries, folder, allow_private=True) as api:
            verify_restart(api, initial)
            verify_subscription(api, initial, url)
            verify_read_state(api, initial[0])
            print("PASS: empty, repeat, restart, auth, article, paging, read and star", flush=True)
            if args.serve:
                print("ready", BASE, flush=True)
                try:
                    while not (args.stop_file and args.stop_file.exists()):
                        time.sleep(0.25)
                except KeyboardInterrupt:
                    pass


if __name__ == "__main__":
    main()
