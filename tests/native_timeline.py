"""隔离回环采集 50 条后插入新文，验证本次分页不重排。"""

import argparse
import subprocess
import tempfile
from pathlib import Path

import httpx

from native_engine import PASSWORD, ROOT, USER, fixture_feed, stack

PORTS = (15433, 18180, 18100)


def verify(binaries, directory, web):
    with (
        fixture_feed() as url,
        stack(binaries, directory, ports=PORTS, allow_private=True) as api,
        httpx.Client(
            base_url=f"http://127.0.0.1:{PORTS[1]}/v1/", auth=(USER, PASSWORD), trust_env=False,
        ) as engine,
    ):
        def featured():
            return api.get("items?view=featured&timezone=Asia/Shanghai").raise_for_status().json()

        assert featured() == {"items": [], "next_cursor": None}
        feed = engine.post("feeds", json={"feed_url": url}).raise_for_status().json()

        def insert(index):
            engine.post(f"feeds/{feed['feed_id']}/entries/import", json={
                "title": f"Example {index}", "url": f"https://example.org/story-{index}",
                "content": f"<p>Article {index}</p>", "status": "unread",
            }).raise_for_status()

        for i in range(3, 51):
            insert(i)
        picks = featured()
        assert len(picks["items"]) == 10 and picks["next_cursor"] is None
        assert picks["items"][0]["title"] == "Example 50"
        params = {"view": "all", "limit": 7}
        page = api.get("items", params=params).raise_for_status().json()
        ids = [int(item["id"]) for item in page["items"]]
        insert(51)
        while page["next_cursor"]:
            assert len(ids) < 50
            params["cursor"] = page["next_cursor"]
            page = api.get("items", params=params).raise_for_status().json()
            ids.extend(int(item["id"]) for item in page["items"])
        assert len(set(ids)) == len(ids) == 50 and ids == sorted(ids, reverse=True)
        assert api.get("items?view=all").json()["items"][0]["title"] == "Example 51"
        if web:
            subprocess.run(["node", "tests/client/timeline.mjs"], cwd=ROOT, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--bin-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--web", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        verify(args.bin_dir.resolve(), Path(directory), args.web)
    print("PASS: 50 entries, insertion, cursor, refresh")
