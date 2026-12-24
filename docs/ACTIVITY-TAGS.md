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

`sonomill/mixes/daily.py` (through `plan.py`) treats every tag as a context, never as a genre: tags are left out when it
ranks a listener's top genres for the automatic genre mixes, and out of the "Genre Blends" and "Off the Beaten Path"
themes.

Today only Gym can be learned (genre-tagger.py + gym-classify.py, from a playlist of 50+ songs or 8+ seed songs). Other
tags work in the mixes once songs carry them, for example when an admin adds the value by hand.

## Learning any tag (second PR, 9 Dec 2026)

1. **Config.** A tag row may have a `source`: `{"playlist": "<Navidrome playlist name>", "seeds": ["<song id>", ...]}`
   (either or both; the owner can also add `"ids_file"`, a text file of song ids on the server), plus `threshold`
   (default 0.50, the Gym value) and `max_share` (default 0.25 of the library).
2. **Classifier.** (Needs sound data, a switch in Settings > AI and Worker: until it is there only the examples get the tag. New installs have the CLAP vectors, not MERT's.) `activity_tags.py`: logistic regression (numpy, CPU) on the same CLAP + MERT vectors Radio uses,
   the source songs as positives, out-of-fold probabilities. With fewer than 8 example songs only the examples get the
   tag. A tag never covers more than `max_share` of the library: the threshold rises until it fits, and the run says so.
3. **Writer.** It adds or removes only its own tag value in the Genre field and removes only values it added itself
   (`activity/state.json`). Every change goes to `activity/changes.jsonl`. Deleting a tag takes its values off on the
   next run; tags typed by hand stay. It runs nightly (`schedule.default.json`, after the taste step) and shares
   `genre-tagger.lock` with the genre tagger.
   An automation (Settings > System > Schedule) can give a tag to new songs as they arrive. Those songs always carry it (`by_rule`
   in `activity/state.json`), are not examples to learn from, and lose it with "Take the tag off" on the rule.
4. **Admin UI.** Library > Activity tags (`dashboard/panels/activity.py`, `pages/activitytags.js`): each tag shows how
   much of the library carries it, with a tick at its limit, and what the last run and the last preview did. Admins add
   a tag, pick a Navidrome playlist and search for seed songs, set energy and a daily mix, and fine-tune strictness and
   the limit. Delete asks first and offers Undo. "Preview changes" starts a dry run that changes no files.
5. **Gym.** While the Gym row has no `source`, `genre-tagger.py` keeps managing Gym as before. Give Gym a playlist or
   seed songs and `activity_tags.py` takes over: the genre tagger then keeps each file's Gym value as it is.

Still open: on the original server Gym is on 1,275 of 2,698 songs (47%) and on nearly every phonk and funk song, so it
hardly separates anything. When Gym moves to a source, its 25% limit trims it; a by-ear check of what stays is worth
doing first.
