#!/bin/zsh
# Builds the Video Studio Mac app and installs it in ~/Applications.
#
#   mac-app/build.sh             build and install (quits the open copy first)
#   mac-app/build.sh --open      ...and open it afterwards
#   mac-app/build.sh --out DIR   only build, into DIR: nothing is installed or opened (for testing)
#
# Needs macOS 13.3 or newer and Xcode's command line tools (swiftc). The icon needs Python
# with Pillow (the kit's .venv has it); without it the app gets the plain app icon.
# The app remembers where this kit folder is, so build it again if you move the folder,
# and after VideoStudio.swift changes. Page and review.py changes need no rebuild
# (View > Reload Page, Server > Restart Server). The build goes in mac-app/out/ (not in git).
set -euo pipefail

HERE="${0:A:h}"
KIT="${HERE:h}"
NAME="Video Studio"
BUNDLE_ID="local.videostudio.app"
OUT="$HERE/out"
INSTALL=1
OPEN=0

while (( $# )); do
  case "$1" in
    --open) OPEN=1 ;;
    --out)
      shift
      (( $# )) || { echo "--out needs a folder" >&2; exit 2; }
      mkdir -p "$1"
      OUT="${1:A}"
      INSTALL=0
      ;;
    -h|--help) sed -n '2,12p' "$0"; exit 0 ;;
    *) echo "Unknown option: $1 (try --help)" >&2; exit 2 ;;
  esac
  shift
done

if [[ ! -f "$KIT/review/review.py" || ! -f "$KIT/lib/studio_config.py" ]]; then
  echo "This doesn't look like the kit folder (no review/review.py or lib/studio_config.py): $KIT" >&2
  exit 1
fi
if ! xcrun --find swiftc >/dev/null 2>&1; then
  echo "Xcode's command line tools are missing. Install them with: xcode-select --install" >&2
  exit 1
fi
autoload -Uz is-at-least
MACOS="$(sw_vers -productVersion)"
if ! is-at-least 13.3 "$MACOS"; then
  echo "The app needs macOS 13.3 or newer; this Mac has $MACOS." >&2
  exit 1
fi

APP="$OUT/$NAME.app"
ARCH="$(uname -m)"
echo "Building $NAME for $ARCH from $KIT"
mkdir -p "$OUT"
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"

xcrun swiftc -O -swift-version 5 \
  -target "$ARCH-apple-macos13.3" \
  -framework Cocoa -framework WebKit \
  -o "$APP/Contents/MacOS/$NAME" "$HERE/VideoStudio.swift"

# The icon: the kit's own Python if setup made one, else python3.
PY="$KIT/.venv/bin/python"
[[ -x "$PY" ]] || PY="$(command -v python3 || true)"
ICON=0
if [[ -n "$PY" ]] && "$PY" -I "$HERE/make_icon.py" "$OUT/icon" >/dev/null 2>"$OUT/icon-error.txt"; then
  cp "$OUT/icon/AppIcon.icns" "$APP/Contents/Resources/AppIcon.icns"
  rm -f "$OUT/icon-error.txt"
  ICON=1
else
  echo "Note: the icon wasn't drawn (it needs Python with Pillow; details in $OUT/icon-error.txt). The app gets the plain icon."
fi

PLIST="$APP/Contents/Info.plist"
cat > "$PLIST" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>$NAME</string>
  <key>CFBundleDisplayName</key><string>$NAME</string>
  <key>CFBundleExecutable</key><string>$NAME</string>
  <key>CFBundleIdentifier</key><string>$BUNDLE_ID</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>CFBundleVersion</key><string>$(date +%Y%m%d%H%M)</string>
  <key>LSMinimumSystemVersion</key><string>13.3</string>
  <key>LSApplicationCategoryType</key><string>public.app-category.video</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSSupportsAutomaticTermination</key><false/>
  <key>NSAppTransportSecurity</key><dict><key>NSAllowsLocalNetworking</key><true/></dict>
  <key>CFBundleURLTypes</key>
  <array><dict>
    <key>CFBundleURLName</key><string>Video Studio page</string>
    <key>CFBundleURLSchemes</key><array><string>videostudio</string></array>
  </dict></array>
</dict>
</plist>
PLIST
# Where this kit is (plutil escapes the path), so the app finds it from ~/Applications.
plutil -insert VSStudioPath -string "$KIT" "$PLIST"
if (( ICON )); then plutil -insert CFBundleIconFile -string AppIcon "$PLIST"; fi
plutil -lint -s "$PLIST"

# Signed for this Mac only (ad hoc), which is all a local app needs.
codesign --force --sign - "$APP" >/dev/null 2>&1 || echo "Note: the app couldn't be signed; macOS may ask before opening it."

if (( ! INSTALL )); then
  echo "Built (not installed): $APP"
  exit 0
fi

DEST="$HOME/Applications/$NAME.app"
if pgrep -xq "$NAME"; then
  echo "Quitting the open copy of $NAME (its server stops; the new one starts it again)"
  osascript -e "tell application id \"$BUNDLE_ID\" to quit" >/dev/null 2>&1 || true
  for i in {1..50}; do pgrep -xq "$NAME" || break; sleep 0.1; done
fi

mkdir -p "$HOME/Applications"
rm -rf "$DEST"
ditto "$APP" "$DEST"
/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f "$DEST"
echo "Installed: $DEST"

if (( OPEN )); then
  open "$DEST"
fi
