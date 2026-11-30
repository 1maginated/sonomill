// Sonomill bridge: a Navidrome (0.64+) plugin that forwards every player's
// plays, pauses, positions and skips to Sonomill, and (optionally) answers
// Navidrome's "similar songs" and "sonic similarity" requests from Sonomill.
//
// SPDX-License-Identifier: MIT
package main

import (
	"github.com/navidrome/navidrome/plugins/pdk/go/metadata"
	"github.com/navidrome/navidrome/plugins/pdk/go/scrobbler"
	"github.com/navidrome/navidrome/plugins/pdk/go/sonicsimilarity"
)

// PluginVersion is sent with every event so Sonomill can tell builds apart.
const PluginVersion = "0.1.0"

type sonomillPlugin struct{}

func init() {
	p := &sonomillPlugin{}
	scrobbler.Register(p)
	metadata.Register(p)
	sonicsimilarity.Register(p)
}

func main() {}
