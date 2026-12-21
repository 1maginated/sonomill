# AI services in the order you choose (roadmap 63)

Owner's note, 20 Dec: "Hosted api key has nothing to test against apparently, so is it even being used?" It wasn't,
unless Settings > AI models switched every job to one hosted service. This plan follows the roadmap entry, in steps.

## Step 1 (this PR): the list, the order, and a Test

- `sonomill/models/services.py`: one entry per kind of service (this PC's LM Studio or Ollama, the Worker laptop through
  LM Link, one hosted OpenAI-style service, a FreeLLMAPI gateway on this PC), a default order, and an optional order per
  job. With no `ai_services` in config.json the list is built from `ai_backend` / `ai_url` / `ai_model` (and their
  `SONO_` overrides), so an install that changes nothing behaves as before.
- `chain(job)` gives what a job should try, first to last, skipping services that are off, not set up, missing their
  key, stopped for today or past their daily limit. Usage is counted per UTC day in `ai-usage.json` next to config.json;
  `stop_for_today()` returns True only the first time, so a job sends one alert, not one per song.
- Keys: the Hosted AI key goes only to the hosted service's own address, the FreeLLMAPI key only to the gateway.
  `sonokeys.llm_headers()` now asks the list, which also stops it sending the hosted key to this PC's LM Studio when
  `ai_backend` was left on LM Studio (it needs no key).
- Services & keys' Test for the Hosted AI key calls the listed hosted service (part 4 of the roadmap entry).
- Settings > AI models: each service with an on switch and a Test; the hosted one with address, model and "most calls a
  day"; the default order with Up, Down and Take out; and for each job, "the default order" or "<service> first", with
  what that job sends. Switching on a cloud service, or pointing the hosted service at a new address, asks first; from
  anywhere but the server PC it also tells the owner (admin_alert), like other security settings.
- Get started's "AI extras" line is brought up to date (finding A3 of the 65 review).

Jobs listed: genre tagging, playlist box, playlist names, Ask box, cover checks (vision). Artist lookup and lyrics checks
don't call a language model today, so they get a row when they do.

## Step 2: genre tagging uses the order (built 21 Dec)

The tagger asks `chain("genre")`, sends to the first service, and on a refusal (`refusal(status)`: 401, 402, 403, 429)
calls `stop_for_today()`, sends one alert, and goes on with the next service, so the night doesn't fail. Its "check
verifies" step stays whichever service answers. Before the owner's order puts the hosted model first, model-compare
(`sonomill.models.compare`) runs it on the same test set as the local model; done when Gemini runs genre tagging first
with the local model as the fallback.

As built: `services.Chain(job)` walks the order for one run and is what step 3's jobs will use too. A refused key (401,
403), a used-up allowance (402) or a rate limit (429) from a cloud service stops it until 00:00 UTC with one alert, and
the next service answers the same song. A 404 from a cloud service (wrong address or model name) drops it for the run.
A service that doesn't answer is dropped for the run, as the tagger always did. Any other error is about that one song.
`--lm-url` still pins one address; `--model` (the owner's task-wrapper.ps1 passes one) names the model on this PC and
the Worker only, so the hosted service keeps its own. The compare, before putting Gemini first:

    python -m sonomill.models.compare --url <hosted address> --models <model>   (sends the Hosted AI key there only)

## Step 3: the other jobs

Playlist box, playlist names (curator's chain moves into the list; FreeLLMAPI stays a gateway the owner runs, never a
default), Ask box, cover checks. One PR each, each with its own compare where answers matter.

**Cover checks, built 21 Dec.** With a cloud service in the "Cover checks" row (or the default order), the flagged
covers' pictures (the thumbnail and the AI cover side by side, no title or file name) go through
`services.Chain("covers")` (`vision.covers_order`): a hosted vision model with its own key, then this PC with the cover
vision model. "A big model judges, a check verifies" stays: a hosted model's verdict is checked against the CPU check like
a local one, so a hosted model can't hide or pass a cover on its own. A refused or used-up key stops for today with one
alert and the next service checks the same cover; with nothing left, the rest wait for the next run. Without a cloud
service in the row, nothing changes. The hosted model must read pictures (Gemini does); one that doesn't answers
unusably, and those covers stay "unsure".

## Pushback kept from the roadmap

A hosted model is not a drop-in for everything: prompts were tuned on the local models, so a job moves only after a
compare. Free tiers change without notice; the page says so.
