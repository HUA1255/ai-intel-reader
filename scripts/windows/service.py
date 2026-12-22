"""管理本机 AIIntelCollector。除 status 外，默认只输出计划。"""

import argparse
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
from threading import Event

import httpx
import pywintypes
import servicemanager
import win32security as security
import win32service as scm
import win32serviceutil as services
import winerror
from win32com.shell import shell, shellcon

from reader_runtime import DEFAULT_PORTS, HOST, LOG, ROOT, access_tokens, credentials, run, seal, unseal

NAME = "AIIntelCollector"
ACCOUNT = "NT SERVICE\\" + NAME
HOME = Path(shell.SHGetFolderPath(0, shellcon.CSIDL_COMMON_APPDATA, None, 0)) / NAME
RELEASES = Path(shell.SHGetFolderPath(0, shellcon.CSIDL_PROGRAM_FILES, None, 0)) / NAME / "releases"
AUTH = HOME / "config/access.dpapi"
COMMAND = subprocess.list2cmdline([sys.executable, "-B", "-X", "utf8", str(Path(__file__).resolve()), "host"])
SC = Path(os.environ["SystemRoot"]) / "System32/sc.exe"


class ReaderService(services.ServiceFramework):
    _svc_name_ = NAME

    def __init__(self, args):
        super().__init__(args)
        self.stop = Event()

    def SvcStop(self):
        self.ReportServiceStatus(scm.SERVICE_STOP_PENDING, waitHint=250000)
        self.stop.set()

    SvcShutdown = SvcStop

    def SvcRun(self):
        self.ReportServiceStatus(scm.SERVICE_START_PENDING, waitHint=360000)
        os.chdir(ROOT)

        def ready(_url):
            self.ReportServiceStatus(scm.SERVICE_RUNNING)

        try:
            run(ROOT / "data", HOME, DEFAULT_PORTS, unseal(AUTH), self.stop, ready=ready)
        except Exception as exc:
            LOG.error("service failure: %s", type(exc).__name__)
            raise RuntimeError("阅读器启动或运行失败，请检查本机日志和服务配置") from None


def service_state(*, require_current=False):
    manager = scm.OpenSCManager(None, None, scm.SC_MANAGER_CONNECT)
    try:
        try:
            handle = scm.OpenService(manager, NAME, scm.SERVICE_QUERY_STATUS | scm.SERVICE_QUERY_CONFIG)
        except pywintypes.error as exc:
            if exc.winerror == winerror.ERROR_SERVICE_DOES_NOT_EXIST:
                return None
            raise
        try:
            config = scm.QueryServiceConfig(handle)
            if config[7].casefold() != ACCOUNT.casefold():
                raise RuntimeError("已有同名服务的账户不同，拒绝接管")
            if require_current and config[3].casefold() != COMMAND.casefold():
                raise RuntimeError("请从当前服务的版本目录使用配套 Python 进行备份")
            return scm.QueryServiceStatus(handle)[1]
        finally:
            scm.CloseServiceHandle(handle)
    finally:
        scm.CloseServiceHandle(manager)


def status():
    state = service_state()
    result = {"service": NAME, "state": {
        None: "absent", scm.SERVICE_RUNNING: "running", scm.SERVICE_STOPPED: "stopped",
        scm.SERVICE_START_PENDING: "starting", scm.SERVICE_STOP_PENDING: "stopping",
    }.get(state, "unknown")}
    if state == scm.SERVICE_RUNNING:
        with httpx.Client(trust_env=False, timeout=3) as client:
            for name, port, path in (("postgres_miniflux", DEFAULT_PORTS[1], "/healthcheck"),
                                     ("api", DEFAULT_PORTS[2], "/health")):
                try:
                    result[name] = client.get(f"http://{HOST}:{port}{path}").is_success
                except httpx.HTTPError:
                    result[name] = False
    print(json.dumps(result))
    return 0 if state == scm.SERVICE_RUNNING and all(result.values()) else 1


def restrict(path, rights):
    path.mkdir(exist_ok=True)
    if path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise RuntimeError("运行目录不能是链接或重解析点")
    account, _, _ = security.LookupAccountName(None, ACCOUNT)
    sid = security.ConvertSidToStringSid(account)
    sddl = "D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)"
    if rights:
        sddl += f"(A;OICI;{rights};;;{sid})"
    descriptor = security.ConvertStringSecurityDescriptorToSecurityDescriptor(sddl, security.SDDL_REVISION_1)
    security.SetNamedSecurityInfo(
        str(path), security.SE_FILE_OBJECT,
        security.DACL_SECURITY_INFORMATION | security.PROTECTED_DACL_SECURITY_INFORMATION,
        None, None, descriptor.GetSecurityDescriptorDacl(), None,
    )


def provision():
    restrict(HOME, "FRFX")
    restrict(HOME / "config", "FRFX")
    for folder in ("logs", "data"):
        restrict(HOME / folder, "0x1301bf")  # Modify
    restrict(HOME / "backups", None)


def configure_access(tokens):
    pending = AUTH.with_name("pending.dpapi")
    seal(pending, tokens, machine=True)
    pending.replace(AUTH)


def control(*args):
    subprocess.run([SC, *args], check=True)


def install(plan, state):
    if state not in (None, scm.SERVICE_STOPPED):
        raise RuntimeError("请先停止服务并完成备份")
    if ROOT.parent != RELEASES or not Path(sys.executable).is_relative_to(ROOT):
        raise RuntimeError(f"仅在 {RELEASES} 下的独立版本目录内使用该版本的 Python 环境安装")
    if not Path(sys.base_prefix).is_relative_to(RELEASES.parents[1]):
        raise RuntimeError("请使用 Program Files 下的系统 Python 创建虚拟环境")
    for path in ("data/pgsql/bin/pg_ctl.exe", "data/miniflux.exe", "client/apps/desktop/out/web/index.html"):
        if not (ROOT / path).is_file():
            raise RuntimeError(f"版本缺少 {path}")
    tokens = access_tokens() if not AUTH.exists() else None
    control("create" if state is None else "config", NAME, "binPath=", plan["command"],
            "obj=", plan["account"], "start=", "demand")
    control("sidtype", NAME, "unrestricted")
    provision()
    credentials(HOME, machine=True)
    if tokens:
        configure_access(tokens)
    control("failure", NAME, "reset=", "86400", "actions=", plan["recovery"])
    control("failureflag", NAME, "1")
    control("config", NAME, "start=", plan["start"])


def manage(action, apply):
    plan = dict(service=NAME, home=str(HOME), apply=apply, steps=[action])
    if action == "install":
        plan.update(account=ACCOUNT, command=COMMAND, start="delayed-auto",
                    recovery="restart/10000/restart/30000/restart/120000",
                    steps=["create-or-configure", "restrict-directories", "initialize-access",
                           "configure-recovery", "enable-auto-start"])
    if action == "uninstall":
        plan["steps"] = ["stop", "delete-service"]
    if not apply:
        print(json.dumps(plan))
        return
    state = service_state()
    if action == "install":
        install(plan, state)
    elif state is None:
        if action != "uninstall":
            raise RuntimeError("尚未安装服务")
    elif action == "configure":
        if state != scm.SERVICE_STOPPED:
            raise RuntimeError("请先停止服务")
        configure_access(access_tokens())
    elif action == "start":
        if (HOME / "config/maintenance").exists():
            raise RuntimeError("迁移未完成，保持停写，请使用旧版本回滚")
        if state == scm.SERVICE_STOPPED:
            services.StartService(NAME)
        services.WaitForServiceStatus(NAME, scm.SERVICE_RUNNING, 360)
    else:
        if state == scm.SERVICE_RUNNING:
            services.StopService(NAME)
        services.WaitForServiceStatus(NAME, scm.SERVICE_STOPPED, 250)
        if action == "uninstall":
            control("delete", NAME)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["install", "configure", "start", "status", "stop", "uninstall", "host"])
    parser.add_argument("--apply", action="store_true", help="执行系统变更")
    args = parser.parse_args()
    if args.action == "host":
        servicemanager.Initialize()
        servicemanager.PrepareToHostSingle(ReaderService)
        servicemanager.StartServiceCtrlDispatcher()
    elif args.action == "status":
        return status()
    else:
        manage(args.action, args.apply)


if __name__ == "__main__":
    sys.exit(main())
