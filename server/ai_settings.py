"""个人 AI 设置仅允许回环上的读者管理。"""

import os
from ipaddress import ip_address
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field


if os.name == "nt":
    import pywintypes
    import win32crypt


def local_reader(request: Request):
    try:
        loopback = request.client and ip_address(request.client.host).is_loopback
    except ValueError:
        loopback = False
    origin = request.headers.get("origin")
    if (not loopback or request.url.hostname not in {"localhost", "127.0.0.1", "::1"}
            or any(name == "forwarded" or name.startswith("x-forwarded-") for name in request.headers)
            or (origin and origin != str(request.base_url).rstrip("/"))):
        raise HTTPException(403, "仅限本机管理模型")


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    enabled: bool
    model: str = Field(max_length=128, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._:/+-]*$")
    daily_limit: int = Field(ge=0, le=2**31 - 1)
    # None inherits the environment. A saved empty string explicitly revokes it.
    key: str | None = Field(default=None, repr=False, max_length=4096, pattern=r"^[!-~]*$")


def load(path, default):
    if os.name != "nt":
        return default
    try:
        _, data = win32crypt.CryptUnprotectData(path.read_bytes(), None, None, None, 1)
        return Settings.model_validate_json(data)
    except FileNotFoundError:
        return default
    except (pywintypes.error, OSError, ValueError):
        # Never switch back to an environment key on a decryption failure.
        return default.model_copy(update={"enabled": False, "key": ""})


def save(path, settings):
    if os.name != "nt":
        raise HTTPException(503, "需要 Windows DPAPI")
    try:
        data = win32crypt.CryptProtectData(settings.model_dump_json().encode(), None, None, None, None, 1)
        with TemporaryDirectory(dir=path.parent) as folder:
            temporary = Path(folder) / path.name
            temporary.write_bytes(data)
            temporary.replace(path)
    except (pywintypes.error, OSError):
        raise HTTPException(503, "无法保存本机设置") from None


def register_settings(router, probe, store=None):
    path = Path(os.getenv("AI_READER_DB") or "data/reader.sqlite").with_suffix(".ai.dpapi")
    env_key = os.getenv("AI_READER_GO_KEY", "").strip()
    model = os.getenv("AI_READER_GO_MODEL", "").strip()
    try:
        limit = max(0, int(os.getenv("AI_READER_GO_DAILY_LIMIT", "100")))
    except ValueError:
        limit = 0
    default_model = "glm-5.3-flash"
    try:
        default = Settings(
            enabled=bool(env_key and model), model=model or default_model, daily_limit=limit,
        )
    except ValueError:
        default = Settings(enabled=False, model=default_model, daily_limit=0)
    current = store.load(default) if store else load(path, default)
    if env_key and env_key in current.model:
        current = current.model_copy(update={"enabled": False, "model": ""})

    def active():
        settings = current
        key = env_key if settings.key is None else settings.key
        return settings, key if settings.enabled else ""

    @router.get("/ai/settings", dependencies=[Depends(local_reader)])
    def settings():
        config, key = active()
        source = "local" if config.key else "environment" if config.key is None and env_key else "none"
        return {"enabled": bool(key), "model": config.model, "daily_limit": config.daily_limit,
                "key_source": source}

    async def draft(request: Request):
        # FastAPI's normal validation response can echo the body, including the key.
        try:
            change = Settings.model_validate_json(await request.body())
        except ValueError:
            raise HTTPException(422, "设置无效") from None
        if change.key is None:
            change = change.model_copy(update={"key": current.key})
        key = env_key if change.key is None else change.key
        if (change.enabled and not key) or any(k and k in change.model for k in (env_key, current.key, key)):
            raise HTTPException(422, "设置无效")
        return change, key

    @router.post("/ai/settings/test", dependencies=[Depends(local_reader)])
    async def test(request: Request):
        change, key = await draft(request)
        if not key:
            raise HTTPException(422, "请填写密钥")
        await probe(change, key)
        return {"ok": True}

    @router.put("/ai/settings", dependencies=[Depends(local_reader)])
    async def update(request: Request):
        nonlocal current
        change, _ = await draft(request)
        if store:
            store.save(change)
        else:
            save(path, change)
        current = change
        return settings()

    return active
