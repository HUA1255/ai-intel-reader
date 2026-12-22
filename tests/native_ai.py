"""真实 Web 与 Electron 通过本地服务、测试模型和隔离 Miniflux 验证阅读增强。"""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time
from threading import Thread

import httpx

INDEX = "https://www.anthropic.com/research"
TITLES = {"web": "如何评估回答的一致性", "electron": "如何复核模型评估结果"}
BODY = """<article><p>We tested the same prompts in two independent runs.</p>
<p>Reviewers compared answers in pairs, then checked disagreements manually.</p>
<p>We report the sample size and the agreement rate for each task separately.</p></article>"""
BRIEF = {
    "summary": (
        "研究人员用相同的一组提示词分别运行两次模型，观察回答在不同轮次之间是否保持一致。"
        "评审人员逐对比较回答，再手动复核有分歧的样本。报告按任务分别列出样本量和一致率，"
        "方便读者结合各类任务的数据量判断结果。评估关注的是模型对同一问题的回答能否保持稳定，"
        "单看一致率还无法判断回答本身是否正确，仍需结合每项任务的内容和评审记录来解读。"
    ),
    "points": ["两轮测试使用相同的提示词。", "评审人员手动复核分歧。", "各项任务分别报告一致率。"],
    "tags": ["模型评估", "一致性"],
}


class Model(BaseHTTPRequestHandler):
    briefs = []
    throttled = set()

    def log_message(self, *args):
        pass

    def do_POST(self):
        assert self.headers["Authorization"] == "Bearer sample-only-model"
        assert self.path == "/openai/v1/chat/completions"
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert "tools" not in request
        source = json.loads(request["messages"][-1]["content"])
        result = "Title translation"
        if "points" in request["messages"][0]["content"]:
            self.briefs.append(source["title"])
            assert source["title"] in TITLES.values()
            assert "two independent runs" in source["body"]
            result = json.dumps(BRIEF, ensure_ascii=False)
        elif source == {"message": "ping"}:
            assert request["model"] == "glm-5.3-flash"
        else:
            assert source["title"] == "推理代码示例"
        if source.get("title") == "推理代码示例" and "body" in source:
            assert 'print("hello")' in source["body"]
            if "relevance" in request["messages"][0]["content"]:
                result = json.dumps({"summary": "这段代码打印问候语。", "tags": ["Python", "示例"], "relevance": 40})
            elif source.get("question", "").startswith("throttle "):
                question = source["question"]
                if question not in self.throttled:
                    self.throttled.add(question)
                    self.send_response(429)
                    self.send_header("Retry-After", "1")
                    self.end_headers()
                    return
                result = "Retry succeeded"
            elif source.get("question") == "slow response":
                time.sleep(31)
                result = "Slow answer"
            elif "question" in source:
                result = 'Example answer <img src="sample">'
            else:
                result = "Translated Python example"
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"choices": [{
            "message": {"role": "assistant", "content": result}, "finish_reason": "stop",
        }]}).encode())


def create_app(enabled=True):
    from fastapi.responses import JSONResponse, Response
    from server import ai, app

    # The official feed and article origins are identifiers only. No outbound HTTP.
    resolve = socket.getaddrinfo
    send = httpx.HTTPTransport.handle_request
    downloads = []

    def lookup(host, *args, **kwargs):
        return resolve("93.184.216.34" if host == "www.anthropic.com" else host, *args, **kwargs)

    def respond(transport, request):
        if str(request.url) in {f"{INDEX}/{target}" for target in TITLES}:
            downloads.append(str(request.url))
            return httpx.Response(200, stream=httpx.ByteStream(BODY.encode()))
        if str(request.url) == INDEX:
            cards = "".join(
                f'<article><h3><a href="{INDEX}/{target}">{title}</a></h3><p>Alignment</p></article>'
                for target, title in TITLES.items()
            )
            return httpx.Response(200, stream=httpx.ByteStream(f"<main>{cards}</main>".encode()))
        if request.url.host != "127.0.0.1":
            return httpx.Response(404)
        return send(transport, request)

    socket.getaddrinfo = lookup
    httpx.HTTPTransport.handle_request = respond
    model = ThreadingHTTPServer(("127.0.0.1", 0), Model)
    Thread(target=model.serve_forever, daemon=True).start()
    ai.GO_ENDPOINT = f"http://127.0.0.1:{model.server_port}/openai/v1/chat/completions"
    os.environ.update(
        AI_READER_GO_KEY="sample-only-model" if enabled else "", AI_READER_GO_MODEL="mock",
        AI_READER_GO_DAILY_LIMIT="20", AI_READER_GO_TIMEOUT_SECONDS="60",
    )
    reader = app.create_app()
    requests = []

    @reader.middleware("http")
    async def fixtures(request, call_next):
        path = request.url.path
        if path == "/research.xml":
            cards = "".join(
                f"<item><title>{title}</title><link>{INDEX}/{target}</link>"
                f"<description>Alignment</description></item>"
                for target, title in TITLES.items()
            )
            return Response(
                f'<rss version="2.0"><channel><title>研究样本</title><link>{request.base_url}</link>'
                f'<description>研究样本</description>{cards}</channel></rss>', media_type="application/rss+xml",
            )
        if path == "/api/v1/test/ai":
            return JSONResponse({"requests": requests, "briefs": Model.briefs, "downloads": downloads})
        if request.method == "POST" and path.startswith("/api/v1/items/") and path.endswith("/ai"):
            data = await request.json()
            requests.append({"path": path, "task": data.get("task"), "language": data.get("language")})
        return await call_next(request)

    return reader


def disabled_app():
    return create_app(False)


if __name__ == "__main__":
    from native_engine import PASSWORD, ROOT, USER, client_ports, fixture_feed, stack

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bin-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--ports", type=int, nargs=3, metavar=("PG", "ENGINE", "API"))
    parser.add_argument("--web-only", action="store_true", help="只运行 Chrome")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--disabled", action="store_true", help="验证关闭模型时两端只展示原文")
    modes.add_argument("--slow", action="store_true", help="模拟超过 30 秒的桌面端问答请求")
    args = parser.parse_args()
    ports = args.ports or client_ports(15432, 18080, 18000)
    with (
        tempfile.TemporaryDirectory() as folder,
        fixture_feed() as url,
        stack(args.bin_dir.resolve(), Path(folder), ports=ports, allow_private=True,
              factory="tests.native_ai:disabled_app" if args.disabled else "tests.native_ai:create_app") as api,
        httpx.Client(base_url=f"http://127.0.0.1:{ports[1]}/v1/", auth=(USER, PASSWORD), trust_env=False) as engine,
    ):
        research = f"http://127.0.0.1:{ports[2]}/research.xml"
        for fixture, origin in [(url, "https://example.org/sample.atom"), (research, INDEX)]:
            feed = engine.post("feeds", json={"feed_url": fixture}).raise_for_status().json()
            engine.put(f"feeds/{feed['feed_id']}", json={"disabled": True, "feed_url": origin}).raise_for_status()
        assert api.get("ai").json() == {"enabled": not args.disabled}

        def featured():
            items = api.get("items?view=featured").raise_for_status().json()["items"]
            assert len(items) == 4
            return [item["id"] for item in items]

        baseline = featured()
        command = ["node", "tests/client/reader.mjs", "--ai"]
        if args.web_only:
            command.append("--web-only")
        if args.disabled:
            command.append("--disabled")
        if args.slow:
            command.append("--slow")
        subprocess.run(command, cwd=ROOT, check=True, env=os.environ | {"AI_READER_E2E_PORT": str(ports[2])})
        assert featured() == baseline
