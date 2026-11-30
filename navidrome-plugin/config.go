// SPDX-License-Identifier: MIT
package main

import (
	"strconv"
	"strings"

	"github.com/navidrome/navidrome/plugins/pdk/go/pdk"
)

// Config keys (set in Navidrome's Plugins page or with `navidrome plugin edit`).
const (
	cfgEventURL        = "event_url"              // where play events are POSTed (required)
	cfgAuthToken       = "auth_token"             // optional, sent as "Authorization: Token <value>"
	cfgSendNowPlaying  = "send_now_playing"       // default true
	cfgSendScrobbles   = "send_scrobbles"         // default true
	cfgSendReports     = "send_playback_reports"  // default true
	cfgSkipPercent     = "skip_threshold_percent" // default 50: leaving a track before this share counts as a skip
	cfgSimilarURL      = "similar_url"            // optional: Sonomill endpoint for similar songs
	cfgTimeoutMs       = "timeout_ms"             // default 3000
	defaultTimeoutMs   = 3000
	defaultSkipPercent = 50
)

type settings struct {
	EventURL    string
	AuthToken   string
	NowPlaying  bool
	Scrobbles   bool
	Reports     bool
	SkipPercent int
	SimilarURL  string
	TimeoutMs   int32
}

// configReader lets tests swap the Navidrome config lookup.
var configReader = pdk.GetConfig

func loadSettings() settings {
	return settings{
		EventURL:    strings.TrimSpace(cfgString(cfgEventURL)),
		AuthToken:   strings.TrimSpace(cfgString(cfgAuthToken)),
		NowPlaying:  cfgBool(cfgSendNowPlaying, true),
		Scrobbles:   cfgBool(cfgSendScrobbles, true),
		Reports:     cfgBool(cfgSendReports, true),
		SkipPercent: clamp(cfgInt(cfgSkipPercent, defaultSkipPercent), 1, 100),
		SimilarURL:  strings.TrimSpace(cfgString(cfgSimilarURL)),
		TimeoutMs:   int32(clamp(cfgInt(cfgTimeoutMs, defaultTimeoutMs), 200, 10000)),
	}
}

func cfgString(key string) string {
	v, _ := configReader(key)
	return v
}

func cfgBool(key string, def bool) bool {
	v, ok := configReader(key)
	if !ok {
		return def
	}
	switch strings.ToLower(strings.TrimSpace(v)) {
	case "true", "1", "yes", "on":
		return true
	case "false", "0", "no", "off":
		return false
	}
	return def
}

func cfgInt(key string, def int) int {
	v, ok := configReader(key)
	if !ok {
		return def
	}
	// JSON numbers may arrive as "50" or "50.0".
	if f, err := strconv.ParseFloat(strings.TrimSpace(v), 64); err == nil {
		return int(f)
	}
	return def
}

func clamp(v, lo, hi int) int {
	if v < lo {
		return lo
	}
	if v > hi {
		return hi
	}
	return v
}
