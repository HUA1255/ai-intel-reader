"""用隔离的本地 Miniflux 验证兴趣、专题与事件。"""

import argparse
import subprocess
import tempfile
from pathlib import Path

import httpx

from native_engine import PASSWORD, ROOT, USER, client_ports, fixture_feed, stack

PORTS = client_ports(15525, 18225, 18125)


def verify(api, engine, client):
    def items(**params):
        return api.get("items", params=params).raise_for_status().json()["items"]

    def settings(words):
        api.patch("me/settings", json={"interests": words}).raise_for_status()

    settings(["hbm"])
    assert [row["title"] for row in items(view="featured")] == ["AI 芯片与 HBM"]
    settings(["FPGA"])
    assert not items(view="featured")
    settings([])
    assert len(items(view="featured")) == 2
    code = next(item for item in items() if "推理" in item["title"])
    engine.post(f"feeds/{code['source']}/entries/import", json={
        "title": "推理报道", "status": "unread", "content": "<p>另一出处</p>",
        "url": code["url"] + "&utm_source=community",
    }).raise_for_status()
    assert len(items()) == 3 and len(items(view="featured")) == 2
    if client:
        subprocess.run(["node", "tests/client/reader.mjs", "--topics"], cwd=ROOT, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--bin-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--client", action="store_true")
    args = parser.parse_args()
    with (
        tempfile.TemporaryDirectory() as directory,
        fixture_feed() as url,
        stack(args.bin_dir.resolve(), Path(directory), ports=PORTS, allow_private=True) as api,
        httpx.Client(
            base_url=f"http://127.0.0.1:{PORTS[1]}/v1/", auth=(USER, PASSWORD), trust_env=False,
        ) as engine,
    ):
        engine.post("feeds", json={"feed_url": url}).raise_for_status()
        verify(api, engine, args.client)
    print("PASS: topics")
