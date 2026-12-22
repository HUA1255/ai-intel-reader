import asyncio
import os
import tempfile
import unittest
from contextlib import nullcontext
from unittest.mock import patch

import httpx

from server.app import create_app


class SourcesTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, {
            "AI_READER_DB": os.path.join(directory, "reader.sqlite"),
            "AI_READER_TOKEN": "test-reader",
            "MINIFLUX_URL": "http://127.0.0.1:1",
            "MINIFLUX_USERNAME": "test",
            "MINIFLUX_PASSWORD": "test-only",
        }, clear=True))
        self.feeds = [
            {"id": 1, "title": "RSS", "feed_url": "https://example.invalid/rss"},
            {"id": 2, "title": "Lab", "feed_url": "https://alignment.anthropic.com/"},
        ]
        for feed in self.feeds:
            feed.update(category={"title": "Blogs"}, site_url="", disabled=False)
        self.icon = None
        self.calls = []
        self.enterContext(patch("httpx.request", self.engine))
        self.http = self.enterContext(patch("httpx.stream", return_value=nullcontext(
            httpx.Response(429, headers={"Retry-After": "900"})
        )))
        self.app = create_app()
        self.api = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app), base_url="http://test/api/v1/",
            headers={"Authorization": "Bearer test-reader"},
        )
        self.addAsyncCleanup(self.api.aclose)

    def engine(self, method, url, **options):
        path = httpx.URL(url).path
        self.calls.append((method, path))
        if path == "/v1/feeds":
            return httpx.Response(200, json=self.feeds)
        if path == "/v1/feeds/counters":
            return httpx.Response(200, json={"unreads": {}})
        if path == "/v1/feeds/2/icon":
            if self.icon:
                return httpx.Response(200, json=self.icon)
            return httpx.Response(404, json={"error_message": "resource not found"})
        if path == "/v1/feeds/2":
            if method == "PUT":
                self.feeds[1].update(options["json"])
            return httpx.Response(200, json=self.feeds[1])
        raise AssertionError(path)

    async def test_management_requires_login(self):
        del self.api.headers["Authorization"]
        for method, path in (("GET", "sources/2/icon"), ("POST", "sources"), ("PATCH", "sources/2"),
                             ("GET", "runs"), ("GET", "jobs/missing"), ("POST", "sources/2/refresh"), ("DELETE", "sources/2")):
            self.assertEqual((await self.api.request(method, path)).status_code, 401)
        self.assertFalse(self.calls)

    async def test_startup_checks_only_supplements_and_preserves_retry_after(self):
        async with self.app.router.lifespan_context(self.app):
            for _ in range(30):
                runs = (await self.api.get("runs")).raise_for_status().json()["runs"]
                if runs and runs[0]["finished_at"]:
                    break
                await asyncio.sleep(0.05)
        self.assertEqual([(run["source"], run["status"]) for run in runs], [("2", "rate_limited")])
        job = (await self.api.get("jobs/" + runs[0]["task_id"])).raise_for_status()
        self.assertEqual(job.json(), runs[0])
        self.assertEqual((await self.api.get("jobs/missing")).status_code, 404)
        self.assertTrue(runs[0]["next_at"])
        self.assertIsNone(runs[0]["count"])
        self.assertNotIn(("PUT", "/v1/feeds/1/refresh"), self.calls)
        self.assertNotIn(("PUT", "/v1/feeds/2/refresh"), self.calls)
        self.assertTrue(self.feeds[1]["disabled"])
        api = self.api
        rss, lab = (await api.get("sources")).json()["sources"]
        self.assertIsNone(rss["checked_at"])
        self.assertIsNone(rss["next_at"])
        self.assertFalse(lab["paused"])
        self.assertIn("429", lab["error"])
        for paused in (True, False):
            state = (await api.patch("sources/2", json={"paused": paused})).raise_for_status().json()
            self.assertEqual(state["paused"], paused)
            self.assertTrue(self.feeds[1]["disabled"])
        self.assertEqual(self.http.call_count, 1)

    async def test_cached_feed_icon(self):
        path = "sources/2/icon"
        png = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
        self.feeds[1]["icon"] = {"icon_id": 1, "feed_id": 2}
        self.icon = {"id": 1, "data": "image/png;base64," + png, "mime_type": "image/png"}
        response = await self.api.get(path)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["icon"], "data:image/png;base64," + png)

    async def test_custom_feeds_reuse_publisher_icons_without_credentials(self):
        feed = self.feeds[1]
        feed.update(disabled=True, site_url="https://tracker.invalid/example?secret=123")
        with patch("server.icons.download_image", return_value="data:image/x-icon;base64,AA==") as get:
            for url in ("https://alignment.anthropic.com/", "https://www.anthropic.com/engineering"):
                feed["feed_url"] = url
                response = (await self.api.get("sources/2/icon")).raise_for_status()
                self.assertEqual(response.json()["icon"], get.return_value)
            feed.update(disabled=False, feed_url=(
                "https://raw.githubusercontent.com/Olshansk/rss-feeds/main/feeds/feed_anthropic_news.xml"
            ))
            self.assertEqual((await self.api.get("sources/2/icon")).json()["icon"], get.return_value)
            self.assertEqual([call.args for call in get.call_args_list], [("https://www.anthropic.com/favicon.ico",)])
            feed.update(disabled=False, feed_url="https://openai.com/news/rss.xml")
            self.assertEqual((await self.api.get("sources/2/icon")).json()["icon"], get.return_value)
            self.assertEqual(get.call_args.args, ("https://openai.com/favicon.ico",))

    async def test_untrusted_icons(self):
        self.icon = {"mime_type": "image/png", "data": "image/png;base64,PGh0bWw+"}
        feed = self.feeds[1]
        feed.update(feed_url="https://example.org/news?lang=en", site_url="https://tracking.invalid/path")
        with patch("server.icons.download_image", return_value=None) as get:
            for _ in range(2):
                self.assertIsNone((await self.api.get("sources/2/icon")).raise_for_status().json()["icon"])
            self.assertEqual([call.args for call in get.call_args_list], [("https://example.org/favicon.ico",)])
            get.reset_mock()
            for url in ("https://127.0.0.1/", "https://foo.local/", "https://name:pw@example.org/",
                        "https://example.org:1234/", "https://site.invalid/rss?token=for-test"):
                feed["feed_url"] = url
                self.assertIsNone((await self.api.get("sources/2/icon")).raise_for_status().json()["icon"])
            get.assert_not_called()
