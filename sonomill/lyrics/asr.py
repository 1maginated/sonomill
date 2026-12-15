r"""sonomill/lyrics/asr.py, was lyrics_asr.py - turn a song's audio into timed lyric lines (roadmap 16, 9 Dec 2026). Used by lyrics-transcribe.py.

Steps:
  1. load_audio(): ffmpeg decodes any file to 16 kHz mono floats.
  2. separate_vocals() (optional, setting "separate_vocals"): Demucs htdemucs (MIT) keeps only the voice.
  3. phrases(): an energy detector cuts the audio into sung phrases of at most MAX_PHRASE seconds. On separated vocals the
     gaps are real breaths; on a full mix it still keeps each piece short, which is what makes ASR on songs work (KTH
     thesis, May 2026: Qwen3-ASR-1.7B 28.7% -> 20.5% WER on Jam-ALT with segmentation).
  4. An engine writes the words of each phrase; to_lines() turns them into (seconds, line) pairs for the .lrc.

Engines (loaded only when lyrics-transcribe runs with its switch on; nothing is imported at module load):
  QwenEngine     Qwen3-ASR-1.7B (Apache-2.0), `pip install qwen-asr`. Built for singing over music.
  WhisperEngine  Whisper large-v3 through stable-ts (MIT), the package lyrics-align already uses. Fallback.
"""
import importlib.util
import re
import shutil
import subprocess

import numpy as np

SR = 16000
HOP = 0.05            # seconds per energy frame
MIN_GAP = 0.6         # a pause shorter than this does not end a phrase
MIN_PHRASE = 0.4      # shorter sounds are blips, not singing
MAX_PHRASE = 28.0     # Whisper's window is 30 s; Qwen is happier with short pieces too
PAD = 0.15


class EngineMissing(RuntimeError):
    """No transcription engine is installed (the message says what to pip install)."""


def _have(module):
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):
        return False


# ------------------------------------------------------------------------------------------------ audio
def load_audio(path, sr=SR, ffmpeg=None):
    """Any audio file -> float32 mono samples at sr. Raises RuntimeError when ffmpeg cannot read it."""
    exe = ffmpeg or shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("ffmpeg not found")
    cmd = [exe, "-nostdin", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"]
    out = subprocess.run(cmd, capture_output=True, timeout=600)
    if out.returncode != 0 or not out.stdout:
        raise RuntimeError("ffmpeg could not read the file (%s)" % out.stderr.decode("utf-8", "replace").strip()[:200])
    return np.frombuffer(out.stdout, dtype=np.float32).copy()


_DEMUCS = {}


def _demucs(device):
    """htdemucs, loaded once per run and device."""
    if device not in _DEMUCS:
        from demucs.pretrained import get_model
        _DEMUCS[device] = get_model("htdemucs").to(device).eval()
    return _DEMUCS[device]


def separate_vocals(samples, sr=SR, device="cpu"):
    """The voice alone (Demucs htdemucs, MIT). Raises EngineMissing when demucs is not installed."""
    if not (_have("demucs") and _have("torchaudio")):
        raise EngineMissing("vocal separation needs demucs and torchaudio: pip install demucs torchaudio")
    import torch
    from demucs.apply import apply_model
    model = _demucs(device)
    import torchaudio.functional as F
    wav = torch.from_numpy(samples).float()
    wav = F.resample(wav, sr, model.samplerate)
    stereo = wav.unsqueeze(0).repeat(model.audio_channels, 1)
    ref = stereo.mean(0)
    mean, std = ref.mean(), ref.std() + 1e-8
    with torch.no_grad():
        out = apply_model(model, ((stereo - mean) / std)[None].to(device), split=True, overlap=0.25)[0]
    voice = (out[model.sources.index("vocals")] * std + mean).mean(0).cpu()
    return F.resample(voice, model.samplerate, sr).numpy().astype(np.float32)


def phrases(samples, sr=SR, min_gap=MIN_GAP, max_len=MAX_PHRASE):
    """[(start, end)] seconds of the loud stretches, merged across short pauses and cut to at most max_len."""
    hop = max(1, int(HOP * sr))
    n = len(samples) // hop
    if n == 0:
        return []
    frames = np.asarray(samples[:n * hop], dtype=np.float32).reshape(n, hop)
    rms = np.sqrt((frames ** 2).mean(axis=1))
    thr = max(0.005, 0.15 * float(np.percentile(rms, 95)))
    loud = rms > thr
    runs, start = [], None
    for i, on in enumerate(loud):
        if on and start is None:
            start = i
        elif not on and start is not None:
            runs.append([start * HOP, i * HOP])
            start = None
    if start is not None:
        runs.append([start * HOP, n * HOP])
    merged = []
    for a, b in runs:
        if merged and a - merged[-1][1] < min_gap:
            merged[-1][1] = b
        else:
            merged.append([a, b])
    total = len(samples) / float(sr)
    out = []
    for a, b in merged:
        if b - a < MIN_PHRASE:
            continue
        a, b = max(0.0, a - PAD), min(total, b + PAD)
        pieces = int(np.ceil((b - a) / max_len))
        step = (b - a) / pieces
        out += [(round(a + k * step, 2), round(a + (k + 1) * step, 2)) for k in range(pieces)]
    return out


_SPLIT = re.compile(r"(?<=[.!?。！？])\s+|(?<=[,，、])\s+(?=\S{2,})")
MAX_LINE = 60    # characters; longer phrase texts are cut into several lines


def to_lines(segments, texts):
    """Phrase texts -> [(start seconds, line)], one line per short phrase; a long text is cut at sentence marks and each piece
    is placed by how far into the text it starts."""
    out = []
    for (a, b), text in zip(segments, texts):
        text = re.sub(r"\s+", " ", str(text or "")).strip()
        if not text:
            continue
        parts = [text] if len(text) <= MAX_LINE else [p for p in _SPLIT.split(text) if p.strip()]
        lines, cur = [], ""
        for p in parts:                      # glue tiny pieces back together so lines are not one word long
            if cur and len(cur) + 1 + len(p) <= MAX_LINE // 2:
                cur = cur + " " + p
            else:
                if cur:
                    lines.append(cur)
                cur = p
        if cur:
            lines.append(cur)
        pos = 0
        for line in lines:
            out.append((round(a + (b - a) * pos / max(len(text), 1), 2), line))
            pos += len(line) + 1
    return out


# ------------------------------------------------------------------------------------------------ engines
def _device(choice):
    if choice in ("cpu", "cuda"):
        return choice
    try:
        import torch
        return "cuda" if torch.cuda.is_available() else "cpu"
    except Exception:
        return "cpu"


class QwenEngine:
    name = "qwen"

    def __init__(self, model="Qwen/Qwen3-ASR-1.7B", device="auto", batch=8):
        self.model_name, self.device, self.batch, self._m = model, _device(device), batch, None

    def load(self):
        if self._m is None:
            import torch
            from qwen_asr import Qwen3ASRModel
            self._m = Qwen3ASRModel.from_pretrained(
                self.model_name, dtype=torch.bfloat16 if self.device == "cuda" else torch.float32,
                device_map="cuda:0" if self.device == "cuda" else "cpu", max_inference_batch_size=self.batch,
                max_new_tokens=256)
        return self._m

    def transcribe(self, samples, sr, segments, language=None):
        """-> (texts, language name) for each (start, end) segment."""
        m = self.load()
        clips = [(samples[int(a * sr):int(b * sr)], sr) for a, b in segments]
        texts, langs = [], []
        for k in range(0, len(clips), self.batch):
            for r in m.transcribe(audio=clips[k:k + self.batch], language=language):
                texts.append(r.text or "")
                if r.language:
                    langs.append(r.language)
        lang = max(set(langs), key=langs.count) if langs else None
        return texts, lang


class WhisperEngine:
    name = "whisper"

    def __init__(self, model="large-v3", device="auto"):
        self.model_name, self.device, self._m = model, _device(device), None

    def load(self):
        if self._m is None:
            import stable_whisper
            self._m = stable_whisper.load_model(self.model_name, device=self.device)
        return self._m

    def transcribe(self, samples, sr, segments, language=None):
        m = self.load()
        if language is None and segments:      # one language for the whole song, from its loudest stretch
            a, b = max(segments, key=lambda s: s[1] - s[0])
            language = m.transcribe(samples[int(a * sr):int(b * sr)], verbose=None).language
        texts = []
        for a, b in segments:
            r = m.transcribe(samples[int(a * sr):int(b * sr)], language=language, verbose=None,
                             condition_on_previous_text=False, fp16=self.device == "cuda")
            texts.append(r.text or "")
        return texts, language


def _loads(module):
    """True when the module is installed AND imports. An installed package can still fail to import when another
    package moved a shared library (10 Dec: transformers 5 broke qwen-asr, which pins 4.57.6)."""
    if not _have(module):
        return False
    try:
        __import__(module)
        return True
    except Exception as e:                           # noqa: BLE001 - any import failure means "not usable here"
        print("  %s is installed but does not load (%s: %s)" % (module, type(e).__name__, str(e)[:160]))
        return False


def make_engine(settings):
    """The engine the settings ask for, else the other one when only that one works."""
    want = settings.get("engine", "qwen")
    device = settings.get("device", "auto")
    have_qwen, have_whisper = _loads("qwen_asr"), _loads("stable_whisper")
    if want == "qwen" and have_qwen or want == "whisper" and not have_whisper and have_qwen:
        return QwenEngine(settings.get("qwen_model") or "Qwen/Qwen3-ASR-1.7B", device)
    if have_whisper:
        return WhisperEngine(settings.get("whisper_model") or "large-v3", device)
    raise EngineMissing("no transcription engine works: pip install qwen-asr (recommended, best in its own venv, see docs/LYRICS.md) or pip install stable-ts")
