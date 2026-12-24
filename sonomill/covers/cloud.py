r"""Cover AI through a hosted image service (roadmap item 58, step 1, 18 Dec 2026).

For PCs with no graphics card: the owner pastes their own Cloudflare Workers AI token, and the nightly AI cover job
sends the square canvas to FLUX.2 [klein] 4B there instead of to ComfyUI. Nothing is bundled or shared; it is off until
Settings > Covers > AI outpaint is set to "Cloud service", or "Use the cloud when ComfyUI is down" is ticked.

What is sent: the canvas (the song's thumbnail in the middle of a square, shrunk to 496 px because the model takes
smaller reference pictures) and the fixed prompt. No title, file name or path. The kept original goes back into the
middle afterwards (sonomill.covers.ai.finish), so the sharp part of the cover is never the model's copy.

Limits:
  * Cloudflare's free allowance is 10,000 Neurons a day, reset at 00:00 UTC. Sonomill counts the covers it sends per UTC
    day (covers\cloud-usage.json) and stops at "Most cloud covers a day" (default 70, under the free allowance by the
    model's published prices). Settings says so; free tiers change without notice.
  * A refused key, a used-up allowance or rate limit stops the whole run for the night (CloudStop), with one line in the
    log and the reason kept in cloud-usage.json for the Covers page.

    python -m sonomill.covers.cloud status       what was sent today and why the last run stopped, if it did
"""
import base64, io, json, sys, time, urllib.error, urllib.request, uuid
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image

MODEL = "@cf/black-forest-labs/flux-2-klein-4b"
API = "https://api.cloudflare.com/client/v4/accounts/%s/ai/run/" + MODEL
REF_SIDE = 496                   # reference pictures must be smaller than 512 x 512 (Workers AI docs); a multiple of 16
OUT_SIDE = 1024
PER_DAY_DEFAULT = 70
SERVICE_LABEL = "Cloudflare Workers AI (FLUX.2 klein 4B)"
PROMPT = ("extend image 0 into a full square album cover: keep the picture in the middle exactly as it is and continue "
          "its scene, colours and lighting outward to every edge, full bleed, no border, no frame, no text, no letters")


class CloudStop(Exception):
    """Stop cloud covers for this run: the key was refused, the allowance is used up, or the service limits us."""


def keys():
    from sonomill.core import sonokeys
    return (sonokeys.get("cloudflare_account_id") or "").strip(), (sonokeys.get("cloudflare_ai_token") or "").strip()


def configured():
    a, t = keys()
    return bool(a and t)


# ------------------------------------------------------------------------------------------------- usage per UTC day
def _today(now=None):
    return datetime.fromtimestamp(now if now is not None else time.time(), timezone.utc).strftime("%Y-%m-%d")


def usage_path(covers):
    return Path(covers) / "cloud-usage.json"


def load_usage(covers):
    try:
        d = json.loads(usage_path(covers).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_usage(covers, d):
    from sonomill.core.durable import atomic_write_json
    usage_path(covers).parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(str(usage_path(covers)), d)


def sent_today(covers, now=None):
    return int((load_usage(covers).get("days") or {}).get(_today(now), 0))


def count_one(covers, now=None):
    d = load_usage(covers)
    days = d.get("days") if isinstance(d.get("days"), dict) else {}
    day = _today(now)
    days[day] = int(days.get(day, 0)) + 1
    d["days"] = {k: days[k] for k in sorted(days)[-62:]}           # two months is plenty for the page
    _save_usage(covers, d)


def note_stop(covers, why, now=None):
    d = load_usage(covers)
    d["stopped"] = {"t": int(now if now is not None else time.time()), "why": str(why)[:200]}
    _save_usage(covers, d)


def left_today(covers, per_day, now=None):
    return max(0, int(per_day) - sent_today(covers, now))


# ------------------------------------------------------------------------------------------------- the service
def _multipart(fields, files):
    """(body bytes, content type) for a multipart/form-data POST."""
    b = "sonomill" + uuid.uuid4().hex
    out = io.BytesIO()
    for k, v in fields.items():
        out.write(("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n" % (b, k, v)).encode("utf-8"))
    for k, (name, data, ctype) in files.items():
        out.write(("--%s\r\nContent-Disposition: form-data; name=\"%s\"; filename=\"%s\"\r\nContent-Type: %s\r\n\r\n"
                   % (b, k, name, ctype)).encode("utf-8"))
        out.write(data)
        out.write(b"\r\n")
    out.write(("--%s--\r\n" % b).encode("utf-8"))
    return out.getvalue(), "multipart/form-data; boundary=" + b


def _post(url, token, body, ctype, timeout=120):          # replaced in tests
    req = urllib.request.Request(url, data=body, method="POST",
                                 headers={"Authorization": "Bearer " + token, "Content-Type": ctype,
                                          "User-Agent": "Sonomill (+https://github.com/1maginated/sonomill)"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def _errors(raw):
    try:
        d = json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        return None, ""
    errs = d.get("errors") or []
    msg = "; ".join(str(e.get("message") or "") for e in errs if isinstance(e, dict))
    return d, msg


class Cloudflare:
    label = SERVICE_LABEL

    def __init__(self, account=None, token=None, post=None):
        if account is None or token is None:
            a, t = keys()
            account, token = account if account is not None else a, token if token is not None else t
        if not account or not token:
            raise CloudStop("No Cloudflare account ID and token in Settings > Services and keys.")
        if not all(c.isalnum() for c in account):
            raise CloudStop("The Cloudflare account ID should be letters and numbers only.")
        self.url, self.token, self.post = API % account, token, post or _post

    def paint(self, base, prompt=PROMPT, seed=None):
        """The square canvas (any size) -> a new OUT_SIDE x OUT_SIDE RGB picture. Raises CloudStop when the run should
        stop, RuntimeError for a failure of this one cover."""
        ref = base.convert("RGB").resize((REF_SIDE, REF_SIDE), Image.LANCZOS)
        buf = io.BytesIO()
        ref.save(buf, "PNG")
        fields = {"prompt": prompt, "width": OUT_SIDE, "height": OUT_SIDE}
        if seed is not None:
            fields["seed"] = int(seed)
        body, ctype = _multipart(fields, {"input_image_0": ("cover.png", buf.getvalue(), "image/png")})
        try:
            status, raw = self.post(self.url, self.token, body, ctype)
        except OSError as e:
            raise CloudStop("Cloudflare didn't answer (%s)." % type(e).__name__)
        d, msg = _errors(raw or b"")
        if status in (401, 403):
            raise CloudStop("Cloudflare refused the token%s." % (": " + msg if msg else ""))
        if status == 429 or "neuron" in msg.lower() or "allocation" in msg.lower():
            raise CloudStop("Cloudflare's limit is reached for now%s." % (": " + msg if msg else ""))
        if status >= 500:
            raise CloudStop("Cloudflare answered %d%s." % (status, ": " + msg if msg else ""))
        if status >= 400 or not d or not d.get("success", True):
            raise RuntimeError("Cloudflare answered %d%s" % (status, ": " + msg if msg else ""))
        img = ((d.get("result") or {}).get("image")) if isinstance(d.get("result"), dict) else None
        if not img:
            raise RuntimeError("Cloudflare sent no picture")
        try:
            out = Image.open(io.BytesIO(base64.b64decode(img))).convert("RGB")
        except Exception as e:
            raise RuntimeError("Cloudflare's picture couldn't be read (%s)" % type(e).__name__)
        return out


def main(argv=None):
    import sonomill.covers.ai as A
    cov = A.covers_dir()
    d = load_usage(cov)
    print("Cloud covers sent today (UTC): %d" % sent_today(cov))
    print("Key set: %s" % ("yes" if configured() else "no (Settings > Services and keys)"))
    if d.get("stopped"):
        print("Last stop: %s (%s)" % (d["stopped"].get("why"),
                                      datetime.fromtimestamp(d["stopped"].get("t", 0)).strftime("%Y-%m-%d %H:%M")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
