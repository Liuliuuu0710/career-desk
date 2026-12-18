#!/bin/sh
set -eu
cd "$(dirname "$0")"
tmp=$(mktemp -d)
trap 'rm -r "$tmp"' EXIT
swiftc -O read.swift -o "$tmp/reader"
license=$(python3 -c 'import sysconfig; print(sysconfig.get_path("stdlib")+"/LICENSE.txt")')
mkdir -p release
python3 -m PyInstaller --clean -y --windowed --name "Career Desk" --osx-bundle-identifier local.careerdesk.app \
  --workpath "$tmp/build" --specpath "$tmp" --distpath "$tmp/out" \
  --add-data "$PWD/web:web" --add-data "$PWD/vendor:vendor" --add-data "$PWD/schema.sql:." \
  --add-data "$PWD/inspect.js:." --add-data "$PWD/listings.js:." --add-data "$license:licenses" --add-binary "$tmp/reader:." "$PWD/desktop.py"
app="$tmp/out/Career Desk.app"
codesign --verify --deep --strict "$app"
ditto -c -k --keepParent "$app" "$PWD/release/Career-Desk-macOS.zip"
