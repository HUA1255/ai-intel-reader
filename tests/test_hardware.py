import os
import tempfile
import unittest
from contextlib import nullcontext
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import httpx

from server.app import create_app

DEVELOPER = "https://developer.nvidia.com/blog/feed/"
BLOG = "https://blogs.nvidia.com/feed/"
AMD = "https://ir.amd.com/news-events/press-releases/rss"
INTEL = "https://www.intc.com/news-events/press-releases/rss"
CISCO = "https://blogs.cisco.com/datacenter/feed"
DELL = "https://www.dell.com/en-us/blog/feed/"
MEMORY = "https://news.skhynix.com/feed/"
COMMUNITY = "https://news.ycombinator.com/rss"


class HardwareTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, {
            "AI_READER_TOKEN": "reader",
            **{k: os.environ[k] for k in ("SystemRoot",) if k in os.environ},
            "AI_READER_DB": str(Path(directory) / "reader.sqlite"),
            "MINIFLUX_URL": "http://127.0.0.1:1",
            "MINIFLUX_USERNAME": "test",
            "MINIFLUX_PASSWORD": "test-only",
        }, clear=True))
        self.entries = []
        self.enterContext(patch("httpx.request", self.engine))
        self.api = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=create_app()), base_url="http://test/api/v1/",
            headers={"Authorization": "Bearer reader"},
        )
        self.addAsyncCleanup(self.api.aclose)

    def add(self, origin, title, url=None):
        number = len(self.entries) + 1
        feed_id = [DEVELOPER, BLOG, AMD, INTEL, CISCO, DELL, MEMORY, COMMUNITY].index(origin) + 1
        self.entries.insert(0, {
            "id": number, "feed_id": feed_id, "feed": {"feed_url": origin, "id": feed_id},
            "author": "Example", "title": title, "url": url or f"https://example.org/{number}",
            "created_at": datetime.now(UTC).isoformat(), "published_at": "2026-12-01T12:00:00Z",
            "content": "<p>Short description</p>", "status": "unread", "starred": False,
        })

    def engine(self, method, url, params=None, **options):
        path = httpx.URL(url).path
        if path == "/v1/entries":
            entries = [e for e in self.entries if e["feed_id"] == params.get("feed_id", e["feed_id"])]
            return httpx.Response(200, json={"total": len(entries), "entries": entries})
        if path == "/v1/feeds":
            return httpx.Response(200, json=[e["feed"] for e in self.entries])
        for e in self.entries:
            if path == f"/v1/entries/{e['id']}":
                return httpx.Response(200, json=e)
            if path == f"/v1/feeds/{e['feed_id']}":
                return httpx.Response(200, json=e["feed"])
        raise AssertionError(path)

    async def test_unlink_three_sources_preserves_every_original(self):
        for feed in (DEVELOPER, BLOG, COMMUNITY):
            self.add(feed, "GPU", "https://developer.nvidia.com/blog/same")
        path = "items?view=featured"
        group = (await self.api.get(path)).json()["items"]
        self.assertEqual(len(group), 1)
        self.assertEqual(len(group[0]["alternatives"]), 2)
        (await self.api.patch("me/feedback/" + group[0]["id"], json={"separate": True})).raise_for_status()
        self.assertEqual(len((await self.api.get(path)).json()["items"]), 3)

    async def test_event_feedback_and_split(self):
        url = "https://developer.nvidia.com/blog/test"
        self.add(DEVELOPER, "GPU", url)
        self.add(COMMUNITY, "Community", url)
        self.add(MEMORY, "HBM4")
        self.add(INTEL, "Other")

        async def picks():
            return (await self.api.get("items?view=featured")).raise_for_status().json()["items"]

        (await self.api.post("me/topics", json={"name": "算力", "keywords": ["GPU", "HBM"]})).raise_for_status()
        page = await picks()
        self.assertEqual([row["id"] for row in page], ["3", "1"])
        self.assertEqual([row["id"] for row in page[1]["alternatives"]], ["2"])
        path = "me/feedback/1"
        (await self.api.patch(path, json={"rating": "more"})).raise_for_status()
        self.assertEqual([row["id"] for row in await picks()], ["1", "3"])
        (await self.api.patch(path, json={"rating": "less"})).raise_for_status()
        self.assertEqual([row["id"] for row in await picks()], ["3"])
        (await self.api.patch(path, json={"rating": "neutral", "separate": True})).raise_for_status()
        (await self.api.patch("me/topics/1", json={"following": False})).raise_for_status()
        self.assertEqual([row["id"] for row in await picks()], ["4", "3", "1", "2"])

    async def test_topic_rules_manual_and_restore(self):
        self.add(DEVELOPER, "Tune GPU kernels")
        self.add(MEMORY, "SK hynix unveils HBM4")
        response = await self.api.post("me/topics", json={"name": "算力", "keywords": ["计算", "FPGA"]})
        topic = response.raise_for_status().json()
        path = "me/topics/" + str(topic["id"])
        query = "items?topic_id=" + str(topic["id"])

        async def ids():
            return [e["id"] for e in (await self.api.get(query)).raise_for_status().json()["items"]]

        self.assertEqual(await ids(), ["1"])
        (await self.api.patch(path + "/items/2", json={"included": True})).raise_for_status()
        self.assertEqual(await ids(), ["2", "1"])
        (await self.api.patch(path, json={"following": False})).raise_for_status()
        self.assertFalse((await self.api.get("me/topics")).json()["topics"][0]["following"])
        (await self.api.patch(path, json={"following": True, "keywords": []})).raise_for_status()
        self.assertEqual(await ids(), ["2"])
        (await self.api.patch(path + "/items/2", json={"included": False})).raise_for_status()
        self.assertEqual(await ids(), [])

    async def test_distinguish_vendor_topics_and_earnings_without_promoting_rss_excerpt(self):
        self.add(DEVELOPER, "Tune GPU kernels")
        self.add(MEMORY, "SK hynix unveils HBM4")
        self.add(AMD, "AMD launches EPYC processors")
        self.add(INTEL, "Intel reports financial results")
        self.add(CISCO, "Storage networking with Ethernet")
        self.add(DELL, "PowerEdge servers for AI")
        page = (await self.api.get("items")).raise_for_status().json()
        topics = {i["vendor"]: i["topics"] for i in page["items"]}
        self.assertLessEqual({"计算", "GPU", "技术"}, set(topics["NVIDIA"]))
        self.assertLessEqual({"存储", "HBM", "产品"}, set(topics["SK hynix"]))
        self.assertLessEqual({"计算", "CPU", "产品"}, set(topics["AMD"]))
        self.assertIn("业绩", topics["Intel"])
        self.assertNotIn("产品", topics["Intel"])
        self.assertLessEqual({"网络", "存储", "数据中心"}, set(topics["Cisco"]))
        self.assertIn("服务器", topics["Dell"])
        item = (await self.api.get("items/1")).raise_for_status().json()
        self.assertEqual(item["origins"], [DEVELOPER])
        self.assertEqual((item["content_status"], item["content"]), ("pending", ""))
        self.assertEqual(item["summary"], "<p>Short description</p>")
        self.assertEqual(item["original_title"], "Tune GPU kernels")

    async def test_featured_groups_tracking_variants_and_preserves_versions_and_origins(self):
        base = "https://developer.nvidia.com/blog/test?version="
        self.add(DEVELOPER, "GPUs", base + "1&utm_medium=test#part")
        self.add(BLOG, "GPUs", base + "1")
        self.add(DEVELOPER, "GPUs", base + "2")
        page = (await self.api.get("items?view=featured")).raise_for_status().json()
        self.assertEqual([i["id"] for i in page["items"]], ["3", "2"])
        self.assertEqual(page["items"][1]["origins"], [BLOG, DEVELOPER])
        self.assertEqual(page["items"][0]["origins"], [DEVELOPER])
        full = (await self.api.get("items")).raise_for_status().json()
        self.assertEqual([i["id"] for i in full["items"]], ["3", "2", "1"])
        self.assertEqual(full["items"][2]["url"], base + "1&utm_medium=test#part")

    async def test_filter_by_publisher_feed_and_cross_vendor_topic(self):
        self.add(AMD, "New EPYC processors")
        self.add(INTEL, "Xeon guide")
        self.add(INTEL, "Quarterly results")
        page = (await self.api.get("items", params={"topic": "计算"})).raise_for_status().json()
        self.assertEqual([i["vendor"] for i in page["items"]], ["Intel", "AMD"])
        page = (await self.api.get("items", params={"topic": "技术", "source": 4})).raise_for_status().json()
        self.assertEqual([i["id"] for i in page["items"]], ["2"])
        page = (await self.api.get("items?publisher=amd&section=press")).raise_for_status().json()
        self.assertEqual([i["id"] for i in page["items"]], ["1"])

    async def test_fetch_on_official_host_only_and_search_body(self):
        self.add(AMD, "Press", "https://ir.amd.com/example")
        self.add(AMD, "Other", "https://example.org/other")
        html = '<article class="full-news-article"><p>Verified body</p></article>'
        with patch("httpx.stream", return_value=nullcontext(httpx.Response(200, text=html))):
            self.assertEqual((await self.api.post("items/2/fetch-content")).status_code, 422)
            item = (await self.api.post("items/1/fetch-content")).raise_for_status().json()
        self.assertEqual((item["content_status"], item["content"]), ("ready", "<p>Verified body</p>"))
        page = (await self.api.get("items?q=verified")).raise_for_status().json()
        self.assertEqual([i["id"] for i in page["items"]], ["1"])

        (await self.api.patch("me/settings", json={"interests": ["verified"]})).raise_for_status()
        picks = (await self.api.get("items?view=featured")).raise_for_status().json()["items"]
        self.assertEqual([item["id"] for item in picks], ["1"])
        topic = await self.api.post("me/topics", json={"name": "正文", "keywords": ["verified"]})
        query = "items?topic_id=" + str(topic.raise_for_status().json()["id"])
        self.assertEqual([i["id"] for i in (await self.api.get(query)).json()["items"]], ["1"])

    async def test_community_link_keeps_hardware_original_and_both_origins(self):
        url = "https://developer.nvidia.com/blog/test"
        self.add(DEVELOPER, "GPU", url)
        self.add(COMMUNITY, "Community", url)
        page = (await self.api.get("items?view=featured")).raise_for_status().json()
        self.assertEqual(len(page["items"]), 1)
        item = page["items"][0]
        self.assertEqual(item.get("origins"), [DEVELOPER, COMMUNITY])
        self.assertEqual(item["id"], "1")
        self.add(DEVELOPER, "GPU", url + "?utm_source=test")
        page = (await self.api.get("items?view=featured")).raise_for_status().json()
        self.assertEqual(len(page["items"]), 1)
        self.assertEqual(page["items"][0]["origins"], [DEVELOPER, COMMUNITY])
