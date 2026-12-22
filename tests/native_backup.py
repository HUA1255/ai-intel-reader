"""真实 Windows 离线维护演练。只用临时数据、回环地址和临时授权。"""

import argparse
from contextlib import contextmanager
from http.server import HTTPServer
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from threading import Thread
import time
from unittest.mock import patch

import httpx

from native_engine import AtomHandler, ENV, ROOT, TOKEN, service

sys.path.insert(0, str(ROOT / "scripts/windows"))
sys.path.insert(0, str(ROOT))
from reader_runtime import credentials, postgres
from server.observations import Observation, TSMC, save_observations

PORTS = (35425, 38025, 38125)
ENGINE = f"http://127.0.0.1:{PORTS[1]}"
API = f"http://127.0.0.1:{PORTS[2]}"
PYTHON = [sys.executable, "-B", "-X", "utf8"]


class Feed(AtomHandler):
    def end_headers(self):
        self.send_header("ETag", '"snapshot-15"')
        super().end_headers()


def seed(home, binaries):
    keys = credentials(home)
    with (
        HTTPServer(("127.0.0.1", 0), Feed) as feed,
        postgres(binaries, home, PORTS[0], keys),
        service([binaries / "miniflux.exe"], ENGINE + "/healthcheck", {
            "DATABASE_URL": f"postgres://miniflux:{keys['database']}@127.0.0.1:{PORTS[0]}/miniflux?sslmode=disable",
            "LISTEN_ADDR": f"127.0.0.1:{PORTS[1]}", "RUN_MIGRATIONS": "1", "CREATE_ADMIN": "1",
            "ADMIN_USERNAME": "reader", "ADMIN_PASSWORD": keys["engine"],
            "FETCHER_ALLOW_PRIVATE_NETWORKS": "1", "LOG_LEVEL": "error",
        }),
        httpx.Client(base_url=ENGINE, auth=("reader", keys["engine"]), trust_env=False) as engine,
    ):
        Thread(target=feed.serve_forever, daemon=True).start()
        try:
            url = f"http://127.0.0.1:{feed.server_port}/sample.atom"
            engine.post("/v1/feeds", json={"feed_url": url}).raise_for_status()
        finally:
            feed.shutdown()
    attachments = home / "data/attachments/2026"
    attachments.mkdir(parents=True)
    (attachments / "report.pdf").write_bytes(b"sample attachment")
    with patch.dict(os.environ, AI_READER_DB=str(home / "data/reader.sqlite")):
        save_observations([Observation(
            "twse", TSMC.name, TSMC.ticker, TSMC.cik, "revenue", "2026-01",
            "2026-01-01", "2026-01-31", "测试样本", "TWD", "TWD", "12.34",
            "2026-02-10", "https://example.org/filing",
        )])


@contextmanager
def reader(home, binaries, release=ROOT):
    stop = home / "stop"
    stop.unlink(missing_ok=True)
    command = [*PYTHON, "scripts/windows/start-reader.py", "--dev", "--home", home,
               "--bin-dir", binaries, "--ports", *map(str, PORTS), "--stop-file", stop]
    with (
        subprocess.Popen(command, env=ENV | {"AI_READER_TOKEN": TOKEN, "AI_READER_GO_KEY": "sample-only",
                                             "AI_READER_GO_MODEL": "sample-model"}, cwd=release,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as proc,
        httpx.Client(base_url=API + "/api/v1/", trust_env=False,
                     headers={"Authorization": f"Bearer {TOKEN}"}) as api,
    ):
        try:
            deadline = time.monotonic() + 60
            while proc.poll() is None and time.monotonic() < deadline:
                try:
                    if api.get("sources").is_success:
                        break
                except httpx.RequestError:
                    pass
                time.sleep(0.2)
            else:
                raise AssertionError("前台运行失败")
            yield api
        finally:
            stop.touch()
            output = proc.communicate(timeout=90)[0].decode()
            assert proc.returncode == 0 and TOKEN not in output, output


def state(api, folder):
    items = api.get("items").raise_for_status().json()["items"]
    assert len(items) == 2
    details = [api.get("items/" + item["id"]).raise_for_status().json() for item in items]
    detail = details[0]
    assert detail["position"] == 99 and any("<table>" in item["content"] for item in details)
    assert detail["starred"] and detail["read"] and detail["later"]
    preferences = api.get("me").raise_for_status().json()["settings"]
    assert preferences["templates"] == {
        "default": "store", "translate": "翻译 {{url}}", "store": "存档 {{url}}",
    }
    topics = api.get("me/topics", params={"entry_id": detail["id"]}).raise_for_status().json()
    assert topics["rating"] == "more"
    topic, = topics["topics"]
    assert topic["name"] == "芯片" and topic["keywords"] == ["GPU"] and topic["included"]
    cursor = api.get("items?limit=1").raise_for_status().json()["next_cursor"]
    page = api.get("items", params={"limit": 1, "cursor": cursor}).raise_for_status().json()
    assert page["items"] == items[1:]
    auth = ("reader", credentials(folder)["engine"])
    source, = httpx.get(ENGINE + "/v1/feeds", auth=auth, trust_env=False).raise_for_status().json()
    assert source["etag_header"] == '"snapshot-15"' and source["next_check_at"]
    observation, = api.get("observations?company=TSM").raise_for_status().json()["items"]
    assert observation["value"] == "12.34" and observation["url"] == "https://example.org/filing"
    return (items, [item["content"] for item in details], preferences, topics, cursor, observation,
            source["etag_header"], source["next_check_at"])


def exercise(home, binaries):
    def maintain(action, name, *args, fail=False):
        command = [*PYTHON, "scripts/windows/maintenance.py", action, name, "--home", home,
                   "--bin-dir", binaries, "--port", str(PORTS[0]), "--apply", *args]
        result = subprocess.run(command, env=ENV, cwd=ROOT, capture_output=True, encoding="utf-8", timeout=120)
        assert (result.returncode != 0) == fail, (result.stdout, result.stderr)
        return result.stderr if fail else result.stdout

    seed(home, binaries)
    with reader(home, binaries) as api:
        assert api.get("ai/settings").raise_for_status().json()["enabled"]
        disabled = api.put("ai/settings", json={
            "enabled": False, "key": "", "model": "local-model", "daily_limit": 0,
        }).raise_for_status().json()
        assert not disabled["enabled"] and disabled["key_source"] == "none"
        first, _ = api.get("items").raise_for_status().json()["items"]
        api.patch("me/items/" + first["id"], json={
            "starred": True, "read": True, "position": 99, "later": True,
        }).raise_for_status()
        api.patch("me/settings", json={
            "theme": "dark",
            "templates": {"default": "store", "translate": "翻译 {{url}}", "store": "存档 {{url}}"},
        }).raise_for_status()
        topic = api.post("me/topics", json={"name": "芯片", "keywords": ["GPU"]}).raise_for_status().json()
        api.patch(f"me/topics/{topic['id']}/items/{first['id']}", json={"included": True}).raise_for_status()
        api.patch("me/feedback/" + first["id"], json={"rating": "more"}).raise_for_status()
        assert "停写" in maintain("backup", "busy", fail=True)
        original = state(api, home)
    maintain("backup", "v1")
    maintain("verify", "v1")
    maintain("backup", "v1", fail=True)
    snapshot = home / "backups/v1"
    manifest = json.loads((snapshot / "manifest.json").read_text(encoding="utf-8"))
    assert set(manifest["files"]) == {"engine.dump", "reader.sqlite", "attachments/2026/report.pdf", "runtime.json"}
    assert not list(snapshot.rglob("*.dpapi"))
    assert json.loads((snapshot / "runtime.json").read_text())["ports"] == list(PORTS)
    dest = home.parent / "restored"
    attachment = Path("attachments/2026/report.pdf")
    (snapshot / attachment).write_bytes(b"damaged")
    assert "校验失败" in maintain("restore", "v1", "--to", dest, fail=True)
    assert not dest.exists()
    (snapshot / attachment).write_bytes(b"sample attachment")
    maintain("restore", "v1", "--to", dest)
    assert not (dest / "data/reader.ai.dpapi").exists()
    maintain("restore", "v1", "--to", dest, fail=True)
    assert (dest / "data" / attachment).read_bytes() == b"sample attachment"
    with reader(dest, binaries) as api:
        assert state(api, dest) == original

    # 下一版本在应用库提交部分迁移后失败。旧程序须拒绝启动，回滚后才能继续读写。
    candidate = home.parent / "v2"
    (candidate / "server").mkdir(parents=True)
    for module in (ROOT / "server").glob("*.py"):
        shutil.copyfile(module, candidate / "server" / module.name)
    with (candidate / "server/app.py").open("a", encoding="utf-8") as app:
        app.write("""
from .storage import database
with database() as db:
    db.execute("DROP TABLE reading_positions")
raise RuntimeError("simulated interrupted migration")
""")
    error = maintain("upgrade", "before-v2", "--release", candidate, fail=True)
    assert "应用迁移失败" in error and "停写" in error, error
    command = [*PYTHON, "scripts/windows/start-reader.py", "--dev", "--home", home,
               "--bin-dir", binaries, "--ports", *map(str, PORTS)]
    result = subprocess.run(command, env=ENV, cwd=ROOT, capture_output=True, encoding="utf-8", timeout=10)
    assert result.returncode and "停写" in result.stderr
    maintain("rollback", "v1", fail=True)
    maintain("rollback", "before-v2")
    with reader(home, binaries) as api:
        assert api.get("ai/settings").raise_for_status().json() == disabled
        assert state(api, home) == original

    # 同一引擎版本下演练成功升级，再从候选程序目录启动。
    shutil.copyfile(ROOT / "server/app.py", candidate / "server/app.py")
    (candidate / "scripts/windows").mkdir(parents=True)
    for script in (ROOT / "scripts/windows").glob("*.py"):
        shutil.copyfile(script, candidate / "scripts/windows" / script.name)
    maintain("upgrade", "retry-v2", "--release", candidate)
    with reader(home, binaries, candidate) as api:
        assert state(api, home) == original


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--bin-dir", type=Path, default=ROOT / "data")
    with tempfile.TemporaryDirectory(prefix="reader backup ") as tmp:
        exercise(Path(tmp) / "source", parser.parse_args().bin_dir.resolve())
    print("PASS: snapshot, restore, interrupted migration, write block, rollback, upgrade")
