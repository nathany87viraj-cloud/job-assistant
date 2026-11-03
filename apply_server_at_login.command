#!/bin/zsh
# Keeps the Apply page available at http://127.0.0.1:8787 (so the dashboard's "Start applying" button works).
# Run once to turn on. `./apply_server_at_login.command off` turns it off.
cd "$(dirname "$0")"
LABEL=com.vnathany.jobassistant.app
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
if [[ "$1" == "off" ]]; then
  launchctl bootout gui/$(id -u) "$PLIST" 2>/dev/null; rm -f "$PLIST"; echo "Apply server turned off."; exit 0
fi
mkdir -p logs
cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key><array>
    <string>/bin/zsh</string><string>-lc</string>
    <string>cd "$PWD" &amp;&amp; ./jobs app --background</string>
  </array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$PWD/logs/app_server.log</string>
  <key>StandardErrorPath</key><string>$PWD/logs/app_server.log</string>
</dict></plist>
PL
launchctl bootout gui/$(id -u) "$PLIST" 2>/dev/null
launchctl bootstrap gui/$(id -u) "$PLIST" && echo "Apply server is on — it starts by itself when you log in. Open http://127.0.0.1:8787"
