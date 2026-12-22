"""在临时原生引擎导入完整软件包，按来源逐页核对可读条目。联网试采需显式 --online。"""

import argparse
import socket
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import httpx

from native_engine import PASSWORD, ROOT, USER, stack

PORTS = (35457, 38117, 38107)


def fixture(api):
    # 只经引擎 REST 回放，不请求外网。普通导入与首次刷新另用 --online 验证。
    with httpx.Client(base_url=f"http://127.0.0.1:{PORTS[1]}/v1/",
                      auth=(USER, PASSWORD), trust_env=False) as engine:
        engine.post("import", content=(ROOT / "docs/software.opml").read_bytes()).raise_for_status()
        sources = api.get("sources").raise_for_status().json()["sources"]
        assert len(sources) == 7
        for source in sources:
            api.patch("sources/" + source["id"], json={"paused": True}).raise_for_status()

        def insert(origin, url, content):
            source = next(s for s in sources if origin in s["url"])
            engine.post(f"feeds/{source['id']}/entries/import", json={
                "title": "Sample", "url": url, "content": content, "status": "unread",
            }).raise_for_status()

        for tag in ("v1", "v2"):
            insert("vllm", "https://github.com/vllm-project/vllm/releases/tag/" + tag, "<p>Notes</p>")
        insert("arxiv", "https://arxiv.org/abs/2612.00011v1", "Abstract")
        insert("arxiv", "https://arxiv.org/abs/2612.00011v2", "Revised abstract")
        insert("ycombinator", "https://arxiv.org/abs/2612.00011", "Comments")
        rows = api.get("items").raise_for_status().json()["items"]
        assert len(rows) == 5
        assert len(api.get("items?view=featured").raise_for_status().json()["items"]) == 3
        for row in rows:
            detail = api.get("items/" + row["id"]).raise_for_status().json()
            assert detail["software"] == row["software"]
            assert detail["content"] and "Sample" in detail["title"]
        print("PASS: 7 subscriptions, 5 items, 3 featured, original links and article content")


def verify(api):
    package = (ROOT / "docs/software.opml").read_bytes()
    for action in ("added", "skipped"):
        result = api.post("import", content=package, timeout=200).raise_for_status().json()
        assert len(result[action]) == 7 and not result["failed"], result
        print(datetime.now(UTC), action, len(result[action]), result["fetch_failed"], flush=True)
    sources = api.get("sources").raise_for_status().json()["sources"]
    assert len(sources) == 7
    for source in sources:
        params = {"source": source["id"], "limit": 100}
        items = []
        while True:
            page = api.get("items", params=params).raise_for_status().json()
            items.extend(page["items"])
            if not page["next_cursor"]:
                break
            params["cursor"] = page["next_cursor"]
        print(datetime.now(UTC), source["url"], source["error"], len(items), flush=True)
        if items:
            sample = api.get("items/" + items[0]["id"]).raise_for_status().json()
            print(sample["url"], sample["content_status"], len(sample["content"]),
                  sample.get("software"), flush=True)
            assert sample["software"] == items[0]["software"]
            if sample["software"]["kind"] == "release":
                assert len({item["software"]["key"] for item in items}) == len(items)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--bin-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--online", action="store_true")
    args = parser.parse_args()
    for port in PORTS:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", port))
    with tempfile.TemporaryDirectory() as directory:
        with stack(args.bin_dir.resolve(), Path(directory), ports=PORTS) as api:
            (verify if args.online else fixture)(api)
