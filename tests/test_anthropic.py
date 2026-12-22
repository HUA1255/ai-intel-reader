import os
import tempfile
import unittest
from contextlib import nullcontext
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import httpx

from server.app import create_app

PREFIX = "https://raw.githubusercontent.com/Olshansk/rss-feeds/main/feeds/feed_anthropic_"
ALIGNMENT = "https://alignment.anthropic.com/"
URLS = {
    "engineering": PREFIX + "engineering.xml",
    "research": PREFIX + "research.xml",
    "news": PREFIX + "news.xml",
    "alignment": ALIGNMENT,
}
SHARED = "https://www.anthropic.com/research/example"


class AnthropicTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, {
            "AI_READER_TOKEN": "reader",
            "AI_READER_DB": str(Path(directory) / "sample.sqlite"),
            "MINIFLUX_URL": "http://127.0.0.1:1",
            "MINIFLUX_USERNAME": "test",
            "MINIFLUX_PASSWORD": "test-only",
        }, clear=True))
        self.feeds = [{"id": i, "feed_url": url, "disabled": url == ALIGNMENT}
                      for i, url in enumerate(URLS.values(), 1)]
        self.entries = []
        for feed, url in zip(self.feeds, (
            SHARED, SHARED, "https://www.anthropic.com/news/post", ALIGNMENT + "2026/note/"
        )):
            self.entries.append({
                "id": feed["id"], "feed_id": feed["id"], "feed": feed,
                "title": "Sample", "author": "Author", "content": "Summary",
                "url": url, "status": "unread", "starred": False,
                "published_at": "2026-12-01T00:00:00Z", "created_at": "2026-12-02T00:00:00Z",
            })
        self.enterContext(patch("httpx.request", self.engine))
        self.api = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=create_app()), base_url="http://test/api/v1/",
            headers={"Authorization": "Bearer reader"},
        )
        self.addAsyncCleanup(self.api.aclose)

    def engine(self, method, url, params=None, **options):
        path = httpx.URL(url).path
        if path == "/v1/import":
            self.feeds.append({"id": 4, "feed_url": self.index, "disabled": False,
                               "parsing_error_message": "unknown format"})
            return httpx.Response(201)
        if path == "/v1/feeds/4":
            if method == "PUT":
                self.feeds[-1].update(options["json"])
            return httpx.Response(200, json=self.feeds[-1])
        if path == "/v1/feeds/4/refresh":
            return httpx.Response(502)
        if path == "/v1/feeds/4/entries/import":
            payload = options["json"]
            if payload["url"] == getattr(self, "unavailable", ""):
                return httpx.Response(503)
            published = datetime.fromtimestamp(payload.get("published_at", 1), UTC)
            self.entries.append({
                "id": len(self.entries) + 1, "feed_id": 4, "feed": self.feeds[-1],
                "author": "", "content": "", "starred": False, **payload,
                "published_at": published.isoformat().replace("+00:00", "Z"),
                "created_at": "2026-12-02T00:00:00Z",
            })
            return httpx.Response(201, json={"id": len(self.entries)})
        if path == "/v1/feeds":
            return httpx.Response(200, json=self.feeds)
        if path == "/v1/entries":
            rows = [e for e in self.entries if e["feed_id"] == params["feed_id"]]
            rows.sort(key=lambda e: (e[params["order"]], e["id"]), reverse=params["direction"] == "desc")
            offset = params.get("offset", 0)
            return httpx.Response(200, json={
                "total": len(rows), "entries": rows[offset:offset + params["limit"]],
            })
        for entry in self.entries:
            if path == f"/v1/entries/{entry['id']}":
                return httpx.Response(200, json=entry)
        raise AssertionError((method, path))

    async def test_section_comes_from_subscription_even_when_article_paths_overlap(self):
        for i, section in enumerate(URLS, 1):
            params = {"publisher": "anthropic", "section": section}
            result = (await self.api.get("items", params=params)).raise_for_status().json()
            self.assertEqual([row["id"] for row in result["items"]], [str(i)])
            item = result["items"][0]
            self.assertEqual(item["publisher"], "anthropic")
            self.assertIn(section, item["sections"])
            self.assertIn(URLS[section], item["origins"])
            self.assertEqual(item["content_status"], "pending")
        self.assertEqual((await self.api.get("items?publisher=openai&section=alignment")).status_code, 422)

    async def test_detail_links_each_origin_without_replacing_the_requested_engine_entry(self):
        for selected in ("1", "2"):
            item = (await self.api.get("items/" + selected)).raise_for_status().json()
            self.assertEqual(item["id"], selected)
            self.assertEqual(item["url"], SHARED)
            self.assertCountEqual(item["origins"], [URLS["research"], URLS["engineering"]])
            self.assertCountEqual(item["sections"], ["engineering", "research"])
            self.assertEqual(item["content"], "")
            self.assertEqual(item["summary"], "Summary")

    async def import_blog(self, response, index=ALIGNMENT):
        self.index = index
        self.feeds.clear()
        self.entries = [e for e in self.entries if e["title"] != "Sample"]
        opml = f'<opml><body><outline text="Blog" xmlUrl="{index}"/></body></opml>'.encode()
        with patch("httpx.stream", return_value=nullcontext(response)):
            return (await self.api.post("import", content=opml)).raise_for_status().json()

    async def test_alignment_import_preserves_original_dates_and_rejects_external_links(self):
        page = """<div class="toc">
            <a href="2026/example/" class="paper"><h3>Example</h3>
            <div class="byline">Writer</div><div class="description">Summary</div>
            <div class="meta">Published December 1st, 2026</div></a>
            <a href="2026/example/#part" class="note"><h3>Duplicate</h3></a>
            <a href="//external.invalid/" class="note"><h3>Outside</h3></a>
            <a href="https://www.anthropic.com/research/sample"><h3>No date</h3></a></div>"""
        report = await self.import_blog(httpx.Response(200, text=page))
        self.assertEqual(report["fetch_failed"], [])
        items = (await self.api.get("items?section=alignment")).raise_for_status().json()["items"]
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["url"], ALIGNMENT + "2026/example/")
        self.assertEqual(items[0]["published_at"], "2026-12-01T00:00:00Z")
        self.assertEqual(items[0]["author"], "Writer")
        self.assertFalse(items[0]["read"])
        self.assertEqual(items[0]["content_status"], "pending")
        self.assertIsNone(items[1]["published_at"])

    async def test_invalid_directory_is_a_source_failure_even_if_the_subscription_was_added(self):
        result = await self.import_blog(httpx.Response(200, text="<div>changed</div>"))
        self.assertEqual(len(result["added"]), 1)
        self.assertIn("目录", result["fetch_failed"][0]["reason"])
        self.assertFalse(result["failed"])

    async def test_rate_limit_is_reported_and_blocks_a_second_request_until_retry_after(self):
        result = await self.import_blog(httpx.Response(429, headers={"Retry-After": "120"}))
        self.assertIn("429", result["fetch_failed"][0]["reason"])
        repeat = await self.import_blog(httpx.Response(200, text="unexpected retry"))
        self.assertEqual(result["fetch_failed"], repeat["fetch_failed"])

    async def test_partial_import_retry_does_not_reset_a_read_article(self):
        page = """<div class="toc"><a href="2026/a/"><h3>First</h3></a>
            <a href="2026/b/"><h3>Second</h3></a></div>"""
        self.unavailable = ALIGNMENT + "2026/a/"
        result = await self.import_blog(httpx.Response(200, text=page))
        self.assertTrue(result["fetch_failed"])
        self.entries[0]["status"] = "read"
        self.unavailable = ""
        repeat = await self.import_blog(httpx.Response(200, text=page))
        self.assertFalse(repeat["fetch_failed"])
        rows = (await self.api.get("items?section=alignment")).json()["items"]
        self.assertEqual([(r["title"], r["read"]) for r in rows], [("First", False), ("Second", True)])

    async def test_disabled_engine_rss_polling_does_not_block_blog_articles(self):
        page = httpx.Response(200, text="<d-article><p>Article body</p></d-article>")
        with patch("httpx.stream", return_value=nullcontext(page)):
            result = (await self.api.post("items/4/fetch-content")).raise_for_status().json()
        self.assertEqual(result["content_status"], "ready")
        self.assertEqual(result["content"], "<p>Article body</p>")

    async def test_official_cards_use_the_section_not_the_path_and_exclude_team_links(self):
        index = "https://www.anthropic.com/engineering"
        page = """<main><article><header><a href="/research/team/foo">Team</a>
            <time>Nov 25, 2026</time></header><h3><a href="/research/example">Sample</a></h3>
            </article></main>"""
        report = await self.import_blog(httpx.Response(200, text=page), index)
        self.assertFalse(report["fetch_failed"])
        result = await self.api.get("items?section=engineering")
        self.assertEqual([(row["url"], row["published_at"]) for row in result.json()["items"]],
                         [(SHARED, "2026-11-25T00:00:00Z")])

    async def test_official_card_preserves_public_cover_without_importing_unsafe_markup(self):
        page = """<main><article><img src="/covers/sample.jpg" onerror="bad()">
            <h3><a href="/research/example">Post</a></h3><p>Summary</p></article>
            <article><img src="http://127.0.0.1/private"><h3><a href="/engineering/next">Next</a></h3>
            </article></main>"""
        result = await self.import_blog(httpx.Response(200, text=page), "https://www.anthropic.com/engineering")
        self.assertFalse(result["fetch_failed"])
        items = (await self.api.get("items?section=engineering")).raise_for_status().json()["items"]
        self.assertEqual(items[0]["images"], ["https://www.anthropic.com/covers/sample.jpg"])
        self.assertFalse(items[1]["images"])
        item = (await self.api.get("items/" + items[0]["id"])).raise_for_status().json()
        self.assertIn("Summary", item["summary"])
        self.assertNotIn("onerror", item["summary"])

    async def test_research_keeps_the_official_institute_original(self):
        url = "https://institute.anthropic.com/example"
        page = f'<main><article><h3><a href="{url}">Institute</a></h3></article></main>'
        result = await self.import_blog(httpx.Response(200, text=page), "https://www.anthropic.com/research")
        self.assertFalse(result["fetch_failed"])
        rows = (await self.api.get("items?section=research")).json()["items"]
        self.assertEqual([row["url"] for row in rows], [url])

    async def test_refusal_keeps_the_entry_unavailable_on_retry(self):
        refused = await self.import_blog(httpx.Response(403, text="private-response"))
        error = refused["fetch_failed"][0]["reason"]
        self.assertIn("403", error)
        self.assertNotIn("private-response", error)
        retry = await self.import_blog(httpx.Response(200, text="unexpected retry"))
        self.assertEqual(retry["fetch_failed"], refused["fetch_failed"])
