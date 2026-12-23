"""共享的 Windows 原生运行环境。调用方负责确定数据根目录与停止信号。"""

from contextlib import contextmanager
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import secrets
import signal
import socket
import subprocess
import sys
import threading
import time

import httpx
import pywintypes
import win32api
import win32console
import win32crypt
import win32file
import win32job
import win32pipe
import winerror

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PORTS = (15432, 18080, 18000)
HOST = "127.0.0.1"
ENV = {name: os.environ[name] for name in ("SystemRoot", "PATH", "TEMP", "TMP", "ComSpec")
       if name in os.environ}
SILENT = dict(stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
LOG = logging.getLogger("reader")
DB_USER = "miniflux"
DB_NAME = "miniflux"
DB_ADMIN = "reader_admin"


def configure_logging(home):
    logs = home / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(logs / "reader.log", maxBytes=1024 * 1024, backupCount=5, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    LOG.addHandler(handler)
    LOG.setLevel(logging.INFO)


def contain_children():
    # 仅用于独立启动器。句柄归本进程持有至退出，崩溃时连同 PostgreSQL 子进程一起回收。
    job = win32job.CreateJobObject(None, "reader-" + secrets.token_hex(16))
    info = win32job.QueryInformationJobObject(job, win32job.JobObjectExtendedLimitInformation)
    info["BasicLimitInformation"]["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    win32job.SetInformationJobObject(job, win32job.JobObjectExtendedLimitInformation, info)
    win32job.AssignProcessToJobObject(job, win32api.GetCurrentProcess())
    job.Detach()
    try:
        win32console.GetConsoleProcessList()
    except pywintypes.error:
        # SCM 在非交互会话启动，需要进程组控制台才能定向发送 CTRL_BREAK。
        win32console.AllocConsole()


def seal(path, values, *, machine=False):
    # 后台服务由管理员预置阅读授权，机器范围密文还须用目录 ACL 限制访问。
    flags = 1 | (4 if machine else 0)  # UI_FORBIDDEN, LOCAL_MACHINE
    data = win32crypt.CryptProtectData(json.dumps(values).encode(), None, None, None, None, flags)
    with path.open("xb") as stream:
        stream.write(data)


def unseal(path):
    _, raw = win32crypt.CryptUnprotectData(path.read_bytes(), None, None, None, 1)
    return json.loads(raw)


def credentials(home, *, machine=False):
    config = home / "config"
    config.mkdir(parents=True, exist_ok=True)
    path = config / "engine.dpapi"
    if not path.exists():
        if (home / "data/cluster").exists():
            raise RuntimeError("已有数据缺少对应的本机引擎凭据，停止启动")
        keys = {name: secrets.token_urlsafe(32) for name in ("admin", "database", "engine")}
        seal(path, keys, machine=machine)
    return unseal(path)


def initdb(pg, cluster, password, *, admin=DB_ADMIN, options=None):
    # PostgreSQL 17 在 Windows 将 --pwfile=- 当作文件名。通过本机一次性管道传入密码。
    path = r"\\.\pipe\reader-" + secrets.token_hex(24)
    pipe = win32pipe.CreateNamedPipe(
        path, win32pipe.PIPE_ACCESS_OUTBOUND,
        win32pipe.PIPE_NOWAIT | win32pipe.PIPE_REJECT_REMOTE_CLIENTS, 1, 256, 0, 0, None,
    )
    try:
        with subprocess.Popen([
            pg / "initdb.exe", "-D", cluster, "-U", admin, "-A", "scram-sha-256",
            "--pwfile", path, "-E", "UTF8", "--locale=C",
        ], env=ENV, **(options or SILENT)) as process:
            try:
                deadline = time.monotonic() + 20
                while process.poll() is None and time.monotonic() < deadline:
                    try:
                        win32pipe.ConnectNamedPipe(pipe, None)
                    except pywintypes.error as exc:
                        if exc.winerror == winerror.ERROR_PIPE_LISTENING:
                            time.sleep(0.02)
                            continue
                        if exc.winerror != winerror.ERROR_PIPE_CONNECTED:
                            raise
                    win32file.WriteFile(pipe, (password + "\n").encode())
                    pipe.Close()
                    if process.wait(timeout=120) == 0:
                        return
                    break
                raise RuntimeError("初始化 PostgreSQL 失败")
            finally:
                if process.poll() is None:
                    process.kill()
    finally:
        if pipe:
            pipe.Close()


@contextmanager
def postgres(binaries, home, port, keys, *, initialize=True):
    pg = binaries / "pgsql/bin"
    cluster = home / "data/cluster"
    if initialize and not cluster.exists():
        cluster.parent.mkdir(parents=True, exist_ok=True)
        initdb(pg, cluster, keys["admin"])
    ctl = [pg / "pg_ctl.exe", "-D", cluster, "-w"]
    subprocess.run([*ctl, "start", "-l", "NUL", "-o", f"-h {HOST} -p {port}"],
                   env=ENV, check=True, **SILENT)
    try:
        if not initialize:
            # 维护已有实例时绝不能把丢失的数据库静默补成空库。
            yield
            return
        # 引擎只拥有自己的库。自举命令通过标准输入送达，子进程输出不写入日志。
        sql = f"""
        SELECT 'CREATE ROLE {DB_USER} LOGIN PASSWORD ''{keys["database"]}'''
          WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{DB_USER}') \\gexec
        SELECT 'CREATE DATABASE {DB_NAME} OWNER {DB_USER}'
          WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = '{DB_NAME}') \\gexec
        """
        subprocess.run(
            [pg / "psql.exe", "-X", "-w", "-v", "ON_ERROR_STOP=1", "-h", HOST, "-p", str(port),
             "-U", DB_ADMIN, "-d", "postgres"],
            input=sql.encode(), env=ENV | {"PGPASSWORD": keys["admin"]}, check=True, **SILENT,
        )
        LOG.info("PostgreSQL ready")
        yield
    finally:
        subprocess.run([*ctl, "stop", "-m", "fast"], env=ENV, check=True, **SILENT)
        LOG.info("PostgreSQL stopped")


@contextmanager
def child(name, command, environment, url):
    with subprocess.Popen(command, cwd=ROOT, env=ENV | environment,
                          creationflags=subprocess.CREATE_NEW_PROCESS_GROUP, **SILENT) as process:
        try:
            deadline = time.monotonic() + 90
            with httpx.Client(trust_env=False, timeout=1) as client:
                while process.poll() is None and time.monotonic() < deadline:
                    try:
                        if client.get(url).is_success:
                            break
                    except httpx.RequestError:
                        pass
                    time.sleep(0.2)
                else:
                    raise RuntimeError(f"{name} 未就绪")
            LOG.info("%s ready", name)
            yield process
        finally:
            if process.poll() is None:
                try:
                    process.send_signal(signal.CTRL_BREAK_EVENT)
                    process.wait(timeout=90)
                except (OSError, subprocess.TimeoutExpired):
                    LOG.error("%s forced termination", name)
                    process.kill()
            LOG.info("%s stopped", name)


def check_ports(ports):
    if len(set(ports)) != 3 or not all(0 < port <= 65535 for port in ports):
        raise ValueError("请提供三个不同的有效端口")
    for port in ports:
        with socket.socket() as probe:
            probe.bind((HOST, port))


def import_subscriptions(api, packages, token, stop):
    with httpx.Client(trust_env=False, timeout=600) as client:
        for index, package in enumerate(packages, start=1):
            if stop.is_set():
                break
            started = time.monotonic()
            try:
                report = client.post(
                    api + "/api/v1/import", content=package.read_bytes(),
                    headers={"Authorization": "Bearer " + token, "Content-Type": "application/xml"},
                ).raise_for_status().json()
                result = " ".join(f"{key}={len(report[key])}" for key in
                                  ("added", "skipped", "failed", "fetch_failed"))
            except (OSError, httpx.HTTPError, ValueError, KeyError):
                result = "导入未完成，请核对订阅和刷新记录"
            LOG.info("import #%d %.1fs %s", index, time.monotonic() - started, result)
            print(f"OPML #{index} {result}", flush=True)


@contextmanager
def exclusive(home):
    """服务、前台进程和维护命令共享独占句柄。进程异常退出后由系统释放。"""
    logs = home / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    try:
        handle = win32file.CreateFile(str(logs / "instance.lock"), win32file.GENERIC_WRITE,
                                      0, None, win32file.OPEN_ALWAYS, 0, None)
    except pywintypes.error:
        raise RuntimeError("无法独占实例，请先停写并退出其他维护命令") from None
    try:
        yield
    finally:
        handle.Close()


def run(binaries, home, ports, tokens, stop, *, ready=None):
    with exclusive(home):
        if (home / "config/maintenance").exists():
            raise RuntimeError("迁移未完成，保持停写，请使用旧版本回滚")
        serve(binaries, home, ports, tokens, stop, ready=ready)


def api_environment():
    names = (
        "AI_DISCOVERY_HOT", "AI_DISCOVERY_SEARCH", "AI_DISCOVERY_TOPIC",
        "AI_READER_GO_KEY", "AI_READER_GO_MODEL",
        "AI_READER_GO_DAILY_LIMIT", "AI_READER_GO_TIMEOUT_SECONDS",
        "AI_READER_INDUSTRY", "AI_READER_FILINGS", "AI_READER_SEC_USER_AGENT", "AI_READER_FILINGS_PROXY",
    )
    return {key: os.environ[key] for key in names if key in os.environ}


def serve(binaries, home, ports, tokens, stop, *, ready):
    check_ports(ports)
    contain_children()
    configure_logging(home)
    keys = credentials(home)
    pg_port, engine_port, api_port = ports
    engine = f"http://{HOST}:{engine_port}"
    api = f"http://{HOST}:{api_port}"
    with (
        postgres(binaries, home, pg_port, keys),
        child("Miniflux", [binaries / "miniflux.exe"], {
            "LISTEN_ADDR": f"{HOST}:{engine_port}",
            "DATABASE_URL": f"postgres://{DB_USER}:{keys['database']}@{HOST}:{pg_port}/{DB_NAME}?sslmode=disable",
            "RUN_MIGRATIONS": "1", "CREATE_ADMIN": "1",
            "ADMIN_USERNAME": "reader", "ADMIN_PASSWORD": keys["engine"],
        }, engine + "/healthcheck") as collector,
        child("API", [
            sys.executable, "-B", "-m", "uvicorn", "server.app:create_app", "--factory",
            "--host", HOST, "--port", str(api_port), "--no-access-log",
        ], tokens | api_environment() | {
            "AI_READER_DB": str(home / "data/reader.sqlite"), "MINIFLUX_URL": engine,
            "MINIFLUX_USERNAME": "reader", "MINIFLUX_PASSWORD": keys["engine"],
        }, api + "/health") as reader,
        httpx.Client(trust_env=False, timeout=3) as client,
    ):
        # 启动时也核对 API 到引擎的授权，恢复了不匹配的数据库时不能误报就绪。
        response = client.get(api + "/api/v1/sources", timeout=25,
                              headers={"Authorization": "Bearer " + tokens["AI_READER_TOKEN"]})
        if not response.is_success:
            raise RuntimeError("阅读授权或引擎连接异常")
        # 只保留端口和已知的公开来源开关，恢复演练不自动启用联网任务。
        switches = {
            "AI_DISCOVERY_HOT": {"1"}, "AI_DISCOVERY_SEARCH": {"algolia"},
            "AI_READER_FILINGS": {"twse", "tsmc", "sec"}, "AI_READER_INDUSTRY": {"comtrade", "gdelt"},
        }
        settings = {key: sorted(options.intersection(os.getenv(key, "").split(",")))
                    for key, options in switches.items()}
        (home / "data/runtime.json").write_text(
            json.dumps({"ports": ports, "sources": settings}), encoding="utf-8",
        )
        if ready:
            ready(api)
        failures = 0
        while not stop.wait(1):
            if collector.poll() is not None or reader.poll() is not None:
                raise RuntimeError("后台进程意外退出")
            try:
                for url in (engine + "/healthcheck", api + "/health"):
                    client.get(url).raise_for_status()
                failures = 0
            except httpx.HTTPError:
                failures += 1
                if failures >= 3:
                    raise RuntimeError("连续三次健康检查失败") from None


def access_tokens(*, development=False):
    token = os.environ.get("AI_READER_TOKEN", "")
    readonly = os.environ.get("AI_READER_READONLY_TOKEN", "")
    if development and not token:
        token = secrets.token_urlsafe(32)
    if (not token or token == readonly
            or any(not 33 <= ord(char) <= 126 for char in token + readonly)
            or (not development and (len(token) < 32 or (readonly and len(readonly) < 32)))):
        raise ValueError("请提供不同的可见 ASCII 随机授权，正式服务要求至少 32 位")
    tokens = {"AI_READER_TOKEN": token}
    if readonly:
        tokens["AI_READER_READONLY_TOKEN"] = readonly
    return tokens


def development(args):
    stop = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    if args.stop_file:
        def watch():
            while not stop.wait(0.2):
                if args.stop_file.exists():
                    stop.set()

        threading.Thread(target=watch, daemon=True).start()

    tokens = access_tokens(development=True)
    generated = not os.environ.get("AI_READER_TOKEN")

    packages = []
    if args.import_feeds in ("starter", "all"):
        packages.append(ROOT / "docs/feeds.opml")
    if args.import_feeds in ("official", "all"):
        packages.extend([ROOT / "docs/anthropic.opml", ROOT / "docs/alignment.opml"])
    packages.extend(args.opml)
    if not all(path.is_file() and path.suffix.lower() == ".opml" for path in packages):
        raise ValueError("请提供存在的 .opml 文件")

    def ready(api):
        print(f"ready {api}  Ctrl+C 停止", flush=True)
        if packages:
            threading.Thread(target=import_subscriptions,
                             args=(api, packages, tokens["AI_READER_TOKEN"], stop), daemon=True).start()
        if generated and sys.stdout.isatty():
            print("本次开发阅读令牌", tokens["AI_READER_TOKEN"], flush=True)

    run(args.bin_dir.resolve(), args.home.resolve(), args.ports or DEFAULT_PORTS, tokens, stop, ready=ready)
