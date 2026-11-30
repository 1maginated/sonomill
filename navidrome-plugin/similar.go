// SPDX-License-Identifier: MIT
package main

import (
	"encoding/json"
	"fmt"

	"github.com/navidrome/navidrome/plugins/pdk/go/metadata"
	"github.com/navidrome/navidrome/plugins/pdk/go/pdk"
	"github.com/navidrome/navidrome/plugins/pdk/go/sonicsimilarity"
	"github.com/navidrome/navidrome/plugins/pdk/go/types"
)

// What we POST to similar_url. "seed" is whatever Navidrome gave us; for
// tracks its "id" is the Navidrome song ID, which Sonomill can look up directly.
type similarRequest struct {
	Kind     string         `json:"kind"` // track | album | artist | sonic_similar | sonic_path
	Count    int32          `json:"count"`
	UserHint string         `json:"user_hint,omitempty"`
	Seed     types.SongRef  `json:"seed"`
	End      *types.SongRef `json:"end,omitempty"` // sonic_path only
	Source   string         `json:"source"`
}

// What Sonomill answers. Each song needs at least an "id" (Navidrome song ID,
// best: exact match) or "name" + "artist" (Navidrome then matches by tags).
type similarResponse struct {
	Songs []scoredSong `json:"songs"`
}

type scoredSong struct {
	types.SongRef
	Similarity float64 `json:"similarity,omitempty"`
}

func askSonomill(req similarRequest) ([]scoredSong, error) {
	s := loadSettings()
	if s.SimilarURL == "" {
		return nil, nil // not configured: let the next agent answer
	}
	req.UserHint = activeUser()
	req.Source = sourceName
	b, _ := json.Marshal(req)
	resp, err := httpSend(hostRequest(s, b))
	if err != nil {
		return nil, err
	}
	if resp.StatusCode == 404 || resp.StatusCode == 204 {
		return nil, nil
	}
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		return nil, fmt.Errorf("sonomill similar answered HTTP %d", resp.StatusCode)
	}
	var out similarResponse
	if err := json.Unmarshal(resp.Body, &out); err != nil {
		return nil, fmt.Errorf("bad similar response: %w", err)
	}
	if req.Count > 0 && int32(len(out.Songs)) > req.Count {
		out.Songs = out.Songs[:req.Count]
	}
	return out.Songs, nil
}

func plainSongs(in []scoredSong) []types.SongRef {
	out := make([]types.SongRef, 0, len(in))
	for _, s := range in {
		out = append(out, s.SongRef)
	}
	return out
}

// similarResult turns a Sonomill answer into Navidrome's response. An empty
// answer returns nil so Navidrome falls through to the next agent (Last.fm etc).
func similarResult(kind string, songs []scoredSong, err error) (*metadata.SimilarSongsResponse, error) {
	if err != nil {
		logf(pdk.LogWarn, "similar songs (%s) from Sonomill failed: %v", kind, err)
		return nil, err
	}
	if len(songs) == 0 {
		return nil, nil
	}
	return &metadata.SimilarSongsResponse{Songs: plainSongs(songs)}, nil
}

// ---------- MetadataAgent: getSimilarSongs / Instant Mix / AutoPlay ----------

func (p *sonomillPlugin) GetSimilarSongsByTrack(in metadata.SimilarSongsByTrackRequest) (*metadata.SimilarSongsResponse, error) {
	songs, err := askSonomill(similarRequest{Kind: "track", Count: in.Count,
		Seed: types.SongRef{ID: in.ID, Name: in.Name, Artist: in.Artist, MBID: in.MBID}})
	return similarResult("track", songs, err)
}

func (p *sonomillPlugin) GetSimilarSongsByAlbum(in metadata.SimilarSongsByAlbumRequest) (*metadata.SimilarSongsResponse, error) {
	songs, err := askSonomill(similarRequest{Kind: "album", Count: in.Count,
		Seed: types.SongRef{Album: in.Name, Artist: in.Artist, AlbumMBID: in.MBID, ID: in.ID}})
	return similarResult("album", songs, err)
}

func (p *sonomillPlugin) GetSimilarSongsByArtist(in metadata.SimilarSongsByArtistRequest) (*metadata.SimilarSongsResponse, error) {
	songs, err := askSonomill(similarRequest{Kind: "artist", Count: in.Count,
		Seed: types.SongRef{Artist: in.Name, ArtistMBID: in.MBID, ID: in.ID}})
	return similarResult("artist", songs, err)
}

// ---------- SonicSimilarity: getSonicSimilarTracks / findSonicPath ("Song Path") ----------

func sonicResult(kind string, songs []scoredSong, err error) (sonicsimilarity.SonicSimilarityResponse, error) {
	if err != nil {
		logf(pdk.LogWarn, "sonic %s from Sonomill failed: %v", kind, err)
		return sonicsimilarity.SonicSimilarityResponse{}, err
	}
	out := sonicsimilarity.SonicSimilarityResponse{Matches: make([]sonicsimilarity.SonicMatch, 0, len(songs))}
	for i, s := range songs {
		sim := s.Similarity
		if sim <= 0 || sim > 1 {
			// No score given: keep Sonomill's order with a falling score.
			sim = 1 - float64(i)/float64(len(songs)+1)
		}
		out.Matches = append(out.Matches, sonicsimilarity.SonicMatch{Song: s.SongRef, Similarity: sim})
	}
	return out, nil
}

func (p *sonomillPlugin) GetSonicSimilarTracks(in sonicsimilarity.GetSonicSimilarTracksRequest) (sonicsimilarity.SonicSimilarityResponse, error) {
	songs, err := askSonomill(similarRequest{Kind: "sonic_similar", Count: in.Count, Seed: in.Song})
	return sonicResult("similar", songs, err)
}

func (p *sonomillPlugin) FindSonicPath(in sonicsimilarity.FindSonicPathRequest) (sonicsimilarity.SonicSimilarityResponse, error) {
	end := in.EndSong
	songs, err := askSonomill(similarRequest{Kind: "sonic_path", Count: in.Count, Seed: in.StartSong, End: &end})
	return sonicResult("path", songs, err)
}
