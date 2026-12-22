import os
import tempfile
import unittest
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET

import httpx
from bs4 import BeautifulSoup

from server.app import create_app

RSS = "https://openai.com/news/rss.xml"
FEED = {"id": 5, "feed_url": RSS, "disabled": False}


def article(number, tags):
    return {
        "id": number, "feed_id": 5, "feed": FEED, "tags": tags, "author": "Example",
        "published_at": "2026-12-01T12:00:00Z", "created_at": "2026-12-02T12:00:00Z",
        "url": f"https://openai.com/index/example-{number}", "title": f"Sample {number}",
        "content": "<p>Summary</p>", "starred": False, "status": "unread",
    }


class ArticleTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, {
            "AI_READER_TOKEN": "reader",
            **{k: os.environ[k] for k in ("SystemRoot",) if k in os.environ},
            "AI_READER_DB": str(Path(directory) / "db" / "test.sqlite"),
            "MINIFLUX_URL": "http://127.0.0.1:1",
            "MINIFLUX_USERNAME": "test",
            "MINIFLUX_PASSWORD": "test-only",
        }, clear=True))
        self.feed = FEED.copy()
        self.body = "<p>First text</p><pre><code>sample()</code></pre>"
        self.entries = [article(4, ["Research"]), article(3, ["Engineering"]),
                        article(2, ["Product"]), article(1, ["Engineering", "unknown-published"])]
        self.enterContext(patch("httpx.request", self.engine))
        self.enterContext(patch("httpx.stream", lambda *a, **kw: nullcontext(
            httpx.Response(200, text=f"<article>{self.body}</article>")
        )))
        self.api = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=create_app()), base_url="http://test/api/v1/",
            headers={"Authorization": "Bearer reader"},
        )
        self.addAsyncCleanup(self.api.aclose)

    def engine(self, method, url, params=None, **options):
        path = httpx.URL(url).path
        if path == "/v1/feeds":
            return httpx.Response(200, json=[FEED])
        if path == "/v1/entries":
            entries = self.entries
            if "before_entry_id" in params:
                entries = [e for e in entries if e["id"] < int(params["before_entry_id"])]
            if "tags" in params:
                entries = [e for e in entries if params["tags"].title() in e["tags"]]
            entries = sorted(entries, key=lambda e: (e["created_at"], e["id"]), reverse=True)
            offset = params.get("offset", 0)
            return httpx.Response(200, json={
                "total": len(entries), "entries": entries[offset:offset + params["limit"]],
            })
        if path == "/v1/feeds/5" and method == "GET":
            return httpx.Response(200, json=self.feed)
        for entry in self.entries:
            if path == f"/v1/entries/{entry['id']}":
                return httpx.Response(200, json=entry)
        if path.startswith("/v1/entries/"):
            return httpx.Response(404)
        raise AssertionError(path)

    async def test_engineering_pagination_excludes_news_and_does_not_promote_abstract(self):
        params = {"publisher": "openai", "section": "engineering", "limit": 1}
        page = (await self.api.get("items", params=params)).raise_for_status().json()
        self.assertEqual([item["id"] for item in page["items"]], ["3"])
        detail = (await self.api.get("items/3")).json()
        self.assertEqual(detail["publisher"], "openai")
        self.assertEqual(detail["origins"], [RSS])
        self.assertEqual(detail["sections"], ["news", "engineering"])
        self.assertEqual(detail["content_status"], "pending")
        self.assertEqual(detail["summary"], "<p>Summary</p>")
        self.assertEqual(detail["published_at"], "2026-12-01T12:00:00Z")
        params["cursor"] = page["next_cursor"]
        second = (await self.api.get("items", params=params)).json()
        self.assertEqual([item["id"] for item in second["items"]], ["1"])
        self.assertIsNone(second["items"][0]["published_at"])
        self.assertIsNone(second["next_cursor"])
        params["section"] = "research"
        self.assertEqual((await self.api.get("items", params=params)).status_code, 422)

    async def test_openai_numbered_code_preserves_lines_indent_and_links(self):
        self.body = (
            '<pre><div><span>1</span><div>if x &lt; 3:</div></div>'
            '<div><span>2</span><div>    <a href="https://example.org/">run()</a></div></div>'
            '<div><span>3</span><div></div></div>'
            '<div><span>4</span><div>finish()</div></div></pre>'
            '<pre><code>plain()</code></pre>'
        )
        item = (await self.api.post("items/4/fetch-content")).raise_for_status().json()
        doc = BeautifulSoup(item["content"], "html.parser")
        expected = "if x < 3:\n    run()\n\nfinish()"
        self.assertEqual([block.get_text() for block in doc.select("pre")], [expected, "plain()"])
        self.assertEqual(doc.select_one("pre a")["href"], "https://example.org/")
        self.assertIn(expected, item["markdown"])

    async def test_openai_mixed_rows_remain_intact(self):
        self.body = '<pre><div><span>1</span><div>first()</div></div><div>next()</div></pre>'
        item = (await self.api.post("items/4/fetch-content")).raise_for_status().json()
        self.assertIn(self.body, item["content"])

    async def test_reader_copy_links_exclude_private_urls_and_login_parameters(self):
        entry = self.entries[0]
        for url in (
            "http://127.0.0.1:18000/timeline/articles/all/4",
            "https://example.org/article?token=sample",
            "https://example.org/article#access_token=sample",
            "https://example.org/article#/login?auth=sample",
        ):
            entry["url"] = url
            self.assertFalse((await self.api.get("items/4")).raise_for_status().json()["url"])
        entry["url"] = "https://example.org/article?version=1#tokenization"
        self.assertEqual((await self.api.get("items/4")).json()["url"], entry["url"])

    async def test_external_feed_content_allows_public_references_only(self):
        entry = self.entries[0]
        entry.update(feed={"feed_url": "https://example.org/feed"}, url="javascript:void(0)",
                     content='<script>bad()</script><form><input></form>'
                             '<a href="data:text/html,unsafe">危险</a>'
                             '<a href="http://localhost/">本地</a>'
                             '<iframe src="https://example.org"></iframe>'
                             '<img src="https://example.org/sample.jpg" onerror="bad()">'
                             '<pre><code>1 &lt; 2</code></pre><table><tr><td>HBM</td></tr></table>')
        result = (await self.api.get("items/4")).raise_for_status().json()
        self.assertFalse(result["url"])
        for text in ("script", "form", "href=", "iframe", "onerror"):
            self.assertNotIn(text, result["content"])
        for text in ("https://example.org/sample.jpg", "1 &lt; 2", "<td>HBM</td>"):
            self.assertIn(text, result["content"])

    async def test_publication_dates_use_local_days_and_skip_unknown_dates(self):
        params = {"since": "2026-12-02", "until": "2026-12-02", "timezone": "Pacific/Auckland"}
        page = (await self.api.get("items", params=params)).raise_for_status().json()
        self.assertEqual([i["id"] for i in page["items"]], ["4", "3", "2"])
        params["timezone"] = "UTC"
        self.assertEqual((await self.api.get("items", params=params)).json()["items"], [])
        params["until"] = "2026-12-01"
        self.assertEqual((await self.api.get("items", params=params)).status_code, 422)

    async def test_search_uses_latest_body_and_filters_before_pagination(self):
        self.body = "<p>AI <b>芯片</b>推理性能</p>"
        for number in (1, 3):
            (await self.api.post(f"items/{number}/fetch-content")).raise_for_status()
        params = {"publisher": "openai", "section": "engineering", "topic": "推理",
                  "q": "ai 芯片", "limit": 1}
        first = (await self.api.get("items", params=params)).raise_for_status().json()
        self.assertEqual([i["id"] for i in first["items"]], ["3"])
        second = {**params, "cursor": first["next_cursor"]}
        self.assertEqual((await self.api.get("items", params={**second, "q": "硬件"})).status_code, 422)
        self.assertEqual((await self.api.get("items", params=second)).json()["items"][0]["id"], "1")
        self.body = "<p>AI 芯片的新文</p>"
        (await self.api.post("items/3/fetch-content")).raise_for_status()
        result = (await self.api.get("items", params=params)).json()
        self.assertEqual([i["id"] for i in result["items"]], ["1"])

    async def test_article_revisions_follow_body_not_lastmod_or_related_posts(self):
        path = "items/3"
        first = (await self.api.post(path + "/fetch-content")).raise_for_status().json()
        self.assertEqual((first["id"], first["revision"], first["content_status"]), ("3", 1, "ready"))
        self.assertIn("sample()", first["markdown"])
        self.entries[1]["changed_at"] = "2026-12-22T19:30:00Z"
        self.entries[1]["starred"] = True
        self.body += "<h2>Keep reading</h2><a>Another article</a>"
        same = (await self.api.post(path + "/fetch-content")).raise_for_status().json()
        self.assertEqual((same["id"], same["revision"], same["starred"]), ("3", 1, True))
        self.body = "<p>Revised text</p><h2>Authors</h2>Alice, Bob"
        revised = (await self.api.post(path + "/fetch-content")).raise_for_status().json()
        self.assertEqual(revised["author"], "Alice, Bob")
        self.assertEqual(revised["revision"], 2)
        self.assertEqual(revised, (await self.api.get(path)).json())
        self.assertEqual(revised["published_at"], first["published_at"])
        self.assertEqual(revised["id"], first["id"])
        history = (await self.api.get(path + "/revisions")).raise_for_status().json()
        self.assertEqual([r["content"] for r in history["revisions"]], [first["content"], self.body])
        page = (await self.api.get("items?section=engineering")).json()
        self.assertEqual(page["items"][0]["revision"], 2)
        self.assertEqual(page["items"][0]["content_status"], "ready")

    async def test_disabled_feed_keeps_old_article_without_refresh(self):
        path = "items/3/fetch-content"
        before = (await self.api.post(path)).raise_for_status().json()
        self.feed["disabled"] = True
        self.body = "<p>New text</p>"
        self.assertEqual((await self.api.post(path)).status_code, 409)
        self.assertEqual((await self.api.get("items/3")).json(), before)

    async def test_discovered_url_without_publication_date_lastmod_only_prompts_recheck(self):
        # 样本在引擎边界重放。站点地图只触发复查，不能推断正文变化或首发时间。
        sitemap = ET.fromstring("""
            <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
              <url><loc>https://openai.com/index/example-5</loc><lastmod>2026-12-02</lastmod></url>
            </urlset>
        """)
        url = sitemap.findtext(".//{*}loc")
        self.assertEqual((await self.api.get("items/5")).status_code, 404)
        self.entries.insert(0, article(5, ["unknown-published"]))
        page = (await self.api.get("items?publisher=openai&section=news")).json()
        self.assertEqual(page["items"][0]["url"], url)
        check = "items/5/fetch-content"
        first = (await self.api.post(check)).raise_for_status().json()
        self.assertIsNone(first["published_at"])
        self.assertEqual(first["revision"], 1)
        sitemap.find(".//{*}lastmod").text = "2026-12-18"
        self.entries[0]["changed_at"] = sitemap.findtext(".//{*}lastmod") + "T00:00:00Z"
        self.assertEqual((await self.api.post(check)).json(), first)
        self.assertEqual(len((await self.api.get("items/5/revisions")).json()["revisions"]), 1)

    async def test_rate_limit_blocks_other_articles_on_host_across_restart(self):
        path = "items/3/fetch-content"
        limited = httpx.Response(429, headers={"Retry-After": "120"}, text="private message")
        with patch("httpx.stream", return_value=nullcontext(limited)) as fetch:
            before = datetime.now(UTC)
            self.assertEqual((await self.api.post(path)).status_code, 429)
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=create_app()), base_url=self.api.base_url,
                headers=self.api.headers,
            ) as restarted:
                detail = (await restarted.get("items/3")).json()
                self.assertEqual(detail["content_status"], "failed")
                self.assertEqual(detail["summary"], "<p>Summary</p>")
                self.assertIn("429", detail["content_error"])
                self.assertNotIn("private", str(detail))
                self.assertGreaterEqual(datetime.fromisoformat(detail["retry_at"]), before + timedelta(seconds=120))
                self.assertEqual((await restarted.post("items/4/fetch-content")).status_code, 429)
                other = (await restarted.get("items/4")).json()
                self.assertEqual(other.get("retry_at"), detail["retry_at"])
                self.assertIn("429", other["content_error"])
                self.assertEqual(fetch.call_count, 1)

    async def test_refused_original_is_paused_but_readable_by_link(self):
        path = "items/3/fetch-content"
        refused = httpx.Response(403, text="confidential")
        with patch("httpx.stream", return_value=nullcontext(refused)) as fetch:
            self.assertEqual((await self.api.post(path)).status_code, 403)
            detail = (await self.api.get("items/3")).json()
            self.assertEqual(detail["url"], self.entries[1]["url"])
            self.assertEqual(detail["content_status"], "restricted")
            self.assertIn("403", detail["content_error"])
            self.assertNotIn("confidential", str(detail))
            self.assertEqual((await self.api.post(path)).status_code, 403)
            self.assertEqual(fetch.call_count, 1)

    async def test_timeout_keeps_old_revision_then_same_starred_article_recovers(self):
        path = "items/3/fetch-content"
        self.entries[1]["starred"] = True
        previous = (await self.api.post(path)).raise_for_status().json()
        with patch("httpx.stream", side_effect=httpx.ReadTimeout("private")) as fetch:
            self.assertEqual((await self.api.post(path)).status_code, 504)
            detail = (await self.api.get("items/3")).json()
            self.assertEqual(detail["content"], previous["content"])
            self.assertEqual(detail["content_status"], "ready")
            self.assertIn("超时", detail["content_error"])
            self.assertNotIn("private", str(detail))
            self.assertEqual((await self.api.post(path)).status_code, 504)
            self.assertEqual(fetch.call_count, 1)
        with patch("server.articles.datetime", wraps=datetime) as clock:
            clock.now.return_value = datetime.fromisoformat(detail["retry_at"]) + timedelta(seconds=1)
            self.body = "<p>Updated text</p>"
            recovered = (await self.api.post(path)).raise_for_status().json()
            self.assertEqual((recovered["id"], recovered["revision"], recovered["starred"]), ("3", 2, True))
            self.assertNotIn("content_error", recovered)
            history = (await self.api.get("items/3/revisions")).json()
            self.assertEqual([r["content"] for r in history["revisions"]], [previous["content"], self.body])

    async def test_rejects_error_pages_oversize_and_missing_article_without_new_revision(self):
        for number, response in enumerate([
            httpx.Response(503, text="<article>Maintenance</article>"),
            httpx.Response(200, text="<main>Layout changed</main>"),
            httpx.Response(200, text="<article>Summary</article>"),
            httpx.Response(200, text="<article>" + ("x" * 6000000) + "</article>"),
        ], 1):
            with self.subTest(number), patch("httpx.stream", return_value=nullcontext(response)):
                self.assertEqual((await self.api.post(f"items/{number}/fetch-content")).status_code, 502)
                detail = (await self.api.get(f"items/{number}")).json()
                self.assertEqual((detail["content_status"], detail["revision"]), ("failed", 0))
                self.assertTrue(detail["content_error"])
                self.assertTrue(detail["retry_at"])

    async def test_list_and_detail_offer_same_media_without_promoting_unsafe_or_missing_images(self):
        self.entries[0].update(
            feed={"feed_url": "https://example.org/feed"},
            enclosures=[{"url": "https://example.org/video", "mime_type": "video/mp4"},
                        {"url": "https://example.org/cover.jpg", "mime_type": "image/jpeg"}],
            content='<img src="https://example.org/pixel" width="1">'
                    '<img src="https://example.org/a.png?token=sample">'
                    '<img src="http://127.0.0.1/p.png"><img src="https://example.org/chart.png">',
        )
        rows = (await self.api.get("items")).raise_for_status().json()["items"]
        self.assertEqual(rows[0]["images"], ["https://example.org/cover.jpg", "https://example.org/chart.png"])
        self.assertNotIn("content", rows[0])
        self.assertFalse(rows[1].get("images"))
        item = (await self.api.get("items/4")).raise_for_status().json()
        self.assertEqual(item["images"], rows[0]["images"])

    async def test_media_download_is_authorized_bound_to_entry_and_pins_the_public_address(self):
        src = "https://images.example.org/cover.png"
        self.entries[0]["content"] = f'<img src="{src}">'
        response = httpx.Response(200, headers={"content-type": "image/png"},
                                  stream=httpx.ByteStream(b"\x89PNG\r\n\x1a\nexample"))
        address = [(2, 1, 6, "", ("93.184.216.34", 443))]
        with (patch("socket.getaddrinfo", return_value=address),
              patch("httpx.Client.stream", return_value=nullcontext(response)) as fetch):
            path = "items/4/image"
            self.assertEqual((await self.api.post(path, json=src, headers={"authorization": ""})).status_code, 401)
            self.assertEqual((await self.api.post(path, json=src + "x")).status_code, 404)
            fetch.assert_not_called()
            result = (await self.api.post(path, json=src)).raise_for_status()
            self.assertEqual(result.json(), "data:image/png;base64,iVBORw0KGgpleGFtcGxl")
            self.assertEqual(str(fetch.call_args.args[1]), "https://93.184.216.34/cover.png")
            self.assertEqual(fetch.call_args.kwargs["extensions"]["sni_hostname"], "images.example.org")
            self.assertEqual(fetch.call_args.kwargs["headers"], {"Host": "images.example.org", "Accept-Encoding": "identity"})

    async def test_media_denies_private_redirects_mismatched_types_and_oversized_responses(self):
        url = "https://example.org/cover.png"
        self.entries[0]["content"] = f'<img src="{url}">'
        public = [(2, 1, 6, "", ("93.184.216.34", 443))]
        private = [(2, 1, 6, "", ("127.0.0.1", 443))]
        for response in (
            httpx.Response(302, headers={"location": "https://another.example.org/image.png"}),
            httpx.Response(200, headers={"content-type": "image/png"}, stream=httpx.ByteStream(b"<html>")),
            httpx.Response(200, headers={"content-type": "image/png"},
                           stream=httpx.ByteStream(b"\x89PNG\r\n\x1a\n" + bytes(5 * 1024 * 1024))),
            httpx.Response(403),
        ):
            with (patch("socket.getaddrinfo", side_effect=[public, private]),
                  patch("httpx.Client.stream", return_value=nullcontext(response)) as fetch):
                result = await self.api.post("items/4/image", json=url)
                self.assertEqual(result.status_code, 404)
                self.assertEqual(fetch.call_count, 1)

    async def test_media_follows_latest_sanitized_revision(self):
        self.body = '<p>Original</p><img src="/chart.png">'
        detail = (await self.api.post("items/4/fetch-content")).raise_for_status().json()
        self.assertEqual(detail["images"], ["https://openai.com/chart.png"])
        self.body = '<p>Updated</p><img src="/updated.png">'
        (await self.api.post("items/4/fetch-content")).raise_for_status()
        rows = (await self.api.get("items")).raise_for_status().json()["items"]
        self.assertEqual(rows[0]["images"], ["https://openai.com/updated.png"])
        self.assertNotIn("content", rows[0])

    async def test_validates_redirects_and_keeps_only_public_media_and_links(self):
        redirect = httpx.Response(308, headers={"location": "https://unapproved.example.org/a"})
        with patch("httpx.stream", return_value=nullcontext(redirect)) as fetch:
            self.assertEqual((await self.api.post("items/3/fetch-content")).status_code, 502)
            self.assertEqual(fetch.call_count, 1)
        html = """<article><p>Original</p><pre><code>sample()</code></pre>
            <a href="javascript:bad()">Link</a><img src="/example.png" onerror="bad()">
            <script>dangerous()</script><a href="/next/">Next</a><form>submit</form>
            <table><tr><td>2</td></tr></table><img src="http://127.0.0.1/local"></article>"""
        same = httpx.Response(308, headers={"location": "/index/example-4/"})
        with patch("httpx.stream", side_effect=[nullcontext(same), nullcontext(httpx.Response(200, text=html))]):
            body = (await self.api.post("items/4/fetch-content")).raise_for_status().json()["content"]
            for token in ("<form", "submit", "bad()", "dangerous()", "127.0.0.1"):
                self.assertNotIn(token, body)
            for token in ("sample()", "<td>2", "https://openai.com/example.png", "https://openai.com/next/"):
                self.assertIn(token, body)

    async def test_native_reader_supplies_title_once_and_excludes_interactive_instructions(self):
        self.entries[1]["title"] = "Sample-Title 3"
        self.body = ('<h1><span>Sample‑Title </span><span>3</span></h1><p class="sr-only">Resize artwork</p>'
                     '<p>Original report</p><h2>Details</h2>')
        response = await self.api.post("items/3/fetch-content")
        body = response.raise_for_status().json()
        self.assertEqual(body["title"], "Sample-Title 3")
        self.assertEqual(body["content"], "<p>Original report</p><h2>Details</h2>")

    async def test_featured_is_one_finite_local_day_even_when_the_model_is_off(self):
        path = "items?view=featured&timezone=Asia/Shanghai"
        clock = self.enterContext(patch("server.timeline.datetime", wraps=datetime))
        now = datetime(2026, 12, 2, 17, tzinfo=UTC)
        clock.now.side_effect = lambda zone: now.astimezone(zone)
        self.assertEqual((await self.api.get(path)).json(), {"items": [], "next_cursor": None})
        self.assertEqual(len((await self.api.get("items?view=featured&timezone=UTC")).json()["items"]), 4)
        for count in (0, 1, 50):
            self.entries = [
                {**article(i, []), "created_at": now.isoformat()}
                for i in range(1, count + 1)
            ]
            page = (await self.api.get(path)).raise_for_status().json()
            self.assertEqual(len(page["items"]), min(count, 10))
            self.assertIsNone(page["next_cursor"])
            if count:
                self.assertEqual(page["items"][0]["id"], str(count))
        self.assertEqual((await self.api.get("items?view=featured&timezone=Unknown")).status_code, 422)
        self.assertEqual((await self.api.get("items?view=other")).status_code, 422)

    async def test_all_keyset_survives_insertion_and_non_monotonic_discovery_ids(self):
        self.entries[1]["created_at"] = "2026-12-03T12:00:00Z"
        first = (await self.api.get("items?view=all&limit=1")).raise_for_status().json()
        self.assertEqual([e["id"] for e in first["items"]], ["3"])
        self.entries.insert(0, {**article(5, []), "created_at": "2026-12-04T12:00:00Z"})
        params = {"view": "all", "limit": 2, "cursor": first["next_cursor"]}
        for changed in ({"view": "featured"}, {"state": "read"}, {"source": 5}):
            self.assertEqual((await self.api.get("items", params=params | changed)).status_code, 422)
        more = (await self.api.get("items", params=params)).raise_for_status().json()
        self.assertEqual([e["id"] for e in more["items"]], ["4", "2"])
        params["cursor"] = more["next_cursor"]
        last = (await self.api.get("items", params=params)).raise_for_status().json()
        self.assertEqual([e["id"] for e in last["items"]], ["1"])
        self.assertIsNone(last["next_cursor"])
        self.assertEqual((await self.api.get("items?view=all")).json()["items"][0]["id"], "5")
