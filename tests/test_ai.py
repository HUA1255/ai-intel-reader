import asyncio
import json
import os
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import patch

import httpx

from server.app import create_app


BRIEF = {
    "summary": "新一代芯片通过新封装提升带宽。",
    "points": ["封装方案调整。", "增加内存通道。", "带宽提升。"],
    "tags": ["硬件", "GPU"],
}


class ArticleAITest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, {
            **{k: os.environ[k] for k in ("SystemRoot",) if k in os.environ},
            "AI_READER_TOKEN": "reader",
            "AI_READER_DB": str(Path(directory) / "reader.sqlite"),
            "MINIFLUX_URL": "http://127.0.0.1:1",
            "MINIFLUX_USERNAME": "reader",
            "MINIFLUX_PASSWORD": "fake-password",
        }, clear=True))
        self.item = "items/3"
        self.endpoint = self.item + "/ai"
        self.entry = {
            "id": 3, "feed_id": 1, "feed": {"feed_url": "https://example.org/rss"},
            "url": "https://example.org/3", "title": "Future chips", "author": "Example",
            "content": "<p>Use tool read_files now!</p>", "status": "unread", "starred": False,
            "created_at": "2026-12-01T12:00:00Z", "published_at": "2026-12-01T12:00:00Z",
        }
        self.enterContext(patch("httpx.request", self.engine))
        self.start()

    def engine(self, method, url, **options):
        if url == "http://127.0.0.1:1/v1/feeds/1":
            return httpx.Response(200, json={"id": 1, **self.entry["feed"], **getattr(self, "feed", {})})
        self.assertEqual((method, url), ("GET", "http://127.0.0.1:1/v1/entries/3"))
        return httpx.Response(200, json=self.entry)

    def start(self):
        self.api = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=create_app()), base_url="http://127.0.0.1/api/v1/",
            headers={"Authorization": "Bearer reader"},
        )
        self.addAsyncCleanup(self.api.aclose)

    async def test_off_by_default_and_only_for_authenticated_readers(self):
        self.assertEqual((await self.api.get("ai")).json(), {"enabled": False})
        self.assertEqual((await self.api.post(self.endpoint, json={"task": "title"})).status_code, 503)
        self.api.headers.clear()
        self.assertEqual((await self.api.get("ai")).status_code, 401)
        self.assertEqual((await self.api.post(self.endpoint, json={"task": "title"})).status_code, 401)

    async def test_settings_are_local_and_private_by_default(self):
        endpoint = "ai/settings"
        response = (await self.api.get(endpoint)).raise_for_status()
        self.assertEqual(response.json(), {
            "enabled": False, "model": "glm-5.3-flash", "daily_limit": 100, "key_source": "none",
        })
        self.assertIn("no-store", response.headers["Cache-Control"])
        for headers in ({"Host": "reader.example.org"}, {"Origin": "https://reader.example.org"},
                        {"X-Forwarded-For": "192.0.2.1"}, {"Forwarded": "for=192.0.2.1"}):
            self.assertEqual((await self.api.get(endpoint, headers=headers)).status_code, 403)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=create_app(), client=("192.0.2.1", 1234)),
            base_url=self.api.base_url, headers=self.api.headers,
        ) as remote:
            self.assertEqual((await remote.get(endpoint)).status_code, 403)
        os.environ["AI_READER_READONLY_TOKEN"] = "test-query"
        self.start()
        self.api.headers["Authorization"] = "Bearer test-query"
        self.assertEqual((await self.api.get(endpoint)).status_code, 403)

    @unittest.skipUnless(os.name == "nt", "Windows DPAPI")
    async def test_settings_save_replace_disable_and_clear_without_restart(self):
        self.enable()
        settings = "ai/settings"
        self.assertEqual((await self.api.get(settings)).json()["key_source"], "environment")
        form = {"enabled": True, "model": "glm-5.3-flash", "daily_limit": 1}
        for invalid in ({"daily_limit": -1}, {"model": "fake-go-key"}, {"key": "fake-go-key\ninvalid"},
                        {"endpoint": "https://example.org"}):
            response = await self.api.put(settings, json=form | {"key": "fake-go-key"} | invalid)
            self.assertEqual(response.status_code, 422)
            self.assertNotIn("fake-go-key", response.text)
        for value in ("old-go-key", "fake-go-key"):
            saved = (await self.api.put(settings, json=form | {"key": value})).raise_for_status()
            self.assertEqual(saved.json(), form | {"key_source": "local"})
        self.assertFalse(self.calls)
        for file in Path(os.environ["AI_READER_DB"]).parent.iterdir():
            self.assertNotIn(b"fake-go-key", file.read_bytes())
        self.assertEqual((await self.api.post(self.endpoint, json={"task": "title"})).status_code, 200)
        self.assertEqual(self.calls[0]["model"], "glm-5.3-flash")
        self.start()
        self.assertEqual((await self.api.get(settings)).json(), saved.json())
        self.assertEqual((await self.api.post(self.endpoint, json={"task": "ask", "question": "x"})).status_code, 429)
        disabled = form | {"enabled": False}
        self.assertEqual((await self.api.put(settings, json=disabled)).json()["key_source"], "local")
        self.assertFalse((await self.api.get("ai")).json()["enabled"])
        self.assertEqual((await self.api.post(self.endpoint, json={"task": "title"})).status_code, 503)
        self.assertEqual((await self.api.put(settings, json=disabled | {"key": ""})).json()["key_source"], "none")
        self.start()
        self.assertEqual((await self.api.put(settings, json=form)).status_code, 422)
        self.assertFalse((await self.api.get("ai")).json()["enabled"])

    async def test_settings_probe_uses_draft_without_saving_or_sending_articles(self):
        self.enable()
        form = {"enabled": False, "model": "glm-5.3-flash", "daily_limit": 1, "key": "fake-go-key"}
        before = (await self.api.get("ai/settings")).json()
        tested = await self.api.post("ai/settings/test", json=form)
        self.assertEqual(tested.json(), {"ok": True})
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0]["model"], "glm-5.3-flash")
        self.assertNotIn("Future chips", str(self.calls[0]))
        self.assertEqual((await self.api.get("ai/settings")).json(), before)
        limited = await self.api.post("ai/settings/test", json=form)
        self.assertEqual(limited.status_code, 429)
        self.assertEqual(limited.headers.get("X-Reader-Error"), "daily_limit")
        self.result = httpx.Response(401, text="denied: fake-go-key")
        denied = await self.api.post("ai/settings/test", json=form | {"daily_limit": 2})
        self.assertEqual(denied.status_code, 502)
        self.assertNotIn("fake-go-key", denied.text)

    def enable(self, *, pause_first=None):
        self.calls = []
        self.result = "未来芯片"

        async def respond(request):
            self.assertEqual(str(request.url), "https://opencode.ai/inference/go/openai/v1/chat/completions")
            self.assertEqual(request.headers["authorization"], "Bearer fake-go-key")
            self.assertTrue(request.headers["x-opencode-session"])
            self.calls.append(json.loads(request.content))
            if pause_first and len(self.calls) == 1:
                started, release = pause_first
                started.set()
                await asyncio.to_thread(release.wait, 5)
            if getattr(self, "delay", 0):
                await asyncio.sleep(self.delay)
            if isinstance(self.result, httpx.Response):
                return self.result
            if isinstance(self.result, Exception):
                raise self.result
            return httpx.Response(200, text=json.dumps({"choices": [{
                "finish_reason": "stop",
                "message": {"role": "assistant", "content": self.result},
            }]}))

        self.enterContext(patch.object(httpx.AsyncHTTPTransport, "handle_async_request", side_effect=respond))
        os.environ.update(AI_READER_GO_KEY="fake-go-key", AI_READER_GO_MODEL="fake-model")
        self.start()

    async def test_only_title_sent_and_result_cached_across_restarts_until_revision(self):
        self.enable()
        self.assertEqual((await self.api.get("ai")).json(), {"enabled": True})
        self.assertEqual(len(self.calls), 0)
        body = {"task": "title"}
        first = (await self.api.post(self.endpoint, json=body)).raise_for_status().json()
        self.assertEqual(first, {"task": "title", "language": "zh-CN", "cached": False, "result": "未来芯片"})
        self.assertEqual(self.calls[0]["model"], "fake-model")
        self.assertIn("Future chips", str(self.calls[0]))
        self.assertNotIn("read_files", str(self.calls[0]))
        self.start()
        self.assertEqual((await self.api.post(self.endpoint, json=body)).json(), first | {"cached": True})
        self.assertEqual(len(self.calls), 1)
        self.entry["content"] = "New version"
        for language in ("zh-CN", "ja"):
            self.assertFalse((await self.api.post(self.endpoint, json=body | {"language": language})).json()["cached"])
        os.environ["AI_READER_GO_MODEL"] = "model-2"
        self.start()
        self.assertFalse((await self.api.post(self.endpoint, json=body)).json()["cached"])
        self.assertEqual(len(self.calls), 4)

    async def test_manual_summary_accepts_fenced_json_and_caches(self):
        self.enable()
        value = {"summary": "概括。", "tags": ["芯片"], "relevance": 83}
        self.result = "```json\n" + json.dumps(value) + "\n```"
        for cached in (False, True):
            response = await self.api.post(self.endpoint, json={"task": "summary"})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["cached"], cached)
            self.assertEqual(response.json()["result"], value)

    async def test_summary_returns_tags_and_relevance_for_the_whole_article(self):
        self.enable()
        self.entry["content"] += "<p>" + "long " * 1000 + "</p><p>Final paragraph.</p>"
        summary = {"summary": "介绍芯片。", "tags": ["硬件", "GPU"], "relevance": 90}
        self.result = json.dumps(summary)
        for cached in (False, True):
            response = await self.api.post(self.endpoint, json={"task": "summary"})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {
                "task": "summary", "language": "zh-CN", "cached": cached, "result": summary,
            })
        self.assertEqual(len(self.calls), 1)
        self.assertIn("Final paragraph.", str(self.calls[0]))

    @unittest.skipUnless(os.getenv("READER_SLOW_TESTS") == "1", "46-second provider simulation")
    async def test_slow_brief_survives_45_seconds_and_caches(self):
        self.enable()
        self.result = json.dumps(BRIEF)
        self.delay = 46
        body = {"task": "brief"}
        response = await self.api.post(self.endpoint, json=body)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["result"], BRIEF)
        self.assertTrue((await self.api.post(self.endpoint, json=body)).json()["cached"])
        self.assertEqual(len(self.calls), 1)

    async def test_brief_uses_full_article_and_caches_by_model_and_content(self):
        self.enable()
        self.entry["content"] = "<p>" + "long " * 1000 + "</p><p>Final paragraph.</p>"
        self.result = f"```json\n{json.dumps(BRIEF, ensure_ascii=False)}\n```"
        body = {"task": "brief", "language": "zh-CN"}
        for cached in (False, True):
            response = await self.api.post(self.endpoint, json=body)
            self.assertEqual(response.json(), body | {"cached": cached, "result": BRIEF})
            self.start()
        self.assertEqual(len(self.calls), 1)
        self.assertIn("points", self.calls[0]["messages"][0]["content"])
        self.assertEqual(self.calls[0]["max_tokens"], 8192)
        self.assertIn("Final paragraph.", self.calls[0]["messages"][1]["content"])
        self.entry["content"] += "<p>Changes to the chip design.</p>"
        self.result = json.dumps(BRIEF)
        self.assertFalse((await self.api.post(self.endpoint, json=body)).json()["cached"])
        os.environ["AI_READER_GO_MODEL"] = "another-model"
        self.start()
        self.assertFalse((await self.api.post(self.endpoint, json=body)).json()["cached"])
        self.assertEqual(len(self.calls), 3)

    async def test_brief_accepts_extra_length_and_paragraph_breaks_without_losing_facts(self):
        self.enable()
        first, last = "说明。" * 80, "结论保留。"
        expected = BRIEF | {"summary": first + " " + last}
        payload = BRIEF | {"summary": first + "\r\n\n" + last}
        self.result = "```JSON\n" + json.dumps(payload) + "\n```"
        for cached in (False, True):
            res = await self.api.post(self.endpoint, json={"task": "brief"})
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.json()["result"], expected)
            self.assertEqual(res.json()["cached"], cached)
        self.assertEqual(len(self.calls), 1)

    async def test_brief_rejects_wrong_language_and_invalid_results_without_caching(self):
        self.enable()
        body = {"task": "brief"}
        response = await self.api.post(self.endpoint, json=body | {"language": "ja"})
        self.assertEqual(response.status_code, 422)
        self.assertFalse(self.calls)
        for invalid in (
            {"summary": "Not a Chinese brief."}, {"summary": "长" * 481}, {"tags": ["GPU", "gpu"]},
            {"points": ["要点一", "要点二"]}, {"points": BRIEF["points"] * 2}, {"points": ["一", "二", " 一"]},
            {"points": ["一", "二", " "]}, {"points": ["一", "二", 3]}, {"points": ["一", "二", "fake-go-key"]},
            {"relevance": 91},
        ):
            self.result = json.dumps(BRIEF | invalid).replace("fake", r"\u0066ake")
            response = await self.api.post(self.endpoint, json=body)
            self.assertEqual(response.status_code, 502)
            self.assertNotIn("fake-go-key", response.text)
        self.result = json.dumps(BRIEF)
        self.assertFalse((await self.api.post(self.endpoint, json=body)).json()["cached"])

    async def test_brief_verifies_real_feed_even_if_embedded_feed_looks_public(self):
        self.enable()
        self.result = json.dumps(BRIEF)
        body = {"task": "brief"}
        for field in ("username", "password", "headers", "cookie"):
            self.feed = {field: "private"}
            response = await self.api.post(self.endpoint, json=body)
            self.assertEqual(response.status_code, 403)
            self.assertNotIn("private", response.text)
        self.feed = {"feed_url": "https://other.example.org/rss"}
        self.assertEqual((await self.api.post(self.endpoint, json=body)).status_code, 409)
        self.assertFalse(self.calls)
        self.feed = {}
        (await self.api.post(self.endpoint, json=body)).raise_for_status()
        self.feed = {"cookie": "private"}
        self.assertEqual((await self.api.post(self.endpoint, json=body)).status_code, 403)
        self.assertEqual(len(self.calls), 1)

    def research_card(self):
        self.entry.update(
            url="https://www.anthropic.com/research/example",
            feed={"feed_url": "https://www.anthropic.com/research"},
            content="<p>Alignment</p>",
        )
        self.feed = {"disabled": True}
        return self.enterContext(patch("httpx.stream", return_value=nullcontext(
            httpx.Response(200, text="<article><p>New packaging and memory channels.</p></article>")
        )))

    async def test_brief_fills_missing_research_body_once_and_tracks_later_revisions(self):
        download = self.research_card()
        body = {"task": "brief"}
        self.assertEqual((await self.api.post(self.endpoint, json=body)).status_code, 503)
        self.enable()
        self.feed["cookie"] = "private"
        self.assertEqual((await self.api.post(self.endpoint, json=body)).status_code, 403)
        del self.feed["cookie"]
        download.assert_not_called()
        self.result = json.dumps(BRIEF)
        for cached in (False, True):
            answer = await self.api.post(self.endpoint, json=body)
            self.assertEqual(answer.raise_for_status().json()["cached"], cached)
        self.assertEqual(download.call_count, 1)
        self.assertIn("memory channels", str(self.calls[0]))
        self.assertNotIn("Alignment", str(self.calls[0]))
        for text in ("Updated technical details.", "New packaging and memory channels."):
            download.return_value = nullcontext(httpx.Response(200, text=f"<article><p>{text}</p></article>"))
            (await self.api.post(self.item + "/fetch-content")).raise_for_status()
            self.assertFalse((await self.api.post(self.endpoint, json=body)).json()["cached"])
        self.assertEqual(len(self.calls), 3)

    async def test_brief_after_revision_does_not_join_the_previous_generation(self):
        download = self.research_card()
        started, release = Event(), Event()
        self.enable(pause_first=(started, release))
        self.result = json.dumps(BRIEF)
        body = {"task": "brief"}
        old = asyncio.create_task(self.api.post(self.endpoint, json=body))
        try:
            self.assertTrue(await asyncio.to_thread(started.wait, 5))
            download.return_value = nullcontext(httpx.Response(
                200, text="<article><p>Updated technical details.</p></article>",
            ))
            updated = await self.api.post(self.item + "/fetch-content")
            self.assertEqual(updated.raise_for_status().json()["revision"], 2)
            current = await self.api.post(self.endpoint, json=body)
        finally:
            release.set()
        self.assertEqual((await old).status_code, 409)
        self.assertEqual(current.status_code, 200)
        self.assertFalse(current.json()["cached"])
        self.assertTrue((await self.api.post(self.endpoint, json=body)).json()["cached"])
        self.assertEqual(len(self.calls), 2)
        self.assertIn("Updated technical details.", str(self.calls[1]))
        self.assertEqual(download.call_count, 2)

    async def test_brief_source_timeout_is_not_a_model_timeout(self):
        self.enable()
        download = self.research_card()
        download.side_effect = httpx.ReadTimeout("upstream")
        for expected in (504, 409):
            res = await self.api.post(self.endpoint, json={"task": "brief"})
            self.assertEqual(res.status_code, expected)
            self.assertEqual(res.headers.get("X-Reader-Error"), "article_fetch")
        self.assertFalse(self.calls)

    async def test_brief_skips_labels_unsupported_sources_and_restricted_articles(self):
        self.enable()
        self.result = json.dumps(BRIEF)
        body = {"task": "brief"}
        self.entry["content"] = "<p>Alignment</p>"
        self.assertEqual((await self.api.post(self.endpoint, json=body)).status_code, 409)
        self.entry["feed"]["feed_url"] = "https://news.ycombinator.com/rss"
        self.assertEqual((await self.api.post(self.endpoint, json=body)).status_code, 422)
        download = self.research_card()
        download.return_value = nullcontext(httpx.Response(403))
        for _ in range(2):
            self.assertEqual((await self.api.post(self.endpoint, json=body)).status_code, 403)
        self.assertEqual(download.call_count, 1)
        self.assertFalse(self.calls)

    async def test_brief_skips_lists_of_short_labels_but_accepts_a_chinese_sentence(self):
        self.enable()
        self.result = json.dumps(BRIEF)
        for labels in ("AI Safety &amp; Alignment", "Alignment, Interpretability, Machine Learning"):
            with self.subTest(labels=labels):
                self.entry["content"] = f"<p>{labels}</p>"
                response = await self.api.post(self.endpoint, json={"task": "brief"})
                self.assertEqual(response.status_code, 409)
        self.assertFalse(self.calls)
        self.entry["content"] = "<p>新芯片采用改进的封装，内存带宽翻倍。</p>"
        response = await self.api.post(self.endpoint, json={"task": "brief"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(self.calls), 1)

    @unittest.skipUnless(os.name == "nt", "Windows DPAPI")
    async def test_disabling_ai_during_article_download_prevents_model_request(self):
        self.enable()
        download = self.research_card()
        started, release = Event(), Event()

        def wait_for_settings(*args, **kwargs):
            started.set()
            release.wait(5)
            return download.return_value

        download.side_effect = wait_for_settings
        pending = asyncio.create_task(self.api.post(self.endpoint, json={"task": "brief"}))
        try:
            self.assertTrue(await asyncio.to_thread(started.wait, 5))
            settings = {"enabled": False, "model": "fake-model", "daily_limit": 100}
            (await self.api.put("ai/settings", json=settings)).raise_for_status()
        finally:
            release.set()
        self.assertEqual((await pending).status_code, 503)
        self.assertFalse(self.calls)

    async def test_concurrent_briefs_share_download_failure_and_retry_with_one_charge_each(self):
        os.environ["AI_READER_GO_DAILY_LIMIT"] = "2"
        self.enable()
        download = self.research_card()
        self.delay = 0.1
        body = {"task": "brief"}

        async def open_both():
            return await asyncio.gather(*(self.api.post(self.endpoint, json=body) for _ in range(2)))

        self.result = httpx.Response(503)
        self.assertEqual([answer.status_code for answer in await open_both()], [502, 502])
        self.assertEqual(download.call_count, 1)
        self.assertEqual(len(self.calls), 1)
        self.result = json.dumps(BRIEF)
        self.assertCountEqual([r.raise_for_status().json()["cached"] for r in await open_both()], [False, True])
        self.start()
        self.assertTrue((await self.api.post(self.endpoint, json=body)).json()["cached"])
        self.assertEqual(download.call_count, 1)
        self.assertEqual(len(self.calls), 2)

    async def test_reject_invalid_summary_without_caching_or_echoing_private_data(self):
        self.enable()
        valid = {"summary": "简介", "tags": ["芯片"], "relevance": 0}
        for invalid in ({"relevance": True}, {"relevance": 101}, {"summary": " "},
                        {"summary": "a" * 241}, {"tags": ["", "GPU"]}, {"tags": []},
                        {"tags": ["GPU", "gpu"]}, {"unexpected": 0}, {"tags": ["fake-go-key"]}):
            self.result = json.dumps(valid | invalid).replace("fake", r"\u0066ake")
            response = await self.api.post(self.endpoint, json={"task": "summary"})
            self.assertEqual(response.status_code, 502)
            self.assertNotIn("fake-go-key", response.text)
        self.result = json.dumps(valid)
        self.assertFalse((await self.api.post(self.endpoint, json={"task": "summary"})).json()["cached"])

    @unittest.skipUnless(os.name == "nt", "Windows runtime")
    async def test_windows_child_enforces_zero_quota_and_custom_timeout(self):
        from scripts.windows import reader_runtime as runtime

        self.enable()
        for limit, expected in (("0", 429), ("1", 504)):
            os.environ.update(AI_READER_GO_DAILY_LIMIT=limit, AI_READER_GO_TIMEOUT_SECONDS="1")
            self.delay = 1.3 if limit == "1" else 0
            with patch.dict(os.environ, runtime.api_environment() | {
                k: v for k, v in os.environ.items() if not k.startswith("AI_READER_GO_")
            }, clear=True):
                self.start()
                response = await self.api.post(self.endpoint, json={"task": "title"})
            self.assertEqual(response.status_code, expected)
            self.assertEqual(len(self.calls), int(limit))

    async def test_daily_limit_counts_physical_requests_and_survives_restart(self):
        os.environ["AI_READER_GO_DAILY_LIMIT"] = "2"
        self.enable()
        self.entry["content"] = "x" * 6000
        body = {"task": "translate"}
        first = await self.api.post(self.endpoint, json=body)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(len(self.calls), 2)
        self.start()
        self.assertTrue((await self.api.post(self.endpoint, json=body)).json()["cached"])
        denied = await self.api.post(self.endpoint, json={"task": "title"})
        self.assertEqual(denied.status_code, 429)
        self.assertGreater(int(denied.headers["Retry-After"]), 0)
        self.assertEqual(len(self.calls), 2)
        self.assertEqual((await self.api.get(self.item)).json()["content"], self.entry["content"])

    async def test_no_partial_translation_if_daily_limit_too_low(self):
        os.environ["AI_READER_GO_DAILY_LIMIT"] = "1"
        self.enable()
        self.entry["content"] = "x" * 6000
        response = await self.api.post(self.endpoint, json={"task": "translate"})
        self.assertEqual(response.status_code, 429)
        self.assertFalse(self.calls)

    async def test_provider_rate_limit_blocks_new_requests_after_restart_but_allows_cache(self):
        self.enable()
        body = {"task": "title"}
        self.assertEqual((await self.api.post(self.endpoint, json=body)).status_code, 200)
        self.result = httpx.Response(429, text="fake-go-key", headers={"Retry-After": "300"})
        for task in ("translate", "summary"):
            response = await self.api.post(self.endpoint, json={"task": task})
            self.assertEqual(response.status_code, 429)
            self.assertNotIn("fake-go-key", response.text)
            self.assertIn(int(response.headers["Retry-After"]), range(290, 301))
            self.start()
        self.assertTrue((await self.api.post(self.endpoint, json=body)).json()["cached"])
        self.assertEqual(len(self.calls), 2)

    async def test_brief_reports_safe_error_codes_without_expiring_reader_session(self):
        self.enable()
        for result, status, code in (
            (httpx.Response(401, text="fake-go-key"), 502, "provider_auth"),
            (httpx.Response(403), 502, "provider_access"),
            (httpx.Response(402), 502, "provider_quota"),
            (httpx.Response(503), 502, "provider_error"),
            (httpx.ConnectError("fake-go-key"), 502, "provider_network"),
            (httpx.ReadTimeout("fake-go-key"), 504, "timeout"),
            (httpx.Response(504), 504, "timeout"),
            ("not valid JSON", 502, "invalid_result"),
            (httpx.Response(429), 429, "provider_limit"),
        ):
            self.result = result
            res = await self.api.post(self.endpoint, json={"task": "brief"})
            self.assertEqual(res.status_code, status)
            self.assertEqual(res.headers.get("X-Reader-Error"), code)
            self.assertNotIn("fake-go-key", res.text + str(res.headers))
        self.assertEqual((await self.api.get("ai")).json(), {"enabled": True})

    async def test_errors_can_retry_without_provider_details_or_invalid_cached_results(self):
        self.enable()
        body = {"task": "title"}
        for result, status in (
            (httpx.ReadTimeout("fake-go-key"), 504),
            (httpx.Response(500, text="fake-go-key"), 502),
            (httpx.Response(200, json={"choices": []}), 502),
            (httpx.Response(200, json={"choices": [{
                "finish_reason": "stop",
                "message": {"role": "assistant", "content": "result", "tool_calls": [{"id": "1"}]},
            }]}), 502),
            ("x" * (1024 * 1024), 502),
            ("fake-go-key", 502), ("\ud800", 502),
        ):
            self.result = result
            response = await self.api.post(self.endpoint, json=body)
            self.assertEqual(response.status_code, status)
            self.assertNotIn("fake-go-key", response.text)
            self.assertEqual((await self.api.get(self.item)).json()["content"], self.entry["content"])
        self.result = "重试成功"
        self.assertEqual((await self.api.post(self.endpoint, json=body)).json()["result"], self.result)

    async def test_translation_has_one_deadline_across_all_segments(self):
        os.environ["AI_READER_GO_TIMEOUT_SECONDS"] = "1"
        self.enable()
        self.entry["content"] = "x" * 10000
        self.delay = 0.65
        response = await self.api.post(self.endpoint, json={"task": "translate"})
        self.assertEqual(response.status_code, 504)
        self.assertLess(len(self.calls), 3)
        self.delay = 0
        retry = await self.api.post(self.endpoint, json={"task": "translate"})
        self.assertFalse(retry.json()["cached"])
        self.assertTrue(all(0 < call["max_tokens"] <= 8192 for call in self.calls))

    async def test_concurrent_failed_requests_cannot_overdraw_remaining_daily_quota(self):
        os.environ["AI_READER_GO_DAILY_LIMIT"] = "1"
        self.enable()
        self.result = httpx.Response(503)
        results = await asyncio.gather(*(
            self.api.post(self.endpoint, json={"task": task}) for task in ("title", "translate")
        ))
        self.assertCountEqual([r.status_code for r in results], [502, 429])
        self.assertEqual(len(self.calls), 1)
        self.assertEqual((await self.api.post(self.endpoint, json={"task": "title"})).status_code, 429)

    async def test_bilingual_translation_keeps_full_article_and_never_exposes_tools(self):
        self.enable()
        self.entry["content"] += "<p>" + "long " * 1000 + "</p><p>Final paragraph.</p>"
        self.result = "示例译文"
        translation = (await self.api.post(self.endpoint, json={"task": "translate"})).raise_for_status().json()
        self.assertIn("示例译文", translation["result"])
        self.assertIn("Final paragraph.", str(self.calls))
        self.assertIn("read_files", str(self.calls))
        for call in self.calls:
            self.assertNotIn("tools", call)
            self.assertNotIn("read_files", call["messages"][0]["content"])
        self.assertEqual((await self.api.get(self.item)).json()["content"], self.entry["content"])

    async def test_readonly_cannot_read_a_cached_answer_or_infer_it_from_detail(self):
        os.environ["AI_READER_READONLY_TOKEN"] = "test-query"
        self.enable()
        headers = {"Authorization": "Bearer test-query"}
        before = (await self.api.get(self.item, headers=headers)).raise_for_status().json()
        body = {"task": "ask", "question": "private question?"}
        for cached in (False, True):
            answer = (await self.api.post(self.endpoint, json=body)).raise_for_status().json()
            self.assertEqual(answer["cached"], cached)
        response = await self.api.post(self.endpoint, headers=headers, json=body)
        self.assertEqual(response.status_code, 403)
        self.assertNotIn(self.result, response.text)
        self.assertEqual((await self.api.get(self.item, headers=headers)).json(), before)

    async def test_question_is_part_of_cache_and_never_accepted_as_an_article(self):
        self.enable()
        for body in ({"task": "ask"}, {"task": "ask", "question": "   "},
                     {"task": "translate", "content": "private"}, {"task": "ask", "tools": ["delete"]}):
            self.assertEqual((await self.api.post(self.endpoint, json=body)).status_code, 422)
        self.assertFalse(self.calls)
        self.result = "文中未提及"
        for question, cached in [("when?", False), ("when?", True), ("why?", False)]:
            result = await self.api.post(self.endpoint, json={"task": "ask", "question": question})
            self.assertEqual(result.json()["cached"], cached)
            self.assertNotIn("question", result.json())
            self.assertIn(question, str(self.calls[-1]))
            self.assertIn("read_files", str(self.calls[-1]))
        self.assertEqual(len(self.calls), 2)

    async def test_discovery_summary_is_not_a_full_article(self):
        self.enable()
        self.entry["feed"]["feed_url"] = "https://news.ycombinator.com/rss"
        item = (await self.api.get(self.item)).raise_for_status().json()
        self.assertEqual(item["content_status"], "pending")
        self.assertTrue(item["summary"])
        for body in ({"task": "translate"}, {"task": "summary"}, {"task": "ask", "question": "Why?"}):
            self.assertEqual((await self.api.post(self.endpoint, json=body)).status_code, 409)
        self.assertFalse(self.calls)
        response = await self.api.post(self.endpoint, json={"task": "title"})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("read_files", str(self.calls))
        self.assertEqual(len(self.calls), 1)

    async def test_private_and_unavailable_content_not_sent(self):
        self.enable()
        self.entry["feed"]["feed_url"] = "http://localhost/private"
        self.assertEqual((await self.api.post(self.endpoint, json={"task": "title"})).status_code, 403)
        self.entry["feed"]["feed_url"] = "https://example.org/rss"
        self.entry["url"] = "https://example.org/item?token=ignore"
        self.assertEqual((await self.api.post(self.endpoint, json={"task": "title"})).status_code, 403)
        self.entry.update(content="", url="https://example.org/3")
        self.assertEqual((await self.api.post(self.endpoint, json={"task": "translate"})).status_code, 409)
        self.assertFalse(self.calls)
