# Sonomill Worker

Read this when you have a second computer (a laptop or an always-on desktop) that should run Sonomill's heavy jobs,
such as bigger local models (covers, tagging, playlist names), and you want to choose when it may be used and what happens when it is busy.

The Worker is optional. Without one, every job runs on the server or a cloud model as before.
Setting up the helper program on the second computer is in [WORKER-SETUP.md](WORKER-SETUP.md).

## How a job is placed

1. **The dashboard laptop switch** is the master switch. Off means Sonomill never contacts the Worker.
2. **Pause and active hours** are checked on the server, before any connection to the Worker.
3. **The Worker's own state**: power, fullscreen game, busy programs, your ComfyUI queue, CPU, GPU, free RAM and VRAM,
   GPU heat and link speed. The limits are below.
4. If any rule fails, the job goes to the **fallback** list in order: `server` (this server's own model), then `cloud`
   (a hosted model; needs a key in Settings > Services and keys). With an empty list the job waits up to `wait_sec` for the
   Worker, or is refused.

Every job notes where it ran and why, for example: "the Worker is not free (GPU busy (64%)); trying server, then cloud, so this server answered instead".

A job that is already running on the Worker stops at once when the switch goes off, the Worker goes on battery, the Worker
is paused, or active hours end. If the Worker only gets busy, the job pauses for up to 10 minutes and then stops.

## Models are unloaded when the Worker pauses

Sonomill unloads the models it loaded on the Worker (ComfyUI's cover models, LM Studio models) as soon as:

- you pause the Worker, active hours end, or the laptop switch goes off;
- a rule that pauses a running job fails: a fullscreen game, a busy program, battery, low RAM or a hot GPU;
- nobody has used them for `unload_idle_min` minutes (default 15; 0 means only on a pause);
- a cover run ends.

A model you loaded yourself is never touched, and while your own ComfyUI has a job queued, ComfyUI is left alone.
Nothing has to be loaded by hand afterwards: ComfyUI loads its model again with the next cover, and LM Studio with the next
request. The dashboard checks every 30 seconds, and only while Sonomill has something loaded there; a pause from
Settings > AI and Worker unloads at once. A cover run on the Worker computer follows the same rules: it does not start while the
Worker is busy, and it pauses or stops like any other Worker job.

From the command line on the server: `python -m sonomill.worker.free status` (what Sonomill has loaded there) and
`python -m sonomill.worker.free free` (unload it now).

## Settings

All settings live in the `worker` block of `dashboard/config.json`. Leave a key out to use the default.
Values in an older `covers-gate.json` `laptop_llm` block still count, but the `worker` block wins.

| Setting | Laptop default | Desktop default | What it does |
|---|---|---|---|
| `profile` | `laptop` | `desktop` | picks the defaults in this table |
| `require_ac` | true | false | refuse jobs on battery |
| `block_fullscreen` | true | true | refuse jobs while a game or presentation is fullscreen |
| `cpu_max_pct` | 50 | 70 | busier than this: no new job |
| `gpu_util_max_pct` | 30 | 50 | busier than this: no new job |
| `ram_free_min_gb` | 12 | 8 | less free RAM: no new job |
| `vram_free_min_gb` | 3 | 3 | less free video memory: no new job |
| `gpu_temp_max_c` | 80 | 83 | hotter: no new job |
| `running_ram_free_min_gb` | 1.5 | 1.5 | a running job pauses below this |
| `running_gpu_temp_max_c` | 86 | 88 | a running job pauses above this |
| `blocked_programs` | [] | [] | program names (e.g. `obs64.exe`) that mean "busy" |
| `active_hours` | "" | "" | e.g. `"22:00-07:00"`; empty means any time |
| `fallback` | `["server", "cloud"]` | same | where a job goes when the Worker is not free |
| `wait_sec` | 0 | 0 | with an empty `fallback`, how long a background job waits for the Worker |
| `unload_idle_min` | 15 | 15 | unload Sonomill's models there after this many unused minutes; 0 = only on a pause |
| `server_task`, `cloud_task` | `private`, `quick` | same | unused since the prompt box was removed (7 Dec 2026); kept so old configs still load |

Example: the owner's setup. The laptop is used for other things, so it gets the laptop profile; when it is busy the server
takes the job, and a cloud model if the server has no model loaded:

```json
"worker": {"profile": "laptop", "fallback": ["server", "cloud"]}
```

A private install that never sends anything to the cloud and would rather wait 10 minutes for the desktop:

```json
"worker": {"profile": "desktop", "fallback": [], "wait_sec": 600}
```

## Pause, resume and change settings

In the dashboard (and the listener page's Admin tab): **Settings > AI and Worker**. It shows whether the Worker is free and which
rule stops it (Check now), Pause for 1 hour, 4 hours or until you resume, and a form for every rule above.

The same from the command line on the server, from the Sonomill folder:

```
sonomill script worker_settings.py status
sonomill script worker_settings.py pause 120        # two hours; no number = until resume
sonomill script worker_settings.py resume
sonomill script worker_settings.py set profile=desktop cpu_max_pct=60 fallback=server,cloud
```

Each change keeps a copy of the old `config.json` next to it (`config.json.bak-worker-<time>`).
