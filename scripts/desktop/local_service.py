"""A single-user Reader. Private configuration arrives only over the parent pipe."""
import base64
import ctypes
import json
import os
import socket
import subprocess
import sys
import threading
import time
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
import pg8000.dbapi
import uvicorn
from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException

from server.app import create_app
from server.ai_settings import Settings

HOST = "127.0.0.1"
ROOT = Path(sys.executable).resolve().parents[1]
PG = ROOT / "pgsql/bin"
SUFFIX = ".exe" if os.name == "nt" else ""
SILENT = dict(stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


class LocalSettings:
    path = Path("model.bin")

    def __init__(self, key):
        self.cipher = Fernet(base64.urlsafe_b64encode(bytes.fromhex(key)))

    def load(self, default):
        try:
            return Settings.model_validate_json(self.cipher.decrypt(self.path.read_bytes()))
        except FileNotFoundError:
            return default
        except (InvalidToken, ValueError, OSError):
            return default.model_copy(update={"enabled": False, "key": ""})

    def save(self, settings):
        try:
            with TemporaryDirectory(dir=".") as folder:
                temporary = Path(folder) / "model.bin"
                temporary.write_bytes(self.cipher.encrypt(settings.model_dump_json().encode()))
                temporary.replace(self.path)
        except OSError:
            raise HTTPException(503, "无法保存本机设置") from None


def free_port():
    with socket.socket() as sock:
        sock.bind((HOST, 0))
        return sock.getsockname()[1]


@contextmanager
def database(keys, env):
    cluster = Path.cwd().resolve() / "cluster"
    if not cluster.exists():
        with TemporaryDirectory(dir=cluster.parent) as folder:
            password = Path(folder) / "initial"
            password.write_text(keys["admin"], encoding="ascii")
            data = Path(folder) / "new"
            result = subprocess.run([PG / ("initdb" + SUFFIX), "-D", data, "-U", "postgres", "-E", "UTF8",
                            "--locale=C", "--auth=scram-sha-256", "--pwfile", password],
                           env=env, **(SILENT | {"stderr": subprocess.PIPE}))
            if result.returncode:
                # Only synthetic profiles can opt in to a diagnostic, never print the password.
                if os.getenv("READER_TEST_INIT") == "1":
                    detail = result.stderr.decode(errors="replace").replace(keys["admin"], "[redacted]")
                    print(detail.replace(str(cluster.parent), "<test>")[-1600:], file=sys.stderr)
                raise RuntimeError("initdb failed")
            data.rename(cluster)
    port = free_port()
    ctl = [PG / ("pg_ctl" + SUFFIX), "-D", cluster, "-w"]
    subprocess.run([*ctl, "start", "-l", os.devnull, "-o",
                    f"-h {HOST} -p {port} -c unix_socket_directories="], check=True, env=env, **SILENT)
    try:
        with closing(pg8000.dbapi.connect(host=HOST, port=port, user="postgres", database="postgres",
                                         password=keys["admin"], timeout=10)) as connection:
            connection.autocommit = True
            cur = connection.cursor()
            cur.execute("SELECT 1 FROM pg_roles WHERE rolname='reader'")
            if not cur.fetchone():
                cur.execute("CREATE ROLE reader LOGIN PASSWORD '" + keys["database"] + "'")
            cur.execute("SELECT 1 FROM pg_database WHERE datname='reader'")
            if not cur.fetchone():
                cur.execute("CREATE DATABASE reader OWNER reader")
        yield port
    finally:
        subprocess.run([*ctl, "stop", "-m", "fast"], env=env, check=True, **SILENT)


@contextmanager
def collector(keys, port, env):
    url = f"http://{HOST}:{free_port()}"
    with subprocess.Popen([ROOT / ("miniflux" + SUFFIX)], env=env | {
        "LISTEN_ADDR": url.removeprefix("http://"),
        "DATABASE_URL": f"postgres://reader:{keys['database']}@{HOST}:{port}/reader?sslmode=disable",
        "RUN_MIGRATIONS": "1", "CREATE_ADMIN": "1",
        "ADMIN_USERNAME": "reader", "ADMIN_PASSWORD": keys["engine"],
    }, **SILENT) as process:
        try:
            with httpx.Client(trust_env=False, timeout=2) as client:
                deadline = time.monotonic() + 60
                while process.poll() is None and time.monotonic() < deadline:
                    try:
                        if client.get(url + "/healthcheck").is_success:
                            break
                    except httpx.HTTPError:
                        pass
                    time.sleep(.2)
                else:
                    raise RuntimeError("collector")
            os.environ.update(MINIFLUX_URL=url, MINIFLUX_USERNAME="reader", MINIFLUX_PASSWORD=keys["engine"])
            yield
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(10)
                except subprocess.TimeoutExpired:
                    process.kill()


def main():
    keys = json.loads(sys.stdin.buffer.readline())
    if not all(len(keys[name]) == 64 and bytes.fromhex(keys[name]).hex() == keys[name] for name in
               ("admin", "database", "engine", "settings", "token")):
        raise ValueError("profile")
    env = {k: os.environ[k] for k in ("SystemRoot", "ComSpec", "PATH", "TEMP", "TMP", "HOME", "TMPDIR",
                                              "LOCALAPPDATA", "APPDATA", "USERPROFILE") if k in os.environ}
    if os.name == "nt":
        ctypes.windll.kernel32.SetDllDirectoryW(None)
    os.environ.update(AI_READER_TOKEN=keys["token"], AI_READER_DB=str(Path("reader.sqlite").absolute()))
    with database(keys, env) as port, collector(keys, port, env), socket.socket() as sock:
        sock.bind((HOST, 0))
        api = create_app(settings_store=LocalSettings(keys["settings"]))
        server = uvicorn.Server(uvicorn.Config(
            api, host=HOST, access_log=False, log_config=None, lifespan="on",
            loop="asyncio", http="h11", ws="none", proxy_headers=False, timeout_graceful_shutdown=8,
        ))

        def watch_parent():
            sys.stdin.buffer.readline()
            server.should_exit = True

        threading.Thread(target=watch_parent, daemon=True).start()
        sock.listen(128)
        print(sock.getsockname()[1], flush=True)
        server.run(sockets=[sock])


if __name__ == "__main__":
    main()
