# Lyrics transcription and lyrics as a similarity signal (roadmap 16, TODO-01)

Status: approved 9 Dec 2026. Owner picked approach A (Qwen3-ASR, Whisper fallback) "once that's the strongest model you can
find to run locally"; that check is in "Strongest local model" below.

## Why

About 40% of the library has no lyrics after LRCLIB (`lyrics-sync.py`) and lyrics.ovh (`lyrics-second.py`). Many of
those are YouTube-only songs, slowed or sped-up versions and small artists that no lyrics site has. The owner wants:

1. lyrics written for songs that have none, so players show words, and
2. the words used as one more "these songs belong together" signal in recommendations, Radio and the Daily mixes.

## Goals, non-goals, anti-goals

- Goal: a transcribed .lrc (synced when timing is good) or .txt for songs with singing and no lyrics anywhere.
- Goal: a lyrics vector per song (from real or transcribed lyrics) used by `recommend.py`/`brain.py` and `similar.py`.
- Goal: a measured answer to "does the lyrics signal improve picks?" before its weight goes above zero by default.
- Non-goal: replacing LRCLIB lyrics, fixing synced-lyrics lag (roadmap 13), karaoke word timing.
- Anti-goal: ever overwriting or editing lyrics a person wrote or a lyrics site supplied.
- Anti-goal: hallucinated words on instrumentals (Whisper writes "Thank you for watching" over phonk). A wrong lyric is
  worse than none.
- Anti-goal: a model download on an install that has not switched the extra on; anything that breaks CPU-only installs;
  laptop GPU work that overlaps the 01:30 cover job.

## Research (9 Dec 2026)

| Option | Licence | Songs with music | Runs on | Notes |
|---|---|---|---|---|
| Qwen3-ASR 1.7B / 0.6B (`qwen-asr` pip) | Apache-2.0 (code + weights) | Built for "singing voice, songs with BGM". WER 1.7B vs Whisper large-v3: M4Singer 5.98 vs 13.58, Opencpop 3.08 vs 9.52, Popcs 8.52 vs 13.77; whole English songs with music 14.60, Whisper "N/A" (no usable output) | GPU documented; CPU via transformers, GGUF (transcribe.cpp, CrispASR ~1x realtime on a 4-core Xeon for 0.6B), ONNX | 30 languages incl. en/ja/ko/es; Qwen3-ForcedAligner-0.6B (Apache-2.0) gives line timing |
| Whisper large-v3(-turbo) + Demucs vocal separation | MIT + MIT | Best open recipe in the literature: Jam-ALT 20.35% WER (Syed et al. 2025, large-v2 + Demucs mdx_extra + RMS VAD); separation helps little on Jam-ALT | CPU (faster-whisper int8) and GPU | We already ship stable-ts/openai-whisper for `lyrics-align`; hallucinates on instrumentals |
| VocalParse (Qwen3-ASR fine-tune) | Apache-2.0 code | Adds notes/BPM | CUDA only | Not needed for words |

Sources: github.com/QwenLM/Qwen3-ASR, arXiv 2601.21337, arXiv 2506.15514, github.com/antirez/qwen-asr,
huggingface.co/handy-computer/Qwen3-ASR-0.6B-gguf.

## Strongest local model (checked 9 Dec 2026, after the owner's pick)

- Full songs with music (Qwen3-ASR report, Table 7, the authors' own numbers on an unpublished set): Qwen3-ASR-1.7B
  14.60% (en) / 13.91% (zh); Whisper-large-v3 and Fun-ASR-MLT-Nano "N/A" (unusable); only Gemini-2.5-Pro (cloud,
  12.18% en) is better.
- Independent check on short clips (Edgren, KTH thesis, May 2026, Jam-ALT English): with Mel-RoFormer vocal isolation
  and RMS-VAD segmentation, HeartTranscriptor 19.69%, Qwen3-ASR-1.7B 20.47%, Voxtral-Small-24B 20.79%,
  Whisper-large-v3 22.32%. Without segmentation Whisper-large-v3 (22.49%) beats Qwen3-ASR-1.7B (28.74%); 0.6B is far
  behind (38.17%). Lesson: cut the song into sung phrases before transcribing, and use 1.7B, not 0.6B.
- HeartTranscriptor (Whisper fine-tune, 3 GB) is only 0.8 points better on clips, and its weights licence is
  contradictory (Apache-2.0 on the repo, CC-BY-NC-4.0 on the model card), so it is not shipped. Voxtral-Small is 24B.
- Verdict: Qwen3-ASR-1.7B is the strongest clearly licensed local model; Whisper large-v3 (MIT) is the fallback. Both run
  on phrase segments from an energy VAD, optionally on separated vocals (Demucs htdemucs, MIT). Both engines are run on
  the same 30 of the owner's songs before the default is final.

## Approaches

A. **Qwen3-ASR first, Whisper as fallback (recommended).** Best published accuracy on full songs with music, permissive
   licence, aligner for synced output. Cost: a new dependency (`qwen-asr`, about 1.2 GB for 0.6B weights) and CPU speed
   that must be measured on the server.
B. **Whisper only (via the stable-ts we already have) + optional Demucs.** No new model family; known CPU speed. Cost:
   clearly worse on songs with music and more hallucinations, so more transcriptions get rejected.
C. **Similarity only, no transcription.** Embed the lyrics we already have. Cheapest, but does nothing for the 40%.

## Design (approach A)

### 1. `lyrics-transcribe.py` (extra `lyrics_transcribe`, off by default)

- Candidates: audio with no lyrics sidecar, LRCLIB/lyrics-second already tried, not in `NO_WORDS` genres, not
  marked instrumental, 45 s to 12 min long. A song in the same songid family (slowed/sped/remix) that has lyrics gets
  those copied first by `lyrics-second.py` as today, so it is never transcribed.
- Engine: `engine` = `qwen` (default, Qwen3-ASR-1.7B) or `whisper` (large-v3 through the stable-ts already used by
  `lyrics-align`); `model` can pick the 0.6B for very slow CPUs. Audio is cut into sung phrases (energy VAD) first;
  `separate_vocals` (Demucs, off by default on CPU) isolates the voice. Models download only on the first run with the
  switch on.
- Quality gate (pure functions, unit tested): at least 25 words and 8 distinct words; repeated-line ratio below 0.6;
  known hallucination phrases rejected; words per minute between 15 and 350. Rejections are logged and not retried for
  90 days.
- Output, only when no sidecar exists (exclusive create): `.lrc` when the aligner timed at least 80% of lines, else
  `.txt`. Marked three ways:
  - LRC header tags `[re:Sonomill lyrics-transcribe]` and `[by:AI transcription]` (invisible in players);
  - a first visible line `(Lyrics transcribed by AI, may contain mistakes)` (setting `visible_note`, default on);
  - the ledger `lyrics-transcribed.tsv` (file, sha256 of what we wrote, engine, model, date).
- Real lyrics win: `lyrics-sync.py` and `lyrics-second.py` treat a sidecar that is in the ledger AND still has the
  same hash as "no lyrics", so a later LRCLIB hit replaces it (ours is moved to `<ai>/lyrics-transcribe/replaced/`).
  A transcription someone edited (hash changed) counts as human and is never touched again.
- `--undo` removes every transcription that is still unchanged.
- Budget and placement: nightly with `--budget` seconds; one song at a time at low priority; refuses to start while
  the pipeline lock is held. On the laptop/Worker: never inside the cover window (01:00-03:00 owner time) and only when
  the Worker reports free (existing `worker_rules` busy checks).

### 2. `lyrics-embed.py` + the signal

- Every song with lyrics (any source; the visible AI note and LRC stamps stripped) gets a text vector from
  Qwen3-Embedding-0.6B (Apache-2.0) through LM Studio's `/v1/embeddings` when it is loaded, else
  sentence-transformers on the CPU. Saved as `embed-cache/full-lyrics.npz` in the same format as the CLAP/MERT
  vectors, so `similar.build()` reads it unchanged.
- `similar.py --model lyrics|blend+lyrics`, and `recommend.py` adds `lyrics_weight * lyric_affinity` to the sound
  affinity for songs that have a lyrics vector (songs without one are not penalised: their lyric term is the sound
  term). Default `lyrics_weight` 0 until measured.
- `lyrics-eval.py`: replays the last 28 days of plays; for each day ranks the library with and without the lyric term
  and reports hit rate@50 and mean rank of the next day's played songs. The PR reports the numbers and the default
  weight is set from them.

### 3. Admin

- Settings > Extras switch "Transcribe lyrics" (and its engine/model/visible note), Library card "Lyrics: N from
  sites, N transcribed, N instrumental", and a list of transcriptions with Undo per song. Uses the existing extras
  and settings screens; any new UI goes through the web design skill and is checked at 375 px and desktop, light and
  dark.

## Left to the builder

Exact thresholds (tuned on 30 songs the owner knows), file names of state files, CPU thread count.
