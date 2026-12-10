# Slowed and sped-up versions

Many songs in a YouTube library are edits of another song: slowed (often with reverb), sped up, or nightcore. Sonomill
marks them with one of three values in the Genre field, so every player (AmpSonic, Feishin, Navidrome's web player)
can show and filter them, and so each listener can choose how many of them land in their daily mixes.

Owner decisions (9 Dec 2026, roadmap item 15):

| Question | Decision |
|---|---|
| Tag names | **Slowed**, **Sped Up**, **Nightcore**. Old "Slowed + Reverb" values become Slowed. |
| Who decides | The song title. Where the title says nothing, an old AI value is removed (owner, 10 Dec, after the preview). |
| Speed tiers | Not in the Genre field. songid.py keeps them for song matching (`TIER_BANDS`). |
| Mixes | An admin default (mixed in, fewer, none) that each listener can change. Optional "Daily - Slowed" mix. |

## How a song is tagged

`tempo_tags.py` runs every night (`schedule.default.json`, step `tempo-tags`, before `activity-tags`). For each song:

1. The title and artist go through `songid.parse()`, the rules song matching uses: "slowed", "ultra/super slowed",
   "daycore" mean Slowed; "sped up", "speed up" mean Sped Up; "nightcore" means Nightcore. A few extra spellings count
   only inside brackets or after " - ": "(slow + reverb)", "- Slower & Harder". "Slow Dancing in the Dark" is not tagged.
2. If the title says nothing, any tempo value already in the file (an AI genre guess) is removed. The preview on the
   original server showed these were mostly wrong (gospel songs tagged Slowed). `"title_only": false` keeps them,
   renamed, instead. Spaced-out ("s l o w e d") and small-capital titles are read too; "YOU'RE TOO SLOW" is not tagged.
3. The file then carries at most one of the three values. Every other Genre value stays where it was.

While tagging is on, `genre-tagger.py` writes none of these values itself and keeps the file's own.

Safety:

- `python tempo_tags.py` is a dry run; the nightly step adds `--apply`.
- Every change goes to `tempo/changes.jsonl` with the Genre list before and after.
- `python tempo_tags.py --undo` (or "Put back the old values" in the Admin tab, which also turns tagging off) restores
  the "before" lists on files that still have what the tool wrote. A file changed by hand since is left alone.
- Turning tagging off leaves every file as it is.

## Mixes

| Choice | What a mix gets |
|---|---|
| Mixed in | Edits are drawn like any other song (the default, and how it worked before). |
| Fewer | All other songs plus enough edits to make about `fewer_share` (25%) of the mix. |
| None | No edits in genre, mood, Wild Card and Radio mixes. Tempo Warp and "Daily - Slowed" still play them. |

The admin default is in Library > Activity tags > "Slowed and sped-up versions". A listener changes it for their own
mixes on the listener page under You > Preferences (`listener-prefs.json` "tempo_in_mixes" in their state folder).

## Settings

`config.json`:

```json
"tempo_tags": {"enabled": true, "names": {"slowed": "Slowed", "sped": "Sped Up", "nightcore": "Nightcore"},
               "mixes": "mixed", "fewer_share": 0.25, "own_mix": false, "title_only": true}
```

Every field is editable in the Admin tab. A name may not be the same as an activity tag.

## Speed tiers

How much a song is slowed (light, heavy, extreme) comes from measuring it against the original (`speed-tiers.py`,
`songid.py --tiers`, the weekly `tempo-tiers` job). On the original server only 59 of 938 edits had a tier on
9 Dec 2026, so tiers stay internal for now and only help song matching.
