#!/bin/zsh
# Plays Notes Export 3's requests at the Simulator app (shares the Mac's loopback).
# Usage: dev/notes-e2e.sh <simulator udid> [path to a Debug Unbubble.app]
set -u
cd ${0:A:h}/..
[ $# -ge 1 ] || { echo "usage: dev/notes-e2e.sh <simulator udid> [path to Unbubble.app]"; exit 2; }
SIM=$1; APP=${2:-build/dd/Build/Products/Debug-iphonesimulator/Unbubble.app}; ID=me.justlay.unbubble
[ -d "$APP" ] || { echo "no app at $APP: build it first"; exit 2; }
OUT=${TMPDIR:-/tmp}/ub-notes-e2e; rm -rf $OUT; mkdir -p $OUT
xcrun simctl boot $SIM 2>/dev/null; xcrun simctl bootstatus $SIM -b >/dev/null
xcrun simctl install $SIM $APP
xcrun simctl terminate $SIM $ID 2>/dev/null
xcrun simctl launch $SIM $ID -ub-clear -ub-notes-added -ub-notes-token T0K3N >/dev/null; sleep 4
xcrun simctl io $SIM screenshot $OUT/1-opening.png >/dev/null
post() { curl -s -m 10 -X POST "http://127.0.0.1:47822/shortcut/notes/v3/$1" -H "X-Unbubble-Token: $2" -H 'content-type: application/json' -d "$3"; echo; }
echo "wrong token: $(post note nope '{"title":"x","body":"x"}')"
next() { post next T0K3N '{"version":"3"}'; }
echo "first page: $(next)"
post note T0K3N '{"title":"Groceries","body":"Groceries\nmilk\neggs","folder":"Lists","created":"2026-11-30T14:21:05-06:00","modified":"2026-12-01T09:00:00-06:00"}'
post note T0K3N '{"title":"Trip","body":"Trip\nday one","folder":"Travel","created":"2025-06-02T08:00:00-05:00","modified":"2025-06-03T08:00:00-05:00"}'
post note T0K3N '{"title":"Trip","body":"Trip\nday one","folder":"Travel","created":"2025-06-02T08:00:00-05:00","modified":"2025-06-03T08:00:00-05:00"}'
sleep 2; xcrun simctl io $SIM screenshot $OUT/2-reading.png >/dev/null
post note T0K3N '{"title":"","text":"No title here\nsecond line","folder":"Notes","created":"2024-01-01T00:00:00Z","modified":"2024-01-02T00:00:00Z"}'
post page T0K3N '{"count":"4"}'
echo "next page: $(next)"
post page T0K3N '{"count":"0"}'
echo "end: $(next)"
echo "after done: $(post note T0K3N '{"title":"late","body":"late"}')"
sleep 2; xcrun simctl io $SIM screenshot $OUT/3-finished.png >/dev/null
xcrun simctl terminate $SIM $ID; xcrun simctl launch $SIM $ID -ub-write-notes >/dev/null; sleep 6
D=$(xcrun simctl get_app_container $SIM $ID data)/Documents/test-notes
cat $D/done; echo; ls -l $D; cp -R $D $OUT/files
cat "$D"/*.csv | head -8
cd $OUT && mkdir -p md && cd md && unzip -o -q ../files/*.zip && find . -type f | sort && head -12 "$(find . -name '*.md' | sort | head -1)"
