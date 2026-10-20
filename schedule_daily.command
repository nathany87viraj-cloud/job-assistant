#!/bin/bash
# Turn the 7:00 AM daily routine ON (double-click), or OFF:  ./schedule_daily.command off
# Change the time by editing HOUR / MINUTE below and double-clicking again.
HOUR=7
MINUTE=0
cd "$(dirname "$0")" || exit 1
LABEL="com.vnathany.jobassistant.daily"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null
if [ "$1" = "off" ]; then rm -f "$PLIST"; echo "Daily routine turned OFF."; exit 0; fi
mkdir -p "$HOME/Library/LaunchAgents" logs
cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key><array>
    <string>/bin/zsh</string><string>-lc</string>
    <string>cd "$(pwd)" &amp;&amp; ./jobs daily &gt;&gt; logs/daily.log 2&gt;&amp;1</string>
  </array>
  <key>StartCalendarInterval</key><dict><key>Hour</key><integer>$HOUR</integer><key>Minute</key><integer>$MINUTE</integer></dict>
  <key>StandardOutPath</key><string>$(pwd)/logs/daily_launchd.log</string>
  <key>StandardErrorPath</key><string>$(pwd)/logs/daily_launchd.log</string>
</dict></plist>
PL
launchctl bootstrap "gui/$(id -u)" "$PLIST" && echo "Daily routine ON — runs every day at $(printf %02d:%02d $HOUR $MINUTE) (or when your Mac next wakes)."
