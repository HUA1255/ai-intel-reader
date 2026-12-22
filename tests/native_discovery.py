"""在隔离 Windows 引擎验证脱敏发现数据进入真实 Folo，而非直接修改数据库。"""

import argparse
import os
import subprocess
import sys
import tempfile
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

import httpx

from native_engine import PASSWORD, ROOT, USER, client_ports, fixture_feed, stack

sys.path.insert(0, str(ROOT))
from server.discovery import discovery_adapters

PORTS = client_ports(15519, 18219, 18119)


def verify(binaries, folder):
    # 同一域名不会重复提示，两端各用一对独立域名。
    board = '<div id="rank"><ul id="d-1">' + "".join(
        f'<li><a href="https://{kind}-{client}.invalid/story">GPU {kind}-{client}</a></li>'
        for client in ("web", "electron") for kind in ("keep", "hide")
    ) + "</ul></div>"
    with (
        patch.dict(os.environ, AI_DISCOVERY_HOT="1", AI_READER_DB=str(folder / "reader.sqlite")),
        patch("httpx.stream", return_value=nullcontext(httpx.Response(200, text=board))),
    ):
        assert discovery_adapters()["ithome"]()["count"] == 4
    with (
        fixture_feed() as url,
        stack(binaries, folder, ports=PORTS, allow_private=True) as api,
        httpx.Client(
            base_url=f"http://127.0.0.1:{PORTS[1]}/v1/", auth=(USER, PASSWORD), trust_env=False,
        ) as engine,
    ):
        engine.post("feeds", json={"feed_url": url}).raise_for_status()
        assert len(api.get("discovery").raise_for_status().json()["candidates"]) == 4
        assert len(api.get("sources").raise_for_status().json()["sources"]) == 1
        subprocess.run(["node", "tests/client/reader.mjs", "--discovery"], cwd=ROOT, check=True)
        assert not api.get("discovery").raise_for_status().json()["candidates"]
        feeds = {s["url"] for s in api.get("sources").raise_for_status().json()["sources"]}
        assert feeds == {url, "https://keep-web.invalid/rss", "https://keep-electron.invalid/rss"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--bin-dir", type=Path, default=ROOT / "data")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        verify(args.bin_dir.resolve(), Path(directory))
    print("PASS: discovery")
