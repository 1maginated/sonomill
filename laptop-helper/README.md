# Moved: this helper is now the Sonomill Worker

The helper that lets a second computer (a laptop or an always-on desktop) run Sonomill's heavy jobs now lives in
[`worker/`](../worker/). Setup: [docs/WORKER-SETUP.md](../docs/WORKER-SETUP.md). Rules, pause and fallback: [docs/WORKER.md](../docs/WORKER.md).

An existing install keeps working: the server still reads `laptop-helper/laptop-agent.token` when `worker/worker.token`
does not exist, and running `worker/install.ps1` on the laptop replaces the old "Sonomill Laptop Agent" task with
"Sonomill Worker". This note goes away in a later release.
