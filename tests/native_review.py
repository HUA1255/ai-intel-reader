"""跨页、回焦、视图恢复的双端验收。仅使用临时数据和回环服务。"""

import argparse
from pathlib import Path
import subprocess
import tempfile

import httpx

from native_engine import ENGINE, PASSWORD, ROOT, USER, fixture_feed, stack


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--bin-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--case", choices=["batch", "focus", "views"])
    args = parser.parse_args()
    with (
        tempfile.TemporaryDirectory() as directory,
        fixture_feed() as url,
        fixture_feed() as other,
        stack(args.bin_dir.resolve(), Path(directory), allow_private=True) as api,
        httpx.Client(base_url=ENGINE + "/v1/", auth=(USER, PASSWORD), trust_env=False) as engine,
    ):
        feed = engine.post("feeds", json={"feed_url": url}).raise_for_status().json()["feed_id"]
        second = engine.post("feeds", json={"feed_url": other}).raise_for_status().json()["feed_id"]
        engine.put(f"feeds/{second}", json={"title": "Other feed", "disabled": True}).raise_for_status()
        for i in range(3, 52):
            engine.post(f"feeds/{feed}/entries/import", json={
                "title": f"Review {i}", "url": f"https://example.org/review-{i}",
                "content": f"<p>Article {i}</p>", "status": "unread",
            }).raise_for_status()
        subprocess.run(["node", "tests/client/reader.mjs", "--review", args.case or "all"],
                       cwd=ROOT, check=True)
