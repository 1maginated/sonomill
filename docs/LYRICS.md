# Lyrics: AI transcription and lyrics in recommendations

Two optional extras, both off on a new install, both set in the Admin dashboard under **Settings > Lyrics**
(`#/settings/lyrics`). Nothing downloads until a switch is on.

## 1. Write lyrics for songs that have none (`"extras": {"lyrics_transcribe": true}`)

Each night after the normal lyrics steps (LRCLIB, the second lyrics source, lyrics timing), `sonomill.lyrics.transcribe` (the `lyrics-transcribe` step) takes
songs that still have no lyrics file and writes words from the singing itself.

- **Engine.** Qwen3-ASR 1.7B (Apache-2.0, `pip install qwen-asr`) is the default: it was the strongest open model on
  full songs with music in our research (about 14 to 20 % word errors, where Whisper large-v3 is around 22 %). Whisper
  large-v3 through stable-ts (MIT, `pip install stable-ts`) is the fallback and is used when Qwen3-ASR is not installed.
  The 0.6B Qwen model is faster on slow processors but makes about twice the mistakes.
- **Where it runs.** On the Sonomill server, on the processor or an NVIDIA GPU (Automatic picks the GPU when there is
  one). GPU runs keep out of the quiet hours (default 01:00-03:00, this computer's time) so they never overlap the
  nightly cover job. A processor-only install works, just slower: the nightly time budget (30 minutes by default)
  decides how many songs one night does.
- **Voice separation** (Demucs, MIT, `pip install demucs`) is optional: better words on loud songs, several times slower.
- **Quality gate.** A result is thrown away, and the song left without lyrics, when it has fewer than 25 words or 8
  different words, is mostly one repeated line, is filler such as "music" or "thank you", or has an impossible speed.
  Rejected songs are tried again after 90 days. Instrumentals are skipped this way.
- **A broken engine is not the songs' fault.** When three songs in a row fail (no GPU memory, a model download cut
  off, ffmpeg missing), the run stops and records nothing, so those songs are tried again the next night. GPU runs also
  stop as soon as the quiet hours begin.

### Its own Python (recommended for Qwen3-ASR)

`qwen-asr` needs exactly transformers 4.57.6, while `sentence-transformers` 6 (lyrics vectors without LM Studio) needs
transformers 5. Installed in the same Python, one of them stops working. So give transcription its own Python: when a
`lyrics-venv` folder exists in the AI folder, `sonomill.lyrics.transcribe` runs itself again inside it.

```
python -m venv <AI folder>/lyrics-venv
<AI folder>/lyrics-venv/Scripts/pip install qwen-asr stable-ts mutagen psutil     # bin/pip on Linux and macOS
```

Add `demucs` there too for voice separation. With no venv, Qwen3-ASR that installed but fails to load is skipped and
Whisper is used instead.

### How AI lyrics are marked, and why they never overwrite real ones

- Every file gets hidden tags `[re:Sonomill lyrics-transcribe]` and `[by:AI transcription]`, and by default a visible first
  line: "(Lyrics transcribed by AI, may contain mistakes)".
- Each file written is listed with its checksum in `lyrics-transcribed.tsv`. A file counts as ours only while it is
  unchanged. **Once anyone edits it, it is treated as human lyrics** and never touched again.
- Real lyrics always win: when LRCLIB or the second source later finds lyrics for the song, the AI file is set aside in
  the AI folder (`lyrics-transcribe/replaced`) and the real one takes its place. Lyrics timing never shifts AI files, and
  the second lyrics source never copies them to other versions of the song.
- A song that already has any lyrics file is never transcribed.
- **Undo:** the Remove button next to a song in Settings > Lyrics removes one; `python -m sonomill.lyrics.transcribe --undo`
  removes every AI file that is still unchanged. Files are moved to `lyrics-transcribe/undone` in the AI folder, not
  deleted, and the song is marked `removed` so it is never transcribed again (real lyrics can still arrive).

## 2. Lyrics in recommendations (`"extras": {"lyrics_similarity": true}`)

`sonomill.lyrics.embed` (the `lyrics-embed` step) turns every song's lyrics (real or AI) into a vector for what the words are about, with
Qwen3-Embedding 0.6B through your LM Studio, or `sentence-transformers` on the server when LM Studio is not there. Only
changed lyrics are redone each night; the vectors live in `embed-cache/full-lyrics.npz` next to the sound vectors.

- `recommend.py` blends lyric similarity into sound similarity with the **share** set in Settings > Lyrics (0 to 0.6).
  It ships at **0**: the vectors are made but not used until you choose a share. Songs without lyrics are never pushed
  down, they simply keep their sound score.
- `python -m sonomill.discovery.similar --model lyrics "<song>"` lists songs whose words are closest.
- `python -m sonomill.lyrics.evaluate` measures it on your own listening: for each of the last 28 days it ranks your library from the
  days before and checks how many of the next day's songs land in the top 50, for several shares. Raise the share only
  if it beats 0.

## Settings

All of these are in Settings > Lyrics and stored in `config.json` under `"lyrics"` (switches under `"extras"`). Only
values that differ from the default are written; the old file is kept as `config.json.bak-lyrics-<time>`.

| Setting | Default | Meaning |
| --- | --- | --- |
| engine | qwen | qwen or whisper |
| qwen_model / whisper_model | Qwen/Qwen3-ASR-1.7B / large-v3 | model names |
| device | auto | auto, cpu or cuda |
| separate_vocals | off | Demucs before transcription |
| visible_note | on | the "transcribed by AI" first line |
| min_seconds / max_seconds | 45 / 720 | songs outside this length are skipped |
| budget_s | 1800 | time per night, at most 2100 (the nightly step stops after 40 minutes) |
| retry_days | 90 | before a rejected song is tried again |
| avoid_window | 01:00-03:00 | GPU quiet hours; empty = any time |
| weight | 0 | lyrics share in recommendations |
| embed_model | text-embedding-qwen3-embedding-0.6b | LM Studio embedding model; changing it redoes every vector |
