"""隔离的原生 Miniflux 与阅读器公开接口。"""
import argparse
import tempfile
import time
from http.server import HTTPServer
from pathlib import Path
from threading import Event, Thread

import httpx

from native_engine import AtomHandler, PASSWORD, USER, fixture_feed, stack

PORTS = (35438, 38088, 38008)


def verify_controls(api, engine, url):
    feed = engine.post("feeds", json={"feed_url": url}).raise_for_status().json()
    path = f"sources/{feed['feed_id']}"
    before = api.get("items").raise_for_status().json()["items"]
    assert len(before) == 2
    for paused in (True, False):
        api.patch(path, json={"paused": paused}).raise_for_status()
        source = api.get("sources").raise_for_status().json()["sources"][0]
        actual = engine.get(f"feeds/{feed['feed_id']}").raise_for_status().json()
        assert actual["disabled"] is source["paused"] is paused
        assert source["checked_at"] == actual["checked_at"]
        assert source["next_at"] == (None if paused else actual["next_check_at"])
        assert source["error"] is None
        assert before == api.get("items").json()["items"]
        if paused:
            assert api.post(path + "/refresh").status_code == 409
    assert api.delete(path).status_code == 204
    assert api.get("sources").json()["sources"] == []


def verify_refresh(api, engine):
    started, release = Event(), Event()

    class SlowFeed(AtomHandler):
        def do_GET(self):
            if self.server.slow:
                started.set()
                release.wait(10)
            super().do_GET()

    with HTTPServer(("127.0.0.1", 0), SlowFeed) as server:
        server.slow = False
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            url = f"http://127.0.0.1:{server.server_port}/sample.atom"
            source = engine.post("feeds", json={"feed_url": url}).raise_for_status().json()["feed_id"]
            server.slow = True
            path = f"sources/{source}/refresh"
            first = api.post(path)
            assert first.status_code == 202 and first.json()["task_id"]
            assert started.wait(3)
            assert api.post(path).json() == first.json()
            assert api.get("runs").json()["runs"][0]["status"] == "running"
            assert api.delete(f"sources/{source}").status_code == 409
        finally:
            release.set()
            server.shutdown()
    for _ in range(30):
        runs = api.get("runs", params={"source": source}).raise_for_status().json()["runs"]
        if runs[0]["status"] != "running":
            break
        time.sleep(0.1)
    assert len(runs) == 1 and runs[0]["status"] == "success", runs
    assert runs[0]["task_id"] == first.json()["task_id"]
    assert runs[0]["finished_at"] and runs[0]["count"] is None


def verify_add(api):
    assert api.post("sources", json={"url": "http://localhost/"}).status_code == 422
    body = {"url": "https://example.invalid/atom", "category": "Labs"}
    added = api.post("sources", json=body, timeout=75).raise_for_status().json()
    assert len(added["added"]) == 1 and len(added["fetch_failed"]) == 1, added
    repeat = api.post("sources", json=body).raise_for_status().json()
    assert repeat["skipped"] == added["added"]
    source = next(f for f in api.get("sources").json()["sources"] if f["url"] == body["url"])
    assert source["error"] and source["category"] == "Labs", source
    latest = api.get("runs", params={"source": source["id"]}).json()["runs"][0]
    assert latest["status"] == "failed" and latest["error"] and "://" not in latest["error"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--bin-dir", type=Path, required=True)
    args = parser.parse_args()
    with (
        tempfile.TemporaryDirectory() as directory,
        fixture_feed() as url,
        stack(args.bin_dir.resolve(), Path(directory), ports=PORTS, allow_private=True) as api,
        httpx.Client(base_url=f"http://127.0.0.1:{PORTS[1]}/v1/",
                     auth=(USER, PASSWORD), trust_env=False) as engine,
    ):
        verify_controls(api, engine, url)
        verify_refresh(api, engine)
        verify_add(api)
        print("PASS: add, failure, duplicate, pause, history, resume, remove, shared refresh")
