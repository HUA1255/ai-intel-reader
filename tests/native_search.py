"""独立 Windows 引擎对照。只读取固定样本。"""

import argparse
import subprocess
import tempfile
from pathlib import Path

import httpx

from native_engine import PASSWORD, ROOT, USER, client_ports, fixture_feed, stack

PORTS = client_ports(15511, 18211, 18111)


def verify_search(binaries, directory, client):
    with (
        fixture_feed() as url,
        httpx.Client(
            base_url=f"http://127.0.0.1:{PORTS[1]}/v1/", auth=(USER, PASSWORD), trust_env=False,
        ) as engine,
        stack(binaries, directory, ports=PORTS, allow_private=True) as api,
    ):
        feed = engine.post("feeds", json={"feed_url": url}).raise_for_status().json()
        expected = {"推理": "推理代码示例", "HBM": "AI 芯片与 HBM", "AI 芯片": "AI 芯片与 HBM"}
        for q in expected:
            result = engine.get("entries", params={"search": q}).raise_for_status().json()
            print("Miniflux", q, result["total"])
        for q, title in expected.items():
            result = api.get("items", params={"q": q}).raise_for_status().json()
            assert [i["title"] for i in result["items"]] == [title], q
        engine.post(f"feeds/{feed['feed_id']}/entries/import", json={
            "title": "长行与媒体引用", "url": "https://example.org/long", "status": "unread",
            "content": "<p>分布式推理</p><pre><code>" + "a" * 2000 + "</code></pre>"
                       "<table><tr><td>HBM</td></tr></table>"
                       '<img alt="架构" src="https://example.org/hardware.png">'
                       '<script>window.externalCode = true</script>'
                       '<a href="javascript:void(0)">危险链接</a>',
        }).raise_for_status()
        params = {"q": "推理", "source": feed["feed_id"], "state": "unread", "limit": 1}
        page = api.get("items", params=params).raise_for_status().json()
        assert page["items"][0]["title"] == "长行与媒体引用" and page["next_cursor"]
        item = api.get("items/" + page["items"][0]["id"]).raise_for_status().json()
        assert "https://example.org/hardware.png" in item["content"]
        assert "javascript:" not in item["content"] and "<script" not in item["content"]
        params["cursor"] = page["next_cursor"]
        last = api.get("items", params=params).raise_for_status().json()
        assert last["items"][0]["title"] == "推理代码示例" and last["next_cursor"] is None
        if client:
            subprocess.run(["node", "tests/client/reader.mjs", "--search"], cwd=ROOT, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--bin-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--client", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        verify_search(args.bin_dir.resolve(), Path(directory), args.client)
    print("PASS: search")
