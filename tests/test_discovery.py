import asyncio
import os
import tempfile
import unittest
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import httpx

from server.app import create_app
from server.discovery import discovery_adapters


IT = """<div id="rank"><ul id="d-1">
<li><a href="https://example.invalid/1">游戏更新</a></li>
<li><a href="https://Example.invalid/2">AI 芯片</a></li>
<li><a href="https://example.invalid/3">AI 芯片</a></li>
<li><a href="http://localhost/test">GPU</a></li>
<li><a href="https://example.invalid/2">AI 芯片</a></li>
</ul></div>"""


class DiscoveryTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, {
            "AI_READER_DB": os.path.join(directory, "reader.sqlite"),
            "AI_READER_TOKEN": "test-reader",
            "MINIFLUX_URL": "http://127.0.0.1:1",
            "MINIFLUX_USERNAME": "test",
            "MINIFLUX_PASSWORD": "test-only",
            "AI_DISCOVERY_HOT": "1",
        }, clear=True))
        self.feeds = []
        self.engine = self.enterContext(patch("httpx.request", side_effect=self.miniflux))
        self.http = self.enterContext(patch("httpx.stream", return_value=nullcontext(
            httpx.Response(200, text=IT)
        )))
        self.connect()

    def miniflux(self, method, url, **options):
        if method == "GET" and url.endswith("/feeds"):
            return httpx.Response(200, json=self.feeds)
        if method == "POST" and url.endswith("/import"):
            import xml.etree.ElementTree as ET
            link = ET.fromstring(options["content"]).find(".//outline[@xmlUrl]").attrib["xmlUrl"]
            self.feeds.append({"id": 8, "feed_url": link, "site_url": link, "disabled": False})
            return httpx.Response(201)
        if method == "GET" and url.endswith("/feeds/8"):
            return httpx.Response(200, json=self.feeds[0])
        if method == "PUT" and url.endswith("/feeds/8/refresh"):
            return httpx.Response(204)
        raise AssertionError((method, url))

    def connect(self):
        self.app = create_app()
        self.api = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app), base_url="http://test/api/v1/",
            headers={"Authorization": "Bearer test-reader"},
        )
        self.addAsyncCleanup(self.api.aclose)

    async def snapshot(self):
        return (await self.api.get("discovery")).raise_for_status().json()

    async def test_rank_is_measured_before_filtering_links_and_titles(self):
        before = datetime.now(UTC)
        run = discovery_adapters()["ithome"]()
        self.assertEqual(run["status"], "success")
        self.assertEqual(run["count"], 2)
        self.assertGreaterEqual(datetime.fromisoformat(run["next_at"]), before + timedelta(minutes=30))
        candidate, = (await self.snapshot())["candidates"]
        self.assertEqual(candidate["domain"], "example.invalid")
        self.assertEqual([hit["rank"] for hit in candidate["hits"]], [2, 3])
        for hit in candidate["hits"]:
            self.assertGreaterEqual(datetime.fromisoformat(hit["sampled_at"]), before)
            self.assertEqual(hit["source"], "ithome")
            self.assertEqual(hit["title"], "AI 芯片")
        self.assertFalse(self.feeds)

    async def test_finance_and_search_keep_each_channel_for_the_same_link(self):
        self.assertNotIn("algolia", discovery_adapters())
        os.environ.update(AI_DISCOVERY_SEARCH="algolia", AI_DISCOVERY_TOPIC="GPU")
        row = {"title": "GPU 发布", "url": "https://news.invalid/1"}
        self.http.return_value = nullcontext(httpx.Response(
            200, text='var all_1_data = {"data":[{"title":"GPU 发布","url":"https://news.invalid/1"}]};'
        ))
        self.assertEqual(discovery_adapters()["sina"]()["count"], 1)
        self.http.return_value = nullcontext(httpx.Response(200, json={"hits": [
            {"title": "Show HN", "url": None}, row, {"title": "Travel", "url": "https://other.invalid/2"}
        ]}))
        before = datetime.now(UTC)
        result = discovery_adapters()["algolia"]()
        self.assertIn("query=GPU", str(self.http.call_args.args[1]))
        self.assertGreaterEqual(datetime.fromisoformat(result["next_at"]), before + timedelta(days=1))
        candidate, = (await self.snapshot())["candidates"]
        self.assertCountEqual([(h["source"], h["rank"]) for h in candidate["hits"]],
                              [("sina", 1), ("algolia", 2)])

    async def test_rejection_is_durable_and_does_not_subscribe(self):
        run = discovery_adapters()["ithome"]
        run()
        response = await self.api.post("discovery/example.invalid/reject")
        self.assertEqual(response.status_code, 204)
        self.connect()
        run()
        self.assertEqual((await self.snapshot())["candidates"], [])
        self.assertEqual((await self.api.post("discovery/example.invalid/subscribe",
                         json={"url": "https://example.invalid/rss"})).status_code, 404)
        self.assertFalse(self.feeds)

    async def test_only_explicit_confirmation_of_a_matching_feed_creates_subscription(self):
        discovery_adapters()["ithome"]()
        path = "discovery/example.invalid/subscribe"
        self.assertTrue((await self.snapshot())["candidates"])
        self.assertEqual((await self.api.post(path, json={"url": "https://other.invalid/rss"})).status_code, 422)
        self.assertEqual((await self.api.post(path, json={"url": "https://example.invalid/rss"},
                        headers={"Authorization": ""})).status_code, 401)
        self.assertFalse(self.feeds)
        result = await self.api.post(path, json={"url": "https://example.invalid/rss"})
        self.assertEqual(len(result.raise_for_status().json()["added"]), 1)
        self.assertEqual(self.feeds[0]["feed_url"], "https://example.invalid/rss")
        self.assertFalse((await self.snapshot())["candidates"])

    async def test_failures_do_not_overwrite_prior_hits_and_respect_retry_after(self):
        refresh = discovery_adapters()["ithome"]
        refresh()
        prior = await self.snapshot()
        before = datetime.now(UTC)
        self.http.return_value = nullcontext(httpx.Response(429, headers={"Retry-After": "7200"}))
        result = refresh()
        self.assertEqual(result["status"], "rate_limited")
        self.assertGreaterEqual(datetime.fromisoformat(result["next_at"]), before + timedelta(hours=2))
        for response, status in [
            (httpx.Response(403), "restricted"), (httpx.Response(500), "failed"),
            (httpx.Response(302, headers={"Location": "http://127.0.0.1/"}), "failed"),
            (httpx.Response(200, text="<p>Missing board</p>"), "failed"),
        ]:
            self.http.return_value = nullcontext(response)
            self.assertEqual(refresh()["status"], status)
        self.http.side_effect = httpx.ReadTimeout("private")
        self.assertNotIn("private", str(refresh()))
        self.assertEqual(await self.snapshot(), prior)

    async def test_independent_schedule_and_on_demand_with_search_unavailable(self):
        def fixture(method, url, **opts):
            if "ithome" in url:
                return nullcontext(httpx.Response(200, text=IT))
            if "sina" in url:
                return nullcontext(httpx.Response(200, text='var all_1_data = {"data":[]};'))
            return nullcontext(httpx.Response(429, headers={"Retry-After": "3600"}))

        self.http.side_effect = fixture
        self.feeds.append({"id": 8, "feed_url": "https://feed.invalid/rss", "disabled": False})
        for enabled in (False, True):
            if enabled:
                os.environ["AI_DISCOVERY_SEARCH"] = "algolia"
                self.connect()
            async with self.app.router.lifespan_context(self.app):
                for _ in range(50):
                    sources = {s["source"]: s["status"] for s in (await self.snapshot())["channels"]}
                    if "running" not in sources.values() and "pending" not in sources.values():
                        break
                    await asyncio.sleep(0.05)
                self.assertEqual(sources, {"ithome": "success", "sina": "success",
                                            "algolia": "rate_limited" if enabled else "disabled"})
                self.assertEqual((await self.api.post("discovery/algolia/refresh")).status_code,
                                 429 if enabled else 409)
                self.assertEqual((await self.api.post("sources/8/refresh")).status_code, 202)
                if enabled:
                    self.assertEqual((await self.api.post("discovery/ithome/refresh")).status_code, 202)
        history = (await self.api.get("runs")).json()["runs"]
        self.assertCountEqual([(r["source"], r["status"]) for r in history],
                              [("ithome", "success"), ("ithome", "success"), ("sina", "success"),
                               ("algolia", "rate_limited"), ("8", "success"), ("8", "success")])

    async def test_search_requires_topic_in_title_even_if_provider_matches_a_comment(self):
        os.environ.update(AI_DISCOVERY_SEARCH="algolia", AI_DISCOVERY_TOPIC="GPU")
        self.http.return_value = nullcontext(httpx.Response(200, json={"hits": [
            {"title": "Running an LLM", "url": "https://example.invalid/story"}
        ]}))
        self.assertEqual(discovery_adapters()["algolia"]()["count"], 0)

    async def test_changed_ranks_replace_old_snapshot_and_subscribed_domain_is_hidden(self):
        refresh = discovery_adapters()["ithome"]
        refresh()
        changed = IT.replace('<li><a href="https://example.invalid/1">游戏更新</a></li>', "")
        self.http.return_value = nullcontext(httpx.Response(200, text=changed))
        refresh()
        candidate, = (await self.snapshot())["candidates"]
        self.assertEqual([h["rank"] for h in candidate["hits"]], [1, 2])
        self.feeds.append({"id": 8, "feed_url": "https://rss.invalid/a", "site_url": "https://example.invalid"})
        self.assertEqual((await self.snapshot())["candidates"], [])

    async def test_empty_lists_differ_from_malformed_data(self):
        os.environ["AI_DISCOVERY_SEARCH"] = "algolia"
        for name, valid in [("ithome", '<div id="rank"><ul id="d-1"></ul></div>'),
                            ("sina", 'var all_1_data = {"data":[]};'), ("algolia", '{"hits":[]}')]:
            self.http.return_value = nullcontext(httpx.Response(200, text=valid))
            self.assertEqual(discovery_adapters()[name]()["count"], 0)
            self.http.return_value = nullcontext(httpx.Response(200, text='{"error":"empty"}'))
            self.assertEqual(discovery_adapters()[name]()["status"], "failed")
