"""正式披露适配器。仅由服务环境启用固定入口。"""
import json
import os
import re
from calendar import monthrange
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from functools import partial
from zoneinfo import ZoneInfo

import httpx
from bs4 import BeautifulSoup

from .anthropic import retry_time
from .observations import Observation, TSMC, save_observations


TWSE = "https://openapi.twse.com.tw/v1/opendata/t187ap05_L"
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def fetch(url, headers=None):
    proxy = os.getenv("AI_READER_FILINGS_PROXY") or None
    with httpx.stream("GET", url, timeout=15, headers=headers,
                      follow_redirects=False, proxy=proxy) as response:
        if response.status_code != 200:
            raise httpx.HTTPStatusError("披露入口不可用", request=httpx.Request("GET", url),
                                        response=response)
        page = bytearray()
        for chunk in response.iter_bytes():
            if len(page) + len(chunk) > 16 * 1024 * 1024:
                raise ValueError
            page.extend(chunk)
        return page


def monthly(source, year, month, value, unit, url, **details):
    if value in (None, "", "-", "—"):
        value = None
    elif not re.fullmatch(r"-?(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)", value):
        raise ValueError
    start = date(year, month, 1)
    end = date(year, month, monthrange(year, month)[1])
    return Observation(
        source=source, company=TSMC.name, ticker=TSMC.ticker, cik=TSMC.cik,
        metric="revenue", period=start.isoformat()[:7],
        period_start=start.isoformat(), period_end=end.isoformat(),
        basis="合并月营收", unit=unit, currency="TWD", value=value,
        published_at=None, url=url,
        details={"security": "TWSE:2330", "report_url": report_url(year), **details},
    )


def twse():
    data = json.loads(fetch(TWSE))
    row, = [r for r in data if r["公司代號"] == "2330"]
    period = row["資料年月"]
    generated = row["出表日期"]
    if not re.fullmatch("[0-9]{5}", period) or not re.fullmatch("[0-9]{7}", generated):
        raise ValueError
    generated_on = date(1911 + int(generated[:3]), int(generated[3:5]), int(generated[5:]))
    return [monthly(
        "twse", 1911 + int(period[:3]), int(period[3:]), row["營業收入-當月營收"],
        "千元", TWSE, generated_on=generated_on.isoformat(), field="營業收入-當月營收",
    )]


def report_url(year):
    return f"https://investor.tsmc.com/schinese/monthly-revenue/{year}"


def tsmc():
    year = datetime.now(ZoneInfo("Asia/Taipei")).year
    rows = []
    for y in (year - 1, year):
        url = report_url(y)
        doc = BeautifulSoup(fetch(url).decode(), "html.parser")
        heading = " ".join(doc.stripped_strings)
        if f"{y} Monthly Revenue" not in heading or "Millions of New Taiwan Dollars" not in heading:
            raise ValueError
        table, = [t for t in doc.select("table") if "Net Revenue" in t.get_text(" ", strip=True)
                  and "Consolidated" in t.get_text(" ", strip=True)]
        seen = set()
        for tr in table.select("tr"):
            cells = [c.get_text(strip=True) for c in tr.select("td, th")]
            if not cells or cells[0][:3] not in MONTHS:
                continue
            month = MONTHS.index(cells[0][:3]) + 1
            if month in seen or len(cells) < 3:
                raise ValueError
            seen.add(month)
            rows.append(monthly("tsmc", y, month, cells[1] or None, "百万元", url))
        if not seen:
            raise ValueError
    return rows


def sec():
    agent = os.getenv("AI_READER_SEC_USER_AGENT", "").strip()
    if (not agent.isascii() or not agent.isprintable()
            or not re.fullmatch(r".+ [^ @]+@[^ @]+\.[^ @]+", agent)):
        raise PermissionError
    url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{TSMC.cik}.json"
    data = json.loads(fetch(url, {"User-Agent": agent}), parse_float=Decimal)
    if str(data["cik"]).zfill(10) != TSMC.cik:
        raise ValueError
    rows = []
    tag = "ifrs-full:Revenue"
    for unit, facts in data["facts"]["ifrs-full"]["Revenue"]["units"].items():
        if not re.fullmatch("[A-Z]{3}", unit):
            continue
        for fact in facts:
            if fact["form"] not in ("20-F", "20-F/A") or fact["fp"] != "FY":
                continue
            start = date.fromisoformat(fact["start"])
            end = date.fromisoformat(fact["end"])
            if not 335 <= (end - start).days + 1 <= 395:
                continue
            accession = fact["accn"]
            if not re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}", accession):
                raise ValueError
            value = fact.get("val")
            if value is not None and type(value) not in (int, Decimal):
                raise ValueError
            evidence = (f"https://www.sec.gov/Archives/edgar/data/{int(TSMC.cik)}/"
                        f"{accession.replace('-', '')}/{accession}-index.htm")
            rows.append(Observation(
                source="sec", company=TSMC.name, ticker=TSMC.ticker, cik=TSMC.cik,
                metric="revenue", period=str(end.year), period_start=start.isoformat(),
                period_end=end.isoformat(), basis="IFRS 合并年度营收", unit=unit, currency=unit,
                value=str(value) if value is not None else None,
                published_at=date.fromisoformat(fact["filed"]).isoformat(), url=evidence,
                details={"tag": tag, "form": fact["form"], "accession": accession,
                         "fy": fact.get("fy"), "fp": fact["fp"], "facts_url": url},
            ))
    if not rows:
        raise ValueError
    return sorted(rows, key=lambda r: (r.published_at, r.url, r.period))


def collect(adapter, *, save=save_observations, monthly_check=False, label="披露"):
    now = datetime.now(UTC)
    retry = (now + timedelta(hours=1)).isoformat()
    try:
        rows = adapter()
    except PermissionError:
        return {"status": "restricted", "error": "SEC 需要配置采集者名称与联系邮箱"}
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        error = f"{label}入口 HTTP {code}"
        if code in (401, 403):
            return {"status": "restricted", "error": error}
        if code == 429:
            due = retry_time(exc.response.headers.get("Retry-After", ""))
            return {"status": "rate_limited", "error": error, "next_at": due.isoformat()}
    except httpx.RequestError:
        error = f"{label}入口网络请求失败"
    except (ValueError, TypeError, KeyError):
        error = f"{label}数据为空、格式异常或超过 16 MiB"
    else:
        save(rows)
        due = now + timedelta(days=1)
        if monthly_check:
            due = (now.replace(day=28) + timedelta(days=4)).replace(day=1)
        return {"status": "success", "count": len(rows), "next_at": due.isoformat()}
    return {"status": "failed", "error": error, "next_at": retry}


def filing_adapters():
    enabled = {name.strip() for name in os.getenv("AI_READER_FILINGS", "").split(",")}
    sources = {"twse": twse, "tsmc": tsmc, "sec": sec}
    return {name: partial(collect, callback) for name, callback in sources.items() if name in enabled}
