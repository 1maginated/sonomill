#!/usr/bin/env bash
# End-to-end test: real Navidrome + this plugin + the mock Sonomill receiver.
# Usage: NAVIDROME=/path/to/navidrome ./testing/run_e2e.sh   (needs ffmpeg, curl, python3, zip)
# MIT licence.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; ROOT="$HERE/.."
ND="${NAVIDROME:-navidrome}"; W="$HERE/work"; rm -rf "$W"; mkdir -p "$W/music/A" "$W/music/B" "$W/data/plugins"
for i in 1 2 3; do ffmpeg -loglevel error -y -f lavfi -i "sine=frequency=$((200*i)):duration=60" \
  -metadata title="Song A$i" -metadata artist=ArtistA -metadata album=AlbumOne -metadata track=$i "$W/music/A/0$i.mp3"; done
ffmpeg -loglevel error -y -f lavfi -i "sine=frequency=300:duration=90" -metadata title="Song B1" \
  -metadata artist=ArtistB -metadata album=AlbumTwo "$W/music/B/01.mp3"
cp "$ROOT/dist/sonomill.ndp" "$W/data/plugins/"
cat > "$W/nd.toml" <<TOML
MusicFolder = "$W/music"
DataFolder = "$W/data"
Address = "127.0.0.1"
Port = 4599
Agents = "sonomill"
[Plugins]
Enabled = true
TOML
EVENTS="$W/events.jsonl"
PORT=8766 EVENTS_FILE="$EVENTS" python3 "$HERE/mock_sonomill.py" 2>"$W/mock.log" & MOCK=$!
"$ND" --configfile "$W/nd.toml" >"$W/nd.log" 2>&1 & NDP=$!
trap 'kill $MOCK $NDP 2>/dev/null || true' EXIT
until curl -fs http://127.0.0.1:4599/ping >/dev/null; do sleep 1; done
curl -fs -X POST http://127.0.0.1:4599/auth/createAdmin -H 'Content-Type: application/json' -d '{"username":"admin","password":"testpass"}' >/dev/null
kill $NDP; wait $NDP 2>/dev/null || true
"$ND" --configfile "$W/nd.toml" plugin edit sonomill --all-users \
  --config '{"event_url":"http://127.0.0.1:8766/listen","similar_url":"http://127.0.0.1:8766/similar","auth_token":"t0ken"}' >/dev/null 2>&1
"$ND" --configfile "$W/nd.toml" plugin enable sonomill >/dev/null 2>&1
"$ND" --configfile "$W/nd.toml" >"$W/nd.log" 2>&1 & NDP=$!
until curl -fs http://127.0.0.1:4599/ping >/dev/null; do sleep 1; done
S="http://127.0.0.1:4599/rest"; A="u=admin&p=testpass&v=1.16.1&f=json&c=TestPlayer"
curl -fs "$S/startScan?$A" >/dev/null; sleep 4
ids=$(curl -fs "$S/search3?$A&query=&songCount=10" | python3 -c "import json,sys;d=json.load(sys.stdin)['subsonic-response']['searchResult3']['song'];print(' '.join(s['id'] for s in sorted(d,key=lambda s:s['title'])))")
read -r A1 A2 A3 B1 <<<"$ids"
r(){ curl -fs "$S/reportPlayback?$A&mediaId=$1&mediaType=song&state=$2&positionMs=$3" >/dev/null; }
r $A1 starting 0; sleep 1; r $A1 playing 2000; sleep 1; r $A1 paused 10000; sleep 1; r $A1 playing 10000; sleep 2
r $A2 starting 0; sleep 1; r $A2 stopped 45000; sleep 1
curl -fs "$S/scrobble?$A&id=$B1&submission=true" >/dev/null
echo "$B1,$A3" > "$EVENTS.ids"
curl -fs "$S/getSimilarSongs?$A&id=$A1&count=5" > "$W/similar.json"
curl -fs "$S/getSonicSimilarTracks?$A&id=$A1&count=5" > "$W/sonic.json"
sleep 3
python3 - "$EVENTS" "$W/similar.json" "$W/sonic.json" "$A1" <<'PY'
import json, sys
ev = [json.loads(l) for l in open(sys.argv[1])]
listens = [e["body"] for e in ev if e["path"] == "/listen"]
types = {b["listen_type"] for b in listens}
ended = [b["ended"] for b in listens if b.get("ended")]
sim = json.load(open(sys.argv[2]))["subsonic-response"]["similarSongs"]["song"]
sonic = json.load(open(sys.argv[3]))["subsonic-response"]
checks = {
    "all three event types arrive": types >= {"playback_report", "playing_now", "single"},
    "token header sent": all(e["auth"] == "Token t0ken" for e in ev),
    "pause reported": any((b.get("playback") or {}).get("state") == "paused" for b in listens),
    "skip found on track change": any(x["reason"] == "track_change" and x["skipped"] and x["navidrome_id"] == sys.argv[4] for x in ended),
    "stop point exact": any(x["reason"] == "stopped" and x["position_ms"] == 45000 and not x["skipped"] for x in ended),
    "getSimilarSongs answered by Sonomill": [s["title"] for s in sim] == ["Song B1", "Song A3"],
    "getSonicSimilarTracks answered": sonic["status"] == "ok",
}
for k, v in checks.items(): print(("PASS " if v else "FAIL ") + k)
sys.exit(0 if all(checks.values()) else 1)
PY
