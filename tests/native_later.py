"""在独立端口核对稍后读与真实引擎的收藏、分享和已读状态。"""

import argparse
import tempfile
from pathlib import Path

import httpx

from native_engine import PASSWORD, ROOT, USER, fixture_feed, stack

PORTS = (15439, 18089, 18009)


def verify_later(binaries, directory):
    with (
        fixture_feed() as url,
        httpx.Client(
            base_url=f"http://127.0.0.1:{PORTS[1]}/v1/", auth=(USER, PASSWORD), trust_env=False,
        ) as engine,
    ):
        with stack(binaries, directory, ports=PORTS, allow_private=True) as api:
            engine.post("feeds", json={"feed_url": url}).raise_for_status()
            first, second = api.get("items").raise_for_status().json()["items"]
            entry_id = second["id"]
            path = f"me/items/{entry_id}"
            for _ in range(2):
                result = api.patch(path, json={"later": True}).raise_for_status().json()
                assert result["later"] and not result["starred"] and not result["read"]
            for invalid in (False, -1, "3", 0.2):
                assert api.patch(path, json={"position": invalid}).status_code == 422
            for _ in range(2):
                changed = api.patch(path, json={"position": 237}).raise_for_status().json()
                assert changed["position"] == 237 and changed["later"]
            original = engine.get(f"entries/{entry_id}").raise_for_status().json()
            assert not original["starred"] and not original["share_code"]
            assert original["status"] == "unread"

        with stack(binaries, directory, ports=PORTS, allow_private=True) as api:
            assert api.get(f"items/{entry_id}").json()["position"] == 237
            assert api.get("items").json()["items"][0]["position"] == 0
            assert api.get(f"items/{entry_id}").raise_for_status().json()["later"]
            only = api.get("items?state=later").raise_for_status().json()["items"]
            assert [e["id"] for e in only] == [entry_id] and only[0]["later"]
            assert api.get("items?state=read").json()["items"] == []
            for starred in (True, False):
                changed = api.patch(path, json={"starred": starred}).raise_for_status().json()
                assert changed["later"] and changed["starred"] is starred
                original = engine.get(f"entries/{entry_id}").raise_for_status().json()
                assert original["starred"] is starred and not original["share_code"]
            other = f"me/items/{first['id']}"
            api.patch(other, json={"read": True, "later": True}).raise_for_status()
            read = api.get("items?state=read").raise_for_status().json()["items"]
            assert [e["id"] for e in read] == [first["id"]]
            page = api.get("items?state=later&limit=1").raise_for_status().json()
            assert page["items"] == read
            params = {"cursor": page["next_cursor"]}
            assert api.get("items", params=params).status_code == 422
            params["state"] = "later"
            assert api.get("items", params=params).raise_for_status().json()["items"] == only
            for _ in range(2):
                result = api.patch(path, json={"later": False}).raise_for_status().json()
                assert not result["later"] and not result["starred"]
            assert api.get("items?state=later").json()["items"] == read
            assert api.patch(path, json={"later": "true"}).status_code == 422
            assert api.patch("me/items/9999", json={"later": True}).status_code == 404


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--bin-dir", type=Path, default=ROOT / "data")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        verify_later(args.bin_dir.resolve(), Path(directory))
    print("PASS: later, position, restart, star, share, read")
