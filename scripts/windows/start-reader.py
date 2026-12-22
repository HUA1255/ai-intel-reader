"""前台运行个人服务、启动双端样本或单独打开桌面端。"""

import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import webbrowser

ROOT = Path(__file__).resolve().parents[2]
DESKTOP = ROOT / "client/apps/desktop"
ELECTRON = ROOT / "client/node_modules/electron/dist/electron.exe"


def open_desktop(profile):
    # Do not pass a service's engine credentials to its desktop client.
    environment = {
        key: os.environ[key]
        for key in ("SystemRoot", "PATH", "TEMP", "TMP", "ComSpec", "APPDATA", "LOCALAPPDATA", "USERPROFILE")
        if key in os.environ
    }
    environment["FOLO_E2E_USER_DATA_DIR"] = str(profile)
    return subprocess.Popen([ELECTRON, "."], cwd=DESKTOP, env=environment)


def sample(args, folder):
    print("正在启动临时数据库、采集引擎和阅读器，请保留此窗口。", flush=True)
    stop = folder / "stop"
    process = subprocess.Popen(
        [
            sys.executable, "-u", "tests/native_engine.py", "--serve",
            "--bin-dir", args.bin_dir.resolve(), "--stop-file", stop,
        ],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
    )
    try:
        for line in process.stdout:
            if line.startswith(b"ready "):
                break
        else:
            raise RuntimeError("样本启动失败，请检查本机端口与原生程序目录。")
        if args.test:
            command = ["node", "tests/client/reader.mjs"]
            if args.layout:
                subprocess.run([*command, "--layout"], cwd=ROOT, check=True)
                subprocess.run([*command, "--layout", "--resume"], cwd=ROOT, check=True)
            else:
                subprocess.run(command, cwd=ROOT, check=True)
            return
        print("隔离样本 http://127.0.0.1:18000 ，两端均输入以下样本阅读令牌")
        print("sample-reader-only", flush=True)
        print("请保持此窗口打开。退出桌面端后自动关闭样本服务并移除临时数据。")
        with open_desktop(folder / "profile") as desktop:
            webbrowser.open("http://127.0.0.1:18000")
            if desktop.wait():
                raise RuntimeError("桌面端异常退出，请检查客户端构建。")
    finally:
        stop.touch()
        process.wait()


def test_suite(args):
    cases = [
        ("scripts/windows/start-reader.py", "--test"),
        ("scripts/windows/start-reader.py", "--test", "--layout"),
        ("tests/native_device.py",),
        ("tests/native_timeline.py", "--web"),
        ("tests/native_copy.py",),
        ("tests/native_dashboard.py",),
        ("tests/native_discovery.py",),
        ("tests/native_topics.py", "--client"),
        ("tests/native_search.py", "--client"),
        ("tests/native_cleanup.py", "--client"),
        ("tests/native_ai.py",),
        ("tests/native_ai.py", "--disabled"),
    ]
    if args.online:
        cases.extend([("tests/native_recovery.py", "--online"), ("tests/native_device.py", "--online")])
    for index, case in enumerate(cases, 1):
        print(f"[{index}/{len(cases)}] {' '.join(case)}", flush=True)
        if args.list:
            continue
        # Each isolated API must use the port already compiled into Electron.
        result = subprocess.run(
            [sys.executable, "-u", *case, "--bin-dir", args.bin_dir.resolve()], cwd=ROOT,
            env=os.environ | {"AI_READER_E2E_PORT": "18000"},
        )
        if result.returncode:
            print(f"验收失败，已停止后续项目：{' '.join(case)}", file=sys.stderr)
            return result.returncode
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dev", action="store_true", help="前台运行个人服务，保留数据，Ctrl+C 停止")
    parser.add_argument("--home", type=Path, default=ROOT / "data/reader")
    parser.add_argument("--ports", type=int, nargs=3, metavar=("PG", "MINIFLUX", "API"))
    parser.add_argument("--stop-file", type=Path)
    parser.add_argument("--import-feeds", choices=("starter", "official", "all"),
                        help="仅 --dev，导入起始包、Anthropic 官网补充包或全部，会联网")
    parser.add_argument("--opml", type=Path, action="append", default=[], help="仅 --dev，导入指定的订阅文件")
    mode.add_argument("--desktop", action="store_true", help="只打开桌面端，连接构建时指定的服务")
    mode.add_argument("--test", action="store_true", help="执行浏览器和桌面端自动验收后退出")
    suite = parser.add_mutually_exclusive_group()
    suite.add_argument("--layout", action="store_true", help="与 --test 一起验证双端分栏、主题和进度恢复")
    suite.add_argument("--all", action="store_true", help="与 --test 一起串行运行双端与专项验收")
    parser.add_argument("--list", action="store_true", help="仅列出 --test --all 的项目，不执行")
    parser.add_argument("--online", action="store_true", help="为 --test --all 增加 OpenAI 官网验收")
    parser.add_argument("--bin-dir", type=Path, default=ROOT / "data")
    args = parser.parse_args()
    if (args.layout or args.all) and not args.test:
        parser.error("--layout 和 --all 仅用于 --test")
    if (args.list or args.online) and not args.all:
        parser.error("--list 和 --online 仅用于 --test --all")
    if not args.dev and (args.import_feeds or args.opml or args.stop_file or args.ports):
        parser.error("订阅导入、停止文件和自选端口仅用于 --dev")
    if args.all:
        return test_suite(args)
    if args.dev:
        from reader_runtime import development
        return development(args)
    if not args.desktop and not all(
        (args.bin_dir / tool).is_file() for tool in ("miniflux.exe", "pgsql/bin/initdb.exe", "pgsql/bin/pg_ctl.exe")
    ):
        parser.error("请先执行 python scripts/windows/prepare_native.py 或用 --bin-dir 指定程序目录")
    if not ELECTRON.is_file() or not (DESKTOP / "dist/main/index.js").is_file():
        parser.error("请先执行 pwsh scripts/windows/build-folo.ps1")
    if args.desktop:
        return open_desktop(ROOT / "data/reader-profile").wait()
    if not (DESKTOP / "out/web/index.html").is_file():
        parser.error("请先构建 Web 端")
    with tempfile.TemporaryDirectory() as tmp:
        sample(args, Path(tmp))


if __name__ == "__main__":
    sys.exit(main())
