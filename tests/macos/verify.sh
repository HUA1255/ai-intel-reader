#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../.."
app="dist/AI Intel Reader.app"
info="$app/Contents/Info.plist"
pkg="$app/Contents/Resources/app"
test -x "$app/Contents/MacOS/AI Intel Reader"
test -s "$pkg/web/index.html"
test -s "$pkg/main.cjs"
test -s "$pkg/connect.html"
test -s "$pkg/connection.cjs"
test ! -e "$pkg/node_modules"
test ! -e "$pkg/.env"
test "$(/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$info")" = org.ai-intel-reader.desktop
codesign --verify --deep --strict --verbose=2 "$app"
echo "Application layout and local signature verified"
