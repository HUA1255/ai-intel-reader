"""Windows 离线备份与恢复。默认仅列出计划。"""

import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile

from reader_runtime import (
    DB_NAME, DB_USER, ENV, HOST, ROOT, SILENT, contain_children, credentials, exclusive, postgres, seal,
)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def ordinary(path):
    if path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("拒绝链接或重解析点")
    return path


def files(folder):
    for path in ordinary(folder).iterdir():
        if ordinary(path).is_dir():
            yield from files(path)
        else:
            yield path


def sqlite_check(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError("应用库完整性检查失败")
        db.execute("SELECT 1 FROM reader_settings LIMIT 1")


def inventory(folder):
    return {file.relative_to(folder).as_posix(): digest(file)
            for file in files(folder) if file != folder / "manifest.json"}


def version(binaries):
    return {"directory": ROOT.name, "miniflux": digest(binaries / "miniflux.exe"),
            "postgres": digest(binaries / "pgsql/bin/postgres.exe"),
            "server": {path.name: digest(path) for path in (ROOT / "server").glob("*.py")}}


def verify(folder, binaries):
    manifest = json.loads(ordinary(folder / "manifest.json").read_text(encoding="utf-8"))
    if manifest["version"] != 1 or manifest["release"] != version(binaries) or manifest["files"] != inventory(folder):
        raise ValueError("快照校验失败，请核对旧版本和文件摘要")
    sqlite_check(folder / "reader.sqlite")
    subprocess.run([binaries / "pgsql/bin/pg_restore.exe", "--list", folder / "engine.dump"],
                   check=True, env=ENV, **SILENT)


def pg_tool(binaries, port, keys, command, *options):
    subprocess.run(
        [binaries / f"pgsql/bin/{command}.exe", "-h", HOST, "-p", str(port), "-w", "-U", DB_USER,
         "-d", DB_NAME, *options],
        env=ENV | {"PGPASSWORD": keys["database"]}, check=True, **SILENT,
    )


def backup(home, snapshot, binaries, port, keys):
    data = ordinary(home / "data")
    ordinary(data / "cluster")
    snapshot.mkdir()
    with postgres(binaries, home, port, keys, initialize=False):
        pg_tool(binaries, port, keys, "pg_dump", "-Fc", "-f", snapshot / "engine.dump")
    db = ordinary(data / "reader.sqlite")
    with (
        closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as source,
        closing(sqlite3.connect(snapshot / "reader.sqlite")) as target,
    ):
        source.backup(target)
        target.execute("PRAGMA journal_mode=DELETE")
    shutil.copyfile(ordinary(data / "runtime.json"), snapshot / "runtime.json")
    attachments = data / "attachments"
    if attachments.exists():
        for path in files(attachments):
            dest = snapshot / path.relative_to(data)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, dest)
    manifest = {"version": 1, "release": version(binaries), "files": inventory(snapshot)}
    (snapshot / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    verify(snapshot, binaries)


def restore(snapshot, destination, binaries, port, keys):
    verify(snapshot, binaries)
    destination.mkdir()
    config = destination / "config"
    config.mkdir()
    marker = config / "maintenance"
    marker.touch(exist_ok=False)
    # 新集群使用独立密码。Miniflux 内部账户随引擎库恢复，仍由本机 DPAPI 供给。
    fresh = dict(admin=secrets.token_urlsafe(32), database=secrets.token_urlsafe(32), engine=keys["engine"])
    seal(config / "engine.dpapi", fresh)
    restore_data(snapshot, destination, binaries, port, fresh)
    marker.unlink()


def restore_data(snapshot, destination, binaries, port, keys):
    with postgres(binaries, destination, port, keys):
        pg_tool(binaries, port, keys, "pg_restore", "--single-transaction", "--no-owner",
                "--no-acl", snapshot / "engine.dump")
    for path in files(snapshot):
        relative = path.relative_to(snapshot)
        if relative.as_posix() not in ("reader.sqlite", "runtime.json") and relative.parts[0] != "attachments":
            continue
        target = destination / "data" / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
        if digest(path) != digest(target):
            raise ValueError("恢复文件校验失败")


def migrate(home, release, binaries, port, keys, managed):
    python = release / "server/.venv/Scripts/python.exe" if managed else sys.executable
    stage = "引擎迁移"
    try:
        with postgres(binaries, home, port, keys, initialize=False):
            url = f"postgres://{DB_USER}:{keys['database']}@{HOST}:{port}/{DB_NAME}?sslmode=disable"
            subprocess.run([binaries / "miniflux.exe", "-migrate"], check=True,
                           env=ENV | {"DATABASE_URL": url}, **SILENT)
        stage = "应用迁移"
        # 调用候选版本的初始化入口，不进入 FastAPI 生命周期，不启动调度或开放接口。
        db = home / "data/reader.sqlite"
        subprocess.run(
            [python, "-B", "-c", "from server.app import create_app; create_app()"], cwd=release,
            env=ENV | {"AI_READER_DB": str(db), "AI_READER_TOKEN": secrets.token_urlsafe(),
                       "MINIFLUX_URL": f"http://{HOST}", "MINIFLUX_USERNAME": "reader",
                       "MINIFLUX_PASSWORD": secrets.token_urlsafe()},
            check=True, **SILENT,
        )
        sqlite_check(db)
        if managed:
            stage = "服务切换"
            subprocess.run([python, "-B", release / "scripts/windows/service.py", "install", "--apply"],
                           cwd=release, check=True, **SILENT)
    except Exception:
        raise RuntimeError(stage + "失败，保持停写，请用原版本执行 rollback") from None


def rollback(home, snapshot, binaries, port, keys, managed):
    verify(snapshot, binaries)
    stage = Path(tempfile.mkdtemp(dir=home, prefix="restore-"))
    if managed:
        import service
        service.restrict(stage / "data", "0x1301bf")
    restore_data(snapshot, stage, binaries, port, keys)
    data = home / "data"
    if data.exists():
        # 同一实例保留当前设置，包括已停用环境密钥的决定。快照不承载密钥。
        settings = ordinary(data) / "reader.ai.dpapi"
        if settings.exists():
            shutil.copyfile(ordinary(settings), stage / "data" / settings.name)
        data.rename(stage / "previous")
    try:
        (stage / "data").rename(data)
    except OSError:
        if (stage / "previous").exists():
            (stage / "previous").rename(data)
        raise
    if managed:
        service.manage("install", True)
    print(json.dumps({"release": ROOT.name, "preserved": str(stage)}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["backup", "verify", "restore", "upgrade", "rollback"])
    parser.add_argument("--to", type=Path)
    parser.add_argument("--release", type=Path, help="候选程序版本目录")
    parser.add_argument("name", help="本实例 backups 下的唯一快照名")
    parser.add_argument("--home", type=Path, help="仅前台实例，省略时管理已停止的 Windows 服务")
    parser.add_argument("--bin-dir", type=Path)
    parser.add_argument("--port", type=int, default=35425)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if not re.fullmatch("[A-Za-z0-9_-]{1,64}", args.name) or not 0 < args.port <= 65535:
        parser.error("请核对快照名或回环端口")
    if args.home:
        home = args.home.resolve()
        if (home / "config/access.dpapi").exists():
            parser.error("正式服务请省略 --home")
    else:
        import service
        home = service.HOME
    binaries = args.bin_dir.resolve() if args.bin_dir else ROOT / "data"
    snapshot = home / "backups" / args.name
    if args.action == "restore":
        if not args.to or args.to.resolve().is_relative_to(home):
            parser.error("恢复需要独立目录 --to")
    elif args.to:
        parser.error("--to 仅用于恢复")
    release = args.release.resolve() if args.release else None
    if (args.action == "upgrade") != bool(release) or release == ROOT:
        parser.error("仅 upgrade 使用 --release，须指向独立候选版本")
    print(json.dumps(dict(action=args.action, snapshot=str(snapshot), apply=args.apply,
                          release=str(release or ROOT), destination=str(args.to) if args.to else None)))
    if not args.apply:
        return
    if not args.home:
        if args.bin_dir or ROOT.parent != service.RELEASES:
            raise ValueError("请使用正式版本目录和默认服务路径")
        if release and release.parent != service.RELEASES:
            raise ValueError("候选服务版本目录错误")
        if service.service_state(require_current=args.action in ("backup", "upgrade")) != service.scm.SERVICE_STOPPED:
            raise ValueError("请先停止已安装的服务")
    ordinary(home / "config")
    ordinary(home / "config/engine.dpapi")
    contain_children()
    with exclusive(home):
        if (home / "data/cluster/postmaster.pid").exists():
            raise RuntimeError("数据库未正常停止，请先核对停写状态")
        snapshot.parent.mkdir(exist_ok=True)
        ordinary(snapshot.parent)
        marker = home / "config/maintenance"
        if marker.exists() and args.action in ("backup", "upgrade"):
            raise ValueError("已有未完成的迁移，请先回滚")
        if args.action == "verify":
            verify(snapshot, binaries)
        elif args.action == "restore":
            restore(snapshot, args.to.resolve(), binaries, args.port, credentials(home))
        elif args.action == "rollback":
            if marker.exists():
                if marker.read_text(encoding="ascii") != args.name:
                    raise ValueError("请指定本次升级配套的快照")
            else:
                verify(snapshot, binaries)
                marker.write_text(args.name, encoding="ascii")
            rollback(home, snapshot, binaries, args.port, credentials(home), not args.home)
            marker.unlink()
        else:
            keys = credentials(home)
            backup(home, snapshot, binaries, args.port, keys)
            if release:
                marker.write_text(args.name, encoding="ascii")
                migrate(home, release, binaries if args.bin_dir else release / "data",
                        args.port, keys, not args.home)
                marker.unlink()


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RuntimeError) as error:
        sys.exit(str(error))
    except Exception as error:
        sys.exit(f"维护失败 ({type(error).__name__})，请检查输入、权限和备份状态")
