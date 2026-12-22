"""隔离引擎清理和离线副本验证。"""

import argparse
from pathlib import Path
import subprocess
import tempfile
import time

import httpx

from native_engine import PASSWORD, ROOT, USER, client_ports, fixture_feed, stack


PORTS = client_ports(25424, 28424, 28024)


def populate(engine, url):
    feed = engine.post("feeds", json={"feed_url": url}).raise_for_status().json()
    return str(feed["feed_id"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bin-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--client", action="store_true")
    args = parser.parse_args()
    with (
        tempfile.TemporaryDirectory() as folder,
        fixture_feed() as url,
        httpx.Client(
            base_url=f"http://127.0.0.1:{PORTS[1]}/v1/", auth=(USER, PASSWORD), timeout=35, trust_env=False,
        ) as engine,
    ):
        def services():
            return stack(args.bin_dir.resolve(), Path(folder), allow_private=True, ports=PORTS)

        with services() as api:
            source = populate(engine, url)
            api.post("me/topics", json={"name": "GPU"}).raise_for_status()
            api.patch("me/topics/1/items/1", json={"included": True}).raise_for_status()
            api.patch("sources/" + source, json={"paused": True}).raise_for_status()
            assert api.post("me/sync").raise_for_status().json() == {"removed": []}
            assert api.get("me/topics?entry_id=1").json()["topics"][0]["included"]
            engine.delete("feeds/" + source).raise_for_status()
            assert engine.get("entries/1").status_code == 404
            assert api.get("items/1").status_code == 404
        with services() as api:
            deadline = time.monotonic() + 5
            while api.get("me/topics?entry_id=1").json()["topics"][0]["included"]:
                assert time.monotonic() < deadline, "启动同步没有清除专题关联"
                time.sleep(0.1)
            assert api.post("me/sync").raise_for_status().json() == {"removed": []}
            print("PASS: inactive feed retained, startup cleanup, idempotence", flush=True)
            if args.client:
                for target in ("web", "electron"):
                    populate(engine, url)
                    subprocess.run(["node", "tests/client/reader.mjs", "--cleanup", f"--{target}-only"],
                                   cwd=ROOT, check=True)
