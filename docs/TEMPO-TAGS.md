# Slowed and sped-up versions

Many songs in a YouTube library are edits of another song: slowed (often with reverb), sped up, or nightcore. Sonomill
marks them with one of three values in the Genre field, so every player (AmpSonic, Feishin, Navidrome's web player)
can show and filter them, and so each listener can choose how many of them land in their daily mixes.

Owner decisions (9 Dec 2026, roadmap item 15):

| Question | Decision |
|---|---|
| Tag names | **Slowed**, **Sped Up**, **Nightcore**. Old "Slowed + Reverb" values become Slowed. |
| Who decides | The song title. Where the title says nothing, an old AI value is removed (owner, 10 Dec, after the preview). |
| Speed tiers | In the Genre field next to the family value, such as **Slowed** and **Slowed (Heavy)** (owner, 11 Dec). Measured, never read from the title. |
| Mixes | An admin default (mixed in, fewer, none) that each listener can change. Optional "Daily - Slowed" mix. |

## How a song is tagged

`tempo_tags.py` runs every night (`schedule.default.json`, step `tempo-tags`, before `activity-tags`). For each song:

1. The title and artist go through `songid.parse()`, the rules song matching uses: "slowed", "ultra/super slowed",
   "daycore" mean Slowed; "sped up", "speed up" mean Sped Up; "nightcore" means Nightcore. A few extra spellings count
   only inside brackets or after " - ": "(slow + reverb)", "- Slower & Harder". "Slow Dancing in the Dark" is not tagged.
2. If the title says nothing, any tempo value already in the file (an AI genre guess) is removed. The preview on the
   original server showed these were mostly wrong (gospel songs tagged Slowed). `"title_only": false` keeps them,
   renamed, instead. Spaced-out ("s l o w e d") and small-capital titles are read too; "YOU'RE TOO SLOW" is not tagged.
3. The file then carries at most one of the three values, plus its measured tier when there is one (see Speed tiers).
   Every other Genre value stays where it was.

While tagging is on, `genre-tagger.py` writes none of these values itself and keeps the file's own.

Safety:

- `sonomill script tempo_tags.py` is a dry run; the nightly step adds `--apply`.
- On a server that runs Windows scheduled tasks instead of the built-in scheduler, `run-digest.ps1` runs
  `tempo_tags.py --nightly`: a dry run (the preview in the Admin tab) until you write once by hand with
  `python -m sonomill.audio.tempo_tags --apply`, then a normal write every night. The weekly speed measuring has its own task there,
  `contrib\windows\Register-TempoTiersTask.ps1`.
- Every change goes to `tempo/changes.jsonl` with the Genre list before and after.
- `sonomill script tempo_tags.py --undo` (or "Put back the old values" in the Admin tab, which also turns tagging off) restores
  the "before" lists on files that still have what the tool wrote. A file changed by hand since is left alone.
- Turning tagging off leaves every file as it is.

## Mixes

| Choice | What a mix gets |
|---|---|
| Mixed in | Edits are drawn like any other song (the default, and how it worked before). |
| Fewer | All other songs plus enough edits to make about `fewer_share` (25%) of the mix. |
| None | No edits in genre, mood, Wild Card and Radio mixes. Tempo Warp and "Daily - Slowed" still play them. |

The admin default is in Library > Overview > "Slowed and sped-up versions" > Options. A listener changes it for their own
mixes on the listener page under You > Preferences (`listener-prefs.json` "tempo_in_mixes" in their state folder).

## Settings

`config.json`:

```json
"tempo_tags": {"enabled": true, "names": {"slowed": "Slowed", "sped": "Sped Up", "nightcore": "Nightcore"},
               "mixes": "mixed", "fewer_share": 0.25, "own_mix": false, "title_only": true, "tiers": true}
```

Every field is editable in the Admin tab. A name may not be the same as an activity tag.

## Speed tiers

How much a song is slowed or sped up comes from measuring it, never from the title: one uploader's "ultra slowed"
is another's "slowed". The weekly `tempo-tiers` job (`speed-tiers.py`, then `songid.py --tiers`) writes
`digest/song-tiers.json`. An audio measurement against the original (`speed-tiers.jsonl`) wins over an estimate from
song lengths.

| Speed against the original | Tier value |
|---|---|
| 0.86 to 0.97 | Slowed (Light) |
| 0.76 to 0.86 | Slowed (Heavy) |
| below 0.76 | Slowed (Extreme) |
| 1.03 to 1.15 | Sped Up (Light) or Nightcore (Light) |
| 1.15 and up | Sped Up (Heavy) or Nightcore (Heavy) |

The nightly run adds the tier next to the family value, so a heavily slowed song carries both "Slowed" and
"Slowed (Heavy)" and players can filter on either. A song not measured yet, or measured at normal speed, gets only the
family value. A tier name follows a renamed family ("Slow (Heavy)"). `"tiers": false` (or the Admin checkbox) keeps
tiers out and removes the ones already written. Undo puts them back like any other change.

On the original server only 59 of 938 edits had a measurement on 9 Dec 2026, because most originals are not in the
library. So the weekly job also runs `speed-tiers.py --previews`: for a song whose original is not in the library it
searches Deezer, then iTunes, for the original by its title words, downloads the original's 30-second preview clip to
a temporary folder, measures the song against it and deletes the clip. Only the measurement is kept
(`speed-tiers.jsonl`, original `preview:deezer:<id>`), and it counts only when the match is confident. A song with no
clip found is tried again after 30 days. Library pairs go first; previews use what is left of the 20-minute budget.

What leaves the server: the title words (as the length search already sent) and a download of the clip from Deezer's
or Apple's own media servers. To stop it, remove `--previews` from the `speed-tiers` step in your schedule.
