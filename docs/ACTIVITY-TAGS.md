# Activity tags

An activity tag is a context label such as **Gym**, **Study**, **Run** or **Sleep**. It says when a song fits, not what
style it is. Sonomill used to have one built in (Gym, trained on the original owner's YouTube Gym playlist). From
9 Dec 2026 nothing like that ships: admins make their own tags for the whole server.

Owner decisions (9 Dec 2026, roadmap item 12):

| Question | Decision |
|---|---|
| Who makes tags | Admins, for the whole server. |
| How a song gets a tag | Sonomill learns it: link a playlist or pick about 10 seed songs, and a classifier finds songs that sound alike. |
| Where the tag lives | In the MP3 Genre field, next to the real genres, so every player can filter on it. |
| Defaults | None. A fresh install has no tags and no personal mixes. |

## What works now (this PR)

Tags are listed in `config.json`:

```json
"activity_tags": [
  {"name": "Gym",   "energy": "high", "mix": true},
  {"name": "Study", "energy": "low"}
]
```

| Field | Meaning |
|---|---|
| `name` | The value written in the Genre field. Letters, digits, spaces and `& + ' . -`, up to 40 characters. |
| `energy` | `high` keeps the tag out of the Steady and Calm mixes and the Wind Down and Focus smart playlists, and adds it to Hype Mode. `low` and `any` change nothing yet. |
| `mix` | `true` gives the tag its own `Daily - <name>` mix. A `high` tag's mix plays warm-up, peak, ease-off. |
| `count`, `cooldown` | Size of that mix (default 40) and how many days a song rests after it played there (default 4). |

`daily-mixes.py` (through `mixplan.py`) treats every tag as a context, never as a genre: tags are left out when it
ranks a listener's top genres for the automatic genre mixes, and out of the "Genre Blends" and "Off the Beaten Path"
themes.

Today only Gym can be learned (genre-tagger.py + gym-classify.py, from a playlist of 50+ songs or 8+ seed songs). Other
tags work in the mixes once songs carry them, for example when an admin adds the value by hand.

## Next step: learning any tag (follow-up PR)

1. **Config.** Each tag gets a `source`: `{"playlist": "<YouTube, SoundCloud or Navidrome playlist>"}` or
   `{"seeds": ["<song id>", ...]}`, plus `threshold` (default 0.50, the Gym value).
2. **Classifier.** `gym-classify.py` becomes `activity-classify.py --tag <name>`: the same logistic regression on the
   CLAP + MERT vectors, positives from the source, out-of-fold probabilities, one file per tag
   (`activity/<tag>-clf.json`). It needs 50 playlist songs or 8 seeds before it may add the tag to other songs; below that
   only the source songs get it (today's Gym rule).
3. **Writer.** `genre-tagger.py` adds or removes only the configured tag values in the Genre field, never anything
   else, and keeps the original verdict file so a removed tag can be undone.
4. **Admin UI.** Admin > Library > Activity tags: add a tag, link a playlist or pick seeds, see how many songs it would
   get at the current threshold, delete with an undo toast. Built with a web design skill and checked at 375 px and
   desktop, light and dark.
5. **Gym on the original server** becomes one row: `{"name": "Gym", "energy": "high", "mix": true,
   "source": {"playlist": "<their Gym playlist>"}}`.

Open question for that PR: on the original server Gym is on 1,275 of 2,698 songs (47%) and on nearly every phonk and
funk song, so it hardly separates anything. A by-ear check of the threshold is worth doing before the classifier is
generalised.
