// SPDX-License-Identifier: MIT
package main

import (
	"encoding/json"
	"fmt"
	"time"

	"github.com/navidrome/navidrome/plugins/pdk/go/host"
	"github.com/navidrome/navidrome/plugins/pdk/go/pdk"
	"github.com/navidrome/navidrome/plugins/pdk/go/scrobbler"
)

// ---------- Wire format sent to Sonomill ----------
//
// The outer shape follows ListenBrainz's submit-listens body
// (listen_type + payload[].track_metadata) so an existing ListenBrainz-style
// receiver can read "single" and "playing_now" events unchanged. Sonomill-only
// data lives in extra top-level fields ("user", "playback", "ended") and in
// additional_info, which ListenBrainz receivers ignore.

type event struct {
	ListenType    string        `json:"listen_type"` // single | playing_now | playback_report
	Source        string        `json:"source"`
	PluginVersion string        `json:"plugin_version"`
	User          string        `json:"user"`
	SentAt        int64         `json:"sent_at"`
	Payload       []listen      `json:"payload"`
	Playback      *playbackInfo `json:"playback,omitempty"`
	Ended         *endedTrack   `json:"ended,omitempty"`
}

type listen struct {
	ListenedAt    int64         `json:"listened_at,omitempty"`
	TrackMetadata trackMetadata `json:"track_metadata"`
}

type trackMetadata struct {
	ArtistName     string         `json:"artist_name"`
	TrackName      string         `json:"track_name"`
	ReleaseName    string         `json:"release_name,omitempty"`
	AdditionalInfo additionalInfo `json:"additional_info"`
}

type additionalInfo struct {
	NavidromeID       string   `json:"navidrome_id"`
	DurationMs        int64    `json:"duration_ms,omitempty"`
	TrackNumber       int32    `json:"tracknumber,omitempty"`
	DiscNumber        int32    `json:"discnumber,omitempty"`
	AlbumArtist       string   `json:"album_artist,omitempty"`
	ArtistNames       []string `json:"artist_names,omitempty"`
	RecordingMBID     string   `json:"recording_mbid,omitempty"`
	ReleaseMBID       string   `json:"release_mbid,omitempty"`
	ReleaseGroupMBID  string   `json:"release_group_mbid,omitempty"`
	ReleaseTrackMBID  string   `json:"track_mbid,omitempty"`
	ArtistMBIDs       []string `json:"artist_mbids,omitempty"`
	MediaPlayer       string   `json:"media_player,omitempty"`
	SubmissionClient  string   `json:"submission_client"`
	SubmissionVersion string   `json:"submission_client_version"`
}

type playbackInfo struct {
	State        string  `json:"state"` // starting | playing | paused | stopped | expired
	PositionMs   int64   `json:"position_ms"`
	PlaybackRate float64 `json:"playback_rate,omitempty"`
	PlayerID     string  `json:"player_id,omitempty"`
	PlayerName   string  `json:"player_name,omitempty"`
	Timestamp    int64   `json:"timestamp"`
	Progress     float64 `json:"progress,omitempty"` // 0..1 share of the track heard so far
}

// endedTrack describes the track a player just left, with the exact point it left at.
type endedTrack struct {
	NavidromeID string  `json:"navidrome_id"`
	Title       string  `json:"title,omitempty"`
	Artist      string  `json:"artist,omitempty"`
	PositionMs  int64   `json:"position_ms"`
	DurationMs  int64   `json:"duration_ms"`
	Progress    float64 `json:"progress"`
	Skipped     bool    `json:"skipped"`
	Reason      string  `json:"reason"` // track_change | stopped
	PlayerID    string  `json:"player_id,omitempty"`
	PlayerName  string  `json:"player_name,omitempty"`
}

const sourceName = "sonomill-navidrome-plugin"

func newEvent(listenType, user string) event {
	return event{
		ListenType:    listenType,
		Source:        sourceName,
		PluginVersion: PluginVersion,
		User:          user,
		SentAt:        nowUnix(),
	}
}

// nowUnix is a variable so tests can freeze time.
var nowUnix = func() int64 { return time.Now().Unix() }

func toListen(t scrobbler.TrackInfo, listenedAt int64, player string) listen {
	info := additionalInfo{
		NavidromeID:       t.ID,
		DurationMs:        int64(t.Duration * 1000),
		TrackNumber:       t.TrackNumber,
		DiscNumber:        t.DiscNumber,
		AlbumArtist:       t.AlbumArtist,
		RecordingMBID:     t.MBZRecordingID,
		ReleaseMBID:       t.MBZAlbumID,
		ReleaseGroupMBID:  t.MBZReleaseGroupID,
		ReleaseTrackMBID:  t.MBZReleaseTrackID,
		MediaPlayer:       player,
		SubmissionClient:  sourceName,
		SubmissionVersion: PluginVersion,
	}
	for _, a := range t.Artists {
		info.ArtistNames = append(info.ArtistNames, a.Name)
		if a.MBID != "" {
			info.ArtistMBIDs = append(info.ArtistMBIDs, a.MBID)
		}
	}
	return listen{
		ListenedAt: listenedAt,
		TrackMetadata: trackMetadata{
			ArtistName:     t.Artist,
			TrackName:      t.Title,
			ReleaseName:    t.Album,
			AdditionalInfo: info,
		},
	}
}

// ---------- Per-player session memory (for skip points) ----------

// session is what we remember about each player's current track, kept in
// Navidrome's plugin cache (shared by all plugin instances, survives reloads
// until the TTL runs out).
type session struct {
	TrackID    string  `json:"t"`
	Title      string  `json:"ti,omitempty"`
	Artist     string  `json:"a,omitempty"`
	DurationMs int64   `json:"d"`
	PositionMs int64   `json:"p"`
	State      string  `json:"s"`
	Rate       float64 `json:"r"`
	At         int64   `json:"at"` // unix seconds of the report
	PlayerName string  `json:"pn,omitempty"`
}

const sessionTTL = 6 * 60 * 60 // seconds

var (
	cacheGet = host.CacheGetString
	cacheSet = host.CacheSetString
	cacheDel = host.CacheRemove
)

func sessionKey(user, playerID string) string {
	return "session:" + user + ":" + playerID
}

func loadSession(key string) (*session, bool) {
	raw, ok, err := cacheGet(key)
	if err != nil || !ok || raw == "" {
		return nil, false
	}
	var s session
	if json.Unmarshal([]byte(raw), &s) != nil {
		return nil, false
	}
	return &s, true
}

func saveSession(key string, s session) {
	b, _ := json.Marshal(s)
	if err := cacheSet(key, string(b), sessionTTL); err != nil {
		logf(pdk.LogWarn, "could not save session %s: %v", key, err)
	}
}

// estimatePosition guesses where a still-playing track was when the player
// moved on: last reported position plus the wall time since, capped at the end.
func estimatePosition(s session, now int64) int64 {
	pos := s.PositionMs
	if s.State == "playing" || s.State == "starting" {
		rate := s.Rate
		if rate <= 0 {
			rate = 1
		}
		if now > s.At {
			pos += int64(float64((now-s.At)*1000) * rate)
		}
	}
	if s.DurationMs > 0 && pos > s.DurationMs {
		pos = s.DurationMs
	}
	if pos < 0 {
		pos = 0
	}
	return pos
}

func progress(posMs, durMs int64) float64 {
	if durMs <= 0 {
		return 0
	}
	p := float64(posMs) / float64(durMs)
	if p > 1 {
		p = 1
	}
	return float64(int(p*1000+0.5)) / 1000 // 3 decimals
}

func makeEnded(s session, posMs int64, reason, playerID string, skipPercent int) *endedTrack {
	pr := progress(posMs, s.DurationMs)
	return &endedTrack{
		NavidromeID: s.TrackID,
		Title:       s.Title,
		Artist:      s.Artist,
		PositionMs:  posMs,
		DurationMs:  s.DurationMs,
		Progress:    pr,
		Skipped:     s.DurationMs > 0 && pr*100 < float64(skipPercent),
		Reason:      reason,
		PlayerID:    playerID,
		PlayerName:  s.PlayerName,
	}
}

// trackTransition updates the player's session for a new report and returns
// the track the player just left (if any). Pure apart from the cache calls.
func trackTransition(req scrobbler.PlaybackReportRequest, skipPercent int) *endedTrack {
	if req.PlayerId == "" {
		return nil
	}
	key := sessionKey(req.Username, req.PlayerId)
	prev, hadPrev := loadSession(key)
	now := req.Timestamp
	if now == 0 {
		now = nowUnix()
	}
	durMs := int64(req.Track.Duration * 1000)

	switch req.State {
	case "stopped":
		_ = cacheDel(key)
		// The stop report carries the exact position the player stopped at.
		s := session{TrackID: req.Track.ID, Title: req.Track.Title, Artist: req.Track.Artist,
			DurationMs: durMs, PlayerName: req.PlayerName}
		return makeEnded(s, req.PositionMs, "stopped", req.PlayerId, skipPercent)
	case "expired":
		// Navidrome gave up on a silent session; no reliable end point.
		_ = cacheDel(key)
		return nil
	}

	var ended *endedTrack
	if hadPrev && prev.TrackID != req.Track.ID {
		ended = makeEnded(*prev, estimatePosition(*prev, now), "track_change", req.PlayerId, skipPercent)
	}
	saveSession(key, session{
		TrackID: req.Track.ID, Title: req.Track.Title, Artist: req.Track.Artist,
		DurationMs: durMs, PositionMs: req.PositionMs, State: req.State,
		Rate: req.PlaybackRate, At: now, PlayerName: req.PlayerName,
	})
	return ended
}

// ---------- Sending ----------

var httpSend = host.HTTPSend

func hostRequest(s settings, body []byte) host.HTTPRequest {
	return hostRequestTo(s.SimilarURL, s, body)
}

func hostRequestTo(url string, s settings, body []byte) host.HTTPRequest {
	headers := map[string]string{
		"Content-Type": "application/json",
		"User-Agent":   sourceName + "/" + PluginVersion,
	}
	if s.AuthToken != "" {
		headers["Authorization"] = "Token " + s.AuthToken
	}
	return host.HTTPRequest{Method: "POST", URL: url, Headers: headers, Body: body, TimeoutMs: s.TimeoutMs}
}

func sendEvent(s settings, ev event) error {
	b, err := json.Marshal(ev)
	if err != nil {
		return err
	}
	resp, err := httpSend(hostRequestTo(s.EventURL, s, b))
	if err != nil {
		return err
	}
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		return fmt.Errorf("sonomill answered HTTP %d", resp.StatusCode)
	}
	return nil
}

func logf(level pdk.LogLevel, format string, args ...any) {
	pdk.Log(level, fmt.Sprintf(format, args...))
}

// ---------- Scrobbler capability ----------

func (p *sonomillPlugin) IsAuthorized(req scrobbler.IsAuthorizedRequest) (bool, error) {
	// Which users get events is decided by the admin in Navidrome's plugin
	// settings ("users" permission). We only need a destination.
	return loadSettings().EventURL != "", nil
}

func (p *sonomillPlugin) NowPlaying(req scrobbler.NowPlayingRequest) error {
	rememberActiveUser(req.Username)
	s := loadSettings()
	if !s.NowPlaying || s.EventURL == "" {
		return nil
	}
	ev := newEvent("playing_now", req.Username)
	ev.Payload = []listen{toListen(req.Track, 0, "")}
	ev.Playback = &playbackInfo{
		State:      "playing",
		PositionMs: int64(req.Position) * 1000,
		Timestamp:  nowUnix(),
		Progress:   progress(int64(req.Position)*1000, int64(req.Track.Duration*1000)),
	}
	if err := sendEvent(s, ev); err != nil {
		// Now-playing is best effort; a retry would arrive stale.
		logf(pdk.LogWarn, "now_playing for %s not delivered: %v", req.Username, err)
	}
	return nil
}

func (p *sonomillPlugin) Scrobble(req scrobbler.ScrobbleRequest) error {
	s := loadSettings()
	if !s.Scrobbles || s.EventURL == "" {
		return nil
	}
	ev := newEvent("single", req.Username)
	ev.Payload = []listen{toListen(req.Track, req.Timestamp, "")}
	if err := sendEvent(s, ev); err != nil {
		// Navidrome keeps plugin scrobbles in its retry buffer, so a Sonomill
		// restart does not lose plays.
		logf(pdk.LogWarn, "scrobble for %s will be retried: %v", req.Username, err)
		return scrobbler.ScrobblerErrorRetryLater
	}
	return nil
}

func (p *sonomillPlugin) PlaybackReport(req scrobbler.PlaybackReportRequest) error {
	rememberActiveUser(req.Username)
	s := loadSettings()
	if !s.Reports || s.EventURL == "" {
		return nil
	}
	ended := trackTransition(req, s.SkipPercent)

	ev := newEvent("playback_report", req.Username)
	ts := req.Timestamp
	if ts == 0 {
		ts = nowUnix()
	}
	ev.Payload = []listen{toListen(req.Track, 0, req.PlayerName)}
	ev.Playback = &playbackInfo{
		State:        req.State,
		PositionMs:   req.PositionMs,
		PlaybackRate: req.PlaybackRate,
		PlayerID:     req.PlayerId,
		PlayerName:   req.PlayerName,
		Timestamp:    ts,
		Progress:     progress(req.PositionMs, int64(req.Track.Duration*1000)),
	}
	ev.Ended = ended
	if err := sendEvent(s, ev); err != nil {
		logf(pdk.LogWarn, "playback_report (%s) for %s not delivered: %v", req.State, req.Username, err)
	}
	return nil
}

// ---------- Helpers shared with the similarity code ----------

// rememberActiveUser stores who played something last. Navidrome's
// similar-songs calls carry no username, so this is the best hint we have.
func rememberActiveUser(user string) {
	if user == "" {
		return
	}
	_ = cacheSet("active_user", user, sessionTTL)
}

func activeUser() string {
	v, ok, err := cacheGet("active_user")
	if err != nil || !ok {
		return ""
	}
	return v
}
