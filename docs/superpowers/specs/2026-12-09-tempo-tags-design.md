# Slowed / sped-up tag ("tempo tags") design

Roadmap item 15 (TODO-02). Approved by the owner on 9 Dec 2026 in the thread "Add a slowed songs tag".

## Why

Slowed, sped-up and nightcore edits are a large part of the library (owner's server, 9 Dec: 858 slowed, 66 sped up,
14 nightcore of 2,698 songs by title). Listeners want to see at a glance that a song is an edit, filter on it in any
player, and choose how many edits land in their daily mixes. Today the only marker is the AI genre tagger's guess
("Slowed + Reverb" on 713 songs), which misses 179 songs whose titles say slowed and calls 19 slowed songs Nightcore.

## Owner decisions (9 Dec 2026)

| Question | Decision |
|---|---|
| Tag names | **Slowed**, **Sped Up**, **Nightcore**. Existing "Slowed + Reverb" values are renamed to Slowed. |
| Who decides | The title (songid.parse plus a few extra spellings). The AI genre tagger stops writing these values. Where the title says nothing, an existing AI value is kept (renamed). Every change is logged and can be undone. |
| Speed tiers | Not in the Genre field (879 of 938 edits have no tier yet). Tiers stay internal; the weekly tier job also refreshes the length-based estimates. |
| Mixes | One admin default: **mixed in** (today's behaviour, the default), **fewer** (about 25% of a mix at most) or **none**. Each listener can override it on their listener page. Optional "Daily - Slowed" mix (off by default). |
| Settings | Every option is editable in the Admin dashboard (owner, 9 Dec). |

## Approaches considered

1. **Title-driven writer (picked).** A small nightly step reads each song's title, decides the family, and owns the
   tempo values in the Genre field. Deterministic, CPU-only, seconds per run, testable.
2. **Fix the AI genre tagger's prompt.** Cheaper to write, but stays a guess, needs the AI switch, and cannot fix the
   2,000+ songs it has already tagged without re-running the model.
3. **Audio measurement (speed-match.py) for every song.** Most accurate, but needs the original in the library; most
   edits have none, so it cannot cover the library. Kept for tiers only.

No free tool detects slowed edits (beets' BPM plugins and Chromaprint do BPM or exact matches only; researched 9 Dec).

## Design

- `tempo_tags.py` (new): `config.json "tempo_tags"` block, family detection, plan, Genre writer, preview/last-run
  reports, `tempo/state.json` + `tempo/changes.jsonl` (undo log, `--undo` restores the logged "before" values).
  Holds `genre-tagger.lock`. Dry run unless `--apply`. Switch off = the step does nothing (files keep their values).
- Final family = title family if any, else the family of an existing tempo value (AI verdict kept), else none. The
  file then carries exactly one tempo value (the configured name) and none of the others ("Slowed + Reverb",
  "Slowed", "Sped Up", "Nightcore"). Every other Genre value is kept in order.
- `mixplan.py`: `tempo_settings(cfg)`, `tempo_mode(settings, listener_pref)`, `thin_pool(pool, tagged, mode, share,
  seed)`, Tempo Warp/EDIT_STYLES know the new names, optional own mix.
- `daily-mixes.py`: thins genre, mood, Wild Card (except themes built from tempo values) and Radio by the listener's
  mode. Owner and listeners both read `listener-prefs.json` "tempo_in_mixes".
- `genre-tagger.py`: while tempo tags are on, drops tempo values from its own output and keeps the file's tempo value.
- Admin: Library > Activity tags gets a "Slowed and sped-up versions" card (switch, three names, default in mixes,
  own mix, preview). Listener page Preferences gets "Slowed and sped-up versions in my mixes".
- Schedule: nightly `tempo-tags --apply` before `activity-tags`; weekly `tempo-tiers` job also runs
  `songid.py --tiers --new-only`.

## Non-goals

Tier values in tags; per-listener tag names; changing songid matching rules; recommendations other than the daily
mixes and Radio (curator lists keep their own rules for now).
