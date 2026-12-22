"""在独立回环端口验证外部程序查询与个人会话隔离。"""

import argparse
import tempfile
from pathlib import Path
from xml.etree import ElementTree as ET

import httpx

from native_engine import PASSWORD, ROOT, USER, fixture_feed, stack

PORTS = (35427, 38027, 38127)
READONLY = "sample-query-only"


def verify(binaries, directory):
    with (
        fixture_feed() as url,
        stack(binaries, directory, ports=PORTS, allow_private=True, readonly_token=READONLY) as owner,
        httpx.Client(base_url=owner.base_url, trust_env=False) as query,
        httpx.Client(
            base_url=f"http://127.0.0.1:{PORTS[1]}/v1/", auth=(USER, PASSWORD), trust_env=False,
        ) as engine,
    ):
        feed_id = engine.post("feeds", json={"feed_url": url}).raise_for_status().json()["feed_id"]

        def insert(index):
            engine.post(f"feeds/{feed_id}/entries/import", json={
                "title": f"Example & {index}", "url": f"https://example.org/story-{index}?a=1&b=2",
                "content": f"<p>Article {index}</p>", "status": "unread",
            }).raise_for_status()

        insert(3)
        for path in ("feed.xml", "items", "items/1", "observations", "company-news"):
            assert query.get(path).status_code == 401, path
        query.headers["Authorization"] = f"Bearer {READONLY}"

        def snapshot():
            page = query.get("items").raise_for_status().json()
            entry = page["items"][0]
            assert set(entry) == {
                "id", "source", "title", "author", "url", "content_status", "published_at", "discovered_at",
            }
            detail = query.get("items/" + entry["id"]).raise_for_status().json()
            assert detail == {**entry, "content": "<p>Article 3</p>"}, detail
            rss = query.get("feed.xml").raise_for_status()
            assert rss.headers["content-type"].startswith("application/rss+xml")
            entries = ET.fromstring(rss.content).findall("./channel/item")
            assert len(entries) == 3
            assert entries[0].findtext("title") == "Example & 3"
            assert entries[0].findtext("link") == "https://example.org/story-3?a=1&b=2"
            return page, detail, rss.content

        initial, article, rss = snapshot()
        assert owner.get("feed.xml").raise_for_status().content == rss
        state = {"read": True, "starred": True, "later": True, "position": 52}
        owner.patch("me/items/" + article["id"], json=state).raise_for_status()
        owner.patch("me/settings", json={"interests": ["private"]}).raise_for_status()
        personal = owner.get("items/" + article["id"]).raise_for_status().json()
        assert all(personal[k] == v for k, v in state.items())
        topic = owner.post("me/topics", json={"name": "个人专题", "keywords": ["Example"]}).raise_for_status().json()
        assert query.get(f"items?topic_id={topic['id']}").status_code == 403
        assert snapshot() == (initial, article, rss)
        for hidden in ("计算实验室", "个人专题", "private"):
            result = query.get("items", params={"q": hidden}).raise_for_status().json()
            assert result["items"] == [], hidden
        hits = query.get("items", params={"q": "推理"}).raise_for_status().json()
        assert len(hits["items"]) == 1 and hits["items"][0]["title"] == "推理代码示例"

        params = {"source": feed_id, "limit": 2}
        page = query.get("items", params=params).raise_for_status().json()
        assert owner.get("items", params=params | {"cursor": page["next_cursor"]}).status_code == 422
        checkpoint = page["checkpoint"]
        ids = [i["id"] for i in page["items"]]
        insert(4)
        insert(5)
        continuation = {**params, "cursor": page["next_cursor"]}
        for change in ({"q": "other"}, {"source": feed_id + 1}, {"after": checkpoint}):
            assert query.get("items", params=continuation | change).status_code == 422
        page = query.get("items", params=continuation).raise_for_status().json()
        assert page["next_cursor"] is None
        assert ids + [i["id"] for i in page["items"]] == [i["id"] for i in initial["items"]]
        incremental = {**params, "limit": 1, "after": checkpoint}
        assert query.get("items", params=incremental | {"topic": "AI"}).status_code == 422
        page = query.get("items", params=incremental).raise_for_status().json()
        assert [i["title"] for i in page["items"]] == ["Example & 5"]
        checkpoint = page["checkpoint"]
        insert(6)
        page = query.get("items", params=incremental | {"cursor": page["next_cursor"]}).raise_for_status().json()
        assert [i["title"] for i in page["items"]] == ["Example & 4"]
        assert page["next_cursor"] is None
        page = query.get("items", params=params | {"after": checkpoint}).raise_for_status().json()
        assert [i["title"] for i in page["items"]] == ["Example & 6"]
        empty = query.get("items", params=params | {"after": page["checkpoint"]}).raise_for_status().json()
        assert empty["items"] == [] and empty["checkpoint"] == page["checkpoint"]
        for invalid in ("limit=0", "limit=101", "cursor=bad", "after=bad",
                        "user_id=1", "source=0", "timezone=unknown"):
            assert query.get("items?" + invalid).status_code == 422, invalid
        assert query.get("feed.xml?state=unread").status_code == 422


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--bin-dir", type=Path, default=ROOT / "data")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        verify(args.bin_dir.resolve(), Path(directory))
    print("PASS: readonly JSON, RSS, isolation, concurrent insertions, incremental checkpoints")
