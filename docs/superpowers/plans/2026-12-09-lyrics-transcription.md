# Lyrics transcription + lyrics similarity Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Transcribe lyrics for songs that have none (marked as AI, never over real lyrics) and use every song's lyrics as a
similarity signal, with every option editable in the Admin dashboard.

**Architecture:** Small pure modules (marking/ledger, settings, phrase cutting) under test; thin engine wrappers loaded only
when the extra is on; nightly CLI scripts in the existing scheduler; one Settings > Lyrics dashboard panel.

**Tech Stack:** Python 3 stdlib + numpy; optional `qwen-asr` (Qwen3-ASR-1.7B, Apache-2.0), `stable-ts` (Whisper, MIT),
`demucs` (MIT); LM Studio `/v1/embeddings` or `sentence-transformers` for Qwen3-Embedding-0.6B; vanilla JS dashboard.

**Spec:** `docs/superpowers/specs/2026-12-09-lyrics-transcription-design.md`

**Execution:** native (this session), one review pass with the code-review skill at the end.

## Global Constraints

- Extras `lyrics_transcribe` and `lyrics_similarity` are off by default; nothing downloads while off. CPU-only must work.
- Never write over, edit or delete a sidecar that is not an unchanged transcription of ours (`lyrics_marks.is_ours`).
- Visible note text: `(Lyrics transcribed by AI, may contain mistakes)`; hidden tags `[re:Sonomill lyrics-transcribe]`, `[by:AI transcription]`.
- No GPU job on the Worker/laptop inside `avoid_window` (default `01:00-03:00` owner time, the cover job).
- Raw colours only in token files; UI checked at 375 px and desktop, light and dark (web design skill).
- `lyrics_weight` default 0.0 until the eval shows a gain.

## Review Focus

- A song whose sidecar appears while it is being transcribed: `write_new` must not overwrite (exclusive create). Test in Task 1 (done).
- Instrumental tracks that still produce text: gate rejects and the song is not retried for `retry_days`. Test in Task 4.
- Config with junk values typed by an admin (`budget_s: "abc"`, unknown engine): save rejects with a message, load falls back to defaults. Test in Task 2.
- A song longer than `max_seconds` or a corrupt file: skipped with a reason, the run goes on. Test in Task 4.
- Lyrics vector cache when a sidecar changes (real lyrics replace ours): the vector is recomputed (keyed by text hash). Test in Task 5.

---

### Task 1: Marking, ledger, quality gate (DONE)
`lyrics_marks.py`, `tests/test_lyrics_marks.py`; lyrics-sync.py / lyrics-second.py let real lyrics replace ours
(`tests/test_lyrics_sync.py`, `tests/test_lyrics_second_marks.py`).

### Task 2: Settings block
**Files:** Create `lyrics_settings.py`, `tests/test_lyrics_settings.py`.
**Produces:** `DEFAULTS: dict`, `load(path=None) -> dict` (defaults merged with config.json `"lyrics"`; bad values -> default),
`validate(changes: dict) -> (dict clean, list errors)`, `save(changes, path=None) -> dict` (config_lock, backup, atomic),
`in_window(window: str, now: datetime) -> bool` ("HH:MM-HH:MM", may wrap midnight), `EDITABLE` (key -> kind/choices/range for the UI).
Defaults: engine `qwen`, qwen_model `Qwen/Qwen3-ASR-1.7B`, whisper_model `large-v3`, device `auto`, separate_vocals false,
visible_note true, min_seconds 45, max_seconds 720, budget_s 1800, retry_days 90, avoid_window `01:00-03:00`, weight 0.0,
embed_model `text-embedding-qwen3-embedding-0.6b`.
- [ ] Tests: defaults when block missing; junk values fall back; validate rejects unknown engine / budget out of 60..14400 / bad window; save keeps other config keys; in_window wraps midnight.
- [ ] Implement, run `python -m unittest tests.test_lyrics_settings`, commit.

### Task 3: Phrase cutting + engines
**Files:** Create `lyrics_asr.py`, `tests/test_lyrics_asr.py`.
**Produces:** `phrases(samples: np.ndarray, sr=16000, min_gap=0.6, max_len=28.0) -> [(start, end)]` (RMS energy VAD,
threshold relative to the song's own loudness, splits long phrases); `load_audio(path, sr=16000) -> np.ndarray` (ffmpeg);
`Engine` protocol `.transcribe(samples, sr, segments, language=None) -> [(start_seconds, text)]`; `QwenEngine`, `WhisperEngine`
(lazy imports, `available() -> (bool, why)`); `make_engine(settings) -> Engine` (qwen, else whisper fallback when qwen is not installed).
- [ ] Tests on synthetic audio: silence -> no phrases; two tone bursts -> two phrases with correct bounds (±0.1 s); a 70 s burst splits into ≤28 s pieces; make_engine falls back to whisper when qwen import fails (import patched).
- [ ] Implement, run, commit.

### Task 4: `lyrics-transcribe.py`
**Files:** Create `lyrics-transcribe.py`, `tests/test_lyrics_transcribe.py`; modify `schedule.default.json`, `run-digest.ps1`.
**Consumes:** Tasks 1-3. **Produces:** `candidates(music, ledger, state, settings, now) -> [Path]`; `transcribe_one(path, engine, settings, ledger) -> (status, note)`;
`main(argv=None, engine=None) -> int`; state `lyrics-transcribe.tsv` (time, file, status, note); `--undo`, `--dry-run`, `--limit`, `--budget`.
Skips: real lyrics, `NO_WORDS` titles/genres, lyrics-second "instrumental", rejected within retry_days, outside duration range.
- [ ] Tests (fake engine): writes marked .lrc; plain .txt when segments lack times; gate rejection recorded and not retried; switch off -> exit 0 and nothing written; avoid_window blocks when device is the Worker; --undo removes only unchanged ours; corrupt file skipped.
- [ ] Schedule step `lyrics-transcribe` (`when: extras.lyrics_transcribe`, soft, after lyrics-align), run-digest Invoke-Extra; test that the schedule names an existing script (existing test covers).
- [ ] Implement, run, commit.

### Task 5: Lyrics vectors + signal
**Files:** Create `lyrics-embed.py`, `tests/test_lyrics_embed.py`; modify `similar.py`, `recommend.py`, tests.
**Produces:** `embed-cache/full-lyrics.npz` (`ids`, `vecs`, `hashes`); `similar.py --model lyrics`; recommend adds
`weight * lyric_affinity` (affinity = same recipe as sound affinity, on lyrics vectors; songs without a vector get the sound term).
- [ ] Tests: only songs with words get vectors; changed text -> re-embedded; recommend with weight 0 gives identical scores; weight > 0 lifts a lyric neighbour of the seeds.
- [ ] Implement, run, commit.

### Task 6: Eval
**Files:** Create `lyrics-eval.py`, `tests/test_lyrics_eval.py`.
**Produces:** `evaluate(plays_by_day, sound, lyrics, weights=(0, .1, .2, .3), k=50) -> {weight: {"hit_rate", "mean_rank", "days"}}`.
- [ ] Test on a synthetic library where lyric neighbours predict the next day: weight > 0 improves hit rate; with random lyrics it does not.
- [ ] Implement, run, commit.

### Task 7: Settings > Lyrics panel
**Files:** Create `dashboard/panels/lyrics.py`, `dashboard/static/app/js/pages/lyrics.js`, `tests/test_lyrics_panel.py`; register page like `workersettings.js`.
Shows: both switches, every `EDITABLE` setting, counts (sites / transcribed / rejected / waiting), last 50 transcriptions with Undo.
Actions: `save {changes}` (asks first), `switch {name, on}`, `undo {file}` (only unchanged ours).
- [ ] Tests: get() shape; save rejects junk; undo refuses a human file.
- [ ] Build with the web design skill; screenshots 375 px + desktop, light + dark into `/mnt/project-files/build/lyrics-transcribe/`.
- [ ] Commit.

### Task 8: Measure, docs, PR
- [ ] Owner's machines: both engines on 30 songs (speed + spot-check), eval on real plays; set defaults from the numbers.
- [ ] `docs/LYRICS.md`, CHANGELOG, ROADMAP item 16, INSTALL extras list.
- [ ] code-review skill on the branch, full `python -m unittest discover -s tests`, PR.
