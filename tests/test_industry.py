import asyncio
import os
import tempfile
import unittest
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import httpx

from server.app import create_app


class IndustryTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, {
            "AI_READER_TOKEN": "reader", "AI_READER_DB": str(Path(directory) / "db.sqlite"),
            "MINIFLUX_URL": "http://127.0.0.1:1", "MINIFLUX_USERNAME": "test",
            "MINIFLUX_PASSWORD": "test-only", "AI_READER_INDUSTRY": "comtrade,gdelt",
        }, clear=True))
        self.fetch = self.enterContext(patch("httpx.stream"))
        self.api = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=create_app()), base_url="http://test/api/v1/",
            headers={"Authorization": "Bearer reader"},
        )
        self.addAsyncCleanup(self.api.aclose)

    async def refresh(self, source, response):
        self.fetch.return_value = nullcontext(response)
        task = (await self.api.post(f"observations/{source}/refresh")).raise_for_status().json()
        for _ in range(60):
            runs = (await self.api.get("runs")).raise_for_status().json()["runs"]
            if any(r["task_id"] == task["task_id"] and r["finished_at"] for r in runs):
                return
            await asyncio.sleep(0.025)
        self.fail("采集任务未结束")

    async def query(self, endpoint="observations", **params):
        return (await self.api.get(endpoint, params=params)).raise_for_status().json()

    async def test_trade_indicator_has_sector_scope_and_traceable_month(self):
        month = datetime.now(UTC).date().replace(day=1)
        for _ in range(3):
            month = (month - timedelta(days=1)).replace(day=1)
        row = {"typeCode": "C", "freqCode": "M", "period": month.strftime("%Y%m"),
               "reporterCode": 842, "flowCode": "M", "partnerCode": 0, "partner2Code": 0,
               "cmdCode": "8542", "classificationCode": "H6", "classificationSearchCode": "HS",
               "customsCode": "C00", "motCode": 0, "primaryValue": 0, "fobvalue": 5}
        await self.refresh("comtrade", httpx.Response(200, json={"count": 1, "data": [row]}))
        page = await self.query(company="2330", metric="trade_value", period=month.isoformat()[:7])
        item, = page["items"]
        self.assertEqual(item["value"], "0")
        self.assertIsNone(item["published_at"])
        self.assertEqual(item["period_start"], month.isoformat())
        self.assertEqual(item["currency"], "USD")
        self.assertEqual(item["source"], "comtrade")
        self.assertIn("美国", item["basis"])
        self.assertIn("8542", item["basis"])
        self.assertEqual(item["details"]["scope"], "industry")
        self.assertEqual(item["details"]["partnerCode"], 0)
        self.assertEqual(item["url"], self.fetch.call_args.args[1])
        self.assertEqual(parse_qs(urlsplit(item["url"]).query)["period"], [row["period"]])
        self.assertFalse((await self.query(company="NVDA"))["items"])
        self.assertFalse((await self.query(metric="revenue"))["items"])
        status = next(s for s in page["sources"] if s["source"] == "comtrade")
        due = datetime.fromisoformat(status["next_at"])
        self.assertEqual(due.date(), (datetime.now(UTC).date().replace(day=28) + timedelta(days=4)).replace(day=1))

    async def test_news_aliases_seen_month_and_links_are_separate_from_metrics(self):
        articles = [
            {"title": title, "url": url, "seendate": "20251231T230000Z", "language": "English"}
            for title, url in [
                ("TSMC chips", "https://example.org/a?id=1"),
                ("TSMC chips", "https://example.org/a?id=1&utm_source=other#hash"),
                ("台積電新工廠", "https://example.org/a?id=2"),
                ("Team TSM wins", "https://example.org/gaming"),
                ("TSMCX update", "https://example.org/other"),
                ("TSMC stock", "http://127.0.0.1/"),
                ("TSMC devices", "javascript:alert(1)"),
            ]
        ]
        for _ in range(2):
            await self.refresh("gdelt", httpx.Response(200, json={"articles": articles}))
        page = await self.query("company-news", company="台积电", period="2025-12", limit=1)
        self.assertEqual(page["sources"][0]["status"], "success")
        self.assertTrue(page["next_cursor"])
        second = await self.query("company-news", company="tsmc", period="2025-12", cursor=page["next_cursor"])
        self.assertIsNone(second["next_cursor"])
        news = page["items"] + second["items"]
        self.assertEqual({r["url"] for r in news}, {"https://example.org/a?id=1", "https://example.org/a?id=2"})
        self.assertEqual(news[0]["source"], "gdelt")
        self.assertEqual(news[0]["seen_at"], "2025-12-31T23:00:00+00:00")
        self.assertIsNone(news[0]["published_at"])
        self.assertFalse((await self.query("company-news", company="NVDA"))["items"])
        self.assertFalse((await self.query("company-news", period="2026-01"))["items"])
        self.assertEqual((await self.api.get("company-news", params={"cursor": page["next_cursor"]})).status_code, 422)
        self.assertFalse((await self.query())["items"])
        del self.api.headers["Authorization"]
        self.assertEqual((await self.api.get("company-news")).status_code, 401)

    async def test_denied_and_throttled_providers_preserve_prior_results_and_reason(self):
        article = {"title": "TSMC", "url": "https://example.org/1", "seendate": "20250101T001500Z"}
        await self.refresh("gdelt", httpx.Response(200, json={"articles": [article]}))
        await self.refresh("gdelt", httpx.Response(429, headers={"Retry-After": "3600"}, text="private"))
        await self.refresh("comtrade", httpx.Response(403, text="private"))
        page = await self.query("company-news")
        self.assertEqual(len(page["items"]), 1)
        source, = page["sources"]
        self.assertEqual(source["status"], "rate_limited")
        self.assertIn("429", source["error"])
        self.assertNotIn("private", str(page))
        self.assertTrue(source["last_success_at"])
        self.assertEqual((await self.api.post("observations/gdelt/refresh")).status_code, 429)
        metrics = await self.query()
        self.assertFalse(metrics["items"])
        trade = next(s for s in metrics["sources"] if s["source"] == "comtrade")
        self.assertEqual(trade["status"], "restricted")
        self.assertIn("403", trade["error"])
        self.assertNotIn("private", str(metrics))

    async def test_trade_keeps_aggregate_flag_and_rejects_mismatched_period(self):
        def preview(method, url, **kwargs):
            params = parse_qs(urlsplit(url).query)
            row = {key: int(value[0]) if key in {"reporterCode", "partnerCode", "partner2Code", "motCode"}
                   else value[0] for key, value in params.items()}
            row.update(typeCode="C", freqCode="M", classificationSearchCode="HS", classificationCode="H6",
                       isAggregate=True, isReported=False, primaryValue=15)
            row.update(changes)
            return nullcontext(httpx.Response(200, json={"count": 1, "data": [row]}))

        self.fetch.side_effect = preview
        for changes in ({}, {"primaryValue": None}, {"period": "199901"}, {"partnerCode": 5}):
            await self.refresh("comtrade", None)
        page = await self.query()
        new, old = page["items"]
        self.assertEqual([new["revision"], old["revision"]], [2, 1])
        self.assertEqual(old["value"], "15")
        self.assertIsNone(new["value"])
        self.assertIs(old["details"]["isAggregate"], True)
        self.assertIs(old["details"]["isReported"], False)
        status = next(s for s in page["sources"] if s["source"] == "comtrade")
        self.assertEqual(status["status"], "failed")
