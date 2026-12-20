#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ "$(uname -s)" != Darwin ]]; then echo 'macOS에서만 설치할 수 있습니다.'; exit 1; fi
BASE="$HOME/Library/Application Support/SUTO Auto"
APP="$HOME/Desktop/SUTO 마감수집.app"
PYTHON="${SUTO_PYTHON:-python3}"
if ! "$PYTHON" -c 'import sys, tkinter; assert sys.version_info >= (3,10)' 2>/dev/null; then
  echo 'Tk가 포함된 Python 3.10 이상이 필요합니다. https://www.python.org/downloads/macos/'
  echo 'python.org 설치본 설치 후 다시 실행하세요.'; exit 1
fi
mkdir -p "$BASE" "$HOME/Desktop"
if [[ ! -x "$BASE/venv/bin/python" ]] || ! "$BASE/venv/bin/python" -c 'import tkinter' 2>/dev/null; then
  "$PYTHON" -m venv "$BASE/venv"
fi
"$BASE/venv/bin/python" -m pip install beautifulsoup4 openpyxl playwright
TMP=$(mktemp -d "$HOME/Desktop/.suto-install.XXXXXX")
trap 'rm -rf "$TMP"' EXIT
NEW="$TMP/SUTO 마감수집.app"
mkdir -p "$NEW/Contents/MacOS" "$NEW/Contents/Resources"
for file in auto_deadline.py browser_fetch.py request_pacer.py range_runner.py suto_gui.py multisource.py batch_journal.py public_eventskr.py public_freeticket.py public_moadeuk.py public_http.py; do
  cp "$file" "$NEW/Contents/Resources/"
done
cat > "$NEW/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleName</key><string>SUTO 마감수집</string>
<key>CFBundleDisplayName</key><string>SUTO 마감수집</string>
<key>CFBundleIdentifier</key><string>com.yurang.suto-deadline</string>
<key>CFBundleExecutable</key><string>SUTO</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>3.8</string>
<key>CFBundleVersion</key><string>8</string>
<key>NSHighResolutionCapable</key><true/>
</dict></plist>
PLIST
cat > "$NEW/Contents/MacOS/SUTO" <<'LAUNCH'
#!/bin/bash
BASE="$HOME/Library/Application Support/SUTO Auto"
HERE="$(cd "$(dirname "$0")/../Resources" && pwd)"
mkdir -p "$BASE"
if [[ ! -x "$BASE/venv/bin/python" ]]; then
  /usr/bin/osascript -e 'display alert "SUTO 실행 실패" message "설치 프로그램을 다시 실행하세요."'; exit 1
fi
"$BASE/venv/bin/python" "$HERE/suto_gui.py" >> "$BASE/launch.log" 2>&1
status=$?
if [[ $status != 0 ]]; then
  /usr/bin/osascript -e 'display alert "SUTO 실행 실패" message "Library/Application Support/SUTO Auto/launch.log를 확인하세요."'
fi
exit "$status"
LAUNCH
chmod +x "$NEW/Contents/MacOS/SUTO"
/usr/bin/plutil -lint "$NEW/Contents/Info.plist"
# Preserve a preexisting unrelated app; replace only our own bundle.
if [[ -e "$APP" ]]; then
  ID=$(/usr/libexec/PlistBuddy -c 'Print CFBundleIdentifier' "$APP/Contents/Info.plist" 2>/dev/null || true)
  if [[ "$ID" != com.yurang.suto-deadline ]]; then echo "기존 다른 앱이 있습니다: $APP"; exit 1; fi
  if /usr/bin/pgrep -f "$APP/Contents/Resources/suto_gui.py" >/dev/null; then echo '기존 SUTO 앱을 종료한 뒤 다시 설치하세요.'; exit 1; fi
  mv "$APP" "$TMP/previous.app"
fi
if ! mv "$NEW" "$APP"; then
  [[ ! -e "$TMP/previous.app" ]] || mv "$TMP/previous.app" "$APP"
  exit 1
fi
open "$APP"
echo "설치 완료: $APP"
