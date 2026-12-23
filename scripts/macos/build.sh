#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../.."
root="$PWD"

if [[ "$(uname -s)" != Darwin ]]; then
  echo "请在 macOS 上运行此脚本。" >&2
  exit 1
fi
for tool in python3 node npm git go uv codesign ditto; do
  command -v "$tool" >/dev/null || { echo "缺少 $tool，请先按 README 安装构建依赖。" >&2; exit 1; }
done
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || { echo "请使用 Python 3.11 或更新版本。" >&2; exit 1; }
node -e 'process.exit(Number(process.versions.node.split(".")[0] !== "24"))' || { echo "请使用 Node.js 24。" >&2; exit 1; }

echo "1/4  检查源码与开源图标"
python3 tests/client/test_folo_import.py
node --test tests/macos/connection.test.cjs
python3 scripts/desktop/backend.py

echo "2/4  准备锁定的依赖与 Electron"
cd client
tools="$PWD/.generated/mac-tools"
npm install --prefix "$tools" --ignore-scripts --no-audit --no-fund pnpm@12.5.1
"$tools/node_modules/.bin/pnpm" install --frozen-lockfile --ignore-scripts \
  --filter 'Folo...' --filter './apps/desktop/layer/*...' --filter '@follow/monorepo'
node node_modules/electron/install.js
runtime="$PWD/node_modules/electron/dist/Electron.app"
test -x "$runtime/Contents/MacOS/Electron"

echo "3/4  编译本地阅读界面"
export VITE_API_URL=https://reader.invalid VITE_WEB_URL=https://reader.invalid VITE_FOLO_BASELINE=0
export NODE_OPTIONS=--max-old-space-size=8192
(cd packages/readability && ../../node_modules/.bin/tsdown)
(cd apps/desktop && WEB_BUILD=1 ../../node_modules/.bin/vite build --emptyOutDir)
cd "$root"

echo "4/4  组装并签名本机应用"
mkdir -p dist
stage="$(mktemp -d "$root/dist/.mac-build.XXXXXXXX")"
name="AI Intel Reader"
bundle="$stage/$name.app"
target="$root/dist/$name.app"
plist=/usr/libexec/PlistBuddy
id=org.ai-intel-reader.desktop
if [[ -e "$target" ]] && [[ "$("$plist" -c 'Print :CFBundleIdentifier' "$target/Contents/Info.plist")" != "$id" ]]; then
  echo "输出目录已存在其他应用，请先移走它。" >&2
  exit 1
fi

ditto "$runtime" "$bundle"
contents="$bundle/Contents"
resources="$contents/Resources"
python3 scripts/desktop/assemble.py "$resources"
cp "$runtime/../LICENSE" "$resources/Electron-LICENSE"
cp "$runtime/../LICENSES.chromium.html" "$resources/LICENSES.chromium.html"
cp client/apps/desktop/resources/icon.icns "$resources/Reader.icns"
mv "$contents/MacOS/Electron" "$contents/MacOS/$name"
info="$contents/Info.plist"
"$plist" -c "Set :CFBundleIdentifier $id" "$info"
"$plist" -c "Set :CFBundleExecutable $name" "$info"
"$plist" -c "Set :CFBundleName $name" "$info"
"$plist" -c "Set :CFBundleDisplayName $name" "$info" 2>/dev/null || "$plist" -c "Add :CFBundleDisplayName string $name" "$info"
"$plist" -c "Set :CFBundleIconFile Reader.icns" "$info" 2>/dev/null || "$plist" -c "Add :CFBundleIconFile string Reader.icns" "$info"
"$plist" -c "Set :CFBundleShortVersionString $(node -p "require('./macos/package.json').version")" "$info"
# Sign the embedded executables too, including native modules outside Frameworks.
find "$resources/service" -type f \( -perm -111 -o -name '*.so' -o -name '*.dylib' \) -print0 |
  while IFS= read -r -d '' item; do
    if file -b "$item" | grep -q 'Mach-O'; then
      codesign --force --sign - --timestamp=none "$item"
    fi
  done
codesign --force --deep --sign - --timestamp=none "$bundle"
codesign --verify --deep --strict "$bundle"
if [[ -e "$target" ]]; then
  mv "$target" "$stage/previous.app"
fi
if ! mv "$bundle" "$target"; then
  if [[ -e "$stage/previous.app" ]]; then mv "$stage/previous.app" "$target"; fi
  exit 1
fi
if [[ -e "$stage/previous.app" ]]; then
  echo "上一版本保留在 $stage/previous.app"
else
  rmdir "$stage"
fi
echo "构建完成。请运行 open \"$target\"，或将应用拖入「应用程序」。"
