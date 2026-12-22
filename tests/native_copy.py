"""在隔离的 Windows 原生服务上验收 Web 和 Electron 的交接模板。"""

import argparse
import subprocess
import tempfile
from pathlib import Path

import httpx

from native_engine import PASSWORD, ROOT, USER, client_ports, fixture_feed, stack

PORTS = client_ports(21302, 21301, 21300)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--bin-dir", type=Path, default=ROOT / "data")
    args = parser.parse_args()
    with (
        tempfile.TemporaryDirectory() as folder,
        fixture_feed() as url,
        stack(args.bin_dir.resolve(), Path(folder), ports=PORTS, allow_private=True),
        httpx.Client(
            base_url=f"http://127.0.0.1:{PORTS[1]}/v1/", auth=(USER, PASSWORD), trust_env=False,
        ) as engine,
    ):
        engine.post("feeds", json={"feed_url": url}).raise_for_status()
        subprocess.run(["node", "tests/client/reader.mjs", "--copy"], cwd=ROOT, check=True)
        entries = engine.get("entries").raise_for_status().json()["entries"]
        assert entries and all(not e["starred"] and not e["share_code"] for e in entries)
        print("PASS: no star or share changes")
