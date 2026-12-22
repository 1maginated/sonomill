"""One chat call that a hosted service accepts (22 Dec 2026, after the first runs on Google's Gemini).

Every OpenAI-style service takes the same body, except for the extras. LM Studio turns a model's hidden thinking off with
reasoning_effort "none"; llama.cpp and vLLM read chat_template_kwargs; Google refuses chat_template_kwargs ("Unknown
name"), and newer OpenAI models want max_completion_tokens. The jobs used to drop every extra after one refusal, the
"don't think" setting too, so Gemini spent the job's whole word limit on thinking and answered nothing.

send() leaves out what a cloud service is known to refuse, and after a "bad request" changes only what the service named:

    reply = chatcall.send(post, body, base, cloud=True)      # post(body) -> the reply; raises urllib.error.HTTPError

What a model refused is remembered while the program runs, so a job of 500 songs is refused once, not 500 times.
"""
import re
import urllib.error

# A cloud model counts its thinking in max_tokens, and some can't switch it off, only down. The limit is a ceiling, not
# what is used: with thinking off or low, the answers stay as short as before.
CLOUD_ROOM = 2000
THINKING_ROOM = 6000
MAX_TRIES = 7

_learned = {}                 # (base, model) -> [change, ...] found out by an earlier call


def error_text(e):
    """What the service said in an HTTP error, kept on the error so that more than one reader gets it."""
    t = getattr(e, "sonomill_text", None)
    if t is None:
        try:
            t = e.read(20_000).decode("utf-8", "replace")
        except Exception:                                # noqa: BLE001  (no body, or it was read already)
            t = ""
        e.sonomill_text = t
    return t


def _room(body, n):
    for k in ("max_tokens", "max_completion_tokens"):
        if k in body:
            body[k] = max(int(body[k]), n)


def _apply(body, change, cloud):
    if change == "less thinking":
        body["reasoning_effort"] = "low"                 # the lowest that models which always think accept
        if cloud:
            _room(body, THINKING_ROOM)
    elif change == "max_completion_tokens":
        body["max_completion_tokens"] = body.pop("max_tokens")
    else:
        body.pop(change, None)
        if change == "reasoning_effort" and cloud:
            _room(body, THINKING_ROOM)


def _change(body, text):
    """The one change a "bad request" asks for, or "" when it names none of the extras."""
    t = text.lower()
    if "chat_template_kwargs" in body and "chat_template_kwargs" in t:
        return "chat_template_kwargs"
    if "max_tokens" in body and "max_completion_tokens" in t:
        return "max_completion_tokens"
    if "reasoning_effort" in body and re.search(r"reasoning|thinking", t):
        return "less thinking" if body["reasoning_effort"] == "none" else "reasoning_effort"
    if "response_format" in body and re.search(r"response_?(format|schema)|json_?schema|structured output", t):
        return "response_format"
    if "temperature" in body and "temperature" in t:
        return "temperature"
    return ""


def send(post, body, base="", cloud=False):
    """post(body), again without what the service refuses. Any other error is raised as it came."""
    body = dict(body)
    if cloud:
        body.pop("chat_template_kwargs", None)
        _room(body, CLOUD_ROOM)
    key = (str(base).rstrip("/"), body.get("model"))
    changes = []
    for c in _learned.get(key, []):
        _apply(body, c, cloud)
        changes.append(c)
    for _ in range(MAX_TRIES):
        try:
            out = post(body)
        except urllib.error.HTTPError as e:
            if e.code not in (400, 422) or refused_key(e):
                raise
            c = _change(body, error_text(e))
            if c:
                todo = [c]
            else:                                        # it didn't say: first the switch few servers know, then the rest
                todo = [k for k in ("chat_template_kwargs",) if k in body] or [
                    k for k in ("response_format", "reasoning_effort") if k in body]
            if not todo:
                raise
            for c in todo:
                _apply(body, c, cloud)
            changes += todo
            continue
        if changes:
            _learned[key] = changes
        return out
    raise ValueError("the service refused every form of the request")


def refused_key(e):
    """True when a "bad request" is about the key: Google answers 400, not 401, for a wrong or expired one."""
    return e.code == 400 and bool(re.search(r"api[ _]key[ _](not[ _]valid|invalid|expired)|invalid api key", error_text(e), re.I))
