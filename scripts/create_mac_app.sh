#!/usr/bin/env bash
# Builds a small Glaux.app launcher (with the owl icon) in ~/Applications.
# The bundle only starts app.py with the project's .venv, so keep the project folder where it is
# (re-run this script if you move it).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
APP="$HOME/Applications/Glaux.app"

rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp "$ROOT/assets/glaux.icns" "$APP/Contents/Resources/glaux.icns"

cat > "$APP/Contents/MacOS/Glaux" <<EOF
#!/bin/bash
cd "$ROOT"
exec "$ROOT/.venv/bin/python" app.py "\$@"
EOF
chmod +x "$APP/Contents/MacOS/Glaux"

cat > "$APP/Contents/Info.plist" <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key>                 <string>Glaux</string>
  <key>CFBundleDisplayName</key>          <string>Glaux</string>
  <key>CFBundleIdentifier</key>           <string>app.glaux.livetranslator</string>
  <key>CFBundleExecutable</key>           <string>Glaux</string>
  <key>CFBundleIconFile</key>             <string>glaux</string>
  <key>CFBundlePackageType</key>          <string>APPL</string>
  <key>CFBundleShortVersionString</key>   <string>1.0</string>
  <key>LSMinimumSystemVersion</key>       <string>11.0</string>
  <key>NSHighResolutionCapable</key>      <true/>
  <key>NSMicrophoneUsageDescription</key>
  <string>Glaux reads the BlackHole virtual audio device to caption your calls. Nothing leaves this Mac.</string>
</dict>
</plist>
EOF

# Refresh Finder/Launchpad so the icon shows up.
touch "$APP"
echo "Created $APP"
