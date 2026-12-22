import asyncio
import os
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

import httpx

from server.app import create_app


class FilingsTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, {
            "AI_READER_TOKEN": "reader", "AI_READER_DB": str(Path(directory) / "db.sqlite"),
            "MINIFLUX_URL": "http://127.0.0.1:1", "MINIFLUX_USERNAME": "test",
            "MINIFLUX_PASSWORD": "test-only",
        }, clear=True))
        self.enterContext(patch("httpx.request", return_value=httpx.Response(200, json=[])))
        self.fetch = self.enterContext(patch("httpx.stream"))
        self.api = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=create_app()), base_url="http://test/api/v1/",
            headers={"Authorization": "Bearer reader"},
        )
        self.addAsyncCleanup(self.api.aclose)

    async def collect(self, enabled):
        with patch.dict(os.environ, AI_READER_FILINGS=enabled):
            app = create_app()
            async with app.router.lifespan_context(app):
                for _ in range(60):
                    runs = (await self.api.get("runs")).raise_for_status().json()["runs"]
                    if len(runs) >= len(enabled.split(",")) and all(r["finished_at"] for r in runs):
                        break
                    await asyncio.sleep(0.025)

    async def observations(self, **params):
        return (await self.api.get("observations", params=params)).raise_for_status().json()

    async def test_twse_report_month_not_generation_date(self):
        self.fetch.return_value = nullcontext(httpx.Response(200, json=[
            {"公司代號": "9999", "公司名稱": "台積電"},
            {"公司代號": "2330", "公司名稱": "台積電", "出表日期": "1150112",
             "資料年月": "11412", "營業收入-當月營收": "0", "累計營業收入-當月累計營收": "77"},
        ]))
        await self.collect("twse")
        result = await self.observations(company="2330", metric="revenue", period="2025-12")
        row, = result["items"]
        self.assertEqual(row["source"], "twse")
        self.assertEqual((row["ticker"], row["cik"]), ("TSM", "0001046179"))
        self.assertEqual((row["unit"], row["currency"], row["value"]), ("千元", "TWD", "0"))
        self.assertEqual(row["details"]["generated_on"], "2026-01-12")
        self.assertEqual(row["details"]["report_url"], "https://investor.tsmc.com/schinese/monthly-revenue/2025")
        self.assertEqual(row["period_end"], "2025-12-31")
        self.assertIsNone(row["published_at"])
        self.assertEqual(row["url"], "https://openapi.twse.com.tw/v1/opendata/t187ap05_L")
        self.assertEqual((await self.observations(company="TSMC"))["items"], [row])
        self.assertFalse((await self.observations(company="NVDA"))["items"])
        self.assertFalse((await self.observations(period="2026-01"))["items"])
        del self.api.headers["Authorization"]
        self.assertEqual((await self.api.get("observations")).status_code, 401)

    async def test_sec_original_and_amendment_are_distinct_even_after_refresh(self):
        fact = {"start": "2025-01-01", "end": "2025-12-31", "form": "20-F", "fp": "FY",
                "filed": "2026-04-13", "fy": 2025, "accn": "0001234567-26-000001", "val": 7000000000001}
        amended = dict(fact, val=7000000000002, form="20-F/A", filed="2026-04-15",
                       accn="0001234567-26-000002")
        units = {"TWD": [amended, fact, dict(fact, start="2025-10-01")], "USD": [dict(fact, val=0)]}
        self.fetch.return_value = nullcontext(httpx.Response(200, json={
            "cik": 1046179, "facts": {"ifrs-full": {"Revenue": {"units": units}}}
        }))
        os.environ.update(AI_READER_SEC_USER_AGENT="Sample dev@example.invalid", AI_READER_FILINGS="sec")
        await self.collect("sec")
        result = await self.observations(company="0001046179", period="2025", source="sec")
        self.assertEqual(len(result["items"]), 3)
        twd = [r for r in result["items"] if r["currency"] == "TWD"]
        self.assertEqual([(r["value"], r["revision"]) for r in twd],
                         [("7000000000002", 2), ("7000000000001", 1)])
        self.assertEqual(twd[0]["details"]["form"], "20-F/A")
        self.assertEqual(twd[0]["details"]["tag"], "ifrs-full:Revenue")
        self.assertEqual(twd[0]["published_at"], "2026-04-15")
        self.assertEqual(twd[0]["url"], "https://www.sec.gov/Archives/edgar/data/1046179/"
                         "000123456726000002/0001234567-26-000002-index.htm")
        self.assertNotIn("dev@example", str(result))
        self.assertEqual(self.fetch.call_args.kwargs["headers"]["User-Agent"], "Sample dev@example.invalid")
        await self.collect("sec")
        self.assertEqual(self.fetch.call_count, 1)
        await self.refresh("sec")
        self.assertEqual((await self.observations())["items"], result["items"])

    async def refresh(self, source):
        app = create_app()
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url="http://test/api/v1/", headers=self.api.headers) as api:
            async with app.router.lifespan_context(app):
                task = (await api.post(f"observations/{source}/refresh")).raise_for_status().json()
                for _ in range(60):
                    runs = (await api.get("runs")).raise_for_status().json()["runs"]
                    if any(r["task_id"] == task["task_id"] and r["finished_at"] for r in runs):
                        return (await api.get("observations")).raise_for_status().json()
                    await asyncio.sleep(0.025)
                self.fail("采集任务未结束")

    async def test_monthly_tables_follow_taipei_year_and_paginate_by_filter(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        year = datetime.now(ZoneInfo("Asia/Taipei")).year

        def annual_page(method, url, **kwargs):
            y = int(url.split("/")[-1])
            name, value = ("Dec.", "1,234") if y == year - 1 else ("Jan.", "")
            return nullcontext(httpx.Response(200, text=f"""
                <h3>{y} Monthly Revenue</h3>(In Millions of New Taiwan Dollars)
                <table><tr><th>Month</th><th>Consolidated</th></tr>
                <tr><th>Net Revenue</th><th>YoY Change</th></tr>
                <tr><td>{name}</td><td>{value}</td><td>33%</td></tr>
                <tr><td>Total</td><td>9,999</td><td>40%</td></tr></table>"""))

        self.fetch.side_effect = annual_page
        await self.collect("tsmc")
        self.assertEqual({c.args[1] for c in self.fetch.call_args_list}, {
            f"https://investor.tsmc.com/schinese/monthly-revenue/{y}" for y in (year - 1, year)
        })
        page = await self.observations(company="台積電", unit="百万元", limit=1)
        latest, = page["items"]
        self.assertIsNone(latest["value"])
        self.assertIsNone(latest["published_at"])
        previous = await self.observations(company="台積電", unit="百万元", cursor=page["next_cursor"])
        december, = previous["items"]
        self.assertEqual(december["period"], f"{year - 1}-12")
        self.assertEqual(december["value"], "1,234")
        self.assertIsNone(previous["next_cursor"])
        self.assertFalse((await self.observations(unit="千元"))["items"])
        self.assertFalse((await self.observations(basis="年度合并"))["items"])
        self.assertEqual((await self.api.get("observations", params={"cursor": page["next_cursor"]})).status_code, 422)
        self.assertEqual((await self.api.get("observations?period=2025-13")).status_code, 422)

    async def test_denial_throttle_and_unconfigured_sec_never_fabricate_results(self):
        self.fetch.side_effect = lambda method, url, **kwargs: nullcontext(
            httpx.Response(403, text="private upstream body") if "tsmc" in url else
            httpx.Response(429, headers={"Retry-After": "7200"})
        )
        await self.collect("twse,tsmc,sec")
        page = await self.observations()
        self.assertFalse(page["items"])
        sources = {s["source"]: s for s in page["sources"]}
        self.assertEqual(sources["sec"]["status"], "disabled")
        os.environ.update(AI_READER_FILINGS="twse,tsmc,sec")
        app = create_app()
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url="http://test/api/v1/", headers=self.api.headers) as api:
            async with app.router.lifespan_context(app):
                result = (await api.get("observations")).raise_for_status().json()
                sources = {s["source"]: s for s in result["sources"]}
                self.assertIn("邮箱", sources["sec"]["error"])
                self.assertIn("403", sources["tsmc"]["error"])
                self.assertEqual(sources["tsmc"]["status"], "restricted")
                self.assertTrue(sources["twse"]["next_at"])
                self.assertEqual(sources["twse"]["status"], "rate_limited")
                self.assertNotIn("private", str(sources))
                self.assertEqual((await api.post("observations/twse/refresh")).status_code, 429)
        self.assertEqual(self.fetch.call_count, 2)

    async def test_empty_body_or_changed_table_does_not_replace_good_data(self):
        os.environ["AI_READER_FILINGS"] = "twse"
        sample = {"公司代號": "2330", "公司名稱": "台積電", "出表日期": "1150112",
                  "資料年月": "11412", "營業收入-當月營收": "12"}
        self.fetch.return_value = nullcontext(httpx.Response(200, json=[sample]))
        await self.collect("twse")
        for failure in ([], [dict(sample, **{"營業收入-當月營收": "?"})]):
            self.fetch.return_value = nullcontext(httpx.Response(200, json=failure))
            result = await self.refresh("twse")
            self.assertEqual([i["value"] for i in result["items"]], ["12"])
            status = next(s for s in result["sources"] if s["source"] == "twse")
            self.assertEqual(status["status"], "failed")
            self.assertTrue(status["last_success_at"])
            self.assertTrue(status["error"])

    async def test_unexpected_issuer_or_non_numeric_sec_value_fails_closed(self):
        os.environ.update(AI_READER_FILINGS="sec", AI_READER_SEC_USER_AGENT="Sample dev@example.invalid")
        fact = {"start": "2025-01-01", "end": "2025-12-31", "form": "20-F", "fp": "FY",
                "filed": "2026-04-13", "fy": 2025, "accn": "0001234567-26-000001", "val": 5}
        data = {"cik": 1, "facts": {"ifrs-full": {"Revenue": {"units": {"TWD": [fact]}}}}}
        self.fetch.return_value = nullcontext(httpx.Response(200, json=data))
        await self.collect("sec")
        self.assertFalse((await self.observations())["items"])
        data["cik"] = 1046179
        fact["val"] = "unparseable"
        self.fetch.return_value = nullcontext(httpx.Response(200, json=data))
        self.assertFalse((await self.refresh("sec"))["items"])
        del self.api.headers["Authorization"]
        self.assertEqual((await self.api.post("observations/sec/refresh")).status_code, 401)

    async def test_explicit_proxy_only_for_public_requests_never_in_report(self):
        os.environ["AI_READER_FILINGS_PROXY"] = "http://unit.invalid:8080"
        self.fetch.side_effect = httpx.ConnectTimeout("http://unit.invalid:8080")
        await self.collect("twse")
        self.assertEqual(self.fetch.call_args.kwargs["proxy"], "http://unit.invalid:8080")
        self.assertNotIn("unit.invalid", (await self.api.get("runs")).text)
