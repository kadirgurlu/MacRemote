#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
[[ "$(uname -s)" == Darwin ]] || { echo "Bu betik macOS içindir."; exit 1; }
python3 -c 'import sys; assert sys.version_info >= (3, 10)' || { echo "Python 3.10 veya üzeri kurun: https://www.python.org/downloads/macos/"; exit 1; }
xcode-select -p >/dev/null 2>&1 || { echo "Önce xcode-select --install çalıştırın."; exit 1; }
app="dist/MacRemoteAgent.app"
mkdir -p "$app/Contents/MacOS"
cp native/Info.plist "$app/Contents/Info.plist"
xcrun swiftc -swift-version 5 -O -parse-as-library -target "$(uname -m)-apple-macos13.0" \
  native/MacRemoteAgent.swift -o "$app/Contents/MacOS/MacRemoteAgent"
codesign --force --sign - --timestamp=none "$app"
echo "Hazır: $app"
echo "Sonraki adım: README.md içindeki sertifika ve bağlantı talimatlarını izleyin."
