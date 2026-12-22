@echo off
setlocal
set "PYTHONUTF8=1"
pushd "%~dp0" || (pause & exit /b 1)
uv run --frozen --project server python -u scripts/windows/start-reader.py %*
set "status=%errorlevel%"
popd
if not "%status%"=="0" (
    echo Reader failed. See README.md for setup and troubleshooting.
    pause
)
exit /b %status%
